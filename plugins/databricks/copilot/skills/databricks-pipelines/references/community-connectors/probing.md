# Step 2 — Probe the live API

Purpose: settle auth, pagination, and the incremental cursor against the **real API**
before writing a connector. Seconds per probe, versus minutes per pipeline run.

Run these Python probes on Databricks compute, where the chosen secret scope is accessible.
For a classic all-purpose cluster, use `databricks api post /api/1.2/contexts/create`, then
`/api/1.2/commands/execute` with the returned context ID, and read `/api/1.2/commands/status`.
Keep the same cluster and context for related commands; these endpoints do not support serverless.
For serverless, import a Python notebook with `databricks workspace import --format SOURCE
--language PYTHON --file <notebook.py>`, submit it with `databricks jobs submit --json @run.json`,
and inspect `jobs get-run` and `jobs get-run-output` for its task run. Each run is a fresh session:
include imports and secret-scope lookup in the notebook, and return only non-secret results with
`dbutils.notebook.exit`. Never run Spark/dbutils snippets as ordinary local Python.

## Handling the credential

The user's secret must not end up pasted into a notebook cell, committed to a
workspace file, or echoed into chat.

**Preferred — Databricks secret scope.** If they already have one, or will make one:

```python
token = dbutils.secrets.get(scope="my_scope", key="my_source_token")
```

Never print or return the credential, even if secret redaction is enabled.

**No secret scope yet:** ask the user to create one and enter the credential with
`databricks secrets put-secret <scope> <key>` through its interactive prompt or stdin.
Never put the credential in command arguments, notebook source, files, or chat.
Either way, **Step 5 needs the credential in a UC connection** — that is where it
belongs permanently, and the connector reads it from there via connection-option
injection, never from code.

## Probe 1 — Auth

Smallest authenticated call the API offers (`/me`, `/account`, or a 1-item list).

Confirm: the auth header shape (`Authorization: Bearer`, `X-API-Key`, basic), the
base URL, and the API version prefix. Print **status code and response keys** — not
the raw body, which may contain both PII and your token echoed back.

```python
import requests, json
r = requests.get(f"{base_url}/me", headers=headers, timeout=30)
print(r.status_code, list(r.json().keys())[:20] if r.ok else r.text[:300])
```

## Probe 2 — Pagination

**Fetch page 2.** Do not infer pagination from documentation; docs are wrong about
this constantly.

Determine which mechanism it is:

- **Cursor/token** — response carries `next_cursor` / `next_page_token` / a `Link`
  header. Most common, and the easiest to get right.
- **Offset/limit** — `?offset=100&limit=100`. Watch for a max page size, and for
  duplicates/skips if the underlying data shifts mid-pagination.
- **Page number** — `?page=2`. Same caveat.

Record: the parameter names, the max page size the API actually honors (ask for 1000
and see what you get), and **how the API signals the last page** — empty array,
absent cursor, or a `has_more: false`. That signal is what makes your offset
converge, so get it from a real final page.

## Probe 3 — The incremental cursor

Skip only if the user wants a snapshot every run.

Find a field that is **monotonic** and **server-side filterable**:

```python
# Does the filter parameter actually work, or is it silently ignored?
r1 = requests.get(f"{base_url}/items", headers=headers, timeout=30)
r2 = requests.get(f"{base_url}/items",
                  headers=headers,
                  params={"updated_since": "2099-01-01T00:00:00Z"},
                  timeout=30)
print(len(r1.json().get("data", [])), len(r2.json().get("data", [])))
```

An ignored filter parameter returns the **same count** for both — a silent trap that
looks like a working incremental connector while re-ingesting everything forever.
If the far-future filter returns a full page, the parameter is not working.

Also verify:
- The field advances on update, not only on create (`updated_at`, not `created_at`,
  for `cdc`).
- Its precision. Second-granularity timestamps with many records in the same second
  need an inclusive filter plus dedupe on primary key, or you lose rows at page
  boundaries.
- Whether deletes are retrievable at all. If not, the table is `cdc`, not
  `cdc_with_deletes` — do not claim deletes you cannot read.

## Probe 4 — One real record per table

Fetch one record per table the user asked for, and derive the schema from **actual
data**:

```python
rec = r.json()["data"][0]
print(json.dumps({k: type(v).__name__ for k, v in rec.items()}, indent=2))
```

Note nested objects (→ nested `StructType`), integer magnitudes (→ `LongType`), and
fields that are absent rather than null in some records.

## Probe 5 — Rate limits

Check response headers for `X-RateLimit-*` / `Retry-After`, and the documented quota.
The connector needs backoff on 429, and the user should know the ceiling before they
schedule the pipeline.

## Before moving to Step 3

You should be able to state, from real responses: auth shape, pagination mechanism +
last-page signal + max page size, cursor field + verified server-side filtering, one
record shape per table, and rate limits.

Anything still unknown, say so — do not fill the gap with an assumption from the
vendor docs.
