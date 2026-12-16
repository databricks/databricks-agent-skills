## Pipeline (SDP) Task

Runs a Spark Declarative Pipeline using the pipeline's own source and compute configuration, whether classic or serverless. Attaching it to a job does not require switching it to serverless. When the user references a pipeline by name or workspace path, you must resolve it to the pipeline's UUID before building the payload. `pipeline_task.pipeline_id` accepts only the UUID — **never** a name or path.

Task definition:

```json
{
  "task_key": "run_pipeline",
  "pipeline_task": {
    "pipeline_id": "<pipeline_id>"
  }
}
```

Set `"full_refresh": true` inside `pipeline_task` only if the user explicitly asks for a full refresh.
