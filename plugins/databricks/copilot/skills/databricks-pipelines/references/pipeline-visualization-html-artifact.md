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
  Nodes follow the Databricks pipeline graph UI: white surface cards with a small corner radius and soft shadow,
  full dataset identifiers in an icon + name title row, an
  uppercase type tag, and a status row colored by product semantics:

  - Card: `background: #ffffff`, `border: 1px solid #e3e6ea`, `border-radius: 8px`,
    `box-shadow: 0 1px 3px rgba(16,24,40,.10)`, padding 10–12px.
  - Title row: type icon + full dataset name, semibold 12px, `#17222b`.
  - Type tag: uppercase, 12px, `#5f6b76` — `STREAMING TABLE`, `MATERIALIZED VIEW`,
    `VIEW`, `SINK`, `EXTERNAL SOURCE`.
  - Status row, colored: completed `#1a7f4b` (green), failed `#c03e2b` (red),
    skipped or excluded `#9a6a00` (amber), no execution data and other explicit
    states `#5f6b76` (gray). Keep the status text visible alongside its color.
  - Edges: cubic Bézier curves, 1.5px, `#8a97a3`, with centered arrowheads touching
    the target border. Where its route envelope touches another edge's envelope
    or another card, retain the verified orthogonal route. A background-colored gap
    separates independent orthogonal crossings only. Flow labels stay inside
    their target cards, so labels cannot obscure edges.
  - Layout: use the same neighbor-based branch ordering and alignment as the
    terminal renderer, with left-to-right as the SVG default. `--orientation tb`
    selects top-to-bottom. This is a Python-only approximation of the editor's
    layout, without a JavaScript runtime or additional packages.

  Keep node labels readable: size each card to its longest label, or wrap the
  catalog/schema prefix onto the namespace line. A label must never overflow its card.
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
