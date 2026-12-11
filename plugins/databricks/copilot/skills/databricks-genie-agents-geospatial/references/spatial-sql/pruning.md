# Spatial file pruning

Delta skips files by comparing each file's min/max geometry statistics with a **fixed**
geometry *before* reading. Two rules decide whether that can happen. Both are required.

**Scope:** worth it on large, clustered tables when the search area is a small part of the table; on small tables a plain JOIN is fine.

## Rule 1 — the large table's column must be RAW
No function around the stored geometry column in the predicate.

| Predicate on the point table | Prunes? |
|---|---|
| `ST_Intersects(p.geometry, <literal>)` | yes ✅ |
| `ST_Intersects(ST_Transform(p.geometry, <other srid>), <literal in that srid>)` | no, reads every file ❌ |
| `ST_Intersects(ST_Force2D(p.geometry), <literal>)` | no, reads every file ❌ |
| `ST_Intersects(ST_SetSRID(p.geometry, 4326), <literal>)` | no, reads every file ❌ |

Even no-op functions (`ST_Force2D`, `ST_SetSRID`) block pruning. Functions on the
*search-area* side are fine (`ST_SetSRID(ST_GeomFromWKT('…'), 4326)`).

## Rule 2 — the search area must be a literal or a scalar subquery, never a joined column

| How the search geometry reaches the large table | Prunes? |
|---|---|
| Literal in `WHERE` | yes ✅ |
| Scalar subquery in `WHERE`: `ST_Intersects(p.geometry, (SELECT g FROM area))` | yes ✅ |
| CTE + `JOIN area a ON ST_Contains(a.g, p.geometry)` | no, reads every file ❌ |
| CTE + `CROSS JOIN area a WHERE ST_Intersects(p.geometry, a.g)` | no, reads every file ❌ |
| Literal `VALUES` list in a CTE, picked by name, then joined | no, reads every file ❌ |

It is not `WHERE` vs `ON`: a joined column does not prune even when the predicate is
in `WHERE`. The scalar subquery is evaluated first and used like a literal (re-check after runtime upgrades).

Genie can write the joined form even when every example uses the scalar subquery, so the PATTERN
comment in every example names the wrong form explicitly (`references/spatial-sql/example-templates.md`).

The same holds for the **bbox columns**, even on a table clustered by them:

| How the region's box reaches the large table | Prunes? |
|---|---|
| bbox columns compared in a JOIN (`ON w.xmin <= a.xmax AND …`) | no ❌ |
| bbox columns against scalar subqueries (`w.xmin <= (SELECT xmax FROM area) AND …`) | yes ✅ |
| `ST_Intersects(w.geometry, (SELECT ST_Envelope(g) FROM area))` | yes ✅ |

Clustering makes skipping possible; only a literal or scalar subquery makes it happen. Use the
geometry form: one predicate, and the bbox columns stay hidden from Genie.

## The pattern: envelope prune + exact JOIN

```sql
WITH area AS (
  SELECT ST_Transform(b.geometry, 4326) AS g          -- transform the small side only
  FROM {boundaries} b
  WHERE b.{type_col} = '{type}' AND b.{name_col} ILIKE '%{area_term}%'
)
SELECT count(DISTINCT p.id)
FROM {points} p
JOIN area a ON ST_Intersects(a.g, p.geometry)                       -- exact membership (edges count)
WHERE ST_Intersects(p.geometry, (SELECT ST_Envelope(ST_Union_Agg(g)) FROM area))  -- prunes files
```

- Prune with the **envelope** (bounding rectangle), not the full boundary. Same pruning, but the
  per-row check against a 5-point rectangle is cheap.
- The envelope always contains the boundary, so nothing is lost. The JOIN removes the corners.
- The JOIN alone is the exact check — it never prunes, but it is fast (BroadcastSpatialJoin).
- The scalar subquery must return **one row**: `LIMIT 1` for landmarks, `ST_Union_Agg` for many
  areas: `(SELECT ST_Envelope(ST_Union_Agg(g)) FROM areas)`, then JOIN each area.
- Areas **far apart** (two cities): one envelope covers everything between them. Use one
  `UNION ALL` branch per area, each with its own envelope prune.
- Each scan of a large table needs its **own** prune line (e.g. the landmark lookup scan and the
  final scan both prune).
- In an outer join, put the prune on the **large table's side** (its own subquery or `WHERE`).
  A `WHERE` on the right side of a `LEFT JOIN` drops the unmatched (NULL) rows and turns it into
  an inner join (standard SQL). Which side the large table sits on also decides the join type —
  `references/spatial-sql/joins.md`.
- A name filter alone (`WHERE name ILIKE …`) prunes nothing on geometry.
- Small tables (< ~1M rows, a few files): the prune can cost more wall-clock than it saves. Keep the
  pattern in examples anyway — Genie copies the shape onto the large tables.
- A question with no spatial filter ("average height across the whole dataset") scans every
  file whatever the layout. That is expected, not a pruning failure.

## Literal geometry — only for user-defined areas
Use a literal polygon / point only when the **user supplies** the coordinates or polygon.
For any named place, look it up: boxes Genie invents for a named place drop rows or add
neighbours.

## Transforming the large table
Never as the only spatial predicate (Rule 1). If a metric test on the large table is needed,
prune on the raw column first, then transform the surviving rows in a later step.
