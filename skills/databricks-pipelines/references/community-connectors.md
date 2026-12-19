# Build a Lakeflow community connector

Take a source system from "I want to ingest this" to data landing in Unity Catalog
tables, for a source that has **no existing connector**.

## Before you start — read this

**Verify before you author.** You are working against a live third-party API with a
slow feedback loop: a pipeline update takes minutes, and a connector that runs green
can still ingest wrong data (a non-monotonic cursor, an untyped `MapType` schema, a
missing primary key silently making SCD_TYPE_1 a no-op). None of those fail loudly on
run one; they show up as drift on run three.

So do not author from vendor documentation alone and hope a pipeline run catches it.
Step 2 probes the real API and costs seconds. Spend it.

**Say only what you actually did.** Report steps you ran and results you saw. If you
skip a step, or a check does not apply, say so plainly. Never describe a test run,
credential setup, or pipeline update you did not perform.

**Never build on an existing connector in the workspace.** Do not search for or reuse an
existing community-connector folder or pipeline — editing one corrupts a pipeline the user
still depends on. This connector gets its own fresh `<source_name>_<timestamp>` clone
folder. Repoint an existing pipeline only with the user's approval; never clone over its root.

## First — is a connector actually needed?

Check before writing any code:

- **A connector may already exist.** A couple dozen community connectors ship
  already. The authoritative list is in the workspace UI under **Add data →
  Community connectors** — check there rather than guessing from a name, since the
  set changes and some connectors are hidden per workspace. If the user's source is
  listed, they need configuration, not authoring — point them at that flow and stop.
- **Files rather than an API?** For cloud object storage (S3, ADLS, GCS), Unity
  Catalog volumes, Google Drive, or SharePoint, use the `file-ingestion-and-processing`
  and `spark-declarative-pipelines` skills instead.
- **A managed connector may cover it.** Databricks-managed Lakeflow Connect
  connectors exist for major SaaS sources (Salesforce, Workday, NetSuite and others)
  and are supported, unlike community connectors. Prefer them when available.

This skill is for the remaining case: an HTTP/REST API with no existing connector.
If the user has already said no connector exists, take that as given — mention the
Add data check in one line at most, then lead with authoring a community connector.

## Why not a callable source + AUTO CDC FROM SNAPSHOT?

`create_auto_cdc_from_snapshot_flow` with a Python callable that calls the API looks
simpler, but for a REST source it is a full reload in disguise: every run re-pulls
every record from the API and diffs the snapshots. That ignores the user's
incremental requirement, spends the API's rate limit on unchanged rows, and has no
place to keep a cursor or pagination state between runs. A community connector keeps
its offset across runs and fetches only what changed.

Lead with the community connector. Mention snapshot CDC only as a fallback for small
objects where a full pull per run is acceptable.

## When only recommending an approach

For recommendations, describe the plan from the user's stated context without implementing it
or requiring access to their existing connector. Do not search unrelated workspace folders
for it. For new authoring, start with live auth,
pagination and server-side cursor probes (Step 2). For deployment, read the pipeline reference
(Step 5); for sharing, wheel/import errors or publishing, read the publishing reference (Step 6).

## What the user needs

- Serverless or a cluster you can run code on.
- Credentials for the source system.

Community connectors are community-maintained and are **not** covered by Databricks
SLAs or support. Say so if the user seems to expect a supported connector.

## Workflow

### Step 1 — Scope the source

Ask the user if implementation requires any of the following missing information. Do not guess:

- Which source system, and which **tables/objects** — start with 1–3, not everything
  the API exposes.
- Auth shape: API key / bearer token / basic auth / OAuth 2.0.
- Whether they need **incremental** ingestion or a full snapshot each run.

### Step 2 — Probe the live API

Read [the probing reference (`community-connectors/probing.md`)](community-connectors/probing.md) and follow it.

Goal: settle **auth, pagination, and the incremental cursor** against the real API
before writing a connector. Run Python on Databricks compute as described in the probing reference.

Do not go on to author a connector until you have, from real responses: a successful
authenticated call; the pagination mechanism confirmed by fetching page 2; a cursor
field verified to filter server-side (if incremental is wanted); and one real record
per table.

If the probe contradicts the vendor docs, **the probe wins** — and tell the user about
the discrepancy.

### Step 3 — Start from the example connector, then modify it

**Do not author a connector from a blank file.** Import the OSS repo's example
connector as a Git folder and modify it. Read
[the connector template (`community-connectors/template.md`)](community-connectors/template.md) for the exact clone
parameters and rename steps.

**Clone into a fresh folder, and never touch an existing connector.** Always clone into a
**new** `<source_name>_<timestamp>` folder. Do **not** clone into an existing pipeline's
root (it fails with `RESOURCE_ALREADY_EXISTS`), and do **not** search the workspace for an
existing community-connector folder or pipeline to build on — editing one silently
corrupts a pipeline the user still relies on. If an already-open pipeline needs to run this
connector, read its settings and show the proposed change before asking to repoint its
`root_path` to the new folder's `src/`. Use `databricks pipelines update` only after approval.
[The connector template (`community-connectors/template.md`)](community-connectors/template.md) has the rule.

Two reasons this is the supported path, not a shortcut:

- The example arrives with the framework packages it imports (`interface`, `libs`,
  `pipeline`, `sparkpds`), so imports resolve and you can read the **real**
  `lakeflow_connect.py` rather than a copy of it that may have drifted.
- `sources/example/example.py` already has the correct class shape, offset handling,
  and schema idioms. Editing it is less error-prone than reproducing them.

Then apply the Step 2 probe output — real field names, real types, real pagination.
[The interface reference (`community-connectors/interface.md`)](community-connectors/interface.md) documents the contract
and the rules whose violation corrupts data silently; follow those exactly.

**Also generate `connector_spec.yaml`** in the source folder as part of authoring —
[The connector template (`community-connectors/template.md`)](community-connectors/template.md) covers it. It declares
the connection parameters (which drive the UC connection form when you set up the connection)
and the table-option allowlist,
and it is required before the connection step and reused if you publish the connector.

**If a file write is blocked.** Respect any approval or access refusal from the CLI or
workspace. Do not switch tools to bypass it.

If that happens, do not pretend the file was written and do not quietly retry with the
HTTP calls stripped out. Tell the user plainly that the edit was blocked by the safety
check, and give them the code to paste in themselves. Say which file it belongs in.

### Step 4 — Verify

Read [the testing reference (`community-connectors/testing.md`)](community-connectors/testing.md).

The connector library ships a generic `LakeflowConnectTests` suite that checks the
invariants that matter, including that the offset protocol terminates. It runs as
standalone code via `pytest.main`. Prefer it over hand-rolled checks.

If the suite is not reachable in the user's environment, fall back to the explicit
per-method checks in that reference — and tell the user you did that instead of
running the suite. Do not imply equivalence.

Report real results. Do not advance with failing checks outstanding.

### Step 5 — Land the data

Read [the pipeline setup reference (`community-connectors/pipeline.md`)](community-connectors/pipeline.md) — it carries
the exact commands and the `ingest.py` template,
which have sharp edges you will get wrong from memory. You deploy the connector as a
**serverless Spark Declarative Pipeline** whose library is a single `ingest.py` file, with
the pipeline root pointed at the clone's `src/`. Do these in order — they depend on each other:

1. **Generate the deployable single-file source — mandatory.** Run the repo's Python merge
   script: `python tools/scripts/merge_python_source.py <source>`. It
   produces `sources/<source>/_generated_<source>_python_source.py`, a build artifact you
   never hand-edit (re-run it after any code change). It exists because serverless SDP
   must serialize the custom data source to executors; the merged file inlines the
   multi-module source so it serializes cleanly ([pipeline setup, step 5a](community-connectors/pipeline.md)).
2. **Create the UC connection.** The credential lives here; the connector reads it via
   injection, never from code. `COMMUNITY` connections need a `sourceName`. Create it with
   **SQL** — `CREATE CONNECTION <name> TYPE COMMUNITY OPTIONS (sourceName
   '<source>', …)` — with the credential keys from `connector_spec.yaml` ([pipeline setup, step 5b](community-connectors/pipeline.md)).
   The Add-data UI is an equivalent alternative.
3. **Author `ingest.py` inside the source folder**
   (`src/databricks/labs/community_connector/sources/<source>/ingest.py`, next to
   `<source>.py`). Author locally and import it with `databricks workspace import --file`;
   export the saved file to verify its content.
   It is a **thin config file**: set the credential-injection conf, `register(spark,
   "<source>")`, then `ingest(spark, pipeline_spec)`. No import-path setup — because the
   pipeline root is the clone's `src/`, `databricks.labs.community_connector`
   imports resolve directly. [pipeline setup, step 5c](community-connectors/pipeline.md) has the exact template — copy it.
4. **Create and run the pipeline:** serverless, **library = the single `ingest.py`** (not a
   repo glob — SDP rejects the repo's non-`.py` files), **root pointed at the clone's `src/`
   folder** (so the `src/` package tree is on the import path), target a **dedicated schema**
   (never `default`). Read the existing settings, show the proposed change, and obtain approval
   before setting `root_path` to `<clone>/src` with `databricks pipelines update`; the user
   can also set it in the UI ([pipeline setup, step 5d](community-connectors/pipeline.md)).

Then **verify with SQL**: row counts non-zero and plausible against the probe.
Run the pipeline a **second** time for an incremental table — if it re-ingests everything
the cursor filter isn't working server-side. "The update succeeded" ≠ "the data is
correct". If a run fails, read the event log (the `pipeline-debugging` skill), not the
top-level status.

**Verify every file write.** Use `databricks workspace import <path> --file <local-file>
--format RAW` (add `--overwrite` for an existing file), then export it and compare its contents.

**Still don't hand-roll these:**

- **A wheel attached as a pipeline source library.** Use the generated source and thin
  `ingest.py` for this connector recipe; Python environment dependencies are a separate setting.
- **Hand-editing `_generated_*.py`.** It's generated — edit `<source>.py` and re-run the
  merge script.
- **Inlining `pyspark.pipelines` calls** (`sdp.view`/`create_streaming_table`/`apply_changes`)
  or a raw `readStream.format("lakeflow_connect")` into `ingest.py` — `ingest()` owns that.
- **Reading the credential from `dbutils.secrets` or a `.option()`** — it belongs in the UC
  connection and flows in via injection (`UNITY_CREDENTIAL_SCOPE_MISSING_SCOPE` means the
  connection is wrong, not that injection should be abandoned).

### Step 6 — Publish so others can use it (optional)

Only when the user wants to **share** the connector — make it appear as a **Custom** tile
under **Add data → Community connectors** so other people in the workspace can configure
it without touching code. A connector that only lands the user's own data does not need
this step; skip it unless asked.

Publishing builds the framework + connector **wheels**, uploads them to a UC Volume, and
writes a `.connector.json` manifest (whose `connectionSpec` comes from the
`connector_spec.yaml` from Step 3) into the user's workspace. Read
[the publishing reference (`community-connectors/publishing.md`)](community-connectors/publishing.md) for how to do this
with the Databricks CLI. Verify the manifest and ask the user to confirm the tile appears.

Also read [the publishing reference (`community-connectors/publishing.md`)](community-connectors/publishing.md) when an
already-published connector fails: a
`ModuleNotFoundError` for `databricks.labs.community_connector.sources.<source>`, a
connector wheel of only a few KB, or pip unable to find `lakeflow-community-connectors`.
These are packaging mistakes it diagnoses; do not answer them from general Python
packaging knowledge.

### Step 7 — Summarize

Tell the user: tables landed and their row counts, ingestion type per table, what the
second run did, whether the connector was published, and any limitation the probe revealed
(rate limits, endpoints with no usable cursor, deletes that cannot be read). Name anything
you could not get working.

## Out of scope

- Configuring an existing community connector (Add data → Community connectors).
- Contributing a connector upstream to `databrickslabs/lakeflow-community-connectors` —
  that needs the repo checked out locally, `pytest`, and a PR. Point the user at that
  repo's `CONTRIBUTING.md`.
- Write-back testing and migrating legacy connectors.
