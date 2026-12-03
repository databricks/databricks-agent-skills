# Continuous Pipelines (schedule-based)

How to make a pipeline run continuously — always-on, processing data as it arrives. This is a
run-mode change: no dataset code changes, and identical for Python and SQL pipelines.

## The rule

**To make a pipeline continuous, create a continuous schedule on it** — `scheduleAsset` with `triggerType: "continuous"`. Do NOT use `editPipelineSettings` with `continuous: true`; the spec's `continuous` field is the legacy mechanism.

The spec stays `continuous: false` (triggered); the schedule supplies the continuous behavior.

## Both mechanisms exist — check before changing mode

Existing pipelines may still use the legacy spec field, so **`continuous: true` is something you will
encounter and it still works.** Never assume which mechanism a pipeline uses: read the spec with
`readPipelineDetails` first, then act on what you find.

To make a pipeline triggered (stop continuous execution), the fix depends on which mechanism is
driving it:

- **`continuous: true` in the spec** (legacy) — `editPipelineSettings` with `continuous: false`.
- **`continuous: false` but still running continuously** — a continuous schedule is driving it, so
  **pause** that schedule (do NOT delete it), **then cancel the job run it already started**. Pausing
  alone does not stop the in-flight run, so the current update keeps going. `editPipelineSettings`
  cannot stop either, and re-setting `continuous: false` does nothing.

Confirm which case you are in by reading the latest update with `readPipelineUpdateStatus` (pass
`updateId: null`): `mode: "CONTINUOUS"` on a pipeline whose spec is `continuous: false` means a
continuous schedule is driving it, and `cause: "JOB_TASK"` confirms a job started that update.

## Creating a continuous schedule

Call `scheduleAsset` with the pipeline as the task (`assetType: "pipeline"`, its `pipelineId`) and
`triggerType: "continuous"`. Follow the tool's own schema for the rest of the payload.

If you have no `scheduleAsset` tool, or the schema you were given has no `trigger` field, do not attempt it: tell the user to use
the **Schedule** button on the pipeline and choose the continuous trigger type. Do not fall back to
`editPipelineSettings` with `continuous: true`.

## Maintenance window

A continuous schedule (the wrapping job) can carry an optional weekly maintenance window: when
Databricks may restart the job for maintenance. It lives on the job's `continuous` settings, never
in the pipeline spec. It has three required fields with no defaults: start hour (0–23), day of week
(`MONDAY`…`SUNDAY`), and IANA timezone (e.g. `America/New_York`). If the user leaves any of them
unspecified (e.g. "8am on Saturday" names no timezone), ask for the missing value(s) before calling
any tool rather than guessing.

When you make a pipeline continuous, offer a maintenance window in one short question before creating
the schedule, unless the user already said whether they want one or asked you not to ask questions.
Don't suggest values. If they decline, create the schedule without a window and don't ask again.

- **No continuous schedule yet:** create one as above and pass the window as
  `trigger.maintenanceWindow` (`startHour`, `dayOfWeek`, `timezoneId`). If that field is not in your
  `scheduleAsset` schema, create the schedule first, then set the window on the new job as below.
- **Existing continuous schedule:** find the job that runs this pipeline, read it, and use
  `editAsset` on that job to set `continuous` to its current value plus
  `"maintenance_window": {"start_hour": <0-23>, "day_of_week": "<DAY>", "timezone_id": "<tz>"}`.
  `continuous` is replaced wholesale, so keep its other keys (e.g. `pause_status`).
- **Triggered pipeline (cron/periodic schedule, or none):** a maintenance window only applies to a
  continuous schedule. Say so and offer to make the pipeline continuous with the window; do not
  change its mode without the user's go-ahead.
- **Legacy `continuous: true` in the spec:** that mechanism has no maintenance window. Explain that
  the pipeline must be moved to a continuous schedule first and let the user decide.

If you have no tool that can create or edit the schedule, tell the user to set the window in the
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
