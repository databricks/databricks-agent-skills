# Implement a planned Lakeflow IDP Job

Use this recipe only after the user approved a plan produced by `plan-job.md`. If there is no approved plan, go back to that recipe and do not create anything here. If the plan is approved but a decision in it is missing or stale, settle it there rather than choosing here.

Build what the plan says. A better idea found while implementing is a change to the plan: show it, confirm it, then build it. Complete these checkpoints in order.

## Stage validation

1. Implement each selected AI function as a separate AI function task using the Jobs reference and the topology in `../knowledge/lakeflow-integration.md`. Chain task inputs with task output references and explicit dependencies as documented there. Do not combine or nest multiple AI functions in one task.
2. Let AI function tasks manage their output writes. For class-specific extraction, read `../examples/routing-by-class.md`, create or reuse the routing pipeline, and author its streaming tables through the pipeline editor handoff below. Use AUTO CDC FROM SNAPSHOT with complete per-class snapshots, stable keys, and CDF-enabled targets. Attach it as a `pipeline_task` between classification and extraction, retaining the same tables and processing state across runs. The AI Function task (`ai_extract`) handles output deletions; do not add manual reconciliation of its results. Compare source and target schemas and name columns explicitly. Do not use `UPDATE SET *` or `INSERT *`.
3. Configure the AI function tasks and dependencies in the Job, then run them in dependency order on a small representative sample. Inspect AI function task result envelopes using the Jobs reference before writing downstream field and error paths. Validate any routing or downstream pipelines included in the plan on their configured compute. Where projections are needed, compare projected values with raw results so incorrect paths cannot silently produce all-null business fields. Apply `../knowledge/quality-and-review.md` to each output; fix the earliest failure before continuing.
4. If a required task or asset cannot be created or validated, stop at **Design-ready** and explain what is missing. Do not silently substitute SQL AI calls or a different topology.

## Job readback

Use the Jobs guidance to update and read back the Job. Check the planned tasks and dependencies, schedule, run-as access, inputs, outputs, and compute. Verify that each input reference names the intended producer and that extraction reads document content. A successful edit response does not prove that the Job has the intended settings.

When a change requires editing a pipeline, follow the `databricks-pipelines` skill to update and validate its source and configuration through the CLI or bundle. Attach the pipeline to the Job only after verifying that it implements the planned logic.

When work moves to another skill, retain the originating Job ID and remaining Job changes. For routing, include `references/intelligent-document-processing/examples/routing-by-class.md`, the resolved parsed and classified sources, source-version keys, class labels, complete snapshot requirements, persistent CDF-enabled output tables, and downstream extraction dependencies/input columns/merge keys. After the asset is created or validated, attach it to the Job and read the Job back. Verify access to every asset the change touches. If permissions block a step, report it and do not claim success.

## End-to-end run

Start the configured Job and wait for it to finish. If a run setting changes, start a new run; a run that started before the change does not validate it. Inspect outputs, errors, source versions, and any required review routing using `../knowledge/quality-and-review.md`, probing the tables together rather than one at a time.

A pipeline dry run validates its definitions, not AI function task execution or incremental routing. It does not count as an end-to-end Job run or replay. After terminal success, start and verify a second complete Job run as described below.

## Replay and quality

Run the same workflow a second time and check for unexpected output changes or repeated AI calls. Apply the accuracy checks in `../knowledge/quality-and-review.md`; without labels, say that accuracy was not measured. Record run IDs and asset versions.

Report **Runnable** only after every applicable checkpoint passes. Until then, use **Design-ready**, **Job-updated — not validated**, or **Stage-validated** as defined in `../knowledge/quality-and-review.md`.

Use `../knowledge/workflow-context.md` for private working notes. Do not show or save those notes as a workflow definition, and do not require a separate approval artifact when the normal Job change review is available.
