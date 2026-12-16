# Intelligent Document Processing

Use this handbook for multi-stage Intelligent Document Processing (IDP) work. Start with the user's goal and the assets that already exist. Do not assume the user wants a new pipeline. Before reviewing parsed content, read `databricks-ai-functions` and use its bounded SQL preview; do not open or build a page renderer.

An IDP workflow can discover files, parse documents, split packets into individual documents, classify each document, extract fields, apply business rules, send exceptions to review, and publish results. Use only the stages needed for the user's goal. For a new Job or Full redesign, each selected AI function must run in its own AI function task (`ai_function_task`): Document Parsing (`ai_parse_document`), Classification (`ai_classify`), or AI Function task (`ai_extract`). Use these Lakeflow task names in user-facing plans and diagrams. Never combine `ai_parse_document`, `ai_classify`, or `ai_extract` in one task. For class routing, use a triggered Spark Declarative Pipeline task with AUTO CDC FROM SNAPSHOT to maintain one persistent streaming table per extraction case. Use `intelligent-document-processing/knowledge/lakeflow-integration.md` for dependencies, class routing, and downstream processing.

## Choose the scope

Default to AI Function task (`ai_extract`) output tables as the finished result. Further processing is optional and follows the user's requested output contract; see `intelligent-document-processing/knowledge/lakeflow-integration.md`.

- **Understand:** explain a concept or existing asset.
- **Inspect:** review design, quality, cost, or readiness without changing anything.
- **Troubleshoot:** find the cause of a failed or slow stage.
- **Modify:** make the smallest change that solves the problem.
- **Create:** design a new workflow or replace most of an existing one.
- **Operate:** run, monitor, backfill, or validate an existing workflow.

Do not force an Understand, Inspect, Troubleshoot, or small Modify request through the new-workflow recipe. Inspect existing tasks, schemas, and recent runs; preserve working parts outside the request. Offer modernization separately.

For a Create or Full request, read `intelligent-document-processing/knowledge/document-model.md`, `intelligent-document-processing/knowledge/workflow-design.md`, `intelligent-document-processing/knowledge/quality-and-review.md`, `intelligent-document-processing/knowledge/lakeflow-integration.md`, the Jobs `../SKILL.md` and `../tasks/ai-function.md`, and `intelligent-document-processing/recipes/plan-job.md` before planning or changing anything. Planning and building are two recipes, and the user approving the plan is what separates them: `intelligent-document-processing/recipes/plan-job.md` decides the design and shows it, `intelligent-document-processing/recipes/implement-job.md` builds it. Do not read `intelligent-document-processing/recipes/implement-job.md` or build anything until that approval lands. Complete the recipe checkpoints in order. An existing asset, a successful tool call, or rows that look reasonable do not prove that a checkpoint passed.

## Load the relevant knowledge

Read only the files needed for the request:

| File | Read it when |
| --- | --- |
| `intelligent-document-processing/knowledge/document-model.md` | Deciding which files are inputs or references, what counts as one document, how to split packets, or how to track source identity and changes |
| `intelligent-document-processing/knowledge/workflow-design.md` | Choosing processing stages, document classes, extraction fields, table contracts, or the size of a proposed change |
| `intelligent-document-processing/knowledge/quality-and-review.md` | Defining tests, confidence use, error handling, human review, or readiness claims |
| `intelligent-document-processing/knowledge/lakeflow-integration.md` | Mapping an IDP design to an existing or new Lakeflow Job and Spark Declarative Pipeline |
| `intelligent-document-processing/examples/routing-by-class.md` | Implementing Document Parsing → Classification → routing → parallel AI Function tasks (`ai_extract`) with managed change detection and deletions |
| `intelligent-document-processing/recipes/plan-job.md` | Designing a new Lakeflow IDP Job or a replacement for most of one, up to the plan the user approves; read the relevant knowledge files first |
| `intelligent-document-processing/recipes/implement-job.md` | Only once the user has approved a plan from `intelligent-document-processing/recipes/plan-job.md` and you are building it now. An approved plan is the only thing that opens this file; a design or advice question, however detailed, is not one |
| `intelligent-document-processing/knowledge/workflow-context.md` | Keeping private notes for a new workflow or a change that affects several stages |

Before planning or configuring AI function tasks, read `../SKILL.md` and `../tasks/ai-function.md`. They own Job operations, AI function task configuration, and chaining through task output references, including generated output tables. If the gated task reference is unavailable, remain Design-ready and explain the prerequisite.

## Narrate in the user's words

The user never read this handbook. Say why a step matters before saying you are doing it, in outcomes rather than machinery: no checkpoint names (**Preflight**, **Stage validation**), no internal nouns (the parse, the tile, the asset, compute selection), and no setup work they cannot act on. When a step creates a workspace asset, link it by name and say what they will see.

- Wrong: "Now starting the parse preview and locating a suitable warehouse in parallel."
- Right, with existing context: "Your examples show the parties and payment terms, so I can use those to define the extraction fields."
- Right, when a preview is needed: "Reading a few contracts so the fields match the documents. I’ll show the parsed content here."

## Work from evidence

Label important facts as **user-confirmed**, **observed**, **inferred**, or **unknown**. Prefer what you can inspect over a generic default. Do not assume an existing design is correct simply because it runs.

Use `intelligent-document-processing/knowledge/quality-and-review.md` for validation, readiness, and separating technical failures from business review.

Trust the tool result. If a tool call was rejected, blocked, cancelled, timed out, or failed, assume it made no change. Check the current state before continuing. Do not retry a destructive action another way unless the user approved it.

Keep `intelligent-document-processing/knowledge/workflow-context.md` private. It is a guide for working notes, not a workflow file to show or save for the user.
