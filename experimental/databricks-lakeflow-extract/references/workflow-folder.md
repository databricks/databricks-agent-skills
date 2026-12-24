# Workflow folder

A document-processing workflow is a workspace folder containing a Declarative
Automation Bundle and, on the native route, a workflow manifest. The notebook
route ([Notebook-task route](notebook-fallback.md)) omits the manifest, adds
`src/process_documents.py` and `src/extraction_schema.json`, and otherwise uses
the same files. Record the folder's workspace
object ID as the workflow identifier. The bundle defines the Job and any
supporting resources.

## Layout and starting files

Create a dedicated local directory and a corresponding workspace directory
inside the user's chosen parent folder. Use a descriptive `snake_case` name.
Reuse an existing workflow directory only when the user selected it.

```text
document_processing/
├── databricks.yml
├── lakeflow_extract.yml
├── lakeflow_extract.schema.json
├── README.md
├── SPEC.md
├── AGENTS.md
└── src/                       # Add only for SQL, notebooks, or pipeline code
```

| Output file | Role | Starting asset |
| --- | --- | --- |
| databricks.yml | Bundle, Job tasks, dependencies, inputs, and deployment target | [Volume-to-extraction bundle](../assets/workflow/databricks.yml) |
| lakeflow_extract.yml | Workflow title and description; identifies the workspace folder as a workflow | [Manifest](../assets/workflow/lakeflow_extract.yml) |
| lakeflow_extract.schema.json | Format of the workflow manifest | [Manifest schema](../assets/workflow/lakeflow_extract.schema.json) |
| README.md | Summary, source, output tables, and links for users | [README template](../assets/workflow/README.md) |
| SPEC.md | Current business requirements and processing design | [SPEC template](../assets/workflow/SPEC.md) |
| AGENTS.md | Resource locations, decisions over time, and verification evidence for later agents | [Agent notes template](../assets/workflow/AGENTS.md) |

Copy the starting assets of the chosen route (see
[Choose the processing route](document-processing.md#choose-the-processing-route))
to the workflow root and adapt the bundle and Markdown to the user's workload. Replace the illustrative workflow title. The bundle's
required variables must be set before validation. Add src/ only when a task
needs a source file; a native workflow made entirely of AI Function tasks needs none.

## Manifest

Keep `lakeflow_extract.yml` directly in the workflow folder. Give it
`schema_version: 1`, a title, and a useful description. Copy the supplied JSON
Schema unchanged alongside it and validate the manifest against that schema.
Preserve a manifest with an unrecognized schema version and ask how to proceed.

Additional manifest fields describe specific workflow features:

- `sample_tables`: fully qualified tables used for sample documents, when those
  tables exist. Do not invent a samples table just to populate the manifest.
- `routers`: class-routing metadata, when a classification/routing branch exists.
  Keep it aligned with the Job and its routed tables.
- `genie_code_thread_id`: maintained by Databricks. Preserve it when present;
  a third-party agent does not create this identifier.

The manifest describes the workflow. Resource definitions, table destinations,
and task configuration belong in the bundle.

A folder made by an earlier skill version has `udp_workflow.yaml` and
`udp_workflow.schema.json`, which Databricks no longer reads. When reopening
one, rename them to `lakeflow_extract.yml` and `lakeflow_extract.schema.json`,
change the manifest's `$schema` comment and the bundle's `sync.include` to the
new names, and redeploy. Do not create a second manifest next to the old one.

## Current design and history

Keep SPEC.md current as requirements are resolved. Record the use case, exact
source, document types, processing stages, extraction field map, destination
tables, validation rules, sample results, deployment target, and open decisions.
Distinguish user decisions from observations made from documents.

Keep dated changes, resource IDs, actual output table names, run/query IDs, and
validation results in AGENTS.md. Preserve useful notes when reopening a workflow.
README.md should describe the workflow as it exists now and link to its results.

The starting templates contain no Document Intelligence or Genie Code
references. Copy them unchanged. Only after the optional Lakeflow Extract
preview is verified enabled, the workflow uses the native route, it is published,
and its deployment recorded history (see [Feature previews](feature_previews.md)), append a short UI handoff note with
the workflow page link to README.md, and record any visual-debugging follow-up
in AGENTS.md and SPEC.md at that point. When the preview is disabled or could
not be verified, leave the files without any UI handoff text.

## File changes

Use databricks.yml as the source of truth for bundle-managed resources and
redeploy changes through the bundle. Follow
[Synchronize workflow edits](sync-edits.md) when reopening a workflow or
returning from workspace edits. Bring accepted workspace edits into the local
project before redeploying. If a SQL task or notebook is needed, put its file
in src/ and reference it from the task configuration. Use the `databricks-jobs`
skill for the relevant task type.

Keep the folder stable after creation so links and deployments continue to
refer to it. Files can be managed in the user's Git repository for review and
version history. A plain workspace folder does not provide Git history.
