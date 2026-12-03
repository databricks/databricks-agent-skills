# Step 3a — Import the example connector

Bring the OSS example connector into the workspace as a Git folder, then modify it.
Cheaper and less error-prone than authoring from an empty file, and it puts the real
framework source on disk so the interface can't drift out from under you.

## Where to clone — always a fresh folder

Clone into a **new** folder named `<source_name>_<timestamp>` (e.g. `linear_20260114_153045`).
That's the rule, every time:

- **Do not clone into an existing pipeline's root** — cloning onto a folder that already
  exists fails with `RESOURCE_ALREADY_EXISTS`. If a pipeline is already open and should run
  this connector, its root is repointed to the new folder **by the user in the UI** (Step 5;
  the agent is blocked from changing `root_path`), not by cloning over it.
- **Do not search the workspace for an existing community-connector folder or pipeline to
  reuse.** One already there is almost certainly the user's *other* connector; building on
  it silently corrupts a pipeline they depend on. Don't `listFiles`/`searchAssets` for a
  place to clone, and don't reuse a fixed shared path like
  `/Workspace/Users/<user>/community-connectors`.

## What to clone

| Field | Value |
|---|---|
| URL | `https://github.com/databrickslabs/lakeflow-community-connectors` |
| Provider | `gitHub` |
| Path | the new `<source_name>_<timestamp>` folder |

> **Note the `src/` layout.** The package lives at
> `<clone>/src/databricks/labs/community_connector/...`, so the connector you author is at
> `<clone>/src/databricks/labs/community_connector/sources/<source>/<source>.py`, and Step 5's
> `ingest.py` goes in that **same source folder**. The pipeline's `root_path` is set to
> `<clone>/src` (Step 5), which puts the package tree on the import path — so `ingest.py`
> needs **no** `sys.path` setup.

### Use a sparse checkout

The repo carries every connector; only these paths are needed:

```
src/databricks/labs/community_connector/interface
src/databricks/labs/community_connector/libs
src/databricks/labs/community_connector/pipeline
src/databricks/labs/community_connector/sparkpds
src/databricks/labs/community_connector/sources/example
tools/scripts
templates
```

The first four are the framework the connector imports. `sources/example` is the
template you edit — and it ships a committed `_generated_example_python_source.py` (so you
can see what the merged single-file source from Step 5a looks like), a `connector_spec.yaml`
(a working spec to adapt), and a `pyproject.toml`. `tools/scripts` carries
`merge_python_source.py`, which you run in Step 5a to produce your connector's
`_generated_*` file — the pipeline can't deploy without it, so don't omit this path.
`templates` carries `connector_spec_template.yaml`, the annotated spec template you follow
below.

With `runGit`, pass them as `sparseCheckoutPatterns` on the clone operation:

```json
{
  "operation": "clone",
  "path": "/Workspace/Users/<user>/<source_name>_<timestamp>",
  "url": "https://github.com/databrickslabs/lakeflow-community-connectors",
  "provider": "gitHub",
  "sparseCheckoutPatterns": [
    "src/databricks/labs/community_connector/interface",
    "src/databricks/labs/community_connector/libs",
    "src/databricks/labs/community_connector/pipeline",
    "src/databricks/labs/community_connector/sparkpds",
    "src/databricks/labs/community_connector/sources/example",
    "tools/scripts",
    "templates"
  ]
}
```

The response echoes back the patterns the server actually applied — check them against
what you asked for before assuming a file is on disk.

Patterns cannot be changed by the tool afterwards. If you later need another connector as
a reference, clone again to a different path.

If no git tool is available to you, give the user the URL and the path and ask them to
import it via **Create → Git folder**. A full clone (no patterns) also works — larger,
but functionally equivalent, and it brings every shipped connector as reference material.

## What to read before editing

- `sources/example/example.py` — the template. Class shape, offset handling, schema
  idioms.
- `interface/lakeflow_connect.py` — the **authoritative** contract. If it disagrees with
  `interface.md`, the repo wins; say so rather than following the doc.
- `sources/example/__init__.py` — how a connector exposes its `LakeflowSource` subclass.

With a full clone, also skim a shipped connector whose auth and pagination resemble the
target — `sources/github` (token + cursor pagination), `sources/stripe`,
`sources/zendesk`. A working connector against a real API is the best reference
available, better than any prose.

## Turning the example into the target connector

1. Copy `sources/example/` to `sources/<source_name>/` (lowercase, underscores).
2. Rename the class: `ExampleLakeflowConnect` → `<Source>LakeflowConnect`, and
   `ExampleDataSource` → `<Source>DataSource` in `__init__.py`, keeping
   `_lakeflow_connect_cls` pointed at the renamed connect class.
2b. **Adapt the copied `pyproject.toml` — do not regenerate it.** The example ships a
   correct one; just rename the three source-specific lines (`project.name`, the
   `[tool.setuptools].packages` entry, and the `[tool.setuptools.package-dir]` key, all
   `...sources.example` → `...sources.<source>`) and update `dependencies` to what your
   connector imports (keep `lakeflow-community-connectors`). Do **not** replace it with a
   `[tool.setuptools.packages.find]` config — that builds an empty wheel here (details in
   `publishing.md`, Step 6). You only need this at publish time, but keeping it
   correct now avoids a rebuild later.
3. Replace the example's endpoints, schema, and metadata with what the Step 2 probe
   actually returned — not what the vendor docs claim.
4. Delete example scaffolding that does not apply rather than leaving it inert. Dead
   branches in a connector read as intentional behavior to the next person.
5. Generate `connector_spec.yaml` alongside the connector (next section). It drives the
   UC connection form and, later, the published Add Data tile — keep it in step with the
   connection parameters your `__init__` expects.

Do not edit anything under `interface/`, `libs/`, `pipeline/`, or `sparkpds/`. That is
shared framework code — changing it locally makes the connector work in the user's
workspace and nowhere else.

**Git-folder write gotcha: `createAsset` writes an empty file.** A `createAsset` into the
cloned Git folder returns `success: true` but leaves the file **empty** — the content does
not land. Follow every `createAsset` with an `editAsset` that writes the real content, and
verify the file is non-empty before relying on it. This applies to every file you create in
the clone (the new source `.py`, `connector_spec.yaml`, and later `ingest.py`).

## Generate the connector spec (`connector_spec.yaml`)

Every connector needs a `connector_spec.yaml` in its source folder
(`sources/<source>/connector_spec.yaml`). It declares the **connection parameters** (what
the UC connection form asks for) and the **external options allowlist** (the table-level
options UC must pass through). Adapt `sources/example/connector_spec.yaml`, and follow
the annotated `templates/connector_spec_template.yaml` for the full field set. The
connector implementation is the source of truth — read your `__init__` and your
`read_table` / `get_table_schema` / `read_table_metadata` methods to fill it in.

**Connection parameters.** Two shapes, chosen by how the connector authenticates:

- **Single auth method** — a flat `parameters` list under `connection`:
  ```yaml
  display_name: My Source
  connection:
    parameters:
      - name: api_key
        type: string
        required: true
        description: API key for authentication.
  ```
- **Multiple auth methods** — use `auth_methods` (each with its own `parameters`), and put
  parameters shared across methods under `connection.parameters`. Pick this when the
  `__init__` branches on mutually exclusive credentials (e.g. `if username and secret …
  elif api_token …`).

**OAuth 2.0.** If the source authenticates via OAuth, add a `connection.oauth` block. The
connection runs the flow and injects an access token into the connector's options at query
time — the user supplies only `client_id` + `client_secret`, never a token. Choose the
`flow` here (it is a build-time decision recorded in the spec; nothing downstream re-picks
it):
- `m2m` — client-credentials, no human/browser. The source authenticates the *app*
  (service-to-service, tenant-wide token). Needs `token_url` (+ optional `scopes`).
- `u2m` — one human authorizes once at connection creation. Data scoped to a single shared
  account. Needs `authorization_url` + `token_url`.
- `u2m_per_user` — each end user authorizes separately; UC resolves the right token per
  query. Needs `authorization_url` + `token_url`.

Rule of thumb: no user identity → `m2m`; one shared user → `u2m`; per-querying-user →
`u2m_per_user`. Do **not** list the OAuth-issued `access_token`/`refresh_token` as
parameters — only the user-supplied app identity.

**External options allowlist.** Scan `read_table`, `get_table_schema`, and
`read_table_metadata` for options read from `table_options` (resource ids like
`owner`/`repo`, filters, pagination, incremental knobs) and list every unique name as a
comma-separated string in `external_options_allowlist`. Empty string if there are none.
**Do not** put table-level options in the connection `parameters` — they are different
things.

## Note on writes being blocked

The file-edit path runs a safety check that blocks code making external, non-Databricks
HTTP calls — which is what a connector is. If a write is refused, report it plainly and
hand the user the code to paste, naming the target file. Do not strip the HTTP calls to
get past the check, and do not report a write that did not happen.
