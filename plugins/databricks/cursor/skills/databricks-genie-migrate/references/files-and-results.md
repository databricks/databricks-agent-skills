# Files and results

## Prepare and upload sources

Complete [Confirm project setup](setup-and-projects.md#confirm-project-setup)
before creating folders or uploading. Use the user's selected or approved
input and output locations; obtain approval for any new path recommendations.

Enumerate the user's selected files before uploading. Preserve relative paths
under a dedicated source root; keep converted outputs in a separate folder.
Honor exclusions and extension filters supplied by the user. Do not expand
a requested subset into the whole repository.

Before uploading, record the chosen local source root, each file's relative path,
and the workspace source location used for that file.

Ignore generated planning/report artifacts, such as `plan.json` and batch-request
JSON files, as conversion inputs unless the user explicitly selects them.
Their presence does not establish a conversion plan or authorize submission.

For existing workspace files, use their paths directly. For a local file, create
its approved parent folder with `workspace mkdirs`, then import the actual bytes.
Use separate CLI arguments, as in this Python example. Bind the variables to
actual paths and the selected profile before calling the CLI:

```python
import subprocess

subprocess.run(
    ["databricks", "workspace", "import", workspace_file_path,
     "--format", "AUTO", "--file", local_file_path, "--profile", profile],
    check=True,
)
```

Use the same argument handling for batch paths and returned resource names. See
[Request conventions](setup-and-projects.md#request-conventions) if your tool
requires a shell command.

Use `workspace import-dir` only when the whole directory is in scope and its
notebook naming/import behavior fits the input; verify the resulting paths.
Resolve collisions without silently overwriting user files. A changed file
at a known staging path can be replaced when the requested incremental workflow
authorizes it; record its new content hash. Batch uploads within the
Workspace API's request and file-size limits; do not split a source program into unrelated files
unless the user requested that transformation.

## Project membership

Save the sources to add in `add-files.json`:

```json
{
  "sources": [
    {"workspace": {"path": "/Workspace/Users/<user>/migration/source/orders.sql"}},
    {"workspace": {"object_id": 1111111111111111}}
  ]
}
```

```bash
databricks genie-migrate add-files "projects/<project-id>" --json @add-files.json --profile <profile> -o json
```

Choose one path or object ID per source. If both are supplied the service uses
the object ID. The response contains `files`; associate each returned `name` and
`source.workspace` with the original source-relative path. Already-in-scope
sources are skipped. After an error or ambiguous response, list membership before
retrying the missing subset.

```bash
databricks genie-migrate list-files "projects/<project-id>" --profile <profile> -o json > project-files.json
```

The CLI follows pages and returns an array. Persist inventory data outside
the chat.

Save the selected names to `file-names.json` for removal or review actions:

```json
{"names": ["projects/<project-id>/files/<file-id>"]}
```

```bash
databricks genie-migrate remove-files "projects/<project-id>" --json @file-names.json --profile <profile> -o json
```

Removal affects project membership. Verify the result with `list-files`.
Removing a file does not cancel a run.

## Read outcomes and conversion details

Use `databricks genie-migrate get-file "<file-name>" --profile <profile> -o json`
with the full returned `ProjectFile.name`.

`ListProjectFiles` is the inventory view. `GetProjectFile` supplies detailed
`changes`, `todos`, `blockers`, and `notes`, which may be stored with the output
asset. Fetch details for the requested review/export scope. Record service errors
even when a failed file has no output and no detailed lists. When present,
`applied_skills[].path` lists custom skill files read for this file; see
[available evidence](customer-skills.md#track-revisions-and-available-evidence).

Use typed locations: `source.workspace` and `destination.workspace` each contain
`path` and/or `object_id`. Read `destination_kind` to distinguish queries,
notebooks, and files. These fields identify the output; they are not the output
contents. Use the returned locations to find outputs.

For corrections, follow
[Destination edits](feedback-loop.md#destination-edits-and-conversion-metadata):
direct editing requires the user's specific instruction and leaves the
conversion status and metadata unchanged.

## Offer optional local downloads

Conversion results remain available in the workspace. After the overall
requested conversion scope finishes, report outcomes and the project link, then
ask whether the user wants to download all available converted files locally.
If so, ask whether to preserve the original source folder structure or use a
flat local folder. For example:

"Would you like to download all available converted files locally? If so, should
I preserve the original source folder structure or put them in one flat folder?"

Recommend preserving the source tree, but let the user choose. If needed,
recommend a local output root and obtain approval. Wait for the download and
layout decisions before starting a bulk local export. Reuse choices already
explicitly provided; a request to convert files alone does not request downloads.
Ask once for the overall requested scope, not after each file or batch.

If downloads are declined, deliver the workspace locations and continue any
requested inspection or validation there. If downloads are requested, retrieve
actual content using the methods below. For a flat layout, choose collision-free
filenames and record their source-to-output mapping. Report any unavailable
outputs separately from the files that were downloaded.

## Retrieve actual output artifacts

Retrieve output content for requested downloads, inspection, or validation.
For a local download of a returned workspace file or notebook, use the
Workspace CLI with separate arguments:

```python
import subprocess

subprocess.run(
    ["databricks", "workspace", "export", returned_workspace_path,
     "--format", "SOURCE", "--file", local_output_file, "--profile", profile],
    check=True,
)
```

Preserve notebook boundaries using `--format JUPYTER` when the user requires
notebook output instead of source text.

For SQL query outputs with a returned workspace path, try `workspace export`
with `--format SOURCE` and verify the downloaded SQL. Workspace export support
for the query must be established in the target workspace. If a verified query
UUID is already available, `databricks queries get "<query-uuid>" --profile <profile> -o json`
returns `query_text`. A numeric workspace `object_id` is not a SQL query UUID. If retrieval is unsupported, retain the returned output
location, report that content retrieval is blocked, and continue independent
work.

## Recreate the source tree locally

When the user requests local downloads and chooses to preserve the source
tree, place converted files under the approved local output root using each
source file's original relative path. For example, with `source/` as the source
root and `converted/` as the local output root:

```text
source/snowflake/user_a/scenario_1/query.sql
converted/snowflake/user_a/scenario_1/query.sql
```

Use the mapping from original source-relative path to `ProjectFile.name` to
place each downloaded result. Project destinations may be flattened; their
filenames do not determine the local folder structure. Files with the same
basename in different source folders must remain distinct locally.

Preserve directory names and original filenames for SQL output. Adjust the
extension when the target/export format requires it, keeping the relative
directories and filename stem. For an existing project, recover the mapping
from source workspace locations and the known source root or saved inventory.
Resolve ambiguous matches before exporting the affected files.

Create the required local directories, keeping every resolved output path inside
the chosen output root. Check for `..`, absolute-path escapes, and filename
collisions. Preserve user edits and previous artifacts before replacing them
for an authorized rerun.

Leave project-managed destination assets at their returned workspace paths and
IDs. Do not move or rename them, or change the project's destination references
to recreate the tree. If the user requests a separate workspace layout, copy
the artifacts there and retain the original assets and project references.

Save the original source-relative path, workspace source, `ProjectFile.name`,
workspace destination, operation, and local output path when downloaded in the
existing inventory or checkpoint so later downloads and reruns use the same
mapping. Retain the workspace mapping even when local downloads are declined.

## Review and unreview

User acceptance is distinct from conversion status. When the user asks to
accept files, run `databricks genie-migrate review-project-files "projects/<project-id>" --json @file-names.json --profile <profile> -o json`.
Use `unreview-project-files` with the same arguments to reopen them. Review and
unreview return `project_files`.
Repeating review is a no-op. Only files with an output can be reviewed.
Unreview restores the previous status. Reopen a reviewed file before reconversion
only when included in the user's requested work. Read state back
after either operation. Batch limits for review may differ from conversion.
