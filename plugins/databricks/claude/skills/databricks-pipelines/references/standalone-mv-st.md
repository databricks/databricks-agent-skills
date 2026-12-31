# Materialized Views — Refresh Scheduling

## Compute requirement

On a SQL warehouse (the SQL editor or a notebook attached to one), standalone materialized views require a **Pro or Serverless SQL warehouse**. Classic (Standard) warehouses are not supported. From a notebook on serverless general compute, they need no warehouse; see the serverless notebooks section below. Refresh one manually with `REFRESH MATERIALIZED VIEW <name>`.

## Refresh strategy

Recommend in this order:

1. **`TRIGGER ON UPDATE`** — refreshes when upstream data changes. Add `AT MOST EVERY` to throttle (min 1 minute). Max 10 upstream sources; global limit of 1 000 MVs/STs in this mode.
2. **`SCHEDULE EVERY`** — fixed interval. Supports HOUR/HOURS (1–72), DAY/DAYS (1–31), WEEK/WEEKS (1–8). **No minutes** — smallest unit is 1 HOUR, and there is no month unit. For sub-hour or monthly schedules use `SCHEDULE CRON`.
3. **`SCHEDULE CRON`** — Quartz expression, **not** 5-field Unix cron: six fields `seconds minutes hours day-of-month month day-of-week`, with `?` in exactly one of the two day fields (e.g. every 30 minutes is `'0 0/30 * * * ?'`, not `'*/30 * * * *'`; monthly at midnight on the 1st is `'0 0 0 1 * ?'`). Always include `AT TIME ZONE`.

## Scheduling rules

- Use the `SCHEDULE` clause or `ALTER MATERIALIZED VIEW ... ADD SCHEDULE`. Do **not** use `TBLPROPERTIES`.
- For SQL-defined MVs, do **not** suggest an external job or scheduler for refreshes, a SQL endpoint, or Oracle-style or other non-Databricks MV syntax.
- When a `SCHEDULE` clause fails, correct it and keep the refresh. Do **not** remove it to clear the error. A table defined in a Lakeflow Spark Declarative Pipeline takes its schedule from the pipeline settings.

## Serverless notebooks — standalone MVs and streaming tables

In a notebook on serverless compute, when the user wants a derived table kept up to date, recommend a standalone MV (batch source) or streaming table (append-only or streaming source) instead of hand-written `CREATE TABLE AS SELECT`, `INSERT`, or `MERGE` refresh logic. No pipeline is needed. For an unrelated edit to existing code, such as adding a column, make only that edit and don't suggest a standalone table. For a fix, fix the code in place and add at most a one-line note when a standalone table fits. For a one-off write or data correction, write it as asked. When converting an existing table, give the MV or ST a new name, because a standalone MV or ST can't take the name of an existing regular table.

Requires serverless general compute on Databricks Runtime 18.1+.

Keep the language of the user's cell. In a SQL cell, write plain SQL. In a Python cell, or a new cell in a Python notebook, write Python and never add a SQL or `%sql` cell: pass the SQL to `spark.sql()`, which covers `SCHEDULE`, `TRIGGER ON UPDATE`, `REFRESH`, `CONSTRAINT ... EXPECT`, `FLOW AUTO CDC`, and `FLOW REPLACE USING`. Use the decorators (`@dp.materialized_view(name=...)`, or `@dp.table(name=...)` for a streaming source) only when the user asks for them or the cell already uses them. Never put bare SQL in a Python cell.

- **Syntax** — `CREATE OR REPLACE MATERIALIZED VIEW` / `CREATE OR REFRESH STREAMING TABLE`, both with `SCHEDULE` / `TRIGGER ON UPDATE`. Streaming tables (not MVs) also take one inline flow: `FLOW AUTO CDC` (change streams, or `FROM SNAPSHOT ... WITH VERSION` for complete snapshots, Beta), `FLOW REPLACE WHERE`, or `FLOW REPLACE USING` (DBR 18.2+).
- **Compute** — a table refreshes only on the compute type that created it: a table created in a serverless notebook can't be refreshed from a SQL warehouse, and the reverse. On serverless general compute, only the table owner can refresh it, and `REFRESH ... ASYNC` isn't supported.
- **Ingesting files from cloud storage or volumes (S3, ADLS, GCS, `/Volumes/...`)** — streaming table with Auto Loader: `CREATE OR REFRESH STREAMING TABLE t SCHEDULE EVERY 1 DAY AS SELECT * FROM STREAM read_files('s3://...', format => 'json')`. `STREAM` is required. Prefer this over `COPY INTO` or a `writeStream` job, and put a recurring load's `SCHEDULE` on the table rather than scheduling the notebook, unless a job already runs it.
- **Recomputing a rolling window (dynamic partition overwrite, `replaceWhere` jobs)** — streaming table with `FLOW REPLACE WHERE <predicate> BY NAME SELECT ...`; the predicate is applied to the source read automatically, so don't repeat it in the `SELECT`. A full refresh keeps only rows matching the predicate; add `TBLPROPERTIES (pipelines.reset.allowed = 'false')` when older rows must survive. A new table starts with only the predicate's range, so when it replaces an existing table, load the older rows once with `REFRESH STREAMING TABLE <name> WHERE <older range>` (from the source) or `INSERT INTO <name> SELECT * FROM <renamed old table> WHERE <older range>`.
- **`CREATE TABLE ... FLOW` (managed tables)** — pipeline-only (Beta). Standalone, use `CREATE OR REFRESH STREAMING TABLE`.
- **Multiple flows into one table** — separate `CREATE FLOW` statements are pipeline-only. Only one inline flow inside `CREATE OR REFRESH STREAMING TABLE` works standalone; for several flows into one target, union the sources in one query (for an existing streaming table, switching to a union needs a full refresh that reprocesses all source data, so recommend a pipeline when a source doesn't keep its full history) or recommend a Lakeflow Spark Declarative Pipeline.

## Optimizing an existing standalone MV

- Read the definition with **readTable** (`extraDetails: true`); use **fetchOmittedContent** if compacted.
- Base recommendations on the Query Profile and Query Insights (profile lookup key, statement ID, query start time).
- Draft a complete `CREATE OR REPLACE MATERIALIZED VIEW` that preserves name, columns, comments, schedule, and clustering unless the change is explicitly requested.
- If the metadata is incomplete, say what is missing rather than inventing DDL.

## Column comments on an existing standalone MV

Set a column comment in place, without a refresh: `ALTER MATERIALIZED VIEW <name> ALTER COLUMN <col> COMMENT '<text>'` or `COMMENT ON COLUMN <name>.<col> IS '<text>'`. Don't recreate the view with a column list for this, and don't use `ALTER TABLE` or `ALTER VIEW`. In a pipeline, the comment goes in the definition's column list instead.
