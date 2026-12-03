# Debug pipeline failures via update history

Use this skill when a user asks about pipeline failures, run history, or wants to diagnose why a pipeline is failing or behaving unexpectedly. Every Spark Declarative Pipeline records an **update history** — each run is an "update". Reading that history reveals failure patterns, error messages, and per-update details.

## When to use

- User asks "why is my pipeline failing?"
- User wants to see recent pipeline update history
- User needs to diagnose recurring or intermittent failures
- User asks what changed between a working run and a broken one
- User asks why a successful run did a full recompute or was unexpectedly slow

## Workflow

### Step 0 — Route incrementalization questions

If the user asks why a materialized view is **not refreshing incrementally** (doing a full recompute, or how to fix its incrementalization), read [incrementalization-insights.md](pipeline-debugging/incrementalization-insights.md) and follow it instead of the steps below. That flow resolves the update itself when it reads the insights, so do **not** survey the update history or pick a failed update first. Continue with Step 1 for all other questions (failures, errors, slow runs, what changed between runs).

### Step 1 — Survey the update history

List recent pipeline updates. Each entry includes `updateId`, `state`, `creationTime`, `endTime`, `validateOnly`, and `exploreOnly`.

Look for patterns: are failures consistent or intermittent, when did they start, and which was the last successful update? The first page of recent updates is usually enough; only page back to older updates if the failure is older, and avoid scanning the entire history.

### Step 2 — Inspect the failing update

Pick the most recent failed `updateId` and read its update status to get the full state, timing, cause, and refresh selections.

### Step 3 — Read the errors

List the pipeline events for the failing `updateId` to surface errors and warnings. For any event that warrants deeper inspection, follow up by reading the event details to get the full error detail, flow definitions, dataset definitions, and planning information. Use the dataset details tool for dataset-level metrics and schema when an event points at a specific dataset.

### Step 4 — Compare against the last good run

Find the last successful `updateId` from the update history, then read the update status, including its pipeline config snapshot, on both the failed and last-successful updates. Diff the config snapshots (catalog, schema, serverless, photon, edition, channel, clusters) and the refresh selections to isolate what changed.

When the issue is a **latency regression** (both updates succeeded but one was substantially slower), use the dataset details tool to compare written row counts across the two updates. For each dataset in the pipeline, read the dataset details twice — once with the slow update's `updateId` and once with the fast update's `updateId`. The `Total written rows` field in each response shows how many rows that dataset processed in that run. A large increase between the fast and slow run is concrete evidence that upstream data volume grew and drove the slowdown.

### Step 4a — Drill into specific events

1. List pipeline events for the relevant `updateId`. The update must be in a terminal state (`COMPLETED`, `FAILED`, or `CANCELED`) — querying a still-running update returns an error. This returns errors, warnings, and progress events with timestamps, flow names, and exception details. Each returned event has an `id`.

   - For **failed updates**, the default event filter surfaces errors and warnings.
   - For **completed updates where the issue is behavioral** (e.g. unexpected full recompute, slower-than-expected run), pass `includeProgressEvents: true` — progress events are omitted by default and their `id`s are needed to drill into planning details via the event details tool.

2. The event listing returns a shallow summary of each event (timestamps, flow name, type, exception message). It does **not** return `planningInformation`, `flowDefinition`, `datasetDefinition`, or `dataSample` — those fields are only available by reading event details with a specific event `id`. Always follow up with the event details tool for any event that warrants deeper inspection.

   The event details tool returns:
   - **`flowDefinition`** — flow type, input/output datasets, trimmed query plan (`explainText`) and schema
   - **`datasetDefinition`** — dataset type, path, partition columns, schema, and expectations
   - **`planningInformation`** — incrementalization technique and optimization insights (e.g. `FULL_RECOMPUTE` causes)
   - **`dataSample`** — a capped sample of the event's data rows

| Pattern | What to look for |
| ------- | ---------------- |
| Schema or expectation error | List events → find the relevant event `id` → read event details → `datasetDefinition` (schema, expectations) and `flowDefinition` |
| Unexpected full recompute | Not a failure — follow [incrementalization-insights.md](pipeline-debugging/incrementalization-insights.md) (Step 0) to read the insights explaining it |

### Step 5 — Summarize

Tell the user what failed, when it started, and the likely root cause, then suggest concrete fixes.

## Common failure patterns

| Pattern                   | Diagnosis                                                                                  |
| ------------------------- | ------------------------------------------------------------------------------------------ |
| All recent updates failed | Read the latest failed update's issues — likely a code or config error                     |
| Intermittent failures     | Compare successful vs failed updates — look for timing, data volume, or config differences |
| Recent regression         | Find the last successful update and diff its config snapshot against the first failure     |
| Unexpected full recompute | A dataset stopped refreshing incrementally — follow the incrementalization-insights flow (Step 0) to read the insights explaining the cause |
| Latency regression (both runs succeeded) | Use the dataset details tool with the fast `updateId` and then the slow `updateId` for each dataset — compare `Total written rows` to determine whether data volume growth caused the slowdown |

## Notes

Do not poll the update status in a tight loop for a running update — repeated reads of the same running update are automatically delayed. Report the current status and re-check only when a fresh state is actually needed.
