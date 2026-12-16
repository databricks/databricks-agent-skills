# Lakeflow Integrations

Lakeflow Integrations are custom Lakeflow Jobs tasks written in Python. Their main use is external orchestration: a job uses them to start, wait on, or notify work in systems outside Databricks. They run as the `python_operator_task` task type, on serverless compute.

Once installed, or for one the user builds, once listed in a `.lakeflow_integrations.yml` manifest, an integration appears in the job editor's **Add task** dialog. Users add it to a job like any other task and set its parameters in a form.

An integration is one of:

- A **function**, which runs once, for work that finishes within a few seconds, such as posting a message.
- A **sensor**, which polls for an external condition until it holds, such as a file arriving.
- An **operator**, which starts long-running external work, polls until it finishes, and cleans up after it.

Sensors and operators release their compute between polls. Integrations reach external services through Unity Catalog HTTP connections, which hold the credentials. Never put a token or password in code, a parameter value, or a file.

## Add an integration to a job

A task runs an integration as a `python_operator_task`, on serverless compute only. Read and save the job as described in [the Jobs skill](../SKILL.md), and build the task itself as shown here.

Take every field from the integration's definition YAML, never from memory. The **Add task** dialog lists the integrations named in `/Workspace/Users/<user>/.lakeflow_integrations.yml` and `/Workspace/.lakeflow_integrations.yml`. The `integrations` list in each manifest holds paths, or single-folder `*` patterns, that point at definition YAML files. Read the definition for:

- `main`: the entry point. Copy it exactly into `python_operator_task.main`.
- `config.properties` and `config.required`: the parameter names, and which of them are required.
- `environment.dependencies`: the libraries the integration needs, including its own wheel.
- `environment.environment_version` or `environment.base_environment`: the serverless environment it runs on. A definition sets one of the two.

Give the task its own environment with those dependencies and whichever of `environment_version` or `base_environment` the definition sets, and set that environment's key on the task. Include both in the same update. The job editor keys the environment `integration_<main>`, with every character other than letters, digits, `_` and `-` replaced by `_`. Use the same key, and reuse the environment if the job already has it.

Pass every parameter value as a string. Write numbers and booleans as strings (`"3"`, `"true"`), and lists and objects as JSON strings. A connection parameter takes the name of a Unity Catalog HTTP connection, which is `<catalog>.<schema>.<name>` for a schema-level connection. Leave out optional parameters the user did not set.

```json
{
  "environments": [
    {
      "environment_key": "integration_send_slack_message_integration_send_slack_message",
      "spec": {
        "environment_version": "5",
        "dependencies": [
          "/Workspace/Users/someone@example.com/.integrations/send-slack-message/lakeflow_send_slack_message-0.0.1-py3-none-any.whl"
        ]
      }
    }
  ],
  "tasks": [
    {
      "task_key": "notify_slack",
      "environment_key": "integration_send_slack_message_integration_send_slack_message",
      "python_operator_task": {
        "main": "send_slack_message.integration.send_slack_message",
        "parameters": [
          { "name": "connection", "value": "slack_bot" },
          { "name": "channel", "value": "#data-alerts" },
          { "name": "text", "value": "The nightly load finished." }
        ]
      }
    }
  ]
}
```

## Build and register an integration

Building an integration takes four steps: create a bundle, write the integration in Python, deploy the bundle, and register it so the **Add task** dialog lists it. Skip the steps the user has already done.

### 1. Create the bundle

Integrations live in a Declarative Automation Bundle (DAB). If the user already has a bundle with deployed integrations, for example one that a `.lakeflow_integrations.yml` entry under `.bundle/` points into, ask whether to add the new integration to it. Otherwise create one from the `lakeflow-integrations` template:

1. The bundle root must be inside a Git folder. A user's home folder is not a Git folder, and neither is anything under `/.bundle/`. Use the Git folder the user named or is working in. If none is clear, ask which one to use, and wait for the answer.
2. Pick a project name of lowercase letters, digits, and underscores. It becomes the bundle name and the Python package name.
3. `bundle init` cannot prompt, so pass the name in a JSON inputs file. Create it outside the Git folder so it is not committed, for example `/Workspace/Users/<user>/<project_name>-inputs.json`, containing `{"project_name": "<project_name>"}`.
4. Run `bundle init lakeflow-integrations --config-file <inputs file> --output-dir <Git folder>`. The template creates the bundle root at `<Git folder>/<project_name>`. Run every later bundle command from that root.
5. Delete the template's sample integrations, and any sample jobs that run them.

### 2. Write the integration

Write each integration in a module under `src/<project_name>/`, and mark it with the `@integration` decorator from `databricks.lakeflow.integrations`. `display_name` is the name the **Add task** dialog shows, and `description` is optional.

The parameters of a function, or of a sensor's or operator's `__init__`, become the task parameters and the fields of the task form:

- `str`, `int`, and `float` render a text or number field, `bool` a toggle, and an `Enum` subclass a select over its member names. `list` and `dict` take JSON in a text field.
- `TextAreaParameter` renders a multi-line text box.
- `HttpUcConnectionParameter` renders a Unity Catalog connection picker. To offer only connections to one service, type it `Annotated[HttpUcConnectionParameter, HttpConnectionFilter(host="https://slack.com", base_path="/api")]`. Call the service through `WorkspaceClient().serving_endpoints.http_request(conn=connection, ...)`, which authenticates with the connection's credentials and raises when the service returns an error status.
- A parameter without a default is required. Default every `Optional[...]` parameter to `None`.

For every integration:

- Entry points must be synchronous. `@integration` rejects `async` ones.
- Raise an exception with a message the user can act on to fail the task.
- To pass a value to downstream tasks, set a task value with `WorkspaceClient().dbutils.jobs.taskValues.set(key=..., value=...)`.
- Add third-party packages to `dependencies` in `pyproject.toml`. `requests` and `databricks-sdk` are already available on serverless compute.

#### Functions

A function runs once, and its return value is ignored. For example:

```python
from typing import Optional

from databricks.lakeflow.integrations import HttpUcConnectionParameter, TextAreaParameter, integration
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import ExternalFunctionRequestHttpMethod


@integration(display_name="Create support ticket", description="Opens a ticket in the support tracker.")
def create_support_ticket(
    connection: HttpUcConnectionParameter,
    title: str,
    body: TextAreaParameter,
    priority: Optional[str] = None,
) -> None:
    workspace = WorkspaceClient()
    payload = {"title": title, "body": body}
    if priority:
        payload["priority"] = priority
    response = workspace.serving_endpoints.http_request(
        conn=connection,
        method=ExternalFunctionRequestHttpMethod.POST,
        path="tickets",
        json=payload,
    )
    workspace.dbutils.jobs.taskValues.set(key="ticket_id", value=response.json()["id"])
```

#### Sensors

A sensor is a class that extends `Sensor`. `poll(ctx)` returns `PollResult.completed()` once the condition holds, or `PollResult.deferred(<timedelta>)` to release compute and poll again after that delay. For example:

```python
import datetime

from databricks.lakeflow.integrations import Context, PollResult, Sensor, integration
from databricks.sdk import WorkspaceClient


@integration(display_name="Wait for run")
class WaitForRunSensor(Sensor):
    def __init__(self, run_id: str):
        self.run_id = run_id

    def poll(self, ctx: Context) -> PollResult:
        run = WorkspaceClient().jobs.get_run(run_id=int(self.run_id))
        if run.state and run.state.result_state:
            return PollResult.completed()
        return PollResult.deferred(datetime.timedelta(minutes=1))
```

#### Operators

An operator is a class that extends `Operator`:

- `open(ctx)` starts the external work and saves what `poll` needs, such as the external id. It runs at most once.
- `poll(ctx)` checks the work and returns a `PollResult`, like a sensor. Match the defer delay to how long the work usually takes.
- `close(ctx)` cancels or cleans up the work. It runs when `poll` completes, when the task fails, or when the run is cancelled, and can run more than once, so make it idempotent. Leave it out when there is nothing to clean up.

A sensor or operator is created again before every call, so keep only its parameters on `self`. Save state that must survive a deferral with `ctx.set_task_value(key, value)`, and read it back with `ctx.get_task_value(key)`. `ctx` also carries the run's `job_id`, `job_run_id`, `task_run_id`, `task_key`, and `main`.

### 3. Deploy the bundle

Run `bundle deploy --target <target>` from the bundle root, with the `dev` target unless the user names another. Deployment builds the package into a wheel, generates one definition YAML for each `@integration`, and uploads both to `/Workspace/Users/<user>/.bundle/<project_name>/<target>/artifacts/.internal/`.

If `bundle deploy` is not available to you, ask the user to deploy: open the bundle folder in the workspace, click the deployments (rocket) icon in the left sidebar, then click **Deploy**.

Never edit a generated definition. Change the Python and deploy again.

### 4. Register the integration

The **Add task** dialog lists the integrations named in two manifest files:

- `/Workspace/Users/<user>/.lakeflow_integrations.yml` makes them visible to that user only. Use this file unless the user asks to share the integration.
- `/Workspace/.lakeflow_integrations.yml` makes them visible to every user in the workspace. Writing it needs workspace admin rights, and users need read access to it. They also need access to the deployed files, so add top-level permissions to `databricks.yml` and deploy again:

```yaml
permissions:
  - group_name: users
    level: CAN_VIEW
```

A task that uses an integration registered for one user still runs when that user is the job's run-as. Other users see that task as a plain Python operator task, because they cannot read its definition.

A manifest holds a single `integrations` list. Each entry is the absolute workspace path of a definition YAML, or a pattern with `*` or `?` wildcards inside one folder. `**` is not supported, and a pattern matches at most 50 files. One pattern registers every integration in a bundle:

```yaml
integrations:
  - '/Workspace/Users/someone@example.com/.bundle/my_integrations/dev/artifacts/.internal/*.yml'
```

If the manifest exists, read it first and add the new entry at the end. Keep every existing entry, because installed examples and other bundles are registered in the same file. If it does not exist, create it with only the new entry.

The integration appears the next time the user opens the **Add task** dialog, in the **Integrations** section under its display name. Its form fields come from the integration's parameters.
