---
name: databricks-ml-training
description: "Train ML models on Databricks and build real-time ML end to end: classification, regression and deep learning (XGBoost, scikit-learn, LightGBM, PyTorch) with Optuna or a grid search, @prod/@challenger aliases, batch scoring (spark_udf, fe.score_batch), custom PyFunc and ResponsesAgent (LangGraph) models; Feature Store and Feature Views (create_feature, time windows, point-in-time create_training_set, materialize_features to offline and Lakebase online stores, streaming features, Feature Serving); real-time predictions with automatic feature lookup (references/realtime-serving.md). Not for endpoint ops (databricks-model-serving) or MLflow evaluation (databricks-mlflow-evaluation)."
compatibility: Requires databricks CLI (>= v0.294.0)
metadata:
  version: "0.4.2"
parent: databricks-core
---

# ML Training on Databricks

**FIRST**: Use the parent `databricks-core` skill for CLI basics, authentication, and profile selection.

Train with MLflow → register to Unity Catalog → consume the **same artifact** as either a batch Spark UDF over Delta or (when low-latency is required) a real-time serving endpoint.

> **Always train on Databricks** (serverless job or notebook), never in the local Python process the agent is running in. Local training has no access to the silver tables, no MLflow tracking server, no UC registry path, and dies if the chat session drops — submit `databricks jobs submit --no-wait` (see "Train + deploy as a serverless job" below). Only fall back to local execution if the user explicitly asks for it.

**If the model will serve real-time predictions, follow [Real-time predictions](#real-time-predictions) below.** It sets the decisions, the gates and the order of work; the details are in [references/realtime-serving.md](references/realtime-serving.md).

If you need to manage a serving endpoint **after** the model is registered (creating endpoints, traffic config, version-swapping, querying, Foundation Model API endpoints), see [databricks-model-serving](../databricks-model-serving/SKILL.md) (skill `databricks-model-serving`).

| Consumption | When | How |
|---|---|---|
| **Batch** | Dashboards, daily/hourly scores, predictions read by Genie/Dashboards or an app (often synced to a Lakebase table) | Features computed from history, or a team that uses Feature Store: Feature Views → `create_training_set` → `fe.log_model` → a scheduled `fe.score_batch` job. See [Batch scoring with Feature Store](#batch-scoring-with-feature-store). Feature columns already in one table and no Feature Store: `mlflow.pyfunc.spark_udf(...)` → `INSERT INTO gold_predictions`. |
| **Real-time endpoint** | Score on a user action (fraud at authorization, rec at page load) — sub-100ms | `mlflow.deployments.get_deploy_client()` (classical) / `agents.deploy()` (agents). Endpoint lifecycle: see [databricks-model-serving](../databricks-model-serving/SKILL.md) (skill `databricks-model-serving`). |

## Real-time predictions

Use this path when a caller needs a prediction for each request: an app, service or API calls an endpoint and gets a score back. The reference **[references/realtime-serving.md](references/realtime-serving.md)** holds the decisions, the gates, two parameterized recipes, and the product behavior that affects them. Read it before writing feature code for a real-time model.

**Decide first**

- **Batch consumers** (a dashboard, a daily work list, a campaign) need no online store and no endpoint. Score on a schedule with `fe.score_batch`.
- **Real-time** has three serving paths: a model with automatic feature lookup on Model Serving (the default), a features-only FeatureSpec on Feature Serving, or direct reads of the online store. Choose by where the model runs (reference §1).
- **Classify every input by when it's known:** an attribute known before the request, history fresh to hours, history fresh to seconds, part of the request, or known only after the prediction. The class sets the feature type and the trigger (reference §2). If the user says the caller sends some values, declare them as `RequestSource` inputs and train on their logged historical values.
- **Put logic where Feature Store can see it.** A single-step filter or cast goes in `filter_condition` or `transformation_sql`. Joins and multi-step logic go in a triggered Spark Declarative Pipeline read through `SdpSource`. Existing pipelines and feature tables stay as they are, and Feature Views are defined over them (reference §3).
- **Build on what the project already has.** Before defining features, list its pipelines and their output tables, its feature tables, its online stores, and the feature specs of the models it serves. Use each asset the user names, even one whose data looks old (tell the user instead of dropping it). When a Feature Views call fails, fix that call rather than copying a table to work around it (reference §3, and [references/realtime-errors.md](references/realtime-errors.md)).

**Critical path**

1. Choose the online store. Reuse a suitable existing store, and ask the user when more than one fits. If none fits, ask the user before you create one, because it bills while it exists, and use the name and capacity they approve. Start it first, because it provisions while you work.
2. Build the spine (keys, prediction time, label) and pass its gates.
3. Register the features, then ask the user before materializing them. The materialization jobs run in the background for minutes.
4. Train and log with `fe.log_model` while materialization runs.
5. Gate on online sync for every looked-up feature, one at a time, before creating the endpoint. `RequestSource` features come from the request and have no online copy.
6. Ask the user before creating the endpoint with automatic feature lookup. Wait for it to be ready, and stop on failure.
7. Verify with a request that carries only the keys, the timestamps and the request fields.

Don't tune accuracy before the endpoint answers correctly, unless the user asks. Use an SDP only when the logic needs one, because each pipeline refresh adds minutes to training and materialization.

**Contracts before shipping** (each is a gate; the checks are in reference §5)

- point-in-time correctness
- every model input available at serving time
- training and serving agree (`score_batch` and the endpoint score the same keys)
- ready online (synced online tables)
- new events and unknown keys
- output fits the consumer (a probability for a risk score, the real unit for a regression)
- freshness measured for each feature

**Running the steps.** In a notebook, run the cells in order, and each cell's output is its gate. From a CLI agent, submit each step as a serverless one-time run (`databricks jobs submit --no-wait`) and poll it until it reaches a terminal state, reading each task's state. Stop on failure states, not after a fixed wait.

---

## Batch scoring with Feature Store

This is the default batch flow when features are computed from history (windows over events or readings, values as of a prediction time) or when the team uses Feature Store. "We use Feature Store" means Feature Views. Use feature tables only when the user asks for them, or when the features must be Delta Shared or published to a third-party online store (DynamoDB, Cosmos DB), which Feature Views can't do.

```
source tables (events, readings, entities)       spine: keys, prediction time, label
        ▼ Feature Views (fe.create_feature)               │
        └───────► fe.create_training_set(df=spine) ◄──────┘   values as of each row's timestamp
                         ▼ train
                  fe.log_model(training_set=..., registered_model_name=...) → UC, @prod alias
                         ▼ scheduled job
                  fe.score_batch("models:/<name>@prod", df=<this run's spine>)
                         ▼ keys + prediction + model version
                  <entity>_predictions   ◄── dashboards, apps, Genie read this
```

If you know the feature-table API, each call maps to a Feature Views call. Use the right-hand column for new work:

| Feature-table API | Feature Views |
|---|---|
| `fe.create_table(...)` / `fe.write_table(...)` with computed features | No table to write. `fe.create_feature(source=DeltaTableSource(...), function=..., entity=[...], timeseries_column=..., catalog_name=..., schema_name=..., name=...)` over the source table |
| `FeatureLookup(table_name=..., lookup_key=..., timestamp_lookup_key=...)` | The `Feature` objects that `fe.create_feature` returns |
| `fe.create_training_set(df=..., feature_lookups=[...], label=...)` | `fe.create_training_set(df=spine, features=[...], label=..., exclude_columns=[...])` |
| `fe.publish_table(...)` | `fe.materialize_features(...)` |
| `fe.log_model(...)`, `fe.score_batch(...)` | The same calls |

```python
from databricks.feature_engineering import FeatureEngineeringClient
from databricks.feature_engineering.entities import DeltaTableSource, ColumnSelection

fe = FeatureEngineeringClient()
src = DeltaTableSource(catalog_name="<catalog>", schema_name="<schema>", table_name="<source_table>")
features = [
    fe.create_feature(source=src, function=ColumnSelection(col), entity=["<id>"], timeseries_column="<ts>",
                      catalog_name="<catalog>", schema_name="<schema>", name=col)
    for col in ["<col_a>", "<col_b>"]
]  # windowed aggregations use AggregationFunction(...) in place of ColumnSelection; see references/feature-views.md
training_set = fe.create_training_set(df=spine, features=features, label="<label>",
                                      exclude_columns=["<id>", "<ts>"])
```

- **Declare features over the source data instead of precomputing them.** Express windows and lookups as Feature Views, and let `create_training_set` and `fe.score_batch` compute each value as of the spine row's timestamp. If you compute per-snapshot aggregates into your own table and register it as a feature table, the logic exists twice and point-in-time correctness becomes your code's job. Cleaning that one source can't express goes in `transformation_sql`, or in an SDP pipeline read through `SdpSource` ([Feature Engineering](#feature-engineering-with-feature-views)).
- **Columns that already exist are `ColumnSelection` features**, keyed by the record's id, as in the example above. When the rows to train on and the rows to score sit in separate tables, first write the feature columns of both, without the label, to one source table. Copying raw columns into a source is fine. Computing aggregates into one is what Feature Views replace.
- **The spine is the contract.** It has one row per entity per prediction time, with the entity keys, the prediction time in every feature's `timeseries_column`, and the label. The scoring spine has the same columns without the label. Labels stay out of the feature sources. Any other spine column becomes a model input unless you list it in `exclude_columns`.
- **Preprocessing goes inside the logged model.** `fe.log_model` derives the model signature from the training set's features. Don't pass your own `signature` or `input_example`: one taken from a transformed frame replaces it, and `score_batch` then fails schema enforcement. Put encoding and casts in a scikit-learn `Pipeline`, and log the pipeline.
- **Look up the registered version after `fe.log_model`**, and point an alias at it ([Gotchas](#gotchas-the-ones-that-cost-time)). The scoring job loads `models:/<name>@<alias>`.
- **Trim `fe.score_batch` output.** It returns every input column, every looked-up feature, and `prediction`. Select the keys and `prediction` before you join other tables or write.
- **A ranking or risk score needs a probability.** `score_batch` and serving call `predict`, and a scikit-learn classifier's `predict` returns classes. Log a model whose `predict` returns the positive-class probability ([references/realtime-serving.md](references/realtime-serving.md), Recipe A).
- **Models with `StreamSource` features can't use `score_batch`.** Serve them from an endpoint.
- Batch consumers need no online store and no endpoint.

---

## Plain batch flow (feature columns already in one table)

```
silver_<features>  +  silver_<labels>
        ▼
   notebook (as a serverless job):
   ├── train with mlflow.autolog (XGBoost / sklearn / etc.)
   ├── mlflow.register_model → UC: {catalog}.{schema}.{model}
   ├── set_registered_model_alias(name, "prod", version)
   └── spark_udf(@prod) over latest features → MERGE into gold_predictions
        ▼
gold_<entity>_predictions   ◄── dashboards, apps, Genie read this
```

Use this flow when the feature columns already exist in one silver table and the team doesn't use Feature Store. Otherwise use [Batch scoring with Feature Store](#batch-scoring-with-feature-store).

One notebook, one artifact. Re-running = retraining. Gold is where truth lives — read paths never call the model directly. Keep label-window logic (`failure occurred within 7 days`) in the notebook during dev; once stable, promote to a silver materialized view in SDP.

---

## Train and register (the 90% case)

`mlflow.autolog()` captures params, metrics, code, and the model artifact for every run; `registered_model_name=...` auto-registers the best run to UC (auto-incremented version). Wrap training with **Optuna** so each trial is a child run and the best one is what gets registered.

**Always `mlflow.set_registry_uri("databricks-uc")`** — without it, models land in the deprecated workspace registry. **The experiment's parent folder must exist** — `set_experiment` does NOT auto-create it (fails with `NOT_FOUND: Parent directory does not exist`). Pre-create it once with `databricks workspace mkdirs` before the job runs.

```bash
# Once per project — create the parent folder for the MLflow experiment.
databricks workspace mkdirs /Users/me@example.com/turbine_project
```

Use the Databricks notebook source format (`# Databricks notebook source` header, `# COMMAND ----------` separators, `# MAGIC %md`/`%sql` magics for markdown/SQL cells):

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # Turbine failure prediction
# MAGIC
# MAGIC Train an XGBoost classifier on engineered turbine telemetry features.
# MAGIC ## Data exploration

# COMMAND ----------

# (basic data exploration — class balance, schema sanity, etc.)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Training the model

# COMMAND ----------

import mlflow, mlflow.xgboost, optuna
from mlflow.tracking import MlflowClient
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score

mlflow.set_registry_uri("databricks-uc")
mlflow.set_experiment("/Users/me@example.com/turbine_project/mlflow_experiment")

CATALOG, SCHEMA, NAME = "ai_demo_gen", "wind_farm", "turbine_failure"
FULL_NAME = f"{CATALOG}.{SCHEMA}.{NAME}"

# Autolog WITHOUT registered_model_name — otherwise every Optuna trial registers a new UC
# version, and a max-by-version pick lands on the last trial to finish, not the best one.
mlflow.xgboost.autolog(log_input_examples=True)

# For imbalanced labels: stratify the split, set scale_pos_weight = neg/pos.
def objective(trial):
    params = {
        "n_estimators":  trial.suggest_int("n_estimators", 100, 400),
        "max_depth":     trial.suggest_int("max_depth", 3, 10),
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.3, log=True),
    }
    with mlflow.start_run(nested=True):
        m = XGBClassifier(**params).fit(X_train, y_train)
        return roc_auc_score(y_test, m.predict_proba(X_test)[:, 1])

with mlflow.start_run(run_name="hpo") as parent:
    study = optuna.create_study(direction="maximize")
    study.optimize(objective, n_trials=20)

# COMMAND ----------
# MAGIC %md
# MAGIC ## Retrain best params and register

# COMMAND ----------
# Retrain on the winning trial's params explicitly, then register that single model.
with mlflow.start_run(run_name="best"):
    best = XGBClassifier(**study.best_params).fit(X_train, y_train)
    mlflow.log_metric("val_auc", study.best_value)
    info = mlflow.xgboost.log_model(best, name="model", registered_model_name=FULL_NAME)

# Stages are deprecated — UC uses movable aliases. Repoint @prod at the version we just registered.
client = MlflowClient(registry_uri="databricks-uc")
client.set_registered_model_alias(FULL_NAME, "prod", info.registered_model_version)
```

**Framework autolog**: `mlflow.{sklearn,xgboost,lightgbm,pytorch,tensorflow,spark}.autolog()`.

**Aliases, not stages**: UC dropped `Staging`/`Production`. Use movable `@prod`/`@challenger`; load with `models:/{full_name}@prod`. Promoting a new version is one `set_registered_model_alias` call.

---

## Consume: batch scoring over Delta

The cheap, default path **for models NOT backed by Feature Views**. Load the registered model as a Spark UDF and score a Delta table; write predictions to a gold table that downstream consumers read. **For Feature Views-backed models** (logged with `fe.log_model(training_set=...)`), skip `spark_udf` entirely and use `fe.score_batch()`, except for models with `StreamSource` features, which `score_batch` rejects — see the [Feature Engineering](#feature-engineering-with-feature-views) section.

```python
# COMMAND ----------
# MAGIC %md
# MAGIC ## Score and save to a gold predictions table

# COMMAND ----------
import mlflow
from pyspark.sql import functions as F

# env_manager rules:
#   "local"     → same runtime as training (same notebook/job). Fastest, default in dev/demo.
#   "virtualenv"→ different runtime than training; rebuilds the model's env.
#   "uv"        → same as virtualenv but faster (MLflow ≥ 2.22).
predict = mlflow.pyfunc.spark_udf(
    spark,
    model_uri=f"models:/{FULL_NAME}@prod",
    env_manager="local",
)

features = spark.table(f"{CATALOG}.{SCHEMA}.silver_turbine_features_latest")
feature_cols = [c for c in features.columns if c != "turbine_id"]   # exclude the join key
scored = features.withColumn("risk_score", predict(*[features[c] for c in feature_cols]))

# Overwrite-per-run pattern for "latest score per entity":
scored.select("turbine_id", "risk_score", F.current_timestamp().alias("scored_at")) \
    .write.mode("overwrite").saveAsTable(f"{CATALOG}.{SCHEMA}.gold_turbine_predictions")
```

For incremental scoring with history, MERGE into the predictions table instead of overwrite.

---

## Real-time serving (when required)

After registering a model to UC, deploy it behind a Model Serving endpoint. The dev-side call is `mlflow.deployments.get_deploy_client("databricks").create_endpoint(...)` for classical ML or `agents.deploy(...)` for `ResponsesAgent`s. First deploy is ~5 min for classical ML.

For endpoint create / update / version-swap, traffic config, AI Gateway, querying, the `state.ready` + `state.config_update` two-field readiness check, and Foundation Model API endpoints, see **[databricks-model-serving](../databricks-model-serving/SKILL.md) (skill `databricks-model-serving`)**.

---

## Train + deploy as a serverless job

Training notebooks run a few minutes (Optuna + UC register; endpoint warmup adds 5–15 min if you also deploy). Submit as a serverless one-time run so the CLI doesn't block. The notebook ends with `dbutils.notebook.exit(json.dumps({...}))` so the structured result (`model_version`, `val_auc`, `endpoint_name`) reaches `.notebook_output.result`.

**Size a long run before you submit it.** Single-node training (scikit-learn, for example) shows no progress until a fit ends, and a scikit-learn search that is stopped returns nothing: no model, no results. Size any training that can take more than a few minutes (a large table, many trees or boosting rounds, cross-validation, any hyperparameter search) before the full run starts:

1. **Time a small version first**, with the settings of the full run (estimator, `n_jobs`, compute): one fit on a sample (for example 10% of the rows), or the slowest combination on one fold, as its own short run. Print the fit time from inside the code, since the run's duration also counts startup and data load. Submit that run without `--no-wait`: `databricks jobs submit` then waits for it (up to `--timeout`, 20 minutes by default), and you get the timing without a poll loop. Give the shell call a timeout that covers the run. Estimate the full run: the number of fits (combinations × folds, plus the final refit) × the time per fit, scaled to the full row count, divided by the fits that run at the same time. Fits run side by side only when each uses fewer than all the cores. Add half again: estimates come out low.
2. **Over about 40 minutes: stop before you start it**, even when the user wrote the exact grid. Tell the user the estimate and offer the choices: the full run as a background job with `timeout_seconds` set, or a smaller search (`RandomizedSearchCV` with `n_iter`, `HalvingGridSearchCV` (experimental: import `sklearn.experimental.enable_halving_search_cv` first), Optuna with `n_trials` or `timeout`, early stopping, fewer folds, a sample) with its own estimate. Wait for the answer, unless the user already said how to handle a long run.
3. **After a timeout or a stopped run, re-plan from step 1.** Don't submit the same fit or search again unchanged, or with a longer timeout.

```bash
# 1. Upload the training notebook
databricks workspace import /Workspace/Users/me@example.com/turbine_project/train \
  --file ./train_notebook.py --format SOURCE --language PYTHON --overwrite

# 2. Submit as serverless one-time run (returns {"run_id": N} immediately with --no-wait)
RUN_ID=$(databricks jobs submit --no-wait --json '{
  "run_name": "turbine-train-and-deploy",
  "tasks": [{
    "task_key": "train",
    "notebook_task": {"notebook_path": "/Workspace/Users/me@example.com/turbine_project/train"},
    "environment_key": "ml_env"
  }],
  "environments": [{
    "environment_key": "ml_env",
    "spec": {
      "client": "4",
      "dependencies": ["mlflow==3.1.0", "xgboost==2.1.3", "optuna==4.1.0", "scikit-learn==1.5.2"]
    }
  }]
}' | jq -r .run_id)

# 3. Poll until a terminal life_cycle_state.
for _ in $(seq 60); do
  STATE=$(databricks jobs get-run "$RUN_ID" | jq -r '.state.life_cycle_state // "UNKNOWN"')
  echo "$(date +%H:%M:%S) $STATE"
  [[ "$STATE" =~ ^(TERMINATED|SKIPPED|INTERNAL_ERROR)$ ]] && break
  sleep 30
done
[[ "$STATE" =~ ^(TERMINATED|SKIPPED|INTERNAL_ERROR)$ ]] || { databricks jobs cancel-run "$RUN_ID"; exit 1; }

# life_cycle_state TERMINATED only means "the run ended" — check result_state.
RESULT=$(databricks jobs get-run "$RUN_ID" | jq -r '.state.result_state // "UNKNOWN"')
echo "result_state=$RESULT"
[[ "$RESULT" == "SUCCESS" ]] || { echo "Run did not succeed"; exit 1; }

# 4. Pull structured output via the TASK run_id (NOT the submit run_id).
TASK_RUN_ID=$(databricks jobs get-run "$RUN_ID" | jq -r '.tasks[0].run_id')
databricks jobs get-run-output "$TASK_RUN_ID" | jq '.notebook_output.result'
# → '{"model_version":"3","val_auc":0.91,"rows_scored":124,"endpoint":"turbine-risk-endpoint"}'
```

Common `jobs submit` traps to be aware of: `environments[].spec.client: "4"` is required on serverless notebook tasks; use the TASK run_id (`tasks[0].run_id`) — NOT the submit run_id — for `get-run-output`; `print()` is unreliable on serverless one-time runs (use `dbutils.notebook.exit(json.dumps(...))`); `jobs submit` rejects `tags`; `--json` takes an inline JSON string or `@path/to/file.json`, and does not read stdin (`@-` fails). For the broader `databricks-jobs` skill, see **[databricks-jobs](../databricks-jobs/SKILL.md) (skill `databricks-jobs`)**.

---

## Custom pyfunc

When sklearn/XGBoost autolog isn't enough — custom preprocessing, multiple sub-models, external API calls, ensemble logic. See **[references/custom-pyfunc.md](references/custom-pyfunc.md)** for a full worked example. Two non-obvious things:

- **`python_model="path/to/file.py"`** (file path, not class instance) + `mlflow.models.set_model(MyModel())` at the end of that file. This is the "Models from Code" pattern — the file is logged verbatim, no pickling of the class.
- **`mlflow.models.predict(model_uri=..., input_data=..., env_manager="uv")`** before deploying. Catches missing deps before the endpoint does.

---

## Custom GenAI agents

Hand-rolled `ResponsesAgent` (LangGraph + UC Function tools + Vector Search retrieval) — see **[references/genai-agents.md](references/genai-agents.md)**.

Prefer no-code authoring via [databricks-genie-agents](../databricks-genie-agents/SKILL.md) (skill `databricks-genie-agents`) (tables + documents in UC volumes; replaces the legacy Knowledge Assistant / Supervisor Agent) unless the user explicitly needs a custom LangGraph agent.

---

## Feature Engineering with Feature Views

Default to Feature Views for feature engineering, batch and real-time, unless the user asks for something else. When the logic is more than one source and the listed aggregations can express, take the routes below in order rather than computing features outside Feature Store. Read **[references/feature-views.md](references/feature-views.md)** before writing feature-engineering code; it lists the supported sources, windows, and aggregation functions.

When a batch feature needs logic beyond one source table and the aggregation functions `references/feature-views.md` lists, try these in order:

1. **`transformation_sql` on the `DeltaTableSource`** for renames, casts, and derived columns of one table.
2. **`SdpSource`** for joins, multi-step transforms, or custom windowing: write the logic in a triggered Spark Declarative Pipeline ([databricks-pipelines](../databricks-pipelines/SKILL.md) (skill `databricks-pipelines`)) and point Feature Views at its output table. Feature Store runs the pipeline before each materialization and backfill.
3. **`DeltaTableSource` on the pipeline's output table** when the pipeline is continuous or scheduled outside Feature Store.

Whichever route you take, the output table must keep an event timestamp for `timeseries_column`. A current-snapshot table joined onto historical labels leaks future values into training.

When a streaming feature needs a stream-stream join, a stream-static join, a multi-step aggregation, or an aggregation function `references/feature-views.md` doesn't list for streaming sources, compute it in a Spark Declarative Pipeline that writes a Delta table with change data feed enabled, and materialize a `DeltaTableSource` feature on it with `StreamingMode()`, online only. `StreamingMode()` on a change-data-feed table runs in micro-batches every 5 seconds, so features are fresh within seconds; measure the freshness you get. If it's rejected, use a Kafka Stream for freshness under 5 minutes, or `TableTrigger()` (reference §7). Route the feature through a Stream (`fe.create_stream` + `StreamSource`, over Kafka, or Kinesis with an enhanced fan-out consumer; Kinesis is AWS-only) only when it needs sub-second freshness or a `SawtoothWindow`; ingestion then starts at the latest offset, so seed history with `backfill_source`.

Use feature tables and `FeatureLookup` only when the user explicitly asks for them; see **[references/feature-tables.md](references/feature-tables.md)**. When a project already has feature tables, keep them and define Feature Views over them rather than rewriting the tables.

Train/score path with Feature Views: `create_training_set(features=[...])` → `fe.log_model(training_set=...)` → `fe.score_batch`, or a model serving endpoint when any feature is on a `StreamSource`. For real-time serving, follow [Real-time predictions](#real-time-predictions).

---

## Gotchas (the ones that cost time)

| Trap | Fix |
|---|---|
| Model lands in workspace registry, not UC | `mlflow.set_registry_uri("databricks-uc")` *before* logging |
| Endpoint returns PERMISSION_DENIED at first query | Pass `resources=[...]` to `log_model` (covers UC functions, VS indexes, other endpoints, Lakebase) — see [references/genai-agents.md#resources-that-need-passthrough-auth](references/genai-agents.md#resources-that-need-passthrough-auth) for the full list |
| Used `transition_model_version_stage` | Stages are deprecated in UC. Use `client.set_registered_model_alias(name, "prod", version)` |
| `spark_udf` rebuilds a virtualenv on every call | Pass `env_manager="local"` when training+scoring share a runtime |
| `pip_requirements` mismatch crashes endpoint at load | Pin exact versions; or pull live with `f"mlflow=={get_distribution('mlflow').version}"` |
| `agents.deploy()` produced a weirdly-named endpoint | Pass `endpoint_name=...` explicitly. Auto-derived name is `agents_<catalog>-<schema>-<model>` |
| `fe.log_model(...)` returns `registered_model_version=None` | It registers the model, but returns the info of the logged model. Look the version up by run ID: `max(int(v.version) for v in MlflowClient().search_model_versions(f"name='{NAME}'") if v.run_id == info.run_id)` |
| Duplicate-column errors after joining `fe.score_batch` output | It returns every input column, every looked-up feature, and `prediction`. Select the keys and `prediction` first |
| A classifier scores only 0 or 1 through `score_batch` or an endpoint | Both call `predict`. Log a model whose `predict` returns the positive-class probability (Recipe A in [references/realtime-serving.md](references/realtime-serving.md)) |
| `Feature does not have a catalog and schema` from `fe.log_model` | `create_training_set` accepts a `Feature(...)` you built yourself, but logging needs registered features. Pass the objects that `fe.create_feature` or `fe.register_feature` return, `RequestSource` features included |
| `AlreadyExists` from `fe.create_feature` on a rerun | An earlier run registered it. Use `fe.get_feature(full_name=...)` |
| `Input is missing columns` from the endpoint | Every request needs each lookup key and `RequestSource` field. Values aren't range-checked |
| The endpoint returns `Error ''` | The model expects a column serving doesn't pass, such as a key or a timestamp. Keep those out of the model inputs (`exclude_columns`). `fe.log_model(..., validate_serving_inputs=True)` catches it at log time |
| `Missing authorization details` querying an endpoint | It's route-optimized and needs an OAuth token with authorization details. Use a standard endpoint unless the caller can do that exchange |
| `No module named 'pyspark'` when the endpoint loads the model | Keep `pyspark` out of the model's code. Pass `extra_pip_requirements`, not `pip_requirements`, which replaces what MLflow infers |
| `SHOW FEATURES IN <schema>` is a syntax error | There's no SQL for Feature Views. Use `fe.list_features` |
| `DeadlineExceeded` from any Feature Store call | The server may have created the object anyway. Look it up (`fe.get_feature`, `fe.list_materialized_features`) before retrying, and retry only what's missing |
| `ModuleNotFoundError: No module named 'databricks.feature_engineering'` in a serverless job | Add `databricks-feature-engineering>=0.18.3` to the job environment's `dependencies`, or `%pip install` it at the top of the notebook |

Endpoint-lifecycle gotchas (readiness two-state, version-swap, Serving-UI SP filter) live in [databricks-model-serving](../databricks-model-serving/SKILL.md) (skill `databricks-model-serving`).

---

## Reference files

| File | Contents |
|---|---|
| [references/custom-pyfunc.md](references/custom-pyfunc.md) | Single end-to-end custom pyfunc example: artifacts, signature, code_paths, log → register → deploy → query. |
| [references/genai-agents.md](references/genai-agents.md) | Custom LangGraph `ResponsesAgent` with UC Function + Vector Search tools. `create_text_output_item` gotcha and the `resources=[...]` passthrough-auth list. For no-code agents prefer **databricks-genie-agents**. |
| [references/feature-views.md](references/feature-views.md) | Feature Engineering with Feature Views (GA): choosing entities and windows, the `Feature` object, Delta/Stream/Request sources, `create_stream`, streaming windows and destinations, window ↔ operator compatibility, `compute_features`, point-in-time `create_training_set` and holdout eval, `register_feature`, `materialize_features` triggers, teardown order, and batch / online model / Feature Serving patterns. Requires `databricks-feature-engineering>=0.18.3`. |
| [references/realtime-serving.md](references/realtime-serving.md) | Real-time serving: the serving-path and input-classification decisions, the critical path and its gates, the contracts to check, two parameterized recipes (classification and regression), streaming features, and known product behavior. |
| [references/realtime-errors.md](references/realtime-errors.md) | Real-time serving errors: each symptom, its cause and its fix. |
| [references/feature-tables.md](references/feature-tables.md) | Feature tables with `FeatureLookup`, for when the user asks for them: `create_table` with primary keys, time series tables and `timestamp_lookup_key`, `score_batch`, `publish_table` to an online store, and Feature Views over existing feature tables. |

## Related skills

- **[databricks-model-serving](../databricks-model-serving/SKILL.md) (skill `databricks-model-serving`)** — serving-endpoint lifecycle (create, query, update-config, version-swap, AI Gateway, Foundation Model API endpoints).
- **[databricks-genie-agents](../databricks-genie-agents/SKILL.md) (skill `databricks-genie-agents`)**: no-code agents over tables + documents (replaces legacy Knowledge Assistants / Supervisor Agents). Prefer this over hand-rolling agents.
- **[databricks-mlflow-evaluation](../databricks-mlflow-evaluation/SKILL.md) (skill `databricks-mlflow-evaluation`)** — evaluate model/agent quality before promoting `@prod`.
- **[databricks-vector-search](../databricks-vector-search/SKILL.md) (skill `databricks-vector-search`)** — vector indexes used as retrieval tools in agents.
- **[databricks-jobs](../databricks-jobs/SKILL.md) (skill `databricks-jobs`)** — create and update job tasks, compute, triggers, and schedules.
- **[databricks-unity-catalog](../databricks-unity-catalog/SKILL.md) (skill `databricks-unity-catalog`)** — UC governs the registered model: permissions, lineage, audit.
