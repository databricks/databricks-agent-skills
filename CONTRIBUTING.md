# Contributing

We welcome feedback and change proposals from the community. This repository is
published from an internal Databricks source of truth. Pull request creation is
restricted to repository collaborators, and pull requests are used only to
publish changes from that internal source.

If you are not a Databricks maintainer, propose a change by
[opening an issue][change-proposal]. Please describe:

- The problem or opportunity.
- The behavior or content you would like changed.
- The affected skill or area, if known.
- Any examples or context that will help us evaluate the proposal.

A Databricks maintainer will review the request. If it is accepted, a maintainer
will implement the change in the internal source of truth and publish it to this
repository.

[change-proposal]: /databricks/databricks-agent-skills/issues/new/choose

The remaining guidance is for Databricks maintainers working in the internal
source of truth.

## Skill anatomy

Every skill — stable (`skills/<name>/`) or experimental (`experimental/<name>/`) — ships the same set of files:

```
<name>/
├── SKILL.md                         # required: skill prose + frontmatter
├── references/*.md                  # optional: supporting reference content
├── agents/openai.yaml               # required: Codex marketplace metadata
└── assets/
    ├── databricks.svg               # required: icon (Codex marketplace)
    └── databricks.png               # required: icon (Codex marketplace)
```

**`SKILL.md`** is what every coding agent reads. Frontmatter carries `name`, `description`, and optional `metadata.version` + `parent`. A skill that covers Databricks CLI command groups may also set `metadata.cli_command_groups` to a quoted string of comma-separated command paths, such as `cli_command_groups: "bundle"` or `cli_command_groups: "clusters, warehouses"`. The manifest copies it to the skill's `commands` list, which lets the CLI point agents from a command's help to the skill. A command uses the skills of its longest listed path, so `genie ask` can name a different skill than `genie`. List only paths that the skill runs as `databricks <path>`, and avoid sub-paths that end in a generic verb such as `create`: `databricks skills search` weights every word of a path above the description. Map each path from one skill only: the first-use hint names a skill only when one skill lists the path, so give the narrower skill a sub-path instead of sharing one. Omit the field for a skill that covers no command group; `validate` rejects a value that is not a quoted string of unique lowercase command paths, and a path that two skills list.

A skill that a project's files point to may also set `metadata.project_files` to a quoted string of comma-separated glob patterns, such as `project_files: "databricks.yml, resources/*.yml"`. The patterns are relative to the project root and use Go's `path.Match` syntax. The CLI will rank skills by the files in the agent's working folder with these patterns, and the manifest copies them to the skill's `project_files` list. Until a CLI release reads the field, it has no effect. Each pattern must follow these rules:

- It reaches at most two path levels, the depth the CLI will scan, so `*/app.yaml` is valid and `a/b/c.yml` is not.
- No level is empty, `.` or `..`, and no level starts or ends with a space.
- The file name (the last level) has a letter or digit outside `[...]`, because a name without one, such as `*.*`, `*_*` or `[^.]*`, matches nearly every file there.
- A pattern has no backslash, comma, quote mark or absolute path.
- `**` is refused, because `path.Match` reads it as one `*`.
- A character class is `[...]` or `[^...]`, and its range runs from the lower character to the higher one. A class that starts with `[!` and holds more than `!` is refused, because `path.Match` has no `!` negation.

Omit the field for a skill with no project files. `validate` rejects a value that is not a quoted, non-empty list of unique patterns that follow these rules.

Keep each `description` short: it is the only text an agent reads to decide whether to load the skill. Codex-based agents list every skill's description in a budget of 2% of the model's context window, 5,440 tokens for a 272k-token window. Over that budget, the agent cuts every long description to an equal share of the budget, and the routing advice at the end ("Not for X, use Y") is lost. `validate` prints the catalog's cost, and warns when the stable skills' descriptions together go over that budget, less the agent's own rows. The warning names the descriptions that the agent would cut. It does not fail the check, because the budget is a limit of those agents, not of this repo. All stable skills share this budget. Put the most important words first, and move detail into the skill body.

**Referencing other files**: agents load skill files by path, so write a real path, never a bare file name. Markdown links resolve relative to the file they are in (`[x](references/x.md)` from `SKILL.md`, `[y](y.md)` between references). Backticked mentions of the skill's own files use the path from the skill root (`` `references/x.md` ``). `validate` rejects references that resolve to no file.

**File size**: keep every text file of a skill, `SKILL.md` and each reference, to 40,000 characters or fewer. No file is exempt. An agent that loads a skill file through a tool gets the whole file back as one tool result, and agents cap the size of a tool result: Claude Code, for example, saves a tool result over 50,000 characters to a file instead of returning it, so the model does not read the content directly. When a file outgrows the limit, move a section into a reference file of its own and link to it from where the section was.

**`agents/openai.yaml`** is Codex CLI's plugin-marketplace metadata format: `display_name`, `short_description`, `icon_small`, `icon_large`, `brand_color`, `default_prompt`. It controls how the skill renders in Codex's in-app marketplace. Other agents ignore this file. The repo ships it for every skill so the manifest is a single feed for all agents.

**`assets/databricks.{svg,png}`** are the icons referenced by `agents/openai.yaml`'s `icon_small` / `icon_large`. Identical across all skills (the Databricks logo); `scripts/skills.py` copies them in from the repo-root `/assets/`.

### Adding or updating a skill

`scripts/skills.py generate` (and `sync`) auto-synthesise both `agents/openai.yaml` and the icons for any skill that's missing them. Hand-authored `agents/openai.yaml` is preserved as-is, so you can curate the display name / short description / default prompt before running `generate` — the synthesiser only writes when the file is absent.

If the synthesised display name comes out wrong (e.g. acronyms or product names that get mis-cased by hyphen-titlecasing), add an entry to `DISPLAY_NAME_OVERRIDES` in `scripts/skills.py` rather than hand-authoring the whole `openai.yaml`.

**Workflow for a new skill**:

```bash
# 1. Create the skill directory + SKILL.md (and references/ if needed).
mkdir -p skills/databricks-foo/references
$EDITOR skills/databricks-foo/SKILL.md      # write SKILL.md with frontmatter

# 2. For stable skills only: add the skill to plugin.meta.json "skills"
#    with a "keyword" (this is its Claude/Codex plugin marketplace keyword).

# 3. Generate Codex metadata + icons + manifest in one shot.
python3 scripts/skills.py generate

# 4. Confirm validate passes (this is what CI runs).
python3 scripts/skills.py validate

# 5. Databricks maintainers: record the new skill in the version lock of the
#    internal source of truth. The lock test names the command.
```

`generate` is idempotent — re-running it never overwrites your `SKILL.md`, `references/`, or hand-edited `agents/openai.yaml`; it only fills in what's missing.

**Updating an existing skill**: in the same change, raise `metadata.version` in the `SKILL.md` of every skill whose published files you change (a patch bump is enough). `metadata.version` is optional for a new skill, but a skill without it publishes as `0.0.1`, and `databricks aitools update` skips a skill whose version did not change. In the internal source of truth, a test fails a change that misses a bump, and its error message names the command that updates the version lock. For the details and the exceptions, see "Review guideline: a change to many skills bumps each one" in [AGENTS.md](./AGENTS.md).

### CI

`.github/workflows/validate-manifest.yml` runs `python3 scripts/skills.py validate` on every PR that touches the skills, the generator, `metaplugin/plugin.meta.json`, any plugin manifest dir (`.claude-plugin/**`, `.github/plugin/**`, `.cursor-plugin/**`, `.agents/**`), the `plugins/**` bundle, `hooks/**`, the command dirs, `rules/**`, `LICENSE`, or `NOTICE`. Validation enforces:

- Every skill has `agents/openai.yaml`.
- Every skill ships `assets/databricks.svg` + `assets/databricks.png` byte-identical to the repo-root source.
- Any committed `manifest.json` points only at skill directories and files that
  exist in the repo, so CLI installs from `main` cannot 404 on stale entries.
- `manifest.json` matches what `scripts/skills.py generate` would produce (stable skills' `repo_dir` stays `skills`; the CLI files-channel fetches the root `skills/`).
- Every stable skill has a `plugin.meta.json` "skills" entry (and vice versa).
- Every target's `plugin.json` + each root `marketplace.json` catalog is byte-identical to what the generator produces from `plugin.meta.json` (no drift across the five targets).
- The whole `plugins/databricks/` per-provider bundle matches a fresh build of the source — no missing, stale, hand-edited, or extra file.
- Every catalog source is scoped to its provider subfolder `plugins/databricks/<provider>` (never a whole-repo `"./"`).

Validation also warns, without a failure, when the stable skills' descriptions go over the skill list budget of Codex-based agents (see Skill anatomy).

If validation fails the error tells you which file is missing or stale; the fix is always `python3 scripts/skills.py generate` and committing the result.

## Plugin metadata (`metaplugin/plugin.meta.json`)

The repo ships one logical plugin to five targets (Claude Code, Codex, Copilot,
Cursor, Antigravity). The first four have marketplace catalogs; Antigravity
generates a native directory for local testing. All cross-target plugin
metadata, name, description, author, license, keywords, per-target
display names, the scoped-source config (`marketplace.source`), and
hook/command/rule wiring, lives once in **`metaplugin/plugin.meta.json`**.
`scripts/skills.py generate` renders it into a **per-provider** bundle under
`plugins/databricks/<provider>/` and the four root catalogs, each pointing a
scoped source at *its own* provider subfolder (`ref: main`):

- per-provider bundles (each self-contained, only what that provider uses):
  - `plugins/databricks/claude/`   — `.claude-plugin/plugin.json` + `skills/` + `commands/` + `hooks/`
  - `plugins/databricks/codex/`    — `.codex-plugin/plugin.json` + `skills/` + `hooks/` + `assets/`
  - `plugins/databricks/copilot/`  — `.github/plugin/plugin.json` + `skills/` + `hooks/`
  - `plugins/databricks/cursor/`   — `.cursor-plugin/plugin.json` + `skills/` + `commands/` + `rules/` + `hooks/`
  - `plugins/databricks/antigravity/` — root `plugin.json` + `skills/` + native `rules/` + `assets/`
- Every provider bundle also includes the root `LICENSE` and `NOTICE`.
- root catalogs: `.claude-plugin/marketplace.json`, `.github/plugin/marketplace.json`,
  `.agents/plugins/marketplace.json`, `.cursor-plugin/marketplace.json`

**Edit `metaplugin/plugin.meta.json`, then run `python3 scripts/skills.py generate`.** Never
hand-edit the generated files; CI re-renders them in memory and fails on any byte
drift. (The generated JSON carries no "do-not-edit" comment key because the
plugin loaders / the Claude marketplace `$schema` reject unknown keys; their
generated status is documented here and enforced by the drift check.)

The generator lives in `scripts/skillsgen/` (a package split by concern);
`scripts/skills.py` is a thin façade that re-exports its API and is the CLI entry
point. To change or add a *hook* specifically, see `hooks/README.md`
("Changing or adding a hook") — the hook scripts are shared and hand-written,
the per-target wiring JSON is generated.

The plugin keyword list is composed as `keywords_lead + [each skill's keyword] +
keywords_tail`, in the insertion order of the `skills` map. The plugin `name` is
`databricks` for every target and is load-bearing (it keys Cursor/Claude
installs); the generator never emits a different value.

The product-skill table in `plugin.meta.json`'s `routing` block is rendered into
the prompt router's data (`hooks/_routing_data.json`, which
`hooks/databricks-router.py` loads), the Cursor rule
(`rules/databricks-routing.mdc`), and the Antigravity rule
(`plugins/databricks/antigravity/rules/databricks-routing.md`), so the routing
tables cannot drift. The Antigravity rule is rendered directly into its bundle;
the root `rules/` directory remains specific to Cursor.
Add a product skill and CI fails until it has a `routing.table` row.
Regenerate the same way: edit `metaplugin/plugin.meta.json`, run `scripts/skills.py generate`.

The four hook-wiring files (`hooks/hooks.json`, `codex-hooks.json`,
`copilot-hooks.json`, `cursor-hooks.json`) are generated from the `hooks` block
+ each target's `hooks_render` (the same three logical hooks rendered into each
runtime's dialect). Edit `metaplugin/plugin.meta.json` and regenerate; only the wiring JSON
is generated, the hook `*.py` scripts are hand-written.

## Plugin components (hooks + commands)

The Claude Code plugin ships more than skills:

- `hooks/`: `hooks.json` wires a UserPromptSubmit prompt router
  (`databricks-router.py`) that steers Databricks-related prompts into the
  skills, a SessionStart context primer (`databricks-context.py`), and a
  PostToolUse auth-failure hinter (`databricks-auth-helper.py`). All
  stdlib-only and fail-open. See [`hooks/README.md`](./hooks/README.md). Each
  hook's behavior is pinned by its matching `tests/*_test.py` file; run the
  suite with `python3 -m unittest discover -s tests -p '*_test.py'`.
  **`hooks/hooks.json` is auto-loaded by Claude Code, so do NOT add a `"hooks"`
  key to `.claude-plugin/plugin.json`, or the plugin fails to load with a
  "Duplicate hooks file" error.**
- `commands/`: one **templated** `*.md` per slash command — the single source
  for both the Claude/Codex form (`/databricks:<name>`) and the Cursor form
  (`/databricks-<name>`). The two differ in frontmatter, `$1`-vs-prose argument
  phrasing, and `:`-vs-`-` namespacing, so the source uses an inline
  `{{ claude-or-codex text | cursor text }}` alternation. `generate` renders each
  provider's command file into its bundle folder (`plugins/databricks/claude/commands/<name>.md`,
  `plugins/databricks/cursor/commands/databricks-<name>.md`). Codex and Copilot
  ship no commands. Edit the template, not the rendered output.

`scripts/skills.py validate` (run in CI) checks that `hooks/hooks.json` is valid
JSON referencing scripts that exist, that plugin.json does not double-declare the
standard hooks file, and that every command carries a `description` (quoted if it
contains a `:`, since strict YAML rejects unquoted colons). The validate
workflow also runs all hook test files.

These components ship via the plugin marketplace inside the `plugins/databricks/`
bundle (each catalog points a scoped source at it, so an install fetches only
that subdir). `databricks aitools install` packages `skills/` only today;
extending it to hooks/commands is CLI-side follow-up work.

## Security

Please see [SECURITY](./SECURITY) for vulnerability reporting guidelines.

## Documentation Safety

Examples in skills and references must follow secure defaults:

- Use least-privilege permissions — don't suggest `ALL PRIVILEGES` when a narrower grant suffices
- If an example requires elevated permissions, state it explicitly (e.g. "requires workspace admin")
- Prefer scoped tokens over broad credentials
- Obfuscate sensitive values: use placeholder workspace IDs (`1111111111111111`), URLs (`company-workspace.cloud.databricks.com`), and never include real tokens or passwords

## Releasing

The release version lives in **`metaplugin/version.meta.json`** (a sibling of
`plugin.meta.json`), so the release workflow owns it and it is managed
automatically:

```json
{ "current_version": "0.2.6", "next_version": "0.2.7" }
```

`current_version` is the latest published release; `next_version` is what the
next release will tag.

### Cutting a release

Run the **Release** workflow (`.github/workflows/release.yml`) via manual
dispatch (it takes no inputs). It:

1. Reads `next_version` from `version.meta.json` as the version to release, and
   aborts if that tag already exists (a stale `next_version`).
2. Runs `scripts/bump_version.py`, which regenerates every target's `plugin.json`,
   the four `marketplace.json` catalogs, `manifest.json`, the routing/hook wiring,
   and the `plugins/databricks/` bundle stamped with the release version, then
   advances `version.meta.json` (`current_version` becomes the released version;
   `next_version` is bumped to the next patch).
3. Validates the regenerated tree, commits it to `main` as the
   DECO-SDK-Tagging App (on the ruleset bypass list), creates the annotated
   `vX.Y.Z` tag, and cuts the GitHub release.

So a release is one dispatch and the version is auto-numbered. To cut a **minor
or major** instead of a patch, set `next_version` in `version.meta.json` (e.g. to
`0.3.0`) first; the workflow releases it and then sets the next patch from there.

### Notes

- **Bumping the `version` is required** for every release: Claude Code's plugin
  marketplace keys updates on the `version` field in `plugin.json`, so a release
  that ships without bumping it leaves marketplace clients on the cached copy.
  That is why the bumped version is committed to `main` (in `version.meta.json`
  and the five `plugin.json`).
- `version.meta.json` is the version source for generation. `scripts/skills.py
  generate` / `validate` read `current_version` from it; if it is absent they fall
  back to the version already committed in `plugin.json`, and fail loudly if no
  version source is available at all.
- The catalogs track `main` (`ref: main`), so the bundle they serve is whatever
  is committed on `main`; bumping the version does not change which ref installs
  follow. The catalogs are not pinned to release tags by design.
- **If a release half-completes** (committed and tagged, but the GitHub release
  was not created), create it manually (`gh release create vX.Y.Z --verify-tag
  --generate-notes`). Because the bump already advanced `next_version`,
  re-dispatching cuts the next version, not a duplicate.
- After releasing, open a follow-up PR to update
  [`cli-compat.json`](#version-resolution-in-databricks-cli) in the CLI repo so
  `databricks aitools install` resolves to the new version.

See [Antigravity development](docs/antigravity.md) for local generation and
archive packaging. Antigravity runtime validation is pending; automatic ZIP
release assets and the README installation entry are deferred until it passes.

## Version resolution in Databricks CLI

The Databricks CLI uses [`cli-compat.json`](https://github.com/databricks/cli/blob/main/internal/build/cli-compat.json)
to determine which Agent Skills version to install for `aitools install`. The manifest maps
CLI versions to compatible Agent Skills versions. It lives in the
[CLI repository](https://github.com/databricks/cli) — see the
[README](https://github.com/databricks/cli/blob/main/internal/build/README.md) for details.

## Developer Certificate of Origin

To contribute to this repository, you must sign off your commits to certify 
that you have the right to contribute the code and that it complies with the 
open source license. The rules are pretty simple, if you can certify the 
content of [DCO](./DCO), then simply add a "Signed-off-by" line to your 
commit message to certify your compliance. Please use your real name as 
pseudonymous/anonymous contributions are not accepted.

```
Signed-off-by: Joe Smith <joe.smith@email.com>
```

If you set your `user.name` and `user.email` git configs, you can sign your 
commit automatically with `git commit -s`:

```
git commit -s -m "Your commit message"
```
