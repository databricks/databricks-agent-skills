# Databricks notebook source
# MAGIC %md
# MAGIC # Document processing (notebook-task alternative to native AI Function tasks)
# MAGIC
# MAGIC One notebook, two stages selected by the `stage` parameter:
# MAGIC
# MAGIC - `parse`: `ai_parse_document` over a volume directory (or a table's BINARY
# MAGIC   column) into `id`, `modification_time` (when the source has one), `response`.
# MAGIC - `extract`: `ai_extract` over a table column (default: the parse output's
# MAGIC   `response`) into `id`, `modification_time` (when the source has one), `response`.
# MAGIC
# MAGIC The extraction schema is read from the JSON file at `schema_path` on every
# MAGIC run. The schema, instructions, and option values reach SQL as bound parameters;
# MAGIC only fixed SQL text and validated identifiers are spliced into a statement.
# MAGIC
# MAGIC **What a run processes.** Only inputs not already in the output: a new `id`, or
# MAGIC an `id` whose `modification_time` changed. A source with no `modification_time`
# MAGIC column (a table) is matched on `id` alone, so an edit under the same `id` is not
# MAGIC detected. `id` must be unique and non-null in a table source, checked over the
# MAGIC whole source before any filtering; the run stops otherwise. Deleted inputs stay in
# MAGIC the output. A volume directory is read recursively, so sub-folders are included.
# MAGIC
# MAGIC **Parse failures.** An input whose parse response holds an `error_status` is not
# MAGIC sent to `ai_extract`. The extract stage writes a failure row for it instead, with
# MAGIC the input's current `id` and `modification_time` and the failure in
# MAGIC `response:error_message`, so an earlier successful extraction of an older version
# MAGIC of that document is replaced rather than left in place.
# MAGIC
# MAGIC **Changing the schema, instructions, versions, or options does not touch rows
# MAGIC already written.** Set `full_refresh` to `true` (the job parameter) to reprocess
# MAGIC the whole selected input, which calls the models, and bills, for every row. It is
# MAGIC also the retry path for rows whose `response` holds a function error; failed rows
# MAGIC are not retried automatically. A refresh must reach both stages, so set it as the
# MAGIC job parameter rather than on a single task.

# COMMAND ----------

# ruff: noqa: F821
# `spark` and `dbutils` are globals that the Databricks notebook runtime provides.
import json
import re

from pyspark.sql import functions as F

IDENTIFIER = re.compile(r"^[A-Za-z0-9_]+$")
MAX_SCHEMA_FIELDS = 256  # ai_extract limit
MAX_INSTRUCTIONS_CHARS = 20000  # ai_extract limit

PARAMETERS = {
    "stage": "",  # parse | extract
    "source_volume_path": "",  # parse: volume directory of documents
    "source_table": "",  # parse (BINARY column) or extract: catalog.schema.table
    "source_column": "",  # column read from source_table (extract default: response)
    "output_catalog": "",
    "output_schema": "",
    "output_table": "",
    "schema_path": "",  # extract: JSON field-map file under /Workspace or /Volumes
    "instructions": "",  # extract: optional
    "parse_version": "2.0",
    "extract_version": "2.1",
    "extract_mode": "",  # empty or precision
    "enable_citations": "false",  # true or false; true requires extract_version 2.1
    "enable_confidence_scores": "false",  # true or false; true requires extract_version 2.1
    "full_refresh": "false",  # true or false: reprocess the whole selected input
}


def validated_name(value, label, parts):
    """Return a dotted name with `parts` segments, each limited to letters, digits, and underscores."""
    segments = (value or "").split(".")
    if len(segments) != parts or not all(IDENTIFIER.match(segment) for segment in segments):
        raise ValueError(
            f"{label} must be {parts} dot-separated names of letters, digits, and underscores; got {value!r}"
        )
    return value


def quoted(name):
    return ".".join(f"`{segment}`" for segment in name.split("."))


def parse_flag(value, label):
    """Accept only true or false (any case); a typo must not silently mean false."""
    normalized = (value or "").strip().lower()
    if normalized not in ("true", "false"):
        raise ValueError(f"{label} must be 'true' or 'false'; got {value!r}")
    return normalized == "true"


def normalized_file_path(value, label):
    """Return a /Workspace or /Volumes path; workspace /Users and /Shared paths gain the /Workspace prefix."""
    path = (value or "").strip()
    if not path:
        raise ValueError(f"{label} must be set")
    if path.startswith(("/Users/", "/Shared/")):
        path = "/Workspace" + path
    if not path.startswith(("/Workspace/", "/Volumes/")) or ".." in path.split("/"):
        raise ValueError(f"{label} must be a /Workspace/... or /Volumes/... file path; got {value!r}")
    return path


def load_extraction_schema(text):
    """Return the schema as a compact JSON string after checking its shape."""
    schema = json.loads(text)
    if isinstance(schema, list):
        if not schema or not all(isinstance(name, str) and name for name in schema):
            raise ValueError("A schema list must contain non-empty field names")
    elif isinstance(schema, dict):
        if not schema:
            raise ValueError("The schema has no fields")
        if not all(isinstance(spec, dict) for spec in schema.values()):
            raise ValueError(
                "The schema must be a field map ({field: {type, description}}), not a JSON Schema "
                "root with type and properties"
            )
    else:
        raise ValueError("The schema must be a JSON object field map or a list of field names")
    if len(schema) > MAX_SCHEMA_FIELDS:
        raise ValueError(f"The schema has {len(schema)} fields; ai_extract allows {MAX_SCHEMA_FIELDS}")
    return json.dumps(schema, separators=(",", ":"))


def extract_options(params):
    """Return (map_sql, bound_values) for ai_extract; option keys come from a fixed allowlist."""
    version = params["extract_version"]
    entries, values = ["'version', :version"], {"version": version}
    if params["instructions"]:
        if len(params["instructions"]) > MAX_INSTRUCTIONS_CHARS:
            raise ValueError(f"instructions exceed {MAX_INSTRUCTIONS_CHARS} characters")
        entries.append("'instructions', :instructions")
        values["instructions"] = params["instructions"]
    if params["extract_mode"]:
        if params["extract_mode"] != "precision":
            raise ValueError("extract_mode must be empty or 'precision'")
        entries.append("'mode', :mode")
        values["mode"] = "precision"
    for flag, key in (("enable_citations", "enableCitations"), ("enable_confidence_scores", "enableConfidenceScores")):
        if parse_flag(params[flag], flag):
            if version != "2.1":
                raise ValueError(f"{flag} requires extract_version 2.1")
            entries.append(f"'{key}', 'true'")
    return "map(" + ", ".join(entries) + ")", values


def pending_keys(input_columns, existing_columns):
    """Columns that identify an already-processed input: id, plus modification_time when both sides have it."""
    keys = ["id"]
    if "modification_time" in input_columns and "modification_time" in existing_columns:
        keys.append("modification_time")
    return keys


PARSE_SQL = """
SELECT id{modification_column},
       ai_parse_document(content, map('version', :version)) AS response
FROM parse_input
"""

EXTRACT_SQL = """
SELECT id{modification_column},
       ai_extract(input_content, :schema, {options}) AS response
FROM extract_input
"""

# COMMAND ----------

params = {}
for name, default in PARAMETERS.items():
    dbutils.widgets.text(name, default)
    params[name] = dbutils.widgets.get(name).strip()

if params["stage"] not in ("parse", "extract"):
    raise ValueError("stage must be 'parse' or 'extract'")
full_refresh = parse_flag(params["full_refresh"], "full_refresh")
output_name = ".".join(
    (
        validated_name(params["output_catalog"], "output_catalog", 1),
        validated_name(params["output_schema"], "output_schema", 1),
        validated_name(params["output_table"], "output_table", 1),
    )
)

# COMMAND ----------


def pending_inputs(df):
    """Keep inputs not yet written; everything when full_refresh is true or the output is new.

    Keys compare null-safely so a missing modification_time never makes an input look new.
    """
    if full_refresh or not spark.catalog.tableExists(output_name):
        return df
    existing = spark.table(output_name)
    keys = pending_keys(df.columns, existing.columns)
    written = existing.select(*keys).distinct()
    on = [df[key].eqNullSafe(written[key]) for key in keys]
    return df.join(written, on, "left_anti")


def require_unique_ids(df, label):
    """A table source must identify each row by a unique, non-null id; ambiguous ids are never merged."""
    problem = (
        df.filter(F.col("id").isNull()).limit(1).count()
        or df.groupBy("id").count().filter(F.col("count") > 1).limit(1).count()
    )
    if problem:
        raise ValueError(f"{label} must have a unique, non-null `id` column; found a null or repeated id")


def write_results(result_df):
    """Upsert by id so a modified or refreshed document replaces its earlier row."""
    if not spark.catalog.tableExists(output_name):
        result_df.write.saveAsTable(output_name)
        return
    result_df.createOrReplaceTempView("batch_results")
    spark.sql(
        f"MERGE INTO {quoted(output_name)} AS target USING batch_results AS source "
        "ON target.id = source.id WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
    )


def variant_field_text(column, field):
    """SQL text of a top-level VARIANT field as STRING; NULL when the field is missing or JSON null."""
    return f"CAST(variant_get({column}, '$.{field}', 'variant') AS STRING)"


def split_parse_failures(candidates):
    """Split parse outputs into (usable, failed); failed ones hold an error_status and are not extracted."""
    error_status = F.expr(variant_field_text("input_content", "error_status"))
    return candidates.filter(error_status.isNull()), candidates.filter(error_status.isNotNull())


def parse_failure_rows(failed):
    """Failure rows in the ai_extract envelope: response:error_message set, no extracted fields."""
    message_sql = (
        "concat('Parse failed, extraction skipped. error_status: ', "
        f"coalesce({variant_field_text('input_content', 'error_status')}, ''))"
    )
    envelope = F.expr(
        "parse_json(to_json(named_struct('response', CAST(NULL AS STRING), "
        f"'error_message', {message_sql}), map('ignoreNullFields', 'false')))"
    )
    columns = ["id"] + (["modification_time"] if "modification_time" in failed.columns else [])
    return failed.select(*columns, envelope.alias("response"))


def read_volume_documents(path):
    """Documents under a volume directory, sub-folders included.

    Without recursiveFileLookup, binaryFile silently skips files below the first level and fails
    on mixed partition-style layouts; this also stops partition inference from adding columns.
    """
    return (
        spark.read.format("binaryFile")
        .option("recursiveFileLookup", "true")
        .load(path)
        .select(F.col("path").alias("id"), F.col("modificationTime").alias("modification_time"), "content")
    )


def plan_extract_inputs(candidates, has_variant_input):
    """Return (pending inputs to extract, failure rows for pending parse failures or None).

    Ids are validated over the whole source first. Parse failures are never extracted; they become
    failure rows for the input's current id and modification_time so the upsert replaces any
    earlier success for that id.
    """
    require_unique_ids(candidates, "source_table")
    if not has_variant_input:
        return pending_inputs(candidates), None
    usable, failed = split_parse_failures(candidates)
    return pending_inputs(usable), parse_failure_rows(pending_inputs(failed))


def report_function_errors(error_field):
    """Count output rows whose response carries a function error (read after the write; no model calls)."""
    failed = (
        spark.table(output_name).filter(F.expr(f"{variant_field_text('response', error_field)} IS NOT NULL")).count()
    )
    if failed:
        print(
            f"{failed} row(s) in {output_name} hold a function error in response:{error_field}. "
            "They are not retried automatically; rerun with full_refresh=true to retry."
        )


# COMMAND ----------

if params["stage"] == "parse":
    if bool(params["source_volume_path"]) == bool(params["source_table"]):
        raise ValueError("Set exactly one of source_volume_path or source_table for the parse stage")
    if params["source_volume_path"]:
        source = read_volume_documents(params["source_volume_path"])
    else:
        table = spark.table(validated_name(params["source_table"], "source_table", 3))
        column = validated_name(params["source_column"], "source_column", 1)
        selected = ["id"] + (["modification_time"] if "modification_time" in table.columns else [])
        source = table.select(*selected, F.col(column).alias("content"))
        require_unique_ids(source, "source_table")
    batch = pending_inputs(source)
    batch.createOrReplaceTempView("parse_input")
    results = spark.sql(
        PARSE_SQL.format(modification_column=", modification_time" if "modification_time" in batch.columns else ""),
        args={"version": params["parse_version"]},
    )
    error_field = "error_status"
else:
    # Validate the schema file and options before scanning any data.
    with open(normalized_file_path(params["schema_path"], "schema_path")) as schema_file:
        schema_json = load_extraction_schema(schema_file.read())
    map_sql, option_values = extract_options(params)
    table = spark.table(validated_name(params["source_table"], "source_table", 3))
    column = validated_name(params["source_column"] or "response", "source_column", 1)
    selected = ["id"] + (["modification_time"] if "modification_time" in table.columns else [])
    candidates = table.select(*selected, F.col(column).alias("input_content"))
    pending, failure_rows = plan_extract_inputs(candidates, dict(table.dtypes).get(column) == "variant")
    pending.createOrReplaceTempView("extract_input")
    results = spark.sql(
        EXTRACT_SQL.format(
            modification_column=", modification_time" if "modification_time" in selected else "", options=map_sql
        ),
        args={"schema": schema_json, **option_values},
    )
    if failure_rows is not None:
        results = results.unionByName(failure_rows)
    error_field = "error_message"

write_results(results)
print(f"Wrote {params['stage']} results to {output_name}.")
report_function_errors(error_field)
