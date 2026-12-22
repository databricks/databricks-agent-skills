---
name: "databricks-jobs"
description: "Create and update Lakeflow Jobs: tasks, triggers, schedules, parameters, notifications, retries, timeouts, compute, and run-as. Diagnose failed, incorrect, or slow runs and run history. Use for passing results between tasks and task-value size limits, trigger recommendations, Lakeflow integrations, approved remediation plans, and document-processing workflows with native AI Function tasks for parsing, classification, or extraction."
compatibility: "Requires databricks CLI (>= v1.0.0)"
metadata:
  version: "0.3.2"
  cli_command_groups: "jobs"
parent: "databricks-core"
---

# Job Authoring Skill

For repairs needing disabled or skipped tasks, keep job settings. Body: `run_id`, `rerun_tasks`; with CLI `--json`, omit positional ID. List descendants or `rerun_dependent_tasks: true`; add `latest_repair_id` on later repairs.

Create and update Databricks jobs through the Databricks CLI or Python SDK. Use the workspace profile selected by the user for every command; load `databricks-core` for authentication and profile selection. Job settings live in the Jobs service:

- **Read**: `GET /api/2.2/jobs/get?job_id=<job_id>`; `settings` is the editable part. It is paginated: while the response has a `next_page_token`, fetch again with `page_token` and append each page's `tasks`, `job_clusters`, `environments`, and `parameters`.
- **Change**: `POST /api/2.2/jobs/update` (Step 3).
- **Rewrite**: Save a request body to a local JSON file, for example `job-reset.json`, containing `{"job_id": <job_id>, "new_settings": <complete settings>}`. Edit the local file, then run `databricks jobs reset --json @job-reset.json`. `reset` replaces everything, so start from all pages of the current settings and keep fields the user did not change.
- **Create**: `POST /api/2.2/jobs/create`; the response's `job_id` is the new job.

## Resolving Workspace Paths

**IMPORTANT** Before adding any workspace asset to a job, resolve the user's reference to its actual workspace path or ID through the relevant CLI commands or SDK. Verify a full path with `databricks workspace get-status <path>`; use `databricks workspace list <parent-path>` to resolve a name within its folder. If only a name is given and its folder or identity is ambiguous, ask the user. Use `databricks pipelines list-pipelines` or `databricks alerts list` for tasks requiring those IDs. Never guess a path or ID. SQL files must end in `.sql`, Python files in `.py`, and notebook paths must not end in an extension. SQL alert tasks require the numeric alert ID, never its UUID; pipeline tasks require the pipeline UUID.

## Editing an Existing Job

**You MUST follow every step below in order. Do NOT skip steps.**

### Step 1: Fetch Current Settings and Identify Changes

**IMPORTANT** Skip this step for newly created jobs.

Call `GET /api/2.2/jobs/get?job_id=<job_id>` to get the current job settings (its `settings`).

Parse the response and map the user's request to the specific job configuration fields that need to change.

### Step 2: Look Up Setting Field Names

Well-known fields that do **NOT** need lookup: `max_concurrent_runs`, `timeout_seconds`, `schedule`, `trigger`, `triggers`, `continuous`, `name`, `email_notifications`, `max_retries`, `retry_on_timeout`, `disable_auto_optimization`.

**Disabling retries on serverless compute — you MUST set both `max_retries: 0` and `disable_auto_optimization: true`.** On serverless, `max_retries: 0` alone does **not** stop retries: serverless auto-optimization keeps retrying transient failures (this is exactly what the "serverless auto-optimization" warning means). Conversely, `disable_auto_optimization: true` alone does not stop retries either — any non-zero `max_retries` still applies. So whenever the user asks to turn off / disable / stop retries on a serverless task, you MUST set both fields on that task.

For a `for_each_task`, set both fields on the **nested** task (`for_each_task.task`), **never** the outer task — the outer for-each task cannot carry retries at all, and `disable_auto_optimization` is a no-op there. Preserve the remaining task settings and, per Step 3, pass the FULL `tasks` array. Example — disable retries on a serverless for-each:

```json
{"tasks": [{"task_key": "my_for_each", "for_each_task": {"inputs": "[\"a\",\"b\"]", "task": {"task_key": "iteration", "notebook_task": {"notebook_path": "/Workspace/..."}, "max_retries": 0, "disable_auto_optimization": true}}}]}
```

**Scheduling / trigger configuration**: follow **Trigger & scheduling configuration** below.

### Step 3: Apply Update

For a few fields, call `POST /api/2.2/jobs/update` with `job_id` and `new_settings` holding **ONLY** those fields; for a larger change, rewrite the local reset request and run `databricks jobs reset --json @job-reset.json` (above).

- Each top-level key in `new_settings` **replaces** its value (no deep merge), so send a changed object (e.g. `trigger`) complete. `tasks` and `job_clusters` instead **merge** by `task_key` / `job_cluster_key`: send only the entries you add or change, each complete; entries you omit are kept.
- To **remove** a field, list it in `fields_to_remove`, a task or job cluster as `tasks/<task_key>` or `job_clusters/<job_cluster_key>` (omitting it from `tasks` keeps it). For example, to switch scheduling modes per the **Trigger & scheduling configuration** rule: `{"job_id": <job_id>, "new_settings": {"continuous": {"pause_status": "UNPAUSED"}}, "fields_to_remove": ["schedule", "trigger"]}`.

If the edit fails, show the full error message to the user. Do NOT retry automatically — wait for user guidance.

A read-back confirms the settings you saved, not that a task's target (pipeline, notebook, file, query) exists: say a target exists only if you looked it up in this session.

## Task Types

Each task type is documented in its own file. Read the matching file **before** writing that task's JSON — field names, required `environments` entries and the serverless-vs-classic rules differ per type and are not repeated anywhere else in this skill. Never author a task type from memory, and never substitute a different task type because its shape is already familiar. Every task type this skill supports is listed below; if a path is not in this table it does not exist, so never guess a sibling filename.

| File | Read it when |
| --- | --- |
| `tasks/notebook.md` | Running a workspace notebook, with or without parameters (`notebook_task`) |
| `tasks/alert.md` | Evaluating a SQL alert (`alert_task`) |
| `tasks/sql-file.md` | Running a `.sql` file from the workspace (`sql_task.file`) |
| `tasks/python-file.md` | Running a `.py` file as a Spark job (`spark_python_task`) |
| `tasks/sql-query.md` | Running a `.dbquery.ipynb` SQL query against a warehouse (`sql_task.file`) |
| `tasks/python-wheel.md` | Running a `.whl` package (`python_wheel_task`) |
| `tasks/pipeline.md` | Running a Spark Declarative Pipeline (`pipeline_task`) |
| `tasks/jar.md` | Running a `.jar` as a Spark job (`spark_jar_task`) |
| `tasks/dbt.md` | Running dbt commands against a warehouse (`dbt_task`) |
| `tasks/dashboard.md` | Refreshing and republishing an AI/BI dashboard (`dashboard_task`) |
| `tasks/condition.md` | Gating downstream tasks on a boolean comparison (`condition_task`) |
| `tasks/ai-function.md` | Creating, changing or explaining `ai_extract`, `ai_parse_document` or `ai_classify` tasks, including reprocessing. Read for advice-only questions too. Prefer `ai_function_task` over SQL/notebook/Python calls: parse files in a volume or table; extract/classify a table column |
## Trigger & scheduling configuration

For a single trigger using the legacy fields, pick one row below. The shape is the value of the named field within the job settings. Use the multiple-trigger guidance below when the user requests more than one trigger or the job already uses `triggers[]`. Do **NOT** search the docs for these shapes.

| User intent                                                                | Field                                                         | Payload shape                                                                                                                                                                                                                                          |
| -------------------------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Simple repeating interval ("every 2 hours", "once a day", "weekly")        | `trigger.periodic`                                            | `{"periodic": {"unit": "HOURS"\|"DAYS"\|"WEEKS", "interval": <N>}, "pause_status": "UNPAUSED"}`                                                                                                                                                        |
| Complex time-of-day ("every weekday at 9 AM", "1st and 15th of the month") | `schedule`                                                    | `{"quartz_cron_expression": "<quartz-expr>", "timezone_id": "<tz>", "pause_status": "UNPAUSED"}`                                                                                                                                                       |
| "Run when new files arrive at s3:// / abfss:// / gs:// …"                  | `trigger.file_arrival`                                        | `{"file_arrival": {"url": "<external-location-url>", "min_time_between_triggers_seconds": <seconds, min 60>, "wait_after_last_change_seconds": <seconds, min 60>}, "pause_status": "UNPAUSED"}`                                                        |
| "Run when table X is updated" / "when these tables change"                 | `trigger.table_update`                                        | `{"table_update": {"table_names": ["catalog.schema.table", ...], "condition": "ANY_UPDATED"\|"ALL_UPDATED", "min_time_between_triggers_seconds": <seconds, min 60>, "wait_after_last_change_seconds": <seconds, min 60>}, "pause_status": "UNPAUSED"}` |
| "Run continuously" / "always be running" / "stream forever"                | `continuous` (sibling of `trigger`, **NOT** nested inside it) | `{"pause_status": "UNPAUSED", "task_retry_mode": "NEVER"\|"ON_FAILURE"}` — a continuous job may also carry an optional `maintenance_window` sub-field (see the maintenance-window rule below)                                                                                                                                                                               |

**Prefer `trigger.periodic` over `schedule`** when the interval maps cleanly to hours, days, or weeks. Only fall back to `schedule` (Quartz cron) for complex time-based requirements (e.g., "every weekday at 9 AM", "on the 1st and 15th of each month").

**Rules**:

- The only required sub-fields are `interval`+`unit` (periodic), `url` (file_arrival), and `table_names` (table_update). Omit optional sub-fields unless the user specified them.
- `min_time_between_triggers_seconds` and `wait_after_last_change_seconds` have a **60-second minimum**. Reject smaller values and ask the user to revise.
- For `file_arrival.url`: the URL must already be a registered Unity Catalog external location. If the update fails because the location is not registered, surface the error to the user verbatim and ask them to register the external location first. Do **NOT** attempt to create storage credentials, external locations, or run any `CREATE STORAGE CREDENTIAL` / `CREATE EXTERNAL LOCATION` SQL — this skill only updates job settings.
- `table_names` entries must be fully qualified `catalog.schema.table`. If the user gives a bare name, ask for the full path.
- For `table_update` with multiple tables: default `condition` to `ALL_UPDATED` unless the user clearly wants "when _any_ of these changes" (then `ANY_UPDATED`). For a single table, omit `condition`.
- `continuous` is a top-level sibling of `trigger`, **NOT** nested inside it.
- `continuous.maintenance_window` is the weekly window during which Databricks may restart the continuously-running job for maintenance. It is a sub-field of `continuous`, so the job must be (or become) continuous to have one. Shape: `{"start_hour": <0-23>, "day_of_week": "MONDAY"\|"TUESDAY"\|"WEDNESDAY"\|"THURSDAY"\|"FRIDAY"\|"SATURDAY"\|"SUNDAY", "timezone_id": "<IANA tz, e.g. America/New_York>"}`. `day_of_week` is the uppercase weekday name (not a number) and `start_hour` is the whole hour 0–23 in `timezone_id`. **All three sub-fields are required and have no defaults — if the user leaves `start_hour`, `day_of_week`, or `timezone_id` unspecified, ask them for the missing value(s) rather than guessing.**
- When making a job with a `pipeline_task` continuous, offer a maintenance window in one question unless the user already decided. If they decline, leave it unset.
- The legacy top-level fields `schedule`, `trigger`, and `continuous` are mutually exclusive. When replacing one legacy mode with another, set the new field and clear the previous field(s) in the same edit:
  - `schedule`/`trigger` → `continuous`: set `continuous`, clear `schedule` and `trigger`
  - `continuous` → `schedule`/`trigger`: set the new field, clear `continuous`
  - `schedule` ↔ `trigger`: set the new field, clear the other

  Clear a field using your tool's generic field-removal mechanism, described in the Apply/Update step.

## Multiple triggers



The Multiple Triggers preview is enabled in this workspace. A job can have up to **5 triggers**, including paused triggers. A run starts when **any** active trigger fires (OR), subject to the job's concurrency and queue settings. A SQL condition filters a trigger firing. It does not add another firing event or express OR between triggers.

Use the top-level `triggers` array for multiple triggers, and keep using it when editing a job that already has it. Do not split the job or drop a requested trigger when the request fits this API. The array is supported by Jobs API **2.1+**, including the job-edit tool's API 2.2 path, not API 2.0.

- Each entry contains exactly one trigger type: `schedule`, `periodic`, `file_arrival`, `table_update`, or `continuous`. Other types require their own feature support.
- `pause_status` belongs on the array entry. For cron, `schedule` contains only `quartz_cron_expression` and `timezone_id`. For periodic, file arrival, and table update, place the type configuration directly on the entry, without a `trigger` wrapper.
- A continuous trigger cannot coexist with any other trigger, even if paused. Ask which mode the user wants instead of replacing it without agreement.
- Every write replaces the **entire array**. Keep each retained entry complete, including its existing pause status, SQL condition, and overrides, and apply only the requested changes. Do not send `trigger_details`, invent trigger IDs, or assume per-trigger CRUD.
- Choose `pause_status` independently for each trigger. A new trigger defaults to `UNPAUSED` unless the user requests it paused. Keeping an existing trigger paused does not pause the new trigger. Do not copy another entry's pause status onto it.
- When adding a trigger to a legacy job, convert its existing configuration into an array entry and append the new entry. Move the legacy `pause_status` and any `sql_condition` onto that entry. Preserve their values. Remove the old top-level `schedule`, `trigger`, and `continuous` via `fields_to_remove` on the same `jobs/update` call. Never send `triggers` alongside populated legacy fields.
- To remove all triggers, write `triggers: []`.

Example: a daily 09:00 UTC schedule **or** updates to `catalog.schema.orders`, on one job:

```json
{
  "triggers": [
    {
      "schedule": {
        "quartz_cron_expression": "0 0 9 * * ?",
        "timezone_id": "UTC"
      },
      "pause_status": "UNPAUSED"
    },
    {
      "table_update": { "table_names": ["catalog.schema.orders"] },
      "pause_status": "UNPAUSED"
    }
  ]
}
```

Use the table the user requested. System tables such as `system.lakeflow.jobs` require the separate Data Sharing table-update-trigger preview and table permissions. Multiple Triggers does not enable that support. If the API rejects preview eligibility, permissions, or limits, report the error without retrying with fewer triggers or changing workspace settings.

After saving, read the job back with `jobs/get`. Verify the requested triggers and their pause statuses. Report any mismatch.


## Dates relative to the run

Before writing or explaining a date relative to each run, such as yesterday or the previous hour, read `DATE_ARITHMETIC.md`.

## Task values

Before passing a result from one task to a later task, or answering how large a task value or a parameter reference to it can be, read `task-values.md`.

## SQL condition configuration

A **SQL condition** is a gate evaluated **after** a trigger or schedule fires and **before** a run is created: the run proceeds only if the condition is satisfied; otherwise no run starts. Use this section when the user asks to **add, change, or remove** a SQL condition on a job's schedule or trigger.

When the user needs help **writing or reviewing** the condition query itself ("only run my job when/if ..."), read `QUERY_PATTERNS.md` first — it has validated templates (upstream jobs, column updates, data quality, backlog size, all tables current, time windows, a catalog, date or threshold from a job parameter), job parameter rules, and how to pick the mode.

### Where a SQL condition attaches

A `sql_condition` lives inside the top-level `schedule` or `trigger` object for legacy jobs. There is at most one SQL condition per trigger. It filters that trigger's firing and cannot substitute for another trigger.



For jobs using `triggers[]`, the condition lives directly on the selected array entry, alongside the type configuration and `pause_status`, not inside `triggers[i].schedule` or `triggers[i].table_update`.


| Parent                   | Supported?                                   |
| ------------------------ | -------------------------------------------- |
| `schedule` (cron)        | Yes                                          |
| `trigger.periodic`       | Yes                                          |
| `trigger.file_arrival`   | Yes                                          |
| `trigger.table_update`   | Yes                                          |
| `trigger.model`          | Yes (model update triggers are a preview)    |
| `trigger.job_completion` | Yes                                          |
| `continuous`             | **No**. Tell the user this is not supported. |

If the job has no trigger yet, set one up first using the **Trigger & scheduling configuration** section, then attach the condition. Creating model update or job completion triggers is not covered; attach a condition only to an existing one.

### Payload shape

Choose the location from the job settings returned by `jobs/get`:

- **Legacy fields**: `schedule.sql_condition` or `trigger.sql_condition`.

- **Array-based jobs**: `triggers[i].sql_condition`, alongside that entry's type configuration and `pause_status`. Do not add a legacy `schedule` or `trigger` field alongside `triggers`.


The condition object has this shape:

```json
{
  "sql_condition": {
    "sql_query_id": "<uuid of a saved Databricks SQL query>",
    "warehouse_id": "<id of a SQL warehouse>",
    "trigger_mode": "QUERY_RETURNS_ROWS" | "RESULT_VALUE_CHANGES"
  }
}
```

Set `warehouse_id`, `trigger_mode` and exactly one of `sql_query_id` or `file`. Do **not** guess any of them — confirm the values with the user.

- `sql_query_id`: the ID (a UUID) of a **saved Databricks SQL query**. Inline SQL is not accepted. If the user already has a saved query, use its ID. If they paste a SQL string or only describe the check they want, **draft and save the query for them**: read `QUERY_PATTERNS.md` for validated templates, show the user the final SQL and the mode it needs, then create it with `databricks queries create --json '{"query": {"display_name": "<name>", "query_text": "<sql>", "warehouse_id": "<warehouse_id>"}}'` (requires user approval) — and use the returned `id`. The query runs in a **read-only** session (INSERT/UPDATE/DELETE/CREATE and other mutating statements are rejected). It can use named markers such as `:catalog`, which get the job's parameter values as text (see the parameter rules in `QUERY_PATTERNS.md`); `{{ }}` query parameters are rejected. If a marker would get no value at check time, for example because the job lacks that parameter, stop before saving anything: explain, propose a fix, ask for any value the user hasn't given, and wait for their reply.
- `file`: instead of a saved query, `"file": {"path": "/Workspace/..."}`, an absolute path to a `.sql` file with one statement, read at every check as the run-as identity. Markers work the same way.
- `warehouse_id`: a SQL warehouse the job's run-as identity can access. If the user does not specify one and none is configured, ask which warehouse to use.
- `trigger_mode`:
  - `QUERY_RETURNS_ROWS` — fires when the query returns **one or more rows** (zero rows ⇒ condition not met, no run). Map "only run if the check passes / there are matching rows / the count is above zero" to this mode. Put the check in `WHERE`/`HAVING` so a failing check returns **zero rows**; never write a bare boolean select like `SELECT count(*) > 100000 FROM t`, which returns a row whether the value is true or false and so always fires.
  - `RESULT_VALUE_CHANGES` — fires when the single result value **differs from the previous evaluation**. The query must return exactly **one row, one column**, and the cell must be under **1 MB**. The comparison is exact: **any** change fires (including decreases and reverts) and NULL counts as a value, so use a value that only moves when the event of interest happens. The **first evaluation only records a baseline and does NOT start a run** — runs begin on the next change after that. Map "only run when the value changes / when something is different from last time / when new data has landed" to this mode.
  - If the user is ambiguous, default to `QUERY_RETURNS_ROWS` and confirm before applying.

### Applying the change

`jobs/update` replaces each top-level key (e.g. `schedule`, `trigger`) with the full value you send; `jobs.reset` replaces all settings. Read the current settings first and choose the matching update path.


**Array-based jobs (`triggers[]`)**:

- **Add or change**: update `sql_condition` directly on the selected entry and send the **entire `triggers` array**. Preserve every entry's type configuration, pause state and any other SQL conditions. If the requested entry is ambiguous, ask which trigger to update.
- **Remove**: omit `sql_condition` from the selected entry and send the **entire `triggers` array**, preserving all other entries. Do not use `sql_condition: null` or clear the trigger itself.
- Do not write legacy `schedule`, `trigger` or `continuous` fields. Read back the job after saving and verify the selected condition and all preserved entries.


**Legacy jobs (top-level `schedule` or `trigger`)**:

- **Add or change** a condition: pass the **entire** parent `schedule` or `trigger` object — every sub-field you read via `jobs/get` (cron expression, timezone, periodic interval/unit, file-arrival URL, table names, pause status, etc.) **plus** the `sql_condition`. Sending only `sql_condition` would drop the rest of the schedule/trigger.
- **Remove** a condition: pass the **entire** parent `schedule`/`trigger` **without** the `sql_condition` key. `fields_to_remove` does not work for it — it removes only **top-level** fields, and `sql_condition` is nested. Re-sending the parent without it replaces the schedule/trigger with one that has no condition, leaving the trigger itself intact.

If the edit fails, or the condition later fails to evaluate, show the full error message to the user and do **NOT** retry automatically. To explain the cause, read the failure list in `QUERY_PATTERNS.md`.

## Job Cluster Compute (`new_cluster` / `job_clusters`)

A job cluster is classic compute defined inside the job: a task's `new_cluster`, or a shared `job_clusters` entry referenced by `job_cluster_key`.

1. When editing an existing job, read it with `databricks jobs get <job_id>` and reuse compatible existing cluster settings. For new compute, use the configuration the user supplied. Discover missing runtime or node-type choices with `databricks clusters spark-versions` and `databricks clusters list-node-types`.
2. Preserve the existing `policy_id` unless the user requests a change. For a new cluster, inspect permitted policies with `databricks cluster-policies list` and `databricks cluster-policies get <policy_id>`. Include any policy-family definition and overrides when interpreting the policy. Verify that its `cluster_type` rule permits jobs. Listing policies does not identify the workspace's default job policy; ask the user when the intended policy or required settings cannot be determined.
3. Set `policy_id` in `new_cluster` and satisfy its fixed values and constraints. Set `apply_policy_default_values: true` when omitted fields should use policy defaults; this does not supply unrelated workspace UI defaults. Do not invent a policy-validation endpoint or claim the proposed spec has been server-validated before submitting it.
4. Apply the complete changed task or shared cluster entry with `databricks jobs update --json @job-update.json`, where the local file contains `job_id` and `new_settings`. Preserve unrelated settings and keep server-side policy enforcement authoritative. If the request fails, report the full error and wait for user guidance; never bypass the policy or retry automatically.

## Dependency mode

Use dependency mode for eligible classic all-purpose compute and job clusters. For creates, use
`clusterSource: UI` for all-purpose compute and `clusterSource: JOB` for a job cluster. For an
eligible new job cluster used only by supported Python tasks, select Auto unless the user requests
a different mode. Auto prefers Environments and falls back to Cluster libraries when the
configuration is incompatible. If any task using the job cluster is a JAR task (`spark_jar_task`),
select Cluster libraries explicitly instead.

For a job cluster, set the selected mode in `new_cluster.dependency_mode` (including a shared
`job_clusters[].new_cluster`). The public API uses these values:

| User choice | API value | Behavior |
| --- | --- | --- |
| Auto | `DEPENDENCY_MODE_AUTO` | Resolves to Environments unless the config has `init_scripts`, `spark_env_vars`, or `docker_image`; with any of those fields, resolves to Cluster libraries. |
| Environments | `DEPENDENCY_MODE_ENVIRONMENTS` | Uses notebook-level base environments and dependencies. |
| Cluster libraries | `DEPENDENCY_MODE_CLUSTER_LIBRARIES` | Uses classic compute-scoped libraries, init scripts, and Docker. |

Apply these constraints:

- Never send `DEPENDENCY_MODE_UNSPECIFIED`. Omit `dependency_mode` when no mode should be set.
- Send `DEPENDENCY_MODE_AUTO` unchanged and let the server resolve it. Do not replace Auto with a
  concrete mode client-side.
- Set any explicit dependency mode only on Databricks Runtime 19 or above with Standard access
  mode (`USER_ISOLATION` or `DATA_SECURITY_MODE_STANDARD`). On an older runtime or another access
  mode, stop and explain the incompatibility. Continue only after the user explicitly chooses a
  supported configuration or accepts running without the requested mode. Explicitly setting Cluster
  libraries is also unsupported in these configurations.
- Set Environments only without init scripts, Spark environment variables, or Docker. Ordinary
  `spark_conf` entries are compatible.
- When a create or edit will resolve to Environments—including Auto resolving to Environments—tell
  the user that any attached or policy-installed cluster libraries remain configured but are not
  installed while Environments mode is effective. This is informational; do not block the operation
  or require the libraries to be removed.
- Use Auto or Environments only when every task attached to a job cluster is a supported Python
  workload. `%scala` and R are unsupported. For a JAR task (`spark_jar_task`), pass
  `DEPENDENCY_MODE_CLUSTER_LIBRARIES` explicitly; never use Auto or Environments for that job
  cluster.
- For create, inspect the selected cluster configuration and policy before setting the mode. For an
  eligible job cluster used only by supported Python tasks, pass `DEPENDENCY_MODE_AUTO` by default.
  For existing all-purpose compute, preserve its mode when the user did not request a change.
- When a job cluster resolves to Environments, do not add task libraries. Put dependencies in a job
  environment and set `environment_key` when the task type requires it.
- For edit, read the configured mode and compatibility settings from the job's `new_cluster` or
  shared `job_clusters` entry. For a materialized cluster, `databricks clusters get <cluster_id>`
  returns its state and `spec` contains the latest user-specified settings; inspect installed libraries
  separately with `databricks libraries cluster-status <cluster_id>`. Do not invent an effective
  dependency mode or library count when the public response does not supply it.
- Never silently remove an incompatible setting to enable Environments. Explain the conflict and
  change or remove it only when the user explicitly requests that change.
- Keep server policy enforcement authoritative. Show the proposed change and obtain any required
  user approval before applying it. Report policy errors and wait for guidance; never bypass a policy.

Switching from Environments to Cluster libraries keeps notebook environment selections but makes
them inactive. Switching back to Environments reactivates them.

## Reuse Existing Configuration

For existing jobs, read settings first. Reuse compatible compute, environments, warehouses, and shared settings; discover only missing replacements (`warehouses list`, `clusters list`).

## Task Prerequisites

Read the task guide first. Check current docs only for compute/runtime or environment compatibility left unresolved by it and existing settings. A new task type alone needs no docs search.

## Related skills

- [intelligent-document-processing](references/intelligent-document-processing.md) — Plan and operate document-processing workflows with parsing, classification, extraction, and review.
- [job-run-diagnosis](references/job-run-diagnosis.md) — Load before investigating failed, slow, or incorrect runs, successful-run correctness, or patterns in run history.
- [lakeflow-integrations](references/lakeflow-integrations.md) — Build custom job tasks that call, wait on, or notify external systems.
- [recommend-trigger](references/recommend-trigger.md) — Recommend how a job should start from its tasks and data dependencies.
