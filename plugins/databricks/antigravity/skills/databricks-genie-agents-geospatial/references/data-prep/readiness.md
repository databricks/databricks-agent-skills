# Geo data readiness

This file finds problems. The fixes are in [transformations.md](transformations.md).

Run these **read-only** checks on every candidate table before designing anything. Spatial
instructions cannot fix a table that is stored wrongly: if the geometry cannot be pruned,
every question scans every file.

Replace `<t>` with the fully-qualified table / view / MV name, `<geom>` with its geometry
column and `<cell>` with an H3 id column. Generic profiling (row counts, distinct values,
category spread) is the parent's job — see the `databricks-genie-agents` skill,
`references/create-genie-agent.md` → **Step 2 — Profile the data**.

## Checks

| # | Check | Pass | Blocker? |
|---|---|---|---|
| 1 | Geometry column type | `geometry(<srid>)` or `geography(4326)` | **Yes** if STRING / BINARY (WKT / WKB) |
| 2 | SRID set, known, one per column | e.g. `geometry(4326)`, `geometry(27700)` | **Yes** if `geometry(0)` / `geometry(ANY)` / mixed |
| 3 | Views/MVs pass the column through raw | plain views only rename the column (`geom AS geometry`) | **Yes** if a plain view wraps it: `ST_GeomFromWKB(…)`, `ST_SetSRID(…)`, `ST_Force2D(…)`, `ST_Transform(…)` |
| 4 | Large tables are split into enough files | average file ≤ ~128 MB (16–32 MB best) and `num_files` > 1 | **Yes** if a large table is 1 file, or its average file is > ~1 GB; warn at 128 MB–1 GB |
| 5 | A literal box prunes | a small box inside the extent reads ≪ total files | **Yes** if it reads every file |
| 6 | Large tables are spatially clustered | clustering on bbox scalars (xmin/ymin/xmax/ymax) or centroid x/y | No — warn (check 5 decides) |
| 7 | No world-spanning geometries | few or no rows whose bbox width ≥ half the world | Warn if the shape was cut at ±180° but bundled in one row (slow); **Yes** if it was never cut (wrong answers) — even outside the area of interest, since it covers nearly the whole map |
| 8 | Attributes flattened | names / categories / brands are top-level columns, not nested structs | No — warn |
| 9 | Reference tables exist and disambiguate | a boundary and/or landmark table with a name column and a type column | **Yes** if users will name places and nothing can resolve them |
| 10 | H3 grid tables (if any) are canonical | one resolution, one id type (BIGINT), one row per key (the cell, or cell + date / variable) | **Yes** if mixed resolution, STRING ids, or duplicate rows for the key |
| 11 | Categories users will ask about mean what they say | the rows behind "hospital", "station", "school" are that thing | No — warn, record the caveat (column description) and ask the user how to define it |

### 1–2. Type and SRID
```sql
SELECT table_name, column_name, full_data_type
FROM <catalog>.information_schema.columns
WHERE table_schema = '<schema>'
  AND (full_data_type ILIKE 'geometry%' OR full_data_type ILIKE 'geography%'
       OR column_name ILIKE ANY ('%geom%', '%shape%', '%wkt%', '%wkb%', 'lat%', 'lon%', 'lng%'));
```
A `STRING` / `BINARY` column named like a geometry (`SHAPE`, `wkt`, `geom_wkb`) = check 1 fails.

Per table, record SRID, geometry types and extent (in the table's own units):
```sql
SELECT ST_SRID(<geom>) AS srid, ST_GeometryType(<geom>) AS geom_type, count(*) AS n,
       min(ST_XMin(<geom>)) AS xmin, min(ST_YMin(<geom>)) AS ymin,
       max(ST_XMax(<geom>)) AS xmax, max(ST_YMax(<geom>)) AS ymax
FROM <t> GROUP BY ALL ORDER BY n DESC;
```
Polygon and MultiPolygon mixed in one column is fine. Tables in different SRIDs (a 4326 feature
table next to national metric layers) are fine too — record each SRID; the column descriptions
and examples must state it.

### 3. Views wrap the column?
```sql
SELECT t.table_name, t.table_type, v.view_definition
FROM <catalog>.information_schema.tables t
LEFT JOIN <catalog>.information_schema.views v USING (table_catalog, table_schema, table_name)
WHERE t.table_schema = '<schema>';
```
Fail if a **plain view** (`VIEW`) produces the geometry column with any function — it runs on
every read. If `view_definition` is blank (common for materialized views), `EXPLAIN` a filtered
`SELECT`: the scan's filter on the raw column name is the evidence. A rename is fine. A **materialized view** (`MATERIALIZED_VIEW`) that converts once
(e.g. `ST_GeomFromText(wkt, 27700) AS geometry`) is fine: the converted value is stored.
Views over views: follow the chain to the stored table.
`ST_Force2D(col)` in a view blocks pruning.
`ST_GeomFromWKB(col)` in a view or query blocks pruning, even on a clustered table.

### 4. File count and size
Tables: `DESCRIBE DETAIL <t>` → `numFiles`, `sizeInBytes`, `clusteringColumns`.
Materialized views (DESCRIBE DETAIL fails on them):
```sql
WITH f AS (SELECT DISTINCT _metadata.file_path AS path, _metadata.file_size AS size FROM <t>)
SELECT count(*) AS num_files, round(sum(size)/1e6,1) AS total_mb, round(avg(size)/1e6,1) AS avg_mb FROM f;
```
Views over views can hide `_metadata` (UNRESOLVED_COLUMN) — run it on the stored table at the end
of the chain, or use check 5 (files read + pruned ≈ the table's file count).
Thresholds: ≤ ~128 MB per file passes (16–32 MB is a tuning target, not a pass condition), 128 MB–1 GB warns, > ~1 GB blocks.
A table in 1 file cannot skip anything — every query reads it all. Few large files are the same problem in a milder form. Rule of thumb: `avg_mb` from the query above should be ≤ ~128.

### 5. Does a literal box prune? (decisive)
Pick a small box inside the extent from checks 1–2 (this is a test query, not an example):
```sql
SELECT count(*) FROM <t>
WHERE ST_Intersects(<geom>, ST_GeomFromText('POLYGON((<x0> <y0>, <x1> <y0>, <x1> <y1>, <x0> <y1>, <x0> <y0>))', <srid>));
```
Then read files read / pruned from the query profile or `system.query.history`
(`read_files`, `pruned_files`). Every file read = layout problem: check 4, 6, and the pipeline's
geo statistics settings (data-prep/transformations.md).

Query-history metrics can lag by minutes, or longer on a busy warehouse. Wait up to ~30 min; after that, hand off with
check 5 marked "pending" and read it in SKILL.md Step 6. While they're pending, don't block: confirm with `EXPLAIN` that the scan
carries the `ST_Intersects` filter, continue, and re-read the metrics before handing off. Run check 5 as a single-table statement (as above), so the statement-level `read_files` /
`pruned_files` in `system.query.history` are this table's. For multi-table examples the CLI gives
statement totals only (they sum every scan); record them as totals. `EXPLAIN` showing `ST_Intersects`
on the scan only shows the filter reached the scan — `pruned_files` is the proof.

### 6. Clustering
`DESCRIBE DETAIL <t>` → `clusteringColumns` (tables) or `DESCRIBE EXTENDED <t>` →
`clusteringColumns` in Table Properties (materialized views — the check applies to them too).

### 7. World-spanning geometries
A row outside the area users ask about still matters: a **never-cut** row covers nearly the whole
map, so it matches every area (blocker wherever it lies). A **cut-but-bundled** row only slows scans
and joins; outside the area of interest it can stay (warn).
```sql
SELECT <id>, ST_NumGeometries(<geom>) AS parts,
       ST_XMax(<geom>) - ST_XMin(<geom>) AS box_width,
       round(ST_Area(<geom>) / ((ST_XMax(<geom>) - ST_XMin(<geom>)) * (ST_YMax(<geom>) - ST_YMin(<geom>))), 3) AS area_to_box
FROM <t>
WHERE ST_XMax(<geom>) - ST_XMin(<geom>) > <half_world>;   -- 180 for 4326, 20037508 for 3857
```
A box wider than half the world means one of three things — tell them apart with the query's
`parts` and `area_to_box` columns, not the box alone:

| `parts` / `area_to_box` | What it is | Effect | Action |
|---|---|---|---|
| ≥ 2 / small (e.g. 0.04) | **Cut at ±180° but bundled**: slices at both map edges in one multipolygon | Slow, not wrong: the box spans the map, so the file can never be skipped and joins copy the row into every bin of its latitude band | Warn → one row per slice (`references/data-prep/transformations.md`) |
| 1 / ≈ 1.0 | **Never cut**: vertices jump 179° → −179° and planar maths joins them the long way round | **Wrong answers**: the polygon covers nearly the whole map | Blocker → cut at ±180° in source tooling, then one row per slice |
| any | **Genuinely global** (Antarctica, ocean or world polygons) | Real extent | Inspect by name; leave as is |

### 8. Attributes flattened
Names, categories and brands should be top-level columns (`references/data-prep/transformations.md`).

### 9. Reference tables
Ask the user which tables resolve named places (admin boundaries, landmarks). Confirm the name
column and a type column that disambiguates duplicates, then check how ambiguous names are:
```sql
SELECT <type_col>, <name_col>, count(*) AS n
FROM <boundary_table>
WHERE <name_col> ILIKE '%<a place users will name>%'
GROUP BY ALL ORDER BY n DESC;
```
The same name at several types (district vs constituency vs county) means every lookup must
filter the type column. Note the real name format (e.g. a type suffix stored inside the name) for the
column description and examples.

List every `<type_col>` value (and class, if any) with a count, not only the ones in the level map:
```sql
SELECT <type_col>, <class_col>, count(*) AS n FROM <boundary_table> GROUP BY ALL ORDER BY n DESC;
```
Rows outside the level map often answer other questions — e.g. a `country` row with class `land`
(coastline, islands vs mainland). Name them in the type column's description. The country land
multipolygon answers island-vs-mainland questions (largest part = mainland).

Also record the **level map**: which `<type_col>` value each word users say means ("province" =
`county`, "town" / "comune" = `locality`), and stored names that differ from the everyday name.
Both go into the geo text block's DISAMBIGUATION line and the name column's description
(`references/spatial-sql/gotchas.md` #15).

### 10. H3 grid tables
Grid tables (rasters aggregated to H3 cells) have no geometry: they join to other tables only by
**equal cell ids**. Three things break that join silently.

```sql
-- 10a. resolution and id type: expect ONE row (the canonical resolution, bigint)
SELECT h3_resolution(<cell>) AS res, typeof(<cell>) AS id_type, count(*) AS n
FROM <t> GROUP BY ALL;

-- 10b. one row per key. <key> = <cell>, or <cell> plus the date / variable columns
--      when the grid legitimately has several rows per cell (time series, several bands)
SELECT count(*) AS n, count(DISTINCT <key>) AS distinct_keys FROM <t>;

-- 10c. examples of duplicates, if 10b shows n > distinct_keys
SELECT <key>, count(*) AS rows FROM <t> GROUP BY ALL HAVING count(*) > 1 LIMIT 10;
```

| Result | Effect | Gate |
|---|---|---|
| 10a: more than one resolution | A res-9 id never equals a res-8 id → joins return **0 rows, no error** | **Block** |
| 10a: `id_type` = string | A hex string never equals the BIGINT id of the same cell → **0 rows, no error** | **Block** |
| 10b: `n > distinct_keys` | Each duplicate matches twice → counts inflate, averages are double-weighted | **Block** → `GROUP BY <key>` at build time |
| Several rows per cell because of a date / variable column, unique on the full key | Correct, but a join on the cell alone fans out the same way | Pass, if the column descriptions and examples say every join also matches or filters that column |

`count(DISTINCT col1, col2)` works for multi-column keys.

### 11. Category meaning
For each category users will ask about, look at what's behind it before writing examples:
```sql
SELECT <name_col>, <category_col>, <confidence_col>
FROM <poi_table>
WHERE <category_col> = '<value>' AND ST_Intersects(<geom>, (SELECT ST_Envelope(g) FROM <one area>))
ORDER BY rand() LIMIT 50;
```
If a sizeable share — rule of thumb: 5 or more of the 50 sampled rows (10%) — isn't that thing
(clinics under "hospital", metro stops under "train station"),
or one real place appears as many rows (one per department), warn: put the caveat in the column
description, make the geo text block say "state the definition used", and ask the user whether to
tighten it (a name rule, merging nearby rows, an authoritative list). Don't tighten it yourself — it
changes what the question means. See `references/spatial-sql/gotchas.md` #17.

## Decision

| Result | Next |
|---|---|
| No spatial columns, or no spatial questions | Leave this skill — parent skill only |
| Any blocker fails | Load `references/data-prep/transformations.md`, report the fixes, **stop**; offer the `databricks-pipelines` handoff (SKILL.md Step 2), then re-run these checks on the new table |
| Only warnings | Continue; include them in the parent's readiness assessment |
| All pass | Continue |

Report each failure as a row: table · check · evidence (query result) · fix (from
`references/data-prep/transformations.md`). This skill never runs the fix.
