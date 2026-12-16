## JAR Task

Runs a JAR file as a Spark job. The user provides the workspace path to an existing `.jar` file and the main class name.

On serverless jobs (including newly created jobs with queue enabled), you **must** define an `environments` entry with the JAR file in `java_dependencies` and set `environment_key` on the task. Include both in the same update — a payload with only `tasks` will fail validation.

Task definition:

```json
{
  "environments": [
    {
      "environment_key": "default",
      "spec": {
        "client": "4",
        "java_dependencies": ["<workspace_path_to_jar_file>"]
      }
    }
  ],
  "tasks": [
    {
      "task_key": "run_jar",
      "environment_key": "default",
      "spark_jar_task": {
        "main_class_name": "<fully_qualified_main_class>"
      }
    }
  ]
}
```
