## SQL Query Task

Runs a SQL query file (`.dbquery.ipynb`) against a SQL warehouse. The user provides the workspace path to an existing SQL query file. Use the path directly — no ID resolution is needed. You **must** include a `warehouse_id` so the task knows which SQL warehouse to execute on.

Task definition:

```json
{
  "tasks": [
    {
      "task_key": "run_sql_query",
      "sql_task": {
        "file": {
          "path": "<workspace_path_to_sql_query_file>"
        },
        "warehouse_id": "<warehouse_id>"
      }
    }
  ]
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
