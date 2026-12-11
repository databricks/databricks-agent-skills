# Hand-off to databricks-genie-agents

Return to the parent's `references/create-genie-agent.md` **Step 3 — Build the space and create** with the geo
package below. The parent builds the `serialized_space` (its *serialized_space Format* section)
and runs `create-space` / `update-space`.

## Why examples carry the geo rules
Genie copies the nearest example SQL (by question similarity) over contrary text.

So **every** example must follow the pruning rules — one bad example undoes the instructions —
and the text block stays short. This matches the parent's order: structured surfaces first,
text last, **no SQL in text**.

## The geo package
| Item | Goes into `serialized_space` | Content |
|---|---|---|
| Geometry / lon-lat column descriptions | `data_sources.tables[].column_configs[].description` | Templates below |
| Hidden bbox columns | `column_configs[].exclude = true` | xmin / ymin / xmax / ymax (clustering keys only). |
| Entity matching on reference names | `column_configs[].enable_entity_matching` (+ `enable_format_assistance`) | Boundary name + type columns only — never geometry, lon/lat or ids. |
| Checked example SQL | `instructions.example_question_sqls[]` | One per query shape ([example-templates.md](spatial-sql/example-templates.md)), instantiated and run |
| Geo text block | `instructions.text_instructions[0].content` | Template below, merged with the parent's own text into the one `text_instructions` item the parent allows |
| Validation record | The design shown to the user before `create-space` / `update-space` (not in `serialized_space`) | Per example: rows, files read / pruned, join type (EXPLAIN). Metrics still pending at hand-off: record `EXPLAIN` shows the raw-column `ST_Intersects` filter + "metrics pending", and read them in SKILL.md Step 6 |

### Column descriptions
Geometry column of each large table:
> Native GEOMETRY(<srid>) — the source of truth for location. Filter it unwrapped (no function
> around this column) against a literal or a scalar subquery on a looked-up area; see the example SQL.

Geometry column of each reference table (boundaries, land use):
> GEOMETRY(<srid>) of <what>, <units>. Look areas up by `<name_col>` and `<type_col>`; transform
> this (small) side to <large-table SRID> before comparing with feature tables.

Stored metric geometry column (e.g. a national-grid copy next to the 4326 one):
> GEOMETRY(<metric_srid>), metres. Use for distances and lengths (ST_DWithin / ST_Distance in
> metres); use the 4326 column for filters against the other tables.

Category columns profiled as noisy (readiness check 11):
> <what the values really contain, e.g. "'hospital' also covers clinics, departments listed
> separately">. A category term means this column's exact value ('<value>'); don't widen it with
> name matches or other categories. State which definition an answer uses.

Every feature definition agreed in SKILL.md Step 3 goes into the text block's *Definitions* bullet
**and** the relevant column description, not only into examples.
lon / lat columns:
> Longitude / latitude (<coverage range>) for display and maps only. Use `geometry` for spatial
> filters. When listing places, return lon and lat as numeric columns (never WKT) so a map renders.

H3 cell column (grid tables):
> H3 cell id, resolution <res>, BIGINT — the only spatial key (no geometry). Join by equality to
> `h3_pointash3(ST_AsWKB(geometry), <res>)` (or `h3_longlatash3(lon, lat, <res>)`, longitude
> first, when the table has lon / lat columns — pick one form per space, [h3.md](spatial-sql/h3.md) H3-03).
> {If the grid has several rows per cell:} One row per cell per <date / variable> — every join must
> also match or filter <date / variable>.

### Geo text block
The parent allows one `text_instructions` item and treats a long rulebook there as an anti-pattern,
so keep the merged text short. When it runs long, shorten the parent's own bullets first (merge
rule 3), then reword geo bullets — never drop one. Example output columns need no column description. Fill `{…}`; delete bullets that don't apply (grid, noisy-category and metric-column bullets are conditional).

```markdown
## PURPOSE
- {one line: spatial scope and audience}

## DISAMBIGUATION
- No area named = the whole dataset; don't ask for one.
- Resolve areas from {boundary_table} by name AND level ({level_map, e.g. province = county}), name ILIKE '%name%'; return the area name. Several distinct matches: ask which.
- No match: say it isn't in the data, list close names; never report 0.
- 0 rows where data is expected: re-check the area resolution before answering "none".
- Landmarks: resolve inside their containing area; candidates > 1 km apart: ask which.
- Vague areas ("central {city}") have no boundary: ask the user to name an area.
- Don't reuse a location filter from earlier turns.

## DATA QUALITY NOTES
- geometry is the source of truth for location, not address columns.
- Distances, lengths: EPSG:{metric_srid} (metres{, stored as {metric_col}}); areas: EPSG:{area_srid}. Never measure on 4326 (degrees).
- Membership: ST_Intersects (edges count); ST_Contains only for "strictly inside".
- {grid_table}: H3 res {res}, BIGINT, equality joins. "X in an area" = area-weighted (zonal example); "X at my sites" = each site's cell.
- {category_col} is noisy ({caveat}); state the definition used.
- Definitions: {category term} = {category_col} = '{value}' exactly, never widened by name ILIKE or other categories{; closed places don't count}{; distance to a {line feature} = its centre line (lines only)}.

## CONSTRAINTS
- Never write coordinates, bounding boxes or area codes for a named place.
- Spatial filters follow the examples: look up, prune with the envelope, join for membership. Never wrap a large table's geometry column in a function.
- "Near what" / "nearest": the set-to-set examples (JOIN ON ST_DWithin, metres); never a join without ON, never join on a distance comparison.

## Instructions you must follow when providing summaries
- State the area / landmark used, how it was resolved, and any choice made (CRS, resolution, definition).
- Listing places: lon and lat as numeric columns, never WKT or geometry. Per-area answers: one row per area, zeros included, so they render as a chart or map.
```

Why these rules are text: the parent prefers a structured surface when a rule maps to one, and no
structured surface can express "ask only when ambiguous", "say not found instead of 0", "no
carry-over between turns", "never invent coordinates" or the CRS rule. State each of them here only
(the parent keeps each fact in one surface). Risk: over-asking on clear questions; Step 6 checks it.

### Not used by default
- **Spatial join specs** (e.g. `ST_Contains(ST_Transform(b.geometry, 4326), p.geometry)`): a join
  spec is the exact-membership half only and never prunes. Examples already carry the
  join. (H3 equality join specs on a grid table are fine: they don't affect geometry pruning.)
- **Pruning filter snippets** (`ST_Intersects(t.geometry, (SELECT ST_Envelope(g) FROM area))`):
  the API accepts one (it refers to a CTE that exists only inside a query, so it can't be run on
  its own as the parent asks). The examples already carry the prune.
- **Measures / expressions**: the parent decides. Geo nuances if added: `count(DISTINCT id)`
  (spatial and H3 joins fan out), `any_value(area)` for region attributes in grouped joins,
  `sum(length_m)` over precomputed metres, and an H3 expression that pins `(lon, lat, res)`.

## Rules for the parent when merging
1. Include the geo example SQL **unchanged** — no rewriting, no merging into other examples.
2. Do not add other example SQL that writes literal coordinates or boxes for a named place, wraps a
   large table's geometry column in a function, or joins two sets on `ST_DistanceSphere`.
3. When merging text, keep every geo bullet; when the merged text runs long, trim the parent's own bullets first.
4. **Updates:** re-export the space (`get-space --include-serialized-space`) immediately before
   writing, and replace only the geo items. Before `update-space`, show the user the target Agent
   (title and space ID) and the diff of the geo items against that export, and get their approval
   for that change set, unless they already approved it explicitly in this task. Whole-config
   writes from a stale export overwrite other people's edits.
5. Benchmarks: never copy benchmark questions or answers into examples (parent rule). Benchmarks
   are the parent's job (`references/improve-genie-agent.md`); geo checks to add per answer: Step 6 of SKILL.md.

## API details a geo build relies on
The parent's `references/create-genie-agent.md` covers some of these; the rest are candidates for
an upstream issue.
- `get-space` returns the **etag** only with `--include-serialized-space`; `update-space`
  replaces the whole space — anything missing from the payload is deleted. Back up before every write.
- `text_instructions[].content` is stored **split on newlines**. Build the text with real newlines
  between bullets and sections.
- String fields are **one-element arrays**: `description`, `question`, `sql`, `content`,
  `usage_guidance`, column `description` (`["Native GEOMETRY(4326) …"]`, not a bare string). A bare
  string is rejected.
- `join_specs` (format from the parent's `serialized_space` section, repeated here because the geo build
  needs it): `{"id": "<32-hex>", "left": {"identifier": "<t1>", "alias": "a"}, "right": {"identifier":
  "<t2>", "alias": "b"}, "sql": ["<qualified join condition>", "--rt=FROM_RELATIONSHIP_TYPE_MANY_TO_ONE--"]}`;
  tags `_MANY_TO_ONE`, `_ONE_TO_MANY`, `_ONE_TO_ONE`, `_MANY_TO_MANY`. Geo use: H3 equality joins only
  ("Not used by default"); points → grid cells is `MANY_TO_ONE`. Replace a baseline spatial or distance
  join spec with the examples (drop it), and record that in the build log.
- `join_specs` accept `instruction` but **reject `synonyms`** (`Unknown field 'synonyms'`).
- `sql_snippets.filters` / `measures` / `expressions` accept a per-item `instruction` as well as
  `synonyms`.
- An auto-generated description suggestion can overwrite the space description — re-check it after edits.
