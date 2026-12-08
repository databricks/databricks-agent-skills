# Pipeline Settings Reference

Field reference for pipeline settings. Any field from the Databricks Pipelines API is accepted and validated by the API itself. `databricks pipelines update` replaces the whole spec and resets omitted fields. Build the update from `databricks pipelines get <pipeline-id>`: the fields of its `spec` go at the top level of the request, together with `parameters` and `run_as` when they are set. Before you send it, show the user the diff between the current and the proposed settings and get their confirmation. In a bundle, edit the pipeline resource instead.

## Unit testing requirements

To run **unit tests** (`TestPipeline` / the `test_spark` fixture), the pipeline must satisfy both requirements:

- **DBR 18.1 or later** — earlier runtimes do not ship `pyspark.pipelines.testing`. Both the `current` and `preview` channels meet this, so never tell the user to switch channels for unit testing.
- **`continuous: false`** (triggered mode) — unit testing does not support continuous pipelines. If the spec is already `continuous: false` but the pipeline still runs continuously, tell the user to **pause** its continuous schedule and **cancel the run it already started**. Do NOT suggest deleting the schedule. See [continuous-pipeline](continuous-pipeline.md).

## String Fields

| Field              | Description                                                                                                                                                                                                           |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`             | Friendly display name for the pipeline. Must be unique within the workspace.                                                                                                                                          |
| `channel`          | Release channel. Default: `"current"`. Values: `"current"` (current runtime version) or `"preview"` (pre-release, for testing upcoming runtime changes).                                                              |
| `catalog`          | Unity Catalog catalog to publish data to. If `schema` is also set, tables publish to `catalog.schema.table`. Note that it is not possible to switch between Hive Metastore and Unity Catalog after pipeline creation. |
| `schema`           | Default schema (database) where tables are read from or published to. Preferred over `target` for new pipelines.                                                                                                      |
| `root_path`        | Workspace root directory for the pipeline (e.g. `"/Workspace/Users/user/my-pipeline"`). Used as the base for editing and added to `sys.path` for Python execution.                                                    |
| `budget_policy_id` | ID of the serverless usage policy for this pipeline. Only applicable to serverless pipelines.                                                                                                                         |
| `edition`          | Pipeline product edition. Default: `"ADVANCED"`. Values: `"CORE"` (streaming ingest), `"PRO"` (streaming ingest + CDC), `"ADVANCED"` (streaming ingest + CDC + expectations for data quality).                        |
| `storage`          | DBFS or cloud storage location for storing output data and metadata. Only relevant for Hive Metastore pipelines. **Cannot be changed after pipeline creation — do not modify.**                                       |
| `target`           | **Legacy** — use `schema` instead. Target schema for publishing tables (Hive Metastore only).                                                                                                                         |

## Boolean Fields

| Field        | Default | Description                                                                                                                                                                                                                         |
| ------------ | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `photon`     | `false` | Enable Photon for accelerated query execution.                                                                                                                                                                                      |
| `serverless` | `true`  | Use serverless compute. Default for new pipelines. When enabled, Databricks manages cluster provisioning automatically — `clusters` cannot be set alongside `serverless: true`.                                                     |
| `continuous` | `false` | Run the pipeline continuously (always-on) vs. triggered (on-demand). Continuous mode keeps clusters running and processes data as it arrives; triggered mode shuts down after each update. Replaces the deprecated `trigger` field. **Legacy mechanism — do NOT set this to `true` to make a pipeline continuous**; create a backing continuous schedule instead (read [continuous-pipeline](continuous-pipeline.md)). Existing pipelines may still have `continuous: true`, and it remains valid — setting it back to `false` is the correct way to make such a pipeline triggered. |

| `allow_duplicate_names` | `false` | Allow multiple pipelines to share the same name. When `false`, deployment fails if the name conflicts with that of another pipeline. |

## Complex Fields.

### `clusters` (array of objects)

Cluster configuration for the pipeline. Each entry defines a cluster profile.

```yaml
clusters:
  - label: 'default'
    autoscale:
      min_workers: 1
      max_workers: 5
      mode: 'ENHANCED'
  - label: 'maintenance'
    num_workers: 1
```

- `label`: Cluster profile name. Standard values: `"default"` (applies to both update and maintenance clusters), `"updates"` (update cluster only), `"maintenance"` (maintenance cluster only). Custom labels are also supported.
- `autoscale`: Auto-scaling config with `min_workers`, `max_workers`, and optional `mode`.
- `num_workers`: Fixed worker count (mutually exclusive with `autoscale`).
- Additional cluster attributes (node types, spark conf, etc.) can be nested per cluster.

### `configuration` (object — string-to-string map)

Spark and pipeline configuration key-value pairs.

```yaml
configuration:
  spark.databricks.delta.preview.enabled: 'true'
  pipelines.trigger.interval: '1 hour'
```

All keys and values must be strings.

### `notifications` (array of objects)

Alert notifications for pipeline events.

```yaml
notifications:
  - alerts:
      - 'on-update-failure'
      - 'on-update-fatal-failure'
    email_recipients:
      - 'team@example.com'
  - alerts:
      - 'on-update-success'
    email_recipients:
      - 'alerts@example.com'
```

- `alerts`: List of event types (`"on-update-failure"`, `"on-update-fatal-failure"`, `"on-update-success"`, `"on-flow-failure"`).
- `email_recipients`: List of email addresses to notify.

### `tags` (object — string-to-string map)

Key-value tags for the pipeline, visible in the Jobs & Pipelines list. Pipeline tags are not associated with billing and are not forwarded to clusters as cluster tags.

```yaml
tags:
  team: 'data-engineering'
  env: 'production'
```

### `environment` (object)

Environment specification for installing Python dependencies.

```yaml
environment:
  dependencies:
    - 'scikit-learn==1.3.0'
    - 'pandas>=2.0'
```

- `dependencies`: List of PyPI package specifiers. Databricks recommends pinning versions with `==` (e.g. `'scikit-learn==1.3.0'`) for reproducibility.

### `libraries` (array of objects)

Source code files included in the pipeline. Three entry formats are supported: `glob`, `file`, and `notebook`.

When **adding** libraries, first walk the complete directory tree under the pipeline's `root_path` (NOT just the `transformations` folder) to locate the file or directory the user wants to add. If the file is not found there, search the user's workspace. Once the path is known, match the existing library format — if the pipeline uses `glob`, add new entries as `glob`. If it uses `file`/`notebook`, add new entries as `file` or `notebook`. Keep every existing entry exactly as-is and append the new ones.

**IMPORTANT — no mixing types**: A pipeline's libraries must use either ALL `glob` entries OR ALL `notebook`/`file` entries. You cannot mix `glob` with `notebook` or `file` in the same pipeline — the API will reject it with an error. `notebook` and `file` entries can be mixed with each other.

**IMPORTANT — glob syntax**: `libraries.glob.include` only supports two forms: (1) an exact file path (e.g. `.../utils.py`) or (2) a directory path ending with `/**` for recursive matching (e.g. `.../src/**`). Wildcards like `*`, `?`, or `\` are **not allowed** anywhere else in the path. Patterns like `src/*` or `src/**/*.py` will fail with an API error. To include all files under a directory, use `path/to/dir/**`.

```yaml
libraries:
  - glob:
      include: '/Workspace/Users/user/my-pipeline/transformations/**'
  - glob:
      include: '/Workspace/Users/user/my-pipeline/utils.py'
```

### `run_as` (object)

The identity the pipeline runs as. It is a top-level field, NOT part of `configuration`. Set exactly one key:

- `user_name`: a user's email.
- `service_principal_name`: a service principal's application ID.
- `group_name`: an account group's name.


Changing `run_as` requires **CAN_MANAGE** on the pipeline, plus **CAN_USE** on the service principal when setting one. The new identity applies from the next update. In Unity Catalog pipelines, changing `run_as` makes the new identity the owner of the tables the pipeline publishes. Call this out before changing it. Once set, `run_as` cannot be cleared, only changed to another identity.

#### Run as a group

A pipeline can run as an account group. When the user wants a team rather than a person to run the pipeline or own its tables, set `group_name`. Do not say a pipeline cannot run as a group, and do not substitute a service principal.

- The group must be an account group assigned to the workspace. Workspace-local groups and the built-in `account users`, `admins`, and `users` groups are rejected.
- The caller must be able to assume the group: be a member, or hold can-assume on an exclusive group. Otherwise the edit fails with `PERMISSION_DENIED`.
- The group needs every permission the pipeline uses: compute, read access to the source files, and the Unity Catalog grants on the target catalog and schema.
- The group owns the published tables. It does not become the pipeline's owner.
- Users can also set it under **Run as** in the pipeline's Settings, or with `group_name` in a bundle's `run_as` mapping.
