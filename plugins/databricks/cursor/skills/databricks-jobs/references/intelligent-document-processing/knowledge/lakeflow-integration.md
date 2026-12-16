# Map IDP to Lakeflow

Use the platform skills for task configuration and operations; this file owns the IDP topology and row routing:

- Read `../../../SKILL.md` for Job settings, task changes, and Job creation or updates.
- Read `../../../tasks/ai-function.md` for Document Parsing, Classification, and AI Function task (`ai_extract`), including input keys and managed execution.
- Read `../../../tasks/pipeline.md` and `databricks-pipelines` for class routing and downstream structured-data processing. For snapshot routing, also read `databricks-pipelines` and `../examples/routing-by-class.md` of this skill.
- Use `databricks-ai-functions` and function references only for direct SQL exploration or result shapes.

Preserve working stages outside the request. The scope rules in `../../intelligent-document-processing.md` apply to existing Jobs; the structure below is for a new Job or Full redesign. Use `../recipes/implement-job.md` after plan approval for editor handoffs and validation on the configured compute.

## Structure a new IDP Job

For a new IDP Job or Full redesign:

- Run each selected AI function in its own `ai_function_task`. Document Parsing can read a volume; chain Classification or an AI Function task (`ai_extract`) to it using `delta_table.table_name: "{{tasks.<parse_task_key>.output.table_name}}"`, `input_column: "response"`, and `depends_on`. Use the AI function task reference for the complete configuration, including generated output names. An AI Function task (`ai_extract`) reads parsed content, not the classification result.
- Set explicit dependencies and durable output destinations. Configure task connections with output references before the first run, then validate schemas and sample rows after execution. AI function task outputs use `id` (or the merge keys) plus VARIANT `response` and `error` columns; each row sets one of them. A downstream task chained to an output also receives its failed rows, whose `response` is null, so check upstream `error` and route failed rows through the failure path before treating downstream results as complete. Verify source-version identity and error fields rather than assuming the original input columns pass through.
- When changing an existing Job whose upstream outputs were written before the `response`/`error` columns, reprocess those outputs first and confirm `response` or `error` is populated on every row before switching downstream `input_column` to `response`. Rows not yet reprocessed keep their payload only in `result`.
- For class-specific extraction, add a **Route by type — Spark Declarative Pipeline** task (`pipeline_task`) after Document Parsing and Classification. Use AUTO CDC FROM SNAPSHOT to maintain a persistent streaming input table per extraction case. Each AI Function task (`ai_extract`) depends on this routing task and reads its class's table.
- Use AI Function task (`ai_extract`) output tables as the final deliverable by default. Their identity, `response`, and `error` columns can be consumed directly; a request for structured tables or future downstream analysis does not require flattening or another publishing task. Add further processing only for an explicit user request or a concrete consumer contract that AI function task results cannot satisfy.
- Run the routing pipeline in triggered mode so its update completes before extraction starts. Retain its tables and processing state across Job runs; incremental processing does not require an always-running continuous pipeline. Keep `full_refresh` false or omitted during normal runs.
- Give each Spark Declarative Pipeline task at most 1 retry (`max_retries` 1); fix deterministic failures before running it again.

## Optional processing after extraction

When required, choose the smallest suitable operation for projection, normalization, association, business validation, deduplication, or human-review routing. A simple projection can be a view; it does not automatically require a pipeline. If a Spark Declarative Pipeline is needed, keep it separate from the routing pipeline: routing produces extraction inputs, while downstream processing consumes extraction outputs. Inspect AI function task result envelopes using the Jobs reference before selecting field and error paths.

Use atomic or declarative output writes. Do not delete valid output in one statement and replace it with a separate insert or merge that might fail. Test that a failed replacement preserves the last valid output.

## Route classified rows before extraction

AI function table inputs accept `table_name`, `input_column`, and `merge_key_columns`; they have no row filter. Classification writes labels to one result table and does not carry the parsed document into the next task. An if/else task makes one decision per Job run, so it cannot split a mixed batch by document label.

Task output references select the upstream table; they do not perform this join or row filtering. For a single extraction schema, chain an AI Function task (`ai_extract`) directly to Document Parsing without adding a routing pipeline.

The routing pipeline joins classifications to parsed content by their verified processing-unit and source-version key (`id` when both outputs preserve it). Inspect the `response` column first; for single-label classification, the label is at `response:response[0].value`. Preserve the parsed content as the extraction input, not the classification response. The example serializes parsed `response` to JSON text in `content`, matching the AI function task's VARIANT-to-text conversion. All AI calls stay in AI function tasks.

Keep routed tables stable and update only changed source versions or classifications. For this current-state routing, let Databricks manage reconciliation:

1. Read complete current snapshots of both AI function task outputs with `spark.read.table`, join matching content and labels, and define a temporary snapshot view per class. Require one row per non-null key. A snapshot must contain all current members of that class, not just this run's changes or a sample: absence means deletion.
2. Create each persistent streaming target with `delta.enableChangeDataFeed = true`. Populate it using `dp.create_auto_cdc_from_snapshot_flow`, the verified keys, and `stored_as_scd_type=1`. Databricks infers inserts, changed rows, and deletions. Do not add handwritten MERGE/comparison logic or a previous-label history table for this pattern.
3. Compare only document identity, content, and any required source version. Keep run timestamps, classification rationales, and other incidental metadata out of route snapshots so they cannot trigger unnecessary extraction. A class change removes the row from its old route and adds it to the new one.
4. Configure each extraction task with explicit `merge_key_columns` (for the example, `["id"]`) and the routed content column. CDF lets the AI function task ingest changes; its own reconciliation removes extraction results when input rows are deleted. Do not write custom cleanup against AI Function task (`ai_extract`) outputs.

Create routing tables once and reuse them. Generated output table names are also stable for the same Job and task; task output references do not create a new table per run. Recreating routed tables, changing source names, or resetting pipeline state can cause reprocessing. A streaming table alone does not prevent repeated AI calls.

Snapshot CDC may scan the complete sources to discover changes; it avoids re-extracting unchanged documents, not necessarily scanning them. Source CDF is not required for snapshot reads. If continuous event ingestion is actually required, use the pipeline skill's event CDC guidance and explicitly handle changes from either input and removals from the old class. An append-only filtered stream or `skipChangeCommits` cannot provide that behavior.

Resolve AI function task output references through supported pipeline parameters, or use verified concrete source names in pipeline configuration; do not embed unresolved Job tokens in pipeline code. Extraction reads the routing pipeline's published table names, not an AI task output reference for the pipeline.

Use single-label classification for mutually exclusive extraction cases. If multilabel classification is required, handle every returned label and confirm whether extracting one document in several cases is intended; do not take only the first label. Match content and labels from the same source version. Keep failed, missing, unknown, and unmatched classifications visible in the technical-failure or business-review path rather than losing them in an inner join or filter. Do not treat an incomplete or failed upstream read as an authoritative empty snapshot. Do not add routing when every document uses the same extraction schema.
