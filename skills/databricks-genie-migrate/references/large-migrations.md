# Large migrations

## Inventory and partition

Build a durable inventory in the user's chosen working directory. Record the
original source root and each file's relative path/hash, workspace source
location, project, opaque `ProjectFile.name`, latest conversion status,
accepted/reviewed state, and workspace destination. When local downloads are
requested, record the chosen layout, output root, and local output paths. Keep
source mappings even if no downloads are requested so a later download can
recreate the tree despite flattened project destinations. Keep bulk content and
full API responses in files rather than conversation context.

The native `genie-migrate list` and `list-files` commands follow pages and return
arrays in JSON mode. A project listing is folder-scoped.

Partition by source/target configuration and project limits, then by user
skill selection. Multiple projects may be necessary; keep a global manifest so
their results can be reassembled. The API's schema does not establish an
unlimited project size or arbitrary run concurrency. Honor documented workspace
limits and precise service rejections; do not copy historical limits from old
testing reports.

## Workspace concurrency

Default to sequential conversion runs within a workspace unless the user
has requested a known stable parallel configuration. Discourage splitting or
duplicating the same workload across extra projects just to speed it up.
Parallel projects can compete for workspace conversion capacity, leading to
rate limits, frequent file conversion errors, or slower overall completion.
Create separate projects when needed for source/target configurations or
project limits.

When the user requests parallel conversion, plan for at most **five active
projects per workspace**, with one active conversion run per project. Treat
five as a provisional planning ceiling. The actual workspace limit is
unconfirmed, and some workloads may need fewer active runs. Follow any lower
documented limit or capacity limit reported by the service. Queue remaining
projects until a slot opens.

If the user explicitly wants to explore the workspace's parallel capacity:

1. Establish a baseline with one run, then increase the number of active runs
   one at a time while file conversions remain stable, up to the planning
   ceiling above. Use distinct file subsets so the same files are not converted
   twice.
2. Monitor operation progress and per-file errors. For manual polling, use a
   30–60 second interval. Do not infer workspace capacity merely from submissions
   being accepted; failures can appear during file conversion.
3. As soon as file conversion errors become frequent, especially rate-limit or
   capacity errors, stop adding work and cancel one of this task's active runs,
   normally the most recently added. Use the operation cancellation flow and
   wait for its terminal state before reassessing stability. Leave unrelated
   users' and projects' runs alone.
4. If frequent errors persist, reduce active runs further. Resume remaining or
   failed files at the lower concurrency after the workload stabilizes; preserve
   completed results and avoid piling retries onto an overloaded workspace.

Report the last observed stable concurrency for this workload. Treat it as an
observation, not a permanent workspace limit: other workspace activity and the
files being converted can change the available capacity.

## Prepare explicit conversion batches

At most 500 file names fit a conversion request; a workspace may require fewer.
Choose a smaller configured size where needed. Reviewed files must not be in
the selection unless the user intentionally reopened them.

The bundled helper creates request files locally; it makes no network calls.
First write `selected-names.json` as an array of full `ProjectFile.name` strings
from the complete inventory and the user's requested scope. Then run from
the installed skill directory (or substitute its actual absolute path):

```bash
python3 scripts/prepare_conversion_batches.py --project projects/<project-id> --names selected-names.json --skill-path "/Workspace/Users/<user>/.assistant/skills/<skill-name>" --batch-size 500 --output-dir conversion-plan
```

Replace `<skill-name>` with an actual uploaded conversion skill folder name.
Repeat `--skill-path` for every intended baseline/feedback skill. Use
`--no-custom-skills` to request no custom skills, or omit both options for
automatic discovery. Add `--start-over` only for a deliberate rebuild on a
supported target. The helper validates names, selection-size constraints, and
skill-path shape; permissions, allowed roots, review state, target compatibility,
and actual workspace limits still require the service/project checks.

Use a new output directory for this helper invocation. The helper writes a batch
summary (`plan.json`) and one `request-NNNN.json` per batch for the current task.
Ignore pre-existing files with these names and analyzer-generated planning/report
artifacts when deciding what to convert or submit. For a requested resume, use
only a verified checkpoint for the same workspace, project, and task. Inspect
the plan's project and each request's file names and skill selection before submission:

```bash
databricks genie-migrate convert-project-files "projects/<project-id>" --json @conversion-plan/request-0001.json --no-wait --profile <profile> -o json
```

Do not run all request files concurrently. Wait for a project's active run to
finish before its next batch, and follow the workspace concurrency guidance
above across projects. Reconcile uncertain submissions before resubmitting.

## Checkpoint actual execution

Alongside the immutable plan, maintain an execution journal with:

- Workspace URL/profile, workspace ID when available, project configuration,
  and [project UI link](setup-and-projects.md#ui-links).
- Plan/request filename, exact selected names, and effective `skill_selection`.
- Selected skill paths and content hashes of the complete skill folders.
- Submission state: planned, uncertain, or operation name returned.
- Operation name, last observed state, per-file outcomes, and retrieval state.
- Original source-relative paths mapped to file names, workspace destinations,
  and local output paths when downloaded; preserve these mappings across batches
  and projects.
- User's local download decision and chosen layout/output root, if decided.

Ask before storing conversational feedback or acceptance notes. Tell the user
what you would save and the exact local journal or checkpoint file. If they
decline, keep the operational journal and omit that content. Apply the same
rule before saving any local skill copy containing conversational feedback.

Write the returned operation name as soon as submission succeeds. Do not mark a
request submitted merely because a CLI process started. Record uncertain writes
as uncertain, not planned. Avoid storing secrets or raw authentication responses.

## Resume and incremental work

After interruption, verify the workspace and project, read recorded operations,
and resume polling/retrieval. Reconcile uncertain submissions before using any
remaining request files. Retrieve already-completed outputs only for requested
downloads, inspection, or validation, without reconversion. Reuse recorded
download and layout decisions; saved output mappings alone do not request a
local export.

For changed sources, use hashes and the inventory to identify the requested
subset, upload the revised content without renaming unrelated assets, and verify
membership. A removed source path and a removed project member are different
changes. Reuse established project file names when the source identity is the
same; refresh mappings after moves or replacement uploads.

For SQL-source projects targeting SQL or PySpark, reuploading a changed source
does not reset saved progress. A continuation can reuse the existing output
without incorporating the source changes. Confirm that the user wants to
rebuild and preserve any outputs they still need before submitting. Use a
separate request with `start_over=true` and list only the approved changed
files in `names`. Use continuation for retries and skill-only refinements when
the source has not changed, unless the user requests a rebuild. See
[Continuation versus rebuild](conversion-operations.md#continuation-versus-rebuild).

For revised skills, publish a stable revision for the next run series. Do not
change a selected folder while any in-flight run may read it. Replan only the
user-requested affected subset, including completed or partial/error files
explicitly; default conversion selection excludes these terminal statuses.

## Aggregate reporting

Report counts against the inventory: requested, in scope, submitted, active,
terminal by file outcome, artifacts retrieved, user accepted, and remaining.
Report local download progress only when requested; distinguish a declined or
undecided download from a failed export. Keep conversion progress and user
validation progress separate. Include active/uncertain operations and precise
handoff instructions. Do not call a migration complete merely because every
planned batch was submitted.
