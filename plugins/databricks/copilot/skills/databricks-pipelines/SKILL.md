---
name: "databricks-pipelines"
description: "Spark Declarative Pipelines (formerly DLT) in Python or SQL: streaming tables, materialized views, expectations, Auto CDC, Auto Loader, pipeline settings, continuous mode through Jobs schedules, run-as, parameters, rewind, sinks, ForEachBatch, append flows, cluster keys, streaming state, dedup and windowed aggregations, and migration from legacy DLT. Also file ingestion from volumes, cloud storage, SFTP, Google Drive, SharePoint or OneDrive; document parsing; run history and health; debugging failed, slow or flaky updates; dbt or Informatica migration; authoring, deploying, verifying and publishing community connectors; Python unit tests and notebook refactoring."
compatibility: "Requires databricks CLI (>= v1.0.0)"
metadata:
  version: "0.4.10"
parent: "databricks-core"
---

# Spark Declarative Pipelines

Core syntax and rules for writing Spark Declarative Pipelines datasets.

For run history, recent runs, health, or a description of a deployed pipeline, show [Run history](references/pipeline-history.md). For failures, show it before [diagnosis](references/pipeline-debugging.md). Skip it for graph-only, authoring, execution, or single-update status requests.

**Previewing proposed output** — When the user wants to see what a dataset would look like before a run or after an edit, including SQL or Python pasted in chat, use the [projected preview](references/table-preview.md#projected-preview) on every turn. Follow the reference example and pass all inputs as JSON on stdin using a quoted heredoc.

```sh
python3 "<skill-directory>/references/table-preview.py" --projected --output markdown
```

It formats examples without executing pipeline code or querying data. Return its Markdown verbatim, keeping the `##` heading outside the fenced table. For published rows, follow the existing data preview below.

## Decision Tree

Use this tree to choose the dataset type first, then layer on applicable features. Multiple features can apply to the same dataset — e.g., a Streaming Table can use Auto Loader for ingestion, Append Flows for fan-in, and Expectations for data quality.

```
User request → What kind of output?
├── Intermediate/reusable logic (not persisted) → Temporary View (default)
│   ├── Preprocessing/filtering before Auto CDC → Temporary View feeding CDC flow
│   ├── Shared intermediate streaming logic reused by multiple downstream tables
│   ├── Pipeline-private helper logic (not published to catalog)
│   ├── Expensive intermediate that is reused across refreshes → Private ST/MV (materialized but pipeline-scoped)
│   └── Published to UC for external queries → Persistent View (SQL only)
├── Persisted dataset
│   ├── Source is a periodic complete snapshot that must be diffed by key → Streaming Table + Auto CDC FROM SNAPSHOT
│   ├── Source is streaming/incremental/continuously growing → Streaming Table
│   │   ├── File ingestion (cloud storage, Volumes) → Auto Loader (see file-ingestion-and-processing skill)
│   │   ├── Message bus (Kafka, Kinesis, Pub/Sub, Pulsar, Event Hubs) → streaming source read
│   │   ├── Existing streaming/Delta table → streaming read from table
│   │   ├── CDC / upserts / track changes / keep latest per key / SCD → AUTO CDC for owned targets; external upserts → ForEachBatch Sink.
│   │   ├── Source rows carry two timestamps with different semantic meaning — one for when the fact holds in the domain, the other for when the system learned or recorded it (e.g. effective_at + ingested_at, trade date + booking date, observation time + chart-entry time) → Auto CDC STORED AS BITEMPORAL; read references/auto-cdc-python.md or references/auto-cdc-sql.md first.
│   │   ├── Multiple sources into one table → Append Flows (NOT union)
│   │   ├── Historical backfill + live stream → one-time Append Flow + regular flow
│   │   ├── Recompute/overwrite a bounded window or partition each run (late-arriving within a known lookback, rolling last-N-days aggregate, partition overwrite, scheduled re-runs) → REPLACE WHERE flow (NOT a Materialized View, plain streaming table, or full recompute)
│   │   ├── Streaming source re-emits all rows for a key and the latest should replace the old per key (re-ingesting mutable files, keyed in-place updates) → REPLACE USING flow (NOT Auto CDC, which is for change events/SCD; NOT REPLACE WHERE, which overwrites a predicate window not a key)
│   │   └── Windowed aggregation with watermark → stateful streaming
│   └── Source is batch/historical/full scan → Materialized View
│       ├── Aggregation/join across full dataset (GROUP BY, SUM, COUNT, etc.)
│       ├── Gold layer aggregation from streaming table → MV with batch read (spark.read / no STREAM)
│       ├── JDBC/Federation/external batch sources
│       └── Small static file load (reference data, no streaming read)
├── Output to a target the pipeline does NOT own (external / pre-existing / managed elsewhere) → Sink (Python only, primary even if the user asked for SQL)
│   ├── External or pre-existing Delta table NOT owned by this pipeline → Sink with format="delta" (streaming tables/MVs are for tables this pipeline owns and manages — including ones it already created and refreshes each run — but they cannot write into a table owned outside the pipeline)
│   ├── Kafka / Event Hubs → Sink with format="kafka" + @dp.append_flow(target="sink_name")
│   ├── Custom destination not natively supported → Sink with custom format
│   ├── Custom merge/upsert into an existing/external table → ForEachBatch Sink, NOT Auto CDC
│   └── Multiple destinations per batch → ForEachBatch Sink
└── Data quality constraints → Expectations (on any dataset type)
```

## Common Traps

- **Changing dataset type (ST↔MV):** Read [changing-dataset-type](references/changing-dataset-type.md) BEFORE edits or commands. Create a NEW dataset name and repoint ALL downstream references; never convert in place. Full refresh cannot fix this. The platform's "drop first" message is a manual workaround; offer dropping only as a follow-up. A green dry run does not prove rewiring.
- **SCD Type 2 queries:** Use validity columns `__START_AT` / `__END_AT`, not invented names. Point-in-time predicate: `__START_AT <= t AND (__END_AT > t OR __END_AT IS NULL)`; temporal joins also match the key and use the event date as `t`. See references/auto-cdc-sql.md.
- **UNRESOLVED_COLUMN / UNRESOLVED_COLUMN.WITH_SUGGESTION:** Verify upstream columns. For Auto Loader, verify its schema includes them (e.g., via `cloudFiles.schemaHints` / `schemaHints`); read [auto-loader-schema](references/auto-loader-schema.md).
- **Existing ST column add/drop/rename/widen, DELTA_MERGE_INCOMPATIBLE_DATATYPE or DELTA_FAILED_TO_MERGE_FIELDS:** Read [streaming-table-schema-evolution](references/streaming-table-schema-evolution.md) before answering; `ALTER TABLE` is Beta with prerequisites.
- **Resizing an existing stateful flow:** Set `spark.sql.streaming.stateStore.partitions` (not `spark.sql.shuffle.partitions`); no full refresh. See [streaming-table-python](references/streaming-table-python.md).
- **SQL parameters (DBR 17.0+):** Read [parameters-sql](references/parameters-sql.md) before writing. Use `:name` for values that vary across updates, not hardcoding or legacy `${name}`. Values are `STRING`: cast at use; identifiers need `IDENTIFIER()`.
- **Recommend one approach.** Omit anti-patterns and inferior alternatives; mention alternatives only for viable trade-offs.

## Publishing Modes

Pipelines publish to the default catalog/schema in their settings.

- Use dataset-only names for pipeline reads/definitions unless existing code or the user requests qualification.
- `catalog.schema.table` publishes a **pipeline-owned** dataset elsewhere; no sink needed. **External, pre-existing, or separately managed targets require a Python sink**, even if the user requested SQL.

## Comprehensive API Reference

**MANDATORY:** Before implementing, editing, or suggesting feature code, read its linked skill and these required companion skills:

- **Auto Loader, Auto CDC, sinks** → also read the streaming-table skill: Auto Loader/CDC target streaming tables; sinks use streaming append flows.
- **Auto Loader** → also read the matching format options `references/auto-loader-options-{csv,json,avro,parquet,xml,text,orc}.md`. For schema inference/evolution, hints, rescued data, partition inference or type widening, read [schema](references/auto-loader-schema.md).
- **Expectations** → also read the target dataset's definition skill for constraint placement.
- **Kafka / Event Hubs sources** → also read authentication: [Python](references/kafka-auth-python.md) or [SQL](references/kafka-auth-sql.md) (SASL, MSK IAM, Entra ID, GCP OAuth; shaded class names required).
  - Confluent Schema Registry Avro → read [Kafka deserialization](references/kafka-deserialization-python.md), **Python only**. For SQL pipelines, explain the limitation and recommend switching to Python.
  - JSON/Avro without Schema Registry, or Protobuf → [Python](references/deserialization-python.md) or [SQL](references/deserialization-sql.md), matching the pipeline language.
- **Real-Time Mode** → read [reference](references/real-time-mode-sdp.md). Only for explicitly requested operational sub-second latency; requires continuous mode + a real-time update flow.

### Feature references

| Feature | Python | SQL |
|---|---|---|
| Streaming tables; explicit targets; append and one-time backfill flows; skip upstream change commits | [Python](references/streaming-table-python.md) | [SQL](references/streaming-table-sql.md) |
| Materialized views; manual/auto liquid clustering, partitioning, table properties, explicit schemas, generated columns, row filters and column masks (Public Preview), private datasets | [Python](references/materialized-view-python.md) | [SQL](references/materialized-view-sql.md) |
| Temporary views | [Python](references/temporary-view-python.md) | [SQL](references/temporary-view-sql.md) |
| Persistent UC views | Unsupported | [SQL](references/view-sql.md) |
| Delta/Kafka/Event Hubs/custom sinks | [Python](references/sink-python.md) | Unsupported |
| ForEachBatch sinks | [Python](references/foreach-batch-sink-python.md) | Unsupported |
| Auto CDC from a stream | [Python](references/auto-cdc-python.md) | [SQL](references/auto-cdc-sql.md) |
| Auto CDC from periodic snapshots | [Python](references/auto-cdc-from-snapshot-python.md) | [SQL](references/auto-cdc-from-snapshot.md) |
| Expectations: warn, drop, fail; individual or multiple constraints | [Python](references/expectations-python.md) | [SQL](references/expectations-sql.md) |
| Auto Loader | [Python](references/auto-loader-python.md) | [SQL](references/auto-loader-sql.md) |
| Kafka/Event Hubs sources | [Python](references/kafka-streaming-python.md) | [SQL](references/kafka-streaming-sql.md) |
| Kinesis sources | [Python](references/kinesis-streaming-python.md) | [SQL](references/kinesis-streaming-sql.md) |
| Payload deserialization (JSON/Avro/Protobuf) | [Python](references/deserialization-python.md) | [SQL](references/deserialization-sql.md) |

- **REPLACE WHERE**: overwrite a bounded window/partition each run, such as a rolling lookback. Read [Python](references/replace-where-flow-python.md) or [SQL](references/replace-where-flow-sql.md).
- **REPLACE USING**: streaming keyed replacement of full rows with a required sequencing column. Read [Python](references/replace-using-flow-python.md) or [SQL](references/replace-using-flow-sql.md).

### Reads and compatibility

- Pipeline batch reads: `spark.read.table("name")` / `SELECT ... FROM name`; streaming reads: `spark.readStream.table("name")` / `SELECT ... FROM STREAM name`.
- Pub/Sub and Pulsar sources: use `spark.readStream.format("pubsub")` or `spark.readStream.format("pulsar")`; SQL uses `STREAM read_pubsub(...)` or `STREAM read_pulsar(...)`.
- JDBC/Federation are batch sources; Python uses `spark.read.format("postgresql")` etc. and SQL references the federation catalog.
- Static files: `spark.read.format(...).load(...)` / `read_files(...)` without `STREAM`.
- Custom data sources are Python-only: `spark.read[Stream].format("custom")`.
- Prefer `from pyspark import pipelines as dp` for new Python. Preserve existing `dlt` imports. Prefer `spark.read.table` / `spark.readStream.table` over legacy `dp.read`, `dlt.read`, and their streaming variants.
- Never use `LIVE.` references or legacy `CREATE LIVE TABLE` / `CREATE LIVE VIEW` syntax; use current dataset definitions.

## Performance

- [Performance tuning](references/performance-tuning.md) - Cluster key selection by layer, streaming state size
- **Making a materialized view with more than 3 joins incremental** → [decompose-materialized-view-python](references/decompose-materialized-view-python.md) (Python) or [decompose-materialized-view-sql](references/decompose-materialized-view-sql.md) (SQL)

## Language-specific guides

- Before writing Python, first read [Python basics](references/python-basics.md): decorators, functions, and critical rules.
- Before writing SQL, first read [SQL basics](references/sql-basics.md): statements and critical rules.

## Running the pipeline

- Dry run is a faster way to confirm the correctness of the pipeline code
- Full refresh is the most expensive and dangerous option and can lead to data loss; use it only when really necessary, and always as a follow-up the user must explicitly select.
- To perform a rewind pipeline operation, first read [rewind-pipeline](references/rewind-pipeline.md).
- To refresh or reset-and-refresh a single flow of a table (rather than the whole table), first read [flow-reset-refresh](references/flow-reset-refresh.md). Resetting a flow cannot be undone; like a full refresh, the user must explicitly select it.

## Pipeline Settings

- To answer questions about or change pipeline settings, read [pipeline-settings.md](references/pipeline-settings.md) first.
- **Make a pipeline continuous / always-on / "run continuously", or set its maintenance window** → do NOT just set `continuous: true`; read [continuous-pipeline.md](references/continuous-pipeline.md) first, as the mechanism depends on flags and the pipeline's current mode.

## Preview a pipeline input or output

**For published data, run the renderer below, including on follow-up turns.** Resolve the input or output table or view from the pipeline context. Use `uv run python` in a managed uv environment, otherwise `python3`.

```sh
<python> <skill-directory>/references/table-preview.py <catalog.schema.table> --profile <profile>
```

**The renderer prints the final answer.** Copy its entire output into one fenced `text` block. Preserve the column grid, sample rows (five by default), spacing and final limit hint. Do not convert it to a Markdown table or substitute a SQL query. See [Table preview](references/table-preview.md) for schema-only requests, custom limits and JSON.

Use the data discovery skill for discovery, analysis, filters or SQL generation, and the Unity Catalog skill for permissions.

## Related skills

- [community-connectors](references/community-connectors.md) — Author connectors. Before deployment or correctness advice, read [pipeline setup](references/community-connectors/pipeline.md). For publishing (including `community-connector publish`) or wheel/import errors, read [publishing](references/community-connectors/publishing.md).
- [file-ingestion-and-processing](references/file-ingestion-and-processing.md) — Ingest files from volumes, cloud storage, SFTP, Google Drive, SharePoint, or OneDrive and parse documents.
- [migrate-to-sdp](references/migrate-to-sdp.md) — Migrate a dbt or Informatica ETL project to Spark Declarative Pipelines.
- [pipeline-debugging](references/pipeline-debugging.md) — Diagnose failed, slow, or flaky pipeline updates and materialized-view incrementalization.
- [writing-unit-tests](references/writing-unit-tests.md) — Write Python unit tests or refactor notebook code into importable, tested modules.

## CLI workflows

- [HTML/SVG Snapshot](references/pipeline-visualization-html-artifact.md)
- [Migration Guide: DLT → SDP](references/dlt-migration.md)
- [Pipeline Unit Tests with `databricks pipelines test` (Beta)](references/pipeline-unit-tests.md)
- [Pipeline Visualization](references/pipeline-visualization.md)
- [Project Initialization with DAB](references/project-initialization.md)
- [Querying SCD Type 2 Tables](references/scd-2-querying.md)
- [Rapid Iteration with CLI (no DAB)](references/rapid-iteration.md)
- [Run history](references/pipeline-history.md)
- [Table preview](references/table-preview.md)
- [pipeline-graph-renderer](references/pipeline-graph-renderer.py)
- [pipeline-graph-svg](references/pipeline-graph-svg.py)
- [pipeline-history](references/pipeline-history.py)
- [table-preview](references/table-preview.py)
