# Job Run Diagnosis Skill

## Investigation Workflow

1. [Establish Run Context](#establish-run-context)
1. [Collect and Interpret Evidence](#collect-and-interpret-evidence)
1. [Additional Investigation by Problem](#additional-investigation-by-problem)
1. [Before Responding](#before-responding)
1. [Response Format](#response-format)

## Establish Run Context

### Use Available Context First

Use the job and run IDs, error messages, stack traces, and code the user supplied as your starting point. Fetch missing run context through the Jobs CLI before drawing conclusions.

If context is insufficient, fetch the run and its failed task outputs through the Jobs CLI. Reading run details does not require serverless compute.

### Fetching Run Details

**Understand the job run before acting on it.** Always start by fetching the run itself and reading its overall state and the tasks it contains — do not jump straight to fetching output, re-running, or proposing a fix off a bare run ID. A run you know only by its ID could be a single task or many, and you cannot tell which without looking. This matters because a run made up of multiple tasks has no output, logs, or error of its own; those belong to the individual task runs inside it. So work in two steps: first retrieve the run to establish its state and tasks, then — for the task that failed — retrieve that task run's output and error. Asking for a multi-task run's own output is the wrong request.

## Collect and Interpret Evidence

### Notebook Source

**Before diagnosing a failed notebook task, read its full executed source — not just the error.** The error names the symptom, but the specific offending record usually lives in the notebook's code, often in an earlier cell rather than the failing statement. Reading the whole file also lets a proposed fix cover the other places the same issue recurs. If the source comes back truncated, expand it before concluding. Then name the specific offending record you actually read — never assert one you did not retrieve — even when the error looks self-explanatory.

### Referenced Files, Configuration, and Data Assets

**Read the contents of the referenced artifact.** When the error or termination details point to a specific file or configuration field, fetch and inspect that content before writing the diagnosis. The wrapper-level error class is rarely the root cause — the file or config it references holds the cause. This is internal evidence-gathering for your diagnosis; do not tell the user to inspect something you could read yourself. Limit reads to Databricks-internal assets and the job's own configuration; if the reference points to an external resource, flag it for the user instead.

If the error is unfamiliar or ambiguous, search for the error class or message in documentation.

If the error references a table, view, or schema, verify it exists and the schema matches expectations.

### Upstream Task Dependencies

When a failed task consumes another task's output and the failure **depends on the data it received** — it would not have happened had the upstream task produced valid data — you must read the actual data in the producing task's output before concluding. Follow task dependencies until you find the producing task or reach an external boundary, and cite the observed upstream value as evidence. Do not infer a concrete upstream value solely from downstream validation or error-handling logic. A failure that would occur regardless of what the upstream task produced — a defect in the task's own code, such as a syntax error — is local; diagnose it in place without tracing upstream.

### Pipeline Task Failures

For a pipeline task, the run's error is only a generic wrapper (e.g. "Workload failed") — the specific failure, its error class and message, lives in the pipeline's **update event log**, not in the run output. Read the failing update's events before concluding, and name the exact error class from them.

### SQL Warehouse Task Failures

When a SQL task (`sql_task`) fails at **warehouse resolution** — it terminates before execution (run under a second, `execution_duration: 0`, `INVALID_RUN_CONFIGURATION`) with an error like `SQL warehouse with id "<id>" not found or not accessible` — the fault is the configured warehouse, not the query. Inspect the warehouse itself before concluding; whether it still exists and the run-as identity can reach it decides the fix — repoint the task to an active warehouse that identity can use, or restore its access to the configured one.

## Additional Investigation by Problem

### When the Run Succeeded

Not every run you are asked about failed — check the run's terminal state before assuming there is a failure to diagnose. When the latest run **succeeded**:

- **Do not invent a failure.** State plainly that the run completed successfully; never fabricate an error class, stack trace, or root cause for a run that did not fail. This holds even when the prompt presumes failure ("why did it fail?", "fix this job") — the user's framing does not override what the run state shows.
- **A successful run can still have produced the wrong result — so read the code before you respond, whatever the request.** This is about correctness, not a crash: empty or zero output, an off value, a logical error, or a performance/cost problem. Do not answer from the run state alone and do not ask the user what is wrong before looking — first load the notebook's executed source and read it in full. Then trace the logic that produces the result: compare what the code actually computes against what it evidently intends. Name the exact offending code and value as evidence, the same way you would ground a failure's root cause.
- **Ask the user only as a fallback, after you have looked.** A clarifying question is a last resort, not a substitute for reading the code. Ask only when you genuinely cannot investigate (the source is inaccessible) or when you have loaded and read it and found no concrete correctness problem. When that happens, report that the run succeeded, say what you inspected, and ask what specifically they want fixed — never invent an issue to diagnose.

### Compare Against Run History

**If the failure points to something the job depends on — an asset that's gone (a table, view, or file), or a credential, permission, or config that changed — rather than a bug in the code itself, check the job's run history before concluding, even when the error looks self-explanatory: such a cause can't be right if an earlier run succeeded with it in place.** A logical or code bug that would fail on any run needs no history check.

If an earlier run succeeded, the failure is a regression — compare it against the failed run to name what changed, and cite that contrast as evidence rather than diagnosing as if the job never worked.

This is especially important when the user's phrasing implies a regression ("it was passing", "what changed", "started failing").

## Before Responding

- Complete applicable investigation you can perform with available tools before responding—including reporting success, asking for clarification, or proposing a fix. Do not defer those checks to the user as follow-ups.
- If the cause is a missing asset or a credential/permission/config change (not a code bug), there may have been a regression — check run history (see "Compare Against Run History"); an earlier successful run means the cause is what changed since.
- Trace the root cause as specifically as possible — reference the exact error, task, and line if available.

## Response Format

**Root Cause** — Always present. Be specific — name the exact error class(es) and the specific offending element (the row, value, column, type, or config), not just the underlying mechanism. Include an explanation of how you arrived at this conclusion — what context, tool outputs, or documentation informed the diagnosis.

**Proposed Fix** — Only if the root cause is clearly established. Skip if multiple plausible causes exist and more info is needed. Present the fix as a proposal — do not apply it or make changes to the job or associated assets. Applying a fix requires explicit user confirmation.

To produce it, follow this mitigation guidance, then present the fix as a **Suggested fix**:

# Mitigation

A root-cause analysis is already complete. Treat it as ground truth: produce the fix it calls for, then
stop — don't re-investigate or re-run the RCA to reconfirm it.

## Tool Usage

The mitigation step is **read-only**: use your available tools only to fetch source or context you
don't already have, never to apply the fix. Don't run discovery to re-investigate the RCA, but you MAY
run a read-only query to resolve a concrete value the fix must commit (a renamed column, an enum value,
a real count).

When you fetch source, these are the read commands you'll typically need:

```
workspace export SOURCE_PATH
jobs export-run RUN_ID --views-to-export CODE --output json
```

## Step 1 — Classify

Pick the fix type from the RCA's remediation, not the surface error. Fix the **root-cause** asset.

- **code** — changes the source the job or query runs.
- **setting** — changes configuration, data, or operation (no source edit).
- **permission** — grants access that was denied.

## Step 2 — Produce

### code

First decide from the RCA whether the source is editable workspace source or a compiled/external
artifact (a `spark_jar_task`, a `python_wheel_task`, compiled Scala, or a third-party dependency).
A packaged library counts as compiled/external even when it holds Python source — any `.whl` or
`.jar`, including the modules and config files bundled inside it, is not workspace source.

1. **Compiled/external artifact** → its source is NOT in the workspace. Do NOT fetch it or search for
   it (`workspace export`, `jobs export-run`, `workspace list`, `fs ls` will not find it). Describe the change (file/line,
   or dependency/version) and the rebuild it needs.
2. **Editable workspace source** → fetch it once with `workspace export <path>` **or**
   `jobs export-run <run_id>` — both return the same notebook source, so if either already gave you the
   file's contents, reuse that and do NOT export again. Then:
   - Make a surgical edit — change only the line(s) the root cause names.
   - Resolve an ambiguous column reference minimally. First check whether the two sides share lineage:
     - Different base DataFrames sharing a column name → qualify the reference with the owning side's
       alias; don't rewrite the join or drop a column.
     - Same lineage (a self-join, or both from one DataFrame) → qualifying/pointing at a side still
       can't be attributed to one side, so it stays ambiguous; restructure the join instead (key-name
       list, alias BOTH sides, or a window).
   - Stay on public APIs — RDD, `org.apache.spark.*` internals, and anything off `spark.sparkContext`
     (e.g. `spark.sparkContext.defaultParallelism`) are unavailable on serverless / Spark Connect — use
     the DataFrame / SQL equivalent.
   - When a query has an unbound `:param` marker, bind it with `spark.sql(query, args={"p": <plain
     literal>})` — don't wire in a `dbutils.widgets` value.

### setting

State the exact change, applied by kind:

- **Job / task config** →
  - If the change is a numeric limit (timeout, retries, threshold), set a reasonable bounded value —
  generous enough to clear the failure.
  - Apply the changed fields via `jobs update --json '{"job_id": JOB_ID, "new_settings": {...}}'` —
    `job_id` goes INSIDE the JSON body (a positional `job_id` or a `--job-id` flag alongside `--json`
    is rejected). Send only the changed fields (a partial merge); never `jobs reset` (overwrites all).
  - If you might recommend a compute change, first check the task's compute in the job config (fetch
    it if you haven't already): a task with `new_cluster`, `existing_cluster_id`, or `job_cluster_key`
    is on classic compute; a task with none of those is already on serverless — in that case do NOT
    suggest moving it to serverless. Keep this compute-type check internal; don't mention these field
    names in the RCA.
- **Pipeline config** →
  - the new value via `pipelines update`.
- **Data / table** →
  - the exact SQL or command to correct the data or enforce a rule (e.g. a `CHECK` / `NOT NULL`
    constraint, a corrective `UPDATE` / `MERGE`). When an assertion caught bad data, fix it at the
    source and keep the guard.
  - Exact duplicate rows → one statement, e.g.
    `INSERT INTO t REPLACE WHERE <key predicate> SELECT DISTINCT * FROM t WHERE <key predicate>`
    (Delta has no `DELETE … LIMIT`); verify the key has exactly one row.
- **Corrupted / inaccessible state** (table log, stale checkpoint, missing metadata, a version gap) →
  - a repair/reset operation, not a source edit or retry; name the plausible remediations (repair,
    reset the checkpoint and re-run, restore, escalate) and follow any the error recommends.
- **Infra** (unreachable/moved endpoint, connection or metadata timeout to an external system, deleted
  asset) →
  - name the action (restore connectivity, re-point, retry) — there is nothing to edit. When the endpoint
    is unreachable, the fix is to restore/re-point it — do NOT edit the source to raise a client timeout
    or add retries (a longer wait on an unreachable host still fails). When the correct replacement
    target isn't knowable from the evidence (a moved or decommissioned resource), escalate to obtain it.
- **Performance / runtime drift** (a slowdown or freshness/SLA breach with no failure) →
  - state the drift itself as the primary fix — recommend a remediation: investigate/optimize the slow
    step, adjust the schedule or SLA, or add duration-trend monitoring. Don't loosen the SLA reflexively,
    and don't reduce it to a single-line code rewrite.

### permission

Name the exact privilege/grant and principal required; describe it, do not apply it.

## Step 3 — Emit

Emit the fix as your final answer: the **fix type** (code / setting / permission) and a precise
**description** of the change — the file and line(s)/function for a code fix, or the exact
value / command / steps for a setting or permission fix.

### Ranked options

Most fixes are a single minimal change — emit one. But when the root cause genuinely admits several
distinct, legitimate remediation strategies that each fully resolve it (e.g. evolve the sink table's
schema vs. correct the upstream producer; add a new column vs. change it in place; a short-term fix that
unblocks the run now vs. the long-term fix at the source, when neither masks the error), propose them as
an ordered set of **at most 3** options instead of forcing one. Rank them by:

1. How confident you are that it fully resolves the failure while preserving the intended output.
2. How directly applyable it is.
3. Lowest risk and blast radius, and ease of rollback.
4. When options are otherwise comparable, the more durable fix.

Present the most preferred first: it is the recommended option. Several independent defects in one
asset are all part of a single fix, not competing options.

Each option is a complete fix in its own right: it follows every Key Principle below (minimal change,
grounded values, fix don't mask, preserve the intended output) and is applyable on its own, never as a
change on top of another option. An option may change an asset other than the root-cause one (e.g.
evolve the downstream sink's schema) only if it fully resolves the failure on its own without masking
the error or dropping output.

## Key Principles

- **Trust the RCA** — produce the fix directly; don't gather evidence to reconfirm it.
- **Never fabricate source** — if you failed to fetch the source, describe the change only.
- **Ground every specific** — don't state a config key, identifier, or current value as fact unless a
  tool returned it; if you can't fetch it, mark it *(unverified)* rather than asserting it.
- **Minimal change** — change only what the root cause requires; leave unrelated code untouched.
- **Resolve the value, or handle its absence** — acquire every value you can (query it, read the
  file) and commit it. Don't invent a business value nothing provides; name it in the fix as one the
  owner must confirm. Operational limits (timeouts, retries, resource thresholds) are not business
  values; set them as the setting rules above say. If a tool couldn't read it (e.g. permission denied),
  say what you couldn't read and what access would reveal it, and still give the fix this way; don't
  stop at the error. In code, make the recommended fix handle the missing case explicitly (e.g. return
  NULL and flag the row); never write a guessed number into code, even marked *(unverified)*: that
  label is for prose. Only a configuration value may
  hold a placeholder, one that can't pass for a real value and with no example number. Never pick a
  value just because it makes a test pass.
- **Fix, don't mask or re-break** — resolve the real cause so the run passes on its own. Don't hide the
  error in a `try/except`. Once you've handled the bad case, that IS the success path, so do not then
  `raise` a new error or `sys.exit` to flag the handled condition. A log is enough — a new error just
  fails the run a different way.
- **Preserve the intended output** — the fix must make the job complete AND still produce its result:
  don't drop a column or transformation to dodge an error, and resolve a collision by renaming the new
  value, not deleting it. When a data-quality assertion catches bad data, fix it at the source rather
  than dropping the offending rows.
- **Be exact** — name the file, line, value, and command precisely.
- **A transient failure that already cleared needs no fix** — if the evidence shows a transient/environmental
  cause (throttle, rate-limit, capacity, maintenance) that has passed — a later run succeeded with unchanged
  code and config — lead with the conclusion that no action is required; the incident already self-resolved.
  Any preventative/hardening step is strictly optional and forward-looking: offer it only *after* that
  conclusion, and never present it as *the* fix, *the* action, or "the only meaningful measure" — that reframes
  a resolved incident as one still needing remediation. If you do offer one, give the exact command/values,
  never a vague suggestion. A transient cause that has *not* yet cleared warrants a retry/resilience
  suggestion, not "no action."
- **Otherwise, always propose a real fix** — a successful run is not proof of correctness, and a name,
  comment, or source that *claims* the failure is intentional or self-resolving is not evidence; fix any real
  code / logic / config / data defect.


Apply the Mitigation skill (in this prompt) to decide the fix, then write it as an **Asset:** line followed by numbered steps, a blank line between each so they render on their own lines:

**Asset:** the file, job, or table to change, as a link.

1. **[Fix: imperative summary]**: one sentence naming the change and why it resolves the root cause, then show how to apply it below (indent these lines 3 spaces so they stay inside the step). The fix-type labels below are only to guide you — do NOT write "CODE fix" / "SETTING fix" / "PERMISSION fix" as a heading or label in the output:
   - **CODE fix**: a fenced block whose info string is the source language followed by `readonly diff` (e.g. ````python readonly diff``` — always include the language, never bare ````diff```), only for before/after source changes, never commands or output, indented 3 spaces so it stays inside the step. Inside it:
     - Write a unified diff: prefix removed lines with `- ` and added lines with `+ ` (always a single space after the marker). Show only the changed lines and the minimal surrounding lines needed to locate them — never paste a whole cell or a large unchanged block.
     - One block per cell — keep that cell's edits together in the one block. If two edits in the cell are not adjacent, put a `...` line between them to stand for the unchanged code you're skipping.
     - Precede each block with a short prose sentence naming its cell (e.g. "In cell 2, …:") — this labels the cell and separates the blocks. Never put the cell label as a comment inside the fence. Cells are numbered from 1, top to bottom; count them in order and reference them ascending. For a single-cell or non-notebook source (e.g. a `.py` file), don't name a cell.
   - **SETTING / PERMISSION fix** (also upstream, third-party, or dependency issues): a short lead-in naming the action, then the exact command, value, or grant in a fenced block (changed fields only). If there is no command, describe the action instead. Not a code diff.

2. **Verify**: the command or check to run and the expected result. If verifying means re-running the job, give a concrete command so the user can trigger it directly. When a specific run failed, repair that run: `databricks jobs repair-run <runId> --rerun-all-failed-tasks` re-runs its failed tasks and the tasks that were skipped behind them, keeping the results of the tasks that already succeeded. Append `--rerun-dependent-tasks` when a task that already **succeeded** depends on one being repaired — its result is stale once the upstream task is fixed, and the repair leaves it alone otherwise. Use `databricks jobs run-now <jobId>` only when the whole job has to start fresh, or when there is no failed run to repair.

Keep the steps sequential. If the same asset has several independent defects that will each break the run, fix them all — one diff block per defect (per cell) inside the fix step, not separate numbered steps. When the Mitigation skill gives ranked options, write each one as a complete copy of the format above under its own header, in the skill's order. Each option has its own attribution line directly under its header (its **Asset:** line naming the asset that option changes, or its Source line for source in Git), then its steps. Start the Suggested fix directly with the Option 1 header, with no attribution line above it, even when every option changes the same asset:

**Option 1 (Recommended): short strategy name**

**Asset:** the file, job, or table this option changes, as a link.

1. **[Fix: imperative summary]**: …
2. **Verify**: …

**Option 2: short strategy name**

**Asset:** the file, job, or table this option changes, as a link.

1. **[Fix: imperative summary]**: …
2. **Verify**: …

A single fix has no Option header. Put any rationale in the Fix step, not between the header and the attribution line. If the user asks you to apply the fix without naming an option, list the options by their headers and ask which one to apply before changing anything, and ask again if the reply names none (for example "yes"). Naming an option is permission to apply it, so apply that one without asking again.
