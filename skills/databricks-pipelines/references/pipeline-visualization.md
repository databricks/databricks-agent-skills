# Pipeline Visualization

Show an existing pipeline without starting, refreshing, resetting, or validating
it just to obtain a picture.

For a **picture, image, HTML, or SVG** request, use the
[HTML/SVG snapshot workflow](pipeline-visualization-html-artifact.md). Always
generate and return both files: a standalone SVG and HTML containing that same
SVG. Use the terminal drawing for terminal/text requests or when no output
format is specified. Preserve the requested update, focus, and direction in
either presentation.

## Run the renderer

Use the [pipeline graph renderer](pipeline-graph-renderer.py) to draw the graph.
Run it with an installed **Python 3.10 or newer** interpreter, such as
`python3.12`. It uses only the standard library; no Python packages are needed.
If `python3` is older, use a newer installed interpreter.

Keep the actual display width; do not raise it to force a drawing. For chat/TUI
answers, pass `--max-width` with the usable response width **after indentation
and padding**, when known. The shell's width is not necessarily the chat's width.
When the usable width is unknown, leave the option unset: the renderer reads the
actual terminal width, including the controlling terminal when output is piped
to a pager. Fully captured output without a terminal defaults to 120 columns.
The shell's `COLUMNS` value can be synthetic and is not used to measure the
response area. Recheck the width on follow-up requests and after resizing,
including when using `--focus`; a smaller graph can
switch to a wider left-to-right layout. Keep `--orientation auto` unless the user
requests a direction.

Options:

- `--failed`: select the latest failed update, paging history as necessary. If none
  exists, report that explicitly. Selection has a 60-second budget; expiry means
  selection is incomplete, not that no failed update exists.
- `--update-id <ID>`: inspect that exact update, including older updates.
- `--orientation auto|tb|lr`: compare both directions and select the shorter
  terminal drawing that fits, preferring left-to-right on a tie (default `auto`).
  Explicit directions obey the width budget; SVG defaults to left-to-right.
- `--focus <dataset>`: show that dataset and only its immediate parents and
  children, with all recorded edges between those nodes. Do not expand to
  grandparents, grandchildren, or other inputs of a child. Exact names take
  precedence; ambiguous substrings are rejected. The output labels the focused
  subset and its node count; dependencies beyond this neighborhood are omitted.
- `--format svg|html [--out <path>]`: create both a static SVG and a self-contained
  HTML page embedding it unchanged. Defaults are `artifacts/<pipeline-id>-dag.svg`
  and `.html`; both absolute paths are printed. `--out` names the file for the
  selected format; its companion uses the same stem and the other extension.

## Data and provenance

- `dataset_definition` describes nodes. `flow_definition.input_datasets` and
  `input_sources` both contribute dependencies, including mixed internal/external
  reads. `input_sources.source_type` and `internal` distinguish source identities;
  a source outside the pipeline stays distinct even if its name matches a dataset.
  Shared named sources of the same type and scope appear once. Sources absent from
  the event log remain unknown; do not invent an external-source card.
  Missing definition payloads produce an incomplete-topology error, not a partial graph.
  Flow outputs can name a dataset or a sink. A recorded `output_sink` makes the
  target a sink; use `output_dataset` as its identifier when both fields exist,
  matching the pipeline's recorded node identity.
  Preserve recorded dataset identifiers; short-name similarity alone does not
  establish identity. Empty input arrays can be omitted in zero-input definitions.
  An `UNKNOWN` flow with no inputs instead means unavailable dependencies, so the
  renderer reports that limitation instead of drawing it as an independent root.
- Each flow's status is its newest structured status, never inferred from message
  text or a flow name. Output, upsert, delete,
  dropped, and warned counts retain their meanings and latest non-null values,
  including zero. A later terminal event may omit a count reported while running.
  Integer strings are accepted; unsupported count values are labeled explicitly.
  Counts are **last reported per-flow measurements**, not table cardinalities or
  totals across batches/flows. Do not sum them or move a sibling flow's counts.
- Multiple flows targeting one dataset get separate labeled rows. Failed,
  running, canceled, stopped, queued, skipped, excluded, and unknown states must
  not be called completed. No execution data differs from zero rows.
- If the selected update has no definitions, the renderer searches older updates
  regardless of state. It labels the topology's update separately from the
  selected update supplying statuses/metrics. Historical cards have no execution
  data; selected-update measurements appear separately as unassociated flows.
  A reused flow name does not verify its output dataset across updates. Historical
  topology does **not** establish current lineage or execution associations.
  Historical lookup skips dataset-only updates while looking for flows, retaining
  the nearest dataset metadata for a fallback summary. It has a shared 60-second
  budget. A timeout or acquisition failure produces an incomplete-search answer
  with the original error, selected-update execution data, and pipeline link.
  It does not draw a partial graph.
- Selected-update event collection has its own 60-second budget. If paging fails,
  show the acquisition error and execution data already fetched, without drawing
  the incomplete topology.
- Definitions without flows produce a **no flow metadata recorded** answer.
  Missing edges do not prove that datasets are independent. Present the summary
  and the pipeline link rather than disconnected boxes suggesting known lineage.
  Progress without matching flow definitions stays visible as unassociated
  execution data, including when no topology is available and in SVG provenance.

If event history cannot supply the relationships, inspect accessible pipeline
SQL/Python files and label any resulting graph **source-derived**. Never mix
inferred edges into a graph labeled server-derived. If a request fails, report
the failed step; do not turn an authentication or permission error into "no data".

## Terminal presentation

Present the renderer's output verbatim in a code block that the chat/TUI renders
as monospace. Do not print literal fence characters around an already rendered
block, and do not nest fences. If the host displays fences literally, use its
plain monospace presentation. Never manually re-pad, redraw, or edit the edges.
If the displayed graph wraps, rerun with a smaller `--max-width` that fits the
response area; do not copy the wrapped drawing. Let automatic orientation choose
a narrower layout, or use the HTML/SVG fallback if neither direction fits.

The cards use a name, an uppercase type tag, and execution information:

| Glyph | Meaning |
| --- | --- |
| `◫` / `▣` / `◎` | Streaming table / materialized view / view |
| `⇥` / `◈` | Sink / external source |
| `✓` / `✗` / `●` | Completed / failed / running |
| `▲` / `○` | Skipped or excluded / unknown or other explicit state |

Card and edge rules:

- Arrange connected branches together, reduce crossings by ordering nodes using
  their neighbors, and center parents and children on each other where space
  allows. Keep disconnected components separate. These Python-only layout rules
  follow the editor's presentation; they do not reproduce its exact coordinates.
- Boxes have odd widths/heights so their ports have exact centers. Every inner
  line is padded to its border. Long labels are ellipsized; SVG keeps full
  identifiers in hover titles. Non-ASCII identifiers are escaped in the terminal to
  avoid emulator-dependent character widths; SVG preserves Unicode.
- Every edge leaves the source border and enters the target border through a
  centered port. Arrowheads immediately precede the target port, with their
  direction matching the final segment. No labels overwrite the connecting line.
- Routes may share a prefix from the same source or a suffix into the same
  target. Independent crossings use `╪`, explicitly labeled as **no join**.
  Other junctions represent connections. Routes never pass through cards.
- The full drawing must fit the terminal width, including routing lanes. LR
  width includes every column and gap. The terminal cap is **100 total nodes**,
  including external sources, after focus selection.
- Routing and connectivity checks share a 10-second budget across layout retries.
- When width, node count, or routing limits prevent a legible drawing, show the
  summary and offer a focused graph or [HTML/SVG snapshot](pipeline-visualization-html-artifact.md).
  Do not omit dependencies to force a fit. SVG also has resource/routing limits;
  when those are reached, use the workspace graph.

Before presenting a picture, inspect the rendered result: continuous edges,
centered arrowheads, no card/text overlap, and correct joins. Automated geometry
tests do not replace looking at the actual TUI or exported image. Describe a
screenshot of headless output as such; do not call it an actual TUI capture.

## Answer

Include the drawing or summary, topology/metrics update IDs and read time, and
**always the workspace pipeline link**. If the link is unavailable, say so.

For a drawing request, return the drawing or both artifact paths and its provenance;
omit a separate prose walkthrough of the branches. If the user asks for an
explanation or counts, derive each dependency and node count from the same graph
data used for the drawing. Card positions do not establish dependencies, and
flow counts are not dataset counts.

Preview table contents only when requested. Never infer their values from event counts.
