# Rewind pipeline (Beta)

## Purpose

Help the user **rewind** a Lakeflow / Spark Declarative Pipeline to an earlier saved state. You fetch rewind points and dataset scope from the backend, present choices **in the conversation**, optionally preview table data at a rewind version, then start a rewind update.

## Wizard mode (required)

This flow is a **wizard**: at any moment there is **only one question** from you and **only one user response** before the next turn.

- **Never** preview or enumerate upcoming questions upfront.
- After each fetch or user answer, advance **one** decision only.

## When to use

- User asks to rewind a pipeline, restore to a checkpoint, or replay from an earlier point.
- The user names the target pipeline, or its ID is in the context.

## Prerequisites (do not skip)

1. **Pipeline identified**: the pipeline the user names. If it is unclear which pipeline, ask the user and stop.
2. **Pipeline eligible for rewind** (check with `databricks pipelines get <pipeline-id>`):
   - `spec.serverless` is `true` (rewind runs only on serverless compute).
   - `spec.channel` is **`PREVIEW`**.
   - `spec.configuration` includes `pipelines.rewind.betaEnabled` = `"true"`.

If any is unmet, explain the pipeline is **not eligible for rewind** and call out exactly what is missing.

Do **not** proactively suggest changing settings. Only update the pipeline settings if the user explicitly asks to enable rewind after understanding the impact. Enabling rewind is a **one-way** change and **cannot be reverted**.

## Actions

| Action | When |
| --- | --- |
| Read the pipeline details (`databricks pipelines get <pipeline-id>`) | Pipeline id, channel, configuration; verify prerequisites. |
| Read the rewind points | Query the pipeline's `event_log()` for `rewind_summary` points (see step B). |
| List the pipeline datasets | From the pipeline source, or the latest update's `dataset_definition` events (scope candidates). |
| Update the pipeline settings | Enable rewind prerequisites only when the user explicitly asks to proceed. |
| Run a SQL query | Optional preview of a table at `VERSION AS OF <restore_version>` (external tables only; not pipeline-defined views). |
| Start a pipeline update | Start the rewind update once the user confirms (must pass `rewind_spec`; see Execute below). |

## Step-by-step flow (internal order — not copy for the user)

### A. Verify prerequisites

Read the pipeline details. If a prerequisite is unmet, explain the pipeline is currently not eligible for rewind and what is missing. Stop there unless the user explicitly asks to enable rewind; if they do, confirm they accept that this is a one-way change and cannot be reverted, then update the pipeline settings (see [pipeline-settings](pipeline-settings.md)) and re-read details.

### B. Fetch and present rewind points

Each rewind point is a `rewind_summary` event in the pipeline's event log, and the event's `id` is its `rewind_point_id`. List the points of the last 7 days with a SQL query:

```sql
SELECT id AS rewind_point_id, timestamp, message, details:rewind_summary AS rewind_summary
FROM event_log('<pipeline-id>')
WHERE event_type = 'rewind_summary'
  AND details:rewind_summary.dry_run = true
  AND timestamp > current_timestamp() - INTERVAL 7 DAYS
ORDER BY timestamp DESC;
```

Do not invent rewind point IDs. Present the points as a numbered list. Each `rewind_summary` has one `dataset_rewind` entry per dataset, with its `backing_table_restore` (a table and its `restore_version`) or `checkpoint_reset` details. If `is_truncated` is `true`, the summary is incomplete: tell the user that it may not list every dataset.

**Empty list:** No saved points yet — explain checkpoints are created automatically about every hour once rewind is configured.

Ask the user to pick **one** rewind point (by number).

- Datasets with a `backing_table_restore` entry have a `restore_version` and are previewable (step D).
- Datasets with only a `checkpoint_reset` entry are not table-previewable.

### C. Fetch and present dataset scope

List the pipeline's datasets, from the pipeline source or the latest update's `dataset_definition` events (read the events with their `details`, as in [pipeline-debugging](pipeline-debugging.md)). Filter to datasets **eligible for rewind**:

- `TABLE`
- `MATERIALIZED_VIEW`
- `STREAMING_TABLE`

Present a **numbered list** of eligible datasets (name, type, status). Default assumption: **all eligible datasets selected** unless the user narrows the list.

Ask:

1. Which datasets to include (all, subset by number/name, or confirm all).
2. Whether to **reset all checkpoints** for selected datasets (`reset_checkpoints`, default **true**).

### D. Optional — preview a table version

Only for a dataset of the chosen rewind point that has a `backing_table_restore` entry with a `restore_version`, and a three-part table name (`catalog.schema.table`).

Run this query:

```sql
SELECT * FROM catalog.schema.table VERSION AS OF <restore_version>
```

Limit ~1000 rows. Summarize row count and a small sample for the user. Pipeline cluster must be running; if not, say preview requires compute and offer to start a dry run / compute first.

Do not preview pipeline-defined views this way.

### E. Confirm and execute

Summarize: rewind point, dataset names, `reset_checkpoints`. Ask for explicit confirmation.

Start the rewind with a REST call (`databricks api post /api/2.0/pipelines/<pipeline-id>/updates --json '...'`); `databricks pipelines start-update` drops `rewind_point_id`. The request body carries a `rewind_spec`:

```json
{"rewind_spec": {
  "rewind_point_id": "<rewind point id>",
  "datasets": [{"identifier": "<dataset name>", "cascade": false, "reset_checkpoints": <user choice, default true>}]
}}
```

Set exactly one of `rewind_point_id` (a saved point) or `rewind_timestamp` (a time the user gave instead). The response has the `update_id` of the rewind update. Poll `databricks pipelines get-update <pipeline-id> <update-id>` until the update's `state` is `COMPLETED`, `FAILED`, or `CANCELED`. Only `COMPLETED` is a success; for the other two states, tell the user that the rewind did not finish.

On success, tell the user rewind has finished.
