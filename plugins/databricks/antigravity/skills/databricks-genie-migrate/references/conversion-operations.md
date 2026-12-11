# Conversion operations

## Submit selected files

Save the request body as `convert.json`:

```json
{
  "names": ["projects/<project-id>/files/<file-id>"],
  "start_over": false,
  "skill_selection": {
    "mode": "EXPLICIT",
    "paths": ["/Workspace/Users/<user>/.assistant/skills/<skill-name>"]
  }
}
```

Replace `<skill-name>` with the actual uploaded folder name containing the
conversion skill's `SKILL.md`; see [Conversion skills](customer-skills.md).

Every conversion request must include a non-empty `names` array of exact
`ProjectFile.name` values from that project. This applies to the initial run,
whole-project conversions, retries, and reconversions. For a whole project,
[list all project files](files-and-results.md#project-membership), follow all pages, and select
the files in scope. Reviewed files must first be deliberately reopened by the
user. If no files remain in scope, report that and do not submit a request.
At most 500 names are supported per request; a workspace can enforce a lower
cap. Split larger selections using [Large migrations](large-migrations.md).

Use the custom skill choice confirmed during
[project setup](setup-and-projects.md#confirm-project-setup). Read
[Conversion skills](customer-skills.md) before setting `skill_selection`.
Include the full intended set of baseline and feedback skills in each applicable
batch. Omit `skill_selection` for discovery or send `{"mode":"EXPLICIT"}` to use
no custom skills.

```bash
databricks genie-migrate convert-project-files "projects/<project-id>" --json @convert.json --no-wait --profile <profile> -o json
```

Use `--no-wait` when you need to save the operation, report progress, or run and
resume batches. The default CLI waiter is also available: when using it, let the
CLI manage its polling interval and use its completed result.

With `--no-wait` the response is a long-running operation. Save its complete
`name` immediately alongside the submitted file scope and request file. Do not
construct operation names or treat receipt of one as completion.

Report the operation name alongside the clickable
[project UI link](setup-and-projects.md#ui-links) when confirming submission.
Use that project link for user-facing progress and cancellation updates too.
Avoid repeating unchanged links after every poll.

## Monitor and read completion

```bash
databricks genie-migrate get-operation "<operation-name>" --profile <profile> -o json
```

Pass the full returned operation name.

- While `done` is absent/false, inspect `metadata`, which is a `ConversionRun`.
  It includes project, state, per-run `files`, and effective `skill_selection`.
- When polling yourself, call `get-operation` every 30–60 seconds, including
  after cancellation, to limit service load. Respect a longer `Retry-After` and
  the user's time limit. Persist state before yielding. For interactive sessions,
  use background monitoring when available. For headless sessions, follow
  [Headless completion](#headless-completion).
- When `done=true`, inspect both `error` and `response`. A successful response
  contains `run` with `skill_selection`; cancellation or run failure may instead
  have an operation error. Metadata still describes the run and its per-file outcomes.
- Run states are `CONVERSION_RUN_STATE_ACTIVE`, `_COMPLETED`, `_CANCELLED`, and
  `_FAILED` (with the same full prefix). A completed run can contain file errors.
  Preserve unknown states and investigate rather than assuming completion.
- Run-file statuses belong to this operation. `ProjectFile.status` is the latest
  state across runs. Do not attribute a later run's state to an earlier attempt.

Read requested file details and workspace output locations using
[Files and results](files-and-results.md). After the requested conversion scope
finishes, offer optional local downloads and confirm their layout before bulk
exporting, unless those choices are already established. Retrieve actual content
for requested downloads, inspection, or validation. A success status is not
user validation evidence.

In the completion message for the overall requested scope, include the outcome
counts, project link, and remaining issues, then offer to improve conversion
quality using user-provided conversion skills. Explain that the user's preferred
fixes, mappings, and conventions can be captured in skills and selected when
rerunning the affected files. Offer inspection, validation, and action-item review
so the user can decide what should change; follow [Feedback loop](feedback-loop.md).
Include this offer when files partially succeed or fail, and when local downloads
are declined. For example: "Would you like to inspect the results and review the
remaining action items? We can capture your preferred fixes and conventions in
conversion skills, then rerun the affected files."

## Headless completion

If a headless caller asks you to wait for conversion, keep monitoring in the
same turn until all requested operations reach a terminal state and you have
collected their per-file outcomes. Report interim updates as progress and do
not yield the turn to a background monitor while conversion is still running.
If a time limit or interruption prevents completion, report which operations
are pending and include their saved names so the caller can resume monitoring.

When driving a headless CLI process, read output until the process exits and
check the final operation states and file outcomes. A streamed `result` event
marked `success`, or a successful process exit by itself, does not establish
that conversion finished or that all files succeeded. If operations are still
pending, resume monitoring the saved operation names without resubmitting.

## Continuation versus rebuild

`start_over=false` is the default. For SQL-source projects targeting SQL or
PySpark, a file can continue from its existing destination and saved conversion
progress: a query for SQL or a notebook for PySpark. If the destination or
saved progress is missing, the run can rebuild from source. Inspect current
outputs before rerunning.

For manual edits the user wants carried into a rerun, express the intended
corrections as selected user skills. Follow
[Destination edits](feedback-loop.md#destination-edits-and-conversion-metadata);
neither continuation nor a rebuild automatically records those edits as feedback.

Set `start_over=true` when the user wants to rebuild selected files from source.
It is supported for SQL-source projects targeting `TARGET_FRAMEWORK_SQL` or
`TARGET_FRAMEWORK_PYSPARK`. Include only the files the user wants rebuilt in
`names`. The rebuild starts fresh and can replace the existing query or
notebook. Preserve any outputs needed for comparison before submitting. A
change to a user skill alone does not require a rebuild.

Chunked conversion may rebuild independently of this flag. Promise only the
service's supported behavior for the selected target.

## Cancel

Run `databricks genie-migrate cancel-operation "<operation-name>" --profile <profile>`
to request cancellation. Poll the same operation to its actual terminal state.
A successful cancel request is an acknowledgement; work may finish before it
takes effect.
Cancellation does not roll back existing results. Inspect per-file outcomes
before deciding which files to retry. Do not cancel other users' or unrelated
project runs to acquire capacity.

## Recover and handle errors

| Situation | Action |
|---|---|
| Polling fails transiently | Keep the saved operation name and retry the read with bounded backoff. |
| Submit times out or returns an uncertain server failure | Record the uncertainty; reconcile existing operations and file state before another submit. There is no caller-provided retry key. |
| Another run is active | Track it or wait, according to the user's scope; do not blindly create another run. |
| Capacity/rate limit | Distinguish a definite rejected submission from an uncertain one and respect retry guidance. During user-requested parallelism testing, frequent file conversion errors require cancelling one of this task's active runs and reassessing stability; see [Workspace concurrency](large-migrations.md#workspace-concurrency). |
| Invalid names, skill selection, or batch size | Correct the request; do not retry unchanged. Split only a request known not to have started. |
| Authentication or permission denial | Restore the intended identity/access; do not switch identities or workspaces implicitly. |
| Missing/disabled conversion or operation route | Preserve preparation and report the exact unavailable capability. |

If submission was interrupted or `--no-wait` failed on its follow-up read,
check the project's runs for the requested scope before retrying. Reuse an
operation name if the project view exposes it. Only when no name was saved or
recovered there, list operations if the workspace supports it. Use the native
command if your CLI offers one. CLI 1.31.0 does not have a command for listing
operations, so use:

```bash
databricks api get "/api/2.0/migrations/projects/<project-id>/operations" --profile <profile> -o json
```

Follow `next_page_token`, leave `filter` unset, and match the candidate run
against the submitted file names and submission time. For the REST fallback,
the default page size is 5 and the maximum is 10. If you cannot establish
whether the request started, report it as uncertain and avoid a duplicate write.
