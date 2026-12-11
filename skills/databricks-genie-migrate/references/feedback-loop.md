# User-driven feedback loop

## Enter at the user's current step

Accept an existing project, conversion operation, output set, user skill, or
set of findings. Reuse the user's validation tools and report format when
they want those tools invoked. If their systems provide findings asynchronously,
return workspace output locations and identifiers needed for the next iteration,
with actual artifacts when requested.

The user supplies result gaps and desired semantics. Do not impose a test
framework, diagnostic taxonomy, mandatory report schema, or built-in catalogue
of conversion defects. If a finding does not specify the desired behavior well
enough to write an instruction, ask for that missing meaning while continuing
independent files.

## Destination edits and conversion metadata

Handle corrections through user skills and reconversion. Do not directly
edit workspace destination files or downloaded output copies unless the user
specifically directs you to edit them. A general request to fix a conversion or
resolve action items follows the user-skill feedback workflow.

When direct edits are requested, explain their effect: editing destination
content in place does not change the file's final conversion status or update
its conversion metadata, including `changes`, `todos`, `blockers`, and `notes`.
Edits to a downloaded copy also leave the workspace destination unchanged.
Reconversions receive no recorded conversion feedback about these manual/local
changes and may overwrite them. Do not rely on a later conversion knowing about
or preserving those edits.

Carry out explicitly requested direct edits within their scope and record them
separately from service-reported outcomes. Do not report a conversion status
change or resolved metadata items merely because destination content was edited.
For corrections the user wants applied in a later conversion, express them
as selected user skills before reconverting the affected files.

## Express findings as user skills

1. Associate supplied findings with the relevant source/output files and the
   iteration that produced them. Reconcile stale feedback with newer outputs.
2. Preserve the user's intended correction and applicability. Group related
   instructions into focused user skills, with short names and titles that
   describe the user's decisions. Follow
   [Conversion skills](customer-skills.md#choose-a-short-name-and-title).
   File-specific findings can be expressed in a skill whose description and body
   name the affected scope.
3. When revising an existing skill, explain the benefits of a versioned folder
   and follow the user's choice; see
   [Refine without accumulating conflicts](customer-skills.md#refine-without-accumulating-conflicts).
   Show the draft and exact workspace folder and obtain any missing approval
   before uploading; see [Publish and validate the selection](customer-skills.md#publish-and-validate-the-selection).
   Verify uploaded content and record the revision. The remote converter must
   be able to read the uploaded instructions to apply the feedback.
4. Use `skill_selection` in `EXPLICIT` mode with the complete set of still-applicable
   baseline and revised feedback skill folders in `paths`. Resolve contradictions
   and leave superseded folders out of the selection.

Selected user skills are the feedback channel for this workflow.

## Select the next conversion scope

Use explicit file names from the user's affected scope. If they ask to apply
the correction across all relevant files, determine that scope from their rule
and inventory; do not silently reconvert unrelated completed work. Consider
dependent files when the user's finding concerns shared interfaces, using
their supplied dependency information.

Group batches by project and intended skill set. Apply one complete selection
to each run. Check that accepted/reviewed files are intentionally reopened.
Choose continuation versus `start_over` using
[Conversion operations](conversion-operations.md). Changed skills alone do not
require a rebuild; preserve previous outputs before a requested clean rerun.

When the requested scope is large, a user-authorized representative batch
can establish that the intended instructions and output retrieval work before
processing the rest. Do not introduce an extra approval gate when the user
already asked to process all files and the workflow is established.

## Deliver results back to the user

Save the operation, selected skill revisions, output mappings, and per-file
conversion outcomes. Return actual artifacts or their usable locations to the
user's process. After the requested conversion scope finishes, invite the
user to choose optional local downloads and their folder layout using
[Files and results](files-and-results.md#offer-optional-local-downloads), unless
already decided. Also invite inspection or validation of workspace or downloaded
results and review of outstanding action items.
Offer to express their desired fixes or action-item resolutions as user
skills and reconvert the affected files. Ask how they want an action item resolved
when their preference is unclear.

Invoke their provided validation command/tool if already requested and available;
otherwise offer that next step and wait for their direction or supplied findings.
Do not ask again for work they have already authorized. Do not invent a pass
result: a service conversion success is not a substitute for the user's checks.

Use the next supplied findings to refine skills and select the next subset.
Keep resolved findings closed unless the user's later evidence reopens
them. User acceptance or requested checks determine whether the result is
valid; a skill-selection record only establishes what was available to the run.

## Stop and hand off

Continue within the user's iteration/time/cost constraints. Stop when their
acceptance criteria are satisfied, their requested number of iterations is done,
progress stops on the same finding, the remaining work needs missing user
meaning, or a required service capability is unavailable. Do not repeat an
unchanged conversion indefinitely.

Report the last completed step and next required action. Retain source mappings,
the submitted selection and skill revisions, operation names, and outputs in a
local checkpoint. Ask before saving unresolved findings or conversational
acceptance notes, and name the exact checkpoint file. If declined, retain only
the operational record. Do not present a paused user-validation handoff as a
completed migration. See [Large migrations](large-migrations.md#checkpoint-actual-execution)
for durable batch records.
