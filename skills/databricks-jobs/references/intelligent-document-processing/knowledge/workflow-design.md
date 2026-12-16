# Design an IDP workflow

## Choose the processing stages

Start with the business result and add only the stages needed to produce it:

| Stage | Use it when |
| --- | --- |
| Discover | The workflow must find files, filter them, or separate business inputs from reference material |
| Parse | Source bytes must become structured document content |
| Split | One file contains more than one document to process separately |
| Classify | Later behavior depends on document type and the type is not already reliable |
| Extract | The workflow needs named fields from document content |
| Transform | Parsed or extracted values need flattening, normalization, joining, or enrichment |
| Validate | The workflow must check completeness, consistency, data quality, or business rules |
| Route | Some results need retry, quarantine, or human review |
| Publish | Other systems or users need governed output tables |

Do not add a stage just because it is common in IDP. A processing stage also does not automatically require its own Job task.

## Define what each stage accepts and returns

For every stage, write down:

- what one input row represents;
- what one output row represents;
- the key that uniquely identifies each output row;
- required and optional columns;
- how the stage records errors and retries;
- which later stages or users depend on the output;
- the expected number of output rows and AI-function calls per input.

Store AI-function results once and reuse them. Call an AI function once for each intended source version and processing unit unless the design explicitly requires a retry or comparison.

## One extract task per extraction case

Each distinct document class, field set, or instruction set gets its own AI Function task
(`ai_function_task.ai_extract`). Keep schemas separate so each case can be evaluated and changed
independently. Each AI function task output table can stand on its own. Combine outputs only when the requested
consumer needs a shared result, retaining source identity and the document class.

Use `lakeflow-integration.md` for class routing, stable incremental inputs, and failed or
unknown classifications.

## Check existing assets before implementation

Open existing assets and inspect target table schemas before reusing them. For each one, decide whether to reuse it, leave it alone and create a separate asset, or replace it when the user approved replacement. Existing rows may belong to another workflow, file version, or test run.

Do not change the intended design just to fit an old, incompatible table. Do not drop data, truncate a table, overwrite it, or remove columns without the user's approval. If the old state is outside the requested work, ask for a new destination or stop and explain the conflict.

## Define classification and extraction clearly

Give each document class a clear name and description based on the business domain. Keep separate classes when they need different fields, rules, or routing. Combine distinctions that do not change downstream behavior.

Use typed extraction fields with descriptions. Use a different field set for each class when the document types differ. Decide how to represent missing values, repeated values, nested data, and conflicting values before other stages depend on them.

Treat SOPs, dictionaries, and examples as evidence. If they conflict with each other or with the documents, resolve the conflict with the user instead of choosing silently.

## Match the work to the size of the change

- **Local:** change one implementation detail or setting without changing an output table contract.
- **Adjacent:** change one stage's input or output and its immediate dependency.
- **Cross-stage:** change document boundaries, keys, classes, fields, routing, or Job structure across several stages.
- **Full:** create a new workflow or replace most of an existing one.

When a change alters row meaning, keys, fields, or routing, also validate the stages that consume that output. Do not require unrelated new-workflow decisions for a Local or Adjacent change.
