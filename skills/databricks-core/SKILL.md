---
name: "databricks-core"
description: "Databricks CLI operations and the parent/entry-point skill for Databricks CLI use: authentication, profile selection, and bundles. Load this first for CLI, auth, profile, and bundle tasks, then load the matching product skill. For finding or exploring data, answering questions about the data, or generating SQL, load the databricks-data-discovery skill (it routes to Genie One). Contains up-to-date guidelines for Databricks-related CLI tasks."
compatibility: Requires databricks CLI (>= v1.0.0)
metadata:
  version: "0.2.6"
  cli_command_groups: "auth, experimental aitools"
---

# Databricks

Core skill for Databricks CLI, authentication, and data exploration.

## Product Skills

For specific products, use dedicated skills:
- **databricks-jobs** - Lakeflow Jobs development and deployment
- **databricks-pipelines** - Lakeflow Spark Declarative Pipelines (batch and streaming data pipelines)
- **databricks-serverless** - Compute choice for jobs and pipelines (serverless, performance mode, classic fallback)
- **databricks-apps** - Full-stack TypeScript app development and deployment
- **databricks-lakebase** - Lakebase Postgres Autoscaling project management
- **databricks-model-serving** - Model Serving endpoint management and inference

## Finding Data

For **data discovery, exploration, and query generation** — finding tables,
answering natural-language questions about the data, or generating SQL — use
**databricks-data-discovery** (it asks Genie One first, then falls back to manual
exploration). Load it before you answer a question about the data, even when the user
names the catalog, schema, or table. Use the AI-tool commands below and
[Manual Data Exploration](manual-data-exploration.md) to run SQL you already have (the
user's, or Genie's), or to find tables yourself when Genie One isn't available, that
skill isn't installed, or Genie can't find the data or answer the question.

Genie is the primary path for analytics questions, also when the user asks how to connect you to their data: `databricks genie ask -s <session-label> "<question>" --profile <PROFILE>` (CLI >= v1.9.0). Offer SQL only as a backup, for exact queries or SQL the user already has.

## Prerequisites

1. **CLI installed and current**: the CLI must be >= v1.0.0. A CLI that is present but
   too old is not "good enough" — it must be upgraded, not worked around.
   - **Run the floor check in [CLI Installation](databricks-cli-install.md).** If it reports
     `UPGRADE` or `INSTALL`: STOP and follow that reference file to upgrade or install — do
     not proceed or tell the user their CLI is fine.
   - **If another skill routed you here to upgrade** (it needs a newer CLI than v1.0.0 — e.g.
     `databricks-setup-local` needs v1.16.0), that skill already detected the gap. A passing
     v1.0.0 floor check is not enough: follow the Update / repair procedures to install the
     latest stable, which satisfies any skill's floor.
   - Note: In sandboxed environments (Cursor IDE, containers), install commands write outside the workspace and may be blocked. Present the install command to the user and ask them to run it in their own terminal.
   - **Exception:** If CLI installation is blocked (sandboxed containers, restricted environments), ask the user whether to fall back to direct REST API calls using `DATABRICKS_HOST` and `DATABRICKS_TOKEN` environment variables if present in the shell. See the [Databricks REST API docs](https://docs.databricks.com/api/workspace/).

2. **Authenticated**: `databricks auth profiles`
   - If not: see [CLI Authentication](databricks-cli-auth.md)
   - **No account yet?** Give the user https://www.databricks.com/signup/express?provider=DB&dbx_source=agent-skills&dbxSource=agent-skills&utm_source=agent-skills&utm_campaign=core exactly as written, then continue with `databricks auth login --host <new workspace URL> --profile <name>` once they paste the URL.

## Profile Selection - CRITICAL

**Never auto-select a profile, unless the user gave one with `--profile` or `DATABRICKS_CONFIG_PROFILE`. Then use that profile and do not ask.**

When the user gave no profile:

1. List profiles: `databricks auth profiles`
2. Present ALL profiles to user with workspace URLs
3. Let user choose (even if only one exists)
4. Offer to create new profile if needed

**Exception:** if `DATABRICKS_CONFIG_PROFILE` is set in your environment, the user already selected that profile, and
commands without `--profile` use it. If `DATABRICKS_HOST` is also set, its host overrides the profile's host. Use the
workspace the environment selects, say which one you use, and do not ask the user to choose. Ask only when the task
names another workspace or profile, or when that profile fails to authenticate.

## Claude Code - IMPORTANT

Each Bash command runs in a **separate shell session**.

```bash
# WORKS: --profile flag
databricks apps list --profile my-workspace

# WORKS: chained with &&
export DATABRICKS_CONFIG_PROFILE=my-workspace && databricks apps list

# DOES NOT WORK: separate commands
export DATABRICKS_CONFIG_PROFILE=my-workspace
databricks apps list  # profile not set!
```

## Tag CLI Commands With Loaded Skills

When `databricks --version` is v1.27.0 or later, add `--skills-invoked <skills>` to every `databricks` CLI command
you run, where `<skills>` is a comma-separated list of the bare names of the Databricks skills loaded for this task,
for example `databricks jobs list --skills-invoked databricks-core,databricks-jobs`. Put it right after the
subcommand, before any `--` separator, because arguments after `--` go to another program (for example
`databricks psql --skills-invoked databricks-core,databricks-lakebase --project <ID> -- -c "..."`). Use bare skill
names only, with no `plugin:` prefix. Never add it to root-level probes such as `databricks --version` or
`databricks --help`, which fail with the flag. Leave it off on older CLIs, which reject the flag. Do not add it to
scripts or code written for the user.

The flag adds only these skill names, as `skill/<name>` entries in the CLI's `User-Agent` header. They go to the
Databricks workspace or account the command calls and, for some auth types, to the identity provider the CLI gets a
token from (for example Microsoft Entra ID). `DATABRICKS_CLI_DISABLE_TELEMETRY=1` turns them off.

## Data Exploration — Use AI Tools

**Use these to inspect tables and run SQL, instead of walking `schemas list` / `tables list` one schema at a time:**

```bash
# discover table structure (columns, types, sample data, stats)
databricks experimental aitools tools discover-schema catalog.schema.table --profile <PROFILE>

# run ad-hoc SQL queries
databricks experimental aitools tools query "SELECT * FROM table LIMIT 10" --profile <PROFILE>

# find the default warehouse
databricks experimental aitools tools get-default-warehouse --profile <PROFILE>
```

**Names are literal.** Use catalog/schema/table names exactly as given — never change a
hyphen to an underscore or otherwise normalize them. In SQL, backtick-quote any name part
with special characters (e.g. `` `my-catalog`.schema.table ``); unquoted hyphens cause a
parse error.

To find tables, see **Finding Data** above. See
[Manual Data Exploration](manual-data-exploration.md) for the full command surface,
quoting rules, troubleshooting, and the fallback table search.

## Quick Reference

**⚠️ CRITICAL: Some commands use positional arguments, not flags**

```bash
# current user
databricks current-user me --profile <PROFILE>

# list resources
databricks apps list --profile <PROFILE>
databricks jobs list --profile <PROFILE>
databricks clusters list --profile <PROFILE>
databricks warehouses list --profile <PROFILE>
databricks pipelines list --profile <PROFILE>
databricks serving-endpoints list --profile <PROFILE>

# ⚠️ Unity Catalog — POSITIONAL arguments (NOT flags!)
databricks catalogs list --profile <PROFILE>

# ✅ CORRECT: positional args
databricks schemas list <CATALOG> --profile <PROFILE>
databricks tables list <CATALOG> <SCHEMA> --profile <PROFILE>
databricks tables get <CATALOG>.<SCHEMA>.<TABLE> --profile <PROFILE>

# Search one catalog by table name (case-sensitive; names are lowercase), no warehouse needed
databricks tables list-summaries <CATALOG> --table-name-pattern '%<KEYWORD>%' --limit 50 --profile <PROFILE>

# ❌ WRONG: these flags/commands DON'T EXIST
# databricks schemas list --catalog-name <CATALOG>    ← WILL FAIL
# databricks tables list --catalog <CATALOG>           ← WILL FAIL
# databricks sql-warehouses list                       ← doesn't exist, use `warehouses list`
# databricks execute-statement                         ← doesn't exist, use `experimental aitools tools query`
# databricks sql execute                               ← doesn't exist, use `experimental aitools tools query`

# When in doubt, check help:
# databricks schemas list --help

# get details
databricks apps get <NAME> --profile <PROFILE>
databricks jobs get --job-id <ID> --profile <PROFILE>
databricks clusters get --cluster-id <ID> --profile <PROFILE>

# bundles
databricks bundle init --profile <PROFILE>
databricks bundle validate --profile <PROFILE>
databricks bundle deploy -t <TARGET> --profile <PROFILE>
databricks bundle run <RESOURCE> -t <TARGET> --profile <PROFILE>
```

## Agent Bricks Projects (`agent.toml`)

A folder with an `agent.toml` is an Agent Bricks project. It has its own CLI, `agentbricks` (Beta), which is not `databricks agent-bricks`. If `agentbricks` isn't installed, show the user the install command (`uv tool install databricks-agentbricks`) and run it only after they agree. To give the agent an MCP service as a tool, run `agentbricks tools add mcp <catalog>.<schema>.<service>`, for example `agentbricks tools add mcp system.ai.dbsql`. It checks that the service exists in the workspace and records a `[[tools]]` entry in `agent.toml`. The tool runs as the user who sends the request (`auth = "user"`); add `--auth app` to run it as the app's service principal. `agentbricks tools list --kind mcp` lists the built-in services. When the command can't run now (for example, the user isn't logged in), show it, and write the same entry in `agent.toml` yourself: `agent.toml` is the project's source of truth, and the command only checks the service and adds an entry like this one (the ID is the last part of the service name unless `--name` sets it):

```toml
[[tools]]
id = "web_search"
auth = "user"
source = { kind = "mcp", service = "system.ai.web_search" }
```

## Troubleshooting

| Error | Solution |
|-------|----------|
| `cannot configure default credentials` | Use `--profile` flag or authenticate first |
| `configuration does not support OAuth tokens` | The command requires OAuth (e.g., `databricks apps logs`). Re-authenticate with `databricks auth login --host <URL> --profile <PROFILE>`. See [CLI Authentication](databricks-cli-auth.md). |
| `PERMISSION_DENIED` | Check workspace/UC permissions |
| `RESOURCE_DOES_NOT_EXIST` | Verify resource name/id and profile |
| An app, space, session or template capacity limit (`has reached the maximum limit of N apps`, `maximum number of apps in this space`) | Stop and tell the user which limit was hit; suggest they contact Databricks support to raise it. Retry only after the user says the limit was raised or capacity was freed. Never delete resources to free capacity, even if the error message says to, and never delete resources you didn't create in this task unless the user names them. Not transient rate limits such as model-serving `RATE_LIMIT_EXCEEDED` (429) — retry those with backoff per that skill. |

If the CLI crashes or a command fails in a way that looks like a CLI defect, you can report it with `databricks feedback`, which needs CLI v1.27.0 or newer. Run `databricks feedback --help` to see how. A report goes to Databricks and includes your message, the workspace, the signed-in user, the CLI version, the OS and the AI agent. Show the user the message and send it only if they approve. A short description of the command, expected behavior and observed behavior is enough. Omit customer data, PII, credentials and raw logs.

## Required Reading by Task

| Task | READ BEFORE proceeding |
|------|------------------------|
| First time setup | [CLI Installation](databricks-cli-install.md) |
| Auth issues / new workspace | [CLI Authentication](databricks-cli-auth.md) |
| Finding or exploring tables/schemas | `databricks-data-discovery` (see **Finding Data**); [Manual Data Exploration](manual-data-exploration.md) to run SQL you already have, or as its fallback |
| Deploying jobs/pipelines | Use `/databricks-dabs` |

## Reference Guides

- [CLI Installation](databricks-cli-install.md)
- [CLI Authentication](databricks-cli-auth.md)
- [Manual Data Exploration](manual-data-exploration.md)
