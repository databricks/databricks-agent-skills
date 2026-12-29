---
name: databricks-spark-structured-streaming
description: "Comprehensive guide to Spark Structured Streaming for production workloads. Use when building streaming pipelines, working with Kafka ingestion, implementing Real-Time Mode (RTM), configuring triggers (processingTime, availableNow), handling stateful operations with watermarks, writing custom stateful logic with transformWithState (timers, TTL, per-key state; preferred over applyInPandasWithState and flatMapGroupsWithState for new code), optimizing checkpoints, performing stream-stream or stream-static joins, writing to multiple sinks, or tuning streaming cost and performance."
compatibility: Requires databricks CLI (>= v1.0.0)
metadata:
  version: "0.1.1"
parent: databricks-core
---

# Spark Structured Streaming

Production-ready streaming pipelines with Spark Structured Streaming. This skill provides navigation to detailed patterns and best practices.

## Choose SDP or Structured Streaming first

For a **new** stream that runs always-on or on a schedule (Kafka, Kinesis, Event Hubs, Auto Loader, or a Delta table into Delta), build a Spark Declarative Pipelines (SDP) pipeline with the `databricks-pipelines` skill. Choose its compute, and the performance mode of the job that runs it, with the `databricks-serverless` skill: serverless unless that skill lists a reason the pipeline cannot run there. SDP manages checkpoints, retries, compute, and schema evolution, which this skill's checklist otherwise asks you to handle by hand. For always-on processing, run the pipeline continuously as [databricks-pipelines/references/continuous-pipeline.md](../databricks-pipelines/references/continuous-pipeline.md) (skill `databricks-pipelines`, file `references/continuous-pipeline.md`) describes, and ask the user before creating the always-on schedule.

Use standalone Structured Streaming, and the rest of this skill, when any of these holds:

- The user already runs the stream as a Structured Streaming job or notebook and asks to change, debug, or tune it, not to migrate it.
- The sink or per-batch logic is something an SDP sink or ForEachBatch sink cannot do (see [databricks-pipelines/references/sink-python.md](../databricks-pipelines/references/sink-python.md) (skill `databricks-pipelines`, file `references/sink-python.md`) and [databricks-pipelines/references/foreach-batch-sink-python.md](../databricks-pipelines/references/foreach-batch-sink-python.md) (skill `databricks-pipelines`, file `references/foreach-batch-sink-python.md`)).
- The workload needs Real-Time Mode with an operator or setup that SDP real-time mode does not support (see [databricks-pipelines/references/real-time-mode-sdp.md](../databricks-pipelines/references/real-time-mode-sdp.md) (skill `databricks-pipelines`, file `references/real-time-mode-sdp.md`)).
- The user explicitly asks for Structured Streaming code (`readStream` / `writeStream` in a job or notebook) rather than a pipeline.

When you choose Structured Streaming for a new stream, tell the user in one sentence that SDP is the default for new streams and why this one does not use it.

## Quick Start

```python
from pyspark.sql.functions import col, from_json

# Basic Kafka to Delta streaming
df = (spark
    .readStream
    .format("kafka")
    .option("kafka.bootstrap.servers", "broker:9092")
    .option("subscribe", "topic")
    .load()
    .select(from_json(col("value").cast("string"), schema).alias("data"))
    .select("data.*")
)

df.writeStream \
    .format("delta") \
    .outputMode("append") \
    .option("checkpointLocation", "/Volumes/catalog/checkpoints/stream") \
    .trigger(processingTime="30 seconds") \
    .start("/delta/target_table")
```

## Core Patterns

| Pattern | Description | Reference |
|---------|-------------|-----------|
| **Kafka Streaming** | Kafka to Delta, Kafka to Kafka, Real-Time Mode | See [references/kafka-streaming.md](references/kafka-streaming.md) |
| **Real-Time Mode (RTM)** | Sub-second E2E latency — cluster setup, slot math, supported ops (incl. stream-stream inner join on DBR 18+), `transformWithState`, observability, error classes, delivery semantics | See [references/real-time-mode.md](references/real-time-mode.md) |
| **Lakebase Sink** | Write streaming records into Lakebase Postgres with transactional upserts. Native `format("postgresql")` sink (DBR 18 LTS+) and manual `foreach` sink as a fallback | See [references/lakebase-sink-python.md](references/lakebase-sink-python.md) |
| **Stream Joins** | Stream-stream joins, stream-static joins | See [references/stream-stream-joins.md](references/stream-stream-joins.md), [references/stream-static-joins.md](references/stream-static-joins.md) |
| **Multi-Sink Writes** | Write to multiple tables, parallel merges | See [references/multi-sink-writes.md](references/multi-sink-writes.md) |
| **Merge Operations** | MERGE performance, parallel merges, optimizations | See [references/merge-operations.md](references/merge-operations.md) |
| **Custom State (`transformWithState`)** | Built-in stateful operator or `transformWithState`; timers (`timeMode="ProcessingTime"` never lets `AvailableNow` jobs finish), TTL, initial state, schema evolution, state reader, migrating from `applyInPandasWithState` | See [references/transform-with-state.md](references/transform-with-state.md) |

## Configuration

| Topic | Description | Reference |
|-------|-------------|-----------|
| **Checkpoints** | Checkpoint management and best practices | See [references/checkpoint-best-practices.md](references/checkpoint-best-practices.md) |
| **Stateful Operations** | Watermarks, state stores, RocksDB configuration | See [references/stateful-operations.md](references/stateful-operations.md) |
| **Trigger & Cost** | Trigger selection, cost optimization, RTM | See [references/trigger-and-cost-optimization.md](references/trigger-and-cost-optimization.md) |

## Best Practices

| Topic | Description | Reference |
|-------|-------------|-----------|
| **Production Checklist** | Comprehensive best practices | See [references/streaming-best-practices.md](references/streaming-best-practices.md) |

## Production Checklist

- [ ] Checkpoint location is persistent (UC volumes, not DBFS)
- [ ] Unique checkpoint per stream
- [ ] Fixed-size cluster (no autoscaling for streaming)
- [ ] Monitoring configured (input rate, lag, batch duration)
- [ ] Exactly-once verified (txnVersion/txnAppId)
- [ ] Watermark configured for stateful operations
- [ ] New custom state uses `transformWithState` where supported, with `timeMode="EventTime"` or `"None"` in scheduled or serverless jobs
- [ ] Left joins for stream-static (not inner)
