# HTML/SVG Snapshot

Use this workflow when the user asks for a picture, image, HTML, or SVG of a
pipeline. Always provide both a standalone SVG and a self-contained HTML page
embedding that same SVG, including when the user names just one of those formats.
These are generated snapshots; they do not refresh with future pipeline changes.

## Generate both files

Run the [pipeline graph renderer](pipeline-graph-renderer.py) with `--format svg`
or `--format html`. Both options generate the SVG once and write the two files
from the same metadata. Keep the requested `--update-id`, `--failed`, `--focus`,
and `--orientation` options. The artifact layout defaults to left-to-right;
`--orientation tb` produces a top-to-bottom graph.

The default paths are `artifacts/<pipeline-id>-dag.svg` and
`artifacts/<pipeline-id>-dag.html`. With `--out`, name the file for the selected
format; the companion uses the same stem and the other extension. The renderer
prints both absolute paths. Keep the final response to Markdown links to both
files, the workspace pipeline link, and snapshot provenance. Omit a dataset
inventory or branch walkthrough unless requested; any explanation must agree
with the saved graph. A terminal drawing or screenshot alone does not fulfill
this request.

## Requirements

- The `.html` file contains the generated SVG unchanged: inline SVG and CSS, **no external
  requests, fonts, scripts, or libraries**.
- Keep both files under `./artifacts/` in the working directory unless the user
  named a path.
- Label it explicitly as a **generated snapshot**, not a native terminal widget and not
  a live view. It does not refresh with future pipeline changes.

## Content

Header block:

- Pipeline name and pipeline ID.
- **Data read time** (when you queried) and **pipeline update time** (from the events
  call) as separate timestamps — never merge them.
- Provenance: *server-derived from update `<id>`* or *source-derived*.

Visuals:

- **DAG**: the renderer draws cards, statuses, and edges like the workspace pipeline
  graph and embeds its SVG unchanged in the HTML. Do not restyle or redraw it.
  Long names are ellipsized to the card with the full identifier in a hover
  `<title>`, so no label overflows. Cards show recorded statuses and metrics;
  the renderer does not generate a separate metric chart.

## Verification

After writing, check both files exist and the inline SVG equals the standalone SVG.
Re-read the output and check: every number on it traces to a value you
actually fetched this session; timestamps are present; no external URLs except optional
informational links to the workspace. Escape all text and attribute values when wrapping
the SVG in HTML; pipeline names and labels are data, never markup. Use the pipeline ID
for default artifact names, not a server-provided pipeline name. Keep the workspace
pipeline link visible in the file and in the answer. Open the generated artifact and
visually check connections and arrowheads before presenting it. If rendering or routing
fails, report the limitation and return the workspace link instead of a broken picture.
