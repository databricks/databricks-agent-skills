# Bitemporal Auto CDC: example, maintenance, and queries

`STORED AS BITEMPORAL` keeps two time axes: business time (`__START_AT`/`__END_AT`, from `SEQUENCE BY`) and system time (`__SYSTEM_START_AT`/`__SYSTEM_END_AT`, from `SYSTEM SEQUENCE BY`). `NULL` in `__END_AT` or `__SYSTEM_END_AT` means open-ended.

## Example

The single-statement form creates the target and its flow together. It works in a Databricks SQL notebook or SQL editor and in a pipeline. Deletes come from an `op` column, which is excluded from the target:

```sql
CREATE OR REFRESH STREAMING TABLE account_balances
FLOW AUTO CDC
FROM STREAM(balance_changes)
KEYS (account_id)
APPLY AS DELETE WHEN op = 'DELETE'
SEQUENCE BY effective_at          -- business time: when the fact was true
SYSTEM SEQUENCE BY ingested_at    -- system time: when we recorded it (required)
COLUMNS * EXCEPT (op)
STORED AS BITEMPORAL;
```

For example, a balance of 100 effective 2026-01-10 is ingested on 2026-01-11, and on 2026-02-03 a correction arrives saying it was actually 90 from 2026-01-10. The table keeps both beliefs: the 100 row gets `__SYSTEM_END_AT = 2026-02-03`, and a 90 row covers the same business period from `__SYSTEM_START_AT = 2026-02-03`. Asking about 2026-01-15 as known on 2026-01-20 returns 100; as known today, 90.

## Maintaining a bitemporal table

- `SYSTEM SEQUENCE BY` reads a column that must already exist in the source; the engine doesn't stamp it. If the source has no recorded time, use when the row arrived: an ingestion timestamp, `_metadata.file_modification_time` for files, or `_commit_timestamp` when reading a change data feed. Both sequence columns must be sortable and can differ in type.
- To correct a value, send the corrected row with the same business time and a later system time. The earlier belief is closed at that system time, not deleted.
- To delete, send a row matching `APPLY AS DELETE WHEN` with the business time when the record stopped existing and the system time when you learned it. The business-time range is closed at the delete's business time, effective from its system time, and earlier beliefs are kept.

## Queries

Filter both axes. Parameterize `B` (business time) and `S` (system time), for example `:as_of_business` and `:as_of_system`, instead of hardcoding them.

**Current belief about the current state** (the everyday view):

```sql
SELECT * FROM account_balances
WHERE __START_AT <= current_timestamp() AND (__END_AT > current_timestamp() OR __END_AT IS NULL)
  AND __SYSTEM_END_AT IS NULL;
```

Use `current_date()` when business time is a date. Don't use `__END_AT IS NULL` for the current state: once a future-effective change is recorded, its row is the open-ended one, so that filter returns the future value and skips the one in effect today.

**What we believed at system time `S` about business time `B`:**

```sql
SELECT * FROM account_balances
WHERE __START_AT <= B AND (__END_AT > B OR __END_AT IS NULL)
  AND __SYSTEM_START_AT <= S AND (__SYSTEM_END_AT > S OR __SYSTEM_END_AT IS NULL);
```

**Business-time history as we know it now** (current beliefs about every period):

```sql
SELECT * FROM account_balances WHERE __SYSTEM_END_AT IS NULL ORDER BY account_id, __START_AT;
```

**Everything we believed at system time `S`** (replay a report as it would have looked if run at `S`):

```sql
SELECT * FROM account_balances
WHERE __SYSTEM_START_AT <= S AND (__SYSTEM_END_AT > S OR __SYSTEM_END_AT IS NULL);
```

**Superseded beliefs** (rows that a later update, correction, or delete replaced, and when). This includes routine in-order updates, not only retroactive corrections:

```sql
SELECT account_id, __START_AT, __END_AT, __SYSTEM_START_AT, __SYSTEM_END_AT AS replaced_at
FROM account_balances WHERE __SYSTEM_END_AT IS NOT NULL;
```

**Join facts on both axes** (each fact sees the version that applied on its business date, as known when the fact was recorded or decided, for example a payment's paid time):

```sql
SELECT p.payment_id, p.paid_at, b.balance
FROM payments p
JOIN account_balances b
  ON b.account_id = p.account_id
  AND b.__START_AT <= p.payment_date AND (b.__END_AT > p.payment_date OR b.__END_AT IS NULL)
  AND b.__SYSTEM_START_AT <= p.paid_at AND (b.__SYSTEM_END_AT > p.paid_at OR b.__SYSTEM_END_AT IS NULL);
```

Use `b.__SYSTEM_END_AT IS NULL` instead of the `paid_at` predicate to join against what is known now.
