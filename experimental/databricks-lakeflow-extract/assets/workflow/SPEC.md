# <Workflow title>

*Replace placeholders with confirmed requirements or observations. Keep open
decisions explicit, and remove sections that do not apply. Keep the current
design here and record its history in AGENTS.md.*

## Use case

<Business result, who consumes the output, and what they use it for.>

## Existing input

<Exact volume directory or fully qualified Delta table and content column.
Document types, processing unit, stable identity, and expected input size.
Unsupported files and the agreed handling: exclusion, upstream conversion,
or separately scoped work. Source access is already configured.>

## Processing design

<Task chain, dependencies, row meaning, and handling of unreadable documents.
Include a diagram showing inputs, processing tasks, and output tables.>

## Extraction schema

<The current AI Extract field map, each field's meaning, and extraction
instructions. Include classification labels only when required.>

## Inputs and outputs

| Role | Location | Contents and identity |
| --- | --- | --- |
| Input | <Existing volume or table> | <Documents, content column, keys> |
| Parsed output | <Resolved table, when parsing is needed> | <Parsed content and source identity> |
| Extracted output | <Resolved table> | <Extracted fields, errors, and source identity> |

## Validation

<Acceptance criteria agreed with the user for the output's consumer: required
fields, types, missing/conflicting-value handling, and business checks.
Sample inputs and observed results. Separate functional verification from
extraction-quality evaluation.>

## Deployment

<Workspace/profile, local folder, published workspace folder, bundle target,
run identity, and Job link. A schedule only when requested.>

## Quality review

<Sample or ground truth locations, fields needing evaluation, evaluation
notebook runs, and outstanding quality questions.>

## Decisions and open questions

| Decision | Reason and source |
| --- | --- |
| <Confirmed choice or unresolved question> | <Who decided, or what still needs an answer> |
