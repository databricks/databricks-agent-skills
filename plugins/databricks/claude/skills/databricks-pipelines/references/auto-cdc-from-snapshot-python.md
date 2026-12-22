# Auto CDC from periodic snapshots (Python)

For a source that delivers a complete copy of the data each time (daily dumps, batch extracts).
Choose by what each input is, not by its columns. A complete copy of the table (rows missing from
the new copy were deleted) is a snapshot, even if its rows carry an `updated_at` or version column.
A feed of changed rows or change events (inserts, updates and deletes, ordered by a sequencing
column) uses `create_auto_cdc_flow` in `auto-cdc-python.md`, which also has the SCD Type 1 vs Type 2
guide.

`apply_changes_from_snapshot()` is the older, deprecated name. Write every new flow with
`create_auto_cdc_from_snapshot_flow()`, including in files that `import dlt` or already call
`apply_changes_from_snapshot()` (use `dlt.create_auto_cdc_from_snapshot_flow()` there). Leave
existing calls unchanged unless asked.

**API Reference:**

**dp.create_auto_cdc_from_snapshot_flow() / dlt.create_auto_cdc_from_snapshot_flow()**
Applies CDC from full snapshots by comparing to previous state. Automatically infers inserts, updates, deletes.

```python
dp.create_auto_cdc_from_snapshot_flow(
  target="<target-table>",
  source=<source-table-name-or-callable>,
  keys=["key1", "key2"],
  stored_as_scd_type=1,
  track_history_column_list=None,
  track_history_except_column_list=None
)
```

Parameters:

- `target` (str): Target table name (must exist). **Required.** The target cannot have an identity column (`GENERATED ... AS IDENTITY`).
- `source` (str or callable): **Required.** Can be one of:
  - **String**: Source table name containing the full snapshot (most common)
  - **Callable**: Function for processing historical snapshots with type `SnapshotAndVersionFunction = Callable[[SnapshotVersion], SnapshotAndVersion]`
    - `SnapshotVersion = Union[int, str, float, bytes, datetime.datetime, datetime.date, decimal.Decimal]`
    - `SnapshotAndVersion = Optional[Tuple[DataFrame, SnapshotVersion]]`
    - Function receives the latest processed snapshot version (or None for first run)
    - Must return `None` when no more snapshots to process
    - Must return tuple of `(DataFrame, SnapshotVersion)` for next snapshot to process
    - Snapshot version is used to track progress and must be comparable/orderable
- `keys` (list): Primary key columns. **Required.**
- `stored_as_scd_type` (int): `1` for latest (default), `2` for history
- `track_history_column_list` (list): Columns to track history for (SCD Type 2)
- `track_history_except_column_list` (list): Columns to exclude from history tracking

**Common Patterns:**

**Pattern 1: Table source**

```python
dp.create_streaming_table(name="products")

@dp.materialized_view(name="product_snapshot")
def product_snapshot():
    return spark.read.table("source.daily_product_dump")

dp.create_auto_cdc_from_snapshot_flow(
    target="products",
    source="product_snapshot",  # String table name - most common
    keys=["product_id"],
    stored_as_scd_type=1
)
```

**Pattern 2: Callable for historical snapshots**

```python
dp.create_streaming_table(name="products")

# Define a callable to process historical snapshots sequentially
def next_snapshot_and_version(latest_snapshot_version: Optional[int]) -> Optional[Tuple[DataFrame, int]]:
    if latest_snapshot_version is None:
        return (spark.read.load("products.csv"), 1)
    else:
        return None

dp.create_auto_cdc_from_snapshot_flow(
    target="products",
    source=next_snapshot_and_version,  # Callable function for historical processing
    keys=["product_id"],
    stored_as_scd_type=1
)
```
