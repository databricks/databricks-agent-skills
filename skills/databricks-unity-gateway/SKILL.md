---
name: databricks-unity-gateway
description: "Use when querying or calling pay-per-token foundation models, or when managing or querying Unity Gateway (Unity AI Gateway) services: model provider, MCP and system.ai services, and three-part names (catalog.schema.service). Also for spend budgets, usage alerts and system.ai_gateway.usage queries, migration from legacy AI Gateway, reading an AI Gateway endpoint (a /ml/ai-gateway/<name> link: routing, rate limits, guardrails), and PERMISSION_DENIED on a three-part model name when the workload has only Model Serving endpoint access (CAN_QUERY). Not for legacy AI Gateway on Model Serving endpoints: use databricks-model-serving."
compatibility: Requires databricks CLI (>= v1.11.0)
metadata:
  version: "0.1.7"
  cli_command_groups: "ai-gateway, account budgets"
parent: databricks-core
---

# Unity Gateway

Use the parent `databricks-core` skill for CLI authentication and profile selection.

Unity Gateway provides Unity Catalog securables for governed access to AI services. The CLI
command group keeps the earlier product name: `databricks ai-gateway --help`.

## Choose the Correct Gateway

| Request | Use |
|---|---|
| Unity Gateway model service, MCP service, or model provider service | This skill and `databricks ai-gateway` |
| AI Gateway configuration on a Model Serving endpoint, including `put-ai-gateway` | `databricks-model-serving` and `databricks serving-endpoints` |
| Lakeflow Connect ingestion gateway | `databricks-lakeflow-connect` |

Treat **Unity AI Gateway** as an earlier name for **Unity Gateway** when the resource is a
Unity Catalog securable. Do not translate legacy Model Serving AI Gateway resources into
Unity Gateway resources unless the user explicitly requests a migration.

## CLI Workflow

Use the Databricks CLI for resource lifecycle and permission management. Do not substitute
direct REST calls or a Databricks SDK for those operations. Python clients are supported
for querying model and model provider services; read [Query services](references/querying.md).

An explicit request for **Unity Gateway**, **Unity AI Gateway**, or
`databricks ai-gateway` belongs to this skill. Do not switch to
`databricks-model-serving` merely because the request involves a model service or a
workspace. Use that skill only for a legacy per-endpoint AI Gateway operation or when a
provisioned-throughput destination requires Model Serving endpoint details.

1. Verify the CLI meets the minimum version:

   ```bash
   databricks --version
   ```

2. Inspect the command and the relevant operation before constructing a payload:

   ```bash
   databricks ai-gateway --help
   databricks ai-gateway <operation> --help
   ```

3. Pass create and update configuration through `--json`. Use an explicit profile when
   profile-based authentication is required:

   ```bash
   databricks ai-gateway <operation> --json @payload.json --profile <PROFILE>
   ```

Do not invent JSON fields from similarly named legacy APIs. Build the payload from the
installed CLI help and the Unity Gateway documentation for the selected service type.

## Service Types

| Service type | CLI operations |
|---|---|
| Model service | `create-model-service`, `get-model-service`, `list-model-services`, `update-model-service`, `delete-model-service`; read [Model services](references/model-services.md) |
| MCP service | `create-mcp-service`, `get-mcp-service`, `list-mcp-services`, `update-mcp-service`, `delete-mcp-service`; read [MCP services](references/mcp-services.md) |
| Model provider service | `create-model-provider-service`, `get-model-provider-service`, `list-model-provider-services`, `update-model-provider-service`, `delete-model-provider-service`; read [Model provider services](references/model-provider-services.md) |

## Read an AI Gateway endpoint

An AI Gateway endpoint has a name without dots (for example `databricks-gpt-5-4` or a
custom `support-router`), and its page is `<workspace-url>/ml/ai-gateway/<name>`. It is not
a Unity Catalog service, and no `databricks ai-gateway` command reads it. Read it from the
AI Gateway v2 API:

```bash
databricks api get /api/ai-gateway/v2/endpoints/<name> --profile <PROFILE>
```

`GET /api/ai-gateway/v2/endpoints` lists the endpoints (paginated by `next_page_token`).
The endpoint's `config` holds its `destinations`, `fallback`, `rate_limits`, `guardrails`,
`inference_table`, and `usage_tracking`. Do not read these from `databricks serving-endpoints
get`: a serving endpoint with the same name has its own, unrelated `ai_gateway` block, which
reports other rate limits and guardrails.

## Querying and permissions

- Before writing Python that invokes a model or model provider service, read [references/querying.md](references/querying.md).
- Before checking, granting, or revoking Unity Gateway access, read [references/permissions.md](references/permissions.md).
- Before any model-service operation, read [references/model-services.md](references/model-services.md). It contains the current resource-name conventions, JSON payload fields, required-input gate, and lifecycle commands.
- Before any MCP-service operation, read [references/mcp-services.md](references/mcp-services.md) for the equivalent MCP-specific contract.
- Before any model-provider-service operation, read [references/model-provider-services.md](references/model-provider-services.md).
- Before setting up a spend budget or spend alert on Unity Gateway usage, or explaining a request that a budget blocked, read [references/budgets.md](references/budgets.md).
- Before any account-scoped operation (account groups as grant principals, account budgets), read [references/account-access.md](references/account-access.md).

Do not fetch public documentation for fields already covered by these references. Consult the
authoritative documentation only when a required field is absent from the reference or the
user explicitly asks for the latest documentation. Do not assign a Beta or preview status
unless the installed CLI help or current documentation explicitly does so.

## Usage table

Each row of `system.ai_gateway.usage` is one inference call (`invocation_id`). Several calls can share one `request_id`, such as the turns of an agent or a guardrail check, so rows with the same `request_id` are not duplicates. In SQL on this table or a copy of it, count requests with `COUNT(DISTINCT request_id)` and calls with `COUNT(*)`, and sum tokens over all rows. Never keep only one row per `request_id`.

## Unified trace table

A metastore admin sets up the unified trace table once, and it covers every service on the
metastore. It is not `system.ai_gateway.usage`, an inference table, or `system.serving.*`.
The admin chooses its location: the documentation shows
`<catalog>.<schema>.unity_gateway_otel_spans` only as an example. Resolve the table before
you write span queries:

- With the catalog and schema (the AI Gateway **Traces** page shows them, or ask the
  metastore admin), run `SHOW TABLES IN <catalog>.<schema> LIKE '*_otel_spans'`.
- Tracing that writes to Databricks-managed system telemetry has no catalog or schema. Its
  spans are a shared view in `system.telemetry_by_principal`: list the views with
  `USE CATALOG system; SHOW VIEWS IN telemetry_by_principal LIKE 'otel_*'`, and filter
  every query on `product = 'UNITY_GATEWAY'`.

Until you resolve it, write `<trace_table>`, and do not present any table name as the real
one. Each row is one span: filter on `time`, on `service_name` (the three-part service
name), and on `status.code = 'STATUS_CODE_ERROR'` for errors. Span status is not the HTTP
status; read the request details from the `attributes` VARIANT.

Spans are not guaranteed for requests that failed with 401, 403, 429, or 500, and delivery
is best-effort (a new table can take up to an hour). Missing spans for those errors do not
mean that tracing is broken: count them from `system.ai_gateway.usage` (`status_code`).

## Migration from Model Serving to Unity Gateway

When migrating from workspace-scoped Model Serving endpoints to Unity Catalog-scoped Unity Gateway services, read [references/model-serving-migration.md](references/model-serving-migration.md).

## Authoritative Documentation

- [Unity Gateway overview](https://docs.databricks.com/aws/en/ai-gateway/)
- [Unity Gateway release notes](https://docs.databricks.com/aws/en/release-notes/unity-gateway/)
- [Unity Gateway developer documentation](https://developers.databricks.com/docs/agents/ai-gateway)
- [Model service API reference](https://docs.databricks.com/api/ai-gateway/v1/model-service)
- [MCP service API reference](https://docs.databricks.com/api/ai-gateway/v1/mcp-service)
- [Model provider service API reference](https://docs.databricks.com/api/ai-gateway/v1/model-provider-service)
- [Query model services](https://docs.databricks.com/aws/en/ai-gateway/query-model-services)
- [Open Responses specification](https://www.openresponses.org/specification)
- [Open Responses provider behavior on Databricks](https://docs.databricks.com/aws/en/machine-learning/model-serving/query-open-responses-models)
- [Query model provider services](https://docs.databricks.com/aws/en/ai-gateway/query-model-provider-services)
- [Model service requirements and grants](https://docs.databricks.com/ai-gateway/model-services)
- [Model provider service governance](https://docs.databricks.com/aws/en/ai-gateway/govern-model-provider-services)
- [Routing and fallbacks](https://docs.databricks.com/aws/en/ai-gateway/configure-traffic-splitting)
- [Rate limits](https://docs.databricks.com/aws/en/ai-gateway/rate-limits)
- [Register an external MCP server](https://docs.databricks.com/aws/en/ai-gateway/register-mcp-service)
