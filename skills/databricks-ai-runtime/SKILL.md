---
name: databricks-ai-runtime
description: "Databricks AI Runtime, the `databricks air` CLI commands for submitting and managing GPU training workloads on Databricks serverless compute. Use for: writing and submitting `databricks air` workload YAML, choosing an accelerator type and Python environment, reading Unity Catalog tables as training data with UCDataset, passing hyperparameters and secrets, configuring retries, checking run status, listing/cancelling runs, streaming a run's logs and watching its progress, debugging failed runs, GPU pools, multi-container workloads, custom Docker image setup, and converting a workload to a Databricks Asset Bundle."
compatibility: Requires Databricks CLI 1.18.0 or newer for the air command. Flattened code_source, multi-container workloads, and workspace-validated dry runs require CLI 1.20.0 or newer; older CLIs can use the nested snapshot format documented below. Listing the accelerator types available in your workspace requires CLI 1.23.0 or newer. See the [AI Runtime CLI setup guide](https://docs.databricks.com/aws/en/machine-learning/ai-runtime/connecting/cli).
metadata:
  version: "0.3.1"
  cli_command_groups: "air"
---

# Databricks AI Runtime (`databricks air`)

Databricks AI Runtime is a set of `databricks air` CLI commands for submitting GPU training workloads to Databricks serverless compute. It manages environment setup, distributed training configuration, and workload lifecycle, without requiring you to manage clusters or infrastructure.

This skill covers the three everyday flows: **starting a run**, **checking on a run**, and **monitoring a run** as it trains.

## Reference discipline

The CLI's built-in help is the source of truth for field names, accelerator
types, defaults, and constraints. Prefer it at runtime over anything memorized.
Look up a config field by passing its path to `-h` on the `run` command (the
path is a separate argument):

```bash
databricks air run -h config                              # list the YAML fields
databricks air run -h config.compute                      # one field
databricks air run -h config.compute.accelerator_type     # a nested field
```

`databricks air <subcommand> --help` documents each command's flags. This skill
covers workflow and the few things the help does not spell out.

## Session setup

Check the CLI version, confirm the command is available, and list your
Databricks config profiles:

```bash
databricks version
databricks air --help
databricks auth profiles --skip-validate    # available Databricks config profiles
```

The examples use flattened `code_source` fields, available in
[Databricks CLI 1.20.0 and newer](https://github.com/databricks/cli/releases/tag/v1.20.0).
On an older CLI, use the equivalent nested snapshot format shown under
[Workload YAML](#workload-yaml). CLI 1.20.0 and newer accept both formats.
Do not mix nested and flattened fields in the same configuration.

Pass `-p <profile>` on every command. Add `-o json` for scripted/programmatic
calls so you get a structured envelope instead of human text:

- **Success**: `{"v": 1, "ts": "...", "data": {...}}`
- **Error**: `{"v": 1, "ts": "...", "error": {"code": "...", "kind": "...", "message": "...", "retryable": bool}}`

On CLI 1.28.0 and newer, `air run -o json` also reports config validation
(input) errors as a structured error with code `INVALID_ARGS`. Older CLIs print
them as plain text to stderr with a non-zero exit even under `-o json`, so check
the exit code and stderr too, not just the parsed JSON. When you do get a
structured error, its `kind` tells you what to do:

| kind | Meaning | Action |
|---|---|---|
| `PERMANENT` | Not authenticated / permission denied / feature disabled / non-retryable | If auth: `databricks auth login --host <workspace-url>` |
| `NOT_FOUND` | Bad run ID / resource | Check the input |
| `TRANSIENT` | Retryable | Retry |

## Running AIR commands from an agent

Run each `databricks air` command as its own shell call. Don't chain it with
other commands through `&&`, `;`, or `|` (for example
`python -m py_compile train.py && databricks air run ...`). Permission rules
such as Claude Code's approve a chained command only when every part matches
an allow-rule, so a chained `air` command prompts the user on every call. Run
the check first, and run the `air` command in a separate call only if the check
succeeded. Start the call with `databricks air` itself: put the profile in
`-p <profile>` rather than an environment-variable prefix, and use paths
instead of a `cd ... &&` prefix.

To stop prompts for read-only commands, the user can allow them once, for
example in Claude Code's `.claude/settings.json`. These rules cover `get`, `list`, `logs`, and `pools list` / `pools get` only, so `run` and `cancel` still prompt:

```json
{
  "permissions": {
    "allow": ["Bash(databricks air get *)", "Bash(databricks air list *)", "Bash(databricks air logs *)", "Bash(databricks air pools list *)", "Bash(databricks air pools get *)"]
  }
}
```

## Subcommands

| Command | What it does |
|---|---|
| `databricks air run` | Submit a workload from a YAML file; get the user's approval first, as in step 5 of [Starting a run](#starting-a-run). Use `--watch` for foreground streaming, `--dry-run` to validate without submitting, and `--override <field>=<value>` (repeatable) to change a field without editing the YAML. |
| `databricks air get <JOB_RUN_ID>` | Show status, config, timing, and the failure reason for one run. |
| `databricks air list` | List your **active** runs. A run that just finished drops out of the default view; add `--all-status` to include finished runs. Also `--all-users`, `--filter KEY=VALUE`, `--limit`. |
| `databricks air cancel <JOB_RUN_ID> [<JOB_RUN_ID>...]` / `... --all` | Cancel one or more runs, or all of your active runs (`--all` prompts; add `--yes` in scripts). |
| `databricks air logs <JOB_RUN_ID>` | Print a run's logs. Newer CLIs print the logs available now and exit, and `--follow` streams until the run finishes; older CLIs (no `--follow` in `--help`) stream an active run by default. |
| `databricks air pools list` / `pools get <POOL_ID>` | View the provisioned GPU pools available to the workspace. |
| `databricks air images push` | Push a local or remote container image to Databricks Artifact Registry. See [docker-images.md](docker-images.md). |
| `databricks air convert-to-dabs <yaml_path>` | Convert a workload YAML into a Databricks Asset Bundle (local only; deploy with `databricks bundle deploy`). |

For flags and defaults, run `databricks air <subcommand> --help`.

## Workload YAML

```yaml
experiment_name: my-training-job     # alphanumeric, - and _ only
compute:
  num_accelerators: 1
  accelerator_type: GPU_1xA10        # run `databricks air run -h config.compute` for valid values
environment:
  version: "6"                       # Standard environment; use databricks_ai_v6 for PyTorch preinstalled
  dependencies:
    - torch
    - mlflow
code_source:
  root_path: "."                     # relative to workload.yaml; extracted to $CODE_SOURCE_PATH on each node
max_retries: 0                       # while iterating; see Retries below
command: |-
  cd "$CODE_SOURCE_PATH"
  python train.py
```

Before submitting, complete the approval step in step 5 of [Starting a run](#starting-a-run).
Submit with `databricks air run --file workload.yaml -p <profile>`. Field
details live in `databricks air run -h config.<field>` (the authoritative
source).

For an older CLI, replace only the `code_source` block above with:

```yaml
code_source:
  type: snapshot
  snapshot:
    root_path: "."
```

The values and behavior are the same: add `type: snapshot` under `code_source`
and put all snapshot fields (`root_path`, and any `remote_volume`, `git`, or
`include_paths`) inside `code_source.snapshot`. Keep the rest of the workload
unchanged. Check `databricks air run -h config.code_source` for the fields
supported by the installed CLI.

### Accelerator types

Run `databricks air run -h config.compute` to see the accelerator types. On CLI
1.23.0 and newer it lists the types **available in the current workspace** and
how many GPUs each type has per node. If it cannot fetch them, it prints a
warning. Some older CLI versions also show a built-in fallback that may include
types the workspace can't use. Do not guess a type from memory: availability
depends on the workspace, cloud, and region, and matching is case-sensitive.

Type names follow `GPU_<GPUs per node>x<GPU>`, for example `GPU_1xA10`,
`GPU_1xH100`, `GPU_8xH100`, and `GPU_8xB300`. `num_accelerators` is the total
GPU count across all nodes: on a multi-node `8x` type, 8 is one node and 16 is
two. A single-node type accepts only its per-node count. Multi-node types
vary by workspace: check
`databricks air run -h config.compute.num_accelerators` and `--dry-run`.

### Python environment

Pick the environment from what the training code imports, before you submit,
so a missing package does not surface only after a GPU has been provisioned:

| `environment` | What it provides | Use when |
|---|---|---|
| `version: "6"` (the default) | Standard environment: CUDA and a base set of Python packages. From version 5, it does **not** include PyTorch (`torch`, `torchvision`, `torchaudio`). | You control the dependency stack. List the script's imports, including `torch`, under `dependencies`. |
| `version: databricks_ai_v6` | Databricks AI environment: PyTorch, Transformers, and other ML frameworks preinstalled. | Typical PyTorch or Hugging Face training. Add extras under `dependencies`. |
| `unity_catalog_image: <catalog>.<schema>.<image>:<tag>` | Your own Docker image. | System libraries or CUDA extensions; see [Custom Docker images](#custom-docker-images). |

Before submitting, check the script's imports, and the versions it relies on,
against the chosen environment's preinstalled packages. Grep for the package
names the script imports (the list may spell `-` as `_`). For example, for the
Databricks AI environment:
`curl -fsSL https://docs.databricks.com/aws/en/documents/requirements-ai-gpu-6.txt | grep -iE '^(torch|transformers|<your imports>)=='`.
For Standard, replace `ai` with `env` in the URL; for another version, replace
6 with its number. Changing `environment.version` changes the whole base image,
so check its preinstalled packages before switching; to fix a missing import,
adding it to `dependencies` is the smaller change. To upgrade a preinstalled
package, pin it in `dependencies`, for example `trl>=<version>`; an unpinned
entry keeps the preinstalled version. A new package can still upgrade
preinstalled packages it depends on, such as `huggingface_hub`, so pin it to a
version compatible with the listed ones.

## Configuring the workload

These optional top-level fields cover the common needs. Run
`databricks air run -h config.<field>` for the full reference on any of them.

### Hugging Face gated models

When a model needs a Hugging Face (HF) token, lead with this checklist before
asking for other training details or running secrets commands:

1. Accept the model license on HF and, if required, wait for access approval.
   Create a fine-grained read-only token with **Read access to contents of all
   public gated repos you can access**. For a private repo, also grant read
   access to that specific repo.
2. Choose an existing scope the user owns and can write. If they need to find
   one, have them filter `list-scopes` to their own username or scopes they
   created, then confirm ownership and access; a name match alone is not proof.
   For example, the user can run the following with their own username:
   ```bash
   databricks secrets list-scopes -p <profile> -o json | jq -r --arg user "<your-username>" '.[] | select(.name | contains($user)) | .name'
   ```
   Never browse or inspect other users' scopes or keys. Create a scope only if
   needed; if `create-scope` reports `Max limit of 2000 scopes has been reached`,
   reuse an existing user-owned scope instead. The user may need to run
   `list-acls` on their own scope to check access. Before using `<scope>` in any
   `databricks secrets ...` command, validate it: it must be an existing scope
   the user owns, from their own scopes, and match the scope-name charset
   `^[A-Za-z0-9_.@-]+$`. If it doesn't, have the user run the commands
   themselves. Always double-quote it. If the scope is Azure Key Vault-backed
   (`backend_type` is `AZURE_KEYVAULT`), `put-secret` can't write to it: have
   the user add the token to that vault with their own tooling and use that
   secret's name as the key below.
3. First check whether `hf-token` already exists in the scope, using the
   key-name check in step 4. If it does, reuse it only if it is the right
   token; otherwise pick a new key such as `hf-token-gemma`, or get the user's
   explicit OK before overwriting it, since other workloads may read it. Use
   the chosen key in steps 4 and 5. Have the user run this in **their own
   terminal** and enter the token at the hidden prompt. Never paste the token
   into chat or a command line.
   ```bash
   databricks secrets put-secret "<scope>" hf-token -p <profile>
   ```
4. Once they have stored it and named their scope, verify only the key name in
   that one scope, filtering the output to `hf-token`:
   ```bash
   databricks secrets list-secrets "<scope>" -p <profile> -o json | jq -r '.[] | select(.key == "hf-token") | .key'
   ```
5. Reference `secrets: {HF_TOKEN: "<scope>/hf-token"}` in the workload. Quote
   the reference, particularly when the scope contains `@` or `.`. Transformers
   reads `HF_TOKEN` automatically.

Gemma 3 is gated; Mistral Small 3.2, gpt-oss-20b, and Qwen3 are ungated and do
not need a token just to download their public weights. Check the specific
model's HF page for current access requirements.

### Training data in Unity Catalog

When the training script reads rows from a Unity Catalog (UC) table, use
`UCDataset` (Beta), a PyTorch dataset that reads the table's files directly.
An AIR workload has no `spark` global, so code that calls `spark.table()` fails.
Lead with this checklist before writing the script:

1. Use `environment.version: databricks_ai_v6` and add
   `databricks-uc-dataset>=0.0.2b1` to `environment.dependencies`. If the
   script also imports `databricks.air.data`, for example its `DataLoader`,
   add `"databricks-sdk-air[data]"` as well, as the AIR docs ask of CLI
   workloads; some `databricks_ai_v6` builds don't include it. With
   `unity_catalog_image`, which can't be combined with `version` or
   `dependencies`, install these packages in the image instead.
2. Launch with `torchrun`, even on one GPU, for example
   `torchrun --nproc_per_node=$LOCAL_WORLD_SIZE train.py`. AIR sets
   `WORLD_SIZE` but not `RANK`, and `UCDataset` raises when only one of them is
   set. With DDP, call `torch.distributed.init_process_group()` before you
   create the dataset, and create it on every rank.
3. The workload reads the table as the identity that submits it, which needs
   `USE CATALOG`, `USE SCHEMA`, and `SELECT`. `UCDataset` reads only Delta
   tables in UC. It can't read views, materialized views, streaming tables,
   shallow clones, tables with a `VARIANT` column, or tables with row filters
   or column masks; see the
   [limitations](https://docs.databricks.com/aws/en/machine-learning/ai-runtime/develop-workloads/load-uc-tables#limitations).
4. Before submitting, check each table, so a wrong name, a missing privilege, or
   an unsupported table fails in seconds instead of after the GPUs start. Keep
   the arguments in single quotes so the shell doesn't expand them:
   ```bash
   databricks tables get '<catalog>.<schema>.<table>' -o json -p <profile>
   databricks experimental aitools tools query 'SELECT COUNT(*) FROM IDENTIFIER(:t)' --param 't=<catalog>.<schema>.<table>' -p <profile>
   ```
   Continue only if `table_type` is `MANAGED` or `EXTERNAL`,
   `data_source_format` is `DELTA`, there's no `row_filter`, no column has a
   `mask` or a `VARIANT` type, and the count returns. Backtick-quote name parts
   that contain characters other than letters, digits, and underscores; if a
   name contains `'`, have the user run the checks. The query needs a SQL
   warehouse (add `--warehouse <id>` to choose one), and `experimental`
   commands can change between CLI versions. If the query can't run for a
   reason unrelated to the table, report the check as inconclusive, not as a
   missing privilege.

If creating the dataset fails with `PERMISSION_DENIED: ... prohibited from
retrieving temporary storage credentials from Unity Catalog in network
restricted workspaces`, the workspace's serverless network policy blocks
`UCDataset`. The checks in step 4 still pass in that case, and tables in the
`samples` catalog may still load. Retrying, or changing how the script calls
`UCDataset`, won't help: tell the user, since an account admin controls that
policy. If the user says the policy changed and the same error comes back,
resubmit at most once with `max_retries: 0`, then stop.

For files in a UC volume, such as images or audio, use
`databricks.air.data.UCVolumeDataset` instead. For a complete workload, see
[Load UC tables into PyTorch with UCDataset](https://docs.databricks.com/aws/en/machine-learning/ai-runtime/develop-workloads/load-uc-tables)
and the cookbook's
[click-through-rate recipe](https://github.com/databricks-solutions/ai-runtime-cookbook/tree/main/recommendation-and-ranking/click-through-rate-uc-dataset).

### Logging to MLflow

AI Runtime creates an MLflow run for every attempt and puts its ID in
`MLFLOW_RUN_ID`. Log to that run rather than creating your own:
`mlflow.log_metric(...)`, `mlflow.log_params(...)` and `mlflow.start_run()`
(with no arguments) all attach to it. The first MLflow call removes
`MLFLOW_RUN_ID` from the environment, so read it at the top of the script, or
use `mlflow.active_run().info.run_id` while the run is active. Reading the
variable later returns nothing, and code that names files or checkpoints after
the run silently falls back to its default.

**Hugging Face `Trainer`, including `SFTTrainer` and other subclasses: before
`trainer.train()`, call a bare `mlflow.start_run()`, not
`mlflow.start_run(run_id=os.environ["MLFLOW_RUN_ID"])`.** A bare
`mlflow.start_run()` resumes the AI Runtime run and removes `MLFLOW_RUN_ID`, so
the Trainer's `MLflowCallback` logs into that run. Passing the run ID leaves
`MLFLOW_RUN_ID` set, so the callback starts the run again. The job then fails
when training begins with `Run with UUID ... is already active`, after it has
waited for a GPU. `air run --dry-run` warns about this. Enter the block before
any `mlflow.log_*` calls: a fluent logging call can start the run implicitly,
making the later `start_run()` fail because a run is already active.

If `trainer.train()` runs outside a `with` block, the callback ends the run
when training finishes, unless a `mlflow.log_*` or `mlflow.set_tag` call
already started it. Save the ID first (`RUN_ID = os.environ["MLFLOW_RUN_ID"]`)
and reopen the run after training with `mlflow.start_run(run_id=RUN_ID)`;
otherwise later metrics silently go to a new run. If the script logs to MLflow
before training, put that logging, `trainer.train()` and the later logging in
one `with mlflow.start_run():` block instead.

```python
args = TrainingArguments(output_dir="/tmp/out", report_to=["mlflow"])
trainer = Trainer(model=model, args=args, train_dataset=train_ds)
with mlflow.start_run():                       # no run ID: resumes the AI Runtime run
    mlflow.log_params({"batch_size": args.per_device_train_batch_size})
    trainer.train()                            # the Trainer logs into the same run
    mlflow.log_metric("eval_accuracy", acc)
```

With more than one process, as under `torchrun` or `accelerate`, every process
runs this block and ends the run, and the last one to exit sets its status.
Log to MLflow on rank 0 only (`trainer.is_world_process_zero()`).

**End the run before the script exits, including when it fails.** Put all
MLflow logging inside one `with mlflow.start_run():` block, as above. Prefer it
to `mlflow.end_run()` in a `finally`, which marks a failed run FINISHED; the
`with` block marks it FAILED. On `databricks_ai_v6`, a script that exits
with the run still open can hang in MLflow's exit handler. The job then stays
`RUNNING` for many minutes after the script finished or crashed, until it times
out or you cancel it. `mlflow.log_metric(...)` without a `start_run()` also
leaves the run open.

### Environment variables and secrets

Set plain values under `env_variables`; pull sensitive values from Databricks
Secrets under `secrets` (each entry maps an env var name to a `scope/key`, and
the value is materialized on the worker, never logged):

```yaml
env_variables:
  BATCH_SIZE: "32"
secrets:
  HF_TOKEN: "<scope>/hf-token"          # -> $HF_TOKEN on every node
  WANDB_API_KEY: "<scope>/wandb_key"
```

The scope and keys must already exist. Prefer a user-owned scope; create one
only if needed, and have the user store secret values in their own terminal.
Secret env var names must not collide with `env_variables` names.

### Parameters (hyperparameters)

`parameters` is the clean way to pass hyperparameters into your script and
change them between runs without editing training code. The CLI writes them to
a YAML file on the cluster and exposes its path as `$HYPERPARAMETERS_PATH`:

```yaml
parameters:
  learning_rate: 2e-5
  batch_size: 32
  warmup_steps: 1000
  use_amp: true
```

Read them in the script, converting every number to the type your code
expects:

```python
import os, yaml
with open(os.environ["HYPERPARAMETERS_PATH"]) as f:
    hp = yaml.safe_load(f)
lr = float(hp["learning_rate"])
batch_size = int(hp["batch_size"])
warmup_steps = int(hp["warmup_steps"])
use_amp = hp["use_amp"]
```

Always convert numeric values with `float()` or `int()`, including values in
nested dicts and lists: `yaml.safe_load` can return floats such as `2e-5`,
`0.00002`, or `1e6` as strings. Write integers as plain digits (`1000000`,
not `1e6`), because `int("1e+06")` fails.

Strings, booleans, lists, and nested dicts arrive with their types. Quote a
value that must stay a string but looks like a number (`run_tag: "1e5"`,
`version: "1.10"`); unquoted, it is read as a number. To sweep a
hyperparameter without editing the YAML, resubmit with
`--override parameters.learning_rate=0.0005` (and a fresh idempotency key).

### Retries

Failed attempts are retried automatically: `max_retries` defaults to 3 when
unset (confirm with `databricks air run -h config.max_retries`). Each retry
provisions GPUs and reruns the whole command, so a deterministic failure (an
import error, a typo, a bad path) fails 4 times before the run gives up.

**Set `max_retries: 0` while writing, debugging, or iterating on a workload**,
either in the YAML or with `--override max_retries=0`. Raise it only for a
long, stable training run where retrying can recover from transient
infrastructure failures, and make the training code resume from a checkpoint
so a retry does not start over. When `timeout_minutes` is set, it applies
per attempt.

### Permissions

By default only you can see the run. Grant others access to the submitted job
with `permissions` (DABs-compatible format); levels are `CAN_VIEW`,
`CAN_MANAGE_RUN`, `CAN_MANAGE`:

```yaml
permissions:
  - group_name: data-engineering
    level: CAN_VIEW
  - user_name: alice@example.com
    level: CAN_MANAGE
```

### Other fields

| Field | Use |
|---|---|
| `timeout_minutes` | Wall-clock limit per attempt, in minutes. |
| `idempotency_token` | YAML equivalent of `--idempotency-key`: resubmitting with the same token returns the existing run. |
| `mlflow_run_name`, `mlflow_experiment_directory` | Name the MLflow run, or choose the workspace directory that holds the experiment. |
| `compute.accelerator_pool_id`, `compute.priority_class` | Run on a pre-provisioned GPU pool (find IDs with `databricks air pools list`). CLI 1.28.0 renamed `compute.pool_id` to `compute.accelerator_pool_id` and rejects the old name; older CLIs accept only `compute.pool_id`. `priority_class` requires the pool ID field; run `databricks air run -h config.compute.priority_class` for the values your CLI accepts. |
| `containers` | Run different images and commands on different node ranks, for example a trainer and an inference server. Replaces `command`; each entry needs `name`, `command`, `ranks`, and `unity_catalog_image`. See `databricks air run -h config.containers`. |

## Environment variables provided on each node

`databricks air` sets these automatically on every node; use them in `command:`
and in your training code.

| Variable | Meaning |
|---|---|
| `CODE_SOURCE_PATH` | Absolute path to your extracted `code_source` on the node (`cd $CODE_SOURCE_PATH`). |
| `MASTER_ADDR` / `MASTER_PORT` | Address/port of the rank-0 node for distributed coordination. |
| `NUM_NODES` | Total number of nodes. |
| `NODE_RANK` | Rank of the current node (0 to `NUM_NODES`-1). Also set as `POD_RANK`. |
| `WORLD_SIZE` | Total number of GPUs across all nodes. |
| `LOCAL_WORLD_SIZE` | Number of GPUs on this node. |
| `MLFLOW_RUN_ID` | MLflow run created for this attempt. Log metrics and artifacts to it. The first MLflow call removes it from the environment, so read it at the top of the script, or use `mlflow.active_run().info.run_id` while the run is active; see [Logging to MLflow](#logging-to-mlflow). |
| `HYPERPARAMETERS_PATH` | Path to the `parameters` YAML file (only set when `parameters:` is defined). |

Your `command:` runs **once per node**, so per-process ranks (`RANK`,
`LOCAL_RANK`) are **not** set by the platform. Your distributed launcher
(torchrun, accelerate) assigns them when it spawns one process per GPU; pass it
`$NODE_RANK` / `$NUM_NODES` / `$MASTER_ADDR` / `$MASTER_PORT`.

## Starting a run

Before writing a new training or inference script, find the closest recipe in the
[AI Runtime Cookbook](https://github.com/databricks-solutions/ai-runtime-cookbook).
If GitHub isn't reachable or the user asks for a different approach, skip this
and follow the steps below. Recipes are grouped into domain folders, and Ray
recipes use a `ray-` prefix. Each is a runnable `workload.yaml` plus source code
in a folder named `<task>-<model>-<framework>-<hardware>`;
`getting-started/air-cli/` is the minimal first run. List them all and pick the
closest match. Adapting a recipe is usually faster and less error-prone than
starting from scratch: take its setup (such as sharding, precision, process
group, and launch command), but use the user's value for any setting they
specified. If no recipe matches the task, start from a similar recipe using the
same framework (for example FSDP2, DDP, DeepSpeed, or Ray), adapt its setup as
needed, and write the task-specific parts (such as data processing, model, loss,
and evaluation) yourself instead of copying the recipe's:

```bash
git clone https://github.com/databricks-solutions/ai-runtime-cookbook.git
git -C ai-runtime-cookbook checkout 38ff2b7a063f61523787c56a143f2a87acc90793
ls -d ai-runtime-cookbook/*/*/    # all recipe folders
cd ai-runtime-cookbook/<domain>/<recipe>     # e.g. getting-started/air-cli
# Review workload.yaml (and the recipe README) for values to configure, then:
databricks air run --file workload.yaml --dry-run -o json -p <profile>
```

Before submitting, apply the steps below to the recipe's YAML the same way as
to a new one. Complete the approval step and use the stable `--idempotency-key`
from step 5:

```bash
databricks air run --file workload.yaml --watch \
  --idempotency-key <key> -o json -p <profile>  # key as in step 5
```

1. **Turn the user's intent into the YAML.** Extract model, dataset path, GPU
   count and type, and the training command from the request. For gated models,
   lead with the [token checklist](#hugging-face-gated-models) first. For data
   in a UC table, follow the [UC data checklist](#training-data-in-unity-catalog).
   Ask before synthesizing a config when a remaining critical detail is
   ambiguous (data path, checkpoint dir, custom image).

2. **Write the `command:`** using the env vars above. Common launch shapes:

   | Framework | `command:` shape |
   |---|---|
   | plain torch, single GPU | `python train.py` (with `UCDataset`, use `torchrun`; see the [UC data checklist](#training-data-in-unity-catalog)) |
   | torch, multi-GPU (1 node) | `torchrun --nproc_per_node=$LOCAL_WORLD_SIZE train.py` |
   | torch, multi-node | `torchrun --nnodes=$NUM_NODES --nproc_per_node=$LOCAL_WORLD_SIZE --node_rank=$NODE_RANK --master_addr=$MASTER_ADDR --master_port=$MASTER_PORT train.py` |
   | HuggingFace Accelerate | `accelerate launch --config_file accelerate.yaml train.py` |
   | DeepSpeed | `deepspeed --num_gpus=$LOCAL_WORLD_SIZE train.py` |
   | Composer / MosaicML | `composer train.py` |

   Adapt the closest [cookbook recipe](#starting-a-run) for a new training or
   inference script. Multi-line commands go under `command: |-`. Access uploaded
   code via `$CODE_SOURCE_PATH`. **Total GPUs = nodes x accelerators-per-node**;
   see [Accelerator types](#accelerator-types).

   AIR runs `command:` with `bash -euo pipefail`: a failing command, unset
   variable, or pipe stage (such as a writer cut off by `head`) stops the run.

3. **Pre-flight the referenced resources** so the job does not die on startup:
   - Every package the script imports is in the chosen
     [environment](#python-environment), in its `dependencies`, or installed by
     one of them (Standard 5 and later has no `torch`).
   - `max_retries: 0` is set while the workload is new or being debugged.
   - For each `secrets` reference, verify only its key name in the user's chosen
     scope, filtering `list-secrets` as in the [token checklist](#hugging-face-gated-models).
     Never browse other users' scopes or list their keys.
   - Every UC table the script reads passes both checks in the
     [UC data checklist](#training-data-in-unity-catalog). A dry run doesn't
     check UC tables, however the script gets their names.
   - If `environment.unity_catalog_image` is set, the image has been pushed to
     Databricks Artifact Registry in the same workspace and the submitting
     identity can read it (see [docker-images.md](docker-images.md)).

4. **Dry-run before submitting.** This validates the config without launching:
   ```bash
   databricks air run --file workload.yaml --dry-run -o json -p <profile>
   ```
   On CLI 1.20.0 and newer, the dry run also checks the config against the
   workspace, so it needs a working profile. A config-validation error is a
   hard stop: it exits non-zero with an `INVALID_ARGS` structured error on CLI
   1.28.0 and newer, or plain text on stderr on older CLIs, so show that
   message to the user and fix the YAML. Other failures are infra/auth and
   should bubble up.

5. **Submit.** Before the submit, show the GPU type, GPU count, and node count it bills for, and ask the user to approve it. Use a stable `--idempotency-key` so an accidental re-run does not
   double-submit (compose it from `<user>-<experiment>-<YYYYMMDD>-v<N>` and bump
   `vN` on each resubmit; avoid dynamic subexpressions like `$(uuidgen)`: they give each call a new key, so a re-run submits a second job):
   ```bash
   databricks air run --file workload.yaml \
     --idempotency-key <key> -o json -p <profile>
   ```
   This returns the run ID once the run is created. If the user only wants to submit, return the ID; otherwise follow it as in [Monitoring a run](#monitoring-a-run).

   `--watch` is a foreground alternative for short runs that submits and streams in one call; don't add a separate waiter. It exits 0 only if the run succeeds, and emits JSONL with `-o json`. Stopping it does not cancel the run. If it exits non-zero after returning a run ID, check `air get` before resubmitting.

## Checking on a run

```bash
databricks air get <JOB_RUN_ID> -o json -p <profile>        # status, config, timing, failure reason
databricks air list -o json -p <profile>                    # your active runs
databricks air list --all-status -o json -p <profile>       # include finished runs
databricks air logs <JOB_RUN_ID> -p <profile>               # view logs for an existing run
```

Read the status from `.data.status` in the `air get -o json` envelope. The
terminal statuses are `SUCCESS`, `FAILED`, `TIMEDOUT`, `CANCELED`,
`INTERNAL_ERROR`, `SKIPPED`, `PREEMPTED`, `TERMINATED`, `UPSTREAM_FAILED`, and
`UPSTREAM_CANCELED`. An empty `air list` means you have no **active** runs,
not that the run is gone; use `--all-status` or `air get` to see a finished run.

**To wait for a run, make one streaming call, not a polling loop.** Use the log stream in [Monitoring a run](#monitoring-a-run) for progress and completion. One-off status or per-node log snapshots are fine for diagnosis, not extra waiters.

If the submit times out, the job may already exist. Use its run ID to follow it, not submit again. If you have no ID, retry only the identical submission with its original idempotency key. If no key was used, find the run with `air list --all-status`; if you can't identify it, ask the user before resubmitting.

If streaming isn't usable, use one time-limited status poller instead, about once a minute. Read `.data.status` and stop on a terminal status or command error; don't run it alongside a stream.

## Monitoring a run

Check `databricks air logs --help` for `--follow`. Current CLIs print available logs and exit unless you add `--follow`. Older CLIs without the flag stream an active run even with `--tail`; use `air get` for snapshots there.

**Make the log stream itself your waiter.** Use one of these:

```bash
# Stream all logs:
databricks air logs <JOB_RUN_ID> --follow -p <profile>

# For noisy logs, stream a few milestones, errors, and the script's result:
databricks air logs <JOB_RUN_ID> --follow -p <profile> 2>&1 \
  | grep --line-buffered -iE 'Environment setup started|<your milestones>|Traceback|Error|Execution Summary|Completed at'
```

Replace `<your milestones>` with a few lines that mark real progress, such as `Ray cluster ready|METRICS`, not every step. This filter pipe is an exception to the no-chaining guidance above; if it needs approval, ask rather than switching to a file.

Run the stream as a streaming monitor's command (for example, Claude Code's `Monitor`), in the background, or in the foreground with the shell tool's longest timeout. While it runs, carry on or end your turn; its notifications and exit tell you what happened. If it stops while `air get` still shows the run active, start it again.

The stream waits through PENDING, so silence is not completion. While it's pending, `air get -o json` shows why in `.data.status_message`. The log ends with an `Execution Summary` (`Completed at ...` or `ERROR: Script failed with exit code N after Ns`), even when there's no `Traceback`. When the stream exits, check `air get` for the final status.

These waits don't end with the run, so avoid them:

- A file written by the stream and followed with `tail -f`/`-F`: the follower outlives its writer.
- `pgrep -f` or `ps | grep` on the CLI: the search can match its own shell.
- A loop until one log line appears (`until ... | grep -q ...`): the run can end without printing it.
- A second waiter, sleep loop, wakeup, or Monitor polling `air get` or a file: it repeats the stream and can keep the session open after you answer.

For a progress snapshot on a current CLI, use `databricks air logs <JOB_RUN_ID> --tail 100 -p <profile>`; also `--node N`, `--minutes N`, `--retry N` (0-indexed), and `--download-to DIR`.

Before your final answer, stop anything you started to watch the run, unless it's still active and you've agreed to report back. Stopping a log stream does not cancel the workload.

**Loss, GPU utilization, and metric history live in MLflow.** The CLI streams
logs and status, not training metrics. The submit/status response includes the
MLflow experiment and run URL; echo it so the user can open the run in the
Databricks UI for loss curves, GPU utilization, and system charts.

## If a run fails

Get the failure reason, then pull the logs and surface the actual error to the
user:

```bash
databricks air get <JOB_RUN_ID> -o json -p <profile>             # termination_reason
databricks air logs <JOB_RUN_ID> --tail 500 -p <profile>         # latest attempt
databricks air logs <JOB_RUN_ID> --retry 0 --tail 500 -p <profile>   # first attempt
```

If the run was retried, the latest attempt's logs may show a different symptom
than the first failure; check `--retry 0`. On a multi-node run, check other
nodes with `--node N` when node 0 looks healthy.

`torchrun` workloads can print hundreds of `NCCL INFO` lines before the user's
error, so search the logs for `Traceback` or `Error` rather than reading them in
order. When creating a `UCDataset` fails, the traceback ends with the UC error,
such as `TABLE_DOES_NOT_EXIST` or `PERMISSION_DENIED`. Under DDP it's a single
long `rank 0 failed to build the Delta plan` line.
A `set both RANK and WORLD_SIZE or neither` error means the script wasn't launched
with `torchrun`. See the [UC data checklist](#training-data-in-unity-catalog).
A `TypeError` comparing `'float'` and `'str'` at optimizer or scheduler setup
means a hyperparameter was read without `float()`; see
[Parameters](#parameters-hyperparameters).

Show the failing traceback and let the user decide the fix. Before
resubmitting, set `max_retries: 0` so a deterministic error fails once.

## Serving a trained model

A model trained with `databricks air` is served as a
[custom model](https://docs.databricks.com/aws/en/machine-learning/model-serving/custom-models):
log it with MLflow, register it in Unity Catalog, and create a serving endpoint
on CPU or GPU compute. Before you create the endpoint, show the compute type
and size it bills for and ask the user to approve it.

Model Serving applies
[express deployment](https://docs.databricks.com/aws/en/machine-learning/model-serving/express-deployments)
automatically to eligible models, with no registration parameter.

To serve with the library versions you tested, without pinning `torch` or
CUDA, package the notebook environment when you register the model. This
requires:

- Logging and registering from an AI Runtime notebook to serve on GPU, or from
  a serverless notebook to serve on CPU, with `mlflow>=3.12` and
  `databricks-sdk>=0.102.0`.
- Registering with
  `mlflow.register_model(..., env_pack="databricks_model_serving")`. Do not use
  `registered_model_name=` on `log_model`: it does not accept `env_pack` and
  registers a standard model.
- An environment of at most 200 GB.

For LLMs, use
[Custom LLM Serving](https://docs.databricks.com/aws/en/machine-learning/model-serving/serve-custom-llms),
which packages the environment the same way and starts an OpenAI-compatible
server such as vLLM from the model's `entrypoint` metadata.

GPU `workload_type` names map to different GPUs per cloud. For example,
`GPU_LARGE` is an L40S (48 GB) on AWS and an A100 (80 GB) on Azure. See the GPU
table on the Custom LLM Serving page.

## Custom Docker images

Use a custom Docker image instead of `environment.version` when your workload
needs specific system libraries, CUDA extensions (flash-attn, apex, custom
kernels), or dependencies that do not fit `environment.dependencies`.

**Read [docker-images.md](docker-images.md)** for step-by-step guidance on:

- Using Databricks-provided base images, including CUDA 13 images for B300
- Dockerfile patterns
- Pre-build compatibility checklist (CUDA/driver, PyTorch, NCCL, EFA/RDMA)
- Pushing images with `databricks air images push` and running them with
  `environment.unity_catalog_image`
- Troubleshooting runtime errors such as `ssl.SSLError` on FIPS hosts
