## dbt Project Task

Runs a dbt project against a SQL warehouse. The user provides the workspace path to a dbt project directory. Use the path directly — no ID resolution is needed. A `warehouse_id` is required. Use the warehouse the user specified. Otherwise preserve the task's existing warehouse. If neither is available, list the available SQL warehouses, show the choices, and ask the user which warehouse to use before setting `warehouse_id`. Do not choose, create, or start a different warehouse without the user's approval.

You **must** define an `environments` entry with `dbt-databricks>=1.0.0,<2.0.0` as a dependency and set `environment_key` on the task. Include both in the same update — a payload with only `tasks` will fail validation.

Choose appropriate `commands` based on the user's request. Common dbt commands: `dbt deps` (install dependencies), `dbt seed` (load seed data), `dbt run` (run models), `dbt test` (run tests). When the user asks to "run" a dbt project, use a single task with `dbt deps` and `dbt run`. When the user asks to "run and test", create two separate tasks: one for `dbt run` and one for `dbt test`, with `dbt test` depending on `dbt run`. Both tasks should include `dbt deps`. All commands must start with `dbt`. Set `source` to `WORKSPACE` for workspace-sourced projects.

Task definition:

```json
{
  "environments": [
    {
      "environment_key": "dbt_env",
      "spec": {
        "client": "2",
        "dependencies": ["dbt-databricks>=1.0.0,<2.0.0"]
      }
    }
  ],
  "tasks": [
    {
      "task_key": "dbt_run",
      "environment_key": "dbt_env",
      "dbt_task": {
        "commands": ["dbt deps", "dbt run"],
        "project_directory": "<workspace_path_to_dbt_project>",
        "warehouse_id": "<warehouse_id>",
        "source": "WORKSPACE"
      }
    },
    {
      "task_key": "dbt_test",
      "environment_key": "dbt_env",
      "depends_on": [
        {
          "task_key": "dbt_run"
        }
      ],
      "dbt_task": {
        "commands": ["dbt deps", "dbt test"],
        "project_directory": "<workspace_path_to_dbt_project>",
        "warehouse_id": "<warehouse_id>",
        "source": "WORKSPACE"
      }
    }
  ]
}
```
