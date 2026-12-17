#!/usr/bin/env python3
"""Tests for the databricks-lakeflow-extract notebook-task fallback.

Runs the notebook's own cells. Most tests use a fake Spark session (stdlib only); RealSparkTest
runs the incremental and error-handling cells on a local Spark session and is skipped when
pyspark or a JVM is missing.
"""

import ast
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

ASSETS = (
    Path(__file__).resolve().parent.parent
    / "experimental"
    / "databricks-lakeflow-extract"
    / "assets"
    / "notebook-workflow"
)
NOTEBOOK = ASSETS / "src" / "process_documents.py"
HEADER = "# Databricks notebook source\n"
SEPARATOR = "\n# COMMAND ----------\n"

TEXT = NOTEBOOK.read_text()
CELLS = [cell.strip("\n") for cell in TEXT[len(HEADER) :].split(SEPARATOR)]
CODE_CELLS = [cell for cell in CELLS if not cell.startswith("# MAGIC")]


def fake_pyspark_modules():
    """Stand-ins so cells that import pyspark run where it is absent; real behavior is in RealSparkTest."""
    functions = ModuleType("pyspark.sql.functions")
    for name in ("col", "lit", "expr"):
        setattr(functions, name, MagicMock())
    sql_module = ModuleType("pyspark.sql")
    sql_module.functions = functions
    return {"pyspark": ModuleType("pyspark"), "pyspark.sql": sql_module, "pyspark.sql.functions": functions}


def run_notebook(params, schema_text=None, existing_output=False, source_dtypes=None):
    """Execute every code cell with fake Spark and return (namespace, spark)."""
    spark = MagicMock()
    spark.catalog.tableExists.return_value = existing_output
    if source_dtypes is not None:
        spark.table.return_value.dtypes = source_dtypes
        spark.table.return_value.columns = [column for column, _ in source_dtypes]
    dbutils = MagicMock()
    defaults = {}
    dbutils.widgets.text.side_effect = lambda name, default: defaults.__setitem__(name, default)
    dbutils.widgets.get.side_effect = lambda name: params.get(name, defaults.get(name, ""))
    namespace = {"spark": spark, "dbutils": dbutils}
    fake = fake_pyspark_modules()
    with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, fake):
        if schema_text is not None:
            path = Path(directory) / "schema.json"
            path.write_text(schema_text)
            params = {"schema_path": "/Users/me/wf/src/extraction_schema.json", **params}
            dbutils.widgets.get.side_effect = lambda name: params.get(name, defaults.get(name, ""))

            def fake_open(requested):
                namespace["opened"].append(requested)
                return open(path)

            namespace["open"] = fake_open
            namespace["opened"] = []
        for cell in CODE_CELLS:
            exec(compile(cell, str(NOTEBOOK), "exec"), namespace)  # noqa: S102 - shipped file
            if "def require_unique_ids" in cell:
                # MagicMock frames cannot answer duplicate-id queries; RealSparkTest covers that
                # function against real DataFrames. Here only the call is recorded.
                namespace["unique_id_checks"] = []
                namespace["require_unique_ids"] = lambda df, label: namespace["unique_id_checks"].append(label)
    return namespace, spark


def spark_session():
    """A local Spark session, or None when pyspark or a JVM is unavailable (the cell tests then skip)."""
    try:
        from pyspark.sql import SparkSession

        if shutil.which("java") is None:
            return None
        os.environ.setdefault("PYSPARK_PYTHON", sys.executable)  # workers must use this interpreter
        return (
            SparkSession.builder.master("local[1]")
            .appName("document-processing-notebook-test")
            .config("spark.ui.enabled", "false")
            .config("spark.sql.shuffle.partitions", "1")
            .config("spark.sql.warehouse.dir", tempfile.mkdtemp(prefix="notebook-test-warehouse-"))
            .getOrCreate()
        )
    except Exception:  # noqa: BLE001 - any failure to start Spark (missing or too-old JVM) means skip
        return None


def helpers():
    namespace = {}
    with patch.dict(sys.modules, fake_pyspark_modules()):
        exec(compile(CODE_CELLS[0], str(NOTEBOOK), "exec"), namespace)  # noqa: S102 - shipped file
    return namespace


BASE = {"output_catalog": "main", "output_schema": "docs_dev"}


class LayoutTest(unittest.TestCase):
    def test_cells_are_markdown_or_valid_python(self):
        self.assertTrue(TEXT.startswith(HEADER))
        for cell in CELLS:
            if cell.startswith("# MAGIC"):
                self.assertTrue(cell.startswith("# MAGIC %md"), cell[:40])
            else:
                ast.parse(cell)

    def test_starting_schema_is_a_field_map(self):
        schema = json.loads((ASSETS / "src" / "extraction_schema.json").read_text())
        self.assertTrue(all(isinstance(spec, dict) and "type" in spec for spec in schema.values()))
        helpers()["load_extraction_schema"](json.dumps(schema))

    def test_bundle_wires_dependency_and_runtime_schema_file(self):
        bundle = (ASSETS / "databricks.yml").read_text()
        self.assertEqual(bundle.count("notebook_path: ./src/process_documents.py"), 2)
        self.assertNotIn("ai_function_task", bundle)
        self.assertIn("depends_on:\n            - task_key: parse_documents", bundle)
        self.assertIn("schema_path: ${workspace.file_path}/src/extraction_schema.json", bundle)
        self.assertIn('parameters:\n        - name: full_refresh\n          default: "false"', bundle)
        self.assertEqual(bundle.count('full_refresh: "{{job.parameters.full_refresh}}"'), 2)
        self.assertNotIn("extraction_schema:", bundle)  # the schema is a file, not a deploy-time variable


class SchemaLoadingTest(unittest.TestCase):
    def test_field_map_round_trips_compactly(self):
        load = helpers()["load_extraction_schema"]
        text = '{"a": {"type": "string", "description": "it\'s a \\"quote\\""}}'
        self.assertEqual(json.loads(load(text)), json.loads(text))

    def test_list_of_names_is_allowed(self):
        self.assertEqual(helpers()["load_extraction_schema"]('["a", "b"]'), '["a","b"]')

    def test_rejects_json_schema_root_and_bad_shapes(self):
        load = helpers()["load_extraction_schema"]
        for bad in ('{"type": "object", "properties": {}}', "[]", "{}", '"x"', "[1]"):
            with self.assertRaises(ValueError, msg=bad):
                load(bad)

    def test_rejects_more_than_256_fields(self):
        load = helpers()["load_extraction_schema"]
        many = {f"f{i}": {"type": "string"} for i in range(257)}
        with self.assertRaisesRegex(ValueError, "257 fields"):
            load(json.dumps(many))
        load(json.dumps(dict(list(many.items())[:256])))

    def test_schema_larger_than_native_task_limit_is_accepted(self):
        load = helpers()["load_extraction_schema"]
        wide = {f"field_{i:03d}": {"type": "string", "description": "d" * 60} for i in range(200)}
        self.assertGreater(len(json.dumps(wide).encode()), 8 * 1024)
        self.assertEqual(json.loads(load(json.dumps(wide))), wide)


class OptionsTest(unittest.TestCase):
    @staticmethod
    def params(**overrides):
        return {
            "extract_version": "2.1",
            "instructions": "",
            "extract_mode": "",
            "enable_citations": "false",
            "enable_confidence_scores": "false",
            **overrides,
        }

    def test_defaults_bind_only_version(self):
        sql, values = helpers()["extract_options"](self.params())
        self.assertEqual(sql, "map('version', :version)")
        self.assertEqual(values, {"version": "2.1"})

    def test_instructions_are_bound_not_spliced(self):
        sql, values = helpers()["extract_options"](self.params(instructions="it's '); DROP TABLE x; --"))
        self.assertNotIn("DROP", sql)
        self.assertEqual(values["instructions"], "it's '); DROP TABLE x; --")

    def test_precision_citations_and_confidence_need_supported_values(self):
        extract_options = helpers()["extract_options"]
        sql, values = extract_options(
            self.params(extract_mode="precision", enable_citations="true", enable_confidence_scores="TRUE")
        )
        self.assertIn("'mode', :mode", sql)
        self.assertIn("'enableCitations', 'true'", sql)
        self.assertIn("'enableConfidenceScores', 'true'", sql)
        self.assertEqual(values["mode"], "precision")
        with self.assertRaisesRegex(ValueError, "requires extract_version 2.1"):
            extract_options(self.params(extract_version="2.0", enable_citations="true"))
        with self.assertRaisesRegex(ValueError, "extract_mode"):
            extract_options(self.params(extract_mode="fast"))

    def test_flags_must_be_true_or_false(self):
        namespace = helpers()
        for value, expected in (("true", True), ("FALSE", False), (" True ", True)):
            self.assertIs(namespace["parse_flag"](value, "flag"), expected)
        for bad in ("", "yes", "1", "ture", None):
            with self.assertRaisesRegex(ValueError, "must be 'true' or 'false'"):
                namespace["parse_flag"](bad, "flag")
        with self.assertRaisesRegex(ValueError, "enable_citations"):
            namespace["extract_options"](self.params(enable_citations="yes"))
        with self.assertRaisesRegex(ValueError, "enable_confidence_scores"):
            namespace["extract_options"](self.params(enable_confidence_scores=""))

    def test_instruction_length_limit(self):
        with self.assertRaisesRegex(ValueError, "20000"):
            helpers()["extract_options"](self.params(instructions="x" * 20001))


class SchemaPathTest(unittest.TestCase):
    def test_workspace_and_volume_paths(self):
        normalize = helpers()["normalized_file_path"]
        self.assertEqual(
            normalize("/Workspace/Users/a@example.com/wf/src/s.json", "p"),
            "/Workspace/Users/a@example.com/wf/src/s.json",
        )
        self.assertEqual(
            normalize("/Users/a@example.com/wf/src/s.json", "p"), "/Workspace/Users/a@example.com/wf/src/s.json"
        )
        self.assertEqual(normalize("/Shared/wf/s.json", "p"), "/Workspace/Shared/wf/s.json")
        self.assertEqual(normalize(" /Volumes/c/s/v/schema.json ", "p"), "/Volumes/c/s/v/schema.json")

    def test_other_paths_are_rejected(self):
        normalize = helpers()["normalized_file_path"]
        for bad in (
            "",
            None,
            "schema.json",
            "./src/schema.json",
            "dbfs:/x/schema.json",
            "/tmp/schema.json",
            "/Workspace/../etc/passwd",
            "/Volumes/c/s/../v/x.json",
        ):
            with self.assertRaises(ValueError, msg=bad):
                normalize(bad, "schema_path")


class IdentifierTest(unittest.TestCase):
    def test_names_are_validated_and_quoted(self):
        namespace = helpers()
        self.assertEqual(namespace["validated_name"]("main.docs.t1", "t", 3), "main.docs.t1")
        self.assertEqual(namespace["quoted"]("main.docs.t1"), "`main`.`docs`.`t1`")
        for bad in ("main.docs", "main.docs.t`; DROP", "a b.c.d", ""):
            with self.assertRaises(ValueError, msg=bad):
                namespace["validated_name"](bad, "t", 3)


class StageTest(unittest.TestCase):
    SCHEMA = json.dumps({"note": {"type": "string", "description": "has 'quotes' and \"doubles\""}})

    def extract_params(self, **overrides):
        return {
            **BASE,
            "stage": "extract",
            "source_table": "main.docs_dev.parsed_documents",
            "source_column": "response",
            "output_table": "extracted_fields",
            "instructions": "Be literal.",
            **overrides,
        }

    def test_extract_binds_schema_and_options_as_parameters(self):
        namespace, spark = run_notebook(self.extract_params(), schema_text=self.SCHEMA)
        self.assertEqual(namespace["opened"], ["/Workspace/Users/me/wf/src/extraction_schema.json"])
        (sql,) = spark.sql.call_args.args
        args = spark.sql.call_args.kwargs["args"]
        self.assertIn(
            "ai_extract(input_content, :schema, map('version', :version, 'instructions', :instructions))", sql
        )
        self.assertNotIn("quotes", sql)
        self.assertEqual(json.loads(args["schema"]), json.loads(self.SCHEMA))
        self.assertEqual(args["instructions"], "Be literal.")
        spark.table.assert_any_call("main.docs_dev.parsed_documents")

    def test_bad_schema_path_or_flag_fails_before_any_query(self):
        with self.assertRaisesRegex(ValueError, "schema_path"):
            run_notebook(self.extract_params(schema_path="relative.json"))
        with self.assertRaisesRegex(ValueError, "full_refresh"):
            run_notebook(self.extract_params(full_refresh="maybe"), schema_text=self.SCHEMA)
        with self.assertRaisesRegex(ValueError, "enable_citations"):
            run_notebook(self.extract_params(enable_citations="yes"), schema_text=self.SCHEMA)

    def test_variant_input_adds_parse_failure_rows_to_the_results(self):
        # Fake Spark: this only checks the wiring. The failure-row and filtering behavior is
        # exercised on real DataFrames in RealSparkTest.
        dtypes = [("id", "string"), ("modification_time", "timestamp"), ("response", "variant")]
        _, spark = run_notebook(self.extract_params(), schema_text=self.SCHEMA, source_dtypes=dtypes)
        self.assertTrue(spark.sql.return_value.unionByName.called)

    def test_text_input_adds_no_parse_failure_rows(self):
        dtypes = [("id", "string"), ("response", "string")]
        _, spark = run_notebook(self.extract_params(), schema_text=self.SCHEMA, source_dtypes=dtypes)
        self.assertFalse(spark.sql.return_value.unionByName.called)

    def test_table_sources_require_unique_ids_but_volumes_do_not(self):
        namespace, _ = run_notebook(self.extract_params(), schema_text=self.SCHEMA)
        self.assertEqual(namespace["unique_id_checks"], ["source_table"])
        namespace, _ = run_notebook(
            {
                **BASE,
                "stage": "parse",
                "source_table": "main.docs.raw",
                "source_column": "bytes",
                "output_table": "parsed",
            }
        )
        self.assertEqual(namespace["unique_id_checks"], ["source_table"])
        namespace, _ = run_notebook(
            {**BASE, "stage": "parse", "source_volume_path": "/Volumes/c/s/v", "output_table": "parsed"}
        )
        self.assertEqual(namespace["unique_id_checks"], [])

    def test_extract_reads_schema_file_each_run(self):
        first = run_notebook(self.extract_params(), schema_text='{"a": {"type": "string"}}')[1]
        second = run_notebook(self.extract_params(), schema_text='{"b": {"type": "number"}}')[1]
        self.assertEqual(first.sql.call_args.kwargs["args"]["schema"], '{"a":{"type":"string"}}')
        self.assertEqual(second.sql.call_args.kwargs["args"]["schema"], '{"b":{"type":"number"}}')

    def test_parse_from_volume_reads_binary_files_without_sql_path(self):
        _, spark = run_notebook(
            {**BASE, "stage": "parse", "source_volume_path": "/Volumes/c/s/v/in's", "output_table": "parsed_documents"}
        )
        spark.read.format.assert_called_once_with("binaryFile")
        spark.read.format.return_value.option.assert_called_once_with("recursiveFileLookup", "true")
        (sql,) = spark.sql.call_args.args
        self.assertNotIn("/Volumes", sql)
        self.assertEqual(spark.sql.call_args.kwargs["args"], {"version": "2.0"})
        self.assertIn("ai_parse_document(content, map('version', :version))", sql)

    def test_parse_needs_exactly_one_source(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            run_notebook({**BASE, "stage": "parse", "output_table": "t"})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            run_notebook(
                {**BASE, "stage": "parse", "output_table": "t", "source_volume_path": "/v", "source_table": "a.b.c"}
            )

    def test_existing_output_is_merged_by_id_with_quoted_name(self):
        _, spark = run_notebook(self.extract_params(), schema_text=self.SCHEMA, existing_output=True)
        merge = spark.sql.call_args_list[-1].args[0]
        self.assertIn("MERGE INTO `main`.`docs_dev`.`extracted_fields`", merge)
        self.assertIn("ON target.id = source.id", merge)

    def test_bad_stage_or_output_name_fails_before_any_query(self):
        for params in (
            {**BASE, "stage": "load", "output_table": "t"},
            {**BASE, "stage": "parse", "output_table": "t; DROP", "source_volume_path": "/v"},
        ):
            with self.assertRaises(ValueError):
                run_notebook(params)


class RealSparkTest(unittest.TestCase):
    """The incremental and error-handling cells run against real local DataFrames."""

    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session()
        if cls.spark is None:
            raise unittest.SkipTest("pyspark and a JVM that it supports are not available")
        cls.tables = []

    @classmethod
    def tearDownClass(cls):
        for name in cls.tables:
            cls.spark.sql(f"DROP TABLE IF EXISTS {name}")

    def notebook(self, output_name, full_refresh=False):
        namespace = {"spark": self.spark, "output_name": output_name, "full_refresh": full_refresh}
        exec(compile(CODE_CELLS[0], str(NOTEBOOK), "exec"), namespace)  # noqa: S102 - shipped file
        cell = next(cell for cell in CODE_CELLS if "def pending_inputs" in cell)
        exec(compile(cell, str(NOTEBOOK), "exec"), namespace)  # noqa: S102 - shipped file
        return namespace

    def written(self, name, rows, schema="id string, modification_time timestamp, response string"):
        self.spark.createDataFrame(rows, schema).write.saveAsTable(name)
        self.tables.append(name)

    def pending_ids(self, namespace, rows, schema="id string, modification_time timestamp"):
        frame = self.spark.createDataFrame(rows, schema)
        return sorted(row["id"] for row in namespace["pending_inputs"](frame).collect())

    def test_first_run_processes_everything_then_repeat_processes_nothing(self):
        stamp = datetime(2026, 1, 1)
        rows = [("a", stamp), ("b", stamp)]
        namespace = self.notebook("nb_first_run_output")
        self.assertEqual(self.pending_ids(namespace, rows), ["a", "b"])
        self.written("nb_first_run_output", [("a", stamp, "r"), ("b", stamp, "r")])
        self.assertEqual(self.pending_ids(namespace, rows), [])

    def test_null_modification_time_does_not_rebill_every_run(self):
        rows = [("a", None), ("b", None)]
        self.written("nb_null_stamp_output", [("a", None, "r"), ("b", None, "r")])
        self.assertEqual(self.pending_ids(self.notebook("nb_null_stamp_output"), rows), [])
        self.assertEqual(self.pending_ids(self.notebook("nb_null_stamp_output"), rows + [("c", None)]), ["c"])

    def test_changed_modification_time_is_reprocessed(self):
        old, new = datetime(2026, 1, 1), datetime(2026, 2, 1)
        self.written("nb_changed_output", [("a", old, "r"), ("b", old, "r")])
        namespace = self.notebook("nb_changed_output")
        self.assertEqual(self.pending_ids(namespace, [("a", old), ("b", new)]), ["b"])

    def test_source_without_modification_time_matches_on_id_alone(self):
        self.written("nb_id_only_output", [("a", datetime(2026, 1, 1), "r")])
        namespace = self.notebook("nb_id_only_output")
        self.assertEqual(self.pending_ids(namespace, [("a",), ("b",)], schema="id string"), ["b"])

    def test_full_refresh_reprocesses_everything_even_when_written(self):
        stamp = datetime(2026, 1, 1)
        self.written("nb_refresh_output", [("a", stamp, "r")])
        self.assertEqual(self.pending_ids(self.notebook("nb_refresh_output"), [("a", stamp)]), [])
        refreshed = self.notebook("nb_refresh_output", full_refresh=True)
        self.assertEqual(self.pending_ids(refreshed, [("a", stamp)]), ["a"])

    def test_table_ids_must_be_unique_and_non_null(self):
        require = self.notebook("unused")["require_unique_ids"]
        require(self.spark.createDataFrame([("a",), ("b",)], "id string"), "source_table")
        for rows in ([("a",), ("a",)], [("a",), (None,)]):
            with self.assertRaisesRegex(ValueError, "unique, non-null"):
                require(self.spark.createDataFrame(rows, "id string"), "source_table")

    def parse_outputs(self, rows):
        """Parse-output rows as (id, modification_time, json text) with a VARIANT input_content column."""
        frame = self.spark.createDataFrame(rows, "id string, modification_time timestamp, raw string")
        return frame.selectExpr("id", "modification_time", "parse_json(raw) AS input_content")

    @staticmethod
    def collect(frame):
        return sorted(frame.collect(), key=lambda row: row["id"])

    PARSE_OK = '{"document": {}, "error_status": null}'
    PARSE_FAILED = '{"error_status": [{"error_message": "bad page", "page_id": 1}]}'

    def test_parse_failure_replaces_stale_extraction_success(self):
        t1, t2 = datetime(2026, 1, 1), datetime(2026, 2, 1)
        stale = '{"response": {"vendor": {"value": "Acme"}}, "error_message": null}'
        self.written("nb_stale_output", [("a", t1, stale), ("b", t1, stale)])
        candidates = self.parse_outputs([("a", t2, self.PARSE_FAILED), ("b", t1, self.PARSE_OK)])

        pending, failures = self.notebook("nb_stale_output")["plan_extract_inputs"](candidates, True)

        # b is unchanged and already extracted; a's new parse failed, so it is never sent to ai_extract.
        self.assertEqual([], pending.collect())
        (row,) = failures.selectExpr(
            "id",
            "modification_time",
            "CAST(variant_get(response, '$.error_message', 'variant') AS STRING) AS message",
            "CAST(variant_get(response, '$.response', 'variant') AS STRING) AS extracted",
            "CAST(response AS STRING) AS raw",
        ).collect()
        self.assertEqual(("a", t2), (row["id"], row["modification_time"]))
        self.assertTrue(row["message"].startswith("Parse failed, extraction skipped."))
        self.assertIn("bad page", row["message"])
        self.assertIsNone(row["extracted"])
        self.assertNotIn("Acme", row["raw"])

    def test_recorded_parse_failure_is_not_repeated_and_recovery_is_extracted(self):
        t2, t3 = datetime(2026, 2, 1), datetime(2026, 3, 1)
        self.written("nb_recorded_output", [("a", t2, "failure")])
        namespace = self.notebook("nb_recorded_output")
        pending, failures = namespace["plan_extract_inputs"](self.parse_outputs([("a", t2, self.PARSE_FAILED)]), True)
        self.assertEqual(([], []), (pending.collect(), failures.collect()))
        pending, failures = namespace["plan_extract_inputs"](self.parse_outputs([("a", t3, self.PARSE_OK)]), True)
        self.assertEqual(["a"], [row["id"] for row in pending.collect()])
        self.assertEqual([], failures.collect())

    def test_full_refresh_rewrites_failures_and_reextracts_successes(self):
        t1 = datetime(2026, 1, 1)
        self.written("nb_refresh_failures_output", [("a", t1, "old"), ("b", t1, "old")])
        candidates = self.parse_outputs([("a", t1, self.PARSE_FAILED), ("b", t1, self.PARSE_OK)])
        namespace = self.notebook("nb_refresh_failures_output", full_refresh=True)
        pending, failures = namespace["plan_extract_inputs"](candidates, True)
        self.assertEqual(["b"], [row["id"] for row in pending.collect()])
        self.assertEqual(["a"], [row["id"] for row in failures.collect()])

    def test_failure_rows_without_modification_time_have_no_such_column(self):
        candidates = self.parse_outputs([("a", None, self.PARSE_FAILED)]).drop("modification_time")
        _, failures = self.notebook("unused_failures_output")["plan_extract_inputs"](candidates, True)
        self.assertEqual(["id", "response"], failures.columns)

    def test_ids_are_validated_over_the_whole_source_before_filtering(self):
        t1 = datetime(2026, 1, 1)
        # Duplicates that the incremental filter would drop because they are already written.
        self.written("nb_dup_written_output", [("a", None, "r")])
        id_only = self.spark.createDataFrame([("a", "x"), ("a", "y")], "id string, input_content string")
        with self.assertRaisesRegex(ValueError, "unique, non-null"):
            self.notebook("nb_dup_written_output")["plan_extract_inputs"](id_only, False)
        # Duplicates among rows that the parse-failure filter would divert.
        two_failures = self.parse_outputs([("a", t1, self.PARSE_FAILED), ("a", t1, self.PARSE_FAILED)])
        with self.assertRaisesRegex(ValueError, "unique, non-null"):
            self.notebook("unused_dup_output")["plan_extract_inputs"](two_failures, True)
        with self.assertRaisesRegex(ValueError, "unique, non-null"):
            self.notebook("unused_dup_output")["plan_extract_inputs"](
                self.parse_outputs([(None, t1, self.PARSE_OK)]), True
            )

    def test_volume_documents_include_sub_folders_and_mixed_layouts(self):
        layouts = {
            "nested": ["a.bin", "sub/b.bin", "sub/deeper/c.bin"],
            "mixed with partition-style folders": ["a.bin", "sub/b.bin", "year=2026/d.bin"],
        }
        read = self.notebook("unused_volume_output")["read_volume_documents"]
        for name, files in layouts.items():
            with tempfile.TemporaryDirectory() as directory:
                for relative in files:
                    path = Path(directory) / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"document")
                frame = read(directory)
                found = sorted(row["id"].split(directory + "/")[1] for row in frame.collect())
                self.assertEqual(sorted(files), found, name)
                self.assertEqual(["id", "modification_time", "content"], frame.columns, name)

    def test_function_errors_are_counted_from_the_written_table(self):
        self.spark.sql(
            "CREATE TABLE nb_errors_output AS "
            "SELECT 'a' AS id, parse_json('{\"response\": {}, \"error_message\": null}') AS response "
            "UNION ALL SELECT 'b', parse_json('{\"error_message\": \"rate limited\"}')"
        )
        self.tables.append("nb_errors_output")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.notebook("nb_errors_output")["report_function_errors"]("error_message")
        self.assertIn("1 row(s) in nb_errors_output hold a function error", out.getvalue())
        self.assertIn("full_refresh=true", out.getvalue())


if __name__ == "__main__":
    unittest.main()
