# Performance Tuning

Cluster key selection by layer and streaming state size for Spark Declarative Pipelines.

---

## Cluster Key Selection by Layer

### Bronze Layer

Cluster by event type + ingestion date:

**SQL:**

```sql
CREATE OR REFRESH STREAMING TABLE bronze_events
CLUSTER BY (event_type, ingestion_date)
AS SELECT *, CAST(current_date() AS DATE) AS ingestion_date
FROM STREAM read_files('/Volumes/catalog/schema/raw/', format => 'json');
```

**Python:**

```python
@dp.table(name="bronze_events", cluster_by=["event_type", "ingestion_date"])
def bronze_events():
    return (
        spark.readStream.format("cloudFiles")
        .load("/Volumes/catalog/schema/raw/")
        .withColumn("ingestion_date", F.current_date())
    )
```

**Why:** Bronze is filtered by event type for downstream processing and by date for incremental loads.

### Silver Layer

Cluster by primary key + business dimension:

**SQL:**

```sql
CREATE OR REFRESH STREAMING TABLE silver_orders
CLUSTER BY (customer_id, order_date)
AS SELECT order_id, customer_id, amount, CAST(order_timestamp AS DATE) AS order_date
FROM STREAM bronze_orders;
```

**Python:**

```python
@dp.table(name="silver_orders", cluster_by=["customer_id", "order_date"])
def silver_orders():
    return (
        spark.readStream.table("bronze_orders")
        .withColumn("order_date", F.to_date("order_timestamp"))
        .select("order_id", "customer_id", "amount", "order_date")
    )
```

**Why:** Entity lookups (by ID) and time-range queries (by date) are common access patterns.

### Gold Layer

Cluster by aggregation/filter dimensions:

**SQL:**

```sql
CREATE OR REFRESH MATERIALIZED VIEW gold_sales_summary
CLUSTER BY (product_category, year_month)
AS SELECT product_category, DATE_FORMAT(order_date, 'yyyy-MM') AS year_month,
    SUM(amount) AS total_sales, COUNT(*) AS order_count
FROM silver_orders
GROUP BY product_category, DATE_FORMAT(order_date, 'yyyy-MM');
```

**Python:**

```python
@dp.materialized_view(name="gold_sales_summary", cluster_by=["product_category", "year_month"])
def gold_sales_summary():
    return (
        spark.read.table("silver_orders")
        .withColumn("year_month", F.date_format("order_date", "yyyy-MM"))
        .groupBy("product_category", "year_month")
        .agg(F.sum("amount").alias("total_sales"), F.count("*").alias("order_count"))
    )
```

**Why:** Dashboard filters typically use category, region, or time period.

### Selection Guidelines

| Layer  | Good Keys                  | Rationale                            |
| ------ | -------------------------- | ------------------------------------ |
| Bronze | event_type, ingestion_date | Filter by type; date for incremental |
| Silver | primary_key, business_date | Entity lookups + time ranges         |
| Gold   | aggregation_dimensions     | Dashboard filters                    |

**Best practices:**

- First key: Most selective filter (e.g., customer_id)
- Second key: Next common filter (e.g., date)
- Order matters: Most selective first
- Limit to 4 keys (diminishing returns beyond)
- Use `CLUSTER BY AUTO` (SQL) or `cluster_by_auto=True` (Python) if unsure which columns to cluster on

---

## Streaming State Size

Stateful streaming flows (aggregations, deduplication, stream-stream joins) keep state for every distinct key combination, so state grows with the product of the grouping keys' cardinalities. To keep it small:

- **Group on coarser keys**, for example `product_category` (100 values) instead of `product_id` (10K values). This shrinks state but does not stop it from growing.
- **Always add a watermark** on the event-time column so old windows and join matches are dropped. Without one, state keeps every key it has seen. An aggregation only drops state when it groups by a `window` on the watermarked column (or the column itself); a derived key such as `DATE(event_time)` keeps every day. See Windowed Aggregations and Stream-to-Stream Joins in the streaming-table reference ([Python](streaming-table-python.md), [SQL](streaming-table-sql.md)).
- **Split long-horizon rollups:** aggregate per day with a 1-day `window` on the event-time column in a watermarked streaming table, then roll up per month in a materialized view that reads it. The materialized view keeps no streaming state.

Stream-static joins (see "Stream-static join" in the streaming-table reference) keep no join state. Spark broadcasts the static side automatically when its size is below `spark.sql.autoBroadcastJoinThreshold` (a size, not a row count).
