# Databricks Connect (Recommended Default)

**Use when:** Running Spark code locally that executes on Databricks serverless compute. This is the fastest, cleanest approach for data generation, ETL, and any Spark workload.

## Why Databricks Connect First?

- **Instant iteration** — Edit file, re-run immediately
- **Local debugging** — IDE debugger, breakpoints work
- **No cold start** — Session stays warm across executions
- **Clean dependencies** — `withDependencies()` installs packages on remote compute

## Requirements

- **Python 3.12** (databricks-connect >= 16.4 requires it)
- **databricks-connect >= 16.4** package
- **~/.databrickscfg** with serverless config

## Setup

**Python 3.12 required.** If not available, install it (uv or other). If install fails, ask user—don't auto-switch modes.

Use the default profile. Ask the user before adding to or overwriting `~/.databrickscfg`:
```ini
[DEFAULT]
host = https://your-workspace.cloud.databricks.com/
serverless_compute_id = auto
auth_type = databricks-cli
```

## Usage Pattern

```python
from databricks.connect import DatabricksSession

# Install dependencies locally first: uv pip install faker holidays
spark = (
    DatabricksSession.builder
    .profile("my-workspace")  # optional: use a specific profile from ~/.databrickscfg
    .serverless(True)
    .getOrCreate()
)

# Spark code now executes on Databricks serverless
df = spark.range(1000)...
df.write.mode('overwrite').saveAsTable("catalog.schema.table")
```

## Not available over Databricks Connect

From the Databricks Connect for Python limitations page. Replace these when you port notebook code:

| Not available | Use instead |
|---------------|-------------|
| `CREATE TABLE <name> AS SELECT ...` (also `CREATE OR REPLACE TABLE ... AS SELECT`) | `spark.sql("SELECT ...").write.saveAsTable("<name>")` |
| `display()` and `dataframe.display()` | `.show()` |
| Spark Context (`sc`) and RDDs, and libraries that use them | DataFrame APIs, such as `spark.createDataFrame(...)` |

Also not available: Databricks Utilities `credentials`, `library` and `notebook workflow`, and changing the log4j log level through `SparkContext`.

## Common Issues

| Issue | Solution |
|-------|----------|
| `Python 3.12 required` | create venv with correct python version |
| `serverless_compute_id` error | Ask the user before adding or overwriting `serverless_compute_id` in `~/.databrickscfg`; set it to `auto` |
| `ModuleNotFoundError` inside UDF | Install the package locally: `uv pip install <package>` |
| `PERSIST TABLE not supported` | Don't use `.cache()` or `.persist()` with serverless |
| `broadcast` is used | Don't broadcast small DF using spark connect, have a small python list instead or join small DF |

## When NOT to Use

Switch to **[Serverless Job](2-serverless-job.md)** when:
- one-off execution
- Heavy ML training that shouldn't depend on local machine staying connected
- Non-Spark Python code (pure sklearn, pytorch, etc.)

Switch to **[Interactive Cluster](3-interactive-cluster.md)** when:
- Need state across multiple separate tool calls
- Need Scala or R support
