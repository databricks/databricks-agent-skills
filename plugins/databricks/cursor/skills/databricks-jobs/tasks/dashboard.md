## Dashboard Task

Refreshes and republishes a published AI/BI (Lakeview) dashboard on the job. This is the **native** way to keep a dashboard's data up to date on a schedule — do **NOT** create a notebook (or any other task) that calls a publish/refresh API to accomplish this. When the user references a dashboard by name or workspace path, you must resolve it to the dashboard's **ID** before building the payload. `dashboard_task.dashboard_id` accepts only that ID (e.g. `01ef0cb45e2a1da4a61950e9b8789ce9`) — **never** a `/Workspace/...` path. The dashboard must already be published.

Optionally set `warehouse_id` to the SQL warehouse the dashboard runs on; if omitted, the dashboard's default warehouse is used. Do **NOT** ask the user for a warehouse — leave it out unless they specify one.

Task definition:

```json
{
  "task_key": "refresh_dashboard",
  "dashboard_task": {
    "dashboard_id": "<dashboard_id>"
  }
}
```
