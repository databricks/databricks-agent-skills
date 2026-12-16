# Validate quality and route exceptions

## Use the right evidence

Different checks answer different questions:

- **Deterministic checks** test schemas, required fields, totals, dates, relationships, and business rules.
- **Evaluation metrics** compare results with labeled examples to measure classification, extraction, and end-to-end quality.
- **Model confidence and rationales** can help with routing or debugging when the function returns them. They do not prove that a result is correct.

Say exactly what was tested:

- **Structure:** The code ran and produced the expected columns, types, and row counts. This does not show that the extracted values are correct.
- **Accuracy:** Compare every requested field and repeated item in the sample with labeled expected values. Without labels, say that accuracy was not measured.
- **Idempotency:** Run the complete workflow again without changing it. Check that it creates no unexpected rows, updates, conflicts, or repeated AI-function calls. Finding no duplicates after the first run is not enough.
- **Incremental routing:** On a controlled sample, add a document, revise its content, change its class, and delete it. Include a class becoming empty. Verify that matching content reaches the new route, superseded rows leave the old extraction input and its AI Function task (`ai_extract`) output, unmatched versions remain recoverable, and unchanged documents cause no repeated extraction calls. Check pipeline updates, route CDF, and AI calls; a dry run alone does not prove this. For snapshot CDC, distinguish reading a complete snapshot from invoking AI on every row, and ensure upstream failures never become empty snapshots.

Choose confidence thresholds from evaluation results and business risk. Do not invent one threshold for every workflow.

## Keep failures visible

Keep parsing, classification, extraction, transformation, and validation failures separate. Do not drop a row because one stage failed. Preserve the source and processing-unit identity so the failure can be investigated or retried.

Keep results and errors in the AI function task output tables by default, and query their envelopes directly for validation and retries. Keeping failures visible does not require a review queue, table, view, or routing task. Add business review only when the user requires it; otherwise, any review suggestion is an optional follow-up outside the required Job DAG.

Define what should happen for each relevant case:

- unreadable or unsupported input;
- uncertain classification;
- missing or invalid extracted fields;
- conflicting values across related documents;
- a failed business rule;
- a temporary service or infrastructure failure.

When the user requires human review, each review record should say why review is needed, identify the document, and include the evidence needed to make a decision. Keep temporary technical failures out of the business-review queue unless the user wants them combined, and, for those workflows, say where each of the two goes whenever you describe a workflow or a change to one. A single error table that mixes a timeout with a document a person must judge leaves nobody able to act on either.

## Validate the smallest useful sample first

Start with a small sample that covers the relevant file formats, document classes, packet boundaries, and known edge cases. Fix the earliest failing stage before running later stages.

Use the compute required by the AI-function and platform references. Once the code runs, always prefer probing the target tables together over a query per table, combining as much as one result can carry, for:

- what each output row represents;
- output columns and types;
- source information;
- failed rows;
- the number of rows and AI-function calls produced per input.

For a Cross-stage or Full change, include the affected downstream tables and any review-routing path required by the workflow. Judge from the checks themselves how few queries they really need, send whatever remains in one turn rather than waiting for each result, and never re-read a table you already read here.

Record the asset version and run or query ID, and check that the output points to the file versions used by that run. A no-op run or rows left by an older run do not validate changed code.

When inspecting AI function task output tables outside the Job, use concrete names from resolved task metadata. Keep task output references in the Job; do not query their literal tokens, guess generated names, or use `output_table_name: placeholder` as a real destination.

Use status terms precisely:

- **Design-ready:** the required business and data decisions are resolved, but implementation or platform validation remains.
- **Job-updated — not validated:** the Job change exists, but the required run has not passed.
- **Stage-validated:** the changed stage and its output contract passed the relevant checks.
- **Runnable:** the required end-to-end run succeeded, and its outputs, failures, and any required review routing were inspected.

Generated SQL, a successful asset creation, or a submitted run does not prove that a workflow is Runnable.
