# Refresh or reset a single flow

Refresh one **flow** of a pipeline without touching the rest, using the `startPipelineUpdate` tool's `refreshFlowSelection` and `resetCheckpointSelection` arguments.

## Flow vs. table

A table can be written by **several flows** (e.g. two append flows feeding the same streaming table). `refreshSelectionByDataset` refreshes a whole **table** (all of its flows); `refreshFlowSelection` refreshes only the named **flow(s)**, leaving the table's other flows alone. Use flow selection only when the user asks to act on a specific flow.

## The two operations

- **Refresh a flow** — run just that flow: `refreshFlowSelection: ["main.default.bookings_live"]`.
- **Reset and refresh a flow** — reset the flow's streaming checkpoint so it reprocesses its source from the beginning, **without clearing the target table's existing data**: `resetCheckpointSelection: ["main.default.bookings_live"]`. The tool refreshes each reset flow automatically, so you do not also need to list it in `refreshFlowSelection`.

Reset is **not** a full refresh: a full refresh drops and rebuilds the whole table (destructive), whereas resetting a flow's checkpoint keeps the table's data intact.

Refreshing a flow is cheap and reversible; resetting one is not. A reset therefore needs its own explicit confirmation from the user, which nothing can grant on their behalf — the same treatment a table full refresh gets.

## Naming flows

Flow names in `refreshFlowSelection` and `resetCheckpointSelection` must be **fully qualified** as `catalog.schema.<name>`. A bare name (e.g. `bookings_live` instead of `main.default.bookings_live`) causes the pipeline update to fail. Never abbreviate, drop the catalog/schema, or invent a name — look it up:

- **A table's default flow** (no explicitly named flow): the flow name is the table's fully-qualified name. Call `readPipelineDatasets` and use the **Metastore name** field (`catalog.schema.table`) — not the "Dataset name", which is unqualified.
- **An explicitly named flow** (`@dp.append_flow(name="…")`, `create_auto_cdc_flow(name="…")` (or the deprecated `flow_name="…"`), or SQL `CREATE FLOW …`): take the flow's name from the pipeline source and qualify it with the **target table's** catalog and schema → `catalog.schema.<flow name>`. Get the catalog/schema from that table's Metastore name via `readPipelineDatasets`.

Examples (pipeline in `main.default`):

- Default flow of streaming table `bookings` → `main.default.bookings`
- Named flow `bookings_live` targeting `bookings` → `main.default.bookings_live`

## Eligibility

Eligible flow types: **append**, **update**, **AutoCDC**, and **AutoCDC from Snapshot** (**MERGE** flows are coming soon). Not eligible: **ONCE**, **REPLACE WHERE**, **REPLACE USING**, and **materialized view** flows — for those, refresh the **table** instead (`refreshSelectionByDataset`). If the user asks to reset an ineligible flow, explain this and offer to refresh the table.

<!-- Keep this list in sync with FLOW_SELECTION_ELIGIBILITY in
     ../../tools/getStartPipelineUpdateTool.ts whenever flow-type eligibility changes. -->

## Rules

- Flow reset/refresh is its own operation. Do **not** combine `refreshFlowSelection` / `resetCheckpointSelection` with a full refresh (`fullRefresh: true`), a rewind, or a table/path selection (`refreshSelectionByDataset` / `refreshSelectionByPath`) — the tool rejects those combinations.
- Fully-qualify every flow name (`catalog.schema.<name>`) — see **Naming flows** above. Do not pass a bare name.
- Only set `resetCheckpointSelection` when the user asked to reset. Never reset a flow to work around a failure the user only asked you to refresh; offer the reset and let them choose, exactly as with a full refresh.
