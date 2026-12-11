# Spatial joins: plan types

## Spatial join vs nested loop
A spatial join builds a spatial index (R-tree) over one side's geometries and probes it with the
other side, so each row is compared only with nearby candidates. **Broadcast** = the indexed side
is copied to every worker, so it must be small. Plans show `BroadcastSpatialJoin`, or
`ShuffledSpatialJoin` when both sides are large. Without an index the planner falls back to
`BroadcastNestedLoopJoin`: every pair is tested, so the cost is rows(left) × rows(right).

`JOIN … ON ST_Intersects / ST_Contains` plans a spatial join (BroadcastSpatialJoin) — fine for
containment and overlap. For distance, join with `ST_DWithin` (`references/spatial-sql/distance.md` "Two sets").
Check the plan with `EXPLAIN` when an example joins two tables.

## Outer joins
A `LEFT JOIN` must return every row of the left side, matched or not, so the index can only be
built on the **right** side. `RIGHT JOIN` is the mirror image.
- `small LEFT JOIN big` → the index would be on the big table → **nested loop**.
- `big RIGHT JOIN small` → the same nested loop.
- `big LEFT JOIN small` → spatial join, but it keeps every row of the big table (a different question).

→ To keep every row of the small side ("for each site…", "which are not in a building"):
**inner join first, then join the result back to the small side on its id.**

```sql
WITH hits AS (
  SELECT p.id, count(b.id) AS n
  FROM {points} p
  JOIN {large} b ON ST_Intersects(b.geometry, p.geometry)
  WHERE ST_Intersects(b.geometry, (SELECT ST_Envelope(ST_Union_Agg(geometry)) FROM {points}))
  GROUP BY p.id
)
SELECT p.id, coalesce(h.n, 0) AS n
FROM {points} p
LEFT JOIN hits h ON h.id = p.id
```

When the question asks only for matches ("which sites are inside a building"), the inner
join alone is the answer (`references/spatial-sql/gotchas.md` #10). When it asks for every site or every area ("for each
province …"), the join back is required — areas with no match must appear with 0
(`references/spatial-sql/example-templates.md`, after S2). Join + prune example shape: `references/spatial-sql/example-templates.md` S8.

| Shape | Plan | Speed |
|---|---|---|
| points JOIN footprints (inner) | BroadcastSpatialJoin | fast ✅ |
| points LEFT JOIN footprints | BroadcastNestedLoopJoin | very slow ❌ |
| footprints RIGHT JOIN points | BroadcastNestedLoopJoin | — |
| footprints LEFT JOIN points | BroadcastSpatialJoin | — |
| inner, then LEFT JOIN back on id | BroadcastSpatialJoin + SortMergeJoin | slower than inner, far faster than LEFT JOIN ✅ |
