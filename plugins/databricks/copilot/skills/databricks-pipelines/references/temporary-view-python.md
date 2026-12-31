Temporary views in Spark Declarative Pipelines define logical datasets without persisting data. Use them for intermediate transformations that feed downstream workloads without needing materialization.

**API Reference:**

**@dp.temporary_view() (preferred) / @dp.view() (alias) / @dlt.view() (deprecated)**
Decorator to define a temporary view.

```python
@dp.temporary_view(
  name="<name>",
  comment="<comment>"
)
def my_view():
    return spark.read.table("source.data")
```

Parameters:

- `name` (str): View name (defaults to function name)
- `comment` (str): View description

**Common Patterns:**

**Pattern 1: Intermediate transformation layer**

```python
# View for shared filtering logic
@dp.temporary_view()
def valid_events():
    return spark.read.table("raw.events") \
        .filter("event_type IS NOT NULL") \
        .filter("timestamp IS NOT NULL")

# Multiple tables consume the view
@dp.materialized_view()
def user_events():
    return spark.read.table("valid_events") \
        .filter("event_type = 'user_action'")

@dp.materialized_view()
def system_events():
    return spark.read.table("valid_events") \
        .filter("event_type = 'system_event'")
```

**Pattern 2: Streaming views**

```python
# Views work with streaming DataFrames too
@dp.temporary_view()
def streaming_events():
    return spark.readStream.table("bronze.events") \
        .filter("event_id IS NOT NULL")

@dp.table()
def filtered_stream():
    return spark.readStream.table("streaming_events") \
        .filter("event_type = 'critical'")
```

**When to use a Private Table instead:**

Use temporary views by default for intermediate logic. Consider a **private streaming table** (`@dp.table(private=True)`) or **private materialized view** (`@dp.materialized_view(private=True)`) only if materializing an expensive intermediate result once would save substantial reprocessing across downstream consumers or pipeline refreshes. Private tables persist materialized data for the pipeline's lifetime. They remain pipeline-scoped like temporary views and are never published to the catalog.

**KEY RULES:**

- Views can return batch (`spark.read`) or streaming (`spark.readStream`) DataFrames
- Views compute on demand when referenced and are never materialized
- Reference views using `spark.read.table("view_name")` or `spark.readStream.table("view_name")`
- Views let downstream tables share transformations without duplicating code
