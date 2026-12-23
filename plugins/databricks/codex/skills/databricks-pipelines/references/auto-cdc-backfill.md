# Backfill an Auto CDC target

A streaming table that an Auto CDC flow writes to accepts only other Auto CDC flows. To load a legacy
table, a history dump or a snapshot into it one time, add a one-time Auto CDC flow next to the ongoing
one. A one-time append flow (`@dp.append_flow(once=True)`, `INSERT INTO ONCE`) into that table fails
validation. Don't use a hand-written MERGE or a full refresh for this either.

Keep the target and its ongoing flow unchanged, and give the one-time flow its own `name`: a flow
without one is named after the target, which the ongoing flow usually already is. Changing the name
of a one-time flow makes it run again. A full refresh of the target re-runs it too, so keep its source
available.

## Seed from a legacy table or history

Add a second `create_auto_cdc_flow(once=True)` / `AUTO CDC ONCE INTO` that replays the legacy rows as
change events. It must match the ongoing flow:

- the same `keys` and the same SCD type;
- a sequencing column of exactly the same data type (cast one side if needed);
- a per-key cutover: each key's first live change must sequence after that key's last seeded row.
  Being later than the global legacy maximum isn't enough. Check a sample of keys after the first
  update.

Auto CDC keeps a deleted key's tombstone only for a limited time (two days by default,
`pipelines.cdc.tombstoneGCThresholdInSeconds`). After that, a seeded row older than the delete brings
the key back, so filter keys the CDC feed already deleted out of the seed.

For SCD Type 2, sequence the seed by the legacy validity start (for example `valid_from`) and let
Auto CDC build `__START_AT`/`__END_AT`; don't write them, and leave legacy columns such as `valid_to`
out of the target. Auto CDC needs a streaming source, also with `once`: `spark.readStream` in Python,
`FROM stream(...)` in SQL.

```python
from pyspark.sql import functions as F

@dp.view
def customers_dump():
    return (
        spark.readStream.table("legacy.customers_dump")
        .withColumn("updated_at", F.lit("2024-12-31 23:59:59").cast("timestamp"))  # same type as the CDC feed
    )

dp.create_auto_cdc_flow(
    name="customers_dump_seed",
    once=True,
    target="customers",
    source="customers_dump",
    keys=["customer_id"],
    sequence_by="updated_at",
    stored_as_scd_type=1,  # same as the ongoing flow
)
```

```sql
CREATE FLOW customers_history_seed
AS AUTO CDC ONCE INTO customers_history
FROM stream(legacy.customers_scd2)
KEYS (customer_id)
SEQUENCE BY valid_from
COLUMNS * EXCEPT (valid_to)
STORED AS SCD TYPE 2;

-- The ongoing flow, unchanged:
CREATE FLOW customers_history_cdc
AS AUTO CDC INTO customers_history
FROM stream(bronze.customers_cdc)
KEYS (customer_id)
SEQUENCE BY change_timestamp
STORED AS SCD TYPE 2;
```

## One authoritative snapshot into an SCD Type 1 target

When the input is a complete copy of the table as of a point in time, a one-time
`AUTO CDC FROM SNAPSHOT` flow can share the target with the ongoing `AUTO CDC` flows. The snapshot
version and the CDC sequence form one ordering: a newer CDC event wins over an older snapshot and the
other way round. A key absent from the snapshot is a delete at the snapshot version, unless a newer
CDC event keeps it. Before you use it, confirm with the user that the snapshot is complete and that keys
missing from it should be deleted. Requirements:

- SCD Type 1 only (not SCD Type 2 or bitemporal), and a triggered pipeline (not continuous);
- exactly one snapshot flow on the target; all flows use the same keys in the same order;
- the snapshot version has exactly the data type of every CDC sequence column;
- no `IGNORE NULL UPDATES` (`ignore_null_updates*`) on the CDC flows, and no expectations on the
  snapshot flow;
- SQL into a target that already has data needs `WITH VERSION`; without it the flow fails with
  `AUTO_CDC_FROM_SNAPSHOT_NON_EMPTY_TARGET_WITHOUT_VERSION`.

```python
from datetime import datetime

backfill_version = datetime(2024, 12, 31, 23, 59, 59)  # TIMESTAMP, like `updated_at`

def dump_once(latest_version):
    if latest_version is None:
        return (spark.read.table("legacy.customers_dump"), backfill_version)
    return None

dp.create_auto_cdc_from_snapshot_flow(
    name="customers_dump_backfill",
    once=True,
    target="customers",
    source=dump_once,
    keys=["customer_id"],
    stored_as_scd_type=1,
)
```

```sql
CREATE FLOW customers_dump_backfill AS
AUTO CDC ONCE INTO customers
FROM SNAPSHOT (SELECT * FROM legacy.customers_dump)
WITH VERSION (
  SELECT TIMESTAMP '2024-12-31 23:59:59' AS version
  WHERE NOT EXISTS (SELECT 1 FROM last_snapshot_version())
)
KEYS (customer_id)
STORED AS SCD TYPE 1;
```

The callback must return a snapshot on its first call. SQL version-query rules:
[auto-cdc-from-snapshot.md](auto-cdc-from-snapshot.md).
