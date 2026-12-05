# Real-time serving: errors and fixes

Symptoms seen while building a real-time endpoint with Feature Views, their causes and fixes. Section numbers refer to [realtime-serving.md](realtime-serving.md).

| Symptom | Cause | Fix |
|---|---|---|
| `Online feature store setup failed` | A store that isn't `AVAILABLE`, a materialization that didn't finish or didn't cover every feature, or an online table still syncing | Run the realtime-serving.md §4 step 1 and step 5 gates per feature, then `update-config` |
| `has no primary keys` | The endpoint deployed before the online table synced | Wait for the realtime-serving.md §4 step 5 gate, then update the endpoint with a changed configuration, such as a new model version (realtime-serving.md §8) |
| `relation ... does not exist` from an endpoint that was working, or stale values after re-materializing | Re-materializing created new online tables, and the endpoint still reads the old ones | Update the endpoint with a changed configuration, such as a new model version (realtime-serving.md §8) |
| `KeyError: 'OAUTH_TOKEN'` or `password authentication failed`, while the endpoint reports Ready | Its online tables were recreated, and the deployment's credentials no longer match | Update the endpoint with a changed configuration, such as a new model version (realtime-serving.md §8) |
| `columns are missing: {...}` | The model takes inputs that aren't features | Keep only keys, timeseries columns, `RequestSource` fields and the label in the spine. Retrain and relog |
| Every score identical | Spine timestamps don't match the source rows, so point-in-time lookups miss | Run the realtime-serving.md §5 timestamp check, retrain, relog, `update-config` |
| Scores are 0 or 1 for a classifier | `predict` returns the class | Use the probability wrapper (realtime-serving.md Recipe A) |
| `Failed to convert column <name> to type 'int32'` | A request field or key typed integer got a null or non-integer value | Cast the field to `DOUBLE` in the training spine, retrain, relog, update the endpoint |
| `The feature names should match those that were passed during fit`, or the endpoint returns `Error ''` | Features arrive in a different column order than training, or the model expects a column serving doesn't pass (a key or a timestamp) | Reorder to `feature_names_in_` (realtime-serving.md Recipe A's wrapper), keep keys and timestamps out of the model inputs (`exclude_columns`), log a new version, and update the endpoint to it |
| `StreamingMode is not supported for Delta table sources in this workspace` | Delta streaming is turned off in this workspace | Use `TableTrigger()` with a slide that fits the freshness requirement, or a Kafka Stream when none does (realtime-serving.md §7) |
| `Missing authorization details for accessing model serving endpoints` | A route-optimized endpoint queried with an OAuth token that has no authorization details | Use the OAuth token exchange, or a standard endpoint (realtime-serving.md §8) |
| `No module named 'pyspark'` when the endpoint loads the model | The model's code imports `pyspark`, which serving doesn't have | Remove the import, log a new version with `extra_pip_requirements` for anything else it needs, and update the endpoint (realtime-serving.md §8) |
| `DeadlineExceeded` | A Feature Store call ran past the gateway timeout; the server may have finished anyway | For a create call, look the object up first. For `materialize_features`, list each feature and materialize only the missing ones (realtime-serving.md §8) |
| `ImportError` on `AggregationFunction` or `Feature` | The runtime's preinstalled client is older than the Feature Views API | Install `databricks-feature-engineering>=0.18.3` |
| `AlreadyExists` on a rerun | The feature was registered by an earlier run | Use `fe.get_feature(full_name=...)` |
| `PERSIST TABLE is not supported on serverless compute` | `.cache()` or `.persist()` in the notebook | Remove them |
| Query returns 400 on a timestamp | A timezone suffix (`Z` or an offset) | Send `YYYY-MM-DDTHH:MM:SS` |
| A run stays `PENDING` or `RUNNING` without progress | A stuck serverless run | Read its `state_message`, cancel it, submit once more (realtime-serving.md §4.8) |
| `register_feature` rejects the timeseries column | It's a `DATE` | Cast to `TIMESTAMP` (realtime-serving.md §8) |
| `Training DataFrame is missing ... for join` | A column name in the spine doesn't match the feature definition | Rename the spine column to the feature's exact name |
| `Table-update triggers are not supported for MATERIALIZED_VIEW`, then `CronSchedule is not supported for this column-selection feature` | A `ColumnSelection` over a materialized view or a foreign table | Use `Last` over a lifetime `SlidingWindow` with a `CronSchedule` (realtime-serving.md §3) |
| `Offline and online materialization destinations must differ` | Both configs use the same catalog, schema and `table_name_prefix` | Give the online config its own `table_name_prefix` |
| `Online feature store setup failed` after `fe.publish_table` on a legacy feature table | Publishing doesn't map the table for a Feature Views model | Define Feature Views over the table and materialize them (realtime-serving.md §3) |
