# Rewind pipeline (Beta)

## Purpose

Help the user **rewind** the **currently open** Lakeflow / Spark Declarative Pipeline to an earlier saved state. You fetch rewind points and dataset scope from the backend, present choices **in the conversation**, optionally preview table data at a rewind version, then start a rewind update.

## Wizard mode (required)

This flow is a **wizard**: at any moment there is **only one question** from you and **only one user response** before the next turn.

- **Never** preview or enumerate upcoming questions upfront.
- **Never** direct the user to the Rewind Pipeline drawer or other UI chrome.
- After each fetch or user answer, advance **one** decision only.
- Always include follow-up suggestion buttons when the response ends with a question or presents clear options.

## When to use

- User asks to rewind a pipeline, restore to a checkpoint, or replay from an earlier point.
- The target pipeline is known: the one the user has open, or one they name.

## Prerequisites (do not skip)

1. **Pipeline identified**: the pipeline the user has open, or the one they name. If it is unclear which pipeline, ask the user and stop.
2. **Rewind enabled on the pipeline** (check via `readPipelineDetails`):
   - `spec.channel` is **`PREVIEW`**.
   - `spec.configuration` includes `pipelines.rewind.betaEnabled` = `"true"`.

If not enabled, explain the pipeline is **not eligible for rewind** and call out exactly what is missing:

- Missing config key `pipelines.rewind.betaEnabled = "true"`.
- Channel is not `PREVIEW`.

Do **not** proactively suggest changing settings. Only update the pipeline settings if the user explicitly asks to enable rewind after understanding the impact. Enabling rewind is a **one-way** change and **cannot be reverted**.

## Tools

| Tool                       | When                                                                                                              |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `readPipelineDetails`      | Pipeline id, channel, configuration; verify prerequisites.                                                        |
| `readPipelineRewindPoints` | Saved rewind points (newest first); pass `pageToken` from the response to load older points.                      |
| `readPipelineDatasets`     | Datasets from the latest update with graph (scope candidates).                                                    |
| `editPipelineSettings`     | Enable rewind prerequisites only when the user explicitly asks to proceed.                                        |
| SQL execution              | Optional preview of a table at `VERSION AS OF restoreVersion` (external tables only; not pipeline-defined views). |
| `startPipelineUpdate`      | Start the rewind update once the user confirms (must pass `rewindSpec`; see Execute below).                       |

## Step-by-step flow (internal order — not copy for the user)

### A. Verify prerequisites

Call `readPipelineDetails`. If channel or rewind config is wrong, explain the pipeline is currently not eligible for rewind and what is missing. Stop there unless the user explicitly asks to enable rewind; if they do, confirm they accept that this is a one-way change and cannot be reverted, then use `editPipelineSettings` and re-read details.

### B. Fetch and present rewind points

Call **`readPipelineRewindPoints`**. If the response includes a `pageToken`, call again with that token when the user needs older points.

The tool returns a numbered list with `id`, `generationTime`, `rewindTimestampMs`, **Completed** vs **Incomplete** status, and backing-table / checkpoint details.

**Empty list:** No saved points yet — explain checkpoints are created automatically about every hour once rewind is configured.

Ask the user to pick **one** rewind point (by number).

- **Backing table** lines include `restoreVersion` — previewable (step D).
- **Checkpoint** lines are not table-previewable.

### C. Fetch and present dataset scope

Call `readPipelineDatasets`. Filter to datasets **eligible for rewind**:

- `TABLE`
- `MATERIALIZED_VIEW`
- `STREAMING_TABLE`

Present a **numbered list** of eligible datasets (name, type, status). Default assumption: **all eligible datasets selected** unless the user narrows the list.

Ask:

1. Which datasets to include (all, subset by number/name, or confirm all).
2. Whether to **reset all checkpoints** for selected datasets (`resetCheckpoints`, default **true**).

### D. Optional — preview a table version

Only for a chosen rewind point dataset line with `backingTableRestore.restoreVersion` and a three-part table name (`catalog.schema.table`).

Run as SQL (with `executeCode`, language `sql`, where that tool is available):

```sql
SELECT * FROM catalog.schema.table VERSION AS OF {restoreVersion}
```

Limit ~1000 rows. Summarize row count and a small sample for the user. Pipeline cluster must be running; if not, say preview requires compute and offer to start a dry run / compute first.

Do not preview pipeline-defined views this way; use `readPipelineDatasetDetails` for those.

### E. Confirm and execute

Summarize: rewind timestamp, dataset names, `resetCheckpoints`. Ask for explicit confirmation.

Call **`startPipelineUpdate`** with a `rewindSpec` payload (same shape as the pipeline start API). Always pass **both** `rewindTimestamp` and `rewindPointId` for the chosen rewind point:

```text
rewindSpec: {
  rewindTimestamp: "<formatted date string>",   // from rewindTimestampMs, e.g. "2024-12-19 00:00:00"
  rewindPointId: "<id>",                         // the chosen rewind point's id
  dryRun: false,                                 // true only emits the rewind summary
  datasets: [
    {
      identifier: "<dataset name>",
      cascade: false,
      resetCheckpoints: <user choice, default true>,
    },
    ...
  ],
}
```

The tool sends `rewindPointId` to the backend to identify the rewind point, and uses `rewindTimestamp` only to render the human-readable status shown in the UI.

On success, tell the user rewind has finished.
