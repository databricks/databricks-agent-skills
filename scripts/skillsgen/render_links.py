"""Render the links of a tree of skills for a channel that serves files as they are.

The public repository and the plugin bundles are copies of skill folders laid side by side, so a
reader follows a link from the file it is in. Skill sources may link in forms that only work
after rendering (a `skill://` link, a path from the skill root); `render_skill_links` rewrites
them in place with the `filesystem` profile of `links.py`, which also labels cross-skill links
with the skill and file they point at. Rendering is idempotent.

`check_rendered_skill_links` (validators.py) is the gate for the result.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from skillsgen import links
from skillsgen.discovery import iter_all_skill_dirs


def render_skill_links(
    root: Path,
    profile: links.Profile = links.Profile.FILESYSTEM,
    *,
    partial: bool = False,
    excluded: Mapping[str, str] | None = None,
) -> list[str]:
    """Rewrite the Markdown links of every skill under `root/skills` and `root/experimental` in place.

    With `partial=True`, `root` holds only the skills a channel selected, so a link to another
    skill reads as a plain mention. Otherwise `root` is the whole repository: a link to a skill
    that is not in it is a mistake, and is left for the gate to report. For a partial tree,
    `excluded` maps the other skills of the source to their tier, so only a link to one of those
    reads as a mention and a link to a name that exists nowhere is still reported. Plain paths are
    read as a filesystem reads them. Returns the changed files' paths relative to `root`, sorted.
    Bytes are kept as they are (line endings included) in a file with no link to rewrite.
    """
    catalog = links.SkillCatalog.from_directories(root / "skills", root / "experimental")
    if partial:
        catalog = catalog.with_included(catalog.skills, excluded)
    changed: list[str] = []
    for skill_dir in iter_all_skill_dirs(root):
        if skill_dir.is_symlink():
            continue
        for path in sorted(skill_dir.rglob("*.md")):
            if path.is_symlink() or not path.is_file():
                continue
            original = path.read_bytes().decode("utf-8")
            rendered = links.render_markdown(
                original,
                source_skill=skill_dir.name,
                source_file=path.relative_to(skill_dir).as_posix(),
                profile=profile,
                catalog=catalog,
                prefer_file_relative=True,
            )
            if rendered != original:
                path.write_bytes(rendered.encode("utf-8"))
                changed.append(path.relative_to(root).as_posix())
    return changed
