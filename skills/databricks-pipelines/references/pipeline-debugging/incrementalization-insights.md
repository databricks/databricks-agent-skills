# Incrementalization insights

## Purpose

Help the user understand why materialized views in the **currently open** Spark
Declarative Pipeline are not refreshing incrementally, and drive the appropriate fixes.

## When to use

- User asks why a materialized view is not incrementalizing, is doing a full recompute, or it (or the pipeline) is slow to refresh.
- User asks to fix "incrementalization" or "optimization" issues, or points at the insights shown in the
  pipeline's Issues panel.

## What an insight is (and what it can't tell you)

An insight is one "why this MV can't refresh incrementally" finding, produced per affected flow. A single read can return insights for **several different
MVs, each with a different `issueClass`** — treat the result as a list to work through, not a single
problem to solve. This tool reads insights only from **dry-run (validate-only)** updates — that is a limit of
the tool, not a claim that other updates lack insights.

A dry-run verdict is a **signal, not a guarantee**: it's **changeset-blind** — unlike a real update it
doesn't see the actual data — so it can be wrong. A flagged insight means this MV "may not" incrementalize
(a real update may still incrementalize it); an empty result means "nothing was flagged," not that the MV
is 100% incremental (only a real update decides that).

## Rules that govern every fix

1. **Never change the MV's results.** The insight is about *how* the MV refreshes, not *what* it returns. You
   may only apply a fix that leaves the MV's output identical on **all three** of: **columns** (dropped,
   renamed, retyped), **rows** (e.g. a cross join rewritten to an inner join drops non-matching rows), and
   **values** (the cell contents change even with the same columns and rows (e.g. adding `PARTITION BY` to
   a window changes a global rank/total into per-partition ones; replacing `rand()`/`uuid()` with a
   deterministic function changes the produced values; an approximate aggregate changes the result)). Cell and row changes
   can't be detected with schema change checks so you must *recognize* these fixes rather than detect them.
   If the only fix for an issue would change columns, rows, **or**
   values, do **not** apply it — **flag** it instead (Step 4): name the issue and the unsupported construct,
   describe the fix that *would* work and how it changes the results, and stop. Changing the MV's semantics
   for incremental refresh is the user's decision, not yours; they can follow up if they want it. Because
   every fix you apply preserves the results, it never affects a downstream consumer.
2. **Only edit what the user owns.** Their own pipeline code — rewriting a query, or adding an ingestion
   step that lands a source into Delta — is yours to change when rule 1 holds. A shared or **upstream**
   source's data model or table properties is not: surface the exact change and let the user decide, since
   such a source is often shared and not cleanly reversible.

Why shape changes are the user's call, not yours: changing an MV's columns or rows changes **what its data
means** and can break or silently corrupt any downstream dataset that reads it (a dropped column breaks a
consumer that references it; dropped rows make its results wrong). Only the user knows whether that trade is
acceptable — so you flag it rather than decide for them.

## Workflow

### Step 1: Read the insights

(a) First settle **which update** the insights should come from (which one the user is asking about), because the tool answers for that
update:
- **A question about future refresh behavior** (Ex. "will this refresh incrementally?") → pass `updateId: null`.
  This resolves to the latest dry run, which is the right basis for a forward-looking answer.
- **Anything else** — an unspecified, specific, or past update they are viewing → resolve the real update
  instead of passing `null`, in this order: (1) an update the user named, or one whose id is in the page
  route context (a `.../updates/<id>` path) — use it, and **state which update** you are reading so a wrong
  pick is correctable; (2) a single unambiguous update — a dry run already in the history, or the pipeline's only update;
  (3) otherwise list the pipeline's updates and ask the user which update to read (don't give them raw update ids, they can also point you to a different update).
  Fall back to `null` only if you genuinely cannot resolve one.

**State that the insights came from a dry run** (it frames them as a signal, not a guarantee). Each insight
carries an `issueClass`, a `descriptiveMessage`, its `targetDatasets`, and often the `flowName`/`datasetName`
and source location — use those to tell the user which dataset is affected. If `nextPage` is present, read it
before summarizing.

(b) Branch on what the read returns:
- **The tool errors** (the update is a regular update, is superseded, or none is available) → it cannot
  answer for that update. A fresh dry run gives the most reliable insights, so the usual path is to start one:
  **first tell the user what you found and that you will start a dry run to get real insights, then start
  it** and follow this workflow on the result. Don't start it without saying why first. Never start more than one
  dry run, and once you've answered don't keep re-reading a dry run the user didn't ask about.
  - **Required caveat whenever a dry run did not produce the insights you report** — because you chose to read
    the pipeline code instead, or the dry run couldn't run (e.g. it was declined or blocked): **open that
    answer by stating you are reasoning from the *current* pipeline code and live table properties, which may
    differ from when that update ran, so your conclusion could be wrong.** State this every time your answer
    isn't backed by a fresh dry run — it's easy to forget on the fallback path, but it's mandatory there.
- **Empty result** → the dry run flagged no incrementalization issues. Report that plainly. You may tell the
  user future refreshes are therefore **expected** to be incremental, but only with the changeset caveat: the
  dry run is changeset-blind, so a real update decides on data it can't see and may still full-recompute if
  the cost model prefers — an expectation, **never a guarantee**. Do
  **not** name *any* specific cause for a full recompute they might be seeing — compute type, dev vs.
  production mode, full-refresh, first-run, upstream/schema changes, the cost model, or anything else — the
  diagnostics surfaced none, so naming one is **incorrect**. If the user wants a fuller answer, read the
  pipeline source and reason about it. Do not loop on the tool.
- **Insights present** → continue to Step 2.

### Step 2: Plan the fix for each issue

(a) One read can surface issues across **several different datasets** — enumerate every affected dataset and
address each; don't fix the first and stop. The same insight can also appear more than once (e.g. a
source-table issue surfaced on every flow that reads it): deduplicate **source-table** insights, but **not**
query-structure ones — each `flowName`/`lineNumber` is a distinct query needing its own fix. Fix each
flagged dataset on its own reported `issueClass`; don't apply one dataset's fix to another, and don't
invent an issue for a dataset the dry run didn't flag.

(b) For each issue, choose the fix by its `issueClass` — see **Fixing each issue class** below. You may only
apply a fix that **changes neither columns nor rows** (rule 1); if none exists, you'll flag it (Step 4(b)).
Before proposing a query rewrite, read
`../materialized-view-python.md` (or `-sql.md` for SQL) for which
operations support incremental refresh.

(c) Route by fix type:
- **Edits pipeline code** (a query rewrite, or adding a streaming-table ingestion) → continue to Step 3.
- **Shared-source change** (e.g. row tracking) → skip to Step 4(c): you show the change and the user runs
  it, so there's nothing for you to verify.
- **Expected / cost-model outcome, or a source with no fix** → explain it and go to Step 6; there's nothing
  to change.

### Step 3: Check the shape impact before applying (code edits)

(a) **Record the baseline schema first — before you touch the file.** Use a dataset details tool to read the current output columns (names and types) of each MV you're
about to edit, and remember them as your baseline — don't parse the code, and don't rely on a dataset-details
read you happened to do earlier while diagnosing. This before-edit read is the baseline Step 5 compares
against.

(b) Reason about whether your rewrite changes the result on any of the three axes:
- **Columns** — dropped, renamed, or retyped. The verify dry run (Step 5) catches this mechanically.
- **Rows** — a dry run can't count rows (it's changeset-blind), so you must *recognize* row-changing
  rewrites yourself, for example: an added `WHERE`/filter, a cross join turned into an inner join, `DISTINCT`/dedup, a
  changed `GROUP BY` grain, a `LIMIT`, or removing a drop-row expectation. Any of these changes the row set
  even when the columns are identical.
- **Values** — same columns and rows, different cell contents. Not detectable from schema or row count, so
  you must recognize it: adding `PARTITION BY` to a window, replacing `rand()`/`uuid()` with a deterministic
  function, or substituting an approximate aggregate all change the numbers the MV returns.

(c) If the obvious fix would change the MV's shape, first look for a **shape-preserving** form of it — often
one exists (Ex. split a nested aggregate/window into an intermediate MV). If a shape-preserving fix exists, use
it (Step 4(a)). If **none** exists — the fix inherently changes columns or rows (e.g. a bare cross join has no
incremental form that keeps every row) — do not apply anything; **flag** it (Step 4(b)).

### Step 4: Apply the fix

Edit only user-owned code (rule 2). The choice is binary, on the shape impact from Step 3:
- (a) **Shape-preserving fix** → apply it in the source file.
- (b) **No shape-preserving fix exists** (the fix would change columns or rows) → do **not** apply it.
  **Flag** to the user: the issue, the unsupported construct, and the fix that *would* resolve it together
  with exactly how it changes the results (which columns/rows). Make clear that whether to change the MV's
  semantics for incremental refresh is their call, and stop.
- (c) **Shared or upstream source** (rule 2) → don't edit it; show the user the exact change to run (e.g. the
  `ALTER TABLE <source> SET TBLPROPERTIES (...)`) and let them run it. Never run SQL against a source
  yourself.

### Step 5: Verify (code edits)

(a) Start a fresh dry run. Then, for **each** edited MV, do both re-reads — do not skip the second: re-read
the insights, AND re-read the MV's output columns from the dataset details to compare against the Step 3(a)
baseline. The after-edit column read is **required**: a memory of the code or a prose claim that columns are
unchanged is not a substitute for actually reading them again.

(b) Confirm all three checks below; iterate on any that fail:
- **Insights gone?** If the fixed issue no longer appears, the flow is *predicted* to be incremental (still
  not a runtime guarantee). If it persists, refine the fix (follow the same steps as before).
- **No new errors?** The dry run validates the whole pipeline, so any error it now reports — a broken
  reference, a malformed intermediate MV you added, or a downstream flow that no longer resolves — surfaces
  here. Read it and fix what your edit broke, whether or not it's shape-related.
- **Columns match the Step 3(a) baseline?** They must — every fix you apply is shape-preserving (rule 1). If
  they changed, your rewrite altered the results unintentionally: **revert it or replace it with a
  shape-preserving fix**. Never leave an applied shape change in place. (This confirms columns; you must also
  not have introduced a row change — re-check the Step 3(b) row-changing operations against what you edited.)

(c) If an insight persists after a few edit-and-re-validate attempts, stop and report what you tried and the
remaining insight rather than looping further.

### Step 6: Summarize for the user

Before finishing, confirm **every** dataset the diagnostics flagged has been addressed — each one either
fixed or flagged. Don't end the turn while any flagged dataset is still unaccounted for.

Then state what you found and did: the issue(s), the fix(es) applied, any column or row changes and their
impact, and anything left for the user to act on — a shared-source change like row tracking, a batch-only
source that can't be incrementally ingested, or an issue you couldn't resolve.

## Fixing each issue class

- **`DELTA_FEATURE_NOT_ENABLED`** — a **source-table property** (e.g. row tracking) is missing. Rule 2's
  shared-source case: show the user the exact `ALTER TABLE <source> SET TBLPROPERTIES (...)` and let them run
  it; never run it yourself. **Don't over-diagnose:** row tracking / deletion vectors only block
  **passthrough and JOIN (SPUJ)** MVs. An **aggregate** MV keeps its row identity from its grouping keys, so
  it stays incrementalizable with row tracking off — check the MV's shape before blaming this insight.

- **`QUERY_SOURCE_UNSUPPORTED`** — a source isn't a supported Delta source. There's no table property to
  flip; whether it's fixable depends on whether the source is **streamable**:
  - **Streamable** — files in cloud storage / Volumes (JSON, CSV, Parquet, Avro, ORC, text, binary), or a
    message queue (Kafka, Kinesis, Event Hubs, Pub/Sub, Pulsar). Fix it: add a **bronze streaming table**
    that ingests the raw source into Delta, and point the MV at that streaming table. Reference
    `../streaming-table-python.md` and
    `../auto-loader-python.md` (use the `-sql.md` variants for
    SQL). A bronze **materialized view** reading the raw source is **not** a fix — *don't do this* — it just
    relocates the same `QUERY_SOURCE_UNSUPPORTED` insight onto that MV; only a streaming-table ingestion
    lands the data in Delta incrementally.
  - **Not streamable** — JDBC / relational DBs, warehouses (Snowflake, Redshift, BigQuery, Synapse), NoSQL
    stores, non-Delta catalog/Hive tables read as tables, or in-memory/generated data (`spark.range`, a
    plain `spark.read` of a batch file). These can't back a streaming table, so there's **no
    incrementalization fix** — don't restructure the pipeline. Explain that the source is batch-only and
    can't be incrementally ingested, and stop.

- **`QUERY_STRUCTURE_UNSUPPORTED`** — the MV's query uses a structure the incremental engine can't handle
  (the user's own code). Read the insight's `flowName`/`sourcePath`/`lineNumber` and `descriptiveMessage`.
  Apply rule 1: only rewrite it if a **shape-preserving** form exists (e.g. a nested aggregate or window
  moved into an intermediate MV; excessive nesting split into intermediate MVs — all algebraically
  equivalent). If the only rewrite changes results (e.g. replacing a bare cross join with an inner join with a condition drops rows) do **not** apply
  it; **flag** it per Step 4(b) and let the user decide.

- **`COST_MODEL_PREFERS_FULL_RECOMPUTE`** — incremental refresh is possible, but the cost model judged a
  full recompute cheaper for this update. This is **expected behavior, not a defect**: explain that and stop
  — don't force a change. A real update may behave differently here.

- **Any other `issueClass`** — explain it from the `descriptiveMessage` under the two rules above. Many
  classes describe a cost-based or environmental decision rather than a code defect; for those, explain the
  cause — often expected behavior, not something to fix — and stop rather than forcing a rewrite.

---

For failures, errors, or slow runs that are **not** an incrementalization insight, follow
`../pipeline-debugging.md` instead.
