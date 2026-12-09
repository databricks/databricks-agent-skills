# Check workspace feature previews

Before creating sample tables or workflow assets or deploying, confirm the
selected workspace and authenticated profile with the user. Check the three
previews below in that workspace. They are requirements for this workflow,
including when the source is an existing volume; they are not requirements for
all SQL AI Functions or Jobs.

| Preview | Setting name |
| --- | --- |
| Lakeflow AI Function Task | `ai_function_task` |
| File type | `file_type` |
| Deployment history | `deployment_history` |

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
`false` means it is disabled. Continue this workflow only when all three are
verified enabled.

- **Disabled:** Name the previews whose effective values are false. Explain that
  a workspace admin can enable them in Previews, then recheck all three before
  proceeding. Never enable or change a workspace setting on the user's behalf.
- **Unknown:** An unsupported CLI command, failed request (including 403, 404,
  or network errors), missing field, or non-boolean value does not establish
  that a preview is disabled. Explain which checks could not be verified and
  address the access, CLI, or connectivity issue. If a setting is missing or
  may have graduated, consult current public settings metadata or documentation
  rather than assuming it is disabled. Do not use an unverified capability.

If a required preview is disabled or cannot be verified, stop before creating
workflow files or assets. Skip the optional-preview read below. In the blocker
message, status summary, and next steps, discuss only the three required
previews and supported alternatives. Do not mention the optional preview,
Document Intelligence, Genie Code, or workflow-page links, including saying
that they were not checked or are not required, unless the user explicitly
asks about them. The user may continue planning. Offer a standard job using AI
Functions as an alternative, for example:

> This document-processing workflow requires the following workspace previews:
> <missing preview names>. A workspace admin can enable them in Previews. Or I
> can help build a standard job using AI Functions instead.

Only list previews actually known to be disabled in that message, and only the
three required previews can appear there; the optional preview below never
belongs in it. For unknown checks, say they could not be verified instead. In
user-facing explanations, describe preview names and supported capabilities,
not internal skill names, package routing, or reference files. Ask before
switching approaches; do not silently downgrade or create a partial workflow.
If the user agrees to the alternative, hand off to the maintained
`databricks-ai-functions` and `databricks-jobs` skills. Choose supported APIs
and compute that do not require the unavailable previews; do not assume those
skills bypass preview gates.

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

Read it with the same confirmed workspace and profile as the required
previews, and apply the same response rules: only `effective_boolean_val.value`
being exactly `true` counts as enabled.

- **Enabled:** Once the workflow is published to its workspace folder and the
  folder's workspace object ID is recorded and verified, offer the handoff to
  the workflow page and Genie Code (see
  [Deploy the workflow](deploy-and-open.md)). State only what the handoff
  actually provides; do not promise every Document Intelligence or Genie Code
  capability. Do not create publish assets or open anything in the UI just
  because the preview is enabled — a plan-only or local-authoring session has
  nothing to hand off.
- **Disabled:** Suppress the UI handoff and continue the workflow normally.
  Sample tables, local and workspace files, the Job and its runs, output
  tables, and CLI evaluation remain fully available. Do not treat it as a
  missing requirement, ask an admin to enable it, or include it in the
  disabled-preview message above.
- **Unknown:** A failed or unsupported read (including 403, 404, timeouts,
  network errors, an unsupported CLI command, a missing field, or a
  non-boolean value) suppresses the UI handoff only. Continue the core
  workflow unchanged and do not mention the handoff in user-facing output. If
  the user explicitly asks about UI availability, answer truthfully that it
  could not be confirmed for this workspace.

Never set or change the `lakeflow_extract` setting on the user's behalf, just
like the required previews.
