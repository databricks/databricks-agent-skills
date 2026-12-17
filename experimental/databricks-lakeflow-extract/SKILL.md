---
name: databricks-lakeflow-extract
description: "Create, deploy, and update document-processing workflow folders from existing Unity Catalog volume files or Delta tables using native AI Function tasks or a notebook-task alternative, and a bundled ground-truth evaluation notebook. Source ingestion and connector setup are outside scope."
compatibility: "Requires a current Databricks CLI plus suitable compute and access. The Lakeflow AI Function Task, File type, and Deployment history workspace previews are optional: they select native tasks, allow FILE inputs, and record deployments, and the workflow adapts when they are off."
metadata:
  version: "0.0.2"
parent: databricks-core
---

# Lakeflow Extract

Create a local workflow folder that deploys a Lakeflow Job. Start with files
already in a Unity Catalog volume or content already in a Delta table. A volume
can feed Document Parsing directly; it does not need a new ingestion pipeline or
bronze table.

This skill is experimental. Functional checks do not establish extraction
accuracy. Measure quality against user-provided ground truth with the bundled
evaluation notebook (see [Evaluate quality](references/evaluate-quality.md)).
Use the maintained `databricks-ai-functions` guidance for extraction
configuration, and the Document Intelligence and Genie Code handoff for visual
debugging and iterative improvement only when the workspace's optional Lakeflow
extract preview is enabled (see
[Feature previews](references/feature_previews.md)).

## Companion skills

Use `databricks-core` first for CLI installation, authentication, and the user's
selected profile. Use `databricks-dabs` for bundle configuration and deployment,
`databricks-jobs` for task configuration, and `databricks-ai-functions` for direct
SQL syntax and extraction schemas. These stable skills are available through
`databricks aitools install`. Load them when needed; this skill supplies the
workflow-specific file and deployment conventions.

## Working with the user

Gather requirements through normal conversation. Reuse details already supplied
in the conversation or workflow files, and ask only for information that blocks
the next step. Group related missing details briefly and accept partial answers.
Inspect authorized sources and samples before asking the user to define a full
extraction schema. Present proposed fields, tasks, and unresolved business rules
together for review; retain confirmed choices and existing authorization.
Report the last verified resource and run state. If evidence is stale or
progress is unknown, say so rather than inferring that nothing was created.

Ask directly for paths, table or column names, and other text values. Use
multiple-choice questions only for meaningful decisions with distinct outcomes.
Keep instructions and commands in normal conversation, outside answer choices.
Do not direct the user to client-specific labels or option numbers to enter text.

Keep the selected workspace/profile during authentication recovery. If login
requires the user's browser or terminal, provide a copyable command, explain
where to run it, and wait for completion before verifying that same profile.
If access remains blocked, explain the blocker and continue only independent
local design work, marking assumptions that still need source verification.

Limit authentication diagnostics to profile names, workspace URLs, validation
results, and whether credential variables are present. Never print environment
dumps, credential files, or authentication output containing token values.

## Workflow

1. **Establish the starting point.** Identify the business goal and the user's
   selected workspace/profile. Reuse an existing source path or table when
   supplied. If the user needs help finding the source, use authorized read-only
   discovery in that workspace and present relevant accessible sources. For an
   existing workflow, read its manifest, SPEC.md, AGENTS.md, and bundle before
   changing it, and follow
   [Synchronize workflow edits](references/sync-edits.md) to reconcile local,
   workspace, and deployed changes. Preserve the user's source, destinations,
   and existing assets.
2. **Design the document processing.** Read
   [Document processing](references/document-processing.md). When sample
   inspection is authorized, inspect a small sample that includes typical
   documents and difficult examples: long files, poor scans, mixed document
   types, and pages where charts or images contain required values. Check the
   inputs against the current supported formats and limits before proposing
   a task chain. Clarify what consumes the results and what one output row
   means (a document or a line item); use that to agree field names, types,
   and acceptance criteria. Reuse the user's extraction schema or
   propose typed fields with descriptions from the samples. Confirm business
   rules and handling of missing values with the user. Resolve the output
   catalog/schema as the design takes shape. Choose the processing route
   (native tasks or the notebook-task route) with the user as described in
   [Document processing](references/document-processing.md#choose-the-processing-route).
   Show the task chain and the planned input/output tables before configuring
   deployment.
   Ask early whether the user can supply ground truth for evaluation
   ([Evaluate quality](references/evaluate-quality.md)); labeled documents
   take longer to collect than the workflow takes to deploy.
3. **Check workspace prerequisites.** Before creating sample tables or workflow
   assets, or deploying, read and follow
   [Feature previews](references/feature_previews.md). No preview blocks the
   workflow: record each result and adapt the route, input design, and bundle as
   that reference describes (Lakeflow AI Function Task selects native tasks or
   the notebook-task route; File type allows `FILE` inputs; Deployment history
   is kept only when enabled). The same read
   checks the optional Lakeflow Extract preview, which gates only the Document
   Intelligence and Genie Code handoff.
4. **Author the workflow folder.** After the prerequisite check, read
   [Workflow folder](references/workflow-folder.md), and for the notebook route
   [Notebook-task route](references/notebook-fallback.md). Start from the bundled
   assets of the chosen route, write the current design to SPEC.md, and keep decisions and validation
   evidence current as the workflow changes. A plan-only request creates no
   workspace resources.
5. **Validate and deploy.** Read
   [Deploy the workflow](references/deploy-and-open.md). Validate the bundle and
   deploy the authorized development target. Publish the workflow files to the
   same workspace folder recorded by the deployment. Keep deployment history
   enabled from the first deploy when that preview is verified enabled;
   otherwise deploy without it.
6. **Verify and hand off.** Verify the published files and deployed Job's
   settings. When a test run is authorized, state how much input it will process,
   inspect task outputs and errors, and record the result. Always provide
   clickable links in the final handoff to relevant, verified resources:
   Jobs, runs, output tables in Catalog Explorer, the workspace folder, and
   any published evaluation notebook, regardless of `lakeflow_extract`. For
   local-only authoring, return local file paths instead; never invent links to
   resources that do not exist. State what remains untested and report
   extraction quality separately from functional results. Offer the
   ground-truth evaluation notebook for quality measurement. Gate only the
   workflow-page link and Genie Code handoff on the native route, the optional
   Lakeflow Extract preview being verified enabled, the workflow being published,
   and its deployment having recorded history; use the
   [documented link recipe](references/deploy-and-open.md#workflow-page-link-optional).

Honor authorization already given. If execution is not already explicitly
authorized, confirm the input scope and billable operations before starting.
Approval of design recommendations alone does not authorize a run. Obtain
missing design decisions before implementing them, and get approval for
production deployment, scheduling, or replacing existing data or resources.

## Scope

- Build document-processing workflows from existing volumes or tables. Configure
  parsing and extraction as native AI Function tasks, or as the bundled
  notebook tasks when the native route does not apply. Add classification only
  when the workload needs labels or different processing by document type.
- Keep source ingestion outside this workflow: reuse existing connections and
  sources. If documents are not yet accessible in a volume or table, explain the
  required starting point rather than creating connectors or ingestion pipelines.
- Perform functional checks on schemas, outputs, errors, and repeat runs.
  Measure extraction accuracy against user-provided ground truth with the
  bundled evaluation notebook (see
  [Evaluate quality](references/evaluate-quality.md)). The notebook produces
  metrics and failure lists; it does not provide managed visual evaluation or
  automated hill climbing.
- Report authoring, deployment, execution, and quality verification separately.
  A successful deploy does not establish extraction accuracy.
- The optional Lakeflow Extract preview gates only the Document Intelligence
  and Genie Code handoff; it is never required to create, deploy, run, or
  evaluate a workflow, and its absence never blocks one. Offer that handoff
  only for a native-route workflow, after the preview is verified enabled, the
  workflow is published, and its deployment recorded history; make no
  availability promises.
