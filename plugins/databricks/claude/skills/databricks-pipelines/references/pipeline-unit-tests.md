# Pipeline Unit Tests with `databricks pipelines test` (Beta)

Use this reference to write, configure, and run Python unit tests for a Spark Declarative Pipeline with the CLI.

**Beta.** Pipeline testing is in Beta. Without it, a test run fails with `PIPELINE_TEST_NOT_ENABLED`. A workspace admin can turn on **Pipelines Unit Testing** on the workspace Previews page when it is listed there. If it is not listed, or the error persists after it is on, contact your Databricks account team.

`databricks pipelines test` starts a **test-only update** on the pipeline's compute. Tests do not run on the local machine. A test-only update runs only the tests: it does not refresh the pipeline's published tables. Test updates are billed as normal pipeline updates.

---

## Requirements

- Databricks CLI v1.27.0 or above.
- `CAN RUN` permission (or higher) on the pipeline to run its tests. To change the `testing` block: `CAN EDIT` (or higher) for a pipeline in a workspace folder with **Jobs & Pipelines in folders** enabled; otherwise `CAN MANAGE` or `IS OWNER`.
- The pipeline's `run_as` identity is a user or a service principal, not a group. Tests run as this identity, not as the user who runs the command.
- The pipeline is triggered (`continuous: false`), not continuous.
- If the shared pipeline runs continuously (built-in continuous mode, or a continuous schedule on a `continuous: false` pipeline) or runs as a group, propose a separate test target that is triggered and runs as a user or a service principal; see [Separate test target](#separate-test-target). Do not change the shared pipeline, or pause its schedule, only to run tests; do it only if the user explicitly asks, and first read [continuous-pipeline.md](continuous-pipeline.md).
- The pipeline runs on Databricks Runtime 18.1 or above. Pipelines that run on Spark Connect, including pipelines configured with an environment version, cannot run tests.
- Tests are written in Python. They can test SQL pipelines.

### Separate test target

- **Ask first.** Name the target, the pipeline you would create, deploy, or run on it, and the changes the deploy applies (test updates use billed compute). Do it only after the user approves, unless they already asked for that target.
- **Deploy only to a verified test-only target.** Every resource and binding in the target's deployment must be dedicated to testing, with no automatic runs (no job or pipeline schedule or trigger). Its resolved workspace root, state, file, and artifact paths, and the sources its resources use (also with `workspace.sync_mode: in-place`), must not equal, contain, or sit inside any path of a shared deployment. Paths nested under the target's own root are expected.
- **How to check.** Read the resolved config with `databricks bundle validate --target <test-target> --output json`, and the deployed resources and bindings with `databricks bundle summary --target <test-target> --force-pull`. Do not infer isolation from the target name or from a value that is missing. If anything is shared or unknown, do not deploy or run.
- **Use the same target everywhere.** Pass `--target <test-target>` to every later project command, including `deploy`, `test`, `--no-wait`, and `--resume`. Without it, the default target is used.

## Step 1: Declare the tests in the pipeline

Add a `testing` block to the pipeline resource, at the same level as `libraries`:

```yaml
resources:
  pipelines:
    orders:
      name: Orders pipeline
      catalog: main
      schema: default
      libraries:
        - glob:
            include: ./transformations/**
      testing:
        sources:
          - glob:
              include: ./tests/**
        environment:
          dependencies:
            - -r ./tests/requirements.txt
```

- `testing.sources` lists the test files and folders. Each entry is a `glob` with an `include` path: a `.py` test file, or a folder followed by `/**`. Other wildcards are rejected.
- `testing.sources` must not overlap the pipeline's `libraries`. Keep tests in their own folder, such as `tests/`, and never add test files to `libraries`.
- `testing.environment.dependencies` (optional) lists packages that only the tests need. Each entry is a project folder (`--editable ./project`, optionally with an extra such as `--editable ./project[test]`), a requirements file (`-r ./tests/requirements.txt`), or a wheel file, in the workspace or a Unity Catalog volume. Package names, URLs, and other pip options are rejected. To use a package such as `faker`, list it in a requirements file and add that file with `-r`.
- Test dependencies are installed only for test-only updates, in addition to the pipeline's `environment`. They cannot conflict with packages in the pipeline's `environment` (`PIPELINE_TEST_DEPENDENCY_CONFLICT`).
- Relative paths are relative to the YAML file that defines them. In a bundle where the pipeline YAML is in `resources/`, a path is like `../src/<pipeline_folder>/tests/**`.

## Step 2: Write the tests

Start each test file with these imports, and call `TestPipeline.active()` once at module level:

```python
import pytest
from pyspark.pipelines.testing import TestPipeline, test_spark

test_pipeline = TestPipeline.active()
```

Each test takes the `test_spark` fixture as an argument. `test_spark` is a SparkSession that redirects reads and writes of tables referenced by name to a temporary test schema that Databricks manages. Mock every input by name, run the pipeline, check the status, then assert on the output tables:

```python
def test_orders_row_count(test_spark):
    # Mock the input table by name.
    test_spark.sql("""
        CREATE TABLE main.default.raw_orders AS
        SELECT * FROM VALUES (1, 10.0), (2, 20.0) AS t(order_id, amount)
    """)
    # Refresh only the selected table.
    status = test_pipeline.run(test_spark, set(["main.default.orders"]))
    assert status.is_success
    assert test_spark.table("main.default.orders").count() == 2
```

Mock data with SQL (as above) or with `createDataFrame`:

```python
df = test_spark.createDataFrame([(1, "value1"), (2, "value2")], schema=["id", "name"])
df.write.saveAsTable("catalog.schema.table_name")
```

### Testing API

| API | What it does |
|---|---|
| `TestPipeline.active()` | Returns the `TestPipeline` for the active pipeline, with its source code, configuration, and default catalog and schema. |
| `test_pipeline.run(test_spark, set([table_names]))` | Runs an update synchronously, refreshing only the selected tables, and returns a `TestUpdateStatus`. |
| `test_pipeline.run(test_spark)` | Runs all tables in the pipeline. |
| `status.is_success` | `True` if the update completed successfully. On failure, `status.error_message` and `status.error_class` describe it. |
| `status.event_log` | This run's event log as a DataFrame, or `None`. The `details` column is a raw JSON string. |
| `test_pipeline.event_log` | The event log of every run in the current test, as a DataFrame, or `None`. |
| `status.flow_info` | A dict keyed by flow name, with `records_written`, `duration`, and `recompute_type` for each non-view flow that ran. In a Unity Catalog pipeline, keys are fully qualified (`catalog.schema.flow_name`). |
| `mock_cloud_path(test_spark, cloud_path, mock_path)` | Redirects an Auto Loader source to mock files. See [Auto Loader sources](#auto-loader-sources). |

### Rules for `run()`

- Select only tables. Selecting a view fails with `INVALID_REFRESH_SELECTION.SELECTIVE_REFRESH_VIEW_NOT_SUPPORTED`.
- Also select every upstream materialized view or streaming table that a selected table reads. Otherwise, the downstream table fails because its source was not materialized in the test. For example, if `counts` reads `users`: `test_pipeline.run(test_spark, set(["catalog.schema.users", "catalog.schema.counts"]))`.
- Full refresh is not supported. A nonempty selection restricts the refresh to the selected tables. An empty set runs all tables, the same as passing no selection, so never pass a selection that can end up empty.
- Read the event log from `status.event_log` or `test_pipeline.event_log`, and check that it is not `None` before you query it. `status.flow_info` can be empty. Do not use the `event_log()` table-valued function in a test: it is not redirected and can return production data. To diagnose a failed update, read the event log before you assert `status.is_success`.

### Keep tests isolated

Isolation covers only operations that reference a table by name (`catalog.schema.table`). It applies to the test code and to all pipeline code that the selected tables run, including their upstream dependencies. These operations bypass isolation and act on real production systems:

- Reads and writes by path (`/Volumes/...`, `dbfs:/...`, `s3://...`, `abfss://...`).
- Reads from connectors, such as Kafka.
- Catalog, schema, permission, ownership, tag, and policy statements, including `CREATE`/`DROP`/`ALTER CATALOG`, `CREATE`/`DROP`/`ALTER SCHEMA` (including `SET MANAGED LOCATION`), `GRANT`/`REVOKE`, `ALTER ... OWNER TO`, `SET`/`UNSET TAGS`, and `CREATE`/`DROP POLICY`. Some forms are rejected in `test_spark`, but do not rely on that: keep them out of tests and out of the pipeline code the tests run.

So:

- Reference every table by name, and mock every input by name.
- Tables in the `samples` catalog (for example `samples.nyctaxi.trips`) cannot be mocked in a pipeline test. Do not write to `samples`. Tell the user that this input cannot be mocked, and that a test with mocked input needs the pipeline to read a table of their own. Change the pipeline's source only if the user asks.
- Do not select tables whose dependencies read by path, read from connectors, or write to external systems. Select only tables whose inputs are all mocked.
- Every run loads all of the pipeline's source files to build the graph, also when you select only some tables. So top-level code in any included file runs, even in a file that defines only tables you did not select. Before you call `run()`, check every pipeline source file, both its top-level code and every dataset function, also those of tables you did not select, for a write by path, a connector call, or another external call. These are not isolated, and selecting fewer tables does not make the run safe.
- Do not run `CREATE`, `REFRESH`, `ALTER`, or `DROP` on a materialized view or streaming table with `spark.sql` in a test: it is rejected. Define the dataset in the pipeline source and materialize it with `test_pipeline.run()`.
- Writing to a declared external pipeline sink in a test-only update is rejected (`PIPELINE_TEST_UNSUPPORTED_EXTERNAL_SINK_WRITE`).
- Mock data does not inherit row filters or column masks from the production tables it replaces.

Test tables go to a temporary schema that Databricks creates, manages, and drops after the run. You don't need the `CREATE SCHEMA` privilege for it. The `run_as` identity still needs the same catalog and schema access as for a regular update.

### Auto Loader sources

Table-name isolation does not cover Auto Loader (`cloudFiles`). To test an Auto Loader source, register the source path with `mock_cloud_path` before `run()`. It requires Databricks Runtime 18 LTS and above. On Databricks Runtime 18 LTS and above, an un-mocked Auto Loader read from an external cloud path outside a Unity Catalog volume fails the test, but an un-mocked read of a Unity Catalog volume path is not blocked and returns whatever that volume holds. On earlier runtimes, an un-mocked source can read real storage. Do not rely on the runtime to catch a source you did not mock: the redirect and the block on un-mocked reads are switched on together, so where `mock_cloud_path` is unavailable, the block is off too. Register every Auto Loader source the selected tables read, including Unity Catalog volume paths, and run those tables only if every registration succeeds.

```python
from pyspark.pipelines.testing import TestPipeline, test_spark, mock_cloud_path

test_pipeline = TestPipeline.active()

def test_customers_bronze_ingests_mock_files(test_spark):
    mock_cloud_path(
        test_spark,
        "s3://prod-bucket/raw/customers/",
        "/Volumes/catalog/schema/fixtures/customers/",
    )
    status = test_pipeline.run(test_spark, set(["catalog.schema.customers_bronze"]))
    assert status.is_success
    assert test_spark.table("catalog.schema.customers_bronze").count() == 4
```

- Call it on `test_spark`. `mock_path` is a Unity Catalog volume directory or a `/Workspace` directory of fixture files (copied into a managed volume for the test).
- `cloud_path` must match the whole path string the source reads (a single trailing slash is normalized). It is not a glob or a prefix. If the source path has a glob, register that exact string, and put only the files the glob would match in the mock directory.
- It redirects only Auto Loader reads: `spark.readStream.format("cloudFiles")`, `read_files`, `cloud_files`, and `cloud_files_snapshot`. It does not redirect other reads, such as `spark.read.json("s3://...")`, or writes.
- A mocked read fails if the source uses notification credentials, `cloudFiles.useNotifications`, `cloudFiles.useManagedFileEvents`, or a `cloudFiles.schemaLocation` or `checkpointLocation` on an external cloud path.
- `mock_cloud_path` fails with `MOCK_CLOUD_PATH_UNAVAILABLE` on runtimes before 18 LTS or when it is not called on `test_spark`. If it fails, do not run that table.

## Step 3: Deploy

The command runs the tests and pipeline code that were last deployed, not local files, so a change to the tests, the pipeline code, or the `testing` block needs a deploy first.

- Deploying applies new configuration. Show the user the target and the changes, and deploy only if they asked for it or approve. A request to run tests alone does not authorize a deploy.
- Pass the target you test with `--target`, and pass the same target to every later project command.

```bash
databricks pipelines deploy --target <test-target>
```

`databricks bundle deploy --target <test-target>` also works.

## Step 4: Run the tests

Pick the one command that fits; the examples are alternatives, not steps. In a project, every command takes the `--target <test-target>` you deployed with.

```bash
# All tests of the only pipeline in the project
databricks pipelines test --target <test-target>

# All tests of one pipeline (pass the resource key, not the display name)
databricks pipelines test orders --target <test-target>

# Select a folder, a file, or a pytest test ID (within testing.sources)
databricks pipelines test orders tests/test_customers.py tests/test_orders.py::test_backfill --target <test-target>

# Filter by name or marker: only -k and -m, each value in its own --pytest-arg
databricks pipelines test orders --target <test-target> --pytest-arg=-k --pytest-arg='orders and not slow' --pytest-arg=-m --pytest-arg=smoke

# Write a JUnit XML report
databricks pipelines test orders --target <test-target> --junit-xml results.xml

# Outside a project: relative paths are relative to the pipeline's root path
databricks pipelines test --pipeline-id <pipeline-id> tests/test_orders.py
```

- In a project, a relative path is a local path, relative to the working directory, and is converted to its deployed workspace path. Paths that start with `/` are workspace paths. With test selections, pass the pipeline key first.
- `--pytest-arg` accepts only `-k` and `-m`. Pass the option and its value in two `--pytest-arg` flags. Other pytest options are rejected.
- `--junit-xml` cannot be combined with `--no-wait`. The report is replaced on every exit, except when a flag cannot be parsed. An incomplete run, a run without tests, or a timeout adds a failing entry that names the cause.
- `--timeout` (for example `30m`) and Ctrl+C stop waiting, but the update keeps running. The command prints the `--resume` command to read the results later.
- To start without waiting and read the results later: `databricks pipelines test orders --target <test-target> --no-wait`, then `databricks pipelines test orders --target <test-target> --resume <update-id>`. `--no-wait` cannot be combined with `--resume` or `--timeout`. `--resume` cannot be combined with test selections or `--pytest-arg`.
- To stop a test update you started: `databricks pipelines stop <pipeline-id>`. Use the pipeline ID that `databricks pipelines test` printed (`Pipeline: orders (<pipeline-id>)`), not a pipeline key, which can resolve to another target. Run this command and both checks below in the same workspace as the test: the same profile, and in a project the same `--target <test-target>`. It stops whichever update is active on that pipeline, so run it only when the user explicitly asks, and only after you confirm, immediately before you stop it, that the active update is that test update: the latest update from `databricks pipelines list-updates <pipeline-id> --max-results 1` must have the update ID that `databricks pipelines test` printed, and `databricks pipelines get-update <pipeline-id> <update-id>` must show it is still active (not `COMPLETED`, `FAILED`, or `CANCELED`). Never stop a different, unknown, or finished update. The checks and the stop are not atomic: if another update could start in between (for example a scheduled refresh), wait for the test update to finish instead. Tests that are already running can keep running for a few minutes, until the compute shuts down.
- One update at a time: a test-only update does not start while the pipeline has an active update, and a pipeline update does not start while a test run is active.
- `--output json` is not supported.

### Exit codes

The command exits with code `0` only if at least one test was collected and no test failed or errored. A run whose tests were all skipped succeeds. Otherwise it exits with code `1`, including when:

- A test fails or errors.
- No tests are collected.
- The update fails, is canceled, or ends before all results are received (`RUN INCOMPLETE`).
- The update does not start, for example because another update is active or the pipeline has no `testing.sources`.

With `--no-wait`, exit code `0` means only that the update started.

## Run tests in CI/CD

Deploy to a test target, run the tests, and publish the JUnit report. Authenticate the CI job as a service principal.

```bash
databricks bundle deploy --target ci && \
  databricks pipelines test orders --target ci --timeout 45m --junit-xml test-results.xml
```

- `&&` runs the tests only after the deploy succeeds. Let a nonzero exit fail the job.
- The command writes the JUnit report also when tests fail or the run times out, so publish it even when the step fails. If the deploy failed, the tests did not run: do not publish an older report in its place.

`TestPipeline` tests run on the pipeline's compute, not on the local machine. To leave them out of local `pytest` runs, pass their folder to `pytest` with `--ignore`, for example `pytest --ignore=src/<pipeline_folder>/tests`.

## Troubleshooting

| Error | Fix |
|---|---|
| `PIPELINE_TEST_NOT_ENABLED` | Pipeline testing is not enabled. A workspace admin can turn on **Pipelines Unit Testing** on the workspace Previews page. If it is not listed, or the error persists after it is on, the user must contact their Databricks account team. |
| `PIPELINE_TEST_NO_TESTS_COLLECTED` / `PIPELINE_TEST_NO_TESTS_COLLECTED_FROM_PATHS` | Make sure the files under `testing.sources` (and any selected path or `-k`/`-m` filter) define `test_*` functions and import without errors. |
| `The pipeline has no test sources. ...` | Add the `testing` block, then deploy. |
| `PIPELINE_TEST_SOURCES_OVERLAP_LIBRARIES` | Move the tests to a folder that is not in `libraries`, such as `tests/**`. |
| `PIPELINE_TEST_CONTINUOUS_NOT_SUPPORTED` | Propose a separate triggered test target, and use it only after the user approves (see [Separate test target](#separate-test-target)). Do not deploy `continuous: false` to a shared pipeline only to run tests: in built-in continuous mode it cancels the active update. If the user explicitly wants to change the shared pipeline, first read [continuous-pipeline.md](continuous-pipeline.md). |
| `An active update '<id>' already exists ...` | The tests did not start. On a shared pipeline, the active update can be a scheduled refresh. Wait for it to finish, or propose a separate test target and use it only after the user approves (see [Separate test target](#separate-test-target)). `databricks pipelines stop` stops the pipeline's active update, whichever it is, and this one is not your test. Stop it only if the user explicitly asks to interrupt that update, named by its update ID from the error. Use the pipeline ID from the error, not a pipeline key, for the checks and for `databricks pipelines stop <pipeline-id>`, in the same workspace (same profile, and in a project the same `--target`). That ID can change while you wait, so immediately before you stop, recheck with `databricks pipelines list-updates <pipeline-id> --max-results 1` and `databricks pipelines get-update <pipeline-id> <update-id>` that the same update is still the latest and still active. If it changed, finished, another update could take over, or you cannot tell, wait instead of stopping it. |
| `unsupported pytest argument "-x" ...` | Remove the option. Only `-k` and `-m` are supported. |
| `pytest argument "-korders" must be split ...` | Pass the option and its value in two `--pytest-arg` flags. |
| `-k is a pytest argument: pass pytest arguments with --pytest-arg ...` | Pass pytest options with `--pytest-arg`, not as CLI flags or after `--`. |
| `"tests/test_orders.py" is not a pipeline in this bundle ...` | Pass the pipeline key before the test selections. |
| `the pipeline has no root_path; use an absolute workspace path ...` | With `--pipeline-id`, select tests by absolute workspace path. |
| `A test-only update can't run as a group.` | Propose a separate test target whose `run_as` is a user or a service principal, and use it only after the user approves (see [Separate test target](#separate-test-target)). Do not change `run_as` on a shared pipeline only to run tests: it changes the identity of every later update and the owner of its Unity Catalog tables, and it can interrupt an active update. |

With `workspace.sync_mode: immutable`, you cannot select tests by local path: run all tests, or select tests by absolute workspace path.
