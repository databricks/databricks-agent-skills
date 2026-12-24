# Deploy the workflow

Use the current Databricks CLI and the user's selected workspace profile. Before
authoring or deploying, complete [Feature previews](feature_previews.md). Use
`databricks-core` for authentication and `databricks-dabs` for general bundle
commands. Keep every command on the same profile and target.

## Configure the workspace folder

The [starting bundle](../assets/workflow/databricks.yml) sets:

```yaml
experimental:
  deployment_history: true

workspace:
  file_path: ${var.workflow_workspace_path}
  sync_mode: overwrite
```

Set `workflow_workspace_path` to the dedicated folder selected for the workflow,
for example `/Workspace/Users/<user>/document_processing`. Keep workflow files
in that folder, rather than directly in a home, Shared, or Repos parent folder.
Use an ordinary workflow folder outside deployment-state directories.

`workspace.file_path` is where a local bundle deploy publishes its files. Keep
the manifest and bundle together there, and keep the bundle's deployment state
at its separate default root; do not set `workspace.root_path` to the workflow
folder. The template explicitly includes the workflow metadata and Markdown in
sync.

The `experimental.deployment_history` setting depends on the Deployment history
preview result from [Feature previews](feature_previews.md):

- **Verified enabled:** Keep it enabled before the first deploy and keep it
  enabled. It records deployment metadata for auditable deployments.
- **Disabled or unknown:** Delete the `experimental` block from the copied
  bundle and deploy without it. Say that deployment metadata is not recorded;
  follow [Feature previews](feature_previews.md) on when to mention the
  workflow page.

For an existing deployment, preserve its deployment-history configuration
whatever the current preview value. If it was created without history, or the
user later enables the preview, agree on a migration before creating a
replacement.

## Set workload variables

Copy the assets described in [Workflow folder](workflow-folder.md) to the local
workflow root. Adapt the bundle's name, manifest title, and requirements files.
Set these variables from the user's confirmed choices. The notebook route has no
`extraction_schema` variable (its schema is the file `src/extraction_schema.json`)
and adds `parsed_table` and `extracted_table` output names; set the others the
same way.

| Variable | Value |
| --- | --- |
| `workflow_workspace_path` | Dedicated workspace workflow folder |
| `input_volume_path` | Existing volume directory to parse; replace this variable when adapting to table input |
| `output_catalog` | Existing destination catalog |
| `output_schema` | Destination schema for this development workflow's outputs |
| `extraction_schema` | Native route only: confirmed field map, encoded as a JSON string |
| `extraction_instructions` | Instructions agreed for this workload |

Use the bundle variable mechanism documented by `databricks-dabs`. For local
values, `.databricks/bundle/dev/variable-overrides.json` is a JSON object keyed
by variable name; `extraction_schema` is a JSON-encoded string within that object.
Keep local configuration and credentials out of the published workflow files.

Verify source read access, destination catalog/schema access, the ability to
create output tables, and write access to the workspace workflow folder. Reuse
existing schemas; obtain approval before creating a missing one. Match the
Job's run identity to the required source and destination access.

## Validate and deploy development

Replace angle-bracket placeholders in the commands below with the selected
profile, folder, and returned resource IDs. Run bundle commands from the local
workflow root.

For an existing workflow, follow [Synchronize workflow edits](sync-edits.md)
before preparing changes and repeat the comparison immediately before deploy.
Reconcile workspace files and deployed settings into the local bundle first.

```bash
databricks bundle validate --strict --target dev --profile <profile>
databricks bundle plan --target dev --profile <profile>
```

Review the resolved inputs, output catalog/schema, extraction configuration,
and workspace file path. Confirm there are no unintended replacements or
changes to existing resources. `bundle plan` previews deployment changes; it
does not bring workspace file edits into the local project.

Deploy the authorized development configuration:

```bash
databricks bundle deploy --target dev --profile <profile>
databricks bundle summary --target dev --profile <profile> --output json
databricks workspace get-status "<workflow_workspace_path>" --profile <profile> --output json
```

Record the returned Job ID, folder object ID, resource URLs, and output-table
locations. Read the Job back with
`databricks jobs get <job_id> --profile <profile> --output json` and verify its
tasks, dependencies, source, output destination, and extraction schema (on the
notebook route, the task parameters and the published schema file).
After verifying the published files and deployed settings, save the local
synchronization baseline described in [Synchronize workflow edits](sync-edits.md).

A folder can also be published before deployment when the user asks to save
only its design. Use Workspace file operations from the CLI, preserving file
names and extensions, and report that resources have not been deployed.

## Verify the CLI deployment

Use `bundle summary`, `workspace get-status`, and the Job read-back to verify
the folder identity, bundle-managed resources, and selected target. Export and
compare the published files, including the manifest, as described in
[Synchronize workflow edits](sync-edits.md). If the checks disagree, verify
the bundle's history setting (when Deployment history was verified enabled), the
workspace's deployment-history preview result, and the published folder path. Report incomplete CLI verification separately from
a successful deployment.

## Run and inspect when authorized

Establish the input size and test scope first, as described in
[Document processing](document-processing.md). Before starting the run, follow
[Synchronize workflow edits](sync-edits.md) to check the deployed configuration
and workspace source files against the reconciled design. Resolve unexpected
changes before running; checking does not authorize another deployment. Then:

```bash
databricks bundle run document_processing --target dev --profile <profile> --no-wait
databricks jobs get-run <run_id> --profile <profile> --output json
```

The template's Job resource key is `document_processing`; adapt the command if
that key changes. Provide the returned run link. Check task states and their
output tables before reporting execution success. Record validation results
and actual table names in the workflow files and deploy their updates.

Distinguish functional results from extraction quality in the handoff. For
quality measurement, point the user to the ground-truth evaluation notebook in
[Evaluate quality](evaluate-quality.md) and help configure it; the user supplies
labels, runs the notebook, and approves any judge costs. Include the current
schema, input and output locations, test evidence, and outstanding quality
questions. Refer to the maintained `databricks-ai-functions` guidance for
extraction configuration.

## Workflow-page link (optional)

Only when the workflow uses the native route (every task an `ai_function_task`),
the optional `lakeflow_extract` preview is verified enabled (see
[Feature previews](feature_previews.md)), the workflow is published, and it was
deployed with deployment history recorded, offer
its page for visual review and the Genie Code handoff. Identify any affected
documents, fields, and mismatches rather than promising a particular UI
capability.

Use the selected profile's workspace origin. Read `workspace_id` from the
current metastore assignment on that same profile:

```bash
databricks api get /api/2.1/unity-catalog/current-metastore-assignment --profile <profile> --output json
```

Combine it with the `object_id` returned by `workspace get-status` above for
the published workflow **folder**:

```text
<workspace-origin>/ingestion/document-intelligence/workflows/<folder-object-id>?o=<workspace-id>
```

For example, `<workspace-origin>` is `https://company-workspace.cloud.databricks.com`,
without a path or query. Use the folder ID, not the ID of `lakeflow_extract.yml`,
the bundle, or the Job. Obtain it with the read-only `workspace get-status`
command above; providing the link does not require opening a browser.

If the preview is disabled or cannot be verified, the workflow was deployed
without deployment history, or it uses the notebook route, omit this handoff without mentioning the UI unless
the user asks about availability. If the workspace
ID or published folder ID cannot be verified, omit the workflow-page link
rather than guessing it. These conditions do not prevent the core
workflow or the standard resource links: provide links to relevant, verified
Jobs, runs, output tables in Catalog Explorer, the workspace folder, and any
published evaluation notebook. For local-only authoring, return local paths.

## Production promotion

The starting template deploys development only. When the user asks to promote,
use `databricks-dabs` to add a production target with an explicit run identity,
separate output destinations and deployment state, and an agreed schedule.
Choose how production source files are published before deploying; edits to a
shared workspace file path affect resources that read those files. Validate
the production folder/deployment association and inspect the first run.
