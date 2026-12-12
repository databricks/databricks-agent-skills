# Evaluate quality against ground truth

Functional checks prove a workflow runs. They do not establish extraction
accuracy. Before scaling up or promoting a workflow, measure its outputs
against ground truth the **user** provides, using the bundled notebook
[`scripts/evaluate_ground_truth.py`](../scripts/evaluate_ground_truth.py).
The user imports it (Workspace → Import → file) and runs it. It runs a
synthetic example by default. The notebook reports metrics and failure lists;
it does not provide managed visual evaluation or automated hill climbing.

## Prepare the two tables

The notebook reads exactly two tables, one scalar value per row:

- labels: `document_id STRING, field STRING, expected STRING`
- predictions: `document_id STRING, field STRING, actual STRING`

Help the user build them:

- Use the workflow's stable document identity from SPEC.md as `document_id`.
  Keys must be non-null and unique per `(document_id, field)`.
- For predictions, select each scalar field from the workflow's output table
  as one row, with the field name and the extracted value cast to STRING. Leave
  out rows for failed extractions so they count as missing predictions.
- Format numbers and dates the same way on both sides (for example ISO dates
  and fixed decimal places). The notebook only trims, collapses whitespace, and
  ignores case. It does not compare arrays or nested objects.
- Leave out label rows for fields nobody labeled. Use `expected = NULL` only
  when the field must be empty.

When preparing scoring tables, check a few document/field pairs against the
labels and raw extraction output for projection, join, or formatting errors
before reporting metrics. Preserve genuine extraction mismatches.

Do not invent labels. Synthetic or unreviewed labels produce numbers that look
like accuracy but are not.

## Optional judge

`ai_decide` can resolve differences in free-text fields the user lists in
`judge_fields`, such as summaries. Keep amounts, dates, and IDs out of that
list. The judge uses `ai_decide` version 2.0. It is off by default and capped
by `judge_max_calls`. Before the user enables it, explain that each judged
field is one billable call and get consent. Fields the judge skips or fails on
stay `pending_judge`.

## Read the results

The notebook evaluates up to `max_labeled_documents` labeled documents, the
first ones by `document_id`, and says when it truncates. Every labeled field in
that sample is in the denominator, including missing predictions and pending
fields. The notebook reports:

- **Exact match rate**: exact matches before any judge call.
- **Confirmed match rate**: exact plus judge matches. Pending fields count as
  not matched.
- **Judge coverage**: judge-eligible fields that were decided.
- Per-field and per-document counts, and every field that did not match.

Predictions without a label are counted but not scored. A document is fully
correct only when every labeled field matches. Iterate with the user: fix the
schema or instructions that the failing rows implicate, rerun the workflow,
and rerun the notebook.
