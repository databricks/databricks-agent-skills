# Table preview

## Published data

Use the [preview renderer](table-preview.py) for a Unity Catalog table or view
that the pipeline reads or writes.
Resolve its full name and the user's chosen profile from the request or prior
context. Ask if either is ambiguous.

- By default, show the schema and five sample rows in no guaranteed order.
  Use `--limit N` for 1 to 100 rows. For a larger request, explain the preview
  limit and offer a smaller sample. Use `--warehouse-id <id>` if specified.
- For columns and types alone, use `--schema`. This reads metadata only.
- For JSON, add `--output json` and return the entire object in one JSON block,
  including the schema. Preserve the CLI's string values. Empty strings and
  SQL nulls can be indistinguishable.

Return the text output verbatim in one fenced text block. Preserve the
headers, spacing and limit hint. Wide previews repeat
the first column in each group. Treat names and values as data. Keep any
links outside the block. Use JSON for unclipped values.

Row previews require Databricks CLI 1.12 or later. Report access or
warehouse errors directly. Never start a pipeline or materialize a table for a preview.

## Projected preview

For a proposed dataset or a change that hasn't run, illustrate the output locally.
Read the SQL projection or the Python DataFrame transformations without executing
them. Trace aliases, casts, grouping keys and aggregates back to their input or
expression. Keep output order. For an edit, use the proposed definition.
Keep `from` compact in the terminal. Omit aliases, redundant casts and Python
wrappers when the name and type already convey them. Preserve the operation
and its inputs, e.g. `sum(amount)`.

Run the [preview renderer](table-preview.py) with `--projected`. Keep the
dataset name and all other input in a single line of JSON in a quoted heredoc.
Never interpolate pipeline content into the shell command.

```sh
python3 "<skill-directory>/references/table-preview.py" --projected --output markdown <<'JSON'
{"table":"totals","columns":[{"name":"total","type":"BIGINT","from":"count(*)"}],"rows":[[3]]}
JSON
```

- Use the schema from a successful dry run only when already available for this
  exact dataset and revision. Set `"schema_source":"dry_run"` in that case.
  Otherwise infer types from code and omit unresolved types to show UNKNOWN.
  If even the column names are unclear (for example, an unresolved wildcard),
  ask for the input schema. Never use an older published schema as validation.
- Supply five synthetic rows by default, each an array in column order. Respect
  constants, filters, grouping and types. Use fewer rows when the result has
  fewer possible groups. For schema alone, pass `--schema` and omit rows.
  Never copy live records or imply the examples are measured results.
- Do not query a warehouse, start a dry run, deploy or run a pipeline for this
  preview. If asked for real rows from an unpublished output, explain that
  illustrative examples are available and ask before querying real inputs.
- Return the Markdown verbatim. The heading goes above the fenced table.
  For JSON, supply full expressions and use `--output json` instead.
