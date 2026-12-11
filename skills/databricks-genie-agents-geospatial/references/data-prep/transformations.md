# Data transformations (when readiness fails)

Fixes for the checks in [readiness.md](readiness.md). Load this only when a blocker fails.

Report these to the user / their data engineer. **This skill never runs them** — the parent
skill's rules forbid mutating Unity Catalog objects. Apply once, at build time, never per query.

This file holds the **geo-specific** parts only. For how to write, schedule and refresh a
pipeline, materialized view or streaming table, use the `databricks-pipelines` skill; for ST/H3
function syntax, `databricks-dbsql`.

Placeholders: `<src>` source table · `<t>` target · `<srid>` the data's real SRID ·
`<metric_srid>` an equal-area / metric CRS for the region (e.g. 3035 for Europe, 5070 for the
contiguous US) · `<res>` the canonical H3 resolution.

## Summary: what a Genie-facing spatial table looks like

| Item | Why |
|---|---|
| Native `GEOMETRY(<srid>)`, converted at ingest | Per-file geometry stats exist only for the native type (readiness 1, 3) |
| Bbox scalars `xmin, ymin, xmax, ymax` + `CLUSTER BY (xmin, ymin, xmax, ymax)` | Puts nearby rows in the same files, so the stats can skip (readiness 5, 6) |
| Geo statistics settings on the pipeline | See below |
| Files of ~16–128 MB, many per large table | One file cannot be skipped (readiness 4) |
| Flattened names / brand / category columns, plus `lon`, `lat` for points | Genie value-matches top-level columns; lon/lat render maps |
| Category roll-up column next to the leaf category | Leaf enums are fragmented (see below) |
| National layers kept in their native metric CRS, SRID stated in table + column comments | Metres directly; makes the cross-CRS rule visible |
| Precomputed metric measures (`length_m`, `area_m2`) | Totals become a `SUM`, not a per-row transform |
| Column comments applied **after** a pipeline build | Inline comments are stripped in pipeline SQL |
| Reference tables: boundaries / landmarks with name + type columns | Genie resolves places instead of inventing them |

## Geometry stored as WKT / WKB (readiness 1)
```sql
SELECT * EXCEPT (<wkt_col>), ST_GeomFromWKT(<wkt_col>, <srid>) AS geometry   -- or ST_GeomFromWKB(<wkb_col>, <srid>)
FROM <src>
```
Never convert in a plain view or in the query: `ST_GeomFromWKB(col)` on the column blocks pruning.
A materialized view that converts once is fine (the value is stored).

## Missing SRID (readiness 2)
Set it when writing the table, not in queries:
```sql
SELECT ..., ST_SetSRID(<geom>, 4326) AS geometry FROM <src>   -- only if the coordinates ARE lon/lat
```
`ST_SetSRID` only relabels. If the data is in another CRS (e.g. 3857 metres) use
`ST_Transform(ST_SetSRID(<geom>, 3857), 4326)` — relabelling metres as degrees gives wrong answers.

## Function on the geometry column in a view (readiness 3)
Move the function into the table / MV build so the served column is stored raw. A rename
(`geom AS geometry`) is fine.

## Bbox scalars, clustering and geo statistics (readiness 4–6)
```sql
-- pipeline-level configuration (on serverless, notebook-level spark.conf.set may be rejected)
--   spark.databricks.delta.geo.preview.statsWrite.enabled:   "true"
--   spark.databricks.delta.geo.preview.dataSkipping.enabled: "true"
CREATE OR REFRESH MATERIALIZED VIEW <t>
CLUSTER BY (xmin, ymin, xmax, ymax)
AS SELECT *, ST_XMin(geometry) AS xmin, ST_YMin(geometry) AS ymin,
             ST_XMax(geometry) AS xmax, ST_YMax(geometry) AS ymax
FROM <src_with_native_geometry>;
```
- If the source already carries a bbox struct (e.g. Overture), cast its fields instead of recomputing.
- With this layout a bare `ST_Intersects(geometry, <box>)` prunes the same as an explicit bbox predicate. The bbox columns never
  need to appear in a query (hide them from Genie, see `references/handoff.md`).
- Keep the two geo statistics settings on the pipeline.
- Centroid keys (`cx, cy` from `ST_Centroid`) are an alternative cluster key for tables outside a pipeline:
  ```sql
  CREATE OR REPLACE TABLE <t> CLUSTER BY (cx, cy)
  TBLPROPERTIES ('delta.targetFileSize' = '16mb')
  AS SELECT /*+ REPARTITION_BY_RANGE(<n_files>, cx, cy) */
         *, ST_X(ST_Centroid(geometry)) AS cx, ST_Y(ST_Centroid(geometry)) AS cy
  FROM <src>;
  ```
- Then re-run readiness 4 and 5. Materialized views may not accept `delta.targetFileSize`; a scheduled job writing a regular table from the MV gives full control.
- Remote sources (Delta Sharing, Marketplace): materialise a local, filtered, clustered copy —
  remote tables don't carry your clustering.

## World-spanning multipolygons (readiness 7)
On a lon/lat map, −180° is the far west (left edge) and +180° the far east (right edge); on the
globe they are the same line (the antimeridian, in the Pacific). A shape that straddles it — eastern
Russia, Fiji, the Aleutians — is usually stored as slices at both edges of the map:

```
 -180° (west edge)                                        +180° (east edge)
BEFORE  │▓▓┐ ◄────────── one box spans the whole map ──────────► ┌▓▓│
        one row: MULTIPOLYGON(slice A, slice B)  →  box -180 … +180
AFTER   │▓▓│ row 1: id, slice A, box -180 … -169      row 2: id,  │▓▓│
                                                    slice B, box 176 … 180
```

The slices are fine; the problem is storing them in **one row**, so one box stretches across the
map. Store **one row per slice**, keeping the source id — each slice gets a tight box:
```sql
CREATE OR REPLACE TABLE <t>_parts
CLUSTER BY (xmin, ymin, xmax, ymax) AS
SELECT <id>, n AS part_no,
       ST_GeometryN(geometry, n) AS geometry,
       ST_XMin(ST_GeometryN(geometry, n)) AS xmin, ST_YMin(ST_GeometryN(geometry, n)) AS ymin,
       ST_XMax(ST_GeometryN(geometry, n)) AS xmax, ST_YMax(ST_GeometryN(geometry, n)) AS ymax
FROM <t>
LATERAL VIEW explode(sequence(1, ST_NumGeometries(geometry))) p AS n;
```
`ST_NumGeometries`, `ST_GeometryN` and `ST_Dump` (returns an array of parts) exist on Databricks SQL serverless.
- Queries over the parts table: count / list shapes with `count(DISTINCT <id>)` (a shape near the
  line can match on both slices); rebuild the whole shape with `ST_Union_Agg(geometry) … GROUP BY <id>`.
- Distances near the line: a point at 179.9° and a slice at −179.9° are ~20 km apart but 359.8° apart
  in planar degrees — use spherical distance or test both sides.
- **Never cut** (readiness 7, `parts = 1`, `area_to_box ≈ 1`): the geometry itself is wrong.
- Applies to any multipolygon whose parts are far apart (archipelagos, overseas territories);
  the antimeridian is the extreme case. Genuinely global shapes (Antarctica) don't benefit.

## Nested attributes and categories (readiness 8)
```sql
SELECT id,
       names.primary                          AS name,
       brand.names.primary                    AS brand_name,
       element_at(taxonomy.hierarchy, 1)      AS category_group,      -- roll-up
       categories.primary                     AS category,            -- leaf
       array_join(categories.alternate, ', ') AS alternate_categories,
       try_element_at(addresses, 1).locality  AS locality,            -- display only, never a spatial filter
       ST_X(geometry) AS lon, ST_Y(geometry) AS lat,
       geometry, xmin, ymin, xmax, ymax
FROM <src>
```
(Field paths follow the Overture schema — map them to yours.)
A roll-up column lets Genie match the user's term.

## National / metric layers and precomputed measures
- Keep a national layer in its own metric SRID; state it in the table comment and the geometry
  column comment ("SRID 27700, metres — transform this small side to 4326 before joining 4326 tables").
- Precompute: `round(ST_Length(ST_Transform(geometry, <metric_srid>)), 1) AS length_m` for lines;
  keep `area_m2` / `area_hectares` for polygons. Use a fixed SRID, not `ST_EstimateSRID`
  (not resolvable in pipeline runtime).

## Column comments after a pipeline build
Pipeline SQL strips inline column comments; only the table `COMMENT` survives. Add an
idempotent post-build task — ALTERed comments survive later refreshes:
```sql
ALTER MATERIALIZED VIEW <t> ALTER COLUMN geometry COMMENT 'Point, SRID 4326 — the source of truth for location. Query it directly.';
ALTER MATERIALIZED VIEW <t> ALTER COLUMN xmin COMMENT 'Bbox min x. Clustering key only — do not use in queries.';
```
In Python pipelines, comments declared in an explicit `schema=` DDL are kept.

## MV, view or job
- **MV** when the source is nested, remote, or files in a volume (e.g. WKT CSV via `read_files`).
- **View** only when the source is already local, clustered and needs a rename-level reshape
  (it inherits the source's clustering; no copy).
- **Job notebook** for formats SQL pipelines can't read (GeoPackage, shapefile, `.7z`):
  geopandas → WKT → `ST_GeomFromText(wkt, <srid>)` into a clustered table. Check `gdf.crs`.

## H3 grid tables (readiness 10)
```sql
CREATE OR REPLACE TABLE <t> CLUSTER BY (h3_cell)
COMMENT 'Value on H3 resolution <res>, BIGINT h3_cell, no geometry column. Join by EQUALITY on h3_cell.'
AS SELECT h3_cell, avg(<value>) AS <value>          -- one row per cell (tile seams create duplicates)
FROM <grid_src>
WHERE <value> IS NOT NULL AND <value> <> <nodata_value>   -- drop the raster's nodata sentinel only
                                                       -- (often -9999 or similar; NEVER >= 0, which drops
                                                       -- real negatives like NDVI or sub-zero temperatures)
GROUP BY h3_cell;
```
- One resolution, BIGINT ids. Clustering does not enforce uniqueness.
- Time series or several variables per cell: keep one row per **key** (`GROUP BY h3_cell, <date or
  variable>`), cluster by `(h3_cell, <date>)`, and say in the comment that joins must match or filter that column.
- An `h3_cell` column on a vector table: derive it in the query (or a space expression) unless
  the table is ~100M+ rows and H3 joins dominate.
- Very large rasters: read only the extent you need (windowed reads per row band fanned out on
  serverless, then `h3_longlatash3` + `avg`), or retile on a classic cluster.
