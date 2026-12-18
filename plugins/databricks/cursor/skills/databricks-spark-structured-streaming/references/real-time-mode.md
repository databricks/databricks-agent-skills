---
name: real-time-mode
description: Real-Time Mode (RTM) for Spark Structured Streaming on Databricks — sub-second end-to-end latency. Use when building realtime apps, kafka→kafka pipelines, low-latency operational pipelines, or any streaming workload with SLAs measured in milliseconds rather than seconds.
---

# Real-Time Mode (RTM)

RTM is a Structured Streaming execution mode that processes records continuously instead of in micro-batches. It is the only Spark Streaming surface that achieves sub-second end-to-end latency (as low as 5 ms).

**When to reach for RTM.** RTM requires a continuously running Classic cluster — autoscaling and spot are disabled (see [Cluster setup](#cluster-setup) below) and there is no scale-to-zero mode. That makes it materially more expensive than `processingTime` micro-batch or `availableNow` scheduled runs. For demos, prototypes, or workloads without a real sub-second SLA, don't default to RTM. Validate with the user before recommending it, and make sure they know the compute will be up 24/7.

For broader streaming topics (checkpoints, watermarks, micro-batch tuning), see the other references in this skill. This file covers only what is RTM-specific.

## Cluster setup

RTM has hard cluster requirements. Get any of these wrong and the stream either won't start or won't be low-latency.

| Setting | Required value | Notes |
|---|---|---|
| DBR | **16.4 LTS minimum, 18.1+ recommended** | Per the [GA blog](https://www.databricks.com/blog/announcing-general-availability-real-time-mode-apache-spark-structured-streaming-databricks): "we recommend DBR 18.1 for the latest features and optimizations." DBR 18+ is also required for stream-stream inner join (see [Supported operations](#supported-operations)) and DBR 18.2+ resolves a known latency floor with Python `transformWithState` at <5 rec/sec. |
| Compute type | **Classic compute** (Dedicated or Standard access mode) | Standard supports Python only. Serverless is NOT supported for standalone RTM — only inside SDP-on-RTM (see [SDP real-time mode](../../databricks-pipelines/references/real-time-mode-sdp.md) (skill `databricks-pipelines`, file `references/real-time-mode-sdp.md`)). |
| Autoscaling | **Off** | Streaming clusters must be fixed-size. |
| Photon | **Off** | Incompatible with RTM. |
| Spot instances | **Off** | Interruptions break the stream. |
| Spark conf | `spark.databricks.streaming.realTimeMode.enabled = true` | Required to enable RTM at all. Set in cluster Advanced Options → Spark config. |

For latency-sensitive Python UDFs, use **Dedicated** access mode — Standard's security isolation adds overhead.

**Don't set `spark.sql.execution.arrow.maxRecordsPerBatch` to `1` on DBR 19+.** RTM batches input rows by time for every UDF it supports, on all compute types: a batch closes after about 10 ms or at the max batch size, whichever comes first, which already balances latency and throughput. Only on DBR 18 LTS and below is batching count-only — there, set it to `1` for latency, or to 100+ for pandas UDFs (they perform poorly at `1`; prefer Arrow UDFs).

## Trigger and output mode

**Python:**
```python
.trigger(realTime="5 minutes")
.outputMode("update")
```

**Scala:**
```scala
import org.apache.spark.sql.execution.streaming.RealTimeTrigger
import org.apache.spark.sql.streaming.OutputMode

.trigger(RealTimeTrigger.apply("5 minutes"))
.outputMode(OutputMode.Update())
```

Two things people get wrong:

1. **The `"5 minutes"` is the long-running batch duration** (sometimes called the checkpoint interval) — not a "fire every 5 minutes" trigger. RTM is continuous; the duration controls how often the engine pauses to checkpoint between long-running batches. Set it to **at least 5 minutes in production** — shorter intervals cause frequent multi-second pauses; longer intervals mean more potential reprocessing on restart. Inter-batch time should stay ≤3 seconds (≤1% of the batch duration) or P99 latency rises. For development or debugging, dropping to 1 minute is fine if you want to see metrics emit more frequently.
2. **Output mode must be `update`.** RTM does not support `append` or `complete`.

## Slot math

RTM runs **all pipeline stages simultaneously** (unlike micro-batch, which can reuse slots stage by stage). The cluster's **total worker vCPUs must be ≥ the sum of partitions across every stage** — slots and CPU cores are equivalent for RTM sizing.

| Pipeline shape | Slots / vCPUs needed |
|---|---|
| Stateless: Kafka source (`maxPartitions=8`) → Kafka sink | 8 |
| + one shuffle (group by, dedup) with `spark.sql.shuffle.partitions=20` | 8 + 20 = 28 |
| + one explicit `.repartition(20)` | 8 + 20 + 20 = 48 |

If `maxPartitions` is unset, the source partition count equals the Kafka topic's partition count. If under-sized, the query throws an insufficient-task-slots error at start and stalls or fails.

RTM supports **multiple shuffle stages in one query**, whether or not real-time watermark propagation is on. The only shuffle limits apply to queries that use `withWatermark` while propagation is on (the default for new queries in DBR 19.16+): **no shuffle before `withWatermark`**, and **at most one shuffle between a stateful operator and the closest `withWatermark` or stateful operator before it**. See [Query shapes that aren't supported](#query-shapes-that-arent-supported).

## Supported sources and sinks

| Source / sink | As source | As sink |
|---|---|---|
| Kafka | ✓ | ✓ |
| Event Hubs (via Kafka connector) | ✓ | ✓ |
| Kinesis (EFO mode recommended) | ✓ | ✗ |
| AWS MSK | ✓ | ✗ |
| Rate (demos) | ✓ | N/A |
| Delta | ✗ | ✗ |
| Auto Loader / `cloudFiles` | ✗ | N/A |
| Files / object storage directly | ✗ | N/A |
| Google Pub/Sub | ✗ | ✗ |
| Apache Pulsar | ✗ | ✗ |
| Custom sink via `foreach` (Python class or Scala `ForeachWriter`) | N/A | ✓ |
| `foreachBatch` | N/A | ✗ |

**File-based sources (Auto Loader, direct file reads, Delta) are NOT supported in RTM.** They belong to micro-batch streaming. If your data lives in files and you need sub-second latency, ingest into Kafka / Event Hubs first.

For writing into Lakebase Postgres, see [lakebase-sink-python.md](lakebase-sink-python.md). That file covers both the native `format("postgresql")` sink (generally available, preferred when available) and a manual `foreach` sink as a fallback (which also serves as a worked example of the per-partition `foreach` lifecycle for sinks to non-Lakebase targets like Redis or Cassandra).

## Supported operations

### Stateless (lower cost, lower latency)

- Projections (`select`, `withColumn`), filters
- `union` of multiple streams
- **`repartition(N)`** — requires `spark.conf.set("spark.sql.execution.sortBeforeRepartition", "false")` set first; without it, repartition inserts a sort that destroys low-latency behavior with no warning.
- **Stream-static join** — broadcast-only. Wrap the static side in `broadcast(spark.read...)` and ensure it fits in memory.

### Stateful (higher cost, requires more slots)

- `dropDuplicates` **and `dropDuplicatesWithinWatermark`** for deduplication (both supported — see note below)
- Tumbling and sliding windowed aggregations (watermark required for state cleanup)
- Simple aggregations: `groupBy(...).count()`, `sum`, `avg`, etc.
- **Stream-stream inner join** — supported on **DBR 18+** with five Spark configs (see [Stream-stream inner join](#stream-stream-inner-join-dbr-18) below).
- `transformWithState` for custom state (see below)
- **Multi-step stateful queries (DBR 19+)** — chain stateful operators, e.g. `dropDuplicates` → `transformWithState`, or a stream-stream join feeding another stateful operator.

> **Note on `dropDuplicatesWithinWatermark`:** the [RTM reference](https://docs.databricks.com/aws/en/structured-streaming/real-time/reference) marks it **supported** in standalone Structured Streaming RTM (state is kept unbounded — pass the event-time column so state can evict). A `STREAMING_REAL_TIME_MODE.DROP_DUPLICATES_WITHIN_WATERMARK_NOT_SUPPORTED` error class exists in the catalog, but the existence of the class does not make the operator unsupported here — it is not raised on this surface. It *is* raised on Lakeflow/SDP RTM, where the operator is genuinely unsupported (see [databricks-pipelines/references/real-time-mode-sdp.md](../../databricks-pipelines/references/real-time-mode-sdp.md) (skill `databricks-pipelines`, file `references/real-time-mode-sdp.md`)). Do **not** replace `dropDuplicatesWithinWatermark` with `dropDuplicates` in standalone RTM.

### Not supported in RTM

- Session windows
- **Outer / left-semi / left-anti stream-stream joins** — RTM stream-stream join is inner-only (`STREAMING_REAL_TIME_MODE.STREAM_STREAM_JOIN_NON_INNER_NOT_SUPPORTED`)
- `flatMapGroupsWithState` and `mapGroupsWithState` (older APIs)
- `foreachBatch`, `mapPartitions`, and its Python equivalents `mapInPandas` / `mapInArrow` (they fail with `STREAMING_REAL_TIME_MODE.OPERATOR_OR_SINK_NOT_IN_ALLOWLIST`). A scalar UDF alone is not a drop-in replacement because it maps one row to one row. To get the same behavior, combine scalar UDFs with [complex types](https://docs.databricks.com/aws/en/semi-structured/complex-types) (for example, return an array and `explode` it) or `filter`, as described in the [RTM `mapPartitions` limitation](https://docs.databricks.com/aws/en/structured-streaming/real-time/limitations#mappartitions-limitation).
- `transformWithStateInPandas` — use the row-based Python API
- Output modes `append` and `complete`
- Event-time timers inside `transformWithState` **when real-time watermark propagation is off** (supported on DBR 19+ with it on — see [`transformWithState` behavior change](#transformwithstate-behavior-change))
- Checkpoint format v1
- Union with batch sources; union of two identical streaming sources

> **Note on async progress tracking and async state checkpointing:** starting in DBR 18 LTS, RTM **enables both by default** — async progress tracking for stateless queries, async state checkpointing for stateful queries. Don't configure or disable either; an explicit `asyncProgressTrackingEnabled` option or `spark.databricks.streaming.statefulOperator.asyncCheckpoint.enabled` conf overrides the default. The one constraint is that the async progress tracking checkpoint interval must be `0` (the RTM default); a non-zero value raises `STREAMING_REAL_TIME_MODE.ASYNC_PROGRESS_TRACKING_CHECKPOINTING_INTERVAL_NON_ZERO`.

The full supported-/unsupported-features matrix lives at [RTM reference](https://docs.databricks.com/aws/en/structured-streaming/real-time/reference).

## Stream-stream inner join (DBR 18+)

Available on DBR 18 and above with multiple Spark configs set. **Only inner joins** are supported — outer/semi/anti throw `STREAMING_REAL_TIME_MODE.STREAM_STREAM_JOIN_NON_INNER_NOT_SUPPORTED`. Setup (from the [RTM setup doc](https://docs.databricks.com/aws/en/structured-streaming/real-time/setup)):

```python
spark.conf.set("spark.databricks.streaming.realTimeMode.streamStreamJoin.enabled", "true")
spark.conf.set("spark.sql.streaming.join.stateFormatVersion", "4")
spark.conf.set("spark.sql.streaming.join.stateFormatV4.enabled", "true")
spark.conf.set("spark.sql.streaming.stateStore.rocksdb.mergeOperatorVersion", "2")
spark.conf.set("spark.sql.streaming.realTimeMode.controlMessage.enabled", "true")
```

State format v4 is what enables non-blocking iteration over both sides — required because RTM continuously processes records and can't sit idle waiting on either side. The non-blocking-iteration requirement also surfaces as `STREAMING_REAL_TIME_MODE.STREAM_STREAM_JOIN_POLLING_REQUIRED` when a source can't satisfy it.

For broadcast stream-static joins (the long-standing RTM-compatible enrichment pattern, available on all RTM DBRs), see [stream-static-joins.md](stream-static-joins.md) — wrap the static side in `broadcast()`.

## Real-time watermark propagation (DBR 19+)

With real-time watermark propagation, each stateful operator advances its watermark, cleans up state, fires event-time timers, and passes the watermark downstream **in real time** instead of only at batch boundaries. It's what makes event-time timers in `transformWithState` and multi-step stateful queries work in RTM.

**On by default for new RTM queries in DBR 19.16+.** Earlier DBR 19 releases leave it off. To go back to the previous behavior (watermark advances only at batch boundaries), set this before the query starts, in the session or the cluster's Spark config:

```python
spark.conf.set("spark.databricks.streaming.realTimeMode.realTimeWatermark.enabled", "false")
```

- **The setting is pinned in the checkpoint.** A query keeps the value it started with across restarts from the same checkpoint, including queries whose checkpoint predates the new default (they stay off). To change it for an existing query, restart from a new checkpoint.
- **Behavior change for new stateful queries:** more aggressive late-event filtering and shorter state retention than the batch-boundary semantics. Validate in pre-production before running new stateful queries in production.

### Min-of-max watermark

With propagation on, RTM uses **min-of-max** semantics for every RTM-supported source: for each `withWatermark`, track the max event time per source partition; the watermark is the **min** of those per-partition maxes, minus the delay. The watermark moves only as fast as the slowest source partition, so a fast partition can't make a slower partition's events late.

- **What a "source partition" is:** for most sources, each Spark input partition. **Kafka and Kinesis are exceptions** — they track each Kafka topic partition / Kinesis shard, even when one Spark input partition reads several (e.g. `maxPartitions` lower than the topic-partition count). A slow topic partition still holds back the watermark when it shares a task with faster ones.
- **Idle partitions stall the watermark for that batch.** Only one watermark value is persisted between batches (not one per partition), so if any source partition gets no data during a batch, the watermark doesn't advance in that batch.
- **With propagation off**, RTM uses **max-of-max** (max event time across all partitions, minus the delay), same as micro-batch.
- Multiple `withWatermark` inputs to one stateful operator (e.g. a stream-stream join) combine under [`spark.sql.streaming.multipleWatermarkPolicy`](https://docs.databricks.com/aws/en/structured-streaming/watermarks#multiple-watermarks) (default `min`).

### Query shapes that aren't supported

In a query that uses `withWatermark` with propagation on, these shapes are rejected when a batch is planned, before any task runs. Other queries have no shuffle limit.

- **A shuffle before `withWatermark`**, e.g. `repartition(n).withWatermark(...)` → `STREAMING_REAL_TIME_WATERMARK_PROPAGATION.SHUFFLE_NOT_SUPPORTED_BEFORE_WATERMARK`.
- **More than one shuffle between a stateful operator and the closest `withWatermark` or stateful operator before it** → `STREAMING_REAL_TIME_WATERMARK_PROPAGATION.MULTIPLE_SHUFFLES_NOT_SUPPORTED`. Each input of a stateful operator is checked separately, so each join input gets its own one-shuffle budget. Example: `withWatermark(...)` → `repartition(2)` → `groupByKey(...).transformWithState(...)` has two shuffles (the `repartition` and the `groupByKey`).

The usual fix for both is to remove the explicit `repartition`. If the workload genuinely needs one of these shapes, tell the user to contact Databricks support; don't suggest turning propagation off as a workaround.

## `transformWithState` behavior change

`transformWithState` is also the main escape hatch for working around RTM's other restrictions — many things RTM doesn't support natively (event-time-window-like behavior, custom join logic, complex multi-row state transitions) can be implemented inside a stateful processor.

The single semantic difference to know:

**In RTM, `handleInputRows` is called once per row.** In micro-batch, it's called once per key per batch, with the iterator carrying all values for that key.

If you write a `StatefulProcessor` assuming "I get a batch of rows for one key," that logic breaks in RTM. Each row arrives separately.

Other RTM-specific rules:
- **Event-time timers need [real-time watermark propagation](#real-time-watermark-propagation-dbr-19)** (DBR 19+, on by default for new queries in 19.16+). A timer fires when the live watermark passes its timestamp. With propagation off, a query using event-time timers fails with `EVENT_TIME_BASED_TIMERS_IN_TRANSFORM_WITH_STATE_NOT_SUPPORTED`.
- **No `transformWithStateInPandas`.** Use the row-based Python API.
- **Processing-time timers fire close to their scheduled time on DBR 19+**, even when no data arrives. On DBR 18 LTS and below they're delayed by data arrival: a timer scheduled for 10:00:00 doesn't fire until the next row arrives. Termination paths fire pending timers before exit.
- DBR 18.1 and below show "up to a few hundred ms" latency with Python at <5 rec/sec. Use DBR 18.2 or later (or Scala) to avoid this.

## Verifying and observing RTM

### Confirm the query is actually in RTM

A common mistake is wiring up the trigger correctly but landing on a code path that silently runs in micro-batch (e.g. a source that doesn't yet support RTM). Confirm by inspecting the streaming query's physical plan — the leaf nodes should be `RealTimeStreamScan` (or `RealTimeScanExec`):

```
== Physical Plan ==
WriteToDataSourceV2
+- * Project
   +- RealTimeStreamScan ...
```

If you see `MicroBatchScan` instead, the query is not running in RTM — check that the source is supported and the cluster Spark conf is set.

### Built-in latency metrics

Every RTM batch emits three latency metrics in `StreamingQueryProgress` under the `latencies` field. Per-batch percentile distributions (P0, P50, P90, P95, P99):

| Metric | What it measures |
|---|---|
| `processingLatencyMs` | Read-to-write inside the query — how long the pipeline takes to process a record |
| `sourceQueuingLatencyMs` | Source-append-time (e.g. Kafka log append) to first read by the query. Captures inter-batch time, message-bus queuing, upstream batching. |
| `e2eLatencyMs` | Source-append-time to processed downstream. End-to-end. |

**Caveat: `e2eLatencyMs` does not currently include the sink write time.** If perceived latency is higher than `e2eLatencyMs` suggests, the gap is in the sink.

**Caveat: backlogs inflate `sourceQueuingLatencyMs` and `e2eLatencyMs`.** Both clocks start at source-append time (e.g. Kafka log-append). If a query starts against records that have been sitting in Kafka for hours, those metrics will report hours — even if the query itself is processing each new record in milliseconds. Wait for the backlog to drain before interpreting the steady-state numbers, or filter to recent records.

Read these metrics via a `StreamingQueryListener`, by inspecting `query.lastProgress`, or in the streaming dashboard UI (the same metrics surface there).

### Diagnose-by-metric

| Symptom | Likely cause | Where to look |
|---|---|---|
| High `processingLatencyMs` | Slow operator inside the query | Per-stage metrics (set `spark.databricks.streaming.execution.enableDebugMetrics = true`); CPU profile |
| High `sourceQueuingLatencyMs` | Inter-batch time too long, or upstream source latency | Inter-batch time in driver logs; Kafka `kafka.fetch.max.wait.ms` (default 500 ms — drop to 50 for low latency); upstream batching |
| `e2eLatencyMs` looks fine but the app feels slow | Sink write time (not in `e2eLatencyMs`) | Measure sink flush duration directly |
| Latency climbing over time | Memory pressure or GC growing | Executor stdout for Full GC events (long `user` CPU times); cluster restart as immediate mitigation |

## Delivery semantics

RTM preserves Structured Streaming's standard fault-tolerance guarantees:

- **Exactly-once within Spark.** Operators, state stores, and supported sinks are all exactly-once.
- **At-least-once for Kafka and `foreach` sinks.** Anywhere data leaves Spark via `foreach` (custom writers, side effects) or is written to Kafka, the same record may be delivered more than once on restart or task retry — Kafka writes aren't idempotent without producer-side guards, and `foreach`'s lifecycle has no exactly-once commit protocol. Design custom sinks to be idempotent. See the [Structured Streaming fault-tolerance guarantees](https://spark.apache.org/docs/latest/structured-streaming-programming-guide.html#fault-tolerance-semantics) for the full output-sink matrix.

## Common errors

The full RTM error-class catalog is documented at [STREAMING_REAL_TIME_MODE error class](https://docs.databricks.com/aws/en/error-messages/streaming-real-time-mode-error-class). The most common ones:

| Error class | Cause / fix |
|---|---|
| `STREAMING_REAL_TIME_MODE.OUTPUT_MODE_NOT_SUPPORTED` | RTM only supports `outputMode("update")`. Replace `append` or `complete`. |
| `STREAMING_REAL_TIME_MODE.OPERATOR_OR_SINK_NOT_IN_ALLOWLIST` | The query uses an operator or sink RTM doesn't support (e.g. `foreachBatch`, `mapInPandas` / `mapInArrow`, session windows). Refactor to a supported equivalent. |
| `STREAMING_REAL_TIME_MODE.INPUT_STREAM_NOT_SUPPORTED` | The source isn't supported in RTM (e.g. Delta, Auto Loader, Pub/Sub). No override — ingest via Kafka/Event Hubs/Kinesis-EFO. |
| `STREAMING_REAL_TIME_MODE.SINK_NOT_SUPPORTED` | The sink isn't supported. Use Kafka/Event Hubs/MSK or a custom `foreach`. |
| `STREAMING_REAL_TIME_MODE.EXACTLY_ONCE_SINK_NOT_SUPPORTED` | RTM is at-least-once at the sink boundary; the chosen sink advertises exactly-once. Pick an at-least-once-compatible sink. |
| `STREAMING_REAL_TIME_MODE.ARBITRARY_STATEFUL_OPERATIONS_NOT_SUPPORTED` | Used `flatMapGroupsWithState` / `mapGroupsWithState`. Migrate to `transformWithState`. |
| `STREAMING_REAL_TIME_MODE.STREAM_STREAM_JOIN_NON_INNER_NOT_SUPPORTED` | RTM stream-stream join is inner-only. Outer/semi/anti are not available; refactor to an inner join or move to micro-batch. |
| `STREAMING_REAL_TIME_MODE.STREAM_STREAM_JOIN_POLLING_REQUIRED` | A join input source doesn't support non-blocking iteration. See the join setup confs in [Stream-stream inner join](#stream-stream-inner-join-dbr-18). |
| `STREAMING_REAL_TIME_MODE.CHECKPOINT_FORMAT_V1_NOT_SUPPORTED` | The checkpoint location is in the legacy v1 format. Recreate the checkpoint (RTM uses v2+ only). |
| `STREAMING_REAL_TIME_MODE.ASYNC_PROGRESS_TRACKING_CHECKPOINTING_INTERVAL_NON_ZERO` | Async progress tracking is on by default for stateless RTM queries (DBR 18 LTS+); its checkpoint interval must be `0`. Set the async checkpoint interval to `0` — do **not** disable async progress tracking. |
| `STREAMING_REAL_TIME_MODE.SESSION_WINDOWS_NOT_SUPPORTED` | Session windows aren't supported. Use tumbling/sliding or `transformWithState`. |
| `STREAMING_REAL_TIME_MODE.BATCH_UNION_NOT_SUPPORTED` | Cannot union a streaming source with a batch DataFrame. |
| `STREAMING_REAL_TIME_MODE.IDENTICAL_SOURCES_IN_UNION_NOT_SUPPORTED` | Cannot union two identical streaming sources (e.g. same Kafka topic read twice). |
| `STREAMING_REAL_TIME_MODE.EVENT_TIME_BASED_TIMERS_IN_TRANSFORM_WITH_STATE_NOT_SUPPORTED` | Event-time timers need [real-time watermark propagation](#real-time-watermark-propagation-dbr-19), which was off for this query. On DBR 19.16+ it's on by default for new queries: check that `spark.databricks.streaming.realTimeMode.realTimeWatermark.enabled` isn't set to `false`, and that the checkpoint wasn't created with it off (restart from a new checkpoint if so). On older releases, use processing-time timers. |
| `STREAMING_REAL_TIME_MODE.CLUSTER_CONFIGURATION_NOT_SUPPORTED` | Cluster setting is incompatible (e.g. Photon on, autoscaling on). Fix the offending setting (see [Cluster setup](#cluster-setup)). |
| `STREAMING_REAL_TIME_MODE.DROP_DUPLICATES_WITHIN_WATERMARK_NOT_SUPPORTED` | Exists in the catalog but is **not raised in standalone Structured Streaming RTM** — `dropDuplicatesWithinWatermark` is supported there per the [RTM reference](https://docs.databricks.com/aws/en/structured-streaming/real-time/reference). This class applies on other surfaces (e.g. Lakeflow/SDP RTM), where the operator is genuinely unsupported. |
| `STREAMING_REAL_TIME_WATERMARK_PROPAGATION.MULTIPLE_SHUFFLES_NOT_SUPPORTED` | Only raised for a query that uses `withWatermark` with real-time watermark propagation on: more than one shuffle between a stateful operator and the closest `withWatermark` or stateful operator before it (checked per input). Multiple shuffle stages elsewhere in the query are fine. Typically an explicit `repartition` plus the stateful operator's own shuffle. Note the different top-level class, **not** a `STREAMING_REAL_TIME_MODE.*` subclass. Remove the extra shuffle; see [Query shapes that aren't supported](#query-shapes-that-arent-supported). |
| `STREAMING_REAL_TIME_WATERMARK_PROPAGATION.SHUFFLE_NOT_SUPPORTED_BEFORE_WATERMARK` | A shuffle (e.g. `repartition`) runs before `withWatermark`. Remove it; see [Query shapes that aren't supported](#query-shapes-that-arent-supported). |
| Query fails at start: **insufficient task slots** (`CONCURRENT_SCHEDULER_INSUFFICIENT_SLOT`) | This class lives outside the curated `STREAMING_REAL_TIME_MODE.*` namespace in public docs. Cluster has fewer vCPUs than the pipeline's sum-of-partitions. Increase cluster size to match the [Slot math](#slot-math) above. |

## Worker memory and GC

RTM executors process data continuously; the driver is only active at batch boundaries. **GC pauses on executors disrupt processing and show up as latency spikes** — more so than driver-side GC. For stateful pipelines (`transformWithState`, `dropDuplicates`, in-stream aggregation), plan worker memory with headroom above the state store's working size. Watch executor GC logs in `stdout` — long Full GC events (multi-second `user` CPU times) indicate undersized memory.
