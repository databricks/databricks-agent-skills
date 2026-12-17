# Check workspace feature previews

Before creating sample tables or workflow assets or deploying, confirm the
selected workspace and authenticated profile with the user. Check the three
previews below in that workspace. None of them blocks the workflow: each changes
what it can use. They matter for this workflow, including when the source is an
existing volume, not for all SQL AI Functions or Jobs.

| Preview | Setting name | Effect |
| --- | --- | --- |
| Lakeflow AI Function Task | `ai_function_task` | Allows native AI Function tasks; otherwise use the notebook-task route |
| File type | `file_type` | Allows `FILE` table columns as input |
| Deployment history | `deployment_history` | Allows recorded deployments; also needed for workflow-page rendering |

Use the current Databricks CLI and check its help for the command's availability.
Environment variables such as `DATABRICKS_HOST` and `DATABRICKS_TOKEN` can
override profile configuration. Confirm the effective target and authentication
without printing credential values; do not silently switch workspaces. Use the
same confirmed workspace and profile for every preview read and later
operations.

```bash
databricks workspace-settings-v2 get-public-workspace-setting ai_function_task --profile <workspace-profile> --output json
databricks workspace-settings-v2 get-public-workspace-setting file_type --profile <workspace-profile> --output json
databricks workspace-settings-v2 get-public-workspace-setting deployment_history --profile <workspace-profile> --output json
```

For each successful response, inspect `effective_boolean_val.value`, not
`boolean_val`. Only a JSON boolean `true` verifies that preview is enabled;
`false` means it is disabled. Never enable or change a workspace setting on the
user's behalf.

An unsupported CLI command, failed request (including 403, 404, or network
errors), missing field, or non-boolean value does not establish that a preview
is disabled. Report which checks could not be verified and address the access,
CLI, or connectivity issue. If a setting is missing or may have graduated,
consult current public settings metadata or documentation rather than assuming
it is disabled. Do not use an unverified capability.

## Adaptive: Lakeflow AI Function Task

Read it before choosing the processing route in
[Document processing](document-processing.md#choose-the-processing-route).

- **Enabled:** Native AI Function tasks are available. Use them when the
  schema is inline and fits the native limit; the notebook route still applies
  when the user wants the schema loaded from a file at run time.
- **Disabled or unknown:** Use the [notebook-task route](notebook-fallback.md).
  Do not stop, ask an admin to enable the preview, or create native
  `ai_function_task` tasks. Tell the user the route and what it lacks: no
  workflow-page handoff, and tasks they maintain as code. For an unknown check,
  say it could not be verified and what would verify it. Ask only when the user
  specifically wants native tasks, in which case a workspace admin can enable
  Lakeflow AI Function Task in Previews, then recheck.

The notebook route calls the generally available SQL functions, so it does not
depend on this preview. It still depends on the workspace's AI Functions
availability and the run identity's access, which are not preview-gated here.

## Adaptive: File type

Read it before choosing the input design.

- **Enabled:** A Delta table input may hold documents in a `FILE` column, as
  well as `BINARY`, text, or parsed content (see
  [Document processing](document-processing.md)).
- **Disabled or unknown:** Do not propose or create `FILE` columns. Use a
  volume directory (the starting bundle's input) or a table with a `BINARY`
  column for document content. If the user's existing source is a `FILE` column
  that cannot be read this way, tell them that input needs the File type
  preview, and offer a volume or `BINARY` copy as the starting point instead of
  guessing. Continue the workflow; do not ask an admin to enable the preview.
  Record the decision in SPEC.md.

## Adaptive: Deployment history

Read it before the first deploy of a workflow.

- **Enabled:** Keep `experimental.deployment_history: true` in the bundle from
  the first deploy, as in the starting bundle.
- **Disabled or unknown:** Delete the `experimental` block from the copied
  bundle before validating, and deploy normally. State that deployment metadata
  will not be recorded. The Lakeflow Extract workflow page needs it to render the
  workflow, so do not offer that page, and never claim the workflow will appear
  in the UI. Mention this UI consequence only when the optional preview below is
  verified enabled; otherwise there is no handoff to explain. If the user wants
  the page, a workspace admin can enable Deployment history before the first
  deploy. Enabling it for a workflow already deployed without history requires an
  agreed migration, as described in [Deploy the workflow](deploy-and-open.md).

## Optional preview: Document Intelligence and Genie Code handoff

One further preview controls only whether the workflow can be handed off to
the Document Intelligence workflow page and Genie Code after it is published.
It is not a requirement for this workflow: creating sample tables, authoring
local files, deploying, running, and evaluating quality all proceed without
it, and a disabled or unverifiable value never blocks any of them.

Regardless of this setting, provide clickable links to verified, existing Jobs,
runs, output tables in Catalog Explorer, and the workspace folder. These
standard links are not gated by `lakeflow_extract`. For local-only authoring,
return local file paths instead; never invent links to resources that do not
exist.

| Preview | Setting name |
| --- | --- |
| Lakeflow Extract | `lakeflow_extract` |

```bash
databricks workspace-settings-v2 get-public-workspace-setting lakeflow_extract --profile <workspace-profile> --output json
```

Read it with the same confirmed workspace and profile as the other
previews, and apply the same response rules: only `effective_boolean_val.value`
being exactly `true` counts as enabled. The handoff additionally needs the
native route (every task an `ai_function_task`; the page is not promised to
render notebook chains) and Deployment history verified enabled with the bundle
setting kept (see above), because the page cannot render a workflow deployed
without it. A workflow on the notebook route never gets the handoff, whatever
this preview says.

- **Enabled:** Once the native-route workflow is published to its workspace
  folder, was deployed with Deployment history (verified enabled and kept in the
  bundle),
  and the folder's workspace object ID is recorded and verified, offer the
  handoff to the workflow page and Genie Code (see
  [Deploy the workflow](deploy-and-open.md)). State only what the handoff
  actually provides; do not promise every Document Intelligence or Genie Code
  capability. Do not create publish assets or open anything in the UI just
  because the preview is enabled — a plan-only or local-authoring session has
  nothing to hand off.
- **Disabled:** Suppress the UI handoff and continue the workflow normally.
  Sample tables, local and workspace files, the Job and its runs, output
  tables, and CLI evaluation remain fully available. Do not treat it as a
  missing requirement or ask an admin to enable it.
- **Unknown:** A failed or unsupported read (including 403, 404, timeouts,
  network errors, an unsupported CLI command, a missing field, or a
  non-boolean value) suppresses the UI handoff only. Continue the core
  workflow unchanged and do not mention the handoff in user-facing output. If
  the user explicitly asks about UI availability, answer truthfully that it
  could not be confirmed for this workspace.

Never set or change the `lakeflow_extract` setting on the user's behalf, just
like the other previews.
