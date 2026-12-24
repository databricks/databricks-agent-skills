"""Structural validation of the on-disk plugin manifests, hooks, and commands."""

import json
import re
from pathlib import Path
from urllib.parse import unquote

from skillsgen import links
from skillsgen.common import BUNDLE_DIR, _norm_rel_path, _read_frontmatter
from skillsgen.discovery import (
    EXPERIMENTAL_REPO_DIR,
    STABLE_REPO_DIR,
    iter_all_skill_dirs,
    iter_skill_dirs,
    read_cli_command_groups,
    read_project_files,
)


# ---------------------------------------------------------------------------
# Plugin components (hooks + commands)
# ---------------------------------------------------------------------------
#
# hooks/ and commands/ ship with the Claude Code plugin (the catalog points a
# scoped source at the bundle, plugins/databricks/, which carries copies of
# both), but they are NOT skills, so they live outside the manifest's skills
# map. These checks keep the SOURCE honest (the bundle is a drift-checked copy)
# without pulling them into the skill model. The Claude plugin.json they are
# declared in now lives in the bundle, so this reads it from there. Stdlib-only,
# like the rest of this file, so the protected CI runner (no pypi) can run them.

_HOOK_SCRIPT_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/(\S+?\.py)")


# Documented hook event names per platform. A config keyed on an event outside
# its platform's set silently never fires, which the JSON-validity and
# script-existence checks cannot catch. Verified against each platform's current
# (mid-2026) hooks docs; extend these sets when a platform adds an event we wire.
_CLAUDE_EVENTS = frozenset({
    "PreToolUse", "PostToolUse", "UserPromptSubmit", "Notification",
    "Stop", "SubagentStop", "SessionStart", "SessionEnd", "PreCompact",
})
_CODEX_EVENTS = frozenset({
    "PreToolUse", "PermissionRequest", "PostToolUse", "PreCompact",
    "PostCompact", "UserPromptSubmit", "SubagentStart", "SubagentStop",
    "Stop", "SessionStart",
})
_CURSOR_EVENTS = frozenset({
    "sessionStart", "sessionEnd", "preToolUse", "postToolUse",
    "postToolUseFailure", "subagentStart", "subagentStop",
    "beforeShellExecution", "afterShellExecution", "beforeMCPExecution",
    "afterMCPExecution", "beforeReadFile", "afterFileEdit",
    "beforeSubmitPrompt", "preCompact", "stop", "afterAgentResponse",
    "afterAgentThought", "beforeTabFileRead", "afterTabFileEdit",
    "workspaceOpen",
})
# Copilot accepts its native camelCase events and the PascalCase
# (Claude / Open Plugins) dialect; both are valid.
_COPILOT_EVENTS = frozenset({
    "sessionStart", "sessionEnd", "userPromptSubmitted", "preToolUse",
    "postToolUse", "agentStop", "subagentStop", "errorOccurred",
    "SessionStart", "PreToolUse", "PostToolUse", "UserPromptSubmit",
    "PreCompact", "SubagentStart", "SubagentStop", "Stop",
})


def _check_hook_event_names(rel: str, cfg: dict | None, valid: frozenset, errors: list[str]) -> None:
    """Flag any hook event key in cfg that the platform does not actually fire."""
    if not isinstance(cfg, dict):
        return
    hooks = cfg.get("hooks")
    if not isinstance(hooks, dict):
        return
    for event in hooks:
        if event not in valid:
            errors.append(
                f"{rel} wires hook event '{event}', not a documented event for "
                "this platform (it would silently never fire). Valid events: "
                f"{', '.join(sorted(valid))}."
            )


def check_plugin_components(repo_root: Path) -> list[str]:
    """Validate the non-skill plugin components: hooks/ and commands/.

    - plugin.json must NOT declare "hooks": the standard hooks/hooks.json is
      auto-loaded by Claude Code, so declaring it double-loads (a load error)
    - plugin.json MUST declare "commands" when commands/ exists (this repo ships
      commands via that manifest declaration)
    - hooks/hooks.json must be valid JSON, and every ${CLAUDE_PLUGIN_ROOT}/*.py
      script it references must exist
    - every commands/*.md must have frontmatter carrying a `description`, and
      the description must not contain an unquoted ':' (strict YAML parsers
      reject it even though some frontmatter readers tolerate it)

    Returns a list of error strings (empty means all good).
    """
    errors: list[str] = []

    # The Claude plugin is the bundle folder plugins/databricks/claude/; its
    # commands/ and hooks/ are generated copies, resolved relative to it.
    base = repo_root / BUNDLE_DIR / "claude"
    rel_base = f"{BUNDLE_DIR}/claude"
    plugin_path = base / ".claude-plugin" / "plugin.json"
    try:
        plugin = json.loads(plugin_path.read_text()) if plugin_path.exists() else {}
    except json.JSONDecodeError as exc:
        # check_generated_plugins reports the broken manifest itself; never
        # crash here, just skip the manifest-dependent checks.
        return [f"{rel_base}/.claude-plugin/plugin.json is not valid JSON: {exc}"]

    commands_dir = base / "commands"
    if commands_dir.is_dir():
        if "commands" not in plugin:
            errors.append(
                f'{rel_base}/commands/ exists but its plugin.json does not declare '
                '"commands": "./commands/". Add it, or the commands silently stop '
                "shipping."
            )
        md_files = sorted(commands_dir.glob("*.md"))
        if not md_files:
            errors.append(f"{rel_base}/commands/ exists but contains no *.md command files.")
        for md in md_files:
            frontmatter = _read_frontmatter(md)
            if frontmatter is None:
                errors.append(f"Command '{rel_base}/commands/{md.name}' is missing YAML frontmatter.")
            elif not re.search(r"^description:\s*\S", frontmatter, re.MULTILINE):
                errors.append(
                    f"Command '{rel_base}/commands/{md.name}' frontmatter is missing a 'description'."
                )
            elif re.search(r"^description:[ \t]*[^\s\"'>|].*:(?:\s|$)", frontmatter, re.MULTILINE):
                errors.append(
                    f"Command '{rel_base}/commands/{md.name}' has an unquoted ':' in its "
                    "description, which strict YAML parsers reject. Quote the "
                    "whole description string."
                )

    hooks_json = base / "hooks" / "hooks.json"
    if hooks_json.exists():
        # Claude Code auto-loads the standard hooks/hooks.json. Declaring that
        # same path in plugin.json double-loads it and fails the plugin with a
        # "Duplicate hooks file" error, so the manifest must NOT reference it.
        declared = plugin.get("hooks", [])
        declared = [declared] if isinstance(declared, str) else declared
        if isinstance(declared, list) and any(
            _norm_rel_path(d) == "hooks/hooks.json"
            for d in declared
            if isinstance(d, str)
        ):
            errors.append(
                'plugin.json must not declare "hooks": "./hooks/hooks.json". The '
                "standard hooks/hooks.json is auto-loaded, so declaring it again "
                'double-loads it. Remove the "hooks" key (reserve manifest.hooks '
                "for additional, non-standard hook files)."
            )
        try:
            hooks_cfg = json.loads(hooks_json.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f"{rel_base}/hooks/hooks.json is not valid JSON: {exc}")
            hooks_cfg = None
        if hooks_cfg is not None:
            blob = json.dumps(hooks_cfg)
            for rel in sorted(set(_HOOK_SCRIPT_RE.findall(blob))):
                if not (base / rel).exists():
                    errors.append(
                        f"{rel_base}/hooks/hooks.json references '{rel}' which does not exist."
                    )
        _check_hook_event_names(f"{rel_base}/hooks/hooks.json", hooks_cfg, _CLAUDE_EVENTS, errors)

    return errors


# Frontmatter field limits enforced by third-party skill loaders. Verified
# empirically against Kiro 1.0.182's loader (NodeProgressiveContextSource), which
# drops a skill outright when `name` falls outside 1-64 characters or
# `description` exceeds 1024, and matches the documented Agent Skills limits.
# Worth guarding here because nothing in this repo caps either field today and
# the longest shipped description already sits at 83% of the description budget,
# so the next verbose skill silently stops loading in those agents.
MAX_SKILL_NAME_LEN = 64
MAX_SKILL_DESCRIPTION_LEN = 1024

# `name` as a bare, single-quoted or double-quoted scalar. A block scalar makes
# no sense for a name, so this deliberately does not handle one.
_SKILL_NAME_RE = re.compile(r"^name:[ \t]*(.*?)[ \t]*$", re.MULTILINE)

# A YAML block-scalar header: | or > plus an optional chomping indicator and an
# optional explicit indentation indicator in either order, then an optional
# trailing comment. Matching only the six bare forms (`|`, `|-`, `|+`, `>`,
# `>-`, `>+`) misses valid headers like `>2` or `>- # note`, which then look
# like plain scalars and measure as the header token instead of the body.
_BLOCK_SCALAR_HEADER_RE = re.compile(r"^[|>](?:[0-9]|[+-]){0,2}[ \t]*(?:#.*)?$")

_DESCRIPTION_LINE_RE = re.compile(r"^description:[ \t]*(.*?)[ \t]*$")


def _description_from_frontmatter(frontmatter: str) -> str:
    """Resolve the `description` value out of an already-extracted frontmatter block.

    Deliberately local rather than reusing discovery.extract_description_from_skill.
    That helper re-reads the file and ends the frontmatter at the first `---`
    *anywhere*, not just on a delimiter line, so a description containing a
    literal `---` is truncated before it can be measured; and it recognises only
    the six bare block-scalar headers, so `>- # note` or `>2` fall through as
    plain scalars and measure as the header token. It also returns only the
    first line of a plain scalar continued across indented lines. Each of
    those lets an over-limit description pass the check. It is also the input to manifest and
    marketplace generation, so tightening it there is a wider change than a lint
    fix should make.

    Known limit: this approximates YAML folding rather than implementing it,
    because the package is stdlib-only (the protected CI runner has no pypi). A
    value within a few characters of the ceiling can still measure slightly
    short. It errs toward under-counting, so the failure mode is a missed
    violation rather than a false alarm on a valid skill.
    """
    lines = frontmatter.splitlines()
    for i, line in enumerate(lines):
        match = _DESCRIPTION_LINE_RE.match(line)
        if match is None:
            continue
        value = match.group(1)
        # Indented lines that follow belong to the value, whether it is a block
        # scalar or a plain/quoted scalar continued across lines. A sibling key
        # sits at column 0 in this flat frontmatter and ends the run.
        continuation: list[str] = []
        for cont in lines[i + 1:]:
            if cont and not cont[0].isspace():
                break
            # Blank lines are significant inside a block scalar, so they are
            # kept as separators rather than dropped.
            continuation.append(cont.strip())
        if _BLOCK_SCALAR_HEADER_RE.match(value):
            joiner = " " if value.startswith(">") else "\n"
            return joiner.join(continuation).strip()
        # A plain or quoted scalar can also run onto following indented lines,
        # which YAML folds into the value with spaces. Measuring only the first
        # line let a short opening line hide an over-limit body.
        return " ".join([value, *continuation]).strip().strip('"').strip("'")
    return ""


def check_skill_frontmatter(repo_root: Path) -> list[str]:
    """Flag SKILL.md frontmatter a strict YAML parser or a loader would reject.

    Checked with a regex, not yaml.safe_load, because this package is
    stdlib-only (the protected CI runner has no pypi). Two classes of failure,
    both of which drop the skill silently rather than erroring:

    - an unquoted ':' in `description`, which strict-YAML skill loaders read as
      a mapping separator (the failure that bit databricks-app-design);
    - `name` or `description` outside the length limits third-party loaders
      enforce, which drops the skill at load time with at most a console warning.

    Skills counterpart to the commands check in check_plugin_components.

    Returns a list of error strings (empty means all good).
    """
    errors: list[str] = []
    for skill_dir in iter_all_skill_dirs(repo_root):
        rel = (skill_dir / "SKILL.md").relative_to(repo_root)
        frontmatter = _read_frontmatter(skill_dir / "SKILL.md")
        if frontmatter is None:
            errors.append(f"Skill '{rel}' is missing YAML frontmatter.")
            continue

        if not re.search(r"^description:\s*\S", frontmatter, re.MULTILINE):
            errors.append(f"Skill '{rel}' frontmatter is missing a 'description'.")
        elif re.search(r"^description:[ \t]*[^\s\"'>|].*:(?:\s|$)", frontmatter, re.MULTILINE):
            errors.append(
                f"Skill '{rel}' has an unquoted ':' in its description, which "
                "strict YAML parsers reject (the skill is then silently dropped "
                "at load time). Quote the whole description string."
            )
        else:
            # Measured off the resolved value, not the raw line, so a block
            # scalar (`description: >-` plus indented lines) is measured by its
            # content instead of by its header token.
            description = _description_from_frontmatter(frontmatter)
            if len(description) > MAX_SKILL_DESCRIPTION_LEN:
                errors.append(
                    f"Skill '{rel}' has a {len(description)}-character description, "
                    f"over the {MAX_SKILL_DESCRIPTION_LEN}-character limit that "
                    "third-party loaders enforce (the skill is dropped at load "
                    "time). Shorten it, or move detail into references/."
                )

        name_match = _SKILL_NAME_RE.search(frontmatter)
        name = name_match.group(1).strip().strip('"').strip("'") if name_match else ""
        if not name:
            errors.append(f"Skill '{rel}' frontmatter is missing a 'name'.")
        elif len(name) > MAX_SKILL_NAME_LEN:
            errors.append(
                f"Skill '{rel}' has a {len(name)}-character name, over the "
                f"{MAX_SKILL_NAME_LEN}-character limit that third-party loaders "
                "enforce (the skill is dropped at load time). Shorten it."
            )
    return errors


# Codex-based agents (Codex CLI, Genie Code) list every installed skill in the
# prompt, one row per skill, and give the list a share of the model's context
# window (`SKILL_METADATA_CONTEXT_WINDOW_PERCENT` in Codex: 2%). A 272k-token
# window, the smallest one in common use, gives 5,440 tokens. Over that budget
# the agent cuts each description to an equal share of what is left, so the end
# of a long description is lost, which is often its "Not for X, use Y" advice.
SKILL_CATALOG_CONTEXT_WINDOW_TOKENS = 272_000
SKILL_CATALOG_CONTEXT_WINDOW_PERCENT = 2
SKILL_CATALOG_TOKEN_BUDGET = (
    SKILL_CATALOG_CONTEXT_WINDOW_TOKENS * SKILL_CATALOG_CONTEXT_WINDOW_PERCENT // 100
)
# Tokens of the budget that these skills do not get: the agent's own built-in
# skills (about 110 tokens), the skill roots table (about 50 tokens), and about
# 40 tokens for estimate error, because the description parser below only
# approximates YAML.
SKILL_CATALOG_RESERVED_TOKENS = 200
SKILL_CATALOG_TOKEN_LIMIT = SKILL_CATALOG_TOKEN_BUDGET - SKILL_CATALOG_RESERVED_TOKENS


def _skill_catalog_rows(repo_root: Path) -> list[tuple[str, str, int]]:
    """Return (name, description, estimated tokens) for each stable skill's row.

    The row has the form that the agent writes for a bundled skill, and the
    cost is the agent's own estimate: ceil(bytes / 4), with the newline.
    Experimental skills are not bundled, so they are not counted.
    """
    rows = []
    for skill_dir in iter_skill_dirs(repo_root):
        frontmatter = _read_frontmatter(skill_dir / "SKILL.md") or ""
        description = _description_from_frontmatter(frontmatter)
        name = skill_dir.name
        row = f"- {name}: {description} (file: r1/{name}/SKILL.md)\n"
        rows.append((name, description, (len(row.encode()) + 3) // 4))
    return rows


def skill_catalog_row_tokens(repo_root: Path) -> dict[str, int]:
    """Return the estimated catalog cost, in tokens, of each stable skill."""
    return {name: tokens for name, _, tokens in _skill_catalog_rows(repo_root)}


def skill_catalog_budget_warnings(repo_root: Path) -> list[str]:
    """Warn when Codex-based agents would cut the stable skills' descriptions.

    This is a warning, not an error: the budget is a limit of those agents, and
    a hard gate here would block every team's next stable skill. Returns a list
    of warning strings (empty means the catalog fits).
    """
    rows = _skill_catalog_rows(repo_root)
    total = sum(tokens for _, _, tokens in rows)
    if total <= SKILL_CATALOG_TOKEN_LIMIT:
        return []
    # The agent gives each description an equal share of the bytes that the rows
    # without descriptions leave, and a shorter description keeps its unused part.
    description_bytes = {name: len(description.encode()) for name, description, _ in rows}
    remaining = SKILL_CATALOG_TOKEN_LIMIT * 4 - sum(
        tokens * 4 - description_bytes[name] for name, _, tokens in rows
    )
    share = 0
    for index, size in enumerate(sorted(description_bytes.values())):
        share = max(remaining, 0) // (len(rows) - index)
        if size > share:
            break
        remaining -= size
    cut = sorted(
        (row for row in rows if description_bytes[row[0]] > share),
        key=lambda row: (-row[2], row[0]),
    )
    named = ", ".join(f"{name} ({len(description)} characters)" for name, description, _ in cut)
    window = f"{SKILL_CATALOG_CONTEXT_WINDOW_TOKENS // 1000}k"
    return [
        f"The stable skill descriptions cost about {total} tokens in the skill "
        f"list of a Codex-based agent, over the {SKILL_CATALOG_TOKEN_LIMIT}-token "
        f"limit ({SKILL_CATALOG_TOKEN_BUDGET} tokens, "
        f"{SKILL_CATALOG_CONTEXT_WINDOW_PERCENT}% of a {window}-token context "
        f"window, less {SKILL_CATALOG_RESERVED_TOKENS} for the agent's own rows). "
        f"The agent cuts these descriptions to about {share} characters, and the "
        f"routing advice at their end is lost: {named}."
    ]


def check_skill_cli_command_groups(repo_root: Path) -> list[str]:
    """Flag a `metadata.cli_command_groups` value that is not a quoted string of unique,
    lowercase command paths, comma-separated.

    The manifest copies the value to each skill's `commands` key, which the CLI
    reads to point agents from a command's help to its skill. A malformed
    value would be silently dropped or mis-routed there, so reject it here. A
    path claimed by two skills is ambiguous for that routing (the CLI's first-use
    hint names a skill only when one skill lists the path), so it is rejected too;
    give the narrower skill a sub-path (`genie ask` under `genie`) instead.
    """
    errors: list[str] = []
    owners: dict[str, str] = {}
    for skill_dir in iter_all_skill_dirs(repo_root):
        rel = (skill_dir / "SKILL.md").relative_to(repo_root)
        try:
            groups = read_cli_command_groups(skill_dir)
        except ValueError as exc:
            errors.append(f"Skill '{rel}': {exc}")
            continue
        for group in groups:
            owner = owners.setdefault(group, str(rel))
            if owner != str(rel):
                errors.append(
                    f"Skill '{rel}': command path '{group}' is already mapped by "
                    f"'{owner}'; map each command path from exactly one skill."
                )
    return errors


def check_skill_project_files(repo_root: Path) -> list[str]:
    """Flag a `metadata.project_files` value that does not follow the rules in CONTRIBUTING.md.

    The manifest copies the patterns to each skill's `project_files` key, which the CLI
    will match against the agent's project folder.
    """
    errors: list[str] = []
    for skill_dir in iter_all_skill_dirs(repo_root):
        rel = (skill_dir / "SKILL.md").relative_to(repo_root)
        try:
            read_project_files(skill_dir)
        except ValueError as exc:
            errors.append(f"Skill '{rel}': {exc}")
    return errors


_MD_CODE_REF_RE = re.compile(r"^[^`\s]+?\.md$")
# The label that rendering puts after a link to another skill's file names that file in backticks.
_RENDERED_LABEL_BEFORE_FILE_RE = re.compile(r"\(skill `[^`\n]+`, file $")

# Which link forms skill sources may use. Publishing renders the links of the copied skills
# (render_links.py) before they reach the public repository and its plugin bundles, and checks the
# result, so the source could use `skill://` links and paths from the skill root. It must not
# yet: other consumers read the source as it is (the plugin bundles that plugin_build.py makes
# for the internal marketplace and evals, and code that loads the skill files directly), so
# until they render too, a source link must work on disk: no `skill://` links, and a link inside
# a skill must resolve from its own file. The resolver itself accepts both forms, as the MCP tree
# needs. The migration changes this to "any".
SOURCE_LINK_FORMS = "filesystem-only"


def check_skill_file_references(
    repo_root: Path, *, check_cross_skill: bool = True, link_forms: str | None = None
) -> list[str]:
    """Flag broken or unsupported links, and `.md` mentions that name no file.

    Agents load skill files by path, so a reference they cannot turn into a
    real path makes them guess, often into the wrong skill (a bare
    `appkit-cheatsheet.md` in databricks-app-design was read as
    databricks-apps/references/appkit/appkit-cheatsheet.md). Two shapes:

    - a markdown link is checked by `links.lint_markdown`: its target file must
      exist, a `#heading` anchor must name a real heading, a stable skill must
      not link to an experimental one, and reference-style links, `<a href>` and
      titled links are rejected because no channel renderer rewrites them;
    - a backticked name of one of the skill's own files must be a path that
      resolves from the skill root or from the containing file. Backticked
      names the skill does not ship (a user's `agent.md`, AppKit's
      `./docs/...`) are not skill references and are skipped.

    Code fences, inline code, HTML comments and frontmatter are skipped when
    reading links. A root holding a single staged skill passes
    `check_cross_skill=False`, since the skills it links to are not there. `link_forms`
    overrides SOURCE_LINK_FORMS. Returns a list of error strings.
    """
    forms = SOURCE_LINK_FORMS if link_forms is None else link_forms
    errors: list[str] = []
    duplicates: list[str] = []
    catalog = links.SkillCatalog.from_directories(
        repo_root / STABLE_REPO_DIR, repo_root / EXPERIMENTAL_REPO_DIR, duplicates=duplicates
    )
    errors += duplicates
    for skill_dir in iter_all_skill_dirs(repo_root):
        # The catalog leaves out symlinked skills and files, so they are not linted either.
        if skill_dir.is_symlink():
            continue
        md_files = sorted(md for md in skill_dir.rglob("*.md") if not md.is_symlink())
        own_paths_by_name: dict[str, list[str]] = {}
        for md in md_files:
            own_paths_by_name.setdefault(md.name, []).append(
                md.relative_to(skill_dir).as_posix()
            )
        for md in md_files:
            rel = md.relative_to(repo_root)
            text = md.read_text(encoding="utf-8")
            for issue in links.lint_markdown(
                text,
                source_skill=skill_dir.name,
                source_file=md.relative_to(skill_dir).as_posix(),
                catalog=catalog,
                check_cross_skill=check_cross_skill,
                prefer_file_relative=forms == "filesystem-only",
            ):
                errors.append(f"{rel}:{issue.line}: {issue.message}")
            if forms == "filesystem-only":
                errors += _filesystem_only_link_errors(
                    text, md, rel, skill_dir, catalog, check_cross_skill
                )
            for span in links.find_inline_code_spans(text):
                ref = span.content
                if not _MD_CODE_REF_RE.match(ref):
                    continue
                if _RENDERED_LABEL_BEFORE_FILE_RE.search(text[max(0, span.start - 120) : span.start]):
                    continue
                candidates = own_paths_by_name.get(Path(ref).name)
                if not candidates:
                    continue
                if (skill_dir / ref).resolve().is_file() or (md.parent / ref).resolve().is_file():
                    continue
                errors.append(
                    f"{rel}:{span.line}: '{ref}' is not a path to a file in this skill; "
                    f"use {' or '.join(repr(c) for c in candidates)}."
                )
    return errors


def check_rendered_skill_links(root: Path, *, bundles: bool = True) -> list[str]:
    """The gate for skill files that are published as they are: a published `skills/` folder
    and every plugin bundle under `plugins/databricks/`. Only skill folders are checked, not
    the other Markdown a repository holds.

    Their readers follow a link from its own file, so no `skill://` link may be left, and every
    link must name a file that exists next to or below the path it is written with (and a heading
    that exists). This holds whatever SOURCE_LINK_FORMS lets the source write. `bundles=False`
    checks the skill folders only, for a source sync whose plugin bundles are the last release's.
    """
    errors = check_skill_file_references(root, link_forms="filesystem-only")
    if bundles:
        errors += check_bundle_skill_links(root)
    return errors


def check_bundle_skill_links(repo_root: Path) -> list[str]:
    """Run the rendered-links gate on each plugin bundle's copy of the skills."""
    errors: list[str] = []
    bundles = repo_root / BUNDLE_DIR
    if not bundles.is_dir():
        return errors
    for bundle in sorted(bundles.iterdir()):
        if not (bundle / "skills").is_dir():
            continue
        prefix = bundle.relative_to(repo_root).as_posix()
        errors += [
            f"{prefix}/{error}"
            for error in check_skill_file_references(bundle, link_forms="filesystem-only")
        ]
    return errors


def _filesystem_only_link_errors(
    text: str,
    md: Path,
    rel: Path,
    skill_dir: Path,
    catalog: links.SkillCatalog,
    check_cross_skill: bool,
) -> list[str]:
    """Errors for source links that would not work on disk as published today (see SOURCE_LINK_FORMS)."""
    errors: list[str] = []
    source_file = md.relative_to(skill_dir).as_posix()
    for link in links.extract_links(text):
        if link.is_image:
            continue
        resolved = links.resolve_link(
            link.destination, skill_dir.name, source_file, catalog=catalog, prefer_file_relative=True
        )
        if link.destination.lower().startswith("skill:"):
            errors.append(
                f"{rel}:{link.line}: '{link.destination}' is a skill:// link, which a file served "
                "as it is cannot follow; render it, or write the path relative to this file."
            )
            continue
        local = resolved.kind in (
            links.LinkKind.SAME_SKILL_FILE,
            links.LinkKind.CROSS_SKILL_FILE,
            links.LinkKind.WHOLE_SKILL,
            links.LinkKind.FOLDER,
        )
        if not local or (resolved.cross_skill and not check_cross_skill):
            continue
        target = unquote(link.destination.partition("#")[0])
        if (
            resolved.address is not None
            and (
                catalog.file_exists(resolved.address.skill, resolved.address.path)
                or catalog.is_directory(resolved.address.skill, resolved.address.path)
            )
            and not (md.parent / target).exists()
        ):
            errors.append(
                f"{rel}:{link.line}: link target '{target}' must resolve relative to this "
                "file, as a file served as it is is read; a path written from the skill root does not."
            )
    return errors


# Any hooks/*.py mentioned in a hooks wiring file, regardless of how the
# platform prefixes the path (${CLAUDE_PLUGIN_ROOT}/, plugin-root-relative, …).
_HOOK_PY_RE = re.compile(r"hooks/[\w.-]+\.py")


def _check_hook_wiring(repo_root: Path, rel: str, errors: list[str]) -> dict | None:
    """Parse a hooks wiring file; verify every hooks/*.py it references exists.

    Returns the parsed config (for caller-specific checks), or None when the
    file is missing or not valid JSON.
    """
    path = repo_root / rel
    if not path.exists():
        errors.append(f"Missing {rel}.")
        return None
    try:
        cfg = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        errors.append(f"{rel} is not valid JSON: {exc}")
        return None
    for script in sorted(set(_HOOK_PY_RE.findall(json.dumps(cfg)))):
        if not (repo_root / script).exists():
            errors.append(f"{rel} references '{script}' which does not exist.")
    return cfg


def check_cursor_plugin(repo_root: Path) -> list[str]:
    """Validate the Cursor plugin manifest and its hook/command wiring.

    Two Cursor-specific traps this guards:

    - The plugin `name` is the Cursor install identifier. Cursor keys
      installations and updates on it, so changing it orphans every existing
      install from auto-updates without a coordinated Cursor-side migration
      (see .cursor-plugin/NOTES.md).
    - Cursor default-discovers `hooks/hooks.json` (the Claude-format wiring,
      whose event names Cursor cannot parse) when the manifest declares no
      hooks path, so the explicit "hooks" pointer is load-bearing.
    """
    errors: list[str] = []

    base = repo_root / BUNDLE_DIR / "cursor"
    rel_base = f"{BUNDLE_DIR}/cursor"
    plugin_path = base / ".cursor-plugin" / "plugin.json"
    if not plugin_path.exists():
        return [f"Missing {plugin_path.relative_to(repo_root)}"]
    try:
        plugin = json.loads(plugin_path.read_text())
    except json.JSONDecodeError as exc:
        return [f"{rel_base}/.cursor-plugin/plugin.json is not valid JSON: {exc}"]

    if plugin.get("name") != "databricks":
        errors.append(
            f'{rel_base}/.cursor-plugin/plugin.json "name" must stay "databricks": '
            "it is the Cursor marketplace install identifier; changing it orphans "
            "every existing install without a coordinated Cursor-side migration."
        )

    # Cursor auto-discovers hooks/hooks.json from the plugin root; this folder's
    # hooks.json is the Cursor-dialect wiring, so the manifest must NOT declare a
    # "hooks" path.
    if "hooks" in plugin:
        errors.append(
            f'{rel_base}/.cursor-plugin/plugin.json must NOT declare "hooks": Cursor '
            "auto-discovers hooks/hooks.json (this folder's Cursor wiring)."
        )
    cfg = _check_hook_wiring(repo_root, f"{rel_base}/hooks/hooks.json", errors)
    if cfg is not None and cfg.get("version") != 1:
        errors.append(f'{rel_base}/hooks/hooks.json must declare "version": 1.')
    _check_hook_event_names(f"{rel_base}/hooks/hooks.json", cfg, _CURSOR_EVENTS, errors)

    commands_rel = plugin.get("commands")
    if isinstance(commands_rel, str):
        commands_dir = base / _norm_rel_path(commands_rel)
        md_files = sorted(commands_dir.glob("*.md")) if commands_dir.is_dir() else []
        if not md_files:
            errors.append(
                f'{rel_base}/.cursor-plugin/plugin.json declares commands at '
                f'"{commands_rel}" but no *.md command files exist there.'
            )
        for md in md_files:
            frontmatter = _read_frontmatter(md)
            if frontmatter is None or not re.search(
                r"^description:\s*\S", frontmatter, re.MULTILINE
            ):
                errors.append(
                    f"Cursor command '{md.relative_to(repo_root)}' needs frontmatter "
                    "with a 'description'."
                )

    rules_rel = plugin.get("rules")
    if isinstance(rules_rel, str):
        rules_dir = base / _norm_rel_path(rules_rel)
        mdc_files = sorted(rules_dir.glob("*.mdc")) if rules_dir.is_dir() else []
        if not mdc_files:
            errors.append(
                f'{rel_base}/.cursor-plugin/plugin.json declares rules at '
                f'"{rules_rel}" but no *.mdc rule files exist there.'
            )
        for mdc in mdc_files:
            frontmatter = _read_frontmatter(mdc)
            if frontmatter is None or not re.search(
                r"^description:\s*\S", frontmatter, re.MULTILINE
            ):
                errors.append(
                    f"Cursor rule '{mdc.relative_to(repo_root)}' needs frontmatter "
                    "with a 'description' (Apply-Intelligently rules trigger on it)."
                )

    return errors


def check_codex_plugin(repo_root: Path) -> list[str]:
    """Validate the Codex plugin manifest, marketplace catalog, and hook wiring.

    Codex's default plugin hook file is `hooks/hooks.json`, which is this
    repo's Claude Code wiring, so `.codex-plugin/plugin.json` must point
    "hooks" at `hooks/codex-hooks.json` explicitly. The marketplace entry in
    `.agents/plugins/marketplace.json` becomes load-bearing once users install
    from it (same never-remove rule as the Claude marketplace).
    """
    errors: list[str] = []

    base = repo_root / BUNDLE_DIR / "codex"
    rel_base = f"{BUNDLE_DIR}/codex"
    plugin_path = base / ".codex-plugin" / "plugin.json"
    if not plugin_path.exists():
        return [f"Missing {plugin_path.relative_to(repo_root)}"]
    try:
        plugin = json.loads(plugin_path.read_text())
    except json.JSONDecodeError as exc:
        return [f"{rel_base}/.codex-plugin/plugin.json is not valid JSON: {exc}"]

    if plugin.get("name") != "databricks":
        errors.append(
            f'{rel_base}/.codex-plugin/plugin.json "name" must be "databricks" (the '
            "install identifier; the marketplace entry and install docs key on it)."
        )

    # No Claude-vs-Codex version cross-check: both plugin.json are generated from
    # meta["version"], and check_generated_plugins enforces byte-exact equality
    # against the source, so any version drift is already caught there.

    skills_rel = plugin.get("skills")
    if not isinstance(skills_rel, str) or not (base / _norm_rel_path(skills_rel)).is_dir():
        errors.append(
            f'{rel_base}/.codex-plugin/plugin.json "skills" must point at an '
            "existing directory."
        )

    # Codex auto-discovers hooks/hooks.json from the plugin root; this folder's
    # hooks.json is the Codex-dialect wiring, so the manifest must NOT declare a
    # "hooks" path (declaring the auto-discovered file double-loads it).
    if "hooks" in plugin:
        errors.append(
            f'{rel_base}/.codex-plugin/plugin.json must NOT declare "hooks": Codex '
            "auto-discovers hooks/hooks.json (this folder's Codex wiring); declaring "
            "it double-loads."
        )
    cfg = _check_hook_wiring(repo_root, f"{rel_base}/hooks/hooks.json", errors)
    _check_hook_event_names(f"{rel_base}/hooks/hooks.json", cfg, _CODEX_EVENTS, errors)

    market_path = repo_root / ".agents" / "plugins" / "marketplace.json"
    if not market_path.exists():
        errors.append(f"Missing {market_path.relative_to(repo_root)}")
    else:
        try:
            market = json.loads(market_path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f".agents/plugins/marketplace.json is not valid JSON: {exc}")
            market = None
        if market is not None and not any(
            p.get("name") == plugin.get("name") for p in market.get("plugins", [])
        ):
            errors.append(
                ".agents/plugins/marketplace.json has no entry for plugin "
                f"'{plugin.get('name')}'."
            )

    return errors


def check_copilot_plugin(repo_root: Path) -> list[str]:
    """Validate the GitHub Copilot plugin manifests and hook wiring.

    VS Code resolves plugin manifests in order (.plugin/, repo root,
    .github/plugin/, .claude-plugin/), so the .github/plugin/ manifest is what
    makes the install Copilot-native instead of falling back to the Claude
    manifest. Copilot-format plugins auto-discover their wiring at root
    hooks.json (not Claude's hooks/hooks.json). The marketplace entry becomes
    load-bearing once users install from it (same never-remove rule as the
    Claude marketplace).
    """
    errors: list[str] = []

    base = repo_root / BUNDLE_DIR / "copilot"
    rel_base = f"{BUNDLE_DIR}/copilot"
    plugin_path = base / ".github" / "plugin" / "plugin.json"
    if not plugin_path.exists():
        return [f"Missing {plugin_path.relative_to(repo_root)}"]
    try:
        plugin = json.loads(plugin_path.read_text())
    except json.JSONDecodeError as exc:
        return [f"{rel_base}/.github/plugin/plugin.json is not valid JSON: {exc}"]

    if plugin.get("name") != "databricks":
        errors.append(
            f'{rel_base}/.github/plugin/plugin.json "name" must be "databricks" (the '
            "install identifier; the marketplace entry and install docs key on it)."
        )

    # No Claude-vs-Copilot version cross-check: both plugin.json are generated
    # from meta["version"], and check_generated_plugins enforces byte-exact
    # equality against the source, so any version drift is already caught there.

    skills_rel = plugin.get("skills")
    if not isinstance(skills_rel, str) or not (base / _norm_rel_path(skills_rel)).is_dir():
        errors.append(
            f'{rel_base}/.github/plugin/plugin.json "skills" must point at an '
            "existing directory."
        )

    # Copilot auto-discovers root hooks.json from the plugin root, so the
    # manifest must NOT declare a "hooks" path.
    if "hooks" in plugin:
        errors.append(
            f'{rel_base}/.github/plugin/plugin.json must NOT declare "hooks": Copilot '
            "auto-discovers root hooks.json."
        )
    cfg = _check_hook_wiring(repo_root, f"{rel_base}/hooks.json", errors)
    if cfg is not None and cfg.get("version") != 1:
        errors.append(f'{rel_base}/hooks.json must declare "version": 1.')
    _check_hook_event_names(f"{rel_base}/hooks.json", cfg, _COPILOT_EVENTS, errors)

    market_path = repo_root / ".github" / "plugin" / "marketplace.json"
    if not market_path.exists():
        errors.append(f"Missing {market_path.relative_to(repo_root)}")
    else:
        try:
            market = json.loads(market_path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f".github/plugin/marketplace.json is not valid JSON: {exc}")
            market = None
        if market is not None and not any(
            p.get("name") == plugin.get("name") for p in market.get("plugins", [])
        ):
            errors.append(
                ".github/plugin/marketplace.json has no entry for plugin "
                f"'{plugin.get('name')}'."
            )

    return errors


# ---------------------------------------------------------------------------
# Routing tables (prompt router + Cursor rule, kept in sync with the skills)
# ---------------------------------------------------------------------------

def _routing_skill_refs(text: str) -> set:
    """The set of databricks-* skill names referenced in a routing table."""
    return set(re.findall(r"databricks-[a-z][a-z0-9-]*", text))


def _load_routing_instruction(repo_root: Path) -> str | None:
    """ROUTING_INSTRUCTION from hooks/databricks-router.py (hyphenated -> load by path)."""
    path = repo_root / "hooks" / "databricks-router.py"
    if not path.exists():
        return None
    import importlib.util

    spec = importlib.util.spec_from_file_location("databricks_router", path)
    if spec is None or spec.loader is None:
        return None
    try:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return None
    return getattr(module, "ROUTING_INSTRUCTION", None)


def check_routing_tables(repo_root: Path) -> list[str]:
    """Keep the prompt router's and Cursor rule's product-skill tables honest.

    - Every databricks-* skill the router names must exist as a shipped skill; a
      rename or removal otherwise silently points routing at a dead skill.
    - The Cursor routing rule (rules/databricks-routing.mdc), if present, must
      name the same skill set as the router, so the two hand-maintained tables
      cannot drift apart (the router runs on Claude/Codex, the rule on Cursor).
    """
    errors: list[str] = []
    instruction = _load_routing_instruction(repo_root)
    if not instruction:
        # No router (or unreadable) -> nothing to cross-check here.
        return errors

    def _exists(name: str) -> bool:
        return (repo_root / "skills" / name).is_dir() or (
            repo_root / "experimental" / name
        ).is_dir()

    router_refs = _routing_skill_refs(instruction)
    for name in sorted(router_refs):
        if not _exists(name):
            errors.append(
                f"hooks/databricks-router.py routes to '{name}', which is not a "
                "shipped skill under skills/ or experimental/."
            )

    rule_path = repo_root / "rules" / "databricks-routing.mdc"
    if rule_path.exists():
        rule_refs = _routing_skill_refs(rule_path.read_text())
        missing = router_refs - rule_refs
        extra = rule_refs - router_refs
        if missing:
            errors.append(
                "rules/databricks-routing.mdc is missing skills the router routes "
                f"to ({', '.join(sorted(missing))}); keep the Cursor rule's table "
                "in sync with hooks/databricks-router.py."
            )
        if extra:
            errors.append(
                "rules/databricks-routing.mdc routes to skills the router does not "
                f"({', '.join(sorted(extra))}); keep the two routing tables in sync."
            )
    return errors
