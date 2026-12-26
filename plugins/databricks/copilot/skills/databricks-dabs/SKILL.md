---
name: databricks-dabs
description: 'Create, configure, validate, deploy, run, and manage Declarative Automation Bundles (DABs, formerly Databricks Asset Bundles). Use when working with Databricks resources via DABs including dashboards, jobs, pipelines, alerts, volumes, and apps. Use whenever you read or edit a databricks.yml or a job, pipeline, or app it defines (job parameters and dynamic value references such as `{{job.start_time}}`, run_as, libraries and private wheels, lifecycle settings), or fix bundle validate or deploy errors (for example resource name conflicts between users in a shared workspace).'
metadata:
  version: "0.0.5"
  cli_command_groups: "bundle"
  project_files: "databricks.yml, databricks.yaml, bundle.yml, bundle.yaml, resources/*.yml, resources/*.yaml"
---

# Declarative Automation Bundles (DABs)

Use this skill for any bundle-related request including creating, configuring, validating, deploying, running, and managing Databricks resources through DABs.

## Reference Documentation

The following reference files provide detailed guidance for specific bundle tasks:

- **[Bundle Structure](references/bundle-structure.md)** - Bundle structure, databricks.yml configuration, resource definitions, path resolution, variables, and multi-environment targets
- **[SDP Pipelines](references/sdp-pipelines.md)** - Spark Declarative Pipeline configurations for DABs
- **[SQL Alerts](references/alerts.md)** - SQL Alert schemas and configuration (critical - API differs from other resources)
- **[Deploy and Run](references/deploy-and-run.md)** - Validation, deployment, running resources, monitoring logs, and troubleshooting common issues
- **[Move an Existing Resource into a Bundle](references/migrate-existing-resource/index.md)** - Move an existing workspace resource into a bundle, an existing one or a new one, and a target. The index names the supported types and the files to read for each.
- **[Resource Permissions](references/resource-permissions.md)** - Permission levels and access control for bundle resources, per-resource-type levels, grants vs permissions
- **[Private Wheels](references/private-wheels.md)** - Download a package from a private index, keep its token off the command line, and reference its wheel from the job

## When to Use This Skill

Load this skill for any request involving:

- Creating new bundle projects or resources
- Configuring databricks.yml or resource YAML files
- Setting up multi-environment deployments (dev/prod targets)
- Deploying or running bundle resources
- Managing permissions for bundle resources
- Troubleshooting bundle validation or deployment errors
- Working with specific resource types (dashboards, jobs, pipelines, alerts, volumes, apps)

## General Guidelines

1. **Always validate after configuration changes** - Use `bundle validate --strict --target <target>` after any change
2. **Use reference documentation** - Consult the appropriate reference file for detailed patterns and examples
3. **Follow naming conventions** - Resource files should use `<name>.<resource_type>.yml` format
4. **Path resolution is critical** - Paths differ based on file location (see Bundle Structure reference)
5. **Preserve existing structure** - Keep user comments and structure when editing YAML files
6. **Use variables** - Parameterize catalog, schema, and warehouse for multi-environment support
7. **Namespace App names** - App names are workspace-global and limited to 30 characters. With Databricks CLI 0.270.0 or later, shared-development defaults should be a short app prefix plus the whole `${workspace.current_user.domain_friendly_name}`; override production with a stable name. When the name is too long, shorten the prefix, never the developer's name. On older CLI versions, require an explicit `app_name` value instead
8. **Jobs and pipelines: load `databricks-serverless` first** - Before you write a job or pipeline resource, load the `databricks-serverless` skill: it decides each task's compute and the job's `performance_target`, which this skill does not cover. For task types, triggers and schedules, also load `databricks-jobs`

## Settings That Are Easy to Get Wrong

- **Run one job as a group.** Set `run_as: {group_name: <group>}` in that job's own definition (`resources.jobs.<key>.run_as`). Since CLI 1.20.0, the top-level and target `run_as` also accept `group_name`, for jobs and pipelines. Tell the user what `bundle validate` can't check: the group must be an account group assigned to the workspace (not a workspace-local group, `admins`, `users`, or `account users`), the deploying user must be a member of it or, for a group used for exclusive access, have the Assume permission on it. A bundle deploys to the deploying user's home folder by default, which the group cannot read, so set `workspace.root_path` to a shared folder that the group can view. Changing `workspace.root_path` on a target that is already deployed can make the next deploy miss the existing state and create new resources, so set it before the first deploy. The group also needs access to everything the job uses, such as its files.
- **Shift a date in a job or task parameter.** Dynamic value references support date arithmetic: `{{(job.start_time - 1.day).iso_date}}` is the day before the run started. Use any time reference (`job.start_time`, `job.trigger.time`) and `minutes`, `hours`, `days`, `weeks`, `months`, or `years`. Put the expression in the parameter value; no extra task or notebook code is needed. It is an admin-managed beta ("Math in Parameters"), so say that an admin may need to turn it on.
- **Protect or start a resource on deploy.** `lifecycle.prevent_destroy: true` makes `bundle destroy`, and any deploy that would delete or recreate the resource, fail. It does not stop deletion in the UI or API. `lifecycle.started: true` deploys an app, cluster, or SQL warehouse running. Tell the user the deletion limit.
- **Remove a set field from a deployed resource.** The direct deployment engine (the only engine since CLI 1.20.0) resets a field that you delete from the config to the resource's default on the next deploy, for example no `timeout_seconds` or one concurrent run. The Terraform engine left the deployed value as it was. A value that is "already set in the workspace" stays only while the config sets it. Before you delete a set field, tell the user that the next deploy resets it, and keep it unless they want the default.
- **Use a package from a private index.** Follow [Private Wheels](references/private-wheels.md): download the wheel with the token in `PIP_INDEX_URL`, then reference it from the job.
- **Run a JAR on serverless.** Read [JAR Job on Serverless](references/bundle-structure.md#jar-job-on-serverless) first: for a local JAR, `java_dependencies` must name the uploaded copy (`${workspace.artifact_path}/.internal/<jar>`) with an `artifacts` entry for the JAR, never a local path.
- **Run an init script on a job cluster.** On standard access mode (`data_security_mode: USER_ISOLATION`), workspace files are not supported as init scripts, and DBFS init scripts are end-of-life. Set `init_scripts: [{volumes: {destination: /Volumes/<catalog>/<schema>/<volume>/<path>/<script>.sh}}]` on the cluster (DBR 13.3 LTS or later). `bundle deploy` does not copy the script to a volume, so tell the user to upload it (`databricks fs cp ./<script>.sh dbfs:/Volumes/<catalog>/<schema>/<volume>/<path>/`). Also tell them that a user with `MANAGE ALLOWLIST` must add the path to the Unity Catalog allowlist, or the cluster cannot run it.

## Required App Completion Contract

Before validating any bundle that creates or changes an App, re-read the final bundle YAML and confirm all of the following structural requirements:

- Each App resource uses a dedicated name variable, such as `name: ${var.app_name}`, while preserving an existing equivalent variable when present.
- For Databricks CLI 0.270.0 or later, each App name variable defaults to a recognizable App prefix plus `${workspace.current_user.domain_friendly_name}` for development, and the production target overrides it with a stable name. On older CLI versions, App name variables have no default and each developer must provide values.
- No development App name uses `${workspace.current_user.short_name}`, `${workspace.current_user.id}`, `${workspace.current_user.userName}`, a bare `${bundle.target}`, or a hardcoded value.

Only after this check, run `databricks bundle validate --strict --target <target> --output json` and inspect each resolved `resources.apps.<key>.name`. Each name must contain only lowercase letters, digits, and hyphens and be at most 30 characters. Other developers' names can be longer than yours, so keep the prefix short (for example `sales-`, not `sales-dashboard-`).

If a resolved name is longer than 30 characters, shorten the prefix in the committed default (for example `sales-dash-${workspace.current_user.domain_friendly_name}` becomes `sales-${workspace.current_user.domain_friendly_name}`) and validate again. The prefix, without its hyphen, can have at most 29 minus the length of the resolved `workspace.current_user.domain_friendly_name`. This budget covers only the developer who runs the check. A teammate whose name is longer repairs the committed default the same way, and the shorter prefix then applies to everyone. Never truncate, abbreviate, or hardcode the developer's name in the YAML: a cut name can match a teammate's cut name, so the collision comes back.

Use the uncommitted `.databricks/bundle/<target>/variable-overrides.json` file only when no prefix fits (the developer's name alone is 29 characters or more), when two developers' names normalize to the same `domain_friendly_name`, or when multiple non-production targets of the same app share a workspace. In an override, use a short distinct value that does not copy or cut your name. Successful validation alone does not satisfy this contract because validation does not catch every invalid or non-namespaced App name.

## Documentation

- [Declarative Automation Bundles](https://docs.databricks.com/dev-tools/bundles/)
- [Bundle Examples Repository](https://github.com/databricks/bundle-examples) - official end-to-end example bundles (jobs, pipelines, dashboards, apps, and more); use as working references for patterns not covered by the reference files above
