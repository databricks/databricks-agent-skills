# Continuous Pipelines (schedule-based)

How to make a pipeline run continuously — always-on, processing data as it arrives. This is a
run-mode change: no dataset code changes, and identical for Python and SQL pipelines.

## The rule

**To make a pipeline continuous, create a continuous schedule on it**: a job whose task runs the pipeline and whose settings have a `continuous` block. Do NOT update the pipeline settings with `continuous: true`; the spec's `continuous` field is the legacy mechanism.

The spec stays `continuous: false` (triggered); the schedule supplies the continuous behavior.

## Both mechanisms exist — check before changing mode

Existing pipelines may still use the legacy spec field, so **`continuous: true` is something you will
encounter and it still works.** Never assume which mechanism a pipeline uses: read the spec with
`databricks pipelines get <pipeline-id>` first, then act on what you find.

To make a pipeline triggered (stop continuous execution), the fix depends on which mechanism is
driving it:

- **`continuous: true` in the spec** (legacy) — update the pipeline settings with `continuous: false`.
- **`continuous: false` but still running continuously** — a continuous schedule is driving it, so
  **pause** that schedule (do NOT delete it), **then cancel the job run it already started**. Pausing
  alone does not stop the in-flight run, so the current update keeps going. Updating the pipeline settings
  cannot stop either, and re-setting `continuous: false` does nothing.

Confirm which case you are in by reading the latest update (`databricks pipelines list-updates <pipeline-id> --max-results 1` for its `update_id`, then `databricks pipelines get-update <pipeline-id> <update-id>`, because `list-updates` does not return `mode`): `mode: "CONTINUOUS"` on a pipeline whose spec is `continuous: false` means a
continuous schedule is driving it, and `cause: "JOB_TASK"` confirms a job started that update.

## Before creating or changing a schedule

Resolve the maintenance window before making changes:

- **No window requested yet:** offer a maintenance window in one short question, then wait. Skip it if
  they already declined or asked you not to ask questions.
- **Window requested:** require a start hour (0–23), day of week (`MONDAY`…`SUNDAY`), and IANA
  timezone. If any is absent, ask for the missing values; never assume UTC.
- **Window declined:** proceed without a window and do not ask again.

A maintenance window belongs to the wrapping job's `continuous` settings, never the pipeline spec.
It is an optional weekly hour when Databricks may restart the job for maintenance.

## Creating a continuous schedule

Ask the user before creating an always-on job, and tell them it keeps running until it is stopped.
Create a job whose only task runs the pipeline (a `pipeline_task` with its `pipeline_id`) and whose
settings have a top-level `continuous` block, for example `"continuous": {"pause_status": "UNPAUSED"}`.
Use `databricks jobs create --json`, or add the job to the bundle in a bundle project.

Verify the job and pipeline after applying the change. A new schedule must leave an initially
triggered pipeline at `continuous: false`; if you changed that field, restore it before reporting success.

If you cannot create the job (for example, no permission), tell the user to use
the **Schedule** button on the pipeline and choose the continuous trigger type. Do not fall back to
updating the pipeline settings with `continuous: true`.

## Maintenance window

- **No continuous schedule yet:** create one as above, with the window in the job's `continuous`
  block: `"maintenance_window": {"start_hour": <0-23>, "day_of_week": "<DAY>", "timezone_id": "<tz>"}`.
- **Existing continuous schedule:** find the job that runs this pipeline, read it
  (`databricks jobs get <job-id>`), and update it (`databricks jobs update --json` with the `job_id` and `new_settings`) to set `continuous` to its current value plus
  `"maintenance_window": {"start_hour": <0-23>, "day_of_week": "<DAY>", "timezone_id": "<tz>"}`.
  `continuous` is replaced wholesale, so keep its other keys (e.g. `pause_status`).
- **Triggered pipeline (cron/periodic schedule, or none):** a maintenance window only applies to a
  continuous schedule. Say so and offer to make the pipeline continuous with the window; do not
  change its mode without the user's go-ahead.
- **Legacy `continuous: true` in the spec:** that mechanism has no maintenance window. Explain that
  the pipeline must be moved to a continuous schedule first and let the user decide.

If you cannot create or edit the job, tell the user to set the window in the
pipeline's **Schedule** dialog.

## Constraints

- **To stop continuous execution, pause the schedule and cancel its active run — never delete the
  schedule.** Pausing stops *future* runs; on its own it leaves the in-flight run going, so cancel
  that run too (or cancel all runs on the job when you don't have a run id). Pausing is reversible and
  keeps the schedule's configuration — only suggest deleting one if the user explicitly asks.
- **One continuous schedule per pipeline.** A pipeline with a continuous schedule should not take
  additional schedules. To add a *different* schedule the user can change the existing job's trigger
  type or delete it — state the options and let them decide, and do not delete it on their behalf.
  Adding a continuous schedule to a pipeline that already has other schedules is technically allowed
  but discouraged.
- **An active update does not block creating a schedule, but the runs it starts will fail.** A pipeline
  runs one update at a time, so a continuous job will keep starting and failing runs for as long as the
  pre-existing update is active — it is not just the first run. Suggest stopping the running update
  first; creating the schedule itself still succeeds. (The one-click *migration* of a legacy continuous
  pipeline is different — that button is disabled outright while an update is running.)
- **Continuous mode and unit testing are incompatible.** Pipeline unit tests require triggered mode
  (`continuous: false`, and any continuous schedule paused with its run cancelled). See
  [pipeline-settings](pipeline-settings.md).
