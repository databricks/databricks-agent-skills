## Condition Task

Evaluates a boolean condition between two operands to gate downstream tasks. The condition task does not run compute — it evaluates the expression and produces an outcome of `"true"` or `"false"`.

Task definition:

```json
{
  "task_key": "evaluate_condition",
  "condition_task": {
    "left": "{{tasks.upstream_task.values.status}}",
    "op": "EQUAL_TO",
    "right": "ready"
  },
  "depends_on": [
    {
      "task_key": "upstream_task"
    }
  ]
}
```

Supported operators: `EQUAL_TO`, `NOT_EQUAL`, `GREATER_THAN`, `GREATER_THAN_OR_EQUAL`, `LESS_THAN`, `LESS_THAN_OR_EQUAL`.

- `EQUAL_TO` and `NOT_EQUAL` perform **string** comparison (`"12.0" == "12"` evaluates to `false`).
- `GREATER_THAN`, `GREATER_THAN_OR_EQUAL`, `LESS_THAN`, `LESS_THAN_OR_EQUAL` perform **numeric** comparison (`"12.0" >= "12"` evaluates to `true`).

The `left` and `right` operands can be string literals or dynamic references: `{{tasks.<task_key>.values.<key>}}` for a task value an upstream task sets with `dbutils.jobs.taskValues.set`, `{{tasks.<task_key>.output.first_row.<column_alias>}}` for a column of the first row an upstream SQL task returns, or `{{tasks.<task_key>.output.alert_state}}` for the state of an upstream alert task, such as `TRIGGERED`.

Downstream tasks that should only run when the condition is met must set `outcome` in their `depends_on`:

```json
{
  "task_key": "run_next_step",
  "notebook_task": {
    "notebook_path": "/path/to/notebook",
    "source": "WORKSPACE"
  },
  "depends_on": [
    {
      "task_key": "evaluate_condition",
      "outcome": "true"
    }
  ]
}
```

### Example

A multi-task job that runs an initial step, evaluates a condition on its output, and conditionally runs a follow-up:

```json
{
  "tasks": [
    {
      "task_key": "initial_step",
      "notebook_task": {
        "notebook_path": "/Users/user@databricks.com/initial_step",
        "source": "WORKSPACE"
      }
    },
    {
      "task_key": "evaluate_condition",
      "condition_task": {
        "left": "{{tasks.initial_step.values.status}}",
        "op": "EQUAL_TO",
        "right": "ready"
      },
      "depends_on": [
        {
          "task_key": "initial_step"
        }
      ]
    },
    {
      "task_key": "follow_up",
      "notebook_task": {
        "notebook_path": "/Users/user@databricks.com/follow_up",
        "source": "WORKSPACE"
      },
      "depends_on": [
        {
          "task_key": "evaluate_condition",
          "outcome": "true"
        }
      ]
    }
  ]
}
```
