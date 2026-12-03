# Step 6 — Publish the connector (optional)

Do this only when the user wants **other people in the workspace** to use the connector —
publishing makes it show up as a **Custom** tile under **Add data → Community connectors**,
so others can create a connection and pipeline through the UI without touching the code. A
connector that only lands the user's own data does not need this; skip unless asked.

## What publishing actually produces

Three artifacts:

1. **Two wheels** — the framework wheel (`lakeflow_community_connectors-*.whl`, built from
   the repo root) and the connector wheel (`lakeflow_community_connectors_<source>-*.whl`,
   built from `sources/<source>/`). The connector wheel declares the framework as a
   dependency, so both must ship — the framework is not on PyPI.
2. **Those wheels uploaded to a UC Volume** (default
   `/Volumes/<catalog>/<schema>/community_connector/packages`). A connection created from
   the published tile spins up a **managed** pipeline that installs these wheels — this is
   why publishing needs real wheels even though your own pipeline (Step 5) runs from the
   `_generated_*` file instead.
3. **A `.connector.json` manifest** written to
   `/Users/<you>/.community-connectors/<DisplayName>.connector.json`. The workspace server
   infers the `CommunityConnector` asset type from the `.connector.json` extension, and the
   tile appears. Its `connectionSpec` is the parsed `connector_spec.yaml` from Step 3, and
   its `dependencies` are the two wheel Volume paths.

## How to publish without a CLI

The `community-connector publish` CLI does all three in one shot, but there is no CLI in
this environment. Reproduce it in-session by running code, or hand it to the user to run
themselves.

### In-session (primary)

1. **Build the wheels.** In a Python/shell cell:
   ```sh
   pip install build
   python -m build --wheel            # at the repo root → framework wheel in dist/
   python -m build --wheel sources/<source>/   # → connector wheel in that dir's dist/
   ```
   Confirm both `.whl` files exist **and are non-empty** before continuing (see the
   `pyproject.toml` note below — a wrong one builds a valid-looking but empty wheel).

   **The connector dir needs its own `pyproject.toml`, and it must not use
   `packages.find`.** Because `pyproject.toml` lives *inside* the source dir
   (`sources/<source>/`), the package files are at `.` — there is no `databricks/` subtree
   to discover, so `[tool.setuptools.packages.find]` yields an **empty wheel**. You get the
   correct file for free by copying `sources/example/` in Step 3 (it ships one); just rename
   the source-specific lines. It must match this shape (from the shipped `sources/github`):
   ```toml
   [build-system]
   requires = ["setuptools>=61.0", "wheel"]
   build-backend = "setuptools.build_meta"

   [project]
   name = "lakeflow-community-connectors-<source>"
   version = "0.1.0"
   description = "<Source> connector for Lakeflow Community Connectors"
   requires-python = ">=3.10"
   dependencies = [
       "pydantic>=2.0.0,<3.0",
       "lakeflow-community-connectors>=0.1.0",   # the framework — always required
       # + every runtime dep the connector actually imports, e.g. "requests>=2.28.0,<3.0"
   ]

   # Explicit package + package-dir: `find` does not work for this layout.
   [tool.setuptools]
   packages = ["databricks.labs.community_connector.sources.<source>"]

   # Maps the full dotted name to "." because pyproject.toml is INSIDE the source dir.
   [tool.setuptools.package-dir]
   "databricks.labs.community_connector.sources.<source>" = "."

   # Ships non-Python assets (connector_spec.yaml, README, …) inside the wheel.
   [tool.setuptools.package-data]
   "*" = ["*.json", "*.md", "*.yaml"]
   ```
2. **Upload both wheels to a UC Volume.** Create the volume dir if needed and copy the
   wheels in (e.g. under `/Volumes/<catalog>/<schema>/community_connector/packages/`).
   Record the two full Volume paths.
3. **Write the manifest.** Parse `connector_spec.yaml` to a dict and write this JSON to
   `/Users/<you>/.community-connectors/<DisplayName>.connector.json` via the workspace
   import API (`WorkspaceClient.workspace.import_` with `format=AUTO`, base64 content — the
   `.connector.json` extension is what makes the server treat it as a connector):
   ```json
   {
     "id": "<SOURCE_UPPER>",
     "sourceName": "<source>",
     "displayName": "<DisplayName>",
     "logo": null,
     "repositoryPath": "",
     "readmeUrl": "",
     "connectionSpec": { "...": "parsed connector_spec.yaml" },
     "dependencies": ["<volume-path-framework.whl>", "<volume-path-connector.whl>"]
   }
   ```
   `id` is the source name upper-cased with `-`→`_`; `displayName` defaults to the spec's
   `display_name`, then the source name.
4. **Verify.** Confirm the Custom tile appears under Add data → Community connectors. To
   remove a published connector, delete its `.connector.json` file.

### User-run alternative

If the user has a terminal with the repo cloned, the one-shot CLI is simplest — they run it
themselves (this is them using a CLI on their machine, not the agent invoking one in this
environment):

```sh
pip install -e tools/community_connector
community-connector publish <source>            # -d "Display Name", --overwrite as needed
```

`community-connector unpublish <source>` is the inverse.

## Report honestly

Say whether the connector was published, the display name / tile it appears as, and the
Volume path the wheels went to. If you only built or only uploaded — say exactly how far
you got; do not imply the tile is live if you did not confirm it.
