## SQL Alert Task

Runs a SQL alert evaluation. When the user references an alert by workspace path or display name, you must resolve it to the alert's **numeric** ID before building the payload. `alert_task.alert_id` accepts only that numeric ID (e.g. `2995814731860845`) — **never** a `/Workspace/...` path and **never** the alert's UUID. If asset resolution returns both a UUID and a numeric ID, use the numeric ID.

Task definition:

```json
{
  "task_key": "run_alert",
  "alert_task": {
    "alert_id": "<alert_id>"
  }
}
```

### Use the result in later tasks

A task that depends on an alert task reads its state, such as `TRIGGERED` or `OK`, with `{{tasks.<alert_task_key>.output.alert_state}}`. Alert tasks cannot set task values, so never reference one as `{{tasks.<alert_task_key>.values.<key>}}`. To run a task only when the alert triggers, compare that reference to `TRIGGERED` in a `condition_task`.
