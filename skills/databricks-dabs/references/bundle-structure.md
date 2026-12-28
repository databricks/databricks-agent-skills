# Write Declarative Automation Bundles

## Bundle Structure

```
project/
├── databricks.yml           # Main config + targets
├── resources/               # Resource definitions (one YAML file per resource)
│   ├── my_job.job.yml
│   ├── my_pipeline.pipeline.yml
│   └── my_dashboard.dashboard.yml
└── src/                     # Code/dashboard files
    ├── notebook.py
    └── pipeline.py
```

**Resource file naming convention**: `<name>.<resource_type>.yml` (e.g., `my_job.job.yml`, `my_pipeline.pipeline.yml`, `my_dashboard.dashboard.yml`)

## Main Configuration (databricks.yml)

```yaml
bundle:
  name: project-name

include:
  - resources/*.yml

variables:
  catalog:
    default: 'default_catalog'
  schema:
    default: 'default_schema'
  warehouse_id:
    lookup:
      warehouse: 'Shared SQL Warehouse'

targets:
  dev:
    default: true
    mode: development
    workspace:
      profile: dev-profile
    variables:
      catalog: 'dev_catalog'
      schema: 'dev_schema'

  prod:
    mode: production
    workspace:
      profile: prod-profile
    variables:
      catalog: 'prod_catalog'
      schema: 'prod_schema'
```

## Path Resolution

**Critical**: Paths depend on file location:

| File Location            | Path Format  | Example                       |
| ------------------------ | ------------ | ----------------------------- |
| `resources/*.yml`        | `../src/...` | `../src/dashboards/file.json` |
| `databricks.yml` targets | `./src/...`  | `./src/dashboards/file.json`  |

**Why**: `resources/` files are one level deep, so use `../` to reach bundle root. `databricks.yml` is at root, so use `./`

## Dashboard Resources

**Support for dataset_catalog and dataset_schema parameters added in Databricks CLI 0.281.0 (January 2026)**

```yaml
resources:
  dashboards:
    dashboard_name:
      display_name: 'Dashboard Title'
      file_path: ../src/dashboards/dashboard.lvdash.json
      warehouse_id: ${var.warehouse_id}
      dataset_catalog: ${var.catalog}
      dataset_schema: ${var.schema}
```

## Jobs Resources

```yaml
resources:
  jobs:
    job_name:
      name: 'Job Name'
      tasks:
        - task_key: 'main_task'
          notebook_task:
            notebook_path: ../src/notebooks/main.ipynb
          new_cluster:
            spark_version: '17.3.x-scala2.13'
            node_type_id: 'i3.xlarge'
            num_workers: 2
      schedule:
        quartz_cron_expression: '0 0 9 * * ?'
        timezone_id: 'America/Los_Angeles'
```

### Job Resource (Shared Classic Cluster)

When multiple tasks should reuse the same cluster, declare it once under `job_clusters` and reference it via `job_cluster_key`:

```yaml
resources:
  jobs:
    sample_job:
      name: sample_job
      tasks:
        - task_key: notebook_task
          notebook_task:
            notebook_path: ../src/sample_notebook.ipynb
          job_cluster_key: job_cluster
          libraries:
            - whl: ../dist/*.whl

        - task_key: main_task
          depends_on:
            - task_key: notebook_task
          python_wheel_task:
            package_name: my_project
            entry_point: main
          job_cluster_key: job_cluster
          libraries:
            - whl: ../dist/*.whl

      job_clusters:
        - job_cluster_key: job_cluster
          new_cluster:
            spark_version: 16.4.x-scala2.12
            node_type_id: i3.xlarge
            data_security_mode: SINGLE_USER
            autoscale:
              min_workers: 1
              max_workers: 4
```

### JAR Job on Serverless

A serverless job gets a JAR only from its environment's `java_dependencies`, and the CLI does not upload a local path there. So a JAR job on serverless compute, with a local JAR that is built or prebuilt, Scala or Java, needs three parts that agree:

1. `workspace.artifact_path` is where `bundle deploy` uploads the JAR. The default, a folder in the bundle's workspace path, works on serverless. When the JAR must go to a Unity Catalog volume, set a folder of that volume, with its own folder for each bundle and target (and for each workspace, when several workspaces deploy the same target into one volume): each deploy deletes the earlier artifacts in that folder, so bundles that share one folder delete each other's JARs.
2. An `artifacts` entry lists the JAR under `files`, so `bundle deploy` uploads it. Add `build` (the command that makes the JAR) only when the bundle builds it. If the bundle has no `artifacts` block yet and builds a Python wheel from `setup.py`, also add that wheel as an artifact: with any `artifacts` block, the CLI stops building it automatically.
3. The job environment's `java_dependencies` points at the **uploaded** copy: `${workspace.artifact_path}/.internal/<jar file name>`.

```yaml
workspace:
  # only when the JAR must go to a volume; the default is a workspace folder
  artifact_path: /Volumes/<catalog>/<schema>/<volume>/${bundle.name}/${bundle.target}

artifacts:
  <artifact_key>:
    # build: <command that makes the JAR>   # only when the bundle builds it
    files:
      - source: <local path of the JAR>

resources:
  jobs:
    <job_key>:
      name: <job name>
      tasks:
        - task_key: <task_key>
          spark_jar_task:
            main_class_name: <main class>
          environment_key: default
      environments:
        - environment_key: default
          spec:
            environment_version: '4'
            java_dependencies:
              - ${workspace.artifact_path}/.internal/<jar file name>
```

- Never put the local JAR path in `java_dependencies`. The CLI uploads local paths in a task's `libraries` (for example `- jar: <local path>` on a classic job cluster) and in an environment's `dependencies`, but not in `java_dependencies`, so the job would reference a file that is not in the workspace.
- `workspace.artifact_path` applies to every local file the bundle uploads, also to the `libraries` of classic tasks. Before you move it to a volume, make sure that the compute of those tasks can read the volume.
- A JAR that is already in a volume or a workspace folder, outside the bundle's artifact folder, needs none of this: put its path in `java_dependencies` directly, with no `artifacts` entry. An `artifacts` file source is a local path, so a `/Volumes` path there fails with `no matching files`. Never point at a JAR in the artifact folder that the bundle no longer uploads: the next deploy deletes it.
- `bundle validate` and `bundle deploy` check that the artifact volume exists, also when the same bundle defines that volume. If validate fails only for that, say so: the rest of the configuration is right, but the volume must exist before the first deploy. A volume that the bundle defines must be deployed first, with another artifact path.
- When each user deploys their own copy of a target (`mode: development`, or any target that keeps the default `root_path` in the user's home folder), a `/Volumes` artifact path must contain the user, so that users don't share a folder: add `${workspace.current_user.userName}` to it (`short_name` can be the same for two users in different email domains).

## Registered Model Resources

```yaml
resources:
  registered_models:
    customer_churn:
      name: '${var.catalog}.${var.schema}.customer_churn_model'
      description: 'Customer churn prediction model'
```

## Volume Resources

```yaml
resources:
  volumes:
    my_volume:
      catalog_name: ${var.catalog}
      schema_name: ${var.schema}
      name: 'volume_name'
      volume_type: 'MANAGED'
```

**Volumes use `grants` not `permissions`** — different format from other resources.

## Apps Resources

**Apps resource support added in Databricks CLI 0.239.0 (January 2025)**

Apps have minimal configuration — environment variables are defined in `app.yaml` in the source directory, NOT in databricks.yml.

Databricks App names are workspace-global and limited to 30 characters. DABs development mode does not automatically prefix an App name with the current developer, so a shared-development default should combine a recognizable app prefix with `${workspace.current_user.domain_friendly_name}`. This substitution requires Databricks CLI 0.270.0 or later; with an older CLI, omit the default and require each developer to set `app_name` explicitly.

### Generate from Existing App (Recommended)

```bash
databricks bundle generate app --existing-app-name my-app --key my_app --profile DEFAULT
```

### Manual Configuration

**databricks.yml:**

```yaml
variables:
  app_name:
    description: 'App name: lowercase letters, digits, and hyphens; maximum 30 characters'
    default: my-app-${workspace.current_user.domain_friendly_name}

targets:
  dev:
    default: true
    mode: development

  prod:
    mode: production
    workspace:
      root_path: /Workspace/Shared/.bundle/${bundle.name}/${bundle.target}
    variables:
      app_name: my-app
```

**resources/my_app.app.yml:**

```yaml
resources:
  apps:
    my_app:
      name: ${var.app_name}
      description: 'My application'
      source_code_path: ../src/app
```

The default separates apps and developers that share a workspace. Production replaces it with a stable name that does not depend on the deployer.

Keep the prefix short: the full name is the prefix, a hyphen, and the developer's `domain_friendly_name`. If the resolved name exceeds 30 characters, shorten the prefix in the committed default (`sales-dash-${workspace.current_user.domain_friendly_name}` becomes `sales-${workspace.current_user.domain_friendly_name}`). The length check covers only the developer who runs it. A teammate with a longer name sees the same overlength name and repairs the committed default the same way, so size the prefix for the longest teammate name you know. Never truncate, abbreviate, or hardcode the developer's name: two cut names can be the same, and a hardcoded name becomes every developer's name.

Only when no prefix fits (the developer's name alone is 29 characters or more), when two developers' names normalize to the same `domain_friendly_name`, or when multiple non-production targets for the same app share a workspace, persist a distinct value locally. Do not commit this file:

**`.databricks/bundle/<target>/variable-overrides.json`:**

```json
{
  "app_name": "sales-stg-<distinct-id>"
}
```

For the `dev` target above, replace `<target>` with `dev`. Use the active target name for any other target. Replace `<distinct-id>` with a short value that no teammate uses. Do not copy or cut your name into it.

The persistent override applies to later validate, deploy, run, and lifecycle commands for that target. A one-off `--var='app_name=sales-stg-<distinct-id>'` takes precedence when needed.

Keep the complete value within 30 characters. Do not use `${workspace.current_user.short_name}` because it can contain underscores, which App names do not allow. `${bundle.target}` alone does not separate developers using the same target. `databricks bundle validate` does not reject every invalid App name, including names with underscores, so successful validation does not prove that the name will deploy.

**src/app/app.yaml:**

```yaml
command:
  - 'python'
  - 'dash_app.py'

env:
  - name: USE_MOCK_BACKEND
    value: 'false'
  - name: DATABRICKS_WAREHOUSE_ID
    value: 'your-warehouse-id'
  - name: DATABRICKS_CATALOG
    value: 'main'
  - name: DATABRICKS_SCHEMA
    value: 'my_schema'
```

| Aspect               | Apps                              | Other Resources                    |
| -------------------- | --------------------------------- | ---------------------------------- |
| **Environment vars** | In `app.yaml` (source dir)        | In databricks.yml or resource file |
| **Configuration**    | Minimal (name, description, path) | Extensive (tasks, clusters, etc.)  |
| **Source path**      | Points to app directory           | Points to specific files           |

**Important**: When source code is in project root (not src/app), use `source_code_path: ..` in the resource file.

## Generate Configuration for Existing Resources

```bash
databricks bundle generate job --existing-job-id <job-id>
databricks bundle generate pipeline --existing-pipeline-id <pipeline-id>
databricks bundle generate dashboard --existing-id <dashboard-id>
databricks bundle generate app --existing-app-name <app-name>
```

Deploying generated YAML without a bind creates a second resource. To move the existing resource into the bundle instead, keeping its ID, read `references/migrate-existing-resource/index.md` first.

## Other Resources

DABs supports schemas, models, experiments, clusters, warehouses, etc. Use `databricks bundle schema` to inspect schemas.

## Substitutions

Substitutions are resolved at deploy time and are usable in any string field across `databricks.yml`, resource files, and variable defaults.

| Substitution                            | Resolves to                                            |
| --------------------------------------- | ------------------------------------------------------ |
| `${var.my_variable}`                    | User-defined variable from `variables:` block          |
| `${bundle.name}`                        | The bundle's `bundle.name`                             |
| `${bundle.target}`                      | The active target (`dev`, `staging`, `prod`, …)        |
| `${workspace.current_user.userName}`    | Deployer's email                                       |
| `${workspace.current_user.short_name}`  | Deployer's short name (handle before `@`)              |
| `${workspace.current_user.domain_friendly_name}` | Deployer identity normalized for DNS-compatible resource names |
| `${workspace.file_path}`                | Bundle's workspace file path                           |
| `${resources.jobs.<key>.id}`            | ID of another job in the same bundle                   |
| `${resources.pipelines.<key>.id}`       | ID of another pipeline in the same bundle              |

Variables themselves are declared in `databricks.yml` (with optional `default:` or `lookup:`) and overridden per target.

## Key Principles

1. **Path resolution**: `../src/` in resources/\*.yml, `./src/` in databricks.yml
2. **Variables**: Parameterize catalog, schema, warehouse
3. **Mode**: `development` for dev/staging, `production` for prod
4. **Groups**: Use `"users"` for all workspace users
