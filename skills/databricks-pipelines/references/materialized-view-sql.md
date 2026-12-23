# Materialized Views in SQL

A materialized view stores the result of a batch query; a refresh re-runs that query so the stored result stays equivalent to it. Two authoring contexts share most of the definition grammar, the refresh semantics and the constraints. They differ in a few clauses and statements, listed under **Shared SQL definition**, and in how refreshes are orchestrated.

## Choose the authoring context

- **Standalone materialized view** — defined outside Lakeflow Spark Declarative Pipeline source, from a SQL warehouse or a supported notebook on serverless general compute, with `CREATE [OR REFRESH | OR REPLACE] MATERIALIZED VIEW`. Refreshed manually, on a schedule, or on upstream change. Use **Shared SQL definition** and **Shared refresh semantics**, then **Standalone materialized views**; do NOT apply `PRIVATE`, the pipeline lifecycle, or pipeline tools.
- **Pipeline-defined materialized view** — declared in pipeline source with `CREATE [OR REFRESH | OR REPLACE] [PRIVATE] MATERIALIZED VIEW` and refreshed through pipeline updates; it takes no standalone `SCHEDULE` / `TRIGGER ON UPDATE` clause. Use **Shared SQL definition** and **Shared refresh semantics**, then **Materialized views in Lakeflow Spark Declarative Pipelines**.

The **Constraints common to both contexts** section at the end applies regardless of context.

## Shared SQL definition

Both contexts use this shape:

```sql
CREATE [OR REFRESH | OR REPLACE] MATERIALIZED VIEW view_name
  [ (column_list) ]
  [ view_clauses ]   -- PARTITIONED BY or CLUSTER BY, COMMENT, TBLPROPERTIES, WITH ROW FILTER
AS query
```

Context-specific syntax that generated definitions most often get wrong (not a complete list):

- **Pipeline only:** `PRIVATE` (`CREATE OR REFRESH PRIVATE MATERIALIZED VIEW`), and `LOCATION` in Hive metastore pipelines.
- **Standalone only:** the `SCHEDULE` and `TRIGGER ON UPDATE` clauses, and the separate `ALTER MATERIALIZED VIEW` and `REFRESH MATERIALIZED VIEW` statements. None of these go in pipeline source.

The `CREATE MATERIALIZED VIEW` page of the Databricks SQL reference (standalone) and of the Lakeflow Spark Declarative Pipelines SQL reference (pipeline) are the source of truth for what each context accepts; check them for any clause this guide doesn't cover. The points below are where generated definitions most often go wrong:

- **`PRIVATE`** (pipeline-only) keeps the view out of the metastore. Use it only for an intermediate you add, or when the request asks for it. A materialized view the request names for this pipeline to create stays published unless explicitly requested private, even when it is called a helper, dedup or lookup step, only feeds other datasets, or isn't in the consumer list.
- **Clustering:** prefer `CLUSTER BY (col [, ...])` (liquid clustering) over `PARTITIONED BY`; the two are mutually exclusive. `CLUSTER BY AUTO`, with no parentheses, lets Databricks choose the keys; `CLUSTER BY (AUTO)` and an explicit column list do not.
- **Column list** only when a column needs a type, `NOT NULL`, `COMMENT`, a generated column (`GENERATED ALWAYS AS (expr)`), a `MASK`, or a constraint. Non-column expressions in the query need an explicit alias either way. `PRIMARY KEY` / `FOREIGN KEY` are informational (Unity Catalog only, not enforced), and a `PRIMARY KEY` column must be declared `NOT NULL`.
- **Column mask** (Public Preview): `ssn STRING MASK catalog.schema.ssn_mask_fn USING COLUMNS (region)` in the column list.
- **Row filter** (Public Preview): `WITH ROW FILTER catalog.schema.filter_fn ON (col [, ...])` as a view clause. The function is a SQL UDF returning BOOLEAN that already exists in Unity Catalog (`CREATE FUNCTION` cannot run inside a pipeline). Rows are dropped when it returns FALSE or NULL; it runs with the owner's rights during refresh and the invoker's during queries. A row filter on a source table forces full refresh of downstream materialized views.
- **Expectations** work in both contexts, in the column list: `CONSTRAINT name EXPECT (expr) [ON VIOLATION { FAIL UPDATE | DROP ROW }]`. Without `ON VIOLATION`, violating rows are kept and counted in the event log. In a pipeline, read the `expectations` guide for more.
- **`TBLPROPERTIES (key = value [, ...])`** sets table properties and never a refresh schedule. `USING` takes `DELTA` (the default, so it can be omitted) or `ICEBERG`.
- **The query is batch Spark SQL.** Read every source, including a streaming table, without `STREAM`. For exactly-once processing of Kafka or Auto Loader data, use a streaming table instead.

```sql
-- Aggregation with liquid clustering
CREATE OR REFRESH MATERIALIZED VIEW daily_sales_summary
CLUSTER BY (sale_date, region)
AS SELECT DATE(order_timestamp) AS sale_date, region,
          COUNT(*) AS order_count, SUM(amount) AS total_revenue
   FROM raw.orders
   GROUP BY ALL;

-- Explicit schema: generated column, column mask and row filter.
-- ssn_mask_fn and filter_by_dept are SQL UDFs already defined in Unity Catalog.
CREATE OR REFRESH MATERIALIZED VIEW employees (
  emp_id BIGINT NOT NULL,
  hired_at TIMESTAMP,
  hire_year INT GENERATED ALWAYS AS (year(hired_at)),
  dept STRING,
  ssn STRING MASK my_catalog.my_schema.ssn_mask_fn USING COLUMNS (dept)
)
WITH ROW FILTER my_catalog.my_schema.filter_by_dept ON (dept)
AS SELECT emp_id, hired_at, dept, ssn FROM source.employees;
```

## Shared refresh semantics

A refresh either recomputes the whole result (full recompute) or processes only changed data (incremental refresh).


For a **pipeline-defined** MV that **isn't** refreshing incrementally (unexpected full recompute) and you need to find out why, follow Step 4a of [pipeline-debugging](pipeline-debugging.md) to read the `planning_information` events of the update that recomputed it (usually a completed update, not a failed one) first — don't guess the cause from this reference.


**Incremental refresh** runs only on **serverless** (not classic compute). A cost model decides per refresh whether to process the changes since the last refresh or fall back to a full recompute; the fallback is automatic when incremental is infeasible or more expensive. Sources must be Delta tables, materialized views, or streaming tables; volumes, external locations and foreign catalogs are never incremental.

- Incremental: `SELECT` of deterministic built-ins and immutable UDFs, `WHERE`, `HAVING`, `GROUP BY`, `WITH`, `UNION ALL`, `INNER` / `LEFT` / `RIGHT` / `FULL OUTER JOIN`, window functions with `PARTITION BY`, `QUALIFY`. Expectations stay incremental unless the view reads from a view that has expectations, or has a `DROP ROW` expectation and `NOT NULL` columns in its schema. Time functions such as `current_date()` only in `WHERE`.
- Projections, filters, joins and `UNION ALL` need row tracking on the source tables. Enable deletion vectors, row tracking and change data feed on sources for the best incremental behavior.

## Standalone materialized views

Applies to materialized views created and refreshed outside a Lakeflow Spark Declarative Pipeline, through a SQL warehouse or a supported notebook on serverless general compute. Manual refresh uses `REFRESH MATERIALIZED VIEW view_name`.

**Warehouse requirement:** a **Pro or Serverless SQL warehouse**. Classic (Standard) warehouses are not supported; do not suggest one for MV creation or refresh.

**Choosing a Refresh Strategy:**

When a user wants to schedule refreshes, recommend in this order:

1. `TRIGGER ON UPDATE` (recommended default) — refreshes when upstream data changes; lowest latency and no refreshes of unchanged data. Throttle with `AT MOST EVERY` (minimum 1 minute). At most 10 upstream sources per view; global limit of 1000 streaming tables and materialized views in this mode.
2. `SCHEDULE EVERY` — fixed interval of HOUR/HOURS (1-72), DAY/DAYS (1-31) or WEEK/WEEKS (1-8). It does NOT support minutes: for a sub-hour interval such as "every 30 minutes" use `SCHEDULE CRON '0 0/30 * * * ? *'`, or `TRIGGER ON UPDATE AT MOST EVERY INTERVAL 30 minutes` when upstream-change-driven refresh is acceptable.
3. `SCHEDULE CRON` — Quartz cron expression. Always include `AT TIME ZONE`.

**Standalone scheduling rules:**

- Scheduling goes in the `SCHEDULE` clause or `ALTER MATERIALIZED VIEW ... ADD SCHEDULE`, never in `TBLPROPERTIES`.
- Do NOT suggest a SQL endpoint, external scheduler, or Oracle-style / other non-Databricks MV syntax.

### Optimizing an existing standalone materialized view

When helping optimize an existing standalone MV using a specific execution, adapt this approach to the user's request, the active agent's instructions, and the available tools:

- Inspect the existing definition and metadata, for example by reading the table with its full table properties; if the output was compacted, fetch the omitted content.
- Base recommendations on the original execution's Query Profile and Query Insights. When supplied, use the profile lookup key for the profile and the original statement ID and query start time for insights.
- Consider preparing a complete `CREATE OR REPLACE MATERIALIZED VIEW` draft for review that preserves the existing name, columns, comments, properties, schedule, clustering, and other clauses unless a change is part of the requested work. A draft is usually sufficient; follow the active workflow's execution and validation instructions and the user's authorization for anything further.

If metadata is incomplete, explain what is missing rather than inventing DDL.

## Materialized views in Lakeflow Spark Declarative Pipelines

Applies to materialized views declared in pipeline source. They are refreshed through pipeline updates — full refresh or incremental computation per the **Shared refresh semantics** section — not through standalone `SCHEDULE`/`TRIGGER ON UPDATE` clauses.

- Materialized views perform batch processing of data
- Streaming tables perform incremental streaming processing — for streaming reads, use the `streamingTable` API guide instead

- **`ai_*` calls in the query (`ai_classify`, `ai_extract`, ...):** before writing one, read `skills/sql-functions/ai_<name>.md` (web) or use the `databricks-ai-functions` skill (CLI) for syntax. A spec's sample call may be legacy v1 (`ARRAY(...)` labels, no options `MAP`); don't copy it.


## Constraints common to both contexts

- Identity columns and default columns are not supported
- Sum aggregates over nullable columns return zero instead of NULL when the last non-NULL value is removed
- OPTIMIZE and VACUUM are unavailable; maintenance runs automatically (Predictive Optimization for standalone materialized views; Lakeflow Spark Declarative Pipelines for pipeline materialized views)
- Table renaming and ownership changes are prohibited
