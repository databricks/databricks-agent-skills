---
name: databricks-model-serving
description: "Databricks Model Serving endpoint ops: endpoint CRUD (CLI or MLflow Deployments client), A/B, canary and zero-downtime version swaps, OpenAPI schemas, diagnosing latency from logs and metrics, inspecting, granting or fixing endpoint permissions (CAN_QUERY), legacy AI Gateway rate limits, Foundation Model API endpoints, serving Feature Views models (with databricks-ml-training), and calls from Databricks Apps or Vercel AI SDK clients. Not for Unity Gateway (databricks-unity-gateway); training, MLflow autologging, UC registration, custom PyFunc or ResponsesAgent authoring (databricks-ml-training); Knowledge Assistants and Supervisor Agents (databricks-genie-agents); MLflow evaluation (databricks-mlflow-evaluation)."
compatibility: Requires databricks CLI (>= v0.294.0)
metadata:
  version: "0.6.5"
  cli_command_groups: "serving-endpoints"
parent: databricks-core
---

# Model Serving Endpoints

**FIRST**: Use the parent `databricks-core` skill for CLI basics, authentication, and profile selection.

> **Gateway boundary:** This skill owns legacy AI Gateway configuration attached to a
> Model Serving endpoint, such as `serving-endpoints put-ai-gateway`. An explicit Unity
> Gateway / Unity AI Gateway request or any `databricks ai-gateway` model service, MCP
> service, or model provider service belongs to `databricks-unity-gateway`.
> An AI Gateway endpoint on the AI Gateway page (`/ml/ai-gateway/<name>`) is not this
> block either, even when a serving endpoint has the same name: read its routing, rate
> limits, and guardrails as `databricks-unity-gateway` says.

Model Serving provides managed endpoints for serving LLMs, custom ML models, and external models as scalable REST APIs. Endpoints are identified by **name** (unique per workspace).

## Serving a model that uses Feature Views (real-time ML)

If the model was logged with `fe.log_model(training_set=...)`, the endpoint looks features up from the online feature store by entity key. Callers send only the keys, the timestamps and any request-time fields. Before you create the endpoint, these must hold:

1. The online store is `AVAILABLE` (`databricks feature-store get-online-store <name>`).
2. Every looked-up feature the model uses is materialized to that store (`RequestSource` features come from the request instead), and each feature's online table has finished syncing. Check each feature, not only the materialization job runs. A `StreamingMode` feature's online table isn't a synced table; check instead that it holds values committed within seconds of the source.
3. Every model input is a Feature View feature, `RequestSource` features included. Requests carry the lookup keys and timestamps, but serving doesn't pass them to the model, so leave them out of its inputs (`exclude_columns`). Other inputs make the endpoint fail with `columns are missing`.

Creating the endpoint before these hold fails with `Online feature store setup failed`. Fix the prerequisite, then `update-config`. Don't switch to a plain MLflow model that expects callers to send feature values.

Endpoint facts for this path:

- The endpoint reads the online store as its own per-deployment service principal, which needs `SELECT` on the online tables. Whoever creates the endpoint needs `SELECT` on the tables behind its features. If lookups fail after an online table is recreated, update the endpoint with a changed configuration, such as a new model version; an update that repeats the current configuration doesn't redeploy.
- Route optimization can only be enabled when the endpoint is created, and a route-optimized endpoint needs an OAuth token with authorization details at its own URL; a PAT gets `401 Malformed token`, and an OAuth token without authorization details gets `Missing authorization details`. Use a standard endpoint unless the caller can do that exchange. Scale-to-zero isn't recommended for production.

The end-to-end path (serving decisions, gates, recipes) is in the [databricks-ml-training real-time predictions section](../databricks-ml-training/SKILL.md#real-time-predictions) (skill `databricks-ml-training`) and [realtime-serving.md](../databricks-ml-training/references/realtime-serving.md) (skill `databricks-ml-training`, file `references/realtime-serving.md`).

When waiting on an endpoint, stop on `config_update == "UPDATE_FAILED"` and read the served entity's `state.deployment_state_message`; a loop that waits only for `READY` spins forever on a failed update.

## Endpoint Types

| Type | When to Use | Key Detail |
|------|-------------|------------|
| Pay-per-token | Foundation Model APIs (Llama, GPT-5, Claude, Gemini, etc.) | Uses `system.ai.*` catalog models, pre-provisioned in every workspace. Discover at runtime — see [Foundation Model API endpoints](#foundation-model-api-endpoints) below. |
| Provisioned throughput | Dedicated GPU capacity | Guaranteed throughput, higher cost |
| Custom model | Your own MLflow models or containers | Deploy any model with an MLflow signature |

## Endpoint Structure

```
Serving Endpoint (top-level, identified by NAME)
  ├── Config
  │     ├── Served Entities (model references + scaling config)
  │     └── Traffic Config (routing percentages across entities)
  ├── AI Gateway (rate limits, usage tracking)
  └── State (READY / NOT_READY, config_update status)
```

- **Served Entities**: Each entity references a model (from Unity Catalog or MLflow) with scaling parameters. Get the entity name from `served_entities[].name` in the `get` output — needed for `build-logs` and `logs` commands.
- **Traffic Config**: Routes requests across served entities by percentage (for A/B testing, canary deployments).
- **State**: Endpoints transition `NOT_READY` → `READY` after creation or config update. Poll via `get` to check `state.ready`.

## CLI Discovery — ALWAYS Do This First

**Do NOT guess command syntax.** Discover available commands and their usage dynamically:

```bash
# List all serving-endpoints subcommands
databricks serving-endpoints -h

# Get detailed usage for any subcommand (flags, args, JSON fields)
databricks serving-endpoints <subcommand> -h
```

Run `databricks serving-endpoints -h` before constructing any command. Run `databricks serving-endpoints <subcommand> -h` to discover exact flags, positional arguments, and JSON spec fields for that subcommand.

## Create an Endpoint

> **Do NOT list endpoints before creating.**

```bash
databricks serving-endpoints create \
  --json '{
    "name": "<ENDPOINT_NAME>",
    "served_entities": [{
      "entity_name": "<MODEL_CATALOG_PATH>",
      "entity_version": "<VERSION>",
      "min_provisioned_throughput": 0,
      "max_provisioned_throughput": 0,
      "workload_size": "Small",
      "scale_to_zero_enabled": true
    }],
    "traffic_config": {
      "routes": [{
        "served_entity_name": "<ENTITY_NAME>",
        "traffic_percentage": 100
      }]
    }
  }' --profile <PROFILE>
```

- Discover available Foundation Models: see [Foundation Model API endpoints](#foundation-model-api-endpoints) below for the runtime-list snippet and default-picking rules. You can also check the `system.ai` catalog in Unity Catalog, or run `databricks serving-endpoints list --profile <PROFILE>` to see what's deployed in the workspace. Use `databricks serving-endpoints get-open-api <ENDPOINT_NAME> --profile <PROFILE>` to inspect a specific endpoint's API schema.
- Long-running operation; the CLI waits for completion by default. Use `--no-wait` to return immediately, then poll:
  ```bash
  databricks serving-endpoints get <ENDPOINT_NAME> --profile <PROFILE>
  # Check: state.ready == "READY"
  ```
- For provisioned throughput or custom model endpoints, run `databricks serving-endpoints create -h` to discover the required JSON fields for your endpoint type.

### MLflow Deployments client (Python alternative)

`mlflow.deployments.get_deploy_client("databricks").create_endpoint(name=..., config={...})` takes the same JSON shape as the CLI. Two gotchas:

- **`tags=` is a top-level kwarg**, NOT a field inside `config`. Same `[{key, value}]` shape as `serving-endpoints patch --add-tags`.
- **`traffic_config.routes[].served_model_name` = `"<model>-<version>"`** (e.g. `"turbine_failure-3"`). The API auto-derives this from the entity, but you reference the exact string in `traffic_config` — get the format wrong and the route silently doesn't match.

### Zero-downtime version swap

To roll an endpoint to a new model version: repoint the alias **and** call `update_endpoint` with the new `served_entities` + matching `traffic_config`. Missing either half is the common bug — alias-only doesn't update the endpoint; `update_endpoint`-only leaves the alias pointing at the old version.

```python
from mlflow.tracking import MlflowClient
from mlflow.deployments import get_deploy_client

registry = MlflowClient(registry_uri="databricks-uc")
deploy   = get_deploy_client("databricks")

registry.set_registered_model_alias(FULL_NAME, "prod", new_version)
deploy.update_endpoint(endpoint=ENDPOINT_NAME, config={
    "served_entities": [{"entity_name": FULL_NAME, "entity_version": new_version,
                         "workload_size": "Small", "scale_to_zero_enabled": True}],
    "traffic_config": {"routes": [
        {"served_model_name": f"{NAME}-{new_version}", "traffic_percentage": 100}
    ]},
})
```

The CLI equivalent is `databricks serving-endpoints update-config <NAME> --json '...'`. Either way, poll both `state.ready` and `state.config_update` afterward — see Endpoint Readiness below.

### Endpoint Readiness

After `create` or `update-config`, the endpoint provisions compute and loads the model. **Do not query the endpoint until it is ready.** Two state fields matter and they mean different things:

- `state.ready` — `READY` once the endpoint has any working config. Stays `READY` during a version swap.
- `state.config_update` — `NOT_UPDATING` once the *current* config update finishes; `IN_PROGRESS` during a version swap.

A loop watching only `state.ready` will say "ready" mid version-swap while the old version is still serving. **Poll both:**

```bash
databricks serving-endpoints get <ENDPOINT_NAME> --profile <PROFILE> \
  | jq '{ready: .state.ready, config_update: .state.config_update}'
# Fully ready when ready == "READY" AND config_update == "NOT_UPDATING"
```

Provisioning may take several minutes. Provisioned throughput endpoints take the longest (GPU allocation). Queries to endpoints that are not yet `READY` return 404 or 503.

## Query an Endpoint

Chat / agent endpoints use the `messages` array:

```bash
databricks serving-endpoints query <ENDPOINT_NAME> \
  --json '{"messages": [{"role": "user", "content": "Hello"}]}' --profile <PROFILE>
```

Classical-ML endpoints use `dataframe_records` (one record per row):

```bash
databricks serving-endpoints query <ENDPOINT_NAME> \
  --json '{"dataframe_records": [{"vibration": 0.42, "rpm": 18.3, "temp_c": 71.2}]}'
```

- Use `--stream` for streaming responses on chat endpoints.
- For embeddings or other custom schemas: use `get-open-api <ENDPOINT_NAME>` first to discover the request/response shape.

## Get Endpoint Schema (OpenAPI)

Returns the OpenAPI 3.1 JSON schema describing what each served model accepts and returns. Use this to understand an endpoint's input/output format before querying it.

```bash
databricks serving-endpoints get-open-api <ENDPOINT_NAME> --profile <PROFILE>
```

The schema shows paths per served model (e.g., `/served-models/<model-name>/invocations`) with full request/response definitions including parameter types, enums, and nullable fields.

## Other Commands

Run `databricks serving-endpoints <subcommand> -h` for usage details.

| Task | Command | Notes |
|------|---------|-------|
| List all endpoints | `list` | |
| Get endpoint details | `get <NAME>` | Shows state, config, served entities |
| Delete endpoint | `delete <NAME>` | |
| Update served entities or traffic | `update-config <NAME> --json '...'` | Zero-downtime: old config serves until new is ready |
| Rate limits & usage tracking | `put-ai-gateway <NAME> --json '...'` | |
| Update tags | `patch <NAME> --json '...'` | |
| Build logs | `build-logs <NAME> <SERVED_MODEL>` | Get `SERVED_MODEL` from `get` output: `served_entities[].name` |
| Runtime logs | `logs <NAME> <SERVED_MODEL>` | |
| Metrics (Prometheus format) | `export-metrics <NAME>` | |
| Permissions | `get-permissions <ENDPOINT_ID>` | ⚠️ Uses endpoint **ID** (hex string), not name. Find ID via `get`. |
| Grant a permission (e.g. `CAN_QUERY`) | `update-permissions <ENDPOINT_ID> --json '{"access_control_list": [{"group_name": "analysts", "permission_level": "CAN_QUERY"}]}'` | Endpoint **ID**, not name. Use it only to add a grant or to raise one; other grants stay. To lower or remove a grant, use `set-permissions`. A grant names `user_name`, `group_name` or `service_principal_name`. |
| Replace all permissions | `set-permissions <ENDPOINT_ID> --json '{"access_control_list": [...]}'` | ⚠️ Endpoint **ID**, not name. Replaces every direct grant on the endpoint (none given = all removed). Use `update-permissions` to add one. See below. |

Before a permissions change:

- When a `set-permissions` drops or lowers direct grants that the user did not name, show the user the current direct grants from `get-permissions` (the `all_permissions` items whose `inherited` is false; inherited grants stay) and the new list, and ask first. Just before the write, read `get-permissions` again: if the grants changed, show the new list and ask again. When the user asked to replace all grants, skip the ask.
- Always say so when the change removes or lowers the caller's `CAN_MANAGE`, direct or through a group: a caller who is not an admin then cannot manage the endpoint.

## Diagnose latency, errors and sizing from metrics

Read the endpoint's metrics over the window before and after the change, its events in that window, and each served entity's sizing from `get`. Report how each metric moved, not only its latest value.

- **Demand** is `requestRate`, requests in flight (`numParallelRequests`; when it is absent, `requestRate` × `p50Latency` in seconds) and queue time. **Capacity** is `numConcurrency`: the concurrency provisioned at that time, as the endpoint autoscales. It is not requests in flight, so at its limit it does not show by itself that capacity is used up.
- End-to-end latency (`p50Latency`, `p99Latency`) minus prediction latency (`p50PredictionLatency`, `p99PredictionLatency`, the model's own time) is queue and infrastructure time.
- An entity's capacity limit is the top of its `workload_size` range or its `max_provisioned_concurrency`. Get each size's range from the docs, and change capacity in the same mode.

| Pattern | Cause | Fix |
|---------|-------|-----|
| Demand up, queue or end-to-end latency up, `numConcurrency` at the limit | The endpoint can't scale further | More capacity: the next `workload_size`, or a higher `max_provisioned_concurrency` |
| Demand up, `numConcurrency` still rising below the limit | Autoscaling is catching up | Wait, or a higher minimum for a faster response; not a bigger size |
| `requestRate` flat, prediction latency up with end-to-end latency | The model is slower; a deploy near the change is the likely cause | Compare with the previous version or roll back; not more capacity |
| `requestRate` and prediction latency flat, end-to-end latency up | Queueing or infrastructure | More capacity only if requests in flight are near the limit |
| 5xx share (`errorRate5XX` ÷ `requestRate`) jumps after a deploy | The new version | Roll back, or read its `logs` |
| Demand far below the bottom of the range | Overprovisioned | A smaller size or lower concurrency bounds |

## What's Next

### Integrate with a Databricks App

After creating a serving endpoint, wire it into a Databricks App.

Add the endpoint resource to the app's `databricks.yml`:

```yaml
resources:
  apps:
    my_app:
      resources:
        - name: my-model-endpoint
          serving_endpoint:
            name: <ENDPOINT_NAME>
            permission: CAN_QUERY
```

And inject the endpoint name as an environment variable in `app.yaml`:

```yaml
env:
  - name: DATABRICKS_SERVING_ENDPOINT_NAME
    valueFrom: my-model-endpoint
```

Use the env var name the reading code expects: `agents()` reads `DATABRICKS_SERVING_ENDPOINT_NAME`; the custom-route example reads `FORECAST_ENDPOINT`.

Then wire the endpoint into your app: an endpoint that streams chat responses through the `agents()` plugin, or one that returns a single JSON response (such as a `pyfunc` or `sklearn` model without `predict_stream`) from a custom route in `onPluginsReady` ([Custom model endpoints](../databricks-apps/references/appkit/model-serving.md#custom-model-endpoints) (skill `databricks-apps`, file `references/appkit/model-serving.md`)). Call foundation models through a [Unity Catalog model service](../databricks-apps/references/appkit/model-serving.md#unity-catalog-model-services) (skill `databricks-apps`, file `references/appkit/model-serving.md`) instead: under Enforce Unity Gateway, direct calls to pay-per-token foundation-model endpoints, and to provisioned-throughput endpoints marked Unity Gateway-only, return 403. On Azure Government, Azure China and AWS GovCloud/DoD, where `system.ai.*` names aren't available yet, call the `databricks-<model>` endpoints. For the full app integration pattern, use the **`databricks-apps`** skill and read the [Agents Guide](../databricks-apps/references/appkit/agents.md) (skill `databricks-apps`, file `references/appkit/agents.md`).

### Develop & deploy new models

This skill is ops-focused (manage existing endpoints). For the dev-side flow — training, MLflow tracking, UC registration, custom PyFunc authoring, and hand-rolled `ResponsesAgent` code — see **[databricks-ml-training](../databricks-ml-training/SKILL.md) (skill `databricks-ml-training`)** (experimental).

## Foundation Model API endpoints

Pay-per-token, pre-provisioned in every workspace. New models land regularly and a static skill list goes stale fast — **always list at runtime instead of hard-coding names**. Filter by the `databricks-` name prefix AND by the served entity being in `system.ai.*` (other endpoints like `databricks-app-template-serving` share the prefix but aren't FM API endpoints). Use Databricks Unity Gateway (databricks-unity-gateway) to manage access to foundation model endpoints. Do not use databricks-model-serving legacy AI Gateway.

```bash
# FM API endpoints in this workspace, grouped by task (chat / embeddings / etc.)
databricks serving-endpoints list \
  | jq -r '.[]
      | select(.name | startswith("databricks-"))
      | select((.config.served_entities[0].entity_name // "") | startswith("system.ai."))
      | "\(.task)\t\(.name)"' \
  | sort
```

**Defaults when the user doesn't specify**: pick the highest-numbered Claude Sonnet for agents, the highest-numbered `-codex-max` for code, `databricks-gte-large-en` for embeddings — resolve actual names from the live list above.

**Structured output from Claude 5.5** (`databricks-claude-opus-5-5`, `databricks-claude-sonnet-5-5`, `databricks-claude-haiku-5-5`): Chat Completions rejects `response_format` for these models with HTTP 400. Use the Anthropic Messages API (`/ai-gateway/anthropic/v1/messages`, for example the `anthropic` client with `base_url=<workspace>/ai-gateway/anthropic`) and put the JSON schema in the `format` field of `output_config`, with `stream` off. See the docs' "Structured outputs" and "Query with the Anthropic Messages API" pages.

## Off-platform streaming

For apps deployed **outside** Databricks Apps (Vercel, AWS, standalone Node.js) hitting Databricks legacy AI Gateway with Vercel AI SDK v6, see [references/off-platform-streaming.md](references/off-platform-streaming.md). Off-platform apps should be updated to hit Databricks Unity Gateway (databricks-unity-gateway). For AppKit-based apps, use the `databricks-apps` skill's `agents()` plugin instead.

## Troubleshooting

| Error | Solution |
|-------|----------|
| `cannot configure default credentials` | Use `--profile` flag or authenticate first |
| `PERMISSION_DENIED` | Check workspace permissions; for apps, ensure `serving_endpoint` resource declared with `CAN_QUERY` |
| Endpoint stuck in `NOT_READY` | Wait up to 30 min for provisioned throughput. Check build logs: `build-logs <NAME> <ENTITY_NAME>` (get entity name from `get` output → `served_entities[].name`) |
| `RESOURCE_DOES_NOT_EXIST` | Verify endpoint name with `list` |
| Query returns 404 | Endpoint may still be provisioning; check `state.ready` via `get` |
| `Online feature store setup failed` | Online store not `AVAILABLE`, or features not materialized yet. See [Serving a model that uses Feature Views](#serving-a-model-that-uses-feature-views-real-time-ml) |
| Logs show `columns are missing: {...}` for a Feature Views model | The model takes inputs that aren't features. Retrain with the keys and timeseries columns in `exclude_columns`, so every model input is a feature (see [realtime-serving.md](../databricks-ml-training/references/realtime-serving.md#9-errors-and-fixes) (skill `databricks-ml-training`, file `references/realtime-serving.md`)) |
| `RATE_LIMIT_EXCEEDED` (429) | AI Gateway rate limit; check `put-ai-gateway` config or retry after backoff |
| Endpoint missing from the Serving UI after deploy | UI filter defaults to "Owned by me". Deploy jobs run as a service principal, so the endpoint is hidden until you switch to "All". `databricks serving-endpoints list` always shows it. |
