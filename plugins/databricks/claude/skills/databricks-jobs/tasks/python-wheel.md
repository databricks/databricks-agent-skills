## Python Wheel Task

Runs a Python wheel package as a job. Use the supplied workspace path to the existing `.whl` file directly — no ID resolution is needed. Use the package name and entry point supplied by the user or declared in available project source (for example, `setup.py`). If either is unknown, ask for the missing declaration before showing task JSON or creating or changing the task. Any task JSON you show must include the actual `package_name` and `entry_point`, even for a keyword-only edit; never replace `package_name` or `entry_point` with placeholders, assume an entry point such as `run`, or try to read the compiled `.whl` as source.

When asked for complete replacement task JSON, show the full task object, not only its inner `python_wheel_task`. Preserve known task settings, including `task_key`, compute bindings such as `environment_key`, and libraries. For a chat-only draft whose other task settings are unavailable, show an explicitly unapplied template with clearly marked placeholders only for those unknown fields; do not invent existing identifiers or apply the template. This does not relax the requirement for the actual package name and entry point. A request to show or explain settings is not permission to create, edit, upload or run anything.

Pass positional command-line arguments as an ordered list in `parameters`, for example `"parameters": ["--segment", "enterprise"]`. Pass keyword arguments as a string-to-string map in `named_parameters`, for example `"named_parameters": {"mode": "incremental"}`. These forms are mutually exclusive: never set both on the same `python_wheel_task`. Either form works on serverless and classic compute; choose it from the user's argument style, independently of compute mode.

If the job has parameters, every job parameter also reaches a keyword wheel task as `--name=value`, and job values override same-name task keywords. When creating a keyword task or adding, changing or switching to keyword arguments, warn about this behavior, ask how to resolve any conflict with requested values, and make any proposed task JSON conditional on that choice before applying the change. Keep keyword form when relying on automatic job-parameter pushdown; do not silently switch to a nonempty positional argument list.

On serverless jobs (including newly created jobs with queue enabled), you **must** define an `environments` entry with the wheel file as a dependency and set `environment_key` on the task. Include both in the same update — a payload with only `tasks` will fail validation.

Serverless task definition with keyword arguments:

```json
{
  "environments": [
    {
      "environment_key": "default",
      "spec": {
        "client": "2",
        "dependencies": ["<workspace_path_to_whl_file>"]
      }
    }
  ],
  "tasks": [
    {
      "task_key": "run_python_wheel",
      "environment_key": "default",
      "python_wheel_task": {
        "entry_point": "<entry_point>",
        "package_name": "<package_name>",
        "named_parameters": { "mode": "incremental" }
      }
    }
  ]
}
```

On non-serverless jobs (jobs with an existing cluster or new cluster compute), include the wheel file in the task's `libraries` instead. This example uses positional arguments:

```json
{
  "tasks": [
    {
      "task_key": "run_python_wheel",
      "python_wheel_task": {
        "entry_point": "<entry_point>",
        "package_name": "<package_name>",
        "parameters": ["--segment", "enterprise"]
      },
      "libraries": [{ "whl": "<workspace_path_to_whl_file>" }]
    }
  ]
}
```
