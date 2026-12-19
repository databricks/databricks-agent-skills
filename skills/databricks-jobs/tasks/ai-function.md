## AI Function Task

Applies an AI function to documents or table rows and writes the results to a Unity Catalog table. Use this for `ai_parse_document`, `ai_extract` and `ai_classify` rather than a notebook, Python or SQL task that calls the function itself.

Set exactly one input source and exactly one function.

AI function tasks manage their own execution and output writes; do not add SQL warehouse or cluster settings. Validate them by running the configured Job and inspecting its output tables and errors.

When changing extraction fields, classification labels or instructions on an existing task:

1. For incremental inputs, including content-keyed snapshots, explain that the changes apply to subsequently processed inputs; existing results are not automatically backfilled. Scanning the full table does not mean unchanged inputs are reprocessed.
2. Look up the current supported reprocessing procedure in the documentation, explain the steps, and explain that processing all inputs again adds cost.
3. Ask the user which scope they want: only new/changed inputs, or all inputs. Wait for that choice before starting processing (including validation runs), changing input/output destinations or resetting/deleting data to reprocess.

Use the Lakeflow task names in user-facing plans and diagrams:

| Task name                       | Function field in `ai_function_task` |
| ------------------------------- | ------------------------------------ |
| Document Parsing                | `ai_parse_document`                  |
| Classification                  | `ai_classify`                        |
| AI Function task (`ai_extract`) | `ai_extract`                         |

```json
{
  "tasks": [
    {
      "task_key": "extract_invoice_fields",
      "ai_function_task": {
        "delta_table": {
          "table_name": "main.sales.invoice_text",
          "input_column": "text",
          "merge_key_columns": ["invoice_id"]
        },
        "output": { "catalog": "main", "schema": "sales" },
        "ai_extract": {
          "version": "2.1",
          "schema": "{\"vendor\": {\"type\": \"string\"}, \"total\": {\"type\": \"number\"}}",
          "instructions": "Extract the vendor and the invoice total."
        }
      }
    }
  ]
}
```

- **Source**: `delta_table` with `table_name`, `input_column` and optional `merge_key_columns` (up to 3), or, for `ai_parse_document` only, `volume.volume_path`. `ai_extract` and `ai_classify` read text from a table column and do not accept a volume: for files in a volume, add a Document Parsing task over the volume and chain its output into them, as in "Chain AI function task outputs" below. Table inputs have no row filter.
  1. **Change tracking**: Table inputs require change data feed (CDF). A Delta table does not need `delta.enableChangeDataFeed` only when automatic change data feed is enabled for AI Function tasks in the workspace, the task pipeline runs Databricks Runtime 19 or above, and the table has row tracking enabled. Do not infer workspace enablement from the runtime or table properties. If workspace enablement or the task-managed pipeline runtime is unknown, explain both paths conditionally without prescribing property changes solely because those settings are unknown. Use task-validation messages when available to identify unmet input requirements; do not ask the user to inspect an internal flag or configure that runtime.
  2. **Row identity**: Use `merge_key_columns` when set; otherwise a `FILE` input column uses the file URI and needs no row tracking for identity, while other input columns require Delta row tracking. Rows referencing the same file share one result. Merge keys and FILE URI identity do not waive the row-tracking prerequisite for automatic CDF.
  3. **Before running**: Resolve unmet change-tracking and row-identity requirements even for append-only tables; do not claim or offer a full-table scan or reprocessing fallback. For an ordinary Delta table, enable required properties with `ALTER TABLE ... SET TBLPROPERTIES`. For a pipeline-owned streaming table or materialized view, set required properties in its defining pipeline's SQL `CREATE OR REFRESH ... TBLPROPERTIES` or Python `table_properties`, then refresh that pipeline; do not use `ALTER TABLE` for a streaming table.
- **Output**: `output.catalog` and `output.schema` are required.
  1. The task creates and manages its own output table. For a new task, omit `output.table` to generate a stable name or choose an unused name. No output-table setup SQL is needed; do not provide `CREATE TABLE` for its destination, even as a reference.
  2. A run fails if the named table exists but was not created by that task, even when empty with a matching schema. Leave it unchanged and choose another destination; never recommend or perform dropping, replacing, truncating, or renaming it to free the name.
  3. Later runs reuse the output table that the same task created.
     Do not set the deprecated `output_table_name`: execution ignores it and derives the destination from `output`.
- **`ai_extract`**: `version` `"2.1"`, plus optional `mode` (`MODE_PRECISION`), `enable_citations`, `enable_confidence_scores`. Set inline `schema` and optional `instructions`. The task runtime requires the inline schema and does not resolve `agent_id`. `schema` is a JSON string — read `databricks-ai-functions` for its format.
- **`ai_parse_document`**: `version` `"2.0"`, plus an optional single-element `description_element_types` array (`DESCRIPTION_ELEMENT_TYPE_ALL` or `DESCRIPTION_ELEMENT_TYPE_FIGURE`), `page_range`, and `image_output_path` (a Unity Catalog volume path for rendered page and element images; the run-as identity needs write access to that volume, or the run fails at start).
- **`ai_classify`**: `version` `"2.1"`, plus optional `instructions`, `multilabel`, `enable_confidence_scores` and `enable_rationales`. Set `inline_labels.labels` to up to 10 objects with a unique, non-empty `name` and optional `description`. At least 2 labels are required unless `multilabel` is `true`, which accepts a single label. The task runtime does not support `label_table`; if more than 10 labels are needed, explain this limit rather than authoring an unsupported task.

### Read AI function task output rows

The output table has the identity columns (`id` or the merge keys) plus two VARIANT columns, and each row sets exactly one: `response` holds the function output as returned, and `error` holds a request-level failure as `{type, message}`. Inspect sample rows before authoring downstream projections. Both columns are already VARIANT, so do not apply `parse_json()`. For AI Extract and Classification, `response` is the `response`, `error_message`, and `metadata` envelope: with `ai_extract` `version` `"2.1"`, a top-level schema field is at `response:response.<field>.value` (for example, `response:response.vendor.value::STRING`), a single-label class is at `response:response[0].value`, and the function's own error is at `response:error_message`. Reading `response:vendor.value` silently returns null. Document Parsing's `response` is the raw `ai_parse_document` output, which reports its own errors in `response:error_status`; a document that fails to parse leaves `error` null and `response:document.elements` empty. Select failed requests with `WHERE error IS NOT NULL`, and function errors with `WHERE response:error_message::STRING IS NOT NULL` (for Document Parsing, `WHERE response:error_status::STRING IS NOT NULL`). A successful row holds a JSON null in `error_message`, which `response:error_message IS NOT NULL` counts as an error. Verify projected values against raw rows before treating a successful Job as validated. Output tables written before the `response`/`error` split keep the old `result` column on rows that have not been reprocessed.

### Chain AI function task outputs

When the upstream AI function task omits `output.table`, the downstream task's `delta_table.table_name` MUST be `{{tasks.<task_key>.output.table_name}}`; never guess or hardcode a generated table name. With an explicit `output.table`, the task output reference remains valid; a literal consumer MUST exactly match the verified fully qualified upstream `catalog.schema.table`. When editing an explicit destination, update its literal consumers together or use the task output reference. Set `input_column` to `"response"` and add the upstream task to `depends_on`. This is a task output reference; no notebook task values or lookup of the generated table name is needed.

For example, parse documents and classify the parsed content:

```json
{
  "tasks": [
    {
      "task_key": "parse_documents",
      "ai_function_task": {
        "volume": { "volume_path": "/Volumes/main/sales/invoices" },
        "output": { "catalog": "main", "schema": "sales" },
        "ai_parse_document": { "version": "2.0" }
      }
    },
    {
      "task_key": "classify_documents",
      "depends_on": [{ "task_key": "parse_documents" }],
      "ai_function_task": {
        "delta_table": {
          "table_name": "{{tasks.parse_documents.output.table_name}}",
          "input_column": "response",
          "merge_key_columns": ["id"]
        },
        "output": { "catalog": "main", "schema": "sales" },
        "ai_classify": {
          "version": "2.1",
          "inline_labels": {
            "labels": [
              { "name": "invoice", "description": "A request for payment." },
              { "name": "receipt", "description": "Confirmation of a completed payment." }
            ]
          },
          "enable_confidence_scores": true,
          "enable_rationales": true
        }
      }
    }
  ]
}
```

For a single extraction schema, an AI Function task (`ai_extract`) can read Document Parsing directly using the same reference and `"response"` column. Classification output contains labels, so it is not the document input for extraction. A dynamic output reference selects a table; it does not join tables or filter rows by label.

For class-specific extraction, use a Spark Declarative Pipeline task (`pipeline_task`) to join labels to parsed content and maintain persistent streaming input tables per class with AUTO CDC FROM SNAPSHOT. Databricks detects changes and removals from complete class snapshots. Each extraction task depends on the routing pipeline and reads its class's published table with CDF enabled and explicit merge keys; the AI Function task (`ai_extract`) reconciles output deletions too. Reuse these tables across runs. Use the pipeline task reference and the Spark Declarative Pipelines skill for setup. The intelligent-document-processing skill owns the worked routing example, input configuration, and source-version semantics.
