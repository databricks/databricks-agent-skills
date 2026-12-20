# Agent contributor guide

This repo's contributor and agent instructions live in two files; read them
first:

- **[CLAUDE.md](./CLAUDE.md)** — repo map, skill hierarchy, the generated plugin
  manifests, and the hooks/commands components.
- **[CONTRIBUTING.md](./CONTRIBUTING.md)** — how to add/update a skill, the
  plugin-metadata source of truth, releasing, and the DCO sign-off rule.

## Orientation for changes to the plugin itself

- **Edit the source, not the output.** `metaplugin/plugin.meta.json` is the
  single source of truth for the plugin across all five targets (Claude Code,
  Codex, GitHub Copilot, Cursor, Antigravity). See
  [`metaplugin/README.md`](./metaplugin/README.md) for the full list of what is
  generated from it and what stays hand-edited.
- **The generator** lives in [`scripts/skillsgen/`](./scripts/skillsgen/) (a
  package split by concern); `scripts/skills.py` is a thin façade and the CLI
  entry point. After editing the source, run `python3 scripts/skills.py generate`,
  then `python3 scripts/skills.py validate` (this is what CI runs).
- **Hooks**: the `*.py` hook scripts in [`hooks/`](./hooks/) are hand-written and
  shared across all targets; only the per-target wiring JSON is generated. To
  change or add a hook, see [`hooks/README.md`](./hooks/README.md) ("Changing or
  adding a hook").
- **Never hand-edit generated files** (the per-target `plugin.json` /
  `marketplace.json`, the `hooks/*-hooks.json` wiring, `hooks/_routing_data.json`,
  `rules/databricks-routing.mdc`,
  `manifest.json`, and the entire `plugins/databricks/` bundle — a generated copy
  of the source). CI re-renders
  them and fails on any drift, including a bundle that does not match a fresh
  build. Edit the source and run `scripts/skills.py generate`.

- **Antigravity** generates shared skills and a native `model_decision` routing
  rule directly in its bundle. See [`docs/antigravity.md`](./docs/antigravity.md)
  for local testing. Runtime validation is pending.

## Review guideline: skill text that picks one copy

Some skill text tells an agent which copy to load when the same skill (or
file, or config) exists in more than one place. Check that text for these
defects:

- **The trust rule covers only one case.** A rule that says which sources are
  trusted must apply to every case that can select a copy. Read each case
  (bullet, branch or table row) on its own and ask: can a copy from an
  untrusted source win through this case? A common gap: the trust rule sits
  under the "same identity" case, but a sibling case, such as "one copy has no
  identity field" or "one copy is newer", picks a copy with no source check.
- **A self-declared field decides trust.** Frontmatter fields such as an id, a
  name or a version can be copied. They can say which skill a copy is, but they
  must never make an untrusted copy win over a trusted one.
- **A trusted location that a repo can supply.** Count as trusted only the
  locations that a cloned repo or a project directory cannot ship. A
  project-scope install directory inside the working tree can be committed to a
  repo, so an agent cannot tell it apart from a planted copy. Treat it as
  untrusted, or say how the agent tells the two apart.

## Review guideline: a change to many skills bumps each one

A PR that changes the published files of several skills must raise
`metadata.version` of each skill that it changes, not only of the skill that
the PR is about. This also applies to a mechanical change, such as a new
frontmatter key in every `SKILL.md`. Check these points:

- **Why it matters.** `databricks aitools install` and `update` skip a skill
  when its version is the same as the installed version, so a change with no
  bump does not reach existing installs. Two copies with the same version and
  different text also look like an edited copy to skill text that compares
  copies by version.
- **Each changed skill gets a bump.** Count every skill directory that has a
  changed published file. Each one needs a higher `metadata.version` than on
  the base branch. A patch bump is enough for a metadata-only change.
- **Generated skills.** When a skill's `SKILL.md` is generated from a source,
  raise the version in the source and regenerate, so both carry the new
  version.
- **A PR that adds a version rule.** When a PR adds or changes a version rule,
  check that the PR's own skill changes obey it.
- **Scope.** This applies while the published version comes from the
  `metadata.version` in the source. When the publish step sets each skill's
  version itself, follow that step's rule instead. When a job bumps a skill's
  version after merge (today `databricks-jobs` and `databricks-pipelines`), the
  PR does not bump that skill.
- **The check.** In the internal source of truth, a test fails a change that
  misses a bump. Its error message names the skill and the command that
  updates the version lock after the bump.

## Review guideline: skill text that sends data off the machine

Some skill text tells an agent to run a command that sends data to a server,
for example a feedback or bug report, an upload or a support bundle. The skill
text itself must hold the consent step and the disclosure:

- **Ask first.** The agent shows the user what it will send, and sends it only
  after the user agrees.
- **Say what goes where.** Name what the command sends (the message, and the
  account, workspace, version or OS details that the command adds) and who
  receives it. If a telemetry opt-out does not stop the send, say so.

Do not leave the ask or the disclosure to the command's `--help` text or to the
tool's docs. That text ships with the tool, not with the skill, and any tool
release can change it: one version can tell agents to ask the user, and the
next can tell them to send without asking. Then the skill's consent behavior
changes with no change to the skill. A pointer to `--help` for the flags is
fine, in addition to the ask and the disclosure.

When the skill points the agent to such text, check what the released tool
versions say, not only the newest source. If a released version tells agents
the opposite of the skill's rule (for example, that agents may send without
asking the user), the skill must say that its own rule wins over that text.
Name those versions when you know them. Without this, the agent reads two
opposite rules just before it sends, and it can follow the tool's text. A fix
to the tool's text that is not in a release yet does not remove this need.

## Validating skill changes (internal tooling)

This section is for Databricks maintainers, who use the internal tooling (caj-creator,
AHP Studio). Other contributors skip it. A maintainer with no access to the tooling
requests it first: the "Contribute to Public Agent Skills" page of the internal tech
docs says how.

- Before you ask for review on a PR that changes skill text under `skills/`, ask your
  coding agent to use the caj-creator skill. It runs an A/B test when the change needs
  one.
- The A/B run works only on an internal development machine. The skill says what to do
  on any other machine.
- The PR description holds the result in a `## A/B results` section. When a run
  finished, its first line, `Tested commit: <short SHA>`, names the commit that the run
  tested. Each PR that needs a run gets at least one run of its own changes. A run on an
  earlier commit of the same PR counts. After a rebase, keep the SHA that the run used; a
  line `Same skill text as: <short SHA>` can name the rebased commit. Results copied from
  another PR, or from a reverted earlier attempt, do not count.
- `Not run: <reason>` and `AHP-Waiver: <reason>` take only the reasons that the
  caj-creator change types allow. No access to the tooling is not one of them.
- Add the `ahp-tested` label when the full A/B run of this PR finished, whatever its
  verdict. The label says that a run of this PR finished on the tested commit. It does not
  say that the change helps, or that the head was tested: it stays after later pushes. The
  reland bot copies the original PR's labels, but a reland still needs its own run.
