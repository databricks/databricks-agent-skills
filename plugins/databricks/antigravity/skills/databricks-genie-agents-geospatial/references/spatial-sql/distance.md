# Distance and units

## Choose the CRS first (decision rule)
Decide this at build time with the space owner, then write it into the geo text block (`references/handoff.md`)
and use it in every example. Genie follows the examples' CRS; with none stated it measures in degrees.

1. **The question gives coordinates in a CRS** (e.g. an easting / northing): stay in that CRS. Never
   transform there and back.
2. **The table stores a metric geometry column** (e.g. `geometry_7794` next to `geometry_4326`): use
   it for distances and lengths.
3. **Otherwise, transform to a metric CRS for the area the data covers**, once per row, in a CTE:
   - distances and lengths: a local projected CRS in metres — the national grid within one country
     (e.g. 27700 Great Britain, 2154 France, 7794 Italy, 25832 Germany), a UTM zone for a region;
   - areas: an equal-area CRS (3035 for Europe, 5070 for the contiguous US, 6933 global);
   - data spanning continents: `ST_DistanceSphere` / `ST_DistanceSpheroid` for point-to-point only.
4. **Never measure on 4326** (`ST_Length`, `ST_Area`, `ST_Distance`, `ST_DWithin` all return
   degrees), and never convert degrees by a factor (`* 111.32`).
5. **Degree margins** for pruning come from the radius in SQL (below), never typed.

Ask the space owner which CRS to use when the data covers several countries or a region with no
single national grid; record the choice in the build log.

## Units follow the SRID
| SRID | Units | Distance functions |
|---|---|---|
| 4326 (lon/lat) | **degrees** | `ST_DistanceSphere` (points only → metres); `ST_DWithin` / `ST_Distance` compare / return **degrees** |
| Projected (27700, 2154, 3035, …) | metres | `ST_Distance`, `ST_DWithin`, `ST_Area` are metric directly |

`ST_DWithin(geometry, point, 800)` on 4326 means 800 **degrees**. `ST_Distance` on lon/lat points returns degrees too.
`ST_DistanceSphere` errors on lines and polygons.

## Straight-line distance, not travel distance
`ST_Distance`, `ST_DWithin` and `ST_DistanceSphere` measure the **straight line** to the nearest
point of the other geometry ("as the crow flies"). That fits "how far from the river / coast /
boundary". It is **not** the distance along a road or path ("how far by road", "drive time to the
nearest hospital"), which needs a road network and routing — not answerable with ST functions
alone. When a question implies travel distance, answer with straight-line distance only if the
answer says so, or say the data cannot give travel distance. Measuring the target's own length
(`ST_Length` of a road or river) is a different question again: clip it to the area first
("Length or area inside an area" below).

## One anchor ("within N m of X", "nearest X")
1. Look X up (boundary / landmark table, inside its containing area — see `references/spatial-sql/gotchas.md` #3). If the
   question gives coordinates, the anchor is that point in its stated CRS.
2. Build the search area: `ST_Transform(ST_Buffer(ST_Transform(origin, <metric_srid>), N), 4326)`.
3. Prune: `ST_Intersects(p.geometry, (SELECT ST_Envelope(search_area) FROM anchor))`.
4. Exact: `ST_DWithin(ST_Transform(p.geometry, <metric_srid>), a.origin_m, N)` (any geometry type,
   metres; or the stored metric column). `ST_DistanceSphere(p.geometry, a.origin) <= N` also works for
   points here, because the anchor side is one row — but use the metric form in examples, so Genie
   copies one distance pattern for every question (CRS rule above).

## How far / nearest, with no N in the question
Prune the target only with an area guaranteed to contain every candidate. Never use the small
set's unbuffered extent: the true nearest can lie just outside it, and the distance comes out too
large with no error.
- **To one named feature** ("how far is each site from {river}"): look the feature up first
  (filter its geometry type and class — `references/spatial-sql/gotchas.md` #11), then measure from every site to it. The
  lookup is a large-table scan: **always prune it** with a scalar-subquery envelope of an area that
  must contain the feature near the sites (the sites' area, or their extent buffered by the largest
  plausible distance). A name filter skips no files — `ILIKE '%name%'` least of all — so without the
  prune the scan reads the geometry of every file.
- **To the nearest of many** in a large table ("nearest {road / building / hospital} to each
  site"): if the question gives a distance N ("within 500 m"), N is the radius; otherwise use the
  owner's default search radius R. Prune with the sites' extent buffered by that radius, join on
  `ST_DWithin(…, radius)`, keep each site's nearest candidate, and report "none within R" for sites with
  no candidate — never drop them. Template: `references/spatial-sql/example-templates.md` S4b; ship it as an example whenever
  users ask nearest questions (`references/spatial-sql/gotchas.md` #19).

## Distance bands from a line or feature ("buildings 0–250 m, 250–500 m … from the river")
One distance per row, then `CASE`. Simplify the target first; never build ring geometries.
```sql
WITH line AS (SELECT ST_Simplify(ST_Union_Agg(l.geometry), 5) AS g        -- metric layer: 5 m
              FROM {line_table} l WHERE l.{name_col} = '{line}'),
zone AS (SELECT ST_Transform(ST_Buffer(g, {max_m}), 4326) AS g FROM line)
SELECT CASE WHEN d < 250 THEN '0-250 m' WHEN d < 500 THEN '250-500 m' ELSE '500 m+' END AS band,
       count(*) AS n
FROM (SELECT ST_Distance(ST_Transform(f.geometry, {line_srid}), l.g) AS d
      FROM {features} f CROSS JOIN line l
      WHERE ST_Intersects(f.geometry, (SELECT ST_Envelope(g) FROM zone)))   -- prune on the raw column
WHERE d < {max_m}
GROUP BY 1;
```
Cost scales with the target's vertex count: use a simplified line (`ST_Simplify`), not ring
geometries. The `CROSS JOIN` is to a one-row CTE, and the transform runs on rows that survived
the prune.

## Two sets ("what's near what")
Join with **`ST_DWithin`** so the engine runs a spatial join.

**Default — both sides in metres.** Transform each side to `<metric_srid>` once, in its own CTE
(after the prune), then `JOIN … ON ST_DWithin(a.g_m, b.g_m, N)`. Works for points, lines and
polygons; no trim needed.
```sql
WITH a AS (SELECT id, ST_Transform(geometry, <metric_srid>) AS g_m FROM set_a WHERE <prune>),
     b AS (SELECT id, ST_Transform(geometry, <metric_srid>) AS g_m FROM set_b WHERE <prune>)
SELECT a.id, min(ST_Distance(a.g_m, b.g_m)) AS dist_m
FROM a JOIN b ON ST_DWithin(a.g_m, b.g_m, N)
GROUP BY a.id;
```
This shape plans a spatial join; its prune is the scalar-subquery envelope of the area.

**Alternative — 4326 points, degree threshold** (no metric CRS fits, e.g. a continent-wide set).
This is CRS rule 3's last bullet, not an exception to rule 4: `ST_DWithin` on degrees only *selects
candidates* (a spatial join), and the distance itself is `ST_DistanceSphere` in metres, as a `WHERE`
trim on the candidate pairs — never as the join condition (`references/handoff.md` merge rule 2). Points only.

When to use which: the metric default for any set size that fits one projected CRS (a country, a
UTM zone); this alternative only when the sets span several CRS zones.

```sql
SELECT count(DISTINCT a.id)
FROM set_a a
JOIN set_b b
  ON ST_DWithin(a.geometry, b.geometry,
       (SELECT N / (111320 * cos(radians(greatest(abs(ST_YMin(g)), abs(ST_YMax(g)))))) * 1.1 FROM area))
WHERE ST_DistanceSphere(a.geometry, b.geometry) <= N
```

| Points of chain A within 200 m of chain B | `JOIN ON ST_DistanceSphere <= 200` | `JOIN ON ST_DWithin` + trim |
|---|---|---|
| One district | faster | slower |
| Metro area | slower | faster |
| Continent | much slower | much faster |

`ST_DistanceSphere` as the join condition plans a `CartesianProduct`; `ST_DWithin`
plans a `ShuffledSpatialJoin`. Use it in examples because Genie copies the shape to larger areas.
For the H3 k-ring alternative see `references/spatial-sql/h3.md` — `ST_DWithin` is the default.

### Degree threshold on 4326
- 1° latitude ≈ 111,320 m; 1° longitude ≈ 111,320 × cos(latitude) m.
- Threshold = `N / (111320 × cos(max |latitude|)) × 1.1` (covers N east–west at the latitude
  furthest from the equator, +10%). 200 m at 51.5° ≈ 0.0029°.
- Compute it in SQL with a scalar subquery; it keeps the spatial join.
  Never let Genie do the arithmetic by hand.
- Too large is safe (extra candidates, removed by the trim). Too small silently drops pairs.
- Breaks down near the poles and across the antimeridian — use a metric CRS there.

### Lines and polygons
`ST_DistanceSphere` is point-only. Use the metric default above: prune on the raw column, transform
the surviving rows once in a CTE, join with `ST_DWithin` in metres.

### Metric-SRID data
`ST_DWithin(a, b, N)` is already metres — no conversion, no trim (the default above, without the
transform).

## Length or area inside an area: clip
A line (river, road) or polygon that crosses the area's border must be **clipped** — cut at the
border, keeping only the part inside — before measuring:
```sql
sum(ST_Length(ST_Transform(ST_Intersection(r.geometry, a.g), <metric_srid>)))   -- area: ST_Area
```
Summing the **whole** length of every segment that touches the area counts the parts outside it,
and counts a crossing segment in full in every area it touches — close only when segments are
short relative to the area (e.g. city streets). Filter to lines first (`references/spatial-sql/gotchas.md` #11). See
`references/spatial-sql/gotchas.md` #12.

## Spatial joins in general
Plan types, and why outer joins fall back to a nested loop: `references/spatial-sql/joins.md`. Only distance needs
`ST_DWithin`.
