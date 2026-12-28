# Job rules for moving a job into a bundle

Use these rules with `references/migrate-existing-resource/core.md`. `references/migrate-existing-resource/index.md` names this file as the job's type file.

## Preserve

Preserve the job's ID, schedule, run identity, permissions, Git references, and original source files. Its name may change only by the development-mode prefix under "Checks before approval". Keep referenced jobs, pipelines, tables, and warehouses external.

## Ownership check

Read the live job. A job that a bundle has deployed has `deployment` with `kind: BUNDLE` and a `metadata_file_path` in its settings. The owner is the bundle and target that this path belongs to.

## Export

Export with `databricks bundle generate job --existing-job-id <id> --key <key> --config-only --config-dir $work -t <target>`. If the CLI rejects `--config-only` as an unknown flag, stop: tell the user that the move needs Databricks CLI 1.33.0 or later, and that `databricks-core` says how to upgrade it. Never fall back to ordinary generation. Read `$work/<key>.job.yml`. This YAML keeps original workspace paths; generation must not download sources or bind. The current CLI may warn that the generated file outside the bundle is not included. That warning is expected; handle the final include separately.

## Sources

1. Walk every task, including nested `for_each_task` bodies, libraries, and environments. Follow imports, `%run`, `dbutils.notebook.run`, and requirements files. Keep Git-backed tasks in Git; inspect workspace overrides separately.
2. Copy required sources, preserving notebook format and language. Copying an existing notebook into the bundle is allowed. If the migration needs a notebook authored without an existing source, stop and describe the move instead.
3. If the job has `git_source`, the CLI translates none of its paths: rewrite none, keep each workspace-source task's absolute path, and list its files as External.

## Checks before approval

The chosen target's presets in its baseline must not change the job's schedule or concurrency, such as a trigger pause status where the job YAML leaves `pause_status` unset. If the chosen target uses `mode: development` and its configured `presets.name_prefix` is unset or empty before the CLI applies defaults, the CLI supplies the default `[dev <user>] ` prefix. The only allowed name change is adding exactly that prefix to the live name. Development mode also adds `dev` with the deploying user's short name to the target's `presets.tags`, unless they set `dev`. In any mode, the deploy gives the job each `presets.tags` entry whose tag on the job is unset or empty. Before approval, show the live and expected resolved names and tags, and tell the user what deploying to this target changes: the prefix when it applies, and each tag it adds. Stop for any other preset change to the job's name, schedule, or concurrency. If the job YAML leaves `run_as` unset and the chosen target's baseline has a top-level `run_as`, the bundle gives it to the job, so that identity must be the live job's effective run-as. If neither sets `run_as`, the job keeps running as its owner, so the proposal must not change its `IS_OWNER`.

## Checks after the writes

In the isolated copy and in the validation right after the writes, the job must keep its schedule, approved name (including only the disclosed development prefix), concurrency, and run identity, and gain only the disclosed preset tags. Its resolved `run_as` must be the live job's effective run-as, or stay unset when neither the job YAML nor the baseline sets one.

## Plan and read-back

The plan key is `jobs.<key>`. The plan confirms the binding when the job's entry is not a create and its `remote_state.job_id` is the existing ID. After the deploy, read back the job and verify task paths, settings, and permissions.
