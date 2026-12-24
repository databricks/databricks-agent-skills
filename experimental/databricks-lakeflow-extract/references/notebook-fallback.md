# Notebook-task route

Use this route instead of native AI Function tasks when
[Document processing](document-processing.md#choose-the-processing-route) selects
it: the Lakeflow AI Function Task preview is disabled or unverified, the user
wants the extraction schema loaded from a JSON file at run time, or the schema
is larger than a native task accepts (8 KB). It runs the generally available
SQL functions `ai_parse_document` and `ai_extract` from a serverless notebook
task. Authoring, validation, deployment, and quality evaluation otherwise follow
the same steps as the native route.

## What the route does and does not give

- **Same:** the Job key `document_processing`, a `parse_documents` task and an
  `extract_fields` task joined by `depends_on`, `id` and `response` columns in
  both outputs, and the same field-map schema format.
- **Different:**
  - Output table names are fixed by the bundle variables `parsed_table` and
    `extracted_table` instead of generated names.
  - Outputs have no request-level `error` column. Function-level failures are
    still in `response:error_message` (extraction) and `response:error_status`
    (parsing).
  - Each output also has `modification_time` when its source has one. A volume
    always does; a table source without that column has none.
  - Each run processes inputs whose `id` (and `modification_time`, compared
    null-safely) is not already written; a modified document replaces its row.
    A source with no `modification_time` is matched on `id` alone, so an edit
    under the same `id` is not detected. A table source's `id` must be unique
    and non-null, checked over the whole source before any filtering: the run
    stops with an error rather than merging ambiguous ids.
    Deleted inputs stay in the outputs. A native task tracks changes itself.
  - The notebook is your code to maintain; native tasks are managed.
- **Not promised:** the Lakeflow Extract workflow page does not render notebook
  chains, so this route never gets the workflow-page or Genie Code handoff, and
  the folder carries no `lakeflow_extract.yml` manifest. Report it as a standard
  Job with output tables. Never tell the user it will appear in that UI.

## Files

Start from [the notebook bundle](../assets/notebook-workflow/databricks.yml),
not the native bundle. Copy these assets:

| Output file | Starting asset |
| --- | --- |
| databricks.yml | [Notebook bundle](../assets/notebook-workflow/databricks.yml) |
| src/process_documents.py | [Notebook](../assets/notebook-workflow/src/process_documents.py) |
| src/extraction_schema.json | [Schema file](../assets/notebook-workflow/src/extraction_schema.json) |
| README.md, SPEC.md, AGENTS.md | Same templates as [Workflow folder](workflow-folder.md) |

Skip `lakeflow_extract.yml` and `lakeflow_extract.schema.json`. Keep the
`experimental.deployment_history` block only when the Deployment history
preview is verified enabled, as described in
[Deploy the workflow](deploy-and-open.md). The bundle has no
`extraction_schema` variable: the schema is the file.

## Re-running after a change: `full_refresh`

Editing the schema file, instructions, versions, mode, or other options does not
change rows already written; it applies to new or modified documents only. To
apply a change to everything, run the Job with the job parameter
`full_refresh=true`:

```bash
databricks bundle run document_processing --target dev --profile <profile> --params full_refresh=true
```

(`parameters` on the Job and `{{job.parameters.full_refresh}}` in each task's
`base_parameters` wire it; the default is `false`.) A refresh deliberately
reprocesses, and bills for, every row of the selected input, in both stages, so
get the user's approval and the input size first. Set it on the Job, not one
task: re-parsing alone would leave extraction stale. Rows are upserted by `id`.
A refresh is also the retry path for failed rows. Function errors stay in
`response:error_message` (extraction) or `response:error_status` (parsing); the
run prints how many output rows hold one, and nothing retries them
automatically. Parse responses with an `error_status` are not sent to
`ai_extract`: the extract stage writes a failure row for that `id` and current
`modification_time`, with the reason in `response:error_message` and no
extracted fields, so an earlier successful extraction of an older version of the
document is replaced instead of surviving. The parse table keeps the original
`error_status`. There is no hidden schema hash.

## Schema file

`src/extraction_schema.json` holds the field map (`{"field": {"type": ...}}`) or a
list of field names. The `extract` stage reads the file named by `schema_path`
(the bundle points it at the published copy under the workflow folder) on every
run. `schema_path` must be a `/Workspace/...` or `/Volumes/...` file path; the
notebook also accepts a workspace `/Users/...` or `/Shared/...` path and adds the
`/Workspace` prefix itself, and rejects anything else (relative, `dbfs:`, `..`).
The bundle's value comes from `workflow_workspace_path`, which should already
start with `/Workspace`. Loading happens at run time, not at deployment, so:

- Editing the published workspace file, or pointing `schema_path` at a file in a
  Unity Catalog volume, changes the next run without redeploying the Job. Bring
  such edits back into the local project before the next deploy, as described in
  [Synchronize workflow edits](sync-edits.md), or the deploy overwrites them.
- The run identity needs read access to that file.
- The notebook rejects an empty schema, a JSON Schema root (`type` and
  `properties` at the top), more than 256 fields, and unreadable JSON. The
  documented `ai_extract` limits (256 fields, 12 nesting levels, 500 enum
  values) still apply; the 8 KB cap belongs to the native task only. Confirm
  nesting and enum limits against the `databricks-ai-functions` guidance.
- Changing the schema makes already extracted rows stale until a
  [`full_refresh`](#re-running-after-a-change-full_refresh) run.

## Parameters and binding

The notebook is configured through `base_parameters`. Boolean parameters
(`enable_citations`, `enable_confidence_scores`, `full_refresh`) must be exactly
`true` or `false`; anything else stops the run instead of meaning `false`.
See the bundle and the parameter list at
the top of the notebook for the rest. The extraction call is:

```sql
ai_extract(input_content, :schema, map('version', :version, 'instructions', :instructions))
```

The schema, instructions, and option values are named parameter markers bound
with `spark.sql(..., args=...)`, the same pattern the bundled evaluation notebook
uses for `ai_decide`. Table and column names are validated against letters,
digits, and underscores, then quoted. The volume path is read with
`spark.read.format("binaryFile")` with `recursiveFileLookup`, not placed in SQL,
so documents in sub-folders are included. Do not replace this with
string formatting of user or schema text. The binding has not been run against a
live workspace in this repository's checks: verify the first run on a small
input before reporting success.

## Function options

Set only options the SQL function supports; the notebook rejects unsupported
combinations.

| Native task field | Notebook parameter | SQL option |
| --- | --- | --- |
| `ai_extract.version` | `extract_version` (`2.1`) | `version` |
| `ai_extract.instructions` | `instructions` | `instructions` (max 20,000 characters) |
| `ai_extract.mode: MODE_PRECISION` | `extract_mode: precision` | `mode` |
| `ai_extract.enable_citations` | `enable_citations: "true"` (needs 2.1) | `enableCitations` |
| `ai_extract.enable_confidence_scores` | `enable_confidence_scores: "true"` (needs 2.1) | `enableConfidenceScores` |
| `ai_parse_document.version` | `parse_version` (`2.0`) | `version` |

Other parsing options (`imageOutputPath`, `pageRange`, `descriptionElementTypes`)
need an edit to the notebook following the `ai_parse_document` section of the
`databricks-ai-functions` guidance. Classification has no stage in the bundled
notebook. If the workload needs it, add a separate notebook or SQL task using
`ai_classify` from that guidance, with labels bound the same way, and record it
in SPEC.md as untested by the bundled checks.

## Inputs, compute, and outputs

- **Volume input:** set `input_volume_path`. A table of `BINARY` documents works
  by setting `source_table` and `source_column` on the parse task instead of
  `source_volume_path` (remove the volume parameter; the notebook needs exactly
  one source). The table must have an `id` column. Do not use `FILE` columns
  here; the File type preview is not needed on this route.
- **Compute:** the tasks carry no cluster, so they run on serverless compute.
  `ai_parse_document` needs a runtime that supports it (the
  `databricks-ai-functions` guidance gives the minimum). Confirm the workspace
  and run identity can run SQL AI Functions from notebooks, and read access to
  the input and write access to the output schema as for the native route.
- **Verification limits:** the parse-failure and error-count checks read VARIANT
  fields with `variant_get`. The checks ran on local open-source Spark 4 with real
  DataFrames, not in a Databricks workspace, and the volume read was tested on a
  local file system, not a Unity Catalog volume. Confirm both on the first
  workspace run.
- **Downstream reads:** project extracted values from the table the same way as
  native `2.1` output: `response:response.<field>.value`, with failures in
  `response:error_message`.
- **Cost and scope:** a run calls the models for every pending input. Establish
  the pending file or row count before an authorized run, as in
  [Document processing](document-processing.md).
