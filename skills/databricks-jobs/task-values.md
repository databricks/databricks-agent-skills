# Task values

A task value can hold up to 8 MB once serialized to JSON.

- Pass a result that fits as one task value: call `dbutils.jobs.taskValues.set()` in the notebook or Python task that produces it, and `dbutils.jobs.taskValues.get()` in the task that needs it. Do not stage it in a table or file first, and do not split it across several keys.
- For more than 8 MB, write the data to a table or to a file in a Unity Catalog volume, and pass the table name or file path as a task value.
- A parameter reference such as `{{tasks.extract.values.paths}}` has its own limits: 10,000 characters in task parameters and `condition_task` operands, and 49,344 characters in a For Each task's `inputs`. Read a larger value with `get()` instead.
- The tasks that set and read a value over 48 KB must run on Databricks Runtime 19 and above, or on serverless environment version 6 and above.
- No setting raises these limits. Never suggest one.

## Example

```python
# Notebook of the task "extract"
paths = [file.path for file in dbutils.fs.ls("/Volumes/<catalog>/<schema>/<volume>/")]
dbutils.jobs.taskValues.set(key="paths", value=paths)

# Notebook of the task "load", which depends on "extract"
paths = dbutils.jobs.taskValues.get(taskKey="extract", key="paths", debugValue=[])
```
