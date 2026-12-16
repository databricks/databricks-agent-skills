## Python File Task

Runs a Python file as a Spark job. The user provides the workspace path to an existing `.py` file. Use the path directly — no ID resolution is needed.

On serverless jobs (including newly created jobs with queue enabled), you **must** define an `environments` entry and set `environment_key` on the task. Include both in the same update — a payload with only `tasks` will fail validation.

Task definition:

```json
{
  "environments": [
    {
      "environment_key": "default",
      "spec": {
        "client": "2"
      }
    }
  ],
  "tasks": [
    {
      "task_key": "run_python",
      "environment_key": "default",
      "spark_python_task": {
        "python_file": "<workspace_path_to_python_file>"
      }
    }
  ]
}
```
