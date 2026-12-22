## Pipeline (SDP) Task

Runs a Spark Declarative Pipeline using the pipeline's own source and compute configuration, whether classic or serverless. Attaching it to a job does not require switching it to serverless. Search the workspace for the pipeline in this session and use the UUID that search returns, even when memory or an earlier turn already gives one: a deleted and recreated pipeline has a new ID. Build any pipeline choices you offer the user from that search, not from memory. `pipeline_task.pipeline_id` accepts only the UUID — **never** a name or path.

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
