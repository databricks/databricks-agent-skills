# Example SQL templates (query shapes)

Instantiate one example per shape the user's questions need — the parent's rule: cover distinct
query shapes, not a count. Each example uses the **default** feature definitions agreed in SKILL.md
Step 3. An example that narrows one (e.g. "centre line only", "open places only" when closed ones
count) must say so in its question and keep the narrowing out of every other example — Genie copies
an example's filters to any question that looks like it (`references/spatial-sql/gotchas.md` #20). Fill placeholders with the user's real tables and **looked-up**
places; pick places that are **not** in the benchmark questions. Qualify every column (parent
rule). Run each once and check rows + files pruned before handing off.

Placeholders: `{points}` large point table (4326) · `{footprints}` large polygon table (4326) ·
`{lines}` large line table · `{boundaries}` boundary table · `{name_col}` / `{type_col}` its name /
type columns · `{area_term}` the user's word for the area (e.g. 'Roma', not the stored 'Roma Capitale') · `{landmarks}` landmark / POI table (often = `{points}`) · `{rank_col}` a quality
column to rank lookups (e.g. `confidence`) · `{category_filter}` the category definition agreed
in the parent's requirements step (exact value or roll-up — never invented here) ·
`{grid}` H3 grid table · `{res}` its resolution · `<metric_srid>` regional metric CRS ·
`{small_set}` a small table matched against a large one (e.g. a portfolio of sites) · `{large}` the large table ·
`<area_srid>` equal-area CRS for areas (`references/spatial-sql/distance.md`, "Choose the CRS first").

Membership joins use `ST_Intersects` (boundary-inclusive): `ST_Contains` drops points that lie on
an outline (`references/spatial-sql/gotchas.md` #10). Use `ST_Contains` only for "strictly inside" questions.

Each example starts with this comment (Genie copies it with the pattern):
```sql
-- PATTERN: look the place up in a CTE (level + name ILIKE); prune each large-table scan with
-- ST_Intersects(<raw geometry>, (SELECT ST_Envelope(g) FROM <cte>)) — a scalar subquery, never a
-- joined / CROSS JOINed CTE column (that skips no files); exact membership via JOIN ON ST_Intersects;
-- distances / lengths in EPSG:<metric_srid>, areas in EPSG:<area_srid>.
```

## Area lookups (every template)
Resolve an area by **level and partial name**: `b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{area_term}%'`,
and return the resolved name (`b.{name_col} AS area`) in the result, grouped by it. Then:
- **no rows** = the area isn't in the data → say so and list close names; never report 0;
- **several areas** = ask which (or answer per area if the question allows it);
- one row = state the stored name used ("Roma Capitale").

## Choosing shapes
| User question looks like | Shape |
|---|---|
| "How many / average X in {area}" | S1 |
| "Compare / rank X across {areas}" (a few) | S2 |
| "X within N m of {landmark}", "nearest X to {landmark}" | S3 |
| "X within N m of a Y" (both sets) | S4 |
| "Nearest Y to each X", "how far is each X from the nearest Y" | S4b |
| "What's inside {landmark}" | S5 |
| "Is {landmark} on {land use / zone}" (metric reference layer) | S6 |
| "Total length / area of X in {area}" | S7 |
| "Which of my {small set} are in / touch a {large-table feature}" (no named area) | S8 |
| "X in distance bands from {line}" | `references/spatial-sql/distance.md`, "Distance bands" |
| "X per region" across **many** regions; hotspots | H1, H4 (`references/spatial-sql/h3.md` decides ST vs H3) |
| "Average {grid value} **in / over** {area(s)}" (zonal) | H2 — area-weighted over the area, never the average at the sites |
| "{grid value} **at** each of my {sites}" (point sampling) | H3 |

Add **both** H2 and H3 examples when a grid table is present and users ask either kind: with only
H3, Genie answers zonal questions with the average at the sites.

## S1 — Inside a named area (count / aggregate)
```sql
WITH area AS (
  SELECT b.{name_col} AS area, ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{area_term}%'
)
SELECT a.area, count(DISTINCT p.id) AS n                 -- no row = area not found; >1 row = ask which
FROM {points} p
JOIN area a ON ST_Intersects(a.g, p.geometry)
WHERE {category_filter}
  AND ST_Intersects(p.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
GROUP BY a.area;
```
Lines / polygons: use `ST_Intersects(f.geometry, a.g)` in the JOIN.
Boundary names come from the table (readiness check 9): match the user's word with `ILIKE` within
the level ("Area lookups" above). Entity matching on `{name_col}` helps but does not replace the
partial match. A count over an area that matched nothing has no row — never write it as 0.

## S2 — Compare a few named areas (density / league table)
```sql
WITH areas AS (
  SELECT b.{name_col} AS area, b.area_hectares, ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE ANY ('%{a1}%', '%{a2}%', '%{a3}%')
),
scoped AS (
  SELECT p.id, p.geometry
  FROM {points} p
  WHERE {category_filter}
    AND ST_Intersects(p.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM areas))
),
counts AS (                                          -- inner join: exact membership (spatial join)
  SELECT a.area, count(DISTINCT s.id) AS n
  FROM areas a
  JOIN scoped s ON ST_Intersects(a.g, s.geometry)
  GROUP BY a.area
)
SELECT a.area, coalesce(c.n, 0) AS n,               -- every requested area kept, 0 where nothing matched
       round(coalesce(c.n, 0) / (a.area_hectares / 100.0), 1) AS per_km2
FROM areas a
LEFT JOIN counts c ON c.area = a.area               -- join back on the name (references/spatial-sql/joins.md)
ORDER BY per_km2 DESC;
```
Areas far apart (two cities): one `UNION ALL` branch per area, each with its own envelope prune.

**Per-area results keep every area** — the `counts` + `LEFT JOIN` shape above: "X in each province
of {region}" lists all the provinces, with 0 where nothing matched. **Which areas are in a region:** use the
region code / parent column when the table has one (e.g. `b.region = '{region_code}'`) — never
`ST_Intersects(region, b)`, which also returns the neighbours that share its border.

## S3 — Within N metres of a landmark
```sql
WITH area AS (
  SELECT ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{containing_area}%'
),
anchor AS (
  SELECT l.{name_col} AS landmark, ST_Transform(l.geometry, <metric_srid>) AS origin_m,
         ST_Transform(ST_Buffer(ST_Transform(l.geometry, <metric_srid>), {N}), 4326) AS search_area
  FROM {landmarks} l
  JOIN area a ON ST_Intersects(a.g, l.geometry)
  WHERE l.{name_col} ILIKE '%{landmark_term}%'          -- partial match; no category filter (Genie guesses its value)
    AND ST_Intersects(l.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
  ORDER BY l.{rank_col} DESC
  LIMIT 1
)
SELECT an.landmark, f.name, round(ST_Distance(ST_Transform(f.geometry, <metric_srid>), an.origin_m)) AS distance_m
FROM {points} f
JOIN anchor an ON ST_DWithin(ST_Transform(f.geometry, <metric_srid>), an.origin_m, {N})   -- metres
WHERE {category_filter}
  AND ST_Intersects(f.geometry, (SELECT ST_Envelope(search_area) FROM anchor))      -- prune on the raw column
ORDER BY distance_m;
```
Return the resolved `landmark` with the answer (list: a column; count:
`SELECT (SELECT landmark FROM anchor) AS landmark, count(DISTINCT f.id) …`), so a failed lookup
shows as no rows / NULL landmark instead of a plain 0 (`references/spatial-sql/gotchas.md` #2).
If the question gives coordinates instead of a landmark, they are the anchor, in the CRS stated
(`ST_Point(x, y, <srid>)`; x = longitude / easting). Don't look anything up and don't transform the
point there and back (`references/spatial-sql/distance.md`, CRS rule 1).

## S4 — What's near what (two sets)
```sql
WITH area AS (
  SELECT ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{area_term}%'
),
set_a AS (
  SELECT f.id, ST_Transform(f.geometry, <metric_srid>) AS g_m FROM {points} f      -- transform once, here
  JOIN area a ON ST_Intersects(a.g, f.geometry)
  WHERE {set_a_filter} AND ST_Intersects(f.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
),
set_b AS (
  SELECT f.id, ST_Transform(f.geometry, <metric_srid>) AS g_m FROM {points} f
  WHERE {set_b_filter}
    AND ST_Intersects(f.geometry, (SELECT ST_Buffer(ST_Envelope(ST_Union_Agg(g)), {margin_deg}) FROM area))  -- B may lie just outside the area
)
-- Distance join: ST_DWithin in metres (spatial join); one row per set-A feature.
SELECT sa.id, round(min(ST_Distance(sa.g_m, sb.g_m))) AS nearest_m
FROM set_a sa
JOIN set_b sb ON ST_DWithin(sa.g_m, sb.g_m, {N})
GROUP BY sa.id;
```

`{margin_deg}` > N in degrees at the area's latitude (N / 111,320 / cos(lat), +10%): a set-B
feature just across the border can still be within N of a set-A feature inside it. Lines and
polygons work the same way (`references/spatial-sql/distance.md`, "Two sets").

## S4b — Nearest Y to each X (search radius + rank)
Same CTEs as S4. `{R}` is the radius in metres: the question's distance when it gives one ("within
500 m", "2 km catchment"), otherwise the owner's default search radius (stated in the answer). Prune
set B with the area buffered by R — a default radius larger than the question's distance only adds
scanned data. Join
**on `ST_DWithin` within R**, then keep the closest.
```sql
WITH area AS (...as in S4...),
set_a AS (...as in S4...),
set_b AS (...as in S4, {margin_deg} from {R}...),
nearest AS (
  SELECT sa.id, sb.id AS nearest_id, round(ST_Distance(sa.g_m, sb.g_m)) AS distance_m
  FROM set_a sa
  JOIN set_b sb ON ST_DWithin(sa.g_m, sb.g_m, {R})          -- spatial join; never JOIN without ON / CROSS JOIN
  QUALIFY row_number() OVER (PARTITION BY sa.id ORDER BY ST_Distance(sa.g_m, sb.g_m), sb.id) = 1
)
SELECT sa.id, n.nearest_id, n.distance_m                     -- distance_m IS NULL = none within {R} m: say so, don't drop
                                                             -- (key "none" on the distance, never on a name: names can be NULL)
FROM set_a sa
LEFT JOIN nearest n ON n.id = sa.id;                         -- join back on id (references/spatial-sql/joins.md), not a spatial LEFT JOIN
```

## S5 — Everything inside a landmark's building (chained lookups)
The top-ranked point for a place may not sit inside any footprint (`references/spatial-sql/gotchas.md` #4), so keep every
candidate point and take the largest footprint that contains one.
```sql
WITH area AS (
  SELECT ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{containing_area}%'
),
candidates AS (
  SELECT l.geometry AS origin
  FROM {landmarks} l
  JOIN area a ON ST_Intersects(a.g, l.geometry)
  WHERE l.{name_col} ILIKE '%{landmark_term}%'          -- no category filter (see S3)
    AND ST_Intersects(l.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
),
footprint AS (
  SELECT bl.geometry AS g
  FROM {footprints} bl
  JOIN candidates c ON ST_Intersects(bl.geometry, c.origin)
  WHERE ST_Intersects(bl.geometry, (SELECT ST_Envelope(ST_Union_Agg(origin)) FROM candidates))
  ORDER BY ST_Area(bl.geometry) DESC                  -- ranking only; degrees² is fine locally
  LIMIT 1
)
SELECT f.category, count(*) AS n
FROM {points} f
JOIN footprint fp ON ST_Intersects(fp.g, f.geometry)
WHERE ST_Intersects(f.geometry, (SELECT ST_Envelope(g) FROM footprint))
GROUP BY f.category
ORDER BY n DESC;
```

## S6 — Feature on a metric reference layer (cross-CRS)
Transform the **small** side (the looked-up feature) to the reference layer's SRID.
```sql
WITH area AS (
  SELECT ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{containing_area}%'
),
site AS (
  SELECT l.{name_col} AS landmark, ST_Transform(l.geometry, {ref_srid}) AS g_ref
  FROM {landmarks} l
  JOIN area a ON ST_Intersects(a.g, l.geometry)
  WHERE l.{name_col} ILIKE '%{landmark_term}%' AND ST_Intersects(l.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
  ORDER BY l.{rank_col} DESC
  LIMIT 1
)
SELECT s.landmark, r.{ref_attr}, r.name
FROM {ref_layer} r
CROSS JOIN site s
WHERE ST_Intersects(r.geometry, s.g_ref);   -- small reference table: no pruning needed
```
If the reference layer is large, prune it too: `ST_Intersects(r.geometry, (SELECT g_ref FROM site))`.

## S7 — Total length / area in a named area (precomputed metres)
```sql
WITH area AS (
  SELECT b.{name_col} AS area, b.area_hectares, ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{area_term}%'
)
SELECT a.area, round(sum(r.length_m) / 1000.0, 1) AS km,
       round(sum(r.length_m) / 1000.0 / (a.area_hectares / 100.0), 1) AS km_per_km2
FROM area a
JOIN {lines} r ON ST_Intersects(r.geometry, a.g)
WHERE {line_filter}
  AND ST_GeometryType(r.geometry) IN ('ST_LineString', 'ST_MultiLineString')   -- lines only (references/spatial-sql/gotchas.md #11)
  AND ST_Intersects(r.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
GROUP BY a.area, a.area_hectares;
```
No precomputed `length_m`: clip in the stored CRS (the prune and the area match run there), then
transform the clipped piece and measure it in the metric CRS —
`round(sum(ST_Length(ST_Transform(ST_Intersection(r.geometry, a.g), <metric_srid>))) / 1000.0, 1) AS km`
(areas: `ST_Area(ST_Transform(…, <area_srid>))`). Never `ST_Length` / `ST_Area` on 4326.

`sum(length_m)` counts a segment crossing the boundary **in full** — close enough only when
segments are short relative to the area (city streets). For long features such as rivers, clip
instead (`references/spatial-sql/distance.md`, "Length or area inside an area"; `references/spatial-sql/gotchas.md` #12):
`round(sum(ST_Length(ST_Transform(ST_Intersection(r.geometry, a.g), <metric_srid>))) / 1000.0, 1) AS km`.

## S8 — Small set × large table (join + prune)
The small set's own extent is the search area: prune the large table with it, then join for the
exact match.
```sql
SELECT s.id, count(f.id) AS matches                          -- one row per small-set row
FROM {small_set} s
JOIN {large} f ON ST_Intersects(f.geometry, s.geometry)      -- exact match; spatial join
WHERE ST_Intersects(f.geometry, (SELECT ST_Envelope(ST_Union_Agg(geometry)) FROM {small_set}))  -- prune
GROUP BY s.id;
```
Keep the join an inner join (`references/spatial-sql/joins.md`).

## H3 shapes
Rules and when to prefer them: `references/spatial-sql/h3.md`. Every scan of a geometry table still gets its envelope prune.

### H1 — Points per region across many regions (polyfill, all regions together)
```sql
WITH areas AS (
  SELECT b.{name_col} AS area, b.area_hectares, ST_Transform(b.geometry, 4326) AS g
  FROM {boundaries} b WHERE b.{type_col} = '{type}' AND {area_set_filter}
),
cells AS (SELECT area, area_hectares, explode(h3_polyfillash3(ST_AsWKB(g), {res})) AS h3_cell FROM areas),
pts AS (
  SELECT h3_pointash3(ST_AsWKB(p.geometry), {res}) AS h3_cell, p.id
  FROM {points} p
  WHERE {category_filter}
    AND ST_Intersects(p.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM areas))
)
SELECT c.area, count(DISTINCT s.id) AS n,
       round(count(DISTINCT s.id) / (any_value(c.area_hectares) / 100.0), 1) AS per_km2
FROM cells c JOIN pts s USING (h3_cell)
GROUP BY c.area ORDER BY n DESC;
```

### H2 — Grid value over polygons (zonal statistics: tessellate + chip weights)
```sql
WITH t AS (
  SELECT b.{name_col} AS area, explode(h3_tessellateaswkb(ST_AsWKB(ST_Transform(b.geometry, 4326)), {res})) AS c
  FROM {boundaries} b WHERE b.{type_col} = '{type}' AND {area_set_filter}
),
j AS (
  SELECT t.area, v.{value},
         ST_Area(ST_Transform(ST_GeomFromWKB(t.c.chip, 4326), <area_srid>)) AS chip_m2
  FROM t JOIN {grid} v ON t.c.cellid = v.h3_cell                -- equality only
)
SELECT area, sum({value} * chip_m2) / sum(chip_m2) AS weighted_{value}
FROM j GROUP BY area ORDER BY weighted_{value} DESC;
```

### H3 — Enrich points with a grid value
```sql
WITH area AS (...one area, as in S1...),
pts AS (
  SELECT h3_pointash3(ST_AsWKB(p.geometry), {res}) AS h3_cell, count(DISTINCT p.id) AS n   -- grid's res + BIGINT
  FROM {points} p JOIN area a ON ST_Intersects(a.g, p.geometry)
  WHERE {category_filter} AND ST_Intersects(p.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))
  GROUP BY 1
)
SELECT s.h3_cell, s.n, v.{value}
FROM pts s JOIN {grid} v ON s.h3_cell = v.h3_cell;         -- equality only
```

### H4 — Cells as hexagons for a map
```sql
SELECT h3_h3tostring(c.h3_cell) AS cell, c.n,
       ST_AsText(ST_SetSRID(ST_GeomFromWKB(h3_boundaryaswkb(c.h3_cell)), 4326)) AS hexagon_wkt,
       h3_centeraswkt(c.h3_cell) AS centre
FROM {cell_counts} c;
```
Never `avg(lon), avg(lat)` of the members as the cell location.
