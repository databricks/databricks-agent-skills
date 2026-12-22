# SDP Pipeline Configuration for DABs

## Key Decisions (prompt if unclear)

1. Streaming or batch oriented?
2. Continuous or triggered execution?
3. Serverless (default) or classic compute?

## Pipeline Resource Pattern

```yaml
resources:
  pipelines:
    pipeline_name:
      name: 'Pipeline Name'

      catalog: ${var.catalog}
      target: ${var.schema}

      libraries:
        - glob:
            include: ../src/pipelines/<pipeline_folder>/transformations/**

      root_path: ../src/pipelines/<pipeline_folder>

      serverless: true

      configuration:
        source_catalog: ${var.source_catalog}
        source_schema: ${var.source_schema}

      continuous: false
      development: true
      photon: true

      channel: current

      permissions:
        - level: CAN_VIEW
          group_name: 'users'
```

**Permission levels**: `CAN_VIEW`, `CAN_RUN`, `CAN_MANAGE`

## Scheduling a Pipeline

In a bundle, schedule a pipeline with a job that runs it in a `pipeline_task`. Set that job's compute and
`performance_target` with the `databricks-serverless` skill: the pipeline update uses the job's mode.

```yaml
resources:
  jobs:
    pipeline_name_refresh:
      name: 'Pipeline Name refresh'
      schedule:
        quartz_cron_expression: '0 0 2 * * ?'
        timezone_id: UTC
      performance_target: STANDARD  # from databricks-serverless
      tasks:
        - task_key: refresh
          pipeline_task:
            pipeline_id: ${resources.pipelines.pipeline_name.id}
```

## Pipeline Tests (Beta)

To run a pipeline's Python unit tests with `databricks pipelines test`, declare them in a `testing` block at the same level as `libraries`. Pipeline testing is in Beta. A workspace admin can turn on **Pipelines Unit Testing** on the workspace Previews page when it is listed there. If it is not listed, or tests still fail with `PIPELINE_TEST_NOT_ENABLED` after it is on, contact your Databricks account team.

```yaml
resources:
  pipelines:
    pipeline_name:
      libraries:
        - glob:
            include: ../src/pipelines/<pipeline_folder>/transformations/**
      testing:
        sources:
          - glob:
              include: ../src/pipelines/<pipeline_folder>/tests/**
        environment:
          dependencies:
            - -r ../src/pipelines/<pipeline_folder>/tests/requirements.txt
```

- `testing.sources`: each `glob.include` is a `.py` test file, or a folder followed by `/**`. The sources must not overlap `libraries`, so keep tests in their own folder.
- `testing.environment.dependencies` (optional): packages that only the tests need. Each entry is a project folder (`--editable <folder>`), a requirements file (`-r <file>`, as above), or a wheel file, in the workspace or a Unity Catalog volume. Package names, URLs, and other pip options are rejected. Only test-only updates install them.
- Relative paths are relative to the YAML file, like `libraries`.
- The pipeline must be triggered (`continuous: false`), and its `run_as` must be a user or a service principal. Running tests needs Databricks CLI v1.27.0 or above.
- If the shared pipeline runs continuously (built-in continuous mode, or a continuous job schedule on a `continuous: false` pipeline) or runs as a group, propose a separate test target that is triggered and runs as a user or a service principal. Do not change `continuous` or `run_as` on the shared pipeline, or pause its schedule, only to run tests unless the user explicitly asks: that can cancel its active update, and a `run_as` change moves ownership of its Unity Catalog tables. For the separate target:
  - **Ask first.** Name the target, the pipeline you would deploy or run on it, and the changes the deploy applies (test updates use billed compute). Do it only after the user approves, unless they already asked for that target.
  - **Deploy only to a verified test-only target.** Every resource and binding in the target's deployment must be dedicated to testing, with no automatic runs (no job or pipeline schedule or trigger). Its resolved workspace root, state, file, and artifact paths, and the sources its resources use (also with `workspace.sync_mode: in-place`), must not equal, contain, or sit inside any path of a shared deployment. Paths nested under the target's own root are expected.
  - **How to check.** Read the resolved config with `databricks bundle validate --target <test-target> --output json`, and the deployed resources and bindings with `databricks bundle summary --target <test-target> --force-pull`. Do not infer isolation from the target name or from a value that is missing. If anything is shared or unknown, do not deploy or run.
- Tests run the deployed code. Deploying applies new configuration: show the user the target and the changes, and deploy only if they asked for it or approve. A request to run tests alone does not authorize a deploy. Then run `databricks bundle deploy --target <test-target>` and `databricks pipelines test pipeline_name --target <test-target>`, and pass the same target to every later command. Deploy again after changing tests or the `testing` block.

For how to write and run the tests, use the `databricks-pipelines` skill.

## Best Practices

1. **Use `root_path` and `libraries.glob`** for newer organization structure
2. **Default to serverless** unless user specifies otherwise
3. **Use variables** for catalog/schema parameterization
4. **Set `development: true`** for dev/staging targets
