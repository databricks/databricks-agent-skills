---
name: databricks-genie-agents-geospatial
parent: databricks-genie-agents
description: >-
  Geospatial add-on for building Databricks Genie Agents (Genie Spaces) over spatial data:
  tables with GEOMETRY / WKT / WKB / lat-lon / H3 columns, admin boundaries, POIs, buildings,
  roads, raster grids, or questions like "near", "within N m", "in this district", "inside this
  building", "per region", "hotspots". Checks the tables are geo-ready (and reports the data
  prep fixes when they are not), chooses ST or H3 per question shape, then designs geo column
  descriptions, example SQL and a short geo instruction block that prune files correctly, and
  hands them to databricks-genie-agents to create or update the Agent. Do NOT use for
  non-spatial Genie Agents, or for benchmarking, diagnosis, optimisation, migration or CI/CD —
  use databricks-genie-agents for those.
compatibility: Requires databricks CLI (>= v1.0.0)
metadata:
  version: "0.3.3"
---

# Databricks Genie Agents — Geospatial

**FIRST**: use the parent `databricks-genie-agents` skill. Its create flow
(`databricks-genie-agents` → `references/create-genie-agent.md`) owns requirements, profiling,
the space payload and the `create-space` / `update-space` calls. This skill only adds the geospatial parts.
If the parent is not available, tell the user and show the command that adds it:
`databricks aitools install` (or the `databricks` plugin from `databricks/databricks-agent-skills`).
If the CLI reports the skill as not found, show the Databricks CLI update first — older CLIs pin
an older skills release. Don't install or upgrade anything until the user agrees.

This skill never runs DDL or writes data.

## Workflow

### Step 1 — Is this skill needed?

Use it only if the Agent is over spatial data **and** users will ask spatial questions.

| Signal | Action |
|---|---|
| A table has a `GEOMETRY` / `GEOGRAPHY` column, WKT/WKB strings, lat/lon or H3 cell columns, and questions involve places, areas, distance or grids | Continue to Step 2 |
| Lat/lon exist but questions are never spatial (e.g. only "sales by country") | Stop — use the parent skill alone |
| No spatial columns | Stop — use the parent skill alone |

### Step 2 — Geo data readiness ⛔ Gate

Load [references/data-prep/readiness.md](references/data-prep/readiness.md) and run its
read-only checks on every candidate table.

- **All checks pass** → continue.
- **Any blocker fails** (geometry stored as STRING/WKB, missing/mixed SRID, a function on the
  geometry column in a plain view, a large table in one file or in files averaging > ~1 GB, a literal
  box that prunes nothing, polygons never cut at ±180°, H3 grids with duplicate rows, mixed resolutions or STRING ids) → load
  [references/data-prep/transformations.md](references/data-prep/transformations.md) and report
  each failure with its fix. Then offer two options:
  - **(a)** With the user's approval, switch to the `databricks-pipelines` skill to build the
    fixed table (a new table or materialized view; never overwrite the source).
  - **(b)** The user (or their data engineer) applies the fixes.

  Either way, re-run Step 2 on the **new** table and use it in the Agent. Continue only when it
  passes, or when the user explicitly accepts the risk. This skill only says what the geo layout
  must be; it never runs the DDL itself.

### Step 3 — Run the parent's create flow

Follow the parent's `references/create-genie-agent.md` **Step 1 — Pin down what you know** to
**Step 2 — Profile the data**. In Step 1 also ask:
- which **reference tables** name places (boundary tables, landmark / POI table) — every named
  place must be resolvable from a table — and whether users will **name landmarks** ("near the
  Duomo"); if a landmark / POI table exists, assume yes;
- how users mean category terms ("restaurants" = one value or a roll-up?) — the geo examples use
  the agreed definition; readiness check 11 shows what the category really contains;
- **which two CRSs to measure in**: a metric CRS for distances and lengths (the national grid
  within one country, e.g. 7794 for Italy; a UTM zone for a region) and an equal-area CRS for areas
  (e.g. 3035 across Europe — areas only, not distances). Propose both and confirm them —
  [distance.md](references/spatial-sql/distance.md), "Choose the CRS first";
- what users mean by admin words ("province", "district", "town") — the level map (readiness check 9);
- **feature definitions** the examples will fix for every answer: which geometry types count for a feature
  that has several ("distance to a river" = centre line, or centre line and bank polygons? [gotchas.md](references/spatial-sql/gotchas.md) #11),
  and whether closed places count when the table has an operating-status column ([gotchas.md](references/spatial-sql/gotchas.md) #17).

At the parent's **Step 3 — Build the space and create** (Agent Surfaces), come back here for Step 4.

### Step 4 — Design the geo surfaces

Load, in this order:
1. [references/spatial-sql/pruning.md](references/spatial-sql/pruning.md) — the two pruning rules.
   Then [distance.md](references/spatial-sql/distance.md) "Choose the CRS first" before writing any example.
2. [references/spatial-sql/joins.md](references/spatial-sql/joins.md) — spatial join vs nested loop; outer joins.
3. [references/spatial-sql/distance.md](references/spatial-sql/distance.md) — units, one anchor vs two sets, distance bands.
4. [references/spatial-sql/h3.md](references/spatial-sql/h3.md) — only if there are H3 grid tables or many-region / hotspot / grid questions; decides ST vs H3.
5. [references/spatial-sql/gotchas.md](references/spatial-sql/gotchas.md) — what Genie gets wrong.
6. [references/spatial-sql/example-templates.md](references/spatial-sql/example-templates.md) — the query shapes to instantiate.

Then:
- Instantiate one example per query shape the user's questions need, on **their** tables and
  **real looked-up places**. Never type coordinates or boxes for a named place. Include S4b (nearest)
  whenever users ask nearest / how-far questions, **S3 (landmark) whenever users name landmarks**,
  and look areas up by level + `ILIKE` ([example-templates.md](references/spatial-sql/example-templates.md), "Area lookups"). A shape users ask
  for with no example gets written from scratch. Typical spaces need 8–12 examples.
- Use places that are **not** in the user's benchmark questions (examples teach shapes, not answers),
  unless the user asks for examples of specific questions.
- **Run every example once** (read-only) and record: rows returned, files read / pruned
  (query history), and join type for set-to-set examples (`EXPLAIN`). Drop or fix any example
  that returns 0 rows, prunes nothing on a large table, or plans a `CartesianProduct`. If the
  file metrics haven't arrived, don't block: confirm with `EXPLAIN` that the scan carries the
  raw-column `ST_Intersects` filter, mark the example "metrics pending", and read them in Step 6.

### Step 5 — Hand off

Load [references/handoff.md](references/handoff.md). Give the geo package to the parent's
**Step 3 — Build the space and create** so it is merged into the `serialized_space`
**unchanged**, and the parent creates / updates the Agent.

### Step 6 — Verify after creation

Ask 2–3 spatial questions that are not examples (via the parent's
`references/query-genie-agent.md`), each in a fresh conversation. For each generated SQL check:
- no literal coordinates for named places;
- the large table's geometry column is raw in `ST_Intersects`, with a scalar-subquery prune;
- `ST_DWithin` (not `ST_DistanceSphere`) as the join condition for two-set distance;
- no `LEFT JOIN` with the large table on the right (`EXPLAIN` shows `BroadcastNestedLoopJoin`);
  inner join first, then join the unmatched rows back ([joins.md](references/spatial-sql/joins.md));
- H3 joins use the grid's resolution and BIGINT ids, by equality;
- a place that doesn't exist gets "not found", not 0 — and no clarifying question;
- a question with no area is answered for the whole dataset, not with "which area?";
- distances, lengths and areas are measured in the agreed metric / equal-area CRS, never on 4326;
- membership joins use `ST_Intersects`; "average X in {area}" over a grid uses the zonal (tessellate)
  shape, not the average at the sites;
- "for each {area} in {region}" lists every area (zeros included) and no neighbours;
- the agreed definitions hold on questions no example covers (a category term is its exact value;
  line-feature distances use the centre line, if that was agreed).

Confirm pruning in query history: files read ≪ total files — including any examples marked
"metrics pending" in Step 4.

## Not covered yet

Geo benchmark sets.
