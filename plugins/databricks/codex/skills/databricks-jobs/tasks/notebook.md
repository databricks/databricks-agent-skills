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
