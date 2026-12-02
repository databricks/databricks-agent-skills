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

## Validating skill changes (internal tooling)

If you have access to the internal tooling (caj-creator, AHP Studio), use it as follows; otherwise skip this section.

- Before you ask for review on a PR that changes skill text under `skills/`, ask your
  coding agent to use the caj-creator skill. It runs an A/B test when the change needs
  one.
- Run it again after a push that changes skill text. A push that changes only other
  files needs no new run.
- The A/B run works only on an internal development machine. The skill says what to do
  on any other machine.
