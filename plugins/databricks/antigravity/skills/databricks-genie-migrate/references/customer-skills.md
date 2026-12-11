# User-provided conversion skills

Use user-provided conversion skills to provide your mappings, conventions, and
corrections to Genie Migrate. Create workspace skill folders and select the
ones that apply to the files you want to convert.

## Prepare a focused skill

Use a folder directly inside an allowed root, normally
`/Workspace/Users/<user>/.assistant/skills/<skill-name>/`. The workspace-wide root
`/Workspace/.assistant/skills/` and configured extra roots can also be allowed.
Prefer the user's own root unless they requested shared instructions.

Each folder must contain `SKILL.md`. Keep its frontmatter `name` equal to the
folder name.

## Choose a short name and title

Name each skill after the user's decision or intended behavior so its
purpose is clear in a skill selection list. Use a short, readable title as the
first Markdown heading in `SKILL.md`, with a matching descriptive kebab-case
folder/frontmatter name. The following names are examples for specific decisions;
use the actual name of the skill you create:

| User decision | Folder and `name` | Title |
|---|---|---|
| Normalize timestamps to UTC | `use-utc-timestamps` | Use UTC timestamps |
| Retain source object names | `preserve-object-names` | Preserve source object names |
| Apply agreed catalog/schema mappings | `apply-catalog-mappings` | Apply catalog and schema mappings |

Keep the title concise and put detailed applicability in the description and
body. Avoid generic names such as `fixes`, `feedback-v2`, or `user-rules`, and
titles dominated by project IDs, run IDs, or timestamps. Keep an existing name
when revising the same decision; add a brief revision suffix only when a separate
folder is needed to keep an earlier revision stable for an active run.

## Write a clear description and actionable instructions

Write a precise `description` so the skill applies to the right files and
constructs. State:

- What the skill covers, such as catalog mappings, naming conventions, or a
  user-provided correction.
- When to apply it, including the relevant source/target dialects, SQL constructs,
  file types, or object names.
- Which files or migration scope it concerns, and any exclusions that matter.

Avoid vague descriptions such as "SQL fixes" or "user rules." Keep each
skill focused on one topic. For example:

```markdown
---
name: apply-catalog-mappings
description: "User catalog and schema mappings for T-SQL to Databricks SQL. Apply to object references in this migration's DDL, views, and stored procedures."
---

# Apply catalog and schema mappings

Apply the source-to-target mappings supplied by the user below.
Preserve object names except where an explicit mapping says otherwise.

| Source catalog/schema | Target catalog/schema |
|---|---|
| <user-source> | <user-target> |
```

`apply-catalog-mappings` is an example skill name. Choose the actual folder and
matching frontmatter name for your instructions, and replace the example body
with the user's actual mappings before upload.

For supplied validation findings, state applicability, the observed behavior,
the requested behavior, and any user-provided example/evidence that helps
the converter act. Keep a file-specific correction scoped to those files or
constructs. Do not infer user semantics or add unrelated SQL rules.

Put essential instructions in `SKILL.md`. State the desired behavior directly and
include relevant user examples. Keep supporting files inside the same skill
folder and link to them from `SKILL.md`. Include the context needed to follow the
instructions without relying on the user's local chat history.

## Publish and validate the selection

Before publishing a new or revised skill based on feedback, show the drafted
content (including any supporting files) and the exact workspace folder. Say
whether the folder is in the user's own root or a shared root. Ask before
uploading unless the user has already approved that content and destination.
If a draft containing conversation content needs to be saved locally, also name
its exact local path and ask before writing it there. If approval is declined,
leave the draft unpersisted and continue any independent work.

Upload the approved folder using the Workspace CLI commands in
[Files and results](files-and-results.md#prepare-and-upload-sources). Read
`SKILL.md` back to verify content before submitting conversion. Select the
folder, not the `SKILL.md` file:

```json
{
  "skill_selection": {
    "mode": "EXPLICIT",
    "paths": [
      "/Workspace/Users/<user>/.assistant/skills/<baseline-skill-name>",
      "/Workspace/Users/<user>/.assistant/skills/<feedback-skill-name>"
    ]
  }
}
```

Replace each skill-name placeholder with an actual uploaded skill folder.

Follow these requirements:

- Select at most 10 skill folders. Keep the path selection within the API's
  1,000-byte size limit; use shorter paths or fewer skills if the limit is exceeded.
- Every folder must be directly inside an allowed root, readable, and contain
  a readable `SKILL.md`.
- Names must be unique across selected folders. Names beginning with
  `migration-code-conversion` or `migration-chunking` are reserved.
- Use absolute `/Workspace/...` folder paths without `.` or `..` segments.

## Explicit selection versus discovery

| Request | Behavior |
|---|---|
| Omit `skill_selection`, or use `{"mode":"AUTO"}` | Discover custom skills automatically. Leave `paths` unset or empty. |
| `{"mode":"EXPLICIT","paths":["/Workspace/…"]}` | Make only the listed custom skills available to this run. |
| `{"mode":"EXPLICIT"}` | Run with no custom skills. An empty `paths` list has the same effect. |

Include both baseline instructions and new feedback skills when both should
apply. Send the full intended selection on every new run and batch.

## Track revisions and available evidence

Check `metadata.skill_selection` on the operation and `response.run.skill_selection`
on successful completion to confirm the effective mode and selected folders.
For a specific converted file, check `applied_skills[].path` in its file details
when present. These are custom skill files read for that file; a resumed
conversion may include reads from earlier attempts. The run selection alone
does not show which files read a skill, and an absent list is not proof that
a skill was ignored.

Keep selected folders available and their contents unchanged until their runs
finish. Each file can read the skill when its conversion starts, so an edit
during an active run can give different files different instructions. The
operation records the selection mode and paths, but it does not pin the
selected folders' contents or record a content version. Record content hashes
for the skill and its supporting files with each iteration. If saving a copy
that contains conversation content, ask first and name the exact local path.

Review any skill-related messages in the file's `changes` or `todos`. If a skill
problem is reported, correct the folder or its contents and rerun the affected
files. These messages may not be available in every workspace. Use the user's
validation findings and acceptance criteria to determine whether the requested
correction worked.

## Refine without accumulating conflicts

When feedback refines the same topic, recommend publishing the revision in a
separate versioned folder, such as `bq-house-rules-v2`, and let the user decide.
Explain that this keeps earlier instructions available to reproduce previous
runs, avoids overwriting the original, and lets the next run select the exact
revision. If the user prefers to edit in place, wait for all runs using the
folder to finish and save the previous contents before editing.

Create a separate focused skill when feedback has a distinct applicability.
When earlier and revised folders coexist, explicitly select the intended
revision and any other applicable skills on the next run, leaving superseded
folders out so both revisions cannot apply. Resolve remaining conflicting
instructions using the user's intent.
To stop using a skill in a particular run, omit it from that run's explicit
selection. To stop using all custom skills, keep `EXPLICIT` and omit `paths`.
Keep shared folders available to other users who still need them.
