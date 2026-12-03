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

## Best Practices

1. **Use `root_path` and `libraries.glob`** for newer organization structure
2. **Default to serverless** unless user specifies otherwise
3. **Use variables** for catalog/schema parameterization
4. **Set `development: true`** for dev/staging targets
