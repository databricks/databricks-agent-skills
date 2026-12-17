# AppKit MCP Guide

**Pattern selection:** [AppKit Overview](overview.md). This guide covers the **`mcp()` plugin only**: serving an app's tools to MCP clients — Claude (custom connector), or Genie One through Unity Gateway. For an in-app AI agent that calls tools, use [`agents`](agents.md) instead.

> **Beta plugin, AppKit 0.114.0 or later.** Import from `@databricks/appkit/beta`, **not** the main barrel. APIs may shift between minor releases. `databricks apps init` does not scaffold it yet, and its auto-detected AppKit version can predate `mcp()` (it picked 0.84.0 in testing). After init, check `@databricks/appkit` in `package.json`: if it is older than 0.114.0, re-scaffold with `databricks apps init --version 0.114.0` (or later) instead of editing the version. Then add `mcp()` to your server entry yourself. Signatures here defer to `npx @databricks/appkit docs ./docs/plugins/mcp.md`; on an older AppKit that command fails with "Documentation file not found".

> **Governance.** `mcp()` serves tools on `/mcp` with stateless Streamable HTTP. Calls made directly to `/mcp` **skip Unity Gateway's governance** until blocking direct calls exists. Restrict access to the App accordingly: anyone with `CAN_USE` on the app, including every `--grant` principal of [`appkit mcp register`](#register-with-appkit-mcp-register), can make such calls.

## Architecture

```text
MCP client (Claude connector / basic-host / Genie One via Unity Gateway)
      │  POST /mcp  (Streamable HTTP, stateless)
      ▼
mcp() plugin ── runs tool() and toolkit tools as the caller (default)
      │            or the App (runAs: "app"); query tools as their file says
      ◀── structuredContent + text (+ MCP Apps view resource) ──
```

The plugin is **discovered from disk** — nothing is served by default. `mcp()` with no `tools` loads its server from `server/mcp/` (the way [`agents()`](agents.md) finds `server/agents/`); with no `server/mcp/` folder and no `mcp({ tools })`, `/mcp` is not mounted and a warning is logged. An existing `server/mcp/` always needs a server `name` (in `mcp.md` or `mcp({ name })`): without one, startup fails with "MCP server has no name", even when the folder is empty. With a name but no tool files and no `tools:` or `queries:`, it mounts `/mcp` with **no tools and no warning**. The folder is read from the working directory, so start the app from its root.

**`server/server.ts`** — register `mcp()` next to every plugin whose tools it serves (preserve existing plugins). A `plugin:<name>` entry in `mcp.md` or `plugins.<name>` in code needs that plugin registered; `queries` needs `analytics()`:

```ts
import {
  analytics,
  createApp,
  files,
  genie,
  lakebase,
  server,
} from "@databricks/appkit";
import { mcp } from "@databricks/appkit/beta";

await createApp({
  plugins: [
    server(),
    analytics(),
    files({ volumes: { uploads: {} } }),
    lakebase(),
    genie({ spaces: { sales: "space-id" } }),
    mcp(),
  ],
});
```

## Discovery from `server/mcp/`

```text
server/mcp/
  mcp.md            # frontmatter + instructions
  tools/
    whoami.ts       # served as "whoami"
```

**`mcp.md`** (in `server/mcp/`) — YAML frontmatter selects what to serve; the markdown body becomes the `instructions` returned by `initialize` (an empty body sends none):

```md
---
name: sales
allowedOrigins: [https://portal.example.com]
tools:
  - plugin:genie                                 # read tools only
  - plugin:files: [uploads.read, uploads.upload] # named tools, writes allowed
  - plugin:lakebase: { prefix: db., runAs: app }
queries: [top_customers, my_orders]
---

Answer questions about sales. Use `query.top_customers` for rankings.
```

| Frontmatter | Description |
|---|---|
| `name` | Server name in `serverInfo`. Required here or in `mcp({ name })`. |
| `description` | Server description in `serverInfo`. Defaults to the app's name (`DATABRICKS_APP_NAME`). |
| `allowedOrigins` | Cross-origin browser origins to accept and answer CORS for (see [CORS](#allowedorigins-and-cors)). |
| `tools` | Plugin toolkits, in the agents syntax: `plugin:<name>`, `plugin:<name>: [tool, ...]` (sugar for `only`), or `plugin:<name>: { only, except, prefix, rename, runAs }`. Only `plugin:` entries are allowed. |
| `queries` | Named analytics queries to serve (`plugins.analytics.queries({ only })`). Requires the analytics plugin. |

**`server/mcp/tools/*.ts`** — each file default-exports a `tool()` and is served under its file name (the file name is the tool name; a `name` inside `tool()` is ignored). A file is served because it exists; plugin tools and queries are served only when `mcp.md` lists them:

```ts
// server/mcp/tools/whoami.ts
import { tool } from "@databricks/appkit";
import { z } from "zod";

export default tool({
  description: "Returns the Databricks user the caller is signed in as.",
  schema: z.object({}),
  annotations: { effect: "read" },
  scopes: ["iam.current-user:read"],
  execute: (_args, ctx) => ctx.client.currentUser.me({}),
});
```

`execute(args, ctx)` gets `ctx.client`, the `WorkspaceClient` of the identity the tool runs as (the caller by default, the App with `runAs: "app"`). Use it for Databricks calls instead of `getCallerContext()`.

**SQL in a tool.** Served `queries` need no code but get no view (see [Views](#views-mcp-apps)). For a SQL-backed tool with a view, run the statement on `ctx.client` against the app's warehouse. A user-run tool needs `scopes: ["sql"]`:

```ts
import { getWarehouseId } from "@databricks/appkit";

// inside execute({ limit }, ctx):
const res = await ctx.client.statementExecution.executeStatement({
  statement:
    "SELECT CAST(pickup_zip AS STRING) AS zip, COUNT(*) AS trips FROM samples.nyctaxi.trips " +
    "WHERE pickup_zip IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT :limit",
  warehouseId: await getWarehouseId(),
  parameters: [{ name: "limit", value: String(limit ?? 10), type: "INT" }],
  format: "JSON_ARRAY",
  disposition: "INLINE",
  waitTimeout: "30s",
});
// Rows are res.result?.dataArray, every cell a string. If res.status?.state is still
// PENDING or RUNNING (a cold warehouse), poll statementExecution.getStatementResult.
```

**Build.** Compile the tool files for production: the `@databricks/appkit/tsdown` preset (`appkitServerConfig()`, which the 0.114.0 template's `tsdown.server.config.ts` already uses) adds the `.ts` files in `server/mcp/tools/` as entries, one by one, skipping symlinks and `.d.ts` files, as development discovery does. A custom tsdown command must list them the same way, not with a glob: a glob follows symlinks and would serve a symlinked tool only in production. Compiled `dist/mcp/tools` / `build/mcp/tools` wins over the `.ts` sources. `mcp.md` is always read from source. **Deploy `server/mcp/` with the build**: a compiled tool is served only while its `.ts` source in `server/mcp/tools/` exists as a regular file. Tool files load once — restart to pick up changes. `.d.ts` files and symlinks are not tools and are skipped; every other file in `tools/` is loaded as a tool, so keep tests elsewhere.

Startup fails on: a name served twice (including two tools renamed to the same name), a file that does not default-export a `tool()`, or an invalid field or toolkit option.

## Configure in code

Pass `tools(plugins)` to define the server in code — this turns discovery off (`server/mcp/` is not read; an `mcp.md` there is ignored with a warning, so there are no `instructions`). Without `tools`, `name`, `description` and `allowedOrigins` set in code override the matching `mcp.md` fields.

```ts
import { createApp, genie, server, tool } from "@databricks/appkit";
import { mcp } from "@databricks/appkit/beta";
import { z } from "zod";

await createApp({
  plugins: [
    server(),
    genie({ spaces: { sales: "space-id" } }),
    mcp({
      name: "sales",
      description: "Sales tools",
      allowedOrigins: ["https://portal.example.com"],
      tools(plugins) {
        return {
          ...plugins.genie.toolkit({ only: ["sales.sendMessage"] }),
          lookupCustomer: tool({
            description: "Look up a customer by ID",
            schema: z.object({ id: z.string() }),
            runAs: "user",
            scopes: ["sql"],
            annotations: { effect: "read" },
            execute: async ({ id }) => ({ id }),
          }),
        };
      },
    }),
  ],
});
```

The returned object is exactly the set served. Toolkit entries keep their names (e.g. `genie.sales.sendMessage`); developer tools use the object key. Toolkit options `only`, `except`, `prefix`, `rename` work as they do for agents. **Toolkit entries are read-only by default**: write / update / destructive tools, and tools without an `effect`, are omitted unless named explicitly in `only`. Each tool's schema must describe an object (`z.object(...)`, or a union of objects). The MCP server rejects arguments that fail the input schema before `execute` runs; arguments a tool rejects itself, such as a schema refinement the JSON Schema can't express, return an MCP `isError` result with the validation message, and the tool does not run.

Named analytics queries are served with `queries()`: `...plugins.analytics.queries({ only: ["top_customers"] })`. A query's identity comes from its file: `.sql` runs as the App, `.obo.sql` runs as the caller (`runAs` does not apply to it).

## Identity and scopes

- `runAs: "user"` (default) uses the caller's forwarded token; `runAs: "app"` executes as the App's service principal. Set it on `tool()` or `toolkit()` (or a `tools:` entry in `mcp.md`); the caller cannot choose it. Any other value fails startup. App-run tools are logged with a warning.
- `runAs` and `scopes` are honoured by `mcp()` **only** — agents sharing these tools keep their own identity.
- For user-run developer tools, supply `scopes: ["sql", ...]`. User-run toolkit scopes come from the plugin manifest and its configured resources. At startup AppKit logs each tool's identity and scopes and the union to declare in the App's `user_api_scopes` (and warns, in a Databricks App, if the App's effective scopes are missing any). Declare them in `databricks.yml` under `resources.apps.<key>.user_api_scopes` (e.g. `[sql]`) and redeploy. A user-run tool that makes no Databricks call needs no scopes.
- **Lakebase toolkit tools run as the App and add no user scopes** — the toolkit must say so: `plugins.lakebase.toolkit({ runAs: "app" })`. Without `runAs`, startup fails; explicit `runAs: "user"` is refused.

## `tool()` options

```ts
// server/mcp/tools/top_zones.ts
import { tool } from "@databricks/appkit/beta";
import { z } from "zod";

export default tool({
  description: "Ranks pickup zones by trip count.",
  schema: z.object({
    // Optional, not .default(): a defaulted field is published as required.
    limit: z.number().int().min(1).max(25).optional(),
  }),
  output: z.object({
    zones: z.array(z.object({ zone: z.string(), trips: z.number() })),
  }),
  text: (result) =>
    result.zones.map((zone) => `${zone.zone}: ${zone.trips} trips`).join("\n"),
  view: "zones",
  annotations: { effect: "read" },
  execute: ({ limit }) => ({
    zones: [
      { zone: "Midtown", trips: 1520 },
      { zone: "JFK Airport", trips: 980 },
    ].slice(0, limit ?? 10),
  }),
});
```

`tool` is the same function from `@databricks/appkit` and `@databricks/appkit/beta`. Of the fields below, all but `annotations` are honoured by `mcp()` only; `annotations` also drive the agents plugin's approval gate.

| Field | Description |
|---|---|
| `output` | A `z.object` published as the tool's `outputSchema`; `execute` and `text` are typed with it. A matching result is sent as `structuredContent`. `mcp()` checks every result strictly (`z.object` publishes `additionalProperties: false`); a mismatch returns `isError`, and so does a string result. For a text-only tool, leave out `output` and `view` and return a string. |
| `text` | Text content for a result; defaults to the result's JSON. The model and text-only hosts read this — a text-only host must be able to finish the task from the text alone. |
| `view` | Name of the MCP Apps view that renders the result (see [Views](#views-mcp-apps)). |
| `visibility` | `"app"` asks MCP Apps hosts to hide the tool from the model so views can call it via `callTool`. **A hint, not access control** — hosts without MCP Apps ignore it and any client can call it; check identity and arguments in `execute`. |
| `runAs` | `"user"` (default) or `"app"` — see [Identity and scopes](#identity-and-scopes). |
| `scopes` | Required user API scopes for user-run developer tools. |
| `annotations` | `{ effect }` maps to MCP hints: |

| AppKit effect | `readOnlyHint` | `destructiveHint` |
|---|---|---|
| `read` | `true` | omitted |
| `write` / `update` | `false` | `false` |
| `destructive` | `false` | `true` |

**A hint, not a confirmation step.** `readOnlyHint: false` lets a host ask the user before running the tool; whether it asks is the host's choice, and a direct `/mcp` call never asks. Don't promise approval in the tool's `description`. When the user wants confirmation before a write, also say so in the `mcp.md` body, which the model reads.

Legacy `readOnly` / `destructive` flags map to the corresponding hints; `idempotent` maps to `idempotentHint`. The more cautious reading always wins: a legacy `destructive: true`, or `readOnly: false` on a `read` tool, gives `readOnlyHint: false` and `destructiveHint: true`, and a legacy `readOnly: true` never softens a `destructive` effect.

## Query tools

Query tools (`query.<name>`) get an `outputSchema` of `{ rows, rowCount, truncated?, note? }`, with row columns typed from the query's result columns (cells typed loosely — any cell may be `null`, numbers may arrive as strings). Columns come from `config/queries/metadata.generated.json`, written by the same type generation that writes `shared/appkit-types/analytics.d.ts` — commit it with the generated types. Without it, query tools have no `outputSchema`, so their results aren't checked, and a warning is logged. Regenerate after changing a query: stale metadata (the bundle's SQL fingerprint no longer matches the query file) gives that tool no `outputSchema` and a warning.

## Views (MCP Apps)

A view is a React component in `client/mcp/views/` that renders a tool's result in a sandboxed frame on MCP Apps hosts; hosts without MCP Apps use the `text` content. The file name is the view name (letters, digits, `-`, `_`); several tools may name the same view with `view: "<name>"`. Only your own `tool()`s get views — query and plugin toolkit tools do not. Startup fails if a tool names a view that has neither `client/mcp/views/<name>.tsx` nor a built `dist/mcp/views/<name>.html`.

```tsx
// client/mcp/views/zones.tsx
import { BarChart, DataTable } from "@databricks/appkit-ui/react";
import { useToolResult } from "@databricks/appkit-ui/react/beta/mcp";
import { useState } from "react";

interface Zones {
  zones: { zone: string; trips: number }[];
}

export default function ZonesView() {
  const { structuredContent, isError, callTool } = useToolResult<Zones>();
  const [top5, setTop5] = useState<Zones>();

  async function showTop5() {
    // The result of the view's own call comes back here, not through the hook.
    const result = await callTool("top_zones", { limit: 5 });
    if (!result.isError) setTop5(result.structuredContent as Zones | undefined);
  }

  if (isError) return <p role="alert">The tool failed.</p>;
  const zones = (top5 ?? structuredContent)?.zones ?? [];
  return (
    <div className="flex flex-col gap-3 p-2">
      <button type="button" onClick={() => void showTop5()}>Top 5</button>
      <BarChart data={zones} xKey="zone" yKey="trips" height={260} />
      <DataTable data={zones} ariaLabel="Pickup zones" />
    </div>
  );
}
```

The build mounts each view inside `McpViewProvider` (from `@databricks/appkit-ui/react/beta/mcp`), which connects to the host, applies host styles, sizes the frame, and sets `dark`/`light` on `<html>`. `useToolResult<T>()` reads it:

| Field | Description |
|---|---|
| `structuredContent` | The tool result's `structuredContent`, typed as `T`; `undefined` until the result arrives. |
| `args` | The arguments the host called the tool with. |
| `callTool(name, args)` | Calls a tool on the same server; that result does not update `structuredContent`. |
| `theme` | `"light"` or `"dark"`, when the host reports one. |
| `isError` | Whether the tool result is an error. |

A view has **no network** — it cannot fetch from the App. Pass rows to appkit-ui charts and `DataTable` with `data`, not `queryKey`, and get more data with `callTool`. Hosts download the whole view before rendering, so the build warns when a view's HTML is over 1 MB (appkit-ui charts bundle ECharts).

### Build views

Add `appKitMcpViewsPlugin()` once to `client/vite.config.ts`:

```ts
import { appKitMcpViewsPlugin } from "@databricks/appkit/beta";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [appKitMcpViewsPlugin(), react()],
});
```

The client build then compiles each view, with the app's own Vite config, into one self-contained `dist/mcp/views/<name>.html` at the app root. The dev server uses the same config and rebuilds on change; a view file added while it runs needs a restart. `mcp()` serves each view as the resource `ui://<server name>/<view>.html` and lists that URI in the tool's `_meta.ui.resourceUri`; the HTML is read on every request, so a rebuilt view is served without a restart.

### Reuse a view's UI inside the app

A view depends on `useToolResult`, which needs the MCP host (`McpViewProvider`), so don't render the view component in the app. Move the rendering into a plain component that takes the data as props; the view and an app page both render it:

```tsx
// client/src/components/ZonesChart.tsx — no host, no hooks
import { BarChart, DataTable } from "@databricks/appkit-ui/react";

export interface Zone {
  zone: string;
  trips: number;
}

export function ZonesChart({ zones }: { zones: Zone[] }) {
  return (
    <div className="flex flex-col gap-3 p-2">
      <BarChart data={zones} xKey="zone" yKey="trips" height={260} />
      <DataTable data={zones} ariaLabel="Pickup zones" />
    </div>
  );
}
```

```tsx
// client/mcp/views/zones.tsx — data from the tool result
import { useToolResult } from "@databricks/appkit-ui/react/beta/mcp";
import { ZonesChart, type Zone } from "../../src/components/ZonesChart";

export default function ZonesView() {
  const { structuredContent, isError } = useToolResult<{ zones: Zone[] }>();
  if (isError) return <p role="alert">The tool failed.</p>;
  return <ZonesChart zones={structuredContent?.zones ?? []} />;
}
```

In the app, render `<ZonesChart zones={rows} />` with rows from the app's own data (e.g. an analytics query). The view build uses the app's Vite config, so the shared import resolves in both. Keep the shared component free of `queryKey` and fetches: inside a view it has no network.

## `allowedOrigins` and CORS

- `allowedOrigins` in `mcp.md` (or `mcp()`) lists the cross-origin **browser** origins to accept and answer CORS for — e.g. a browser host such as basic-host.
- Requests without an `Origin` are accepted, as are valid same-origin hosts. Other, malformed, or `null` origins return **403**.
- A listed cross-origin request gets `Access-Control-Allow-Origin` set to that origin, and its `OPTIONS` preflight is answered (204, `POST` only), including on JSON-RPC errors raised before MCP runs. The preflight allows `content-type`, `accept`, `authorization`, `mcp-protocol-version`, `mcp-session-id`, `mcp-method`, `mcp-name` and `last-event-id` — **never the `x-forwarded-*` identity headers**. Credentials are never allowed; cookies don't work cross-origin, so a browser client sends its token in a header.
- POST supports MCP; GET and DELETE return 405.
- A POST must send `Accept: application/json, text/event-stream` (otherwise **406**, JSON-RPC `-32000`, "Not Acceptable") and `Content-Type: application/json`. `databricks api post` can't set `Accept`, so test with `curl` (see [Test it](#test-it)).
- Keep local development origins (e.g. `http://localhost:8080`) out of production.

## Register with `appkit mcp register`

Genie One (and other Unity Gateway clients) reach the app through a Unity Catalog MCP Service. Register the app's `/mcp` endpoint as one. The command creates a shared catalog object: **ask the user first**, and show the service name.

Register **without `--grant`** unless the user decides to share (below). Then nobody is given new access, and nobody gets the direct path around Unity Gateway:

```bash
npx @databricks/appkit mcp register main.default.my_app --app my-app --profile my-profile
```

- `<catalog.schema.name>`: the MCP Service to create, or update if it already exists.
- `--app <name>`: app to register; defaults to the `name` of the single app in `databricks.yml`. Bundle variables (e.g. `name: ${var.app_name}`) aren't resolved, and an app entry without a `name` or several apps fail: then pass `--app <name>`.
- `--profile`: Databricks CLI profile, passed to every call. Always pass the profile the user chose: without it, the CLI's default profile decides the workspace.

The command prints the Unity Gateway URL to give MCP clients (`<workspace host>/ai-gateway/mcp-services/<catalog.schema.name>`). It shells out to the Databricks CLI for auth (`databricks` must be on `PATH`; run it from the folder with `databricks.yml` when you omit `--app`). It is a **stopgap** — once Asset Bundles can declare an App-backed MCP Service, declare it in `databricks.yml` instead.

**Each user signs in to the service once.** Until they do, every call to the Unity Gateway URL returns HTTP 401 with JSON-RPC `-32006` ("You're not signed in to the MCP service"), and the message carries the link: `<workspace host>/mcp-service-login?name=<catalog.schema.name>&o=<workspace id>`. The command doesn't print it. Give the user that link: it is a browser sign-in, which you can't do for them. Calls to the app's own `/mcp` don't need it.

**Re-registering an existing service repoints it at this app.** Its source changes to the app (a connection-backed service's `source_connection` is replaced); every other field, such as tool selectors, rate limits and `service_policies`, is kept. Its existing `EXECUTE` grants stay too: everyone who could call the old service can call this app through it, given `CAN_USE` on the app. When the name may already exist, tell the user that an existing service of that name is repointed and keeps its audience, and get their OK before running it. If the service changes between the command reading and updating it, the update fails: run it again.

Requirements:

- `CAN_MANAGE` on the app (create and update).
- A new service: ownership of the schema, or `CREATE_SERVICE` and `USE_SCHEMA` on it, plus `USE_CATALOG` on the catalog.
- An existing service (re-register or unregister): ownership of the service or `MANAGE` on it, plus `USE_CATALOG` and `USE_SCHEMA` on its catalog and schema.
- `--grant`: ownership of the service or `MANAGE` on it, and `CAN_MANAGE` on the app.
- The workspace flag `databricks.unitycatalog.aigov.enableMcpAppSource` on; otherwise the command fails saying the workspace does not support App sources.

### Share the service with `--grant` (the user's decision)

**Unity Gateway can't govern grantees yet.** Callers need `CAN_USE` on the app today, and `CAN_USE` also lets them call the app's `/mcp` directly. Those direct calls skip Unity Gateway's governance, such as the service's `service_policies` and rate limits. Nothing in AppKit blocks them until blocking direct calls exists. So:

- Never add `--grant` on your own. Explain this to the user first; grant only the principals they then name, as people they trust to call the app's tools directly.
- If the Gateway's policies or rate limits must hold for every caller, grant no one until direct calls are blocked.

```bash
npx @databricks/appkit mcp register main.default.my_app --app my-app \
  --grant data-team --grant someone@example.com --profile my-profile
```

`--grant <principal>` (repeatable) grants `EXECUTE` on the service and `CAN_USE` on the app. `@` = user, UUID = service principal (application ID), anything else = group. It writes a **direct** `CAN_USE` on the app for the principal, unless that principal's own entry on the app already holds a level. Access through a group doesn't count: a user who could reach the app only through a group gets a direct `CAN_USE`, which stays after they leave that group, and after unregister. Remove it from the app's permissions when it should go. The check is also not atomic: a level someone gives the same principal at that moment can still be overwritten by `CAN_USE`.

Nothing is rolled back. The command creates or updates the service first, then gives each principal in turn `EXECUTE` and then `CAN_USE`. If a step fails, the service and the grants made so far stay, and later principals get none. Tell the user what the output says was done; after fixing the cause, run the same command again (grants already made are kept).

Callers also need `USE CATALOG` and `USE SCHEMA` on the service's parent catalog and schema, which `--grant` does not give.

### Unregister

Unregister deletes the service (ask the user first). It deletes the named service whatever it serves now: it doesn't check that the service still points at this app, and someone may have re-registered the name to another app since. Confirm with the user that it still serves this app. Pass the same `--profile` you registered with: without it, the default profile's workspace is used, and a service of the same name there is deleted.

```bash
npx @databricks/appkit mcp unregister main.default.my_app --profile my-profile
```

The app keeps running, and the `CAN_USE` that `--grant` gave on the app stays.

## Test it

### curl (deployed app and Unity Gateway)

```bash
TOKEN=$(databricks auth token --profile <profile> -o json | jq -r .access_token)  # never print it
curl -sS -X POST "https://<app host>/mcp" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Send the same request to the Unity Gateway URL to test the governed path, after the sign-in above. To call a production build locally, start it with `FLASK_RUN_HOST=127.0.0.1` (it listens on `0.0.0.0` by default, as the dev server does), also set `DATABRICKS_HOST` (the Apps runtime sets it), and send `x-forwarded-access-token` and `x-forwarded-user` for user-run tools.

### basic-host (local views)

The MCP Apps repository's
[basic-host](https://github.com/modelcontextprotocol/ext-apps/tree/main/examples/basic-host)
renders views locally. This guide covers only the app's side. basic-host is third-party code: installing it runs its dependencies' install scripts, and the dev server it talks to runs tools with the developer's Databricks credentials. **Don't clone, install or start it yourself**: give the user these steps, and let them decide.

1. **Run the app's dev server bound to localhost, and only while you test.** It listens on `0.0.0.0` by default, and when dev OBO is off (`APPKIT_DEV_OBO=false`) or not configured, it doesn't refuse tokenless requests from other machines. Those requests run tools with your credentials. Start it with `FLASK_RUN_HOST=127.0.0.1`. That doesn't stop a web page in your own browser from reaching `localhost` (for example through DNS rebinding), so stop the server when you're done. It serves `/mcp` on the app port (`DATABRICKS_APP_PORT`, default `8000`).
2. **Expect user-run tools to run as the App.** basic-host calls `/mcp` from the browser, and the CORS preflight never allows the `x-forwarded-*` identity headers, so it can't send them. User-run tools fall back to the App's identity with a warning (your own credentials in local development). To test a tool as a user, call `/mcp` from outside a browser instead (e.g. `curl` or a server-side MCP client) with `x-forwarded-access-token` and `x-forwarded-user`, as the Databricks Apps proxy does.
3. **The user sets up basic-host.** They clone [ext-apps](https://github.com/modelcontextprotocol/ext-apps) at a release tag they have reviewed (`git checkout <tag>`), not `main`. They install from its committed lockfile with `npm ci`, only through their organization's package proxy or mirror, never straight from the public npm registry. basic-host's `npm start` runs `bun --watch serve.ts`, so it needs Bun installed. Then, in `examples/basic-host`:

   ```bash
   SERVERS='["http://localhost:8000/mcp"]' npm start
   ```

4. Open `http://localhost:8080`, pick a tool, call it.

basic-host calls `/mcp` from the browser, so pass `allowedOrigins: ["http://localhost:8080"]` to `mcp()` in development — and keep that origin out of production.

### Claude

Claude cannot reach `localhost`. Test with a deployed App, or expose the local App only through a tunnel protected by authentication (e.g. Cloudflare Access).

> **Warning.** Never use an open, unauthenticated public tunnel: it exposes the dev MCP server, whose tools run with the developer's Databricks credentials, to anyone who has the URL. Even a protected tunnel exposes **every** route of the local App: tunnel only an app serving the tools you are testing, and keep it up only while you test.

For a deployed App, add `https://<app host>/mcp` as a custom connector. Never set up a tunnel on your own: ask the user, and name what it exposes. Add `https://<tunnel host>/mcp` as a custom connector, and stop the tunnel when done.

### Genie One

1. Deploy the App.
2. Register it as a Unity Catalog MCP Service with `appkit mcp register` (above).
3. Sign in to the service once in a browser: `<workspace host>/mcp-service-login?name=<catalog.schema.name>&o=<workspace id>` (see [Register](#register-with-appkit-mcp-register)).
4. In Genie One: **+** → **Connectors** → **Browse connectors**, add the service.

Limits: Genie One shows views only where MCP Apps rendering is enabled (preview, off by default — otherwise it uses the text); the view appears in the final answer, not thinking steps; views can call tools but cannot send chat messages; a connector tool may not run until you ask for it explicitly ("use top_pickup_zones").

## Troubleshooting

| Error | Cause | Solution |
|-------|-------|---------|
| `/mcp` not mounted, warning at startup | No `server/mcp/` folder and no `mcp({ tools })` | Add one — nothing is served by default |
| Startup: `MCP server has no name` | `server/mcp/` exists (even empty) but neither `mcp.md` nor `mcp({ name })` sets `name` | Set `name` in `mcp.md` frontmatter or `mcp({ name })` |
| `/mcp` serves no tools, no warning | `server/mcp/` has a `name` but no tool files, and `mcp.md` lists no `tools:` or `queries:` | Add `server/mcp/tools/*.ts` or list toolkits/queries |
| `mcp` not exported from `@databricks/appkit/beta`; `docs ./docs/plugins/mcp.md` not found | AppKit older than 0.114.0 | Re-scaffold with `databricks apps init --version 0.114.0` |
| HTTP 406, JSON-RPC `-32000` "Not Acceptable" | The request lacks `Accept: application/json, text/event-stream` | Send both types; `databricks api post` can't, use `curl` |
| Gateway: HTTP 401, JSON-RPC `-32006` "not signed in" | The caller hasn't signed in to this MCP service | Open the `/mcp-service-login` link from the message in a browser, once per user and service |
| `isError`: `requires a user token. Declare user_api_scopes` | No forwarded user token, or the App lacks the scopes | Add the logged scopes to `user_api_scopes` in `databricks.yml` and redeploy; locally, send `x-forwarded-access-token` and `x-forwarded-user` (a production build needs both; the dev server accepts the token alone) |
| Startup fails on a tool's `view` | Tool names a view with neither `client/mcp/views/<name>.tsx` nor a built `.html` | Add the view file, or fix the `view` name |
| `view not built: run the client build` | View source exists but `dist/mcp/views/<name>.html` missing | Run the client build (`appKitMcpViewsPlugin`) |
| Startup: name served twice / not a `tool()` | Duplicate tool name or bad default export | Rename one tool; ensure each file default-exports `tool()` |
| `isError`: output does not match its output schema | Result has keys `output` doesn't declare (strict check) | Fix `execute`'s result or widen `output` |
| `isError` with a validation message, tool never ran | Arguments failed a check the tool runs itself, such as a schema refinement | Fix the caller's arguments |
| `403` from `/mcp` in a browser host | Origin not in `allowedOrigins` | Add the host's origin; never ship localhost origins to prod |
| Genie One shows text, not the view | MCP Apps rendering is a preview, off by default | Expected; make `text` enough to finish the task |
| Register fails: workspace does not support App sources | `enableMcpAppSource` flag off | Ask the workspace admin to enable it |
| User-run tool runs as the App in local development | No forwarded identity headers (a browser host such as basic-host can't send them) | Call `/mcp` with `curl` or a server-side client that sends `x-forwarded-access-token` / `x-forwarded-user`, as the Apps proxy does |
| Tool always runs as the App | `runAs: "app"` on the tool, its toolkit, or its `tools:` entry; request headers can't override it | If it must act as the caller, set `runAs: "user"` (the default) there. Lakebase toolkit tools can only run as the App |

## Full API

Signatures, the complete frontmatter schema, HTTP error codes, and query-tool typing live in the source-of-truth doc:

```bash
npx @databricks/appkit docs ./docs/plugins/mcp.md
```
