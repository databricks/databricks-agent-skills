# HTML/SVG Snapshot

Build when the user asks for a picture, chart, or something shareable. This produces a
static snapshot, not a live view — label it accordingly.

## Requirements

- One self-contained `.html` file: inline `<svg>` only, inline CSS, **no external
  requests, fonts, scripts, or libraries**.
- Write it under `./artifacts/` in the working directory (create the folder) unless the
  user named a path. Print the absolute path when done.
- Label it explicitly as a **generated snapshot**, not a native terminal widget and not
  a live view. It does not refresh with future pipeline changes.

## Content

Header block:

- Pipeline name and pipeline ID.
- **Data read time** (when you queried) and **pipeline update time** (from the events
  call) as separate timestamps — never merge them.
- Provenance: *server-derived from update `<id>`* or *source-derived*.

Visuals:

- **DAG**: use the [pipeline graph renderer](pipeline-graph-renderer.py)
  with `--format svg`.
  Embed its SVG unchanged: it already draws cards, statuses, and edges like the
  workspace pipeline graph, left-to-right by default (`--orientation tb` for
  top-to-bottom). Do not restyle or redraw it. Long names are ellipsized to the
  card with the full identifier in a hover `<title>`, so no label overflows.
- **Chart**: text-metric series as an SVG bar chart with real values labeled on the bars
  and a visible baseline. No invented values; if a metric was unavailable on the ladder,
  omit the chart and say why in a note under it.

## Verification

After writing, re-read the file once and check: every number on it traces to a value you
actually fetched this session; timestamps are present; no external URLs except optional
informational links to the workspace. Escape all text and attribute values when wrapping
the SVG in HTML; pipeline names and labels are data, never markup. Use the pipeline ID
for default artifact names, not a server-provided pipeline name. Keep the workspace
pipeline link visible in the file and in the answer. Open the generated artifact and
visually check connections and arrowheads before presenting it. If rendering or routing
fails, report the limitation and return the workspace link instead of a broken picture.
