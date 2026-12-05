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
same confirmed workspace and profile for all three reads and later operations.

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

If a prerequisite is disabled or cannot be verified, the user may continue
planning. Offer a standard job using AI Functions as an alternative, for example:

> This document-processing workflow requires the following workspace previews:
> <missing preview names>. A workspace admin can enable them in Previews. Or I
> can help build a standard job using AI Functions instead.

Only list previews actually known to be disabled in that message. For unknown
checks, say they could not be verified instead. In user-facing explanations,
describe preview names and supported capabilities, not internal skill names,
package routing, or reference files. Ask before switching approaches; do not
silently downgrade or create a partial workflow. If the user agrees to the
alternative, hand off to the maintained `databricks-ai-functions` and
`databricks-jobs` skills. Choose supported APIs and compute that do not require
the unavailable previews; do not assume those skills bypass preview gates.
