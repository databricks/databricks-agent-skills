# Model Serving: Calling Models from Apps

Use this guide when your app calls a model. For chat, streaming model calls and tool-using agents, use the [`agents()` plugin](agents.md). To call a foundation model by its Unity Catalog name (`system.ai.<model>`), use a Unity Catalog model service from server code, as described below. To call a custom model endpoint that returns one JSON response (`pyfunc`, `sklearn`), use a custom server route, as in [Custom model endpoints](#custom-model-endpoints). For analytics dashboards, use `config/queries/` instead. For persistent storage, use Lakebase.

## When to Use

| Pattern | Use Case | Data Source |
|---------|----------|-------------|
| Analytics | Read-only dashboards, charts, KPIs | SQL Warehouse |
| Lakebase | CRUD operations, persistent state, forms | PostgreSQL (Lakebase) |
| Agents | Chat, streaming model calls, tool-using agents | Streaming serving endpoint or Supervisor API |
| Model service | Server-side call to a foundation model by UC name | Unity Catalog model service |
| Custom model endpoint | Predictions, classification, embeddings from one JSON request | Custom model serving endpoint |
| Multiple | Dashboard with AI features or persistent state | Combine as needed |

For off-platform streaming (AI SDK v6 with Databricks AI Gateway), see the **`databricks-model-serving`** skill.

## Unity Catalog model services

Built-in pay-per-token `databricks-*` foundation-model endpoints are being retired in favor of **Unity Catalog model services**, addressed by UC full name (`catalog.schema.name`; foundation models are `system.ai.<model>`). After the workspace enables **Enforce Unity Gateway**, an app that calls a retired endpoint on `/serving-endpoints/<name>/invocations` gets **HTTP 403 PERMISSION_DENIED** from the model-serving proxy: `"Querying pay-per-token foundation model endpoint '<name>' is disabled for this workspace. Please use Unity Gateway."` (the console UI phrases it as `"...is no longer available. Use Unity Catalog model services."`). Custom, external-model, and MPS-backed serving endpoints keep using `/serving-endpoints/<name>/invocations`.

Two related 403s look similar:

- **Provisioned-throughput (PT) foundation-model endpoints** also reject direct queries under enforcement: `"Querying provisioned throughput foundation model endpoint '<name>' directly is disabled for this workspace. Please use Unity Gateway."` Create a model service that references the PT endpoint and declare that model service as the `uc_securable` below.
- `"Endpoint '<name>' is no longer available. Please use Unity Gateway."` is returned for AI Gateway v2 endpoints of every type, custom and external included. On its own it doesn't mean a built-in endpoint was retired; check which endpoint the app is calling.

Declare the model service as a `uc_securable` app resource (`securable_type: MODEL_SERVICE`, `permission: EXECUTE`). On deploy, the app's service principal is granted `EXECUTE` on the model service, plus `USE CATALOG` and `USE SCHEMA` on its parents when account users don't already hold them — this replaces the `serving_endpoint` resource's `CAN_QUERY`. Inject it with `valueFrom: <resource-name>`; the env var resolves to the service's full name.

```yaml
# databricks.yml — declare the model service as an app resource (permissions granted on deploy)
resources:
  apps:
    my_app:
      resources:
        - name: model
          uc_securable:
            securable_type: MODEL_SERVICE
            permission: EXECUTE
            securable_full_name: system.ai.claude-sonnet-4-5
```

```yaml
# app.yaml — inject the resource; the env var resolves to the service FQN
env:
  - name: MODEL_SERVICE
    valueFrom: model   # e.g. system.ai.claude-sonnet-4-5
```

Call the model service from server code, passing the injected full name as `model` on the `/ai-gateway/mlflow/v1` path with the app service principal's credentials. From Python:

```python
import os

import requests
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()  # app service principal credentials injected by the Apps runtime

response = requests.post(
    f"{w.config.host.rstrip('/')}/ai-gateway/mlflow/v1/chat/completions",
    headers={**w.config.authenticate(), "Content-Type": "application/json"},
    json={
        "model": os.environ["MODEL_SERVICE"],
        "messages": [{"role": "user", "content": "Summarize this support case."}],
        "max_tokens": 256,
    },
    timeout=60,
)
response.raise_for_status()
print(response.json()["choices"][0]["message"]["content"])
```

From a Node.js server route (TypeScript), mint an OAuth token for the app service principal from the injected `DATABRICKS_CLIENT_ID` / `DATABRICKS_CLIENT_SECRET`:

```typescript
function requireEnv(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`Missing required environment variable ${name}`);
  return value;
}

const rawHost = requireEnv('DATABRICKS_HOST').replace(/\/$/, '');
const host = `https://${rawHost.replace(/^https?:\/\//, '')}`; // HTTPS only: the token request carries the client secret
const clientId = requireEnv('DATABRICKS_CLIENT_ID');
const clientSecret = requireEnv('DATABRICKS_CLIENT_SECRET');

// One token is shared by all requests until a minute before it expires.
let cachedToken: { token: Promise<string>; expiresAt: number } | undefined;

function getAppToken(): Promise<string> {
  if (cachedToken && Date.now() < cachedToken.expiresAt) return cachedToken.token;
  const entry = { token: Promise.resolve(''), expiresAt: Infinity };
  entry.token = fetch(`${host}/oidc/v1/token`, {
    method: 'POST',
    headers: {
      Authorization: `Basic ${Buffer.from(`${clientId}:${clientSecret}`).toString('base64')}`,
      'Content-Type': 'application/x-www-form-urlencoded',
    },
    body: 'grant_type=client_credentials&scope=all-apis',
    signal: AbortSignal.timeout(10_000),
  }).then(async (res) => {
    if (!res.ok) throw new Error(`token request failed: ${res.status}`);
    const body = await res.json();
    entry.expiresAt = Date.now() + (body.expires_in - 60) * 1000;
    return body.access_token;
  });
  entry.token.catch(() => {
    if (cachedToken === entry) cachedToken = undefined;
  });
  cachedToken = entry;
  return entry.token;
}

// Skips a token another request has already replaced.
function dropAppToken(token: Promise<string>) {
  if (cachedToken?.token === token) cachedToken = undefined;
}

const modelService = requireEnv('MODEL_SERVICE');
const appToken = getAppToken();
const res = await fetch(`${host}/ai-gateway/mlflow/v1/chat/completions`, {
  method: 'POST',
  headers: { Authorization: `Bearer ${await appToken}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({
    model: modelService,
    messages: [{ role: 'user', content: 'Summarize this support case.' }],
    max_tokens: 256,
  }),
  // Plus the 10s token limit, stays under the Apps proxy's 60s limit.
  signal: AbortSignal.timeout(45_000),
});
if (!res.ok) {
  if (res.status === 401) dropAppToken(appToken);
  throw new Error(`model service call failed: ${res.status}`);
}
const data = await res.json();
console.log(data.choices[0].message.content);
```

To migrate a retired built-in endpoint, look up the matching model service with `databricks ai-gateway list-model-services --parent schemas/system.ai` (don't guess the name from the endpoint), point `securable_full_name` at it, and call that full name in place of the endpoint name. For other query APIs (Responses, native provider APIs), permissions outside Apps, and migrating non-app clients, use the **`databricks-unity-gateway`** skill.

> **Sovereign clouds:** On Azure Government, Azure China (Mooncake), and AWS GovCloud/DoD, the `system.ai.<model>` names are not available yet — keep using the legacy `databricks-<model>` endpoint names there.

## Custom model endpoints

A custom model endpoint (`pyfunc`, `sklearn`) answers one request with one JSON response, so call it from a custom route in `onPluginsReady` (see [Custom Endpoints Guide](custom-endpoints.md)). Declare the endpoint as a `serving_endpoint` app resource with `CAN_QUERY`:

```yaml
# databricks.yml
resources:
  apps:
    my_app:
      resources:
        - name: forecast-endpoint
          serving_endpoint:
            name: <ENDPOINT_NAME>
            permission: CAN_QUERY
```

```yaml
# app.yaml
env:
  - name: FORECAST_ENDPOINT
    valueFrom: forecast-endpoint
```

Post the model's input to `/serving-endpoints/<name>/invocations`, with `requireEnv`, `host`, `getAppToken()` and `dropAppToken()` from the TypeScript example above. The body follows the model's signature. This route sends `dataframe_records` (one object per row); for a model that takes `dataframe_split` or `inputs`, change the check on `req.body` and the upstream body key to match.

```typescript
const forecastEndpoint = requireEnv('FORECAST_ENDPOINT');

appkit.server.extend((app) => {
  app.post('/api/forecast', async (req, res) => {
    const rows = req.body?.rows;
    if (!Array.isArray(rows)) {
      res.status(400).json({ error: 'rows must be an array' });
      return;
    }
    try {
      const appToken = getAppToken();
      const response = await fetch(`${host}/serving-endpoints/${forecastEndpoint}/invocations`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${await appToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ dataframe_records: rows }),
        signal: AbortSignal.timeout(45_000),
      });
      if (!response.ok) {
        if (response.status === 401) dropAppToken(appToken);
        console.error('forecast endpoint failed', response.status, response.headers.get('x-request-id'));
        res.status(502).json({ error: 'forecast failed' });
        return;
      }
      res.json(await response.json()); // e.g. { "predictions": [...] }
    } catch (err) {
      // Express 4 doesn't catch rejections from async handlers.
      console.error('forecast request failed', err);
      res.status(502).json({ error: 'forecast failed' });
    }
  });
});
```

## Troubleshooting

| Error | Cause | Solution |
|-------|-------|---------|
| 502 / 504 Gateway Timeout | Inference exceeds the proxy timeout (60s without response headers on Spaces apps, 300s total) | Reduce the work per request (`max_tokens`). For long chat responses, stream through the [agents plugin](agents.md) — see [Platform Guide](../platform-guide.md) |
| `403` / `PERMISSION_DENIED` on a foundation model: `"...is disabled for this workspace. Please use Unity Gateway."` (console UI: `"...is no longer available. Use Unity Catalog model services."`) | The workspace enabled Enforce Unity Gateway, so a built-in `databricks-*` pay-per-token endpoint is retired, or a provisioned-throughput foundation-model endpoint can no longer be queried directly (`"...provisioned throughput ... directly is disabled..."`); the UC model service needs `EXECUTE` (+ `USE CATALOG`/`USE SCHEMA`), not `CAN_QUERY` | For an app, declare a `uc_securable` (`MODEL_SERVICE`, `EXECUTE`) resource and call the model-service full name — see *Unity Catalog model services* above. For a PT endpoint, first create a model service that references it. For non-app callers, use the **`databricks-unity-gateway`** skill. |
