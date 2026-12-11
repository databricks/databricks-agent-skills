# What Genie gets wrong when it writes spatial SQL

The fix for each is in the examples and the geo text block (`references/handoff.md`); Genie follows example SQL over text (`references/handoff.md`, "Why examples").

## 1. Invented coordinates, boxes and codes
Without a reference lookup in the examples, Genie writes boxes and census codes from memory and
labels them "verified".

→ Examples look places up by **name + type column**, never by a recalled code or coordinate.

## 2. Guessed values in landmark lookups
Asked about a landmark, Genie copies the example's lookup shape and **guesses the category
value**. The lookup comes back empty and Genie answers 0 instead of "not found", even when the
text block says to report an empty lookup. An exact `name = '…'` is the same risk: it works only
when the value matches a stored name.

→ In examples, look landmarks up by `name ILIKE '%{term}%'` **inside the containing area**,
ranked by a quality column (e.g. `confidence`), with **no category filter** (Genie copies the
filter and invents the value). Return the resolved landmark's name in the result, so an empty
lookup is visible in the output rather than hidden behind a count of 0 (`references/spatial-sql/example-templates.md` S3).

## 3. Ambiguous landmark names
→ Scope every landmark lookup by its containing area (scalar-subquery prune + JOIN), filter the
category where it is unambiguous, `ORDER BY` the quality column, and if the best candidates are
more than ~1 km apart, ask the user which one.

## 4. The top-ranked point is not inside the building
→ For "inside {landmark}" questions, choose among the candidate points **those that fall inside
a footprint**, then take the largest footprint (`references/spatial-sql/example-templates.md` S5).

## 5. Scope bleed across turns
→ Text block: don't reuse a location filter from earlier turns.

## 6. Vague areas
"Central {city}", "downtown" have no boundary row. → Map them to a real area the user agrees on,
or ask. Never let Genie draw a box.

## 7. lon/lat order
All ST functions take (x = lon, y = lat). A swap fails **silently**: an `h3_longlatash3(lat, lon, …)`
cell lands in the wrong place with no error. A coverage range in the column description catches it.

## 8. Wrapped columns and distance joins
Genie readily writes `ST_SetSRID(col, …)` / `ST_Transform(col, …)` in predicates and
`JOIN … ON ST_DistanceSphere(...) <= N`. → `references/spatial-sql/pruning.md` Rule 1; `references/spatial-sql/distance.md` "Two sets".

## 9. Literal-term traps
A pattern like `category ILIKE '%station%'` also matches fuel, charging and radio stations.
"Hotels" ≠ every lodging type. → Category definitions are a **domain decision**: take them
from the parent's requirements step (Step 1), and use the agreed definition in every example —
don't invent a pattern in the geo examples. Stored value formats matter too: entity
matching on the category columns users name (the parent's surface) prevents wrong values.

## 10. Point-in-polygon counts: edges, several matches, no match
- **Edges:** `ST_Contains` missed points lying exactly on a footprint's outline. → **Default `ST_Intersects`** for membership, in every example;
  `ST_Contains` only for "strictly inside".
- **Several matches:** points inside overlapping footprints are listed once per footprint. →
  `GROUP BY` the point (or `count(DISTINCT id)`) so each appears once.
- **No match:** points in no footprint are hidden by an inner join. → "Which
  are inside…": exclude them but report how many didn't match. "For each…" / "which are not
  in…": keep them as 0 with the two-step join in `references/spatial-sql/joins.md` — never `LEFT JOIN` the large table on
  the right.

## 11. One feature, several geometry types and classes
In an Overture-style water table one named river is many rows: line segments,
bank polygons, and same-named streams or canals elsewhere.
- **Length:** lines only — `ST_GeometryType(geometry) IN ('ST_LineString', 'ST_MultiLineString')`.
  Include the Multi type: `= 'ST_LineString'` alone silently drops multi-part pieces. (Polygons
  return length 0, so they don't inflate a length, but they do inflate counts of "features".)
- **Area:** polygons only (`'ST_Polygon', 'ST_MultiPolygon'`).
- **Distance:** lines (centre line) by default, since they cover the whole feature; polygons
  (water's edge) exist only for wide stretches. Don't take the `min` over both without saying so:
  it measures to the bank in some places and to the centre line in others. State which one the answer uses.
- **Same name, other classes:** filter the class / subtype too (e.g. `class = 'river'`). List the
  values first (`SELECT class, subtype, count(*) … GROUP BY ALL`) and pick the literal with the owner.
- **Segments:** a feature split into many rows must be summed. Check for overlaps on new data:
  the sum of segment lengths should equal the length of their `ST_Union_Agg`.
- Clipping (`ST_Intersection`) can turn a LineString into a MultiLineString: filter the type on
  the **source** rows, not on the clipped result. `ST_Length` measures both.

## 12. Length in an area from whole segments
→ Clip at the border before measuring (`references/spatial-sql/distance.md`,
"Length or area inside an area").

## 13. Measuring in degrees
→ CRS decision rule in the geo text block and every example
(`references/spatial-sql/distance.md`, "Choose the CRS first").

## 14. Asking instead of answering
→ No area named = the whole dataset; no match =
say so and list close names; ask only when several distinct places match (`references/handoff.md`).

## 15. Wrong admin level, then "none"
→ Map the user's level word to the
type column, match the name with `ILIKE` within that level, and re-check the resolution when a scope
that should have data returns 0 rows (`references/handoff.md`). Record the level map and name quirks found by
readiness check 9 in the boundary name column's description.

## 16. "In an area" vs "at my sites"
A per-area average is a different question from a per-site one: the zonal answer weights every part of
the province. → Add an H2 (zonal) example next to the H3 (at-sites) one (`references/spatial-sql/example-templates.md`).

## 17. Noisy categories
→ Readiness check 11: profile the categories
users will ask about; put the caveat in the column description; Genie states the definition it used.
The tightening (name rule, merge entries within ~300 m, an authoritative register) is the user's
decision, not the skill's. If the table has an operating-status column, the agreed definition says
whether closed places count, and **every** example applies it the same way.

## 18. Exact-name area lookups → "0"
The example wins over the text (`references/handoff.md`). → Every area CTE uses level + `ILIKE`, returns the area
name and groups by it, so a miss shows as no row (`references/spatial-sql/example-templates.md`, "Area lookups").

## 19. Nearest without a radius
→ Ship an S4b example
whenever users ask nearest / how-far-to-the-nearest questions (`references/spatial-sql/example-templates.md`).

## 20. An example's filters spread to similar questions
Copying an example's filter to similar questions makes a *narrower* example wrong for the general question. → Agree the default
definitions first (SKILL.md Step 3); examples use the default.
