# Step 5 — Land the data

Deploy the connector as a **serverless Spark Declarative Pipeline (SDP)**. For recommendations,
explain all five steps below using the user's stated, tested connector as the starting point.
Access to the clone is needed when implementing, not merely to describe the deployment plan.

1. **run `python tools/scripts/merge_python_source.py <source>`** to regenerate the single-file
   `_generated_<source>_python_source.py` that serializes to executors; never hand-edit it,
2. a **UC connection** holding the credential,
3. a thin **`ingest.py`** in the source folder, enabling UC credential injection, then calling
   `register(spark, "<source>")` and `ingest(spark, pipeline_spec)` without inlining dataset code,
4. the **pipeline** — library = only `ingest.py`, root = the clone's `src/`, and a dedicated
   target schema (never `default`), and
5. **Verify with SQL:** query landed tables for non-zero, plausible row counts, then run a second
   update to check incrementality. With an unchanged source, expect few or no new rows; replaying
   everything suggests a broken server-side cursor filter. A completed update alone does not prove
   data correctness.

Two hard constraints shape everything below, both learned the hard way:

- **This connector recipe ships the merged source to executors**, not a wheel as a pipeline
  source library. The `_generated_*` file (5a) serializes the multi-module data source. Python
  environment dependencies are a separate setting.
- **The connector repo uses a `src/` layout**, so `from databricks.labs.community_connector
  import ...` only resolves when `src/` is on the import path. Point the pipeline's
  **`root_path` at the clone's `src/`** (5d) and the package tree is importable directly —
  no `sys.path` manipulation in `ingest.py`. (A library glob can't fix the import path, and
  SDP rejects the repo's non-Python files anyway.)

## 5a — Generate the deployable single-file source

The connector spans several modules (`<source>.py`, the framework's
`interface`/`libs`/`sparkpds`). SDP can't import that graph on executors, so the repo
ships a **merged** file per source — `src/databricks/labs/community_connector/sources/<source>/_generated_<source>_python_source.py`
— that inlines everything inside `register_lakeflow_source(spark)`, so it cloudpickles
cleanly to executors.

Produce it by running the repo's Python merge script (this is not a
CLI — it's a script you run on compute):

```sh
python tools/scripts/merge_python_source.py <source>
```

- It writes the `_generated_<source>_python_source.py` file. Confirm it appears.
- It is a **build artifact**: never hand-write or hand-edit it. Edit
  `sources/<source>/<source>.py` and **re-run the merge script after any code change**.
- The script needs the source files and `tools/scripts/` present in the clone (Step 3a).

## 5b — The UC connection

The credential lives here, permanently. The connector reads it via connection-option
injection — never from `dbutils.secrets`, never from a `.option()` call in connector code.

Connection type is `COMMUNITY`, and it requires a `sourceName` option. **Create it with
SQL** — this works and is the most reliable path in this environment:

```sql
CREATE CONNECTION <connection_name> TYPE COMMUNITY
OPTIONS (
  sourceName '<source>',
  -- the remaining keys are the connection parameters from the connector's
  -- connector_spec.yaml `connection` block, e.g.:
  api_key '<secret>'
);
```

The option keys come from `connector_spec.yaml` (Step 3's spec). The **Add data → + Add
Community Connector** UI is an equivalent alternative if you prefer a form. Either way,
confirm the connection exists and is `COMMUNITY`; do not print its secret fields.

**When injection fails, fix the connection — do not bypass it.** A pipeline that fails
with `UNITY_CREDENTIAL_SCOPE_MISSING_SCOPE` (or a data-source error about a missing
credential) means the connection didn't store the credential. Recreate it (correct the
option keys against the spec). Do **not** "solve" it by reading the credential from
`dbutils.secrets` in the connector or passing it through `.option()` — that puts a secret
in code and defeats injection.

## 5c — The `ingest.py` entry file

The connector class does nothing on its own — the pipeline runs an **entry file** that
registers the source by name and calls `ingest`. Author it **inside the source folder**
(`src/databricks/labs/community_connector/sources/<source>/ingest.py`, next to
`<source>.py`). Author locally, then use `databricks workspace import <path> --file <local-file>
--format RAW` and export it again to verify the saved contents.

`ingest.py` is a **thin config file**. Do **not** inline `pyspark.pipelines` calls
(`sdp.view`, `sdp.create_streaming_table`, `sdp.apply_changes`) or a raw
`spark.readStream.format("lakeflow_connect")` — `ingest()` owns all SDP orchestration. Run
to run, the only edits are `connection_name` and `objects`. There is **no import-path
setup**: the pipeline `root_path` is the clone's `src/` (5d), so
`databricks.labs.community_connector` imports resolve directly on every run.

```python
from databricks.labs.community_connector import register
from databricks.labs.community_connector.pipeline import ingest

# Let the credential flow in from the UC connection.
spark.conf.set("spark.databricks.unityCatalog.connectionDfOptionInjection.enabled", "true")

# Register the source by NAME — loads the merged _generated_<source>_python_source.py.
register(spark, "my_source")

pipeline_spec = {
    "connection_name": "my_source_conn",
    "objects": [
        {"table": {"source_table": "items"}},
        {
            "table": {
                "source_table": "users",
                "destination_catalog": "my_catalog",
                "destination_schema": "my_schema",
                "destination_table": "users",
                "table_configuration": {"scd_type": "SCD_TYPE_1", "primary_keys": ["id"]},
            }
        },
    ],
}

ingest(spark, pipeline_spec)
```

Because the pipeline `root_path` is the clone's `src/` (5d), the package tree is on the
driver import path from the start, so these imports resolve on run 1 and every run after —
no `sys.path` insert and no `pkgutil.extend_path` needed. The merged file from 5a handles
the executor side.

### Registration — pick the right mode, avoid the stale trap

`register(spark, "<source>")` takes a **source-name string** and loads the merged
`_generated_*` file — this is the SDP path; use it. Two other modes exist for
interactive/wheel use (`spark.dataSource.register(<Source>DataSource)` and
`spark.dataSource.register(find_data_source("<source>"))`), but they need the importable
module on executors, which serverless SDP doesn't provide — so they are not the pipeline
path. `register()` raises `TypeError` if handed a class: the
`register(spark, GithubLakeflowConnect)` / `register(spark, MyDataSource)` lines in the
labs repo's `pipeline-spec/example_ingest.py` are buggy — read that file for the
`pipeline_spec` shape only, not its `register` calls.

### The pipeline spec

```json
{
  "connection_name": "my_source_conn",
  "objects": [
    { "table": { "source_table": "items" } },
    { "table": {
        "source_table": "users",
        "destination_catalog": "my_catalog",
        "destination_schema": "my_schema",
        "destination_table": "users",
        "table_configuration": { "scd_type": "SCD_TYPE_1", "primary_keys": ["id"] }
    }}
  ]
}
```

- `scd_type`: `SCD_TYPE_1` (default), `SCD_TYPE_2`, or `APPEND_ONLY`.
- `primary_keys` here **overrides** the connector's `read_table_metadata` — set deliberately.
- Other per-table options (e.g. GitHub's `owner`/`repo`) go in `table_configuration`.

## 5d — The pipeline

The library is a **single file: `ingest.py`** — not a repo/`src` glob. SDP library globs
reject any file that isn't `.py`/`.sql` (`UNSUPPORTED_LIBRARY_FILE_TYPE`), and the repo is
full of `.svg`/`.yaml`/`.toml`/`.md`; even a narrow `sources/<source>/**` glob fails on
`connector_spec.yaml`. So the repo tree is used only at build time (the merge script) and
by the driver through the pipeline `root_path` = `<clone>/src` — the pipeline library itself
is just `ingest.py`.

Set it up:

- **Serverless**, channel PREVIEW.
- **Library:** the single `ingest.py`
  (`<clone>/src/databricks/labs/community_connector/sources/<source>/ingest.py`).
- **Root path:** the clone's **`src/`** (`<clone>/src`). This puts the `src/` package tree
  on the driver import path, so `databricks.labs.community_connector` resolves without any
  `sys.path` setup in `ingest.py`.
- **Target:** a **dedicated schema, never `default`** — connector table names are generic
  (`users`, `issues`, …) and collide in `<catalog>.default`. Ask the user for a
  catalog/schema; if none, `CREATE SCHEMA IF NOT EXISTS <catalog>.<source_name>` and target
  that.

Read the pipeline with `databricks pipelines get <id>`. For an existing pipeline, preserve
its settings, show the proposed change, and obtain approval before using `databricks pipelines
update <id> --json @settings.json` with `root_path: "<clone>/src"` and the single-file library.
For a new one, use `databricks pipelines create --json @settings.json`. Respect access or approval
refusals; the user can instead set the root in the UI. Never clone over the pipeline's existing root.
### What each serverless constraint forces

| Constraint | What you do about it |
|---|---|
| Connector source must serialize to executors | use the merged `_generated_*` source (5a), not a wheel as a pipeline source library; Python environment dependencies are separate |
| Executors can't import a multi-module Python data source | register by name (`register(spark, "<source>")`) so the merged file is used |
| The `src/` layout must be on the import path, and library globs reject non-`.py` files | set the pipeline **`root_path` to `<clone>/src`** (5d) so the package tree is importable; `ingest.py` needs no `sys.path` setup |
| Workspace file content differs from the local source | import the intended bytes and export them again to verify |

## 5e — Run it and verify

Run the pipeline with the workspace pipeline tools. Then confirm the data, don't assume it:

```sql
SELECT COUNT(*) FROM my_catalog.my_schema.items;
```

"The pipeline update succeeded" is not "the data is correct". Check:

- Row counts non-zero and plausible against the probe.
- For an incremental table, run the pipeline **twice** — the second run should add few or
  no rows; if it re-ingests everything, the cursor filter isn't working server-side
  (`probing.md`, Probe 3).
- Spot-check typed columns: integer IDs aren't strings, nested fields are structs.

If a run fails, read the pipeline event log rather than the top-level status; the
`databricks pipelines list-pipeline-events` and the [pipeline debugging reference](../pipeline-debugging.md) cover event-log
diagnosis.

## Report honestly

Give the user the real numbers: table names, row counts, ingestion type per table, what
the second run did, and any manual step they had to take (e.g. setting the pipeline root in
the UI). Note any table you did not get working, and why.
