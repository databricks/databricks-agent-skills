# Writing Unit Tests for Code in a Databricks Notebook

Read this in addition to [`../writing-unit-tests.md`](../writing-unit-tests.md) when the user asks you to generate unit tests for code in a Databricks notebook or to refactor or productionize Python notebook code.

**Notebooks cannot be imported by a Python test file.** A test file does `from my_module import compute_foo` to exercise the code under test; there is no analogous `from my_notebook import compute_foo`. That is the core reason for the extract-refactor-test workflow below: get the testable logic into a real module first, then test the module.

## The 3-step extract-refactor-test workflow

For every test-generation or productionization request that targets notebook code, follow these steps in order. Tell the user what you're doing at each step.

For research notebooks, extract reusable feature preparation, model construction, training helpers, and evaluation logic. Keep data loading, widgets, MLflow run, registration, and serving orchestration, and rendering in the notebook unless the user explicitly asks to move them. Preserve those calls and their parameters so existing train, register, and serve behavior does not change.

### Step 1 — Extract testable logic into a Python module

Identify the cells (or fragments of cells) that contain pure, testable logic — typically functions, classes, and reusable transformations. Use an existing project source layout when one is present; otherwise, move them into a new `.py` file in the same workspace folder as the notebook.

Rules for extracting:

- **Move whole functions and classes, not snippets.** If a function isn't yet defined, wrap the testable logic into one with a clear name first.
- **Reuse an existing module in the extraction destination.** Before creating a new module, check for a `utils.py`, `helpers.py`, or similarly named module and extend it rather than creating a parallel file.
- **Make magic variables explicit parameters.** If the cell uses `spark`, `dbutils`, `display`, or any other notebook-injected global, the extracted function MUST take it as a parameter so tests can pass a controlled instance. See [Magic variables](#magic-variables) below.
- **Leave non-testable cells in the notebook.** Cells that only call `display(df)`, `dbutils.widgets.get(...)`, mount filesystems, or otherwise produce side effects without returning a value belong in the notebook, not the module.

If the notebook's workspace folder is ambiguous or you have any doubt about where the new module should live, ask the user first. When you ask, give enough context that the user understands you're creating a separate Python module because notebooks can't be imported.

### Step 2 — Refactor the notebook to import from the module

After extracting, edit the notebook so the original cells now import and call the extracted functions instead of defining them inline. Ask the user before you run the notebook end-to-end; after it runs, fix any import or behavior regressions.

### Step 3 — Write tests against the module

Create a test file that exercises the extracted module. The tests target the `.py` file you created in Step 1, not the notebook.

- For Spark-dependent code, inject a Spark session via a fixture rather than relying on a global. See [Magic variables](#magic-variables).
- Cover the **specific behavior** of each extracted function: assert on return values, transformation outputs, and error cases.
- Cover **edge cases** that the function's parameter types make plausible (empty inputs, zero/negative numbers, off-by-one boundaries, missing optional fields, error paths).
- Run the generated tests and report their actual result.

## Magic variables

Notebook code routinely uses globals that don't exist when the same code runs as a normal Python module:

- `spark` — the SparkSession injected by the notebook runtime.
- `dbutils` — Databricks utility namespace (widgets, secrets, fs, notebook).
- `display` — the notebook's rendering function for DataFrames and visualizations.
- `sqlContext`, `sc` — legacy Spark globals.

Two correct patterns for handling them:

### Pattern A — Explicit parameter injection (preferred)

Refactor the extracted function so the magic object is an explicit parameter. The notebook still calls it with the global, but tests can pass a controlled fixture.

```python
# In the extracted module
def filter_active_bookings(spark, table_name: str):
    return spark.read.table(table_name).filter("status = 'ACTIVE'")
```

```python
# In the test file
import pytest
from pyspark.sql import SparkSession
from my_module import filter_active_bookings

@pytest.fixture(scope="module")
def spark():
    # `scope="module"` reuses the JVM session across tests in the file — a fresh
    # SparkSession costs 5-15s on first build, so function scope makes suites slow.
    session = SparkSession.builder.master("local[1]").appName("test").getOrCreate()
    yield session
    session.stop()


def test_filter_active_bookings_keeps_only_active_rows(spark):
    spark.sql("CREATE OR REPLACE TEMP VIEW raw AS SELECT 'a' id, 'ACTIVE' status UNION ALL SELECT 'b', 'CANCELLED'")
    result = filter_active_bookings(spark, "raw").collect()
    assert [row.id for row in result] == ["a"]
```

**Use a local `SparkSession` (`master("local[1]")`), not `DatabricksSession`.** Unit tests must run in any environment that runs Python — laptops, CI runners, sandboxed eval workers — none of which have a remote Databricks runtime attached. `DatabricksSession.builder.getOrCreate()` requires a live workspace connection and will fail outside the notebook; a local `SparkSession` spins up an in-process JVM and works everywhere. Pick `DatabricksSession` only if the user explicitly says the tests will run from inside a Databricks runtime.

### Pattern B — Mock the dependency (when injection isn't practical)

If the magic object is used deep inside the extracted code and threading a parameter through is invasive, accept a callable or use a fixture that monkeypatches the symbol.

```python
def test_get_widget_value_returns_user_input(monkeypatch):
    class FakeWidgets:
        def get(self, name): return "user_input_value"
    class FakeDbutils:
        widgets = FakeWidgets()
    monkeypatch.setattr("my_module.dbutils", FakeDbutils())
    assert get_widget_value("name") == "user_input_value"
```

**Never** test code that calls `display(...)` directly — `display` produces UI output, not a return value. Extract the DataFrame-building logic, test that, and leave the `display(...)` call in the notebook.

## What NOT to extract

Some cells aren't worth extracting and shouldn't be touched:

- Pure `display(...)`, `print(...)`, or other rendering-only cells.
- `dbutils.widgets.get(...)`, `dbutils.widgets.text(...)` — widget I/O stays in the notebook.
- `%pip install`, `%sh`, or other magic commands.
- Cells that mount file systems, set up workspace configuration, or do one-time setup with no return value.
- Markdown cells.

If the entire notebook is composed of these, tell the user there's nothing testable to extract and stop. Don't fabricate testable logic.
