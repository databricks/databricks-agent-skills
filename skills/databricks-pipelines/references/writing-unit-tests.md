# Writing Unit Tests for Databricks Python Code

Use this skill when the user asks you to generate unit tests for Python code, including PySpark transformations, or to refactor Python notebook code into modular, tested code.

## Test Framework Requirements

**IMPORTANT: You MUST use pytest as the testing framework. Do NOT use unittest.**

- Use pytest fixtures for setup/teardown instead of unittest's setUp/tearDown.
- Use pytest assertions (`assert` statements) instead of `self.assertEqual`, `self.assertTrue`, etc.
- Use `pytest.raises` for exception testing instead of `self.assertRaises`.

## General Guidelines

- Prefer using PySpark's built-in dataframe testing utilities for comparing expected vs actual output.
- Use fixtures to manage Spark session setup and teardown when Spark execution is required by the test.
- Write code as if you are generating a new Python file — include all imports needed to run the file.
- Give a short explanation of what each test verifies; do not repeat the guidelines back to the user.
- Always use the createAsset tool to create new test files.

If the code under test currently lives in a Databricks notebook, or the user asks to productionize or modularize a Python notebook, also read [`writing-unit-tests/SKILL-notebook.md`](writing-unit-tests/SKILL-notebook.md). Notebooks cannot be imported by a test file, so an extra extract-refactor-test workflow applies before the tests can be written.
