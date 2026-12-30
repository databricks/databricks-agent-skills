## Notebook Task

Runs a workspace notebook. The user provides the notebook's path or name; resolve it to the real workspace path using the workspace lookup instructions in `SKILL.md` and use that path directly — a notebook path must **not** end in an extension. Set `source` to `WORKSPACE`.

Pass parameters with `base_parameters`, a flat object of string keys to string values. When the user wants the same notebook run once per value, follow the For-Each guidance if it is listed in this skill's task-type table; otherwise, create one task per value, each with its own `base_parameters`.

Task definition:

```json
{
  "task_key": "run_notebook",
  "notebook_task": {
    "notebook_path": "<workspace_path_to_notebook>",
    "source": "WORKSPACE",
    "base_parameters": { "date": "2025-01-01" }
  }
}
```

Omit `base_parameters` entirely when the notebook takes no parameters.

A task parameter that uses `{{tasks.<task_key>.values.<key>}}` is capped at 10,000 characters. Read larger values with `dbutils.jobs.taskValues.get`.

Task values can be up to 8 MB on Databricks Runtime 19 and above, or serverless environment version 6 and above. For older versions, task values are limited to 48 KB. Check the runtime of the task that sets the value and the task that reads it, and tell the user only if a value is over its limit. If you can't see the version, tell the user which versions support the value.
