# Setup and projects

## Workspace and authentication

Use `databricks-core` if installed. For a standalone skill installation:

1. Reuse the workspace/profile explicitly selected by the user. If none is
   established, run `databricks auth profiles` and resolve the intended workspace.
2. If authentication is missing, use interactive OAuth:
   `databricks auth login --host <workspace-url> --profile <profile>`.
3. Verify identity with `databricks current-user me --profile <profile> -o json`.
   This checks identity, not Genie Migrate enablement or permissions on inputs.

Use `--profile <profile>` on every CLI call. Do not depend on an `export` in a
previous tool shell. Use the installed CLI's `--help` for argument syntax.

The workspace must have Genie Migrate enabled and grant the caller access to the
project, source files, output folder, and selected skills. Handle authentication
failures separately from permission denials. Do not change workspace previews or
permissions to work around a denial.

## CLI compatibility

Check `databricks version` and `databricks genie-migrate --help`. Use the native
commands when the group is labeled **Beta** and
`databricks genie-migrate convert-project-files --help` is available. The
Private Preview group in CLI 1.30.0 and earlier does not forward
`skill_selection` from `--json`. If the CLI lacks the Beta commands, upgrade
before submitting a conversion. If an upgrade is unavailable, report which
capability is missing. Do not treat an unknown-field warning as successful
application of that field. If a write may already have happened, reconcile it
before retrying.

## Request conventions

- Project names: `projects/<project-id>`; file names:
  `projects/<project-id>/files/<file-id>`. Preserve the complete returned names;
  file IDs are opaque and must not be interpreted as workspace object IDs.
- Project/file resource names and workspace paths/object IDs are different types.
- Create and update bodies are the Project itself, without a `project` wrapper.
  Pass resource names as native command arguments; omit them from request JSON
  when already supplied by the command.
- Enum strings use their full names, for example `SOURCE_DIALECT_T_SQL` and
  `TARGET_FRAMEWORK_SQL`.
- Write JSON requests to files and pass `--json @request.json`. Pass dynamic CLI
  values as separate arguments without a shell. This includes file and folder
  paths, object IDs, resource names, profile names, and request file paths. If
  the tool only accepts a shell command, use a shell quoting helper to encode
  each value as one literal argument. Do not substitute values into shell
  examples by hand or insert SQL or feedback into shell command strings.

## Confirm project setup

Agree on the setup with the user before creating folders, uploading sources,
creating a project, or submitting a conversion:

- **Source dialect:** this skill covers SQL source dialects. Present the SQL
  dialect choices and API values in [Dialect and target selection](#dialect-and-target-selection)
  and ask the user to confirm the dialect. Inspecting files can suggest a
  candidate, but inference alone does not confirm it.
- **Target:** the user must choose the output target, such as SQL or PySpark.
  Ask when it is missing; do not infer it from the source dialect, file extension,
  or an API example. Present the supported choices for their workspace.
- **Custom conversion skills:** ask up front whether the user wants to select
  specific skills, use automatic discovery, or run without custom skills. For a
  specific selection, ask which skill folders to use. Follow
  [Conversion skills](customer-skills.md#explicit-selection-versus-discovery)
  to apply the confirmed choice to every batch in scope.
- **Input and output locations:** identify the source files/folders, workspace
  upload location when needed, workspace destination folder, and local download
  folder when requested. Recommend concrete paths for unspecified locations and
  ask whether those paths are acceptable. Wait for approval before using them.
  Keep input and output folders separate. Local downloads are optional; if not
  already requested, offer them after conversion using
  [Files and results](files-and-results.md#offer-optional-local-downloads).
  A local download folder is not required to start conversion.
- **Project location:** default the folder containing the project itself to the
  authenticated user's workspace home, commonly
  `/Workspace/Users/<user-name>`. Resolve it using the authenticated identity and
  Workspace API, and include it in the setup summary. Use another project parent
  only when the user requests it. Source and output folders are separate
  locations; their paths do not change this project-parent default.

Summarize these choices together so the user can supply missing decisions
and approve recommendations in one response. Treat choices already explicitly
provided or confirmed for this request as settled. For conversion in an existing
project, read its configured dialect, target, and locations first and confirm any
choices not already established with the user. Resume previously authorized
work with its confirmed setup.

## Discover or create a project

Read an existing project before changing it:

```bash
databricks genie-migrate get "projects/<project-id>" --profile <profile> -o json
```

List projects with `databricks genie-migrate list --profile <profile> -o json`.
To scope to another folder, add `--filter 'folder = "folders/<folder-object-id>"'`.
No filter means the caller's home folder. `folders/-` is unsupported. The CLI
returns an array and follows pages.

For a new project, first complete [Confirm project setup](#confirm-project-setup).
Resolve the chosen project parent (the user's workspace home by default)
and the approved output folder with
`databricks workspace get-status "<workspace-path>" --profile <profile> -o json`.
Use the parent folder's returned ID for `folder`; you can omit `folder` when using
home. Use the separate output folder's path in `destination_location.workspace.path`
(or its numeric `object_id` in place of `path`). Create missing folders only at
approved locations with `databricks workspace mkdirs "<workspace-path>" --profile <profile>`.

Save the following as `create-project.json`, substituting the confirmed dialect
and user-selected target enum values:

```json
{
  "folder": "folders/<parent-folder-object-id>",
  "display_name": "user-migration",
  "project_config": {
    "source_dialect": "<confirmed-source-dialect-enum>",
    "target_framework": "<user-selected-target-enum>",
    "destination_location": {"workspace": {"path": "<output-folder-workspace-path>"}}
  }
}
```

```bash
databricks genie-migrate create --json @create-project.json --profile <profile> -o json
```

Keep the returned `name` and immediately give the user a clickable project
link using [UI links](#ui-links), before proceeding with uploads or conversion.
Do not recreate a project merely because its creation response was lost: inspect
the intended folder and reconcile candidates first.

## UI links

Use the selected workspace's HTTPS origin and workspace ID. Obtain these from
the selected connection/profile or the user's workspace URL (`o` query
parameter). The official Python SDK exposes the resolved workspace ID through
`WorkspaceClient(profile="<profile>").config.workspace_id`. Never infer a
workspace ID from a project or file ID. If it is unavailable, use the known
workspace-specific host without `?o=...`; do not guess or block conversion just
to obtain link metadata.

The project's **Copy URL** format is:

```text
https://<workspace-host>/editor/migrations/<project-id>?o=<workspace-id>
```

Extract `<project-id>` from the returned `Project.name`, `projects/<project-id>`,
and URL-encode it as a single path segment. Do not substitute the display name,
the full resource name, or a workspace folder/object ID. For example, a response
with `name: "projects/abc123"` in workspace `789` gives
`https://<workspace-host>/editor/migrations/abc123?o=789`.
Render it as `[Open migration project](<full-url>)`. Editor session parameters
are unnecessary.

Use the project link for user-facing API updates and results, including project
changes, conversion submission, progress, and cancellation. Keep operation names
for API tracking. Avoid repeating unchanged links every poll.

Optionally include a browse link to the workspace source or destination folder
when useful:

```text
https://<workspace-host>/browse/folders/<folder-object-id>?o=<workspace-id>
```

Use the folder's `object_id` returned by the Workspace API and URL-encode it as a
single path segment. Omit `?o=...` if the workspace ID is unavailable. If the
folder ID is unknown, omit the optional folder link. Limit UI links to the
project and these source/destination folders. After project deletion, omit its
link.

## Dialect and target selection

This skill covers SQL sources. Present these dialect choices with their full
API values when confirming the source:

- T-SQL: `SOURCE_DIALECT_T_SQL` [MSSQL and Azure Synapse supported]
- Snowflake: `SOURCE_DIALECT_SNOWFLAKE`
- Teradata: `SOURCE_DIALECT_TERADATA`
- Redshift: `SOURCE_DIALECT_REDSHIFT`
- BigQuery: `SOURCE_DIALECT_BIGQUERY`
- Oracle: `SOURCE_DIALECT_ORACLE`

SQL output uses `TARGET_FRAMEWORK_SQL`; PySpark uses `TARGET_FRAMEWORK_PYSPARK`.
The user chooses the output target separately from the source SQL dialect.
ETL source dialects and other targets in the schema are outside this skill's
scope. An enum value alone does not establish availability in the user's
preview. Confirm the enabled source/target combination before committing a large
upload. Use the current user-facing
[Genie Migrate documentation](https://docs.databricks.com/en/migration/agentic-code-converter)
and actual service responses; do not promise every enum combination works.

## Update and delete

Read the current project with `databricks genie-migrate get` before updating it.
Use a precise update mask and the flat project JSON body. Include the current
`display_name`, `project_config.source_dialect`, and
`project_config.target_framework` for any of these fields outside the mask so
the CLI sends valid values. Replace only the field you intend to update.
For example, to change the source dialect, save this as `project-update.json`:

```json
{
  "display_name": "<current-project-name>",
  "project_config": {
    "source_dialect": "SOURCE_DIALECT_SNOWFLAKE",
    "target_framework": "<current-target-framework-enum>"
  }
}
```

```bash
databricks genie-migrate update "projects/<project-id>" project_config.source_dialect --json @project-update.json --profile <profile> -o json
```

Source dialect and target are locked after conversion or analysis; inspect
`changes_locked`. The destination folder is create-only. Renaming uses
`display_name` where supported. Do not send output-only fields or broad `*`
masks when changing one setting. Read the project back after a write.

`databricks genie-migrate delete "projects/<project-id>" --profile <profile>`
soft-deletes the project. Deletion does not cancel an active run or guarantee
cleanup of source or output assets. Delete only when the user requests it and
preserve artifacts they still need. Use [Conversion operations](conversion-operations.md)
to stop active work.
