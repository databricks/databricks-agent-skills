# Keep private workflow context

Use this file to organize private working notes for a new workflow, a Full redesign, or a change that affects several stages. Record only what matters for the current request. Do not fill out every section for a small change.

## Scope

- What outcome did the user request?
- Which assets and stages are in scope?
- Which working parts must remain unchanged?

## Evidence

Keep separate lists for:

- facts confirmed by the user;
- facts observed in documents, code, tables, Jobs, or runs;
- conclusions inferred from that evidence;
- important unknowns.

## Document model

Record the source roles, the definition of one processing unit, evidence for any document boundaries, source-version fields, record keys, and what should happen when a source changes.

## Workflow design

Record the selected processing stages, document classes, extraction fields, input and output row meaning, error behavior, and output tables.

## Quality and review

Record deterministic checks, evaluation metrics, confidence use, failure handling, and human-review rules.

## Lakeflow mapping

Record the relevant existing assets, the proposed Job structure, producer references and dependencies, and the platform guidance loaded for AI function tasks, Jobs, and Spark Declarative Pipelines. Include the routing pipeline's complete per-class snapshots, persistent CDF-enabled streaming tables, source-version keys, and extraction input columns/merge keys. Keep resolved table names from validation separate from the references saved in the Job.

## Decisions and validation

Record resolved decisions, blockers, the sample used for validation, results for each changed stage, end-to-end run evidence, and remaining risks.

Keep these notes internal. Do not show or save them as a Job definition, workflow specification, or user approval artifact.
