# Plan a new Lakeflow IDP Job

Use this recipe only for a new workflow or Full redesign. For an existing workflow, keep the parts that work and make the smallest required change. Complete these checkpoints in order.

This recipe produces a plan, not assets. Use read-only inspection, with a sample parsing preview only when document context is unavailable as described below. Do not create, edit, or run a SQL file, a pipeline, or a Job here. Implementation lives in `implement-job.md`, which you read only after the user approves the plan.

When a planning tool is available, add these six steps before changing anything: **Preflight**, **Plan approval**, **Stage validation**, **Job readback**, **End-to-end run**, and **Replay and quality**. Work on one step at a time. An existing asset does not prove that a step passed.

## Preflight

0. Start with available document context: user descriptions and excerpts, reference material, existing parsed results, or volume content search when that tool is available. Follow `../knowledge/document-model.md` to decide whether a sample parsing preview is needed. A Document Parsing task in the planned Job does not require a planning preview.
1. Read `../knowledge/document-model.md`, `../knowledge/workflow-design.md`, `../knowledge/quality-and-review.md`, `../knowledge/lakeflow-integration.md`, and the platform guidance they reference.
2. If no usable document context is available, parse the smallest useful sample using supported source inputs and reuse those SQL results. Tell the user why you need to read the documents and show the returned content. Do not name the tool, the asset type, or this checkpoint.
3. Before building, decide:
   - what one input row and one output row represent;
   - how to identify the file version and the business record;
   - which fields and errors to keep;
   - how many AI calls to expect;
   - what to do when a file changes;
   - which sample to use for validation.
4. Settle the output destination before step 6, because inspecting the target tables depends on it. A destination the user already named, whether a full `catalog.schema.table` or just a catalog and schema, is the answer; asking again for what they just gave you wastes a turn. Stop and ask for the catalog and schema to write the output into, in a single question, whenever they have not named one. Offer the destinations you can see as the options. Being told to build the Job is not an answer to this and not permission to choose for the user, so never settle the destination from the input path, a sample, an existing table, a catalog the user happens to own, or a workspace default. Only what the user actually stated counts as named. If the schedule is unclear, confirm the exact time and timezone in the same call.
5. Confirm AI function tasks are available through the Jobs task reference. When class routing or additional downstream processing is needed, use the pipeline references; they own compute setup. Plan routing as a triggered pipeline using AUTO CDC FROM SNAPSHOT over each class's complete current membership, with stable output tables, CDF, and explicit extraction keys. Databricks handles content updates and class changes without custom MERGE logic; snapshot reads may still scan all inputs. AI function tasks manage their own compute.
6. Open existing workspace assets and inspect every target table schema that already exists. New AI function tasks can generate output table names; plan their connections with task output references rather than guessing names or requiring tables before the first run. Check input file versions and recent runs before reusing existing assets.
7. Do not drop data, truncate or overwrite tables, or remove columns unless the user approved it. If a tool call was rejected, blocked, cancelled, timed out, or failed, assume it made no change and check the current state.

## Plan approval

Show the plan to the user and stop. Building starts only after they answer.

Open with a diagram. **Indent every line by exactly 4 spaces, blank lines included**, and give each task its own box. Label AI function tasks with their Lakeflow names: **Document Parsing**, **Classification**, and **AI Function task (`ai_extract`)**. When there are multiple extraction tasks, add the document class to each AI Function task (`ai_extract`) label and show **Route by type — Spark Declarative Pipeline** between classification and extraction. End at the AI Function task (`ai_extract`) output tables by default. Show further processing only when the requested output requires it, following `../knowledge/lakeflow-integration.md`. Never print it by running code, just write the lines.

Then add only what the diagram cannot show, in their words. Do not restate the stages, their AI functions, or the tables; they are already in the diagram.

- what one document is here, and how a file that holds several of them is split;
- which fields you will pull for each class, named as the documents name them;
- how a row stays traceable back to the file it came from: the source path, which version of it, and which stage produced or failed on it;
- how failed documents remain visible in the AI function task results for inspection and retry; include a person's review and what they see only when the user requires business review, keeping a failure worth retrying apart from one that needs a person's judgement;

- when it runs, and on which compute;
- which sample the first run will be checked against, and what that check can and cannot show.

Report the state as **Design-ready** as defined in `../knowledge/quality-and-review.md`. Say plainly that nothing is built yet.

Then ask whether to build it, in a single question, alongside any decision from step 3 you had to guess at. Offer the alternative you considered for anything you decided on their behalf, so changing it costs them one click rather than a paragraph.

Only after they approve, read `implement-job.md` and continue from **Stage validation**. A question about the plan, a comment on one part of it, approval of a single field or table, or an earlier "build the Job" instruction is not approval of the plan. If they change something, change the plan, show the part that changed, and confirm that before continuing. Approval covers the plan you showed; a later change to the design needs its own.

Use `../knowledge/workflow-context.md` for private working notes while you plan. Do not show or save those notes as a workflow definition, and do not require a separate approval artifact when the normal Job change review is available.
