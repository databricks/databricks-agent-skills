# Performance Tuning

Cluster key selection and state management strategies for Spark Declarative Pipelines.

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

## State Management for Streaming

Streaming aggregations maintain state for each unique key combination. High cardinality = high memory usage.

### Problem: Unbounded State

```python
# High state: 1M users x 10K products x 100M sessions = massive state
.groupBy("user_id", "product_id", "session_id")
```

### Strategy 1: Reduce Cardinality

Group by coarser dimensions:

**SQL:**

```sql
CREATE OR REFRESH STREAMING TABLE user_category_stats AS
SELECT user_id, product_category, DATE(event_time) AS event_date, COUNT(*) AS events
FROM STREAM bronze_events
GROUP BY user_id, product_category, DATE(event_time);
-- 100 categories instead of 10K products
```

**Python:**

```python
@dp.table(name="user_category_stats")
def user_category_stats():
    return (
        spark.readStream.table("bronze_events")
        .groupBy("user_id", "product_category", F.to_date("event_time").alias("event_date"))
        .agg(F.count("*").alias("events"))
    )
```

### Strategy 2: Use Time Windows

Bound state with windowed aggregations:

**SQL:**

```sql
CREATE OR REFRESH STREAMING TABLE user_hourly_stats AS
SELECT user_id, window(event_time, '1 hour') AS time_window, COUNT(*) AS events
FROM STREAM bronze_events
GROUP BY user_id, window(event_time, '1 hour');
```

**Python:**

```python
@dp.table(name="user_hourly_stats")
def user_hourly_stats():
    return (
        spark.readStream.table("bronze_events")
        .groupBy("user_id", F.window("event_time", "1 hour"))
        .agg(F.count("*").alias("events"))
    )
```

### Strategy 3: Materialize Intermediates

Split streaming and batch aggregations:

**Python:**

```python
# Streaming: Daily aggregation (bounded state per user per day)
@dp.table(name="user_daily_stats")
def user_daily_stats():
    return (
        spark.readStream.table("bronze_events")
        .groupBy("user_id", F.to_date("event_time").alias("event_date"))
        .agg(F.count("*").alias("event_count"))
    )

# Batch: Monthly rollup (no streaming state)
@dp.materialized_view(name="user_monthly_stats")
def user_monthly_stats():
    return (
        spark.read.table("user_daily_stats")
        .groupBy("user_id", F.date_trunc("month", "event_date").alias("month"))
        .agg(F.sum("event_count").alias("total_events"))
    )
```

**SQL:**

```sql
-- Streaming: Daily aggregation
CREATE OR REFRESH STREAMING TABLE user_daily_stats AS
SELECT user_id, DATE(event_time) AS event_date, COUNT(*) AS event_count
FROM STREAM bronze_events
GROUP BY user_id, DATE(event_time);

-- Batch: Monthly rollup
CREATE OR REFRESH MATERIALIZED VIEW user_monthly_stats AS
SELECT user_id, DATE_TRUNC('month', event_date) AS month, SUM(event_count) AS total_events
FROM user_daily_stats
GROUP BY user_id, DATE_TRUNC('month', event_date);
```

---

## Join Optimization

### Stream-to-Static (Efficient)

Join streaming facts with small static dimensions:

```python
@dp.table(name="sales_enriched")
def sales_enriched():
    sales = spark.readStream.table("bronze_sales")
    products = spark.read.table("dim_products")  # Small, will broadcast
    return sales.join(products, "product_id", "left")
```

**Best practice:** Keep static dimensions small (<10K rows) for automatic broadcast.

### Stream-to-Stream (Stateful)

Use time bounds to limit state retention:

```python
@dp.table(name="orders_with_payments")
def orders_with_payments():
    orders = spark.readStream.table("bronze_orders")
    payments = spark.readStream.table("bronze_payments")
    return orders.join(
        payments,
        (orders.order_id == payments.order_id) &
        (payments.payment_time >= orders.order_time) &
        (payments.payment_time <= orders.order_time + F.expr("INTERVAL 1 HOUR")),
        "inner"
    )
```

**Why time bounds matter:** Without bounds, state grows indefinitely waiting for matches.
