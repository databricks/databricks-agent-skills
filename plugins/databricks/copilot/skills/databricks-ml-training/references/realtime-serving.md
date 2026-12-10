# Real-time serving with Feature Views

Decisions, gates, recipes and known product behavior for a model that answers requests in real time. Replace `<angle-bracket>` placeholders with your names. Read this before writing feature code for a real-time model.

The target architecture: features defined as Feature Views and materialized to an online store, a model trained on a point-in-time training set from `create_training_set` and logged with `fe.log_model`, and a Model Serving endpoint that looks the features up automatically.

## 1. Decide how predictions are consumed

Settle this first. It decides whether you build online infrastructure at all.

- **Batch** (a dashboard, a daily work list, a campaign): use Feature Views, `create_training_set`, `fe.log_model`, and a scheduled job that runs `fe.score_batch` and writes a table. Don't create an online store or an endpoint.
- **Real-time** (a caller waits on each request): choose one of three serving paths.

| Path | What serves | Use when | Constraints |
|---|---|---|---|
| Model with feature lookup (default) | A `fe.log_model` model on a Model Serving endpoint. Lookup, request-time features and `CustomUDF`s run inside the endpoint | The model runs on Databricks | Scale-to-zero isn't recommended for production |
| Features only | A FeatureSpec over Feature Views on a Feature Serving endpoint | The model or rules engine runs outside Databricks | A FeatureSpec built on Feature Views can't also include `FeatureLookup` or `FeatureFunction`. For a model, serve the model |
| Direct online-store reads | The caller reads the Lakebase-backed online store | The most latency-sensitive lookups | No Sawtooth features, no on-demand features. Feature names are lowercased, and names over 63 bytes are shortened |

The rest of this reference assumes the first path.

## 2. Classify every input by when it's known

| Input | Example | How it's served |
|---|---|---|
| Attribute of an entity that exists before the request | a property's base price, a card's type | `ColumnSelection` keyed by that entity's ID, materialized online with `TableTrigger()` |
| History, fresh to within hours | an account's events in the last 30 days | `SlidingWindow` / `TumblingWindow` on a Delta or SDP source, with `TableTrigger()`, or a `CronSchedule` when the source is a materialized view or a foreign table |
| History, fresh to within seconds or minutes | an account's events in the last hour | `StreamingMode()` on the change data feed of the Delta table the events land in (§7). With `TableTrigger()`, an aggregation changes only at slide boundaries, so it's one slide stale at worst |
| History, fresh to under a second | an account's events in the last 10 minutes | A Stream over Kafka, or Kinesis with an enhanced fan-out consumer (§7) |
| Part of the request | this payment's amount, this trip's distance | `RequestSource`. A derived value comes from a `CustomUDF`, which also runs at serving time |
| Known only after the prediction | a chargeback, a courier assigned after checkout | Never a feature. Labels, and features built from labels, use the time the outcome became known |

**What the caller sends:**

- Entity keys, the timeseries column of each feature, and the `RequestSource` fields. Nothing else.
- The endpoint returns each feature's latest online value. It doesn't look values up as of a request timestamp.
- Don't send precomputed feature values. The endpoint accepts them as overrides, but then the shared definitions aren't what is scoring.
- If the user says the caller sends some values, declare them as `RequestSource` inputs and train on their logged historical values. Don't treat them as overrides.
- Nothing can be looked up by the ID of the event being scored, because at request time that event isn't in any table yet. The event's own fields must come from the request, or from an entity that already exists.

**Freshness by trigger:**

- Stream over Kafka with `StreamingMode()`: 200 ms p99 end to end into the online store, excluding twice-weekly pipeline restarts. Kinesis matches it only with an enhanced fan-out consumer (`consumerMode="efo"`); a polling consumer runs in micro-batches. Kinesis is AWS-only.
- `StreamingMode()` on a change-data-feed Delta table: micro-batches every 5 seconds, so features are fresh within seconds (§7).
- `TableTrigger()`: `ColumnSelection` features refresh on each commit to the source. Aggregations refresh at most once per half slide (sliding windows) or half window (tumbling), between 5 minutes and 1 hour, and their values change only at slide boundaries. A one-day slide updates daily. A run starts only after a commit to the source, so on a quiet source a window value stays until the next commit; use a `CronSchedule` when values must age out on time. *(source: Feature Store docs)*
- `CronSchedule`: runs on its schedule.

## 3. Put feature logic where Feature Store can see it

- **One step on one table** (a filter, a cast, a derived column): `filter_condition` and `transformation_sql` on the source. `transformation_sql` always needs `dataframe_schema`. Cast `DECIMAL` columns to `DOUBLE` here: aggregates of `DECIMAL` columns reach the model as Python `Decimal` values, at serving and in `score_batch`.
- **Joins, cleaning, several steps:** a triggered Spark Declarative Pipeline (SDP) writes output tables, and Feature Views read them with `SdpSource`.
  - Design the output tables first. A pipeline's input and output tables are fixed once Feature Views use them.
  - Feature Store runs the pipeline before each materialization. Before training, ask the user before calling `fe.refresh_sdp_source(features=[...], wait=True)` (experimental) so the training data reflects the current pipeline output. In one test a refresh of a three-table pipeline took about 7.5 minutes, so it sits on the critical path.
- **Existing pipelines and feature tables:** keep them and define Feature Views over them. Use `SdpSource` when Feature Store should run the pipeline. Ask the user before materializing an `SdpSource` feature; materialization starts an update of that pipeline. Use `DeltaTableSource` on the output table when the pipeline is scheduled elsewhere, runs continuously, or belongs to another team.
  - **Use each asset the user names,** even a table whose newest rows look old: tell the user what you see instead of dropping it. When a Feature Views call fails on an asset, fix the call rather than copying the asset.
  - **An attribute column of a materialized view or a foreign table:** `Last` over a lifetime `SlidingWindow`, with a `CronSchedule` (`feature-views.md`). A `ColumnSelection` there has no valid trigger. *(test observation)*
  - **A legacy feature table:** define Feature Views over it (`feature-tables.md`) and ask the user before materializing them. `fe.publish_table` on the table doesn't give a Feature Views model an online mapping for it, so the endpoint fails with `Online feature store setup failed`. *(test observation)*
- **Avoid one-off feature tables** built with `CREATE TABLE AS SELECT`. They have no lineage, and they are usually not point-in-time correct.
- **Every feature source keeps an event timestamp** that the feature's `timeseries_column` names. A current-snapshot table joined onto historical labels leaks future values into training.

Online tables are keyed on each feature's `entity` columns, so a source table needs no `PRIMARY KEY`. *(source for streaming tables: Feature Store backend; test observation for a batch `ColumnSelection` feature on a source with no key)*

A cleaned table you write to must be in a schema you can write to. Cast a request field that can be null to a floating-point type in the training spine (see §5, "Null-safe request fields").

## 4. Build the endpoint, gated

Work the steps in order. Each has a gate, and you don't start the next step on a failed gate. Stop on failure states rather than waiting on a clock (§4.8).

0. **Confirm the request.** Model type, the features, the serving path, and which inputs the caller sends. If the request is ambiguous or conflicts with the contracts in §5, ask before building.

1. **Online store.** List the stores you can use with `fe.list_online_stores()`.
   - If one suits the project and is `AVAILABLE`, reuse it. A store holds many feature tables.
   - If more than one plausibly fits, ask the user which one to use.
   - Create one with `fe.create_online_store(name=..., capacity=...)` only when no suitable store exists. Ask the user before you create it, and use the name and capacity they approve. Capacity is `CU_1`, `CU_2`, `CU_4` or `CU_8`. A name is 3 to 63 characters of lowercase letters, digits and hyphens, starting with a letter and not ending with a hyphen; underscores are rejected. *(test observation)* The store bills through idle periods, and materializing into it needs `CAN USE`.
   - Once the user approves, create it first: it provisions while you work.
   - `fe.get_online_store(name=...)` returns `None` when the store is missing; it doesn't raise.
   - Materialize every looked-up feature the model uses into the same store. A new endpoint can't look features up from more than one store.

2. **Spine.** Build one row per prediction with the entity keys, the prediction timestamp, any request-time fields as logged historical values, and the label (or regression target). Gates in §5.

3. **Register, then materialize.** Register every feature with `fe.register_feature` (or define it with `fe.create_feature`), `RequestSource` features included, and use the returned objects from here on: `create_training_set` accepts unregistered features, but `fe.log_model` rejects them (`Feature does not have a catalog and schema`). Ask the user before calling `fe.materialize_features` for the looked-up features. It returns quickly and its jobs run for minutes. Record the job IDs. Materialize with `TableTrigger()` by default: aggregations offline and online, and `ColumnSelection` features online only, in a separate call. Each materialization runs once right away, then again when its source changes. Table-update triggers don't work on a materialized view or a foreign table, so use a `CronSchedule` for aggregation features on those. A `ColumnSelection` feature on a `DeltaTableSource` can't take a `CronSchedule`, so give it a managed table. One call takes one trigger type. *(source: Feature Store backend)*

4. **Train while materialization runs.** `create_training_set` on the spine, train, then `fe.log_model(..., training_set=..., registered_model_name=...)`. Look up the registered version by run ID: `fe.log_model`'s `registered_model_version` can be empty for Unity Catalog models. In the training set, each feature's column is named after the feature (`name=`), not its source column. *(test observation)*
   - Offline check: `fe.score_batch` on a few spine rows. It rejects models with Stream features (§7), so skip this check for those.
   - Classifier: scores are probabilities in [0, 1], and they aren't all identical. Regression: values are in the target's real unit and in a plausible range.

5. **Gate on online sync, per looked-up feature.** Before creating the endpoint, check every looked-up feature separately, not only the job IDs from step 3. `RequestSource` features come from the request and have no online copy, so leave them out of this gate:
   - `fe.list_materialized_features(feature_name=<full name>)` returns an online materialization for it with a `last_materialization_time`.
   - Each online table is online (`databricks database get-synced-database-table <table>`, `data_synchronization_status.detailed_state`): any `SYNCED_TABLE_ONLINE*` state serves lookups, except `SYNCED_TABLE_ONLINE_PIPELINE_FAILED`, which serves stale values and is a failure. A table that keeps updating can stay in `SYNCED_TABLE_ONLINE_TRIGGERED_UPDATE` or `SYNCED_TABLE_ONLINE_CONTINUOUS_UPDATE`. *(source: synced table status enum)* A `StreamingMode` feature's online table isn't a synced table, so this check fails with `is not a synced database table`. Query that table instead, and check that its newest `commit_time` is within seconds of the newest event in the source. *(test observation)*
   - Any looked-up feature with no online materialization after its job has ended is a failure. Ask the user before materializing only the missing features ([realtime-errors.md](realtime-errors.md), `DeadlineExceeded`).

6. **Create the endpoint** with automatic feature lookup. Ask the user before creating it. `EndpointCoreConfigInput` requires `name=` in the current SDK:

   ```python
   from databricks.sdk import WorkspaceClient
   from databricks.sdk.service.serving import EndpointCoreConfigInput, ServedEntityInput

   w = WorkspaceClient()
   w.serving_endpoints.create(
       name="<endpoint-name>",
       config=EndpointCoreConfigInput(
           name="<endpoint-name>",
           served_entities=[ServedEntityInput(
               entity_name="<catalog>.<schema>.<model_name>",
               entity_version=str(<version>),
               workload_size="Small",
               scale_to_zero_enabled=True,   # False when callers need low latency at any time
           )],
       ),
   )
   ```

   Gate: `state.ready == READY` and `state.config_update == NOT_UPDATING`. Stop on `UPDATE_FAILED` and read the served entity's `state.deployment_state_message`. Fix the cause, then `update-config` with the same or a new version. Don't delete and recreate the endpoint.

7. **Verify.** Query with the keys, the timeseries columns and the request fields, the way the caller will:

   ```python
   w.serving_endpoints.query(name="<endpoint-name>", dataframe_records=[{
       "<entity_id>": 123, "<event_ts>": "2026-01-01T12:00:00", "<amount>": 42.0,
   }])
   ```

   Gates: one output per record, in range, and not all identical (§5). For keys whose features are unchanged, the endpoint's output matches `fe.score_batch` on the same keys, within rounding. Skip this comparison for Stream models.

Report the model name and version, the endpoint name, one request and response, and the test metric.

### 4.8 Running the steps

- **In a notebook**, run the cells in order. Each cell is one step, and its output is the gate.
- **From a CLI agent**, write each step as a notebook in Databricks source format and submit it as a serverless one-time run with `databricks jobs submit --no-wait`. Poll the run until it reaches a terminal state, reading each task's state (a run with several tasks stays `RUNNING` until every task has a result), then read `dbutils.notebook.exit(json.dumps(...))` through the task run ID. `print()` output isn't reliable on serverless one-time runs.
- **Failure states, not timers.** Stop and read the error when a run reaches `FAILED`, `CANCELED` or `INTERNAL_ERROR`, when a config update reaches `UPDATE_FAILED`, or when a materialization reports an error. A run that stays `PENDING` or `RUNNING` without progress is stuck: read its `state_message`, cancel it, and submit it again once.

  ```bash
  # Poll the run you submitted until it terminates. Fails on a failed read, and unless the run succeeded.
  RUN_ID=$(databricks jobs submit --no-wait --json @run.json -o json | jq -r .run_id)
  while true; do
    S=$(databricks jobs get-run "$RUN_ID" -o json | jq -ce '.state') || { echo "can't read run $RUN_ID"; exit 1; }
    LC=$(echo "$S" | jq -r .life_cycle_state); RS=$(echo "$S" | jq -r '.result_state // empty')
    echo "$(date +%H:%M:%S) run $RUN_ID life_cycle=$LC result=$RS"
    [[ "$LC" =~ ^(TERMINATED|SKIPPED|INTERNAL_ERROR)$ ]] && break
    sleep 30
  done
  [[ "$RS" == "SUCCESS" ]] || { echo "run $RUN_ID ended $LC/$RS: read each task's error"; exit 1; }
  ```

  Use only the job IDs your own steps created. Other runs in a shared workspace don't belong to you.

## 5. Contracts to check before shipping

Each contract is a gate. Run the check, and don't create or update the endpoint until it passes.

- **Point-in-time correctness.** No feature sees data from after the prediction time. `create_training_set` holds this for Feature Views: windowed aggregations use only data strictly before each row's timestamp, so a `RollingWindow` at time T covers [T − duration, T). Don't rely on what happens to a row stamped exactly at the prediction time; make the prediction time strictly later than any event it describes. `fe.compute_features` is for exploring and doesn't support streaming or request-time features.
  - Check: take a labeled row and ask the user before adding a source event stamped after its timestamp. After approval, add the event and confirm that row's training features don't change.
- **Spine and source timestamps denote the same instant.** Compare a few spine rows against their source rows in SQL, both formatted with the same `date_format` and time zone. A shifted timestamp makes every lookup miss, and the endpoint then returns one score for every key. If a `RollingWindow` feature must count the event the prediction is about, set the prediction time later than that event; `+ INTERVAL 1 SECOND` works at second precision. A `SlidingWindow` or `TumblingWindow` covers the last complete window that ends at or before the prediction time, so it counts the event only after the next window boundary. *(docs; test observation)*
- **Available at serving time.** Every model input is either a Feature View feature looked up by a key the caller has, or a `RequestSource` field the caller sends. The model doesn't receive the lookup keys or the timestamps at serving, so derive time-of-day and similar inputs from a `RequestSource` field or a `CustomUDF`, not inside the model. A model that expects any other column fails at serving with `columns are missing`, or with a bare `Error ''`. `fe.log_model(..., validate_serving_inputs=True)` rejects such a scikit-learn model at log time.
- **Training and serving agree.** `fe.score_batch` and the endpoint return the same scores for the same keys. `Count` and `ApproxCountDistinct` features over an empty window are 0 in training and at serving (§8). Not checkable for models with Stream features, because `score_batch` rejects them. For those, verify the endpoint on known keys and check the freshness contract instead.
- **Ready online.** Every online copy has synced before the endpoint is created (§4 step 5).
- **New events and unknown keys.** A request for an event that exists in no table still gets a score. An unknown key doesn't fail: the endpoint returns null features, except 0 for `Count` and `ApproxCountDistinct`, and still scores. Decide upstream what to do with an unknown key. A request that lacks a lookup key or a `RequestSource` field is rejected (`Input is missing columns`). The endpoint doesn't check that values are in range, so validate values upstream.
- **Output fits the consumer.** A risk score is a probability in [0, 1], not a class. A regression output is in the real unit (minutes, currency), with a range check on `score_batch` output.
- **Freshness is measured.** For each feature, measure the lag from event time to the feature's latest online value, and compare it with the requirement. Materialization lag is one number and endpoint latency is another. Measure both when a requirement names either.
- **Null-safe request fields.** The endpoint checks request fields and keys against the model's input types, and an integer column rejects a null with `Failed to convert column <name> to type 'int32'`. Cast a `RequestSource` field that can be null to `DOUBLE` in the training spine, then retrain and relog. Looked-up features aren't in the model's input schema, so a null lookup reaches the model as NaN, and the model has to handle it. *(source: Model Serving; `databricks-feature-engineering`)*

## 6. Recipes

Both recipes are parameterized. They show the shape, not a required feature set.

### Recipe A: binary classifier over account events

Inputs: a numeric attribute of the account (known before the request), a 30-day count of the account's events (history fresh to hours), and the request's amount (request-time).

```python
from datetime import timedelta
from databricks.feature_engineering import FeatureEngineeringClient
from databricks.feature_engineering.entities import (
    Feature, DeltaTableSource, AggregationFunction, ColumnSelection, Count,
    SlidingWindow, RequestSource, FieldDefinition, ScalarDataType,
)

fe = FeatureEngineeringClient()
CATALOG, SCHEMA = "<catalog>", "<schema>"
events = DeltaTableSource(catalog_name=CATALOG, schema_name=SCHEMA, table_name="<events>")
accounts = DeltaTableSource(catalog_name=CATALOG, schema_name=SCHEMA, table_name="<accounts>")
request = RequestSource(schema=[FieldDefinition(name="<amount>", data_type=ScalarDataType.DOUBLE)])

features = [
    Feature(source=accounts, function=ColumnSelection("<credit_limit>"),
            entity=["<account_id>"], timeseries_column="<limit_updated_at>", name="<credit_limit>"),
    Feature(source=events,
            function=AggregationFunction(Count(input="<event_id>"),
                                         SlidingWindow(window_duration=timedelta(days=30), slide_duration=timedelta(days=1))),
            entity=["<account_id>"], timeseries_column="<event_ts>", name="<account>_events_30d"),
    # A RequestSource ColumnSelection's feature name equals its column. No entity or timeseries_column.
    Feature(source=request, function=ColumnSelection("<amount>"), name="<amount>"),
]
```

Spine: `<account_id>`, `<event_ts>` (the prediction time), `<limit_updated_at>` (also the prediction time, because every `timeseries_column` must be a spine column), `<amount>` (the logged value), and the label. Label the rows with the outcome, and keep the outcome's time out of every feature. Pass the key and both timestamps to `create_training_set` in `exclude_columns`, along with any ID you keep in the spine for tracing, such as `<event_id>`.

The wrapper makes `predict` return a probability. Any classifier that handles the spine's nulls works; `HistGradientBoostingClassifier` is one choice that does.

```python
from sklearn.pipeline import Pipeline

class ProbaPipeline(Pipeline):
    categorical = []  # string attributes; the pipeline's encoder handles them

    def _prepare(self, X):
        if hasattr(X, "columns") and hasattr(self, "feature_names_in_"):
            # Lookups can return columns in a different order than training. Reorder to the fitted order.
            X = X[list(self.feature_names_in_)]
            X = X.astype({c: "float64" for c in X.columns if c not in self.categorical})  # Decimal too
        return X

    def predict(self, X):
        return self.predict_proba(self._prepare(X))[:, 1]
```

The wrapper casts every input except the ones in `categorical` to `float64`. List string attributes there, and encode them inside the pipeline, for example with an `OrdinalEncoder` in a `ColumnTransformer`, so training and serving encode them the same way.

Gate: scores are probabilities in [0, 1] and not all identical. `null_fraction` for each feature is below 1.0.

### Recipe B: regression of a duration in minutes

Inputs: an attribute of the location (known before the request), a 7-day average of past durations for the resource (history fresh to hours), and the trip's distance (request-time). The target is the real duration in minutes.

```python
from datetime import timedelta
from databricks.feature_engineering.entities import (
    Feature, DeltaTableSource, AggregationFunction, ColumnSelection, Avg,
    SlidingWindow, RequestSource, FieldDefinition, ScalarDataType,
)

jobs = DeltaTableSource(catalog_name=CATALOG, schema_name=SCHEMA, table_name="<completed_jobs>")
locations = DeltaTableSource(catalog_name=CATALOG, schema_name=SCHEMA, table_name="<locations>")
request = RequestSource(schema=[FieldDefinition(name="<distance_km>", data_type=ScalarDataType.DOUBLE)])

features = [
    Feature(source=locations, function=ColumnSelection("<base_prep_min>"),
            entity=["<location_id>"], timeseries_column="<location_updated_at>", name="<base_prep_min>"),
    Feature(source=jobs,
            function=AggregationFunction(Avg(input="<duration_min>"),
                                         SlidingWindow(window_duration=timedelta(days=7), slide_duration=timedelta(days=1))),
            entity=["<resource_id>"], timeseries_column="<completed_at>", name="<resource>_avg_duration_7d"),
    Feature(source=request, function=ColumnSelection("<distance_km>"), name="<distance_km>"),
]
```

The spine holds `<location_id>`, `<resource_id>`, the prediction time in each `timeseries_column`, `<distance_km>` as logged, and the target `<duration_min>`. The target is known only when the job completes, so it's a label, never a feature input.

```python
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline

class MinutesPipeline(ProbaPipeline):
    """Recipe A's input handling, with predict returning minutes rather than a probability."""
    def predict(self, X):
        return Pipeline.predict(self, self._prepare(X))

model = MinutesPipeline([("reg", HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05))])
```

Any regressor that handles the spine's nulls works; `HistGradientBoostingRegressor` is one choice. Lookups can return columns in another order than training, so `MinutesPipeline` reorders them and casts them to `float64` before predicting. Gate: `score_batch` output is in minutes, with a sanity range (for example, non-negative and below the longest duration in training).

## 7. Streaming-fresh features

Use a Kafka or Kinesis Stream when a feature must be fresh to under a second, or when its events don't land in a Delta table. Events in a Delta table get freshness within seconds from `StreamingMode` on its change data feed (below). When 5 minutes or more is fresh enough, prefer a triggered pipeline or a `TableTrigger` aggregation.

- **Create the Stream once** with `fe.create_stream(...)` over `KafkaStreamConfig` or `KinesisStreamConfig`, with a schema and an ingestion table. Ask the user before creating it. Feature Views reference it with `StreamSource(full_name="<catalog>.<schema>.<stream>")`. Full configuration is in `feature-views.md`, under "Create a Stream".
- **Windows.** `RollingWindow` for lookbacks up to 7 days, with sub-second window edges. `SawtoothWindow` for longer lookbacks: `window_duration` must exceed 2 days, or be `None` for a lifetime window. `SawtoothWindow` works only on a `StreamSource`.
- **Materialize with `StreamingMode()`.** Ask the user before materializing. One trigger per call, and streaming features can't share a call with batch features. `RollingWindow` and `ColumnSelection` are online only. `SawtoothWindow` needs both `offline_config` and `online_config`.
- **Ingestion starts at the latest offset.** Events already in the topic when the Stream is created aren't ingested. Seed the history with `backfill_source`. Ask the user before producing test events, and produce them only after the ingestion pipeline reports `RUNNING`.
- **Models with Stream features can't use `fe.score_batch`.** Verify them on the endpoint (§4 step 7).

**`StreamingMode` on a change-data-feed `DeltaTableSource`** supports `RollingWindow` and `ColumnSelection` features, online only. It runs in micro-batches every 5 seconds, so features are fresh within seconds; measure it. *(test observation: 3 to 14 seconds from a source commit to the online value)* A window advances only when new events arrive in the source, so on a quiet source a value stays where it was until the next event. *(test observation)* Where a workspace has it turned off, the call fails with `StreamingMode is not supported for Delta table sources in this workspace`. The client docstrings that say Delta sources raise `ValueError` are out of date; the backend decides.

1. Ask the user before each step: enable change data feed on the table, then materialize with `StreamingMode()`, online only.
2. The pipeline doesn't backfill. Ask the user before writing test events, and measure freshness with events written after it reports running.
3. If the call is rejected, use `TableTrigger()` with a `TumblingWindow` or `SlidingWindow` aggregation when a slide fits the freshness requirement: its value changes only at slide boundaries, and it refreshes at most once per half slide, between 5 minutes and 1 hour (§2). When no slide is fresh enough, use a Kafka Stream. Tell the user which path you used and what freshness it gives.
4. Choose the trigger and ask the user before materializing. `materialize_features` refuses a feature that's already materialized, so changing the trigger means deleting the materialization, which replaces the online table (§8). Ask the user before deleting it.

## 8. Known product behavior

Items marked *(source)* were checked in the fe-client source. Items marked *(docs)* come from the product docs and haven't been checked in this source.

- **DATE time-series columns are rejected.** Cast them to `TIMESTAMP` (or `TIMESTAMP_NTZ`) in the source, or with `transformation_sql` plus `dataframe_schema`. *(source: `databricks-feature-engineering`)*
- **Every feature's entity and timeseries columns must be in the training DataFrame**, matched by exact name. A missing one fails with `Training DataFrame is missing timestamp key required for join` or `... missing primary key columns`. Rename the column in the spine to match. *(source: `databricks-feature-engineering`)*
- **`RequestSource` rules.** A `RequestSource` feature has no `entity` and no `timeseries_column`. It must use a `ColumnSelection` or a row transformation (`CustomUDF`). A `CustomUDF`'s inputs must exist in the source schema. A `ColumnSelection`'s feature name must equal the selected column. *(source: `databricks-feature-engineering`)*
- **`SdpSource` arguments.** `pipeline_id` and `output_table` are required. `input_tables` takes at most 25 names. `transformation_sql` needs `dataframe_schema`. *(source: `databricks-feature-engineering`)*
- **`score_batch` rejects streaming DataFrames** (`Streaming DataFrames are not supported`) and **models with Stream features** (`Batch scoring with streaming sources is not yet supported`). *(source: `databricks-feature-engineering`)*
- **Batch `RollingWindow` aggregations aren't materialized.** Only a `Last` aggregation on a `RollingWindow` is, online only, with `TableTrigger()`. `create_training_set` and `score_batch` compute the other batch rolling windows from the source. *(docs)* With `StreamingMode()` on a change-data-feed Delta source, `RollingWindow` aggregations do materialize online. *(test observation: a `Count` over a 10-minute window)*
- **`DeadlineExceeded` on any Feature Store call.** A call that runs past the 60-second gateway limit returns `DeadlineExceeded` whether or not the server finished. *(source: Feature Store backend; test observation: delete calls that had and hadn't finished)*
  - For a create call, the server may have finished anyway. Look the object up before retrying (`fe.get_feature(full_name=...)`).
  - For `materialize_features`, a timed-out call can leave only part of its batch materialized. In a test on client 0.18.4 (serverless), some features in the call were materialized and others weren't, and the endpoint then failed with `Online feature store setup failed`. After a timeout, call `fe.list_materialized_features(feature_name=...)` for each feature, then ask the user before materializing only the features with no materialization. *(test observation; not in the fe-client source)*
- **Unknown keys and request fields.** A request that lacks a lookup key or a `RequestSource` field is rejected with `Input is missing columns`. An unknown key returns null features, except 0 for `Count` and `ApproxCountDistinct`, and still scores. *(source: `databricks-feature-lookup`)*
- **Keys.** Online tables are keyed on each feature's `entity` columns, so a source table needs no `PRIMARY KEY`. An endpoint fails with `has no primary keys` when it deploys before its online table has synced. *(source: Feature Store backend; test observation for a batch `ColumnSelection` feature on a source with no key)*
- **Online store.** Capacity is `CU_1`, `CU_2`, `CU_4` or `CU_8` *(source: `databricks-feature-engineering`)*. Expect it to bill through idle periods: in a test, a new store's compute had a 24-hour suspend timeout. Materializing needs `CAN USE` on the store. *(docs; the suspend timeout is a test observation)*
- **Endpoint service principal.** Each deployment reads the online store as its own service principal, granted `SELECT` on the online tables when the deployment is created. Whoever creates the endpoint needs `SELECT` on the tables behind its features. If lookups fail after an online table is recreated (`KeyError: 'OAUTH_TOKEN'` or `password authentication failed`, while the endpoint can still report Ready), update the endpoint with a changed configuration, such as a new model version; an update that repeats the current configuration doesn't redeploy. *(docs; the repeated update is a test observation)*
- **Re-materializing replaces the online table.** `materialize_features` refuses a feature that already has a materialization (`RESOURCE_ALREADY_EXISTS`), so ask the user before deleting the materialization and re-materializing. *(source: Feature Store backend)* Each materialization gets a new online table name *(source: Feature Store backend)*, so an endpoint that's already serving keeps reading the old table, which no longer updates, until cleanup removes it, and then fails with `relation ... does not exist`. Update the endpoint with a changed configuration, such as a new model version, so it redeploys onto the new table. *(test observation)*
- **Endpoint options.** Scale-to-zero isn't recommended for production. Route optimization can only be enabled when the endpoint is created. A route-optimized endpoint is queried at its own URL with an OAuth token that carries authorization details; a PAT gets `401 Malformed token`, and an OAuth token without authorization details, such as the CLI's, gets `Missing authorization details`. Use a standard endpoint unless the caller can do that token exchange. *(docs; the CLI case is a test observation)*
- **`Count` and `ApproxCountDistinct` are 0 for an empty window**, in training and at serving (databricks-feature-lookup 1.17.0 and later), unknown keys included. A direct read of the online table finds no row for an empty window. *(source: `databricks-feature-engineering` for training; Feature Store backend and `databricks-feature-lookup` for serving)*
- **The model gets only features at serving.** Lookup keys and timestamps are dropped before the model is called, and an exception from the model comes back as `Error ''`. *(source: `databricks-feature-lookup`)*
- **Requirements.** `pip_requirements` replaces the requirements MLflow infers; add packages with `extra_pip_requirements`. `fe.log_model` adds `databricks-feature-lookup` itself. A model whose code imports `pyspark` fails to load at serving with `No module named 'pyspark'`. *(source: `databricks-feature-engineering`; the `pyspark` failure is a test observation)*
- **Limits.** A model can use at most 50 tables and 100 on-demand features. A FeatureSpec takes at most 1,000 features, and more features add latency. *(docs)* Serving setup also checks at most 500 looked-up features per model by default. *(source: Feature Store backend)*
- **Pipeline refreshes take minutes** and sit on the training and materialization path (§3). *(test observation: about 7.5 minutes for a three-table pipeline)*
- **`fe.log_model` may return an empty `registered_model_version`** for Unity Catalog models. Look the version up by run ID (§4 step 4). *(observed)*
- **Serving errors to recognize:**
  - `Online feature store setup failed because of a problem with the endpoint's configuration or permissions`: a missing online table, feature spec or permission. Check each feature's online materialization and table sync, then `update-config`.
  - `Online feature table <name> has no primary keys`: the endpoint deployed before the online table synced.
  - `Serving endpoint service principal <id> is missing the SELECT privilege on the table`: check that the endpoint's creator has `SELECT` on the tables behind its features, then register a new model version and update the endpoint to it, so a new deployment re-runs permission setup.

## 9. Errors and fixes

Look up a symptom in [realtime-errors.md](realtime-errors.md).
