"""manifest.json generation and validation."""

import json
import sys
from collections.abc import Callable
from pathlib import Path

from skillsgen.common import _norm_rel_path
from skillsgen.digest import digest_files
from skillsgen.discovery import (
    EXPERIMENTAL_REPO_DIR,
    STABLE_REPO_DIR,
    cli_command_groups_error,
    extract_description_from_skill,
    extract_version_from_skill,
    iter_experimental_skill_dirs,
    iter_skill_dirs,
    iter_skill_files,
    project_files_error,
    read_cli_command_groups,
    read_project_files,
    synthesize_short_description,
)


# Catalog rules: a short Markdown file the CLI shows above the skill catalog.
# It lives outside skills/ and outside every plugin bundle, so it ships with
# the release tag and never reaches an installed plugin. The manifest names it
# in a top-level `catalog_rules` key, which CLIs that predate it ignore.
CATALOG_RULES_PATH = "catalog/rules.md"
CATALOG_RULES_MAX_CHARS = 700


def generate_manifest(repo_root: Path) -> dict:
    """Generate manifest from skill directories.

    All skills — stable and experimental — share a single `skills` map. Each
    entry's `repo_dir` field ("skills" or "experimental") is the source of
    truth for whether the skill is experimental; consumers derive that state
    from `repo_dir`.
    """
    skills: dict = {}
    for skill_dir in iter_skill_dirs(repo_root):
        _add_skill(skills, _build_stable_entry(skill_dir))
    for skill_dir in iter_experimental_skill_dirs(repo_root):
        _add_skill(skills, _build_experimental_entry(skill_dir))

    return {
        "//": "GENERATED FILE: DO NOT EDIT. Run `python3 scripts/skills.py generate` to regenerate.",
        "catalog_rules": CATALOG_RULES_PATH,
        "version": "2",
        "skills": skills,
    }


def check_catalog_rules(repo_root: Path) -> list[str]:
    """Validate the catalog rules file that the manifest's `catalog_rules` names.

    The file must exist and fit the character budget. Budget is counted in
    Unicode characters, the unit the CLI prints.
    """
    rules_path = repo_root / CATALOG_RULES_PATH
    if not rules_path.is_file():
        return [
            f"catalog rules file '{CATALOG_RULES_PATH}' does not exist. "
            "Restore it or remove the catalog_rules key from the generator."
        ]

    text = rules_path.read_text(encoding="utf-8")
    if len(text) > CATALOG_RULES_MAX_CHARS:
        return [
            f"catalog rules file '{CATALOG_RULES_PATH}' is {len(text)} characters; "
            f"the budget is {CATALOG_RULES_MAX_CHARS}. Shorten the rules."
        ]
    return []


def _add_skill(skills: dict, entry: tuple[str, dict]) -> None:
    name, skill = entry
    if name in skills:
        # Stable + experimental copies of the same logical skill can't coexist
        # in one map. The cli installs each entry under its plain skill name,
        # so a future collision must be resolved upstream (rename one of the
        # two, or merge them) before regenerating.
        raise ValueError(
            f"Duplicate skill name '{name}': present under both '{STABLE_REPO_DIR}/' "
            f"and '{EXPERIMENTAL_REPO_DIR}/'. Rename one to disambiguate."
        )
    skills[name] = skill


def _with_metadata_list(
    entry: dict,
    skill_dir: Path,
    read: Callable[[Path], list[str]],
    manifest_key: str,
) -> dict:
    """Add `manifest_key` (the list that a SKILL.md metadata field holds) when non-empty.

    Additive: a skill without the field gets no key at all, so existing entries are
    unchanged and CLIs that do not read the key ignore it.
    """
    try:
        values = read(skill_dir)
    except ValueError as exc:
        # The reader's error does not say which skill it came from, so name the skill.
        raise ValueError(f"skill '{skill_dir.name}': {exc}") from exc
    if values:
        entry[manifest_key] = values
    return entry


def _with_commands(entry: dict, skill_dir: Path) -> dict:
    """Add `commands` (the CLI command groups the skill covers) when non-empty."""
    return _with_metadata_list(entry, skill_dir, read_cli_command_groups, "commands")


def _with_project_files(entry: dict, skill_dir: Path) -> dict:
    """Add `project_files` (the glob patterns that point to the skill's project) when set."""
    return _with_metadata_list(entry, skill_dir, read_project_files, "project_files")


def _with_digests(entry: dict, skill_dir: Path) -> dict:
    """Add the skill's content `digest` and each file's `file_digests` (additive: readers that
    do not know the keys ignore them). See skillsgen/digest.py for the algorithm."""
    contents = {path: (skill_dir / path).read_bytes() for path in entry["files"]}
    entry["digest"], entry["file_digests"] = digest_files(contents)
    return entry


def _build_stable_entry(skill_dir: Path) -> tuple[str, dict]:
    files = sorted(str(f.relative_to(skill_dir)) for f in iter_skill_files(skill_dir))

    entry = {
        "version": extract_version_from_skill(skill_dir),
        "description": synthesize_short_description(skill_dir),
        "repo_dir": STABLE_REPO_DIR,
        "files": files,
    }
    _with_digests(entry, skill_dir)
    _with_commands(entry, skill_dir)
    _with_project_files(entry, skill_dir)
    return skill_dir.name, entry


# Experimental skills have a looser contract than stable: no agents/openai.yaml
# required and no shared-asset sync. Description comes from SKILL.md frontmatter
# verbatim (including "Use when..." triggers).
def _build_experimental_entry(skill_dir: Path) -> tuple[str, dict]:
    files = sorted(str(f.relative_to(skill_dir)) for f in iter_skill_files(skill_dir))

    entry = {
        "version": extract_version_from_skill(skill_dir),
        "description": extract_description_from_skill(skill_dir),
        "repo_dir": EXPERIMENTAL_REPO_DIR,
        "files": files,
    }
    _with_digests(entry, skill_dir)
    _with_commands(entry, skill_dir)
    _with_project_files(entry, skill_dir)
    return skill_dir.name, entry


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def serialize_manifest(manifest: dict) -> str:
    """Render manifest as its canonical on-disk form.

    `sort_keys=True` makes the skills map and each entry's keys alphabetical
    (the `files` arrays are already sorted at generation time). Validation
    requires the on-disk file to byte-equal this output — drift, hand-edits,
    or unsorted insertions all fail the check.
    """
    return json.dumps(manifest, indent=2, sort_keys=True) + "\n"


def _is_safe_manifest_path(path: str) -> bool:
    path = _norm_rel_path(path)
    rel = Path(path)
    return bool(path) and not rel.is_absolute() and ".." not in rel.parts


def check_manifest_file_references(repo_root: Path) -> list[str]:
    """Validate that a committed manifest cannot point the CLI at 404s.

    The publish repo can carry a generated manifest between releases while
    source skills change on main. The CLI's files-channel installer reads that
    committed manifest directly, so validate every advertised skill directory
    and file before CI's dry-run regeneration masks stale entries.
    """
    manifest_path = repo_root / "manifest.json"
    if not manifest_path.exists():
        return []

    try:
        manifest = json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc:
        return [f"manifest.json is not valid JSON: {exc}"]

    skills = manifest.get("skills")
    if not isinstance(skills, dict):
        return ['manifest.json "skills" must be an object.']

    errors: list[str] = []
    rules_rel = manifest.get("catalog_rules")
    if rules_rel is not None:
        if not isinstance(rules_rel, str) or not _is_safe_manifest_path(rules_rel):
            errors.append(
                f"manifest.json catalog_rules {rules_rel!r} is not a safe relative path."
            )
        elif not (repo_root / _norm_rel_path(rules_rel)).is_file():
            errors.append(
                f"manifest.json catalog_rules names '{rules_rel}', but that file "
                "does not exist. Regenerate manifest.json or restore the file."
            )

    for name, entry in sorted(skills.items()):
        if not isinstance(entry, dict):
            errors.append(f'manifest.json skills["{name}"] must be an object.')
            continue

        repo_dir = entry.get("repo_dir")
        if not isinstance(repo_dir, str):
            errors.append(
                f'manifest.json skills["{name}"].repo_dir must be a string.'
            )
            continue

        repo_dir = _norm_rel_path(repo_dir)
        if repo_dir not in {STABLE_REPO_DIR, EXPERIMENTAL_REPO_DIR}:
            errors.append(
                f'manifest.json skills["{name}"].repo_dir is {repo_dir!r}; '
                f"expected {STABLE_REPO_DIR!r} or {EXPERIMENTAL_REPO_DIR!r}."
            )
            continue

        if not _is_safe_manifest_path(name) or Path(name).name != name:
            errors.append(
                f"manifest.json skill name {name!r} is not a safe directory name."
            )
            continue

        if "commands" in entry and cli_command_groups_error(entry["commands"]) is not None:
            errors.append(
                f'manifest.json skills["{name}"].commands must be a list of '
                "unique lowercase command paths."
            )
        if "project_files" in entry:
            reason = project_files_error(entry["project_files"])
            if reason is not None:
                errors.append(f'manifest.json skills["{name}"].project_files {reason}')

        skill_root = repo_root / repo_dir / name
        if not skill_root.is_dir():
            errors.append(
                f"manifest.json lists skill '{name}' at {repo_dir}/{name}, "
                "but that directory does not exist. Regenerate manifest.json "
                "or restore the skill."
            )
            continue

        files = entry.get("files")
        if not isinstance(files, list):
            errors.append(f'manifest.json skills["{name}"].files must be an array.')
            continue

        for file_rel in files:
            if not isinstance(file_rel, str) or not _is_safe_manifest_path(file_rel):
                errors.append(
                    f"manifest.json lists unsafe file path {file_rel!r} "
                    f"for skill '{name}'."
                )
                continue

            file_rel = _norm_rel_path(file_rel)
            if not (skill_root / file_rel).is_file():
                errors.append(
                    f"manifest.json lists file '{file_rel}' for skill '{name}', "
                    f"but {repo_dir}/{name}/{file_rel} does not exist. "
                    "Regenerate manifest.json or restore the file."
                )

    return errors


def validate_manifest(repo_root: Path) -> bool:
    """Validate that manifest.json is up to date AND in canonical sorted form."""
    manifest_path = repo_root / "manifest.json"

    if not manifest_path.exists():
        print("ERROR: manifest.json does not exist", file=sys.stderr)
        return False

    reference_errors = check_manifest_file_references(repo_root)
    if reference_errors:
        print(
            "ERROR: manifest.json points at missing or invalid skill files:",
            file=sys.stderr,
        )
        for err in reference_errors:
            print(f"  - {err}", file=sys.stderr)
        return False

    current_text = manifest_path.read_text()
    current_manifest = json.loads(current_text)
    try:
        expected_manifest = generate_manifest(repo_root)
    except ValueError as exc:
        print(f"ERROR: cannot generate manifest.json: {exc}", file=sys.stderr)
        return False

    if current_manifest != expected_manifest:
        print("ERROR: manifest.json content is out of date", file=sys.stderr)
        print("\nExpected:", file=sys.stderr)
        print(serialize_manifest(expected_manifest), file=sys.stderr)
        print("\nActual:", file=sys.stderr)
        print(serialize_manifest(current_manifest), file=sys.stderr)
        return False

    if current_text != serialize_manifest(current_manifest):
        print(
            "ERROR: manifest.json is not in canonical sorted form. "
            "Keys must be alphabetical at every level.",
            file=sys.stderr,
        )
        return False

    return True
