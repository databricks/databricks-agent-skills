Temporary views in Spark Declarative Pipelines define logical datasets without persisting data. Use them for intermediate transformations that feed downstream workloads without needing materialization.

**API Reference:**

**CREATE TEMPORARY VIEW**
SQL statement to define a temporary view.

```sql
CREATE TEMPORARY VIEW view_name
  [(
    [col_name [COMMENT col_comment] [, ...]]
    [CONSTRAINT expectation_name EXPECT (condition) [ON VIOLATION {DROP ROW | FAIL UPDATE}]] [, ...]
  )]
  [COMMENT view_comment]
  [TBLPROPERTIES (key = value [, ...])]
AS query
```

Parameters:

- `view_name` (identifier): Name of the temporary view
- `col_name` (identifier): Optional column names
- `col_comment` (string): Optional per-column description
- `CONSTRAINT` clauses: Optional data quality expectations on the view's rows; see [expectations-sql](expectations-sql.md)
- `view_comment` (string): Optional view description
- `TBLPROPERTIES` (key-value pairs): Optional table properties
- `query` (SELECT statement): Defines the view's data

**Common Patterns:**

**Pattern 1: Intermediate transformation layer**

```sql
-- View for shared filtering logic
CREATE TEMPORARY VIEW valid_events
AS SELECT * FROM raw.events
WHERE event_type IS NOT NULL
  AND timestamp IS NOT NULL;

-- Multiple tables consume the view
CREATE MATERIALIZED VIEW user_events
AS SELECT * FROM valid_events
WHERE event_type = 'user_action';

CREATE MATERIALIZED VIEW system_events
AS SELECT * FROM valid_events
WHERE event_type = 'system_event';
```

**Pattern 2: Views with streaming sources**

```sql
-- Temporary views work with streaming sources too
CREATE TEMPORARY VIEW streaming_events
AS SELECT * FROM STREAM(bronze.events)
WHERE event_id IS NOT NULL;

-- Downstream streaming table consuming the view
CREATE STREAMING TABLE filtered_stream
AS SELECT * FROM STREAM(streaming_events)
WHERE event_type = 'critical';
```

**When to use a Private Table instead:**

Use temporary views by default for intermediate logic. Consider a **private streaming table** (`CREATE OR REFRESH PRIVATE STREAMING TABLE`) or **private materialized view** (`CREATE OR REFRESH PRIVATE MATERIALIZED VIEW`) only if materializing an expensive intermediate result once would save substantial reprocessing across downstream consumers or pipeline refreshes. Private tables persist materialized data for the pipeline's lifetime. They remain pipeline-scoped like temporary views and are never published to the catalog.

**KEY RULES:**

- Views compute on demand when referenced and are never materialized
- Views are pipeline-private and exist only during pipeline execution
- In downstream tables, reference views with `FROM view_name` or `FROM STREAM(view_name)` for streaming
- Views let downstream tables share transformations without duplicating code
- Temporary views support batch and streaming sources (use `STREAM()` for streaming)
- Views can share names with catalog objects; within the pipeline, references resolve to the temporary view
