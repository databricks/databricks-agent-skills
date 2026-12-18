"""Skill link parsing, resolution, rendering and linting.

Skill text links to other files and other skills with plain Markdown links.
Different readers resolve those links differently: a local filesystem resolves
them from the containing file, while skill servers resolve paths from the skill
root and reject `..`. This module is the one place that understands every form
a link can take, so the authoring checks and every channel renderer agree.

The target forms are:

- same-skill link: the path from the skill root, e.g. `references/guide.md#setup`;
- cross-skill link: `skill://databricks.com/<skill>/<path-from-skill-root>[#anchor]`,
  with `.../SKILL.md` for a whole skill.

The resolver accepts them next to the forms skill sources are written in today. Source
validation (validators.py) still requires those, and rejects the target forms, until the
copies that are served as they are get their links rendered at publish time:

- a path relative to the containing file (`b.md` inside `references/a.md`);
- `..` paths inside one skill (`../SKILL.md`);
- `../<other-skill>/<path>` for another skill, resolved against the source
  layout (`skills/<skill>/...` or `experimental/<skill>/...`).

Public API (everything else is private):

- `extract_links`, `find_unsupported_forms`, `find_inline_code_spans`,
  `extract_headings`, `heading_for_anchor`, `slugify_heading`: CommonMark-aware
  scanning that skips frontmatter, fenced code, inline code and HTML comments.
- `SkillAddress`, `LinkKind`, `ResolvedLink`, `resolve_link`: the canonical
  address of a link target and its classification.
- `SkillCatalog`: the skills, files, tiers and headings a channel contains.
- `Profile`, `render_markdown`, `render_link`: per-channel rendering.
- `LinkIssue`, `lint_markdown`: the checks that fail a build.

Stdlib only; keep it that way, the module ships in the public repository.
"""

from __future__ import annotations

import copy
import html
import os
import posixpath
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from urllib.parse import quote, unquote

CANONICAL_NAMESPACE = "databricks.com"
SKILL_URI_SCHEME = "skill"
SKILL_ENTRY_FILE = "SKILL.md"

TIER_STABLE = "stable"
TIER_EXPERIMENTAL = "experimental"

# Directory that holds the skills of each tier in the source layout. Legacy
# `../<skill>/...` links resolve against it.
_TIER_DIRS = {TIER_STABLE: "skills", TIER_EXPERIMENTAL: "experimental"}
_DIR_TIERS = {directory: tier for tier, directory in _TIER_DIRS.items()}

# Lint issue codes.
ISSUE_DANGLING_FILE = "dangling_file"
ISSUE_DANGLING_SKILL = "dangling_skill"
ISSUE_DANGLING_ANCHOR = "dangling_anchor"
ISSUE_INVALID_LINK = "invalid_link"
ISSUE_STABLE_LINKS_TO_EXPERIMENTAL = "stable_links_to_experimental"
ISSUE_UNSUPPORTED_FORM = "unsupported_link_form"
ISSUE_AMBIGUOUS_LINK = "ambiguous_link"


# ---------------------------------------------------------------------------
# Markdown scanning
# ---------------------------------------------------------------------------

# A fence opener may sit inside a blockquote or after a list marker, and list
# items indent their fences by any amount, so leading whitespace is not limited.
_FENCE_OPEN_RE = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?(`{3,}|~{3,})(.*)$"
)
_FENCE_CLOSE_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*(`{3,}|~{3,})[ \t]*$")
_BLANK_LINE_RE = re.compile(r"\n[ \t\r]*\n")
_BACKTICK_RUN_RE = re.compile(r"`+")
_HTML_ANCHOR_RE = re.compile(r"<a\s[^>\n]{0,1024}\bhref\b", re.IGNORECASE)
_REFERENCE_DEFINITION_RE = re.compile(r"^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*\S", re.MULTILINE)
_HTML_ID_RE = re.compile(
    r"<a\s[^>]{0,1024}?\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE
)
_SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_BLOCKQUOTE_PREFIX_RE = re.compile(r"^[ \t]*>")
_ATX_HEADING_RE = re.compile(r"^(?:[ \t]*>)* {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")


@dataclass(frozen=True)
class Link:
    """One inline Markdown link or image, with positions for in-place rewrites.

    `start`/`end` and every `*_start`/`*_end` are offsets into the scanned
    text, `line` and `column` are 1-based and point at the first character of
    the construct (the `!` of an image).
    """

    line: int
    column: int
    start: int
    end: int
    label: str
    label_start: int
    label_end: int
    destination: str
    destination_start: int
    destination_end: int
    title: str | None
    is_image: bool


@dataclass(frozen=True)
class UnsupportedForm:
    """A link form the renderers do not rewrite, so authors must not use it."""

    kind: str
    line: int
    column: int
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class CodeSpan:
    """An inline code span outside fences, frontmatter and HTML comments."""

    line: int
    column: int
    start: int
    end: int
    content: str


@dataclass(frozen=True)
class Heading:
    """An ATX heading: its plain text and its GitHub-style anchor slug."""

    level: int
    text: str
    slug: str
    line: int


class _Scan:
    """Which parts of a document are not prose, found in one pass."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.hidden = bytearray(len(text))
        self.code_masked = bytearray(len(text))
        self.code_spans: list[tuple[int, int]] = []
        self.line_starts = [0]
        for match in re.finditer(r"\n", text):
            self.line_starts.append(match.end())
        self._mask_blocks()

    def line_col(self, offset: int) -> tuple[int, int]:
        index = bisect_right(self.line_starts, offset) - 1
        return index + 1, offset - self.line_starts[index] + 1

    def _line_end(self, index: int) -> int:
        if index + 1 < len(self.line_starts):
            return self.line_starts[index + 1]
        return len(self.text)

    def _mask_blocks(self) -> None:
        """Hide frontmatter, fenced code, inline code and HTML comments, left to right.

        Each construct is decided where it starts, so a fence inside a comment, a comment
        marker inside a code span, and a comment that ends mid-line all read as CommonMark does.
        """
        text = self.text
        size = len(text)
        i = 0
        if text.startswith("---") and text[:text.find("\n")].rstrip() == "---":
            for probe in range(1, len(self.line_starts)):
                line = text[self.line_starts[probe]:self._line_end(probe)]
                if line.rstrip() in ("---", "..."):
                    i = self._line_end(probe)
                    self._hide(0, i)
                    break
        fence_openers = [
            line_start
            for index, line_start in enumerate(self.line_starts)
            if self._fence_opener(index) is not None
        ]
        while i < size:
            if i == 0 or text[i - 1] == "\n":
                index = bisect_right(self.line_starts, i) - 1
                opener = self._fence_opener(index)
                if opener is not None:
                    i = self._hide_fence(index, opener)
                    continue
            i = self._scan_line(i, fence_openers)

    def _fence_opener(self, index: int) -> str | None:
        """The fence marker (backticks or tildes) that the line opens, or None."""
        line = self.text[self.line_starts[index]:self._line_end(index)].rstrip("\r\n")
        opener = _FENCE_OPEN_RE.match(line)
        if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
            return opener.group(1)
        return None

    def _hide_fence(self, index: int, fence: str) -> int:
        """Hide the fenced block that opens on line `index`; return the offset after it."""
        text = self.text
        line_count = len(self.line_starts)
        in_quote = _BLOCKQUOTE_PREFIX_RE.match(text[self.line_starts[index]:self._line_end(index)]) is not None
        close = index + 1
        while close < line_count:
            candidate = text[self.line_starts[close]:self._line_end(close)].rstrip("\r\n")
            if in_quote and not _BLOCKQUOTE_PREFIX_RE.match(candidate):
                # A fence opened in a block quote ends where the quote does.
                close -= 1
                break
            closer = _FENCE_CLOSE_RE.match(candidate)
            if closer and closer.group(1)[0] == fence[0] and len(closer.group(1)) >= len(fence):
                break
            close += 1
        end = self._line_end(close) if close < line_count else len(text)
        self._hide(self.line_starts[index], end)
        return end

    def _hide(self, start: int, end: int) -> None:
        for mask in (self.hidden, self.code_masked):
            mask[start:end] = b"\x01" * (end - start)

    def _scan_line(self, i: int, fence_openers: list[int]) -> int:
        """Mask the code spans and comments from `i` to the end of the line.

        A span or a comment may run past the line; the offset after what was masked is
        returned, which is at least the start of the next line.
        """
        text = self.text
        size = len(text)
        while i < size:
            char = text[i]
            if char == "\n":
                return i + 1
            if char == "\\":
                i += 2
                continue
            if char == "`":
                run = _BACKTICK_RUN_RE.match(text, i)
                assert run is not None
                width = run.end() - i
                # A span ends at a blank line, a fence that interrupts the paragraph, or the cap.
                limit = min(size, run.end() + _MAX_CODE_SPAN_CHARS)
                blank = _BLANK_LINE_RE.search(text, run.end(), limit)
                if blank:
                    limit = blank.start()
                position = bisect_right(fence_openers, run.end())
                if position < len(fence_openers):
                    limit = min(limit, fence_openers[position])
                close = None
                for candidate in _BACKTICK_RUN_RE.finditer(text, run.end(), limit):
                    if candidate.end() - candidate.start() == width:
                        close = candidate
                        break
                if close is None:
                    i = run.end()
                    continue
                self.code_masked[i:close.end()] = b"\x01" * (close.end() - i)
                self.code_spans.append((i, close.end()))
                i = close.end()
                continue
            if text.startswith("<!--", i):
                found = text.find("-->", i + 4)
                stop = size if found < 0 else found + 3
                self._hide(i, stop)
                i = stop
                continue
            i += 1
        return i


def _is_escaped(text: str, offset: int) -> bool:
    count = 0
    probe = offset - 1
    while probe >= 0 and text[probe] == "\\":
        count += 1
        probe -= 1
    return count % 2 == 1


def _bracket_matches(scan: _Scan) -> dict[int, int]:
    """The offset of the `]` that closes each `[` of the prose, found in one pass."""
    text = scan.text
    matches: dict[int, int] = {}
    stack: list[int] = []
    i = 0
    size = len(text)
    while i < size:
        if scan.code_masked[i]:
            i += 1
            continue
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == "[":
            stack.append(i)
        elif char == "]" and stack:
            matches[stack.pop()] = i
        i += 1
    return matches


def _parse_link(
    scan: _Scan, open_bracket: int, skip: bytearray, matches: dict[int, int]
) -> Link | None:
    """Parse `[label](destination "title")` starting at `open_bracket`."""
    text = scan.text
    size = len(text)
    i = matches.get(open_bracket, -1)
    if i < 0 or i - open_bracket > _MAX_LABEL_CHARS:
        return None
    label_end = i
    label = text[open_bracket + 1:label_end]
    if _BLANK_LINE_RE.search(label):
        return None
    if label_end + 1 >= size or text[label_end + 1] != "(":
        return None

    i = label_end + 2
    limit = min(size, label_end + 2 + _MAX_DESTINATION_CHARS)
    while i < limit and text[i] in " \t\n":
        i += 1
    destination_start = i
    if i < limit and text[i] == "<":
        close = i + 1
        while close < limit and text[close] not in ">\n<":
            if text[close] == "\\":
                close += 1
            close += 1
        if close >= limit or text[close] != ">":
            return None
        destination = text[i + 1:close]
        i = close + 1
    else:
        parens = 0
        while i < limit and text[i] not in " \t\n":
            char = text[i]
            if char == "\\":
                i += 2
                continue
            if char == "(":
                parens += 1
            elif char == ")":
                if parens == 0:
                    break
                parens -= 1
            i += 1
        destination = text[destination_start:i]
    destination_end = i

    while i < limit and text[i] in " \t\n":
        i += 1
    title: str | None = None
    if i < limit and text[i] in "\"'(" and i > destination_end:
        opener = text[i]
        closer = ")" if opener == "(" else opener
        j = i + 1
        while j < limit and text[j] != closer:
            if text[j] == "\\":
                j += 1
            j += 1
        if j >= limit:
            return None
        title = text[i + 1:j]
        i = j + 1
        while i < limit and text[i] in " \t\n":
            i += 1
    if i >= size or text[i] != ")":
        return None

    is_image = open_bracket > 0 and text[open_bracket - 1] == "!" and not _is_escaped(
        text, open_bracket - 1
    )
    start = open_bracket - 1 if is_image else open_bracket
    end = i + 1
    skip[destination_start:end] = b"\x01" * (end - destination_start)
    line, column = scan.line_col(start)
    return Link(
        line=line,
        column=column,
        start=start,
        end=end,
        label=label,
        label_start=open_bracket + 1,
        label_end=label_end,
        destination=destination,
        destination_start=destination_start,
        destination_end=destination_end,
        title=title,
        is_image=is_image,
    )


def extract_links(text: str) -> list[Link]:
    """Return every inline link and image outside code, comments and frontmatter.

    Reference-style links, autolinks and HTML anchors are not returned; see
    `find_unsupported_forms` for the ones authors must not write. A link nested
    in another link's label (a badge image inside a link) is returned too.
    """
    return _extract_links(_Scan(text))


def _extract_links(scan: _Scan) -> list[Link]:
    links: list[Link] = []
    skip = bytearray(len(scan.text))
    matches = _bracket_matches(scan)
    offset = scan.text.find("[")
    while offset >= 0:
        if not scan.code_masked[offset] and not skip[offset] and not _is_escaped(scan.text, offset):
            link = _parse_link(scan, offset, skip, matches)
            if link is not None:
                links.append(link)
        offset = scan.text.find("[", offset + 1)
    return links


def find_unsupported_forms(text: str) -> list[UnsupportedForm]:
    """Return link forms that no renderer rewrites: titled links, reference
    definitions and `<a href>` anchors."""
    scan = _Scan(text)
    found: list[UnsupportedForm] = []
    for link in _extract_links(scan):
        if link.title is not None:
            found.append(_unsupported(scan, "titled-link", link.start, link.end))
    for match in _REFERENCE_DEFINITION_RE.finditer(text):
        if not scan.hidden[match.start()] and not scan.code_masked[match.start()]:
            found.append(_unsupported(scan, "reference-definition", match.start(), match.end()))
    for match in _HTML_ANCHOR_RE.finditer(text):
        if not scan.code_masked[match.start()]:
            found.append(_unsupported(scan, "html-anchor", match.start(), match.end()))
    found.sort(key=lambda form: form.start)
    return found


def _unsupported(scan: _Scan, kind: str, start: int, end: int) -> UnsupportedForm:
    line, column = scan.line_col(start)
    return UnsupportedForm(kind, line, column, start, end, scan.text[start:end])


def find_inline_code_spans(text: str) -> list[CodeSpan]:
    """Return inline code spans that sit in prose (not fenced, not commented)."""
    scan = _Scan(text)
    spans: list[CodeSpan] = []
    for start, end in scan.code_spans:
        line, column = scan.line_col(start)
        run = _BACKTICK_RUN_RE.match(text, start)
        assert run is not None
        size = run.end() - start
        spans.append(CodeSpan(line, column, start, end, text[start + size:end - size]))
    return spans


# ---------------------------------------------------------------------------
# Headings and anchors
# ---------------------------------------------------------------------------


_MAX_HEADING_CHARS = 500
# A link label longer than this is not a label; the bound keeps a run of unclosed brackets linear.
_MAX_LABEL_CHARS = 1000
# A code span longer than this is not one; the bound keeps unmatched backtick runs cheap.
_MAX_CODE_SPAN_CHARS = 4000
# The same bound for a link's destination and title.
_MAX_DESTINATION_CHARS = 500


def _plain_heading_text(raw: str) -> str:
    """Reduce heading Markdown to the text a renderer shows (GitHub's input to slugs)."""
    # The regexes below backtrack on adversarial input, and no real heading is this long.
    text = re.sub(r"[ \t]+#+[ \t]*$", "", raw[:_MAX_HEADING_CHARS]).strip()
    # Code span text is literal: set it aside so the markup regexes below leave it alone.
    code_spans: list[str] = []

    def set_aside(match: re.Match[str]) -> str:
        code_spans.append(match.group(2))
        return f"\x00{len(code_spans) - 1}\x00"

    text = re.sub(r"(`+)(.+?)\1", set_aside, text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"(\*+)(\S(?:.*?\S)?)\1", r"\2", text)
    text = re.sub(r"(?<![\w])(_+)(\S(?:.*?\S)?)\1(?![\w])", r"\2", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>])", r"\1", text)
    text = html.unescape(text)
    text = re.sub(r"\x00(\d+)\x00", lambda match: code_spans[int(match.group(1))], text)
    return text.strip()


def slugify_heading(text: str) -> str:
    """GitHub's anchor slug for heading text, before duplicate numbering."""
    kept = []
    for char in text.lower():
        category = unicodedata.category(char)
        if char in "- " or category[0] in "LMN" or category == "Pc":
            kept.append(char)
    return "".join(kept).replace(" ", "-")


def extract_headings(text: str) -> list[Heading]:
    """Return the ATX headings of a document with GitHub-style unique slugs.

    Setext headings (`Title` over `=====`) are not recognized; skill sources
    use ATX headings.
    """
    scan = _Scan(text)
    headings: list[Heading] = []
    seen: dict[str, int] = {}
    for index, line_start in enumerate(scan.line_starts):
        if scan.hidden[line_start] if line_start < len(text) else True:
            continue
        line = text[line_start:scan._line_end(index)].rstrip("\r\n")
        match = _ATX_HEADING_RE.match(line)
        if not match:
            continue
        plain = _plain_heading_text(match.group(2) or "")
        base = slugify_heading(plain)
        slug = base
        while slug in seen:
            seen[base] = seen.get(base, 0) + 1
            slug = f"{base}-{seen[base]}"
        seen.setdefault(slug, 0)
        headings.append(Heading(len(match.group(1)), plain, slug, index + 1))
    # An explicit `<a id="x">` or `<a name="x">` is an anchor too (level 0: it is no heading).
    for match in _HTML_ID_RE.finditer(text):
        if not scan.code_masked[match.start()]:
            line, _column = scan.line_col(match.start())
            # No heading text: the anchor names a place, not a section a reader can look for.
            headings.append(Heading(0, "", match.group(1), line))
    return headings


def heading_for_anchor(headings: Sequence[Heading], anchor: str) -> Heading | None:
    """Return the heading an `#anchor` points at, or None when it dangles."""
    wanted = unquote(anchor)
    for heading in headings:
        if heading.slug == wanted:
            return heading
    return None


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

HeadingLoader = Callable[[str, str], "Sequence[Heading] | None"]


class SkillCatalog:
    """The skills a link can point at: their files, tiers and headings.

    `included` names the skills present in the channel being rendered; links to
    any other skill degrade to a plain-text mention. `None` means every skill
    is present. `shipped` lists, per skill, the files the channel really serves
    (a channel may drop some files of a skill it includes); links to a file or
    folder outside it degrade the same way. `None` means every file is served.
    """

    def __init__(
        self,
        files: Mapping[str, Iterable[str]],
        *,
        tiers: Mapping[str, str] | None = None,
        included: Iterable[str] | None = None,
        headings: HeadingLoader | None = None,
        shipped: Mapping[str, Iterable[str]] | None = None,
    ) -> None:
        self._shipped = (
            None if shipped is None else {skill: frozenset(paths) for skill, paths in shipped.items()}
        )
        self._files = {skill: frozenset(paths) for skill, paths in files.items()}
        self._tiers = dict(tiers or {})
        self._included = None if included is None else frozenset(included)
        self._heading_loader = headings
        self._unknown_skills_are_mistakes = False
        self._directories: dict[str, frozenset[str]] = {}
        for skill, paths in self._files.items():
            directories: set[str] = set()
            for path in paths:
                parent = posixpath.dirname(path)
                while parent:
                    directories.add(parent)
                    parent = posixpath.dirname(parent)
            self._directories[skill] = frozenset(directories)

    @classmethod
    def from_directories(
        cls,
        stable_dir: Path,
        experimental_dir: Path | None = None,
        *,
        included: Iterable[str] | None = None,
        duplicates: list[str] | None = None,
    ) -> SkillCatalog:
        """Index skill folders (those holding a SKILL.md) under the two tier directories.

        A skill in both tiers raises ValueError, or, when `duplicates` is given, adds its message
        to that list and keeps the stable one, so a caller can report it and go on.
        """
        files: dict[str, list[str]] = {}
        tiers: dict[str, str] = {}
        roots: dict[str, Path] = {}
        for tier, parent in ((TIER_STABLE, stable_dir), (TIER_EXPERIMENTAL, experimental_dir)):
            if parent is None or not parent.is_dir():
                continue
            for skill_dir in sorted(parent.iterdir()):
                if skill_dir.is_symlink() or not (skill_dir / SKILL_ENTRY_FILE).is_file():
                    continue
                paths = []
                for dirpath, _dirnames, filenames in os.walk(skill_dir):
                    for filename in filenames:
                        full = Path(dirpath) / filename
                        # A symlink could point outside the skill, and its heading text would be
                        # read into rendered output, so only regular files are indexed.
                        if full.is_symlink():
                            continue
                        paths.append(full.relative_to(skill_dir).as_posix())
                if skill_dir.name in files:
                    message = (
                        f"skill '{skill_dir.name}' is in both {_TIER_DIRS[TIER_STABLE]}/ and "
                        f"{_TIER_DIRS[TIER_EXPERIMENTAL]}/; a skill lives in one place"
                    )
                    if duplicates is None:
                        raise ValueError(message)
                    duplicates.append(message)
                    continue
                files[skill_dir.name] = paths
                tiers[skill_dir.name] = tier
                roots[skill_dir.name] = skill_dir
        cache: dict[tuple[str, str], Sequence[Heading] | None] = {}

        def load_headings(skill: str, path: str) -> Sequence[Heading] | None:
            key = (skill, path)
            if key not in cache:
                full = roots[skill] / path if skill in roots and path in files[skill] else None
                if full is None or not path.endswith(".md") or not full.is_file():
                    cache[key] = None
                else:
                    cache[key] = extract_headings(full.read_text(encoding="utf-8"))
            return cache[key]

        return cls(files, tiers=tiers, included=included, headings=load_headings)

    @property
    def skills(self) -> frozenset[str]:
        return frozenset(self._files)

    def with_included(
        self, included: Iterable[str], excluded: Mapping[str, str] | None = None
    ) -> SkillCatalog:
        """A catalog of the same skills in which only `included` are present in the channel.

        `excluded` maps the names of other skills that exist in the source (but are not in this
        catalog's tree) to their tier, so a link to one reads as "not included here" while a link
        to a name that exists nowhere is still unknown.
        """
        clone = copy.copy(self)
        clone._included = frozenset(included)
        if excluded is not None:
            clone._files = {**self._files, **{name: frozenset({SKILL_ENTRY_FILE}) for name in excluded}}
            clone._tiers = {**self._tiers, **excluded}
            clone._unknown_skills_are_mistakes = True
        return clone

    @property
    def unknown_skills_are_mistakes(self) -> bool:
        """Whether a link to a skill this catalog does not know is a mistake, not a left-out skill."""
        return self._unknown_skills_are_mistakes

    def has_skill(self, skill: str) -> bool:
        return skill in self._files

    def file_exists(self, skill: str, path: str) -> bool:
        return path in self._files.get(skill, frozenset())

    def is_directory(self, skill: str, path: str) -> bool:
        return path in self._directories.get(skill, frozenset())

    def tier(self, skill: str) -> str:
        return self._tiers.get(skill, TIER_STABLE)

    def is_included(self, skill: str) -> bool:
        return self._included is None or skill in self._included

    def is_shipped(self, skill: str, path: str, *, folder: bool = False) -> bool:
        """Whether the channel serves the file (or, for a folder, anything below it)."""
        if self._shipped is None:
            return True
        paths = self._shipped.get(skill, frozenset())
        if folder:
            return any(candidate.startswith(path + "/") for candidate in paths)
        return path in paths

    def headings(self, skill: str, path: str) -> Sequence[Heading] | None:
        if self._heading_loader is None:
            return None
        return self._heading_loader(skill, path)


# ---------------------------------------------------------------------------
# Addresses and resolution
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SkillAddress:
    """The canonical address of a skill file: `skill://<namespace>/<skill>/<path>#<anchor>`.

    `path` is relative to the skill root with no leading or trailing slash;
    `SKILL.md` for a whole skill.
    """

    namespace: str
    skill: str
    path: str
    anchor: str = ""

    @property
    def uri(self) -> str:
        base = self.resource_uri
        return f"{base}#{self.anchor}" if self.anchor else base

    @property
    def resource_uri(self) -> str:
        """The URI without its fragment, as skill servers list resources."""
        # Path segments are percent-encoded, so `a#b.md` stays one file name in a URI.
        return f"{SKILL_URI_SCHEME}://{self.namespace}/{self.skill}/{quote(self.path, safe='/')}"

    def without_anchor(self) -> SkillAddress:
        return SkillAddress(self.namespace, self.skill, self.path)


class LinkKind(str, Enum):
    SAME_SKILL_FILE = "same-skill-file"
    CROSS_SKILL_FILE = "cross-skill-file"
    WHOLE_SKILL = "whole-skill"
    FOLDER = "folder"
    EXTERNAL = "external"
    ANCHOR_ONLY = "anchor-only"
    INVALID = "invalid"


@dataclass(frozen=True)
class ResolvedLink:
    """A link destination, classified.

    `address` is set for every kind except EXTERNAL and INVALID; for ANCHOR_ONLY
    it names the source file. `cross_skill` is true when the target is in another
    skill (file, whole skill or folder). `reason` explains an INVALID link.
    """

    kind: LinkKind
    destination: str
    address: SkillAddress | None = None
    cross_skill: bool = False
    reason: str = ""


_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")


def _invalid(destination: str, reason: str) -> ResolvedLink:
    return ResolvedLink(LinkKind.INVALID, destination, reason=reason)


def _classify_target(
    destination: str,
    source_skill: str,
    skill: str,
    path: str,
    anchor: str,
    folder: bool,
    catalog: SkillCatalog | None,
) -> ResolvedLink:
    # A link to a skill's root, with or without a trailing slash, names the skill.
    names_skill_root = not path
    if names_skill_root:
        path = SKILL_ENTRY_FILE
    cross = skill != source_skill
    address = SkillAddress(CANONICAL_NAMESPACE, skill, path, anchor)
    if not names_skill_root and (
        folder or (catalog is not None and catalog.is_directory(skill, path))
    ):
        return ResolvedLink(LinkKind.FOLDER, destination, address, cross)
    if cross and path == SKILL_ENTRY_FILE:
        return ResolvedLink(LinkKind.WHOLE_SKILL, destination, address, True)
    kind = LinkKind.CROSS_SKILL_FILE if cross else LinkKind.SAME_SKILL_FILE
    return ResolvedLink(kind, destination, address, cross)


def _resolve_uri(destination: str, source_skill: str, catalog: SkillCatalog | None) -> ResolvedLink:
    rest = destination[len(SKILL_URI_SCHEME) + 3:]
    rest, _, anchor = rest.partition("#")
    authority, _, remainder = rest.partition("/")
    if authority != CANONICAL_NAMESPACE:
        return _invalid(destination, f"unsupported skill namespace '{authority}'")
    path_text = unquote(remainder)
    if "\\" in path_text or "\x00" in path_text:
        return _invalid(destination, "backslashes and NUL are not valid in a path")
    segments = [segment for segment in path_text.split("/")]
    folder = bool(segments) and segments[-1] == "" and len(segments) > 1
    segments = [segment for segment in segments if segment]
    if not segments:
        return _invalid(destination, "skill URI names no skill")
    skill, parts = segments[0], segments[1:]
    if skill in (".", "..") or any(part in (".", "..") for part in parts):
        return _invalid(destination, "skill URI contains '.' or '..' segments")
    return _classify_target(
        destination, source_skill, skill, "/".join(parts), anchor, folder, catalog
    )


def resolve_link(
    destination: str,
    source_skill: str,
    source_file: str,
    *,
    catalog: SkillCatalog | None = None,
    prefer_file_relative: bool = False,
) -> ResolvedLink:
    """Classify a link destination written in `source_file` of `source_skill`.

    `source_file` is the path from the skill root. With a `catalog`, a plain
    relative path that is ambiguous between root-relative and file-relative
    (legacy) resolves to whichever names an existing file, root first, or the
    file-relative one first with `prefer_file_relative` (how a filesystem reads
    it). Without a catalog, it is read as root-relative.
    """
    destination = destination.strip()
    if not destination:
        return _invalid(destination, "empty destination")
    if destination.startswith("#"):
        address = SkillAddress(CANONICAL_NAMESPACE, source_skill, source_file, destination[1:])
        return ResolvedLink(LinkKind.ANCHOR_ONLY, destination, address)
    scheme = _SCHEME_RE.match(destination)
    if scheme:
        name = scheme.group(1).lower()
        if name == SKILL_URI_SCHEME:
            if not destination.lower().startswith("skill://"):
                return _invalid(destination, "malformed skill URI")
            return _resolve_uri(destination, source_skill, catalog)
        if name == "file":
            return _invalid(destination, "file: URLs are not portable")
        return ResolvedLink(LinkKind.EXTERNAL, destination)
    if destination.startswith("//"):
        return ResolvedLink(LinkKind.EXTERNAL, destination)
    if destination.startswith("/"):
        return _invalid(destination, "absolute paths are not portable")

    target, _, anchor = destination.partition("#")
    # A backslash escapes ASCII punctuation in a destination (`a\_b.md` is `a_b.md`).
    target = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", target)
    target = unquote(target)
    if "\\" in target or "\x00" in target:
        return _invalid(destination, "backslashes and NUL are not valid in a path")
    folder = target.endswith("/")
    segments = [segment for segment in target.split("/") if segment not in ("", ".")]
    file_dir = posixpath.dirname(source_file)
    explicit_file_relative = ".." in segments or target.startswith("./")

    def root_relative() -> ResolvedLink:
        return _classify_target(
            destination, source_skill, source_skill, "/".join(segments), anchor, folder, catalog
        )

    def file_relative() -> ResolvedLink:
        tier = catalog.tier(source_skill) if catalog is not None else TIER_STABLE
        stack = [_TIER_DIRS[tier], source_skill]
        stack.extend(part for part in file_dir.split("/") if part)
        for segment in segments:
            if segment == "..":
                if not stack:
                    return _invalid(destination, "path escapes the skills directory")
                stack.pop()
            else:
                stack.append(segment)
        if len(stack) >= 2 and stack[0] in _DIR_TIERS:
            if (
                catalog is not None
                and catalog.has_skill(stack[1])
                and _TIER_DIRS[catalog.tier(stack[1])] != stack[0]
            ):
                return _invalid(
                    destination,
                    f"skill '{stack[1]}' is in {_TIER_DIRS[catalog.tier(stack[1])]}/, not {stack[0]}/",
                )
            return _classify_target(
                destination, source_skill, stack[1], "/".join(stack[2:]), anchor, folder, catalog
            )
        return _invalid(destination, "path escapes the skills directory")

    if explicit_file_relative:
        return file_relative()
    if not file_dir or catalog is None:
        return root_relative()
    from_root = root_relative()
    from_file = file_relative()
    first, second = (from_file, from_root) if prefer_file_relative else (from_root, from_file)
    if _target_exists(first, catalog):
        return first
    if _target_exists(second, catalog):
        return second
    return from_root


def _target_exists(resolved: ResolvedLink, catalog: SkillCatalog) -> bool:
    address = resolved.address
    if address is None:
        return False
    if resolved.kind == LinkKind.FOLDER:
        return catalog.is_directory(address.skill, address.path)
    return catalog.file_exists(address.skill, address.path)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


class Profile(str, Enum):
    """How links render for a channel."""

    FILESYSTEM = "filesystem"
    MCP_TOOLS = "mcp-tools"
    MCP_EXTENSION = "mcp-extension"


def _section_text(
    address: SkillAddress,
    catalog: SkillCatalog | None,
    own_text_headings: Sequence[Heading],
    source_skill: str,
    source_file: str,
) -> str | None:
    """The heading an address's anchor points at, or None if unknown."""
    if not address.anchor:
        return None
    if address.skill == source_skill and address.path == source_file:
        found = heading_for_anchor(own_text_headings, address.anchor)
    elif catalog is not None:
        headings = catalog.headings(address.skill, address.path)
        found = heading_for_anchor(headings, address.anchor) if headings is not None else None
    else:
        found = None
    return (found.text or None) if found is not None else None


def _filesystem_path(
    source_skill: str, source_file: str, target: SkillAddress, folder: bool,
    catalog: SkillCatalog | None,
) -> str:
    """A relative path from the containing file in the source layout to the target."""
    source_tier = catalog.tier(source_skill) if catalog is not None else TIER_STABLE
    target_tier = catalog.tier(target.skill) if catalog is not None else TIER_STABLE
    start = "/".join(
        [_TIER_DIRS[source_tier], source_skill, posixpath.dirname(source_file)]
    ).rstrip("/")
    destination = "/".join([_TIER_DIRS[target_tier], target.skill, target.path])
    relative = posixpath.relpath(destination, start)
    return relative + "/" if folder else relative


def _written_destination(path: str, anchor: str = "") -> str:
    """A link destination as Markdown writes it: `%` and `#` of the path percent-encoded, so they
    stay in the path, and angle brackets when it holds a space or a parenthesis."""
    destination = path.replace("%", "%25").replace("#", "%23")
    if anchor:
        destination += f"#{anchor}"
    if any(char in destination for char in " ()<>"):
        return f"<{destination}>"
    return destination


def _cross_skill_suffix(
    resolved: ResolvedLink, section: str | None, *, not_included: bool = False
) -> str:
    assert resolved.address is not None
    parts = [f"skill `{resolved.address.skill}`"]
    if not_included:
        parts.append("not included here")
        return f" ({', '.join(parts)})"
    if resolved.kind == LinkKind.FOLDER:
        parts.append(f"folder `{resolved.address.path}/`")
    elif resolved.kind != LinkKind.WHOLE_SKILL:
        parts.append(f"file `{resolved.address.path}`")
    if section is not None:
        parts.append(f'section "{section}"')
    return f" ({', '.join(parts)})"


def render_link(
    link: Link,
    resolved: ResolvedLink,
    profile: Profile,
    *,
    source_skill: str,
    source_file: str,
    catalog: SkillCatalog | None = None,
    own_headings: Sequence[Heading] = (),
    following: str = "",
    in_heading: bool = False,
) -> str | None:
    """Render one link for a channel, or None to leave the original text alone.

    `following` is the text right after the link: a label that is already there
    is not added again, so rendering rendered text changes nothing.

    Images, titled links, external and invalid links are never rewritten. A
    dangling `#anchor` is dropped from the non-filesystem renderings, since
    there is no heading to name; `lint_markdown` is what reports it.
    """
    if link.is_image or link.title is not None:
        return None
    kind = resolved.kind
    if kind in (LinkKind.EXTERNAL, LinkKind.INVALID):
        return None
    address = resolved.address
    assert address is not None
    label = link.label

    if kind == LinkKind.ANCHOR_ONLY:
        # The anchor names a heading of the file being read, so the link stays as written:
        # every reader can follow it, and a rewrite would only make the text longer.
        return None

    if (
        catalog is not None
        and resolved.cross_skill
        and catalog.unknown_skills_are_mistakes
        and not catalog.has_skill(address.skill)
    ):
        # Left as written, so the link check reports it.
        return None
    if catalog is not None and (
        (resolved.cross_skill and not catalog.is_included(address.skill))
        or not catalog.is_shipped(
            address.skill, address.path, folder=resolved.kind == LinkKind.FOLDER
        )
    ):
        # A label in a heading would change the heading's anchor, and so break links to it.
        if in_heading:
            return label
        if not resolved.cross_skill:
            return f"{label} (not included here)"
        return f"{label}{_cross_skill_suffix(resolved, None, not_included=True)}"

    folder = kind == LinkKind.FOLDER
    anchor = f"#{address.anchor}" if address.anchor else ""
    section = _section_text(address, catalog, own_headings, source_skill, source_file)

    if profile == Profile.FILESYSTEM:
        if resolved.cross_skill:
            path = _filesystem_path(source_skill, source_file, address, folder, catalog)
            suffix = _cross_skill_suffix(resolved, None)
            # A label in a heading would change the heading's anchor, and so break links to it.
            if in_heading or following.startswith(suffix):
                suffix = ""
        else:
            start = posixpath.dirname(source_file) or "."
            path = posixpath.relpath(address.path, start) + ("/" if folder else "")
            # A plain path is read from the skill root first; keep it explicitly file-relative
            # when the skill root holds a different file of that name.
            if (
                catalog is not None
                and start != "."
                and not path.startswith(".")
                and posixpath.normpath(path) != address.path
                and catalog.file_exists(address.skill, posixpath.normpath(path))
            ):
                path = "./" + path
            suffix = ""
        return f"[{label}]({_written_destination(path, address.anchor)}){suffix}"

    if not resolved.cross_skill:
        if folder:
            return f"{label} (folder `{address.path}/`)"
        rendered = f"[{label}]({_written_destination(address.path)})"
        return f'{rendered} (section "{section}")' if section is not None else rendered

    suffix = _cross_skill_suffix(resolved, section)
    if profile == Profile.MCP_EXTENSION and not folder:
        if following.startswith(suffix):
            suffix = ""
        return f"[{label}]({address.resource_uri}){suffix}"
    return f"{label}{suffix}"


def _is_heading_line(scan: _Scan, index: int) -> bool:
    """Whether line `index` (0-based) is an ATX heading, or the text of a setext heading."""
    text = scan.text
    line = text[scan.line_starts[index] : scan._line_end(index)].rstrip("\r\n")
    if _ATX_HEADING_RE.match(line):
        return True
    if not line.strip() or index + 1 >= len(scan.line_starts):
        return False
    below = text[scan.line_starts[index + 1] : scan._line_end(index + 1)].rstrip("\r\n")
    return _SETEXT_UNDERLINE_RE.match(below) is not None


def render_markdown(
    text: str,
    *,
    source_skill: str,
    source_file: str,
    profile: Profile,
    catalog: SkillCatalog | None = None,
    prefer_file_relative: bool = False,
) -> str:
    """Rewrite every link in `text` for a channel and return the new text.

    `prefer_file_relative` reads an ambiguous plain path as a filesystem does (see `resolve_link`).

    Text inside fenced code, inline code, HTML comments and frontmatter is
    never touched. `source_file` is the path of the file from the skill root.
    """
    scan = _Scan(text)
    own_headings = extract_headings(text)
    pieces: list[str] = []
    cursor = 0
    for link in _extract_links(scan):
        resolved = resolve_link(
            link.destination,
            source_skill,
            source_file,
            catalog=catalog,
            prefer_file_relative=prefer_file_relative,
        )
        in_heading = _is_heading_line(scan, link.line - 1)
        rendered = render_link(
            link,
            resolved,
            profile,
            source_skill=source_skill,
            source_file=source_file,
            catalog=catalog,
            own_headings=own_headings,
            following=text[link.end : link.end + 300],
            in_heading=in_heading,
        )
        if rendered is None or link.start < cursor:
            continue
        pieces.append(text[cursor:link.start])
        pieces.append(rendered)
        cursor = link.end
    pieces.append(text[cursor:])
    return "".join(pieces)


# ---------------------------------------------------------------------------
# Lint
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LinkIssue:
    """A link problem that fails a build."""

    code: str
    line: int
    column: int
    message: str


def lint_markdown(
    text: str,
    *,
    source_skill: str,
    source_file: str,
    catalog: SkillCatalog,
    check_cross_skill: bool = True,
    prefer_file_relative: bool = False,
) -> list[LinkIssue]:
    """Check every link of one file: targets, anchors, tiers and link forms.

    Pass `check_cross_skill=False` when the catalog holds only part of the
    skills (one skill staged on its own): links to other skills are then
    accepted as written instead of reported as dangling. `prefer_file_relative` reads an
    ambiguous plain path as a filesystem does (see `resolve_link`).
    """
    scan = _Scan(text)
    own_headings = extract_headings(text)
    issues: list[LinkIssue] = []

    for form in find_unsupported_forms(text):
        issues.append(
            LinkIssue(
                ISSUE_UNSUPPORTED_FORM,
                form.line,
                form.column,
                f"unsupported link form ({form.kind}): `{form.text.strip()}`. "
                "Use an inline `[label](target)` link without a title.",
            )
        )

    source_tier = catalog.tier(source_skill)
    for link in _extract_links(scan):
        resolved = resolve_link(
            link.destination,
            source_skill,
            source_file,
            catalog=catalog,
            prefer_file_relative=prefer_file_relative,
        )
        where = (link.line, link.column)
        if resolved.kind == LinkKind.EXTERNAL:
            continue
        if resolved.kind == LinkKind.INVALID:
            issues.append(
                LinkIssue(
                    ISSUE_INVALID_LINK, *where,
                    f"link '{link.destination}' is not valid: {resolved.reason}.",
                )
            )
            continue
        address = resolved.address
        assert address is not None
        if resolved.cross_skill and not check_cross_skill:
            continue
        if not prefer_file_relative and _is_ambiguous(
            link.destination, source_file, catalog, source_skill
        ):
            issues.append(
                LinkIssue(
                    ISSUE_AMBIGUOUS_LINK, *where,
                    f"link '{link.destination}' names a different file from the skill root "
                    "and from this file's folder; write the path from the skill root and "
                    "pick the file you mean.",
                )
            )

        if resolved.kind == LinkKind.ANCHOR_ONLY:
            if not address.anchor or heading_for_anchor(own_headings, address.anchor) is None:
                issues.append(_dangling_anchor(where, link.destination, "this file"))
            continue

        if not catalog.has_skill(address.skill):
            issues.append(
                LinkIssue(
                    ISSUE_DANGLING_SKILL, *where,
                    f"link '{link.destination}' names skill '{address.skill}', which does not exist.",
                )
            )
            continue
        if not _target_exists(resolved, catalog):
            issues.append(
                LinkIssue(
                    ISSUE_DANGLING_FILE, *where,
                    f"link target '{link.destination.partition('#')[0]}' does not exist.",
                )
            )
            continue
        if (
            resolved.cross_skill
            and source_tier == TIER_STABLE
            and catalog.tier(address.skill) == TIER_EXPERIMENTAL
        ):
            issues.append(
                LinkIssue(
                    ISSUE_STABLE_LINKS_TO_EXPERIMENTAL, *where,
                    f"stable skill '{source_skill}' links to experimental skill "
                    f"'{address.skill}' ('{link.destination}'); experimental skills "
                    "may be absent or change without notice.",
                )
            )
        if address.anchor and resolved.kind != LinkKind.FOLDER:
            if address.skill == source_skill and address.path == source_file:
                headings: Sequence[Heading] | None = own_headings
            else:
                headings = catalog.headings(address.skill, address.path)
            if headings is not None and heading_for_anchor(headings, address.anchor) is None:
                issues.append(
                    _dangling_anchor(where, link.destination, f"{address.skill}/{address.path}")
                )
    issues.sort(key=lambda issue: (issue.line, issue.column))
    return issues


def _is_ambiguous(
    destination: str, source_file: str, catalog: SkillCatalog, source_skill: str
) -> bool:
    """Whether a plain relative path names one file from the root and another from the file's folder."""
    file_dir = posixpath.dirname(source_file)
    target = unquote(destination.partition("#")[0])
    if not file_dir or not target or _SCHEME_RE.match(target) or target.startswith(("/", "#")):
        return False
    if ".." in target.split("/") or target.startswith("./") or "\\" in target:
        return False
    from_root = posixpath.normpath(target)
    from_file = posixpath.normpath(posixpath.join(file_dir, target))
    return (
        from_root != from_file
        and catalog.file_exists(source_skill, from_root)
        and catalog.file_exists(source_skill, from_file)
    )


def _dangling_anchor(where: tuple[int, int], destination: str, target: str) -> LinkIssue:
    return LinkIssue(
        ISSUE_DANGLING_ANCHOR, where[0], where[1],
        f"link '{destination}' points at a heading that does not exist in {target}.",
    )
