## SQL File Task

Runs a SQL file stored in the workspace. When the user references a SQL file by workspace path or display name, resolve the full workspace path. The `sql_task.file.path` field accepts a `/Workspace/...` path to the SQL file. A `warehouse_id` is also required. Use the warehouse the user specified. Otherwise preserve the task's existing warehouse. If neither is available, list the available SQL warehouses, show the choices, and ask the user which warehouse to use before setting `warehouse_id`. Do not choose, create, or start a different warehouse without the user's approval.

Task definition:

```json
{
  "task_key": "run_sql_file",
  "sql_task": {
    "file": {
      "path": "<workspace_path_to_sql_file>"
    },
    "warehouse_id": "<warehouse_id>"
  }
}
```

### Use the result in later tasks

A task that depends on a SQL task reads the rows its final statement returns through `output`. SQL tasks cannot set task values, so never reference one as `{{tasks.<sql_task_key>.values.<key>}}`.

- `{{tasks.<sql_task_key>.output.rows}}`: every row, as a JSON array of objects keyed by column name. Use it as a `for_each_task`'s `inputs`.
- `{{tasks.<sql_task_key>.output.first_row}}`: the first row, as a JSON object.
- `{{tasks.<sql_task_key>.output.first_row.<column_alias>}}`: one column of the first row, for a `condition_task` operand or a parameter value.

A `for_each_task` over `output.rows` runs its nested task once per row. The nested task reads each row's columns with `{{input.<column_alias>}}`:

```json
{
  "task_key": "score_customers",
  "depends_on": [{ "task_key": "list_customers" }],
  "for_each_task": {
    "inputs": "{{tasks.list_customers.output.rows}}",
    "task": {
      "task_key": "score_customer",
      "notebook_task": {
        "notebook_path": "<workspace_path_to_notebook>",
        "base_parameters": { "customer_id": "{{input.customer_id}}" }
      }
    }
  }
}
```

- `<column_alias>` must exactly match a column name in the result.
- `first_row` fails the run when the query returns no rows.
- A result over 1,000 rows or 48 KB fails the run.
