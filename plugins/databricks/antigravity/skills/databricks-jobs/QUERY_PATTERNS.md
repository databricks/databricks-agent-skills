# SQL Condition Query Patterns

How to write the SQL for a Lakeflow Jobs SQL condition, whether it is a saved query or a `.sql` file. Read this file when the user describes an intent ("run my job when/only if ...") and you need to draft or review the condition query itself. The mechanics of attaching the condition are in the **SQL condition configuration** section of this skill — this file is only about the query.

## Rules every condition query must follow

These are enforced server-side; a query that violates them fails at evaluation time and no run starts.

- The SQL comes from a **saved Databricks SQL query** or a workspace `.sql` file with exactly one statement. It can use named parameter markers such as `:catalog`; see **Job parameters in the query** below.
- The SQL text runs exactly as saved: dynamic value references such as `{{job.trigger.time.iso_date}}` written **in the SQL** are never filled in. Put the reference in a job parameter's value and use the parameter's marker instead.
- The query runs in a **read-only** session — no INSERT/UPDATE/DELETE/CREATE.
- In `RESULT_VALUE_CHANGES` mode the result must be **exactly one row and one column**, and the single cell must be under 1 MB. Violations fail the evaluation with an explicit error.
- `system.lakeflow.*` and other system tables are populated with **ingestion latency (minutes, sometimes more)**. Conditions built on them react with that delay — do not promise near-real-time reactions.

## Job parameters in the query

Each check sends the job's parameters as named parameters, so `:name` in the SQL gets the value of the job parameter `name` (names are case-sensitive). The value is the job parameter's default; per-trigger overrides are covered below.

- **Check every marker before saving the query or changing the job.** Each marker must name a job parameter whose value a check can fill in, as described below. If one does not, save and attach nothing yet: explain the problem, propose the fix, and ask in chat. Wait for the user's answer; an approval prompt for saving the query or editing the job is not that answer. Even when the user asked for the condition, don't attach one that would fail every check. For a new job parameter, ask for its value if the user hasn't given one; never invent a default.
- Values are **always strings**. Cast them where SQL needs another type: `CAST(:min_rows AS BIGINT)`, `CAST(:run_date AS DATE)`. For a table name, use `IDENTIFIER(:catalog || '.<schema>.<table>')`, never string concatenation into the SQL text.
- A check fills in these references in a job parameter's value: `{{job.id}}`, `{{job.name}}`, `{{workspace.id}}`, `{{job.trigger.type}}` and `{{job.trigger.time.<format>}}`. `{{job.trigger.type}}` gives `periodic` (cron and periodic), `file_arrival`, `table`, `model` or `job_completion`. The trigger time is when the trigger fired, or the time of the check for Test and for the first value-changes baseline, formatted in **UTC**. Date arithmetic such as `{{(job.trigger.time - 1.day).iso_date}}` works only where the Math in Parameters preview is on.
- Some references have no value at check time. A check whose SQL uses such a parameter fails and starts no run:
  - Values that exist only during a run, such as `{{job.run_id}}`, `{{job.start_time.iso_date}}`, `{{job.repair_count}}` and `{{start_date}}`: "Job parameter '<name>' uses '<reference>', which has no value before a run starts."
  - References a check can't fill in, such as `{{workspace.url}}`, file arrival details and a table's `commit_timestamp`: "Job parameter '<name>' uses '<reference>', which SQL conditions do not support."
  - Suggest the trigger date (`{{job.trigger.time.iso_date}}`) or a fixed job parameter instead.
- A marker with no job parameter fails the check with: "The SQL uses the parameter ':<name>', but the job has no parameter with this name." Offer to add the job parameter, with the user's approval, or remove the marker.
- Unused job parameters are harmless: a run-only parameter that the SQL never uses doesn't affect the check. Don't ask the user to remove unrelated parameters.
- A saved query must not use `{{ }}` query parameters. They are rejected with "Query <id> uses {{ }} parameters (<names>), which are not supported for SQL condition triggers. Use named parameter markers such as :<name> instead." A saved query that already uses `:name` markers works, but the values come from the job's parameters, not from the query's saved defaults.
- A job parameter that has a per-trigger override can't be used in a check yet: the check fails with "Job parameter '<name>' has a trigger override that is unavailable to SQL conditions in this workspace." Use a parameter without an override.
- In `RESULT_VALUE_CHANGES` mode, changing a job parameter keeps the stored baseline. If the new value points the query at different data, the next check compares against the old result and can fire once.

## Choosing the trigger mode

This is the decision that users get wrong most often. Classify the intent first:

| Intent shape                                                                                                                                                                                        | Mode                   | Why                                                                                                                       |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **Gate** — "run only if / only while a check passes" (data quality OK, enough backlog, all tables current). Re-running on every trigger event while the check passes is acceptable or even desired. | `QUERY_RETURNS_ROWS`   | The condition is re-evaluated on every trigger event; a passing gate lets each event through.                             |
| **Event** — "run once when something new happens" (an upstream job finished, new data landed, a value crossed a threshold). Running again without a _new_ occurrence is wrong.                      | `RESULT_VALUE_CHANGES` | The condition fires only when the query's single value differs from the previous evaluation, so one occurrence = one run. |

Two pitfalls to check on every query:

1. **Never use a bare boolean select in `QUERY_RETURNS_ROWS` mode.** `SELECT count(*) > 100000 FROM t` returns one row whether the value is true or false, so the condition is _always_ satisfied. Gates must return **zero rows** when the check fails — put the check in `WHERE` or `HAVING`, e.g. `SELECT 1 FROM t HAVING count(*) > 100000`.
2. **Use a monotonic value in `RESULT_VALUE_CHANGES` mode** (a count that only grows, a max timestamp). The mode fires on _any_ change, including decreases — a value that oscillates re-fires on every revert. Also note: the **first evaluation only records a baseline and never starts a run**; runs begin with the next change after that.

## Patterns

Every template was shape-tested on a SQL warehouse, templates 1–6 against the production `system.lakeflow.job_run_timeline` schema and templates 7–9 with their job parameter values bound as strings, the way a check binds them (RESULT_VALUE_CHANGES templates return exactly one row and one column; gate templates return zero rows when the check fails). Replace `<placeholders>` with the user's values — never leave a placeholder in the saved query.

### 1. Run after any upstream job completes (OR across one or more jobs)

Mode: `RESULT_VALUE_CHANGES`. `max(period_end_time)` over the listed jobs is the time of the most recent completion among them. It advances whenever **any** one of those jobs completes a new run, so this expresses **OR** semantics — the job fires when job A _or_ job B _or_ … finishes. It is monotonic (time only moves forward), so it never re-fires on a revert. Add or remove `job_id`s in the `IN` list for any number of upstream jobs; a single ID covers the "one upstream job" case.

```sql
-- Fires once whenever ANY of the listed jobs completes a run.
-- result_state IS NOT NULL keeps only finished runs, so in-progress rows don't fire early.
SELECT max(period_end_time) AS last_completion
FROM system.lakeflow.job_run_timeline
WHERE job_id IN (<upstream_job_id_1>, <upstream_job_id_2>)
  AND run_type = 'JOB_RUN'
  AND result_state IS NOT NULL
```

- For "completed **successfully**", use `result_state = 'SUCCEEDED'` instead of `result_state IS NOT NULL`.
- Pair with a `periodic` trigger (the cadence determines how often the condition is checked).
- If the job only needs to run after the upstream jobs finish, a job completion trigger is usually simpler. This skill doesn't cover creating one, so send the user to the Jobs UI to add it, or keep this pattern. Use this pattern when the job must also run on its own schedule, or to combine the check with other checks.

### 2. Run when a specific column gets new values (column-level update)

Mode: `RESULT_VALUE_CHANGES`. `max(<watched_column>)` advances only when that one column receives a new high value, so this fires on updates to a **specific column** — not on every write to the table. That is what a plain table-update trigger can't express: a table-update trigger fires on _any_ commit to the table, while this ignores writes that don't move the watched column. It also composes — because it's a condition layered on the primary trigger, you can require it _and_ another check (an AND gate) instead of firing on the table alone. If you only want "the table changed at all", use a table-update trigger instead; reach for this when the column matters.

```sql
SELECT max(<watched_column>) AS latest_value
FROM <catalog>.<schema>.<table>
```

- Use it when the watched column carries meaning — fire when a `price` / `status` / watermark column advances, but ignore backfills or metadata-only rewrites that touch other columns.
- On an empty table this returns one row with NULL — still a valid baseline; the first value then fires.
- Late-arriving rows with _lower_ values do not move `max()`. If every write must react, use a value that reflects all writes instead (e.g. `count(*)`, or a table-version/commit column).
- Do **not** write the "freshness window" gate (`... WHERE event_ts > now() - INTERVAL 1 HOUR` in `QUERY_RETURNS_ROWS` mode): evaluations are not spaced exactly one interval apart, so it both misses data and double-fires.

### 3. Run only when data-quality checks pass

Mode: `QUERY_RETURNS_ROWS` (a gate). The check lives in `HAVING`/`WHERE` so a failing check returns zero rows.

```sql
SELECT 1
FROM <catalog>.<schema>.<dq_results_table>
WHERE table_name = '<monitored_table>'
HAVING avg(score) > <threshold>
```

- This is the intended use of a gate: while quality is healthy, each trigger event starts a run; when quality degrades, runs are held back.
- Combine multiple checks with `AND` in the `HAVING` clause, or with `SELECT 1 WHERE <check1> AND <check2>` using scalar subqueries.

### 4. Run only when enough unprocessed rows have accumulated

Reference intent: "Only trigger the job if there are at least 1000 unprocessed rows in the raw transactions table", typically on a job that already has a `table_update` trigger on that table.

Mode: `QUERY_RETURNS_ROWS`. This gate is **self-resetting**: the triggered job processes the backlog, which drops the count below the threshold again — so re-evaluation per trigger event is exactly right.

```sql
SELECT 1
FROM <catalog>.<schema>.<table>
WHERE <unprocessed_marker>          -- e.g. processed_at IS NULL, or processed = false
HAVING count(*) >= <threshold>
```

- **Ask the user how "unprocessed" is determined** (flag column, NULL timestamp, watermark/offset table) — never guess the marker.
- Attach the condition _next to_ the user's existing `table_update` block inside `trigger` (re-send the whole trigger; see SKILL.md replacement semantics).
- If nothing ever resets the count (the table only grows), this gate fires on every event once the threshold is passed. For that "crossed a threshold once" intent use `RESULT_VALUE_CHANGES` on the boolean instead: `SELECT count(*) >= <threshold> AS threshold_met FROM <table>` — it fires when the value flips (note it also fires if the value flips back).

### 5. Run only when all upstream tables are current for the same day

Mode: `QUERY_RETURNS_ROWS` (a gate). Pairs with a `table_update` trigger in `ANY_UPDATED` mode: any upstream update triggers an evaluation, and the gate holds runs back until every upstream is current — regardless of update order, reprocessing, or late arrivals.

```sql
SELECT 1
WHERE (SELECT max(<ts_column>) FROM <catalog>.<schema>.<upstream_a>) >= current_date()
  AND (SELECT max(<ts_column>) FROM <catalog>.<schema>.<upstream_b>) >= current_date()
```

- Adapt the predicate to the user's notion of "current" (processing-day column equality, watermark table, etc.).
- This is the recommended fix when a user complains that `ALL_UPDATED` table triggers misbehave with out-of-order or same-day reprocessed updates.

### 6. Run only on certain days or within a time window

Mode: `QUERY_RETURNS_ROWS` (a time gate). Put the time check in `WHERE` so the query returns **zero rows** outside the allowed window. Never write it as a bare boolean (`SELECT date_format(current_date(), 'E') = 'Mon'`) — that always returns a row, so it always fires (see the bare-boolean pitfall above).

```sql
-- Run only on Mondays. Use 'Tue' / 'Wed' / … , or `IN ('Mon','Wed','Fri')` for several days.
SELECT 1 WHERE date_format(current_date(), 'E') = 'Mon'
```

```sql
-- Run only within a daily time window (start/end hour, inclusive) — e.g. 8 and 18 for business hours.
SELECT 1 WHERE hour(current_timestamp()) BETWEEN <start_hour> AND <end_hour>
```

- For a pure time restriction, a cron schedule (e.g. `0 0 12 ? * MON`) or an activation window is usually the better tool. Reach for a SQL condition here only when the time check must combine with a data check (e.g. "on Mondays **and** the upstream table is fresh").
- `current_date()` / `current_timestamp()` evaluate in the warehouse session's timezone. If the user's "day" or "hours" are in a specific zone, convert explicitly, e.g. `hour(from_utc_timestamp(current_timestamp(), 'America/Los_Angeles'))`.

### 7. Use a different catalog per environment

Mode: either; the example is a `QUERY_RETURNS_ROWS` gate. The job parameter holds the catalog, so the same query works in every environment. Job parameter: `{"name": "catalog", "default": "<dev_catalog>"}`.

```sql
SELECT 1
FROM IDENTIFIER(:catalog || '.<schema>.<table>')
HAVING count(*) > 0
```

- Change the catalog by changing the job parameter's default (for example per bundle target), not the SQL.

### 8. Run only when today's data has arrived

Mode: `QUERY_RETURNS_ROWS` (a daily gate). The trigger date comes from a job parameter, so the check and the run it starts use the same day, in UTC. Job parameter: `{"name": "run_date", "default": "{{job.trigger.time.iso_date}}"}`. With the Math in Parameters preview, use `{{(job.trigger.time - 1.day).iso_date}}` for yesterday's data.

```sql
SELECT 1
FROM <catalog>.<schema>.<table>
WHERE <date_column> = CAST(:run_date AS DATE)
HAVING count(*) > 0
```

- The same job parameter can feed the tasks, so the run processes the day the check found.
- Pair it with a daily schedule. With a more frequent trigger, every check that day passes once the data is there, so the job runs on each of them.
- `run_date` is the UTC date. If the schedule's `timezone_id` is not UTC, the local day can differ: a 06:00 `Asia/Tokyo` schedule fires at 21:00 UTC the day before. Then use `{"name": "run_ts", "default": "{{job.trigger.time.iso_datetime}}"}` and compare with `to_date(from_utc_timestamp(CAST(:run_ts AS TIMESTAMP), '<timezone_id>'))`.

### 9. Run only when a threshold set in the job is reached

Mode: `QUERY_RETURNS_ROWS`. The threshold is a job parameter, so it can change without editing the SQL. Job parameter: `{"name": "min_rows", "default": "1000"}`.

```sql
SELECT 1
FROM <catalog>.<schema>.<table>
WHERE <unprocessed_marker>
HAVING count(*) >= CAST(:min_rows AS BIGINT)
```

- The value is a string, so the `CAST` is required.

## When a condition fails

Show the full error and do not retry automatically. Common causes:

- The saved query or `.sql` file does not exist, is not accessible to the run-as identity, or was deleted or archived after the condition was configured.
- The file is not a single SQL statement, or is larger than 1 MB.
- The query uses `{{ }}` query parameters, or a marker gets no value: the job has no parameter with that name, its value has a reference a check can't fill in, or it has a per-trigger override (see **Job parameters in the query**).
- The warehouse does not exist, or the run-as identity cannot use it.
- `RESULT_VALUE_CHANGES` was selected, but the query returns more than one cell, or the cell exceeds 1 MB.
- The query contains write statements.
- The query did not finish within the evaluation timeout (5 minutes by default), which cancels the statement and starts no run.

## After drafting

1. Show the user the final SQL and state which mode it requires and why.
2. Remind them the query must finish well within the evaluation timeout on the chosen warehouse.
3. If the result shape matters (`RESULT_VALUE_CHANGES`), tell them it must return exactly one row and one column — suggest they run it once in the SQL editor to confirm.
4. Continue with the SKILL.md workflow (save the query, then attach the condition).
