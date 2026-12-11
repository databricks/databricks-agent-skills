---
name: databricks-genie-migrate
description: "Run code conversions through Genie Migrate APIs, manage migration projects and files, retrieve results, and reconvert using selected user-provided conversion skills. Use for SQL migration, bulk file conversion, operation tracking, and user feedback through conversion skills. For classic-compute to serverless job migration, use databricks-serverless-migration-api."
compatibility: "Requires a Genie Migrate-enabled Databricks workspace and an authenticated Databricks CLI. Python 3 is needed only for the optional batch planner."
metadata:
  version: "0.1.14"
  cli_command_groups: "genie-migrate"
parent: databricks-core
---

# Genie Migrate

Use Genie Migrate to convert the user's SQL source code in their Databricks
workspace. The user's agent coordinates the work, including large batches and
iterations driven by the user's findings. Conversion executes remotely.

Use `databricks-core`, when installed, for authentication, profile selection, and
CLI basics. A plain installation of this skill can use the standalone setup in
[Setup and projects](references/setup-and-projects.md). Reuse a workspace/profile
the user already selected.

## Choose the relevant reference

| Task | Read |
|---|---|
| Select a workspace, check access, create or manage a project | [Setup and projects](references/setup-and-projects.md) |
| Upload sources, manage membership, read/export outputs, review files | [Files and results](references/files-and-results.md) |
| Submit, track, cancel, recover, or choose continuation versus rebuild | [Conversion operations](references/conversion-operations.md) |
| Author, upload, select, or revise user-provided conversion skills | [Conversion skills](references/customer-skills.md) |
| Iterate on user findings | [Feedback loop](references/feedback-loop.md) |
| Plan batches, paginate, checkpoint, or resume a large migration | [Large migrations](references/large-migrations.md) |

Read only the references needed for the request. Enter at the user's current
step: an existing project, completed conversion, or supplied feedback does not
require starting a new migration.

## Conversion and feedback workflow

1. Identify the requested source scope, source dialect, target, output location,
   and any existing project and conversion skills. Read supplied context before
   asking for missing decisions. Resolve an ambiguous workspace or source scope
   before writing there. For conversion setup, have the user confirm the
   source dialect and choose the target; never assume a target. Ask during setup
   whether they want to use custom conversion skills on the upcoming run, including
   the first run. Recommend missing input and output locations and obtain the
   user's approval before using them. Default the project's containing folder
   to the user's workspace home. Follow
   [Confirm project setup](references/setup-and-projects.md#confirm-project-setup)
   before creating folders, uploading files, creating a project, or converting.
   Reuse choices already explicitly provided or confirmed for the current request.
2. Prepare the project and source membership. Preserve source-to-project-file
   mappings and use the returned resource names as opaque identifiers. As soon as
   project creation succeeds, send a user-visible message with
   `[Open migration project](https://<workspace-host>/editor/migrations/<project-id>?o=<workspace-id>)`
   before continuing migration work. Do this proactively, without waiting for
   the user to ask for a link. Use the selected workspace host and the ID
   from the returned `projects/<project-id>` name. Follow
   [UI links](references/setup-and-projects.md#ui-links) for workspace context,
   encoding, and the fallback when the workspace ID is unavailable.
3. Convert the requested files. Every request must include a non-empty `names`
   list of exact `ProjectFile.name` values, even for the first run of an entire
   project. List all project files to build that selection, then split into
   batches as needed. Select the complete intended set of user skills for each
   run and save each returned operation name before continuing.
4. Monitor the operation and collect its per-file outcomes and workspace output
   locations. After the requested conversion scope finishes, offer optional local
   downloads and confirm the folder layout using
   [Files and results](references/files-and-results.md#offer-optional-local-downloads).
   Deliver artifacts when requested and support the user's validation process.
5. When the user or their systems provide findings, draft focused conversion
   skills. Show the draft and exact workspace folder before uploading, and get
   approval unless the user already authorized that content and destination.
   Default to `/Workspace/Users/<user>/.assistant/skills/<skill-name>/`. Once
   approved, upload the skills and reconvert the affected files. Follow
   [Feedback loop](references/feedback-loop.md).
6. Repeat within the user's requested scope and iteration/time limits. Stop
   when the user accepts the results, the requested checks pass according to
   their evidence, progress stops, a limit is reached, or required input is missing.

The user supplies result gaps, validation systems, and acceptance criteria.
This skill supplies API orchestration and feedback through conversion skills.
Do not invent a defect catalogue or require a particular validator/report schema.

## Execution rules

- Use the native Databricks CLI commands for the Genie Migrate Public Beta API.
  Follow [CLI compatibility](references/setup-and-projects.md#cli-compatibility)
  before sending requests. Use `databricks api` only for the documented
  operation recovery fallback. Keep credentials in the CLI's
  authentication provider.
- If a required API is unavailable in the workspace, preserve completed
  preparation and report the exact unavailable capability.
- Keep source and destination folders separate. Preserve manual edits or outputs
  needed for comparison before a rebuild, which can replace previous artifacts.
- Use user skills and reconversion for corrections. Do not directly edit
  workspace destination files or downloaded output copies unless the user
  specifically requests direct edits. Such edits do not update Genie Migrate's
  file status or conversion metadata. Follow
  [Destination edits](references/feedback-loop.md#destination-edits-and-conversion-metadata)
  when direct edits are requested or present before a rerun.
- Download converted files locally only when requested. For a local download,
  confirm whether to preserve the source directory tree and follow that choice.
  Leave project-managed workspace destinations at their returned locations; do
  not move or rename them. Copy artifacts if a separate workspace layout is
  requested, retaining the originals.
- Omit `skill_selection` for automatic discovery. Use `EXPLICIT` with `paths`
  for a specific set, or `EXPLICIT` without paths to use no custom skills.
- Keep selected skill contents stable while runs that use them are active.
  Record skill revisions locally alongside operation names and batch scope.
- Reconcile an uncertain conversion submission before resubmitting. Read-only
  polling can be retried; starting a conversion has no caller retry key.
- Default to sequential conversion runs within a workspace. Discourage creating
  extra projects just to speed up the same workload. If the user requests
  parallelism, use five active projects per workspace as a provisional planning
  ceiling and follow [Workspace concurrency](references/large-migrations.md#workspace-concurrency).
  Reduce active runs as soon as file conversion errors become frequent.
- Reviewed files remain accepted unless the user's request includes reopening
  them. Never mark files reviewed merely because conversion completed.

## Progress and completion

For multiple batches, checkpoint the workspace, project names, selected file
names, skill revisions, request files, operation names, and output mappings in
the user's working directory. Resume from this record after interruption.
Use [Large migrations](references/large-migrations.md) for the planning helper.

Report requested/processed/remaining counts, active or terminal operation names,
output locations, selected skills, and unresolved API or file errors. Keep
conversion outcomes separate from the user's validation/acceptance evidence.
A finished operation can contain failed or partial files. Never describe an
unretrieved artifact or an unperformed user check as verified.

Use the clickable project link in progress updates and results. When useful,
also include browse links to the workspace source or destination folders. Limit
UI links to the project and these folders, following
[UI links](references/setup-and-projects.md#ui-links). Avoid repeating unchanged
links every poll.

After the requested conversion scope finishes, ask whether the user wants
all available converted files downloaded locally and whether to preserve the
source folder structure. Follow
[Files and results](references/files-and-results.md#offer-optional-local-downloads)
and reuse any download and layout choices already provided.

Always include a brief offer to improve conversion quality through
user-provided conversion skills, alongside inspection, validation, and action-item
review. Include this when downloads are declined and when results contain partial
successes or errors. For example: "Would you like to inspect the results and
review the remaining action items? We can capture your preferred fixes and
conventions in conversion skills, then rerun the affected files."

Offer this after the overall requested scope, not after every batch. If the
user already requested inspection or validation, carry out that work and
ask only for remaining decisions about findings or action-item resolutions.
