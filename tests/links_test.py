#!/usr/bin/env python3
"""Tests for skillsgen/links.py: the golden vectors and the Markdown scanner.

The golden vectors in testdata/golden-link-vectors.json are the contract shared
by every consumer of the link resolver; each one runs through all three
profiles. Stdlib-only; run with:
  python3 -m unittest discover -s tests -p "*_test.py"
"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

from skillsgen import links, render_links, validators  # noqa: E402

_VECTORS = json.loads((Path(__file__).parent / "testdata" / "golden-link-vectors.json").read_text())

_PROFILE_KEYS = {
    "filesystem": links.Profile.FILESYSTEM,
    "mcp_tools": links.Profile.MCP_TOOLS,
    "mcp_extension": links.Profile.MCP_EXTENSION,
}

_LINT_CODES = {
    "dangling_anchor": links.ISSUE_DANGLING_ANCHOR,
    "stable_links_to_experimental": links.ISSUE_STABLE_LINKS_TO_EXPERIMENTAL,
}


def _vector_catalog(vector: dict) -> links.SkillCatalog:
    """The skills a vector lives in, built only from what the vector file declares."""
    files: dict[str, set[str]] = {}

    def add(skill: str, path: str) -> None:
        files.setdefault(skill, set()).add(path)

    for skill in _VECTORS["shipped_skills"] + _VECTORS["unshipped_skills"]:
        add(skill, links.SKILL_ENTRY_FILE)
    indexed = _VECTORS["headings_index"]
    for key in indexed:
        skill, _, path = key.partition("/")
        add(skill, path)
    for each in _VECTORS["vectors"]:
        add(each["source_skill"], each["source_file"])
        address = each.get("canonical_address")
        if address:
            skill, _, path = address.split("#")[0].removeprefix(
                f"skill://{links.CANONICAL_NAMESPACE}/"
            ).partition("/")
            add(skill, path)

    def headings(skill: str, path: str):
        texts = indexed.get(f"{skill}/{path}")
        if texts is None:
            return None
        return [links.Heading(2, text, links.slugify_heading(text), 1) for text in texts]

    excluded = set(vector.get("channel_excludes", []))
    tiers = {skill: links.TIER_EXPERIMENTAL for skill in _VECTORS["unshipped_skills"]}
    return links.SkillCatalog(
        files,
        tiers=tiers,
        included=set(files) - excluded,
        headings=headings,
    )


class GoldenVectorTest(unittest.TestCase):
    def _render(self, vector: dict, markdown: str, profile: links.Profile) -> str:
        return links.render_markdown(
            markdown,
            source_skill=vector["source_skill"],
            source_file=vector["source_file"],
            profile=profile,
            catalog=_vector_catalog(vector),
        )

    def test_rendering_vectors(self):
        checked = 0
        for vector in _VECTORS["vectors"]:
            if "expected" not in vector:
                continue
            inputs = [vector["input_markdown"]]
            if "legacy_input_markdown" in vector:
                inputs.append(vector["legacy_input_markdown"])
            for markdown in inputs:
                for key, profile in _PROFILE_KEYS.items():
                    with self.subTest(vector=vector["id"], profile=key, markdown=markdown):
                        self.assertEqual(
                            self._render(vector, markdown, profile), vector["expected"][key]
                        )
                        checked += 1
        self.assertGreater(checked, 30)

    def test_canonical_addresses(self):
        for vector in _VECTORS["vectors"]:
            address = vector.get("canonical_address")
            if not address:
                continue
            inputs = [vector["input_markdown"], vector.get("legacy_input_markdown")]
            catalog = _vector_catalog(vector)
            for markdown in filter(None, inputs):
                found = links.extract_links(markdown)
                self.assertEqual(len(found), 1, vector["id"])
                resolved = links.resolve_link(
                    found[0].destination,
                    vector["source_skill"],
                    vector["source_file"],
                    catalog=catalog,
                )
                self.assertIsNotNone(resolved.address, vector["id"])
                assert resolved.address is not None
                with self.subTest(vector=vector["id"], markdown=markdown):
                    self.assertEqual(resolved.address.uri, address)

    def test_lint_vectors(self):
        checked = 0
        for vector in _VECTORS["vectors"]:
            expected = vector.get("expected_lint_error")
            if not expected:
                continue
            with self.subTest(vector=vector["id"]):
                issues = links.lint_markdown(
                    vector["input_markdown"],
                    source_skill=vector["source_skill"],
                    source_file=vector["source_file"],
                    catalog=_vector_catalog(vector),
                )
                self.assertIn(_LINT_CODES[expected], [issue.code for issue in issues])
                checked += 1
        self.assertEqual(checked, 2)

    def test_clean_vectors_lint_clean(self):
        for vector in _VECTORS["vectors"]:
            if "expected" not in vector or vector["id"] == "unshipped_skill_graceful_fallback":
                continue
            with self.subTest(vector=vector["id"]):
                issues = links.lint_markdown(
                    vector["input_markdown"],
                    source_skill=vector["source_skill"],
                    source_file=vector["source_file"],
                    catalog=_vector_catalog(vector),
                )
                self.assertEqual(issues, [])


class ScannerTest(unittest.TestCase):
    def destinations(self, text: str) -> list[str]:
        return [link.destination for link in links.extract_links(text)]

    def test_fence_closes_only_on_bare_fence_of_same_char_and_length(self):
        text = (
            "````md\n"
            "```\n"
            "[inside](a.md)\n"
            "```\n"
            "~~~~\n"
            "[still](b.md)\n"
            "````\n"
            "[outside](c.md)\n"
        )
        self.assertEqual(self.destinations(text), ["c.md"])

    def test_tilde_fence_ignores_backtick_fence_lines(self):
        text = "~~~\n```\n[in](a.md)\n~~~\n[out](b.md)\n"
        self.assertEqual(self.destinations(text), ["b.md"])

    def test_indented_fence_in_list_item(self):
        text = "- item\n\n    ```bash\n    [x](a.md)\n    ```\n\n[out](b.md)\n"
        self.assertEqual(self.destinations(text), ["b.md"])

    def test_fence_opened_on_list_marker_line(self):
        text = "- ```bash\n  [x](a.md)\n  ```\n[out](b.md)\n"
        self.assertEqual(self.destinations(text), ["b.md"])

    def test_closing_fence_with_info_string_does_not_close(self):
        text = "```\n```python\n[x](a.md)\n```\n[out](b.md)\n"
        self.assertEqual(self.destinations(text), ["b.md"])

    def test_unclosed_fence_runs_to_end(self):
        self.assertEqual(self.destinations("```\n[x](a.md)\n"), [])

    def test_inline_code_spans_skipped(self):
        text = "a `[x](a.md)` b ``[y](b.md) ` ``  [z](c.md)"
        self.assertEqual(self.destinations(text), ["c.md"])

    def test_unmatched_backtick_is_literal(self):
        self.assertEqual(self.destinations("it` [x](a.md)"), ["a.md"])

    def test_html_comments_skipped_single_and_multi_line(self):
        text = "<!-- [x](a.md) -->[y](b.md)\n<!--\n[z](c.md)\n-->\n[w](d.md)"
        self.assertEqual(self.destinations(text), ["b.md", "d.md"])

    def test_comment_marker_inside_code_span_is_literal(self):
        self.assertEqual(self.destinations("`<!--` [x](a.md)"), ["a.md"])

    def test_frontmatter_skipped_only_at_start(self):
        text = "---\nname: x\nsee: [a](a.md)\n---\n[b](b.md)\n"
        self.assertEqual(self.destinations(text), ["b.md"])
        later = "intro\n---\n[b](b.md)\n---\n"
        self.assertEqual(self.destinations(later), ["b.md"])

    def test_positions_allow_in_place_rewrite(self):
        text = "one\ntwo [label](a.md#x) end"
        (link,) = links.extract_links(text)
        self.assertEqual((link.line, link.column), (2, 5))
        self.assertEqual(text[link.start:link.end], "[label](a.md#x)")
        self.assertEqual(text[link.label_start:link.label_end], "label")
        self.assertEqual(text[link.destination_start:link.destination_end], "a.md#x")

    def test_link_forms(self):
        text = (
            "[a](<my file.md>) [b](c(1).md) [c](d.md 'title') ![img](e.png) "
            "[nested [x]](f.md) [\\]](g.md) \\[no](h.md)"
        )
        found = links.extract_links(text)
        self.assertEqual(
            [(link.destination, link.title, link.is_image) for link in found],
            [
                ("my file.md", None, False),
                ("c(1).md", None, False),
                ("d.md", "title", False),
                ("e.png", None, True),
                ("f.md", None, False),
                ("g.md", None, False),
            ],
        )

    def test_unsupported_forms(self):
        text = (
            "[t](a.md \"title\")\n[ref][r] and <a href=\"x\">y</a> and `<a href=\"z\">`\n"
            "[r]: https://example.com\n```\n[f]: https://example.com\n```\n[^1]: note\n"
        )
        kinds = [form.kind for form in links.find_unsupported_forms(text)]
        self.assertEqual(kinds, ["titled-link", "html-anchor", "reference-definition"])

    def test_inline_code_spans_reported(self):
        text = "`a.md`\n```\nfenced `b.md`\n```\n and ``c.md``"
        self.assertEqual([span.content for span in links.find_inline_code_spans(text)], ["a.md", "c.md"])


class HeadingTest(unittest.TestCase):
    def test_github_slugs_and_duplicates(self):
        text = (
            "# Title\n## SQL Warehouses\n## `Code` & *Emphasis*\n## Title\n## Title\n"
            "## [Link](x.md) text?\n```\n# not a heading\n```\n<!--\n# nor this\n-->\n"
            "####### seven\n#hashtag\n"
        )
        headings = links.extract_headings(text)
        self.assertEqual(
            [heading.slug for heading in headings],
            ["title", "sql-warehouses", "code--emphasis", "title-1", "title-2", "link-text"],
        )
        self.assertEqual(headings[2].text, "Code & Emphasis")

    def test_anchor_lookup(self):
        headings = links.extract_headings("## Filtering\n")
        found = links.heading_for_anchor(headings, "filtering")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.text, "Filtering")
        self.assertIsNone(links.heading_for_anchor(headings, "Filtering"))


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.catalog = links.SkillCatalog(
            {
                "a": {"SKILL.md", "references/x.md", "references/deep/y.md", "top.md"},
                "b": {"SKILL.md", "ref.md"},
            },
            tiers={"b": links.TIER_EXPERIMENTAL},
        )

    def resolve(self, destination: str, file: str = "references/x.md") -> links.ResolvedLink:
        return links.resolve_link(destination, "a", file, catalog=self.catalog)

    def test_kinds(self):
        cases = {
            "https://example.com": links.LinkKind.EXTERNAL,
            "mailto:me@example.com": links.LinkKind.EXTERNAL,
            "#section": links.LinkKind.ANCHOR_ONLY,
            "top.md": links.LinkKind.SAME_SKILL_FILE,
            "y.md": links.LinkKind.SAME_SKILL_FILE,
            "deep/y.md": links.LinkKind.SAME_SKILL_FILE,
            "../SKILL.md": links.LinkKind.SAME_SKILL_FILE,
            "references/deep/": links.LinkKind.FOLDER,
            "deep": links.LinkKind.FOLDER,
            "../../../experimental/b/ref.md": links.LinkKind.CROSS_SKILL_FILE,
            "../../../experimental/b/SKILL.md": links.LinkKind.WHOLE_SKILL,
            "skill://databricks.com/b/ref.md": links.LinkKind.CROSS_SKILL_FILE,
            "skill://databricks.com/b/SKILL.md#x": links.LinkKind.WHOLE_SKILL,
            "skill://databricks.com/b": links.LinkKind.WHOLE_SKILL,
            "skill://databricks.com/a/top.md": links.LinkKind.SAME_SKILL_FILE,
            "skill://other/b/ref.md": links.LinkKind.INVALID,
            "skill://databricks.com/b/../a/top.md": links.LinkKind.INVALID,
            "../../../../x.md": links.LinkKind.INVALID,
            "/etc/passwd": links.LinkKind.INVALID,
            "file:///tmp/x": links.LinkKind.INVALID,
            "": links.LinkKind.INVALID,
            "..\\..\\secret.md#h": links.LinkKind.INVALID,
        }
        for destination, kind in cases.items():
            with self.subTest(destination=destination):
                self.assertEqual(self.resolve(destination).kind, kind)

    def test_root_relative_wins_over_file_relative_when_both_exist(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "x.md", "references/x.md"}})
        resolved = links.resolve_link("x.md", "a", "references/y.md", catalog=catalog)
        self.assertEqual(resolved.address, links.SkillAddress("databricks.com", "a", "x.md"))

    def test_cross_skill_flag_and_anchor(self):
        resolved = self.resolve("skill://databricks.com/b/ref.md#part")
        self.assertTrue(resolved.cross_skill)
        assert resolved.address is not None
        self.assertEqual(resolved.address.anchor, "part")
        self.assertEqual(resolved.address.uri, "skill://databricks.com/b/ref.md#part")


class RenderTest(unittest.TestCase):
    def test_images_titled_and_external_links_untouched(self):
        text = "![i](../a.png) [t](x.md \"t\") [e](https://example.com/../x)"
        for profile in links.Profile:
            self.assertEqual(
                links.render_markdown(
                    text, source_skill="a", source_file="references/x.md", profile=profile
                ),
                text,
            )

    def test_folder_links_render_cleanly(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "references/deep/y.md"}, "b": {"SKILL.md", "d/z.md"}})
        text = "[deep](references/deep/) and [b dir](skill://databricks.com/b/d/)"
        render = lambda profile: links.render_markdown(  # noqa: E731
            text, source_skill="a", source_file="SKILL.md", profile=profile, catalog=catalog
        )
        self.assertEqual(
            render(links.Profile.FILESYSTEM),
            "[deep](references/deep/) and [b dir](../b/d/) (skill `b`, folder `d/`)",
        )
        self.assertEqual(
            render(links.Profile.MCP_TOOLS),
            "deep (folder `references/deep/`) and b dir (skill `b`, folder `d/`)",
        )

    def test_cross_skill_anchor_section(self):
        catalog = links.SkillCatalog(
            {"a": {"SKILL.md"}, "b": {"SKILL.md", "r.md"}},
            headings=lambda skill, path: links.extract_headings("## Part One\n")
            if (skill, path) == ("b", "r.md")
            else None,
        )
        text = "[r](skill://databricks.com/b/r.md#part-one)"
        got = links.render_markdown(
            text, source_skill="a", source_file="SKILL.md",
            profile=links.Profile.MCP_EXTENSION, catalog=catalog,
        )
        self.assertEqual(
            got,
            "[r](skill://databricks.com/b/r.md) (skill `b`, file `r.md`, section \"Part One\")",
        )

    def test_anchor_only_link(self):
        text = "## Setup\nSee [setup](#setup).\n"
        for profile in links.Profile:
            got = links.render_markdown(text, source_skill="a", source_file="SKILL.md", profile=profile)
            self.assertEqual(got, text, profile)

    def test_links_in_code_untouched_while_neighbors_rewrite(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "references/x.md", "references/y.md"}})
        text = "```\n[c](y.md)\n```\n[l](y.md)\n"
        got = links.render_markdown(
            text, source_skill="a", source_file="references/x.md",
            profile=links.Profile.MCP_TOOLS, catalog=catalog,
        )
        self.assertEqual(got, "```\n[c](y.md)\n```\n[l](references/y.md)\n")


class ReviewHardeningTest(unittest.TestCase):
    def test_unclosed_destinations_and_labels_stay_fast(self):
        start = time.monotonic()
        for payload in ("<a " * 30000, "[a](" * 10000, "[a](<" * 10000, '[a]("' * 10000, "[" * 40000):
            links.extract_links(payload)
            links.find_unsupported_forms(payload)
        self.assertLess(time.monotonic() - start, 20)

    def test_a_skill_root_link_names_the_skill(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md"}, "b": {"SKILL.md", "x/y.md"}})
        for destination in ("skill://databricks.com/b/", "../b/", "../b"):
            resolved = links.resolve_link(destination, "a", "SKILL.md", catalog=catalog)
            self.assertEqual(resolved.kind, links.LinkKind.WHOLE_SKILL, destination)

    def test_a_fence_inside_a_multi_line_comment_does_not_split_it(self):
        text = "<!--\n```\n[hidden](a.md)\n-->\n[shown](b.md)\n"
        self.assertEqual([link.destination for link in links.extract_links(text)], ["b.md"])
        self.assertEqual(links.extract_links("<!--\n[hidden](a.md)\n"), [])

    def test_a_comment_marker_in_a_code_span_opens_no_comment(self):
        for text in (
            "Use ``<!--`` to open.\n[a](a.md)\n",
            "Use `<!--` to open.\n[a](a.md)\n",
            "`code\n<!-- x` then\n[a](a.md)\n",
        ):
            self.assertEqual([link.destination for link in links.extract_links(text)], ["a.md"], text)

    def test_a_comment_ends_right_after_its_marker(self):
        for text in ("<!--\nx\n-->[a](a.md)\n", "Text <!-- note\nend --> [a](a.md)\n"):
            self.assertEqual([link.destination for link in links.extract_links(text)], ["a.md"], text)
        hidden = "Text <!-- note\n[no](n.md) --> [a](a.md)\n"
        self.assertEqual([link.destination for link in links.extract_links(hidden)], ["a.md"])

    def test_a_code_span_does_not_run_across_a_fence(self):
        text = "a ` b\n```\n[x](x.md)\n```\nc ` [a](a.md)\n"
        self.assertEqual([link.destination for link in links.extract_links(text)], ["a.md"])

    def test_crlf_fences_close(self):
        text = "```\r\n[hidden](a.md)\r\n```\r\n[shown](b.md)\r\n"
        self.assertEqual([link.destination for link in links.extract_links(text)], ["b.md"])

    def test_a_link_to_the_skill_root_from_a_subfolder(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "references/x.md"}})
        for destination in ("../", ".."):
            resolved = links.resolve_link(destination, "a", "references/x.md", catalog=catalog)
            self.assertEqual(resolved.kind, links.LinkKind.SAME_SKILL_FILE, destination)
            assert resolved.address is not None
            self.assertEqual(resolved.address.path, "SKILL.md")

    def test_a_skill_in_both_tiers_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tier in ("skills", "experimental"):
                (root / tier / "dup").mkdir(parents=True)
                (root / tier / "dup" / "SKILL.md").write_text("# D\n")
            with self.assertRaisesRegex(ValueError, "in both"):
                links.SkillCatalog.from_directories(root / "skills", root / "experimental")

    def test_code_span_text_is_literal_in_heading_slugs(self):
        (heading,) = links.extract_headings("## `__init__` method\n")
        self.assertEqual(heading.slug, "__init__-method")

    def test_explicit_html_anchors_count(self):
        for tag in ('<a id="custom-id"></a>', '<a class="c" name="custom-id"></a>', "<a href='#x' id='custom-id'>"):
            headings = links.extract_headings(f"{tag}\n## Title\n")
            self.assertIsNotNone(links.heading_for_anchor(headings, "custom-id"), tag)

    def test_a_link_to_an_html_anchor_names_no_section(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "b.md"}}, headings=lambda skill, path: links.extract_headings('<a id="x"></a>\n'))
        got = links.render_markdown(
            "[t](b.md#x)", source_skill="a", source_file="SKILL.md",
            profile=links.Profile.MCP_TOOLS, catalog=catalog,
        )
        self.assertEqual(got, "[t](b.md)")

    def test_spaces_and_encoded_characters_survive_every_profile(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "a#b.md", "my guide.md"}})
        for profile in links.Profile:
            got = links.render_markdown(
                "[x](a%23b.md) [y](<my guide.md>)", source_skill="a", source_file="SKILL.md",
                profile=profile, catalog=catalog,
            )
            self.assertEqual(got, "[x](a%23b.md) [y](<my guide.md>)", profile)

    def test_a_path_naming_the_wrong_tier_directory_is_invalid(self):
        catalog = links.SkillCatalog(
            {"a": {"SKILL.md"}, "foo": {"SKILL.md", "x.md"}}, tiers={"foo": links.TIER_STABLE}
        )
        resolved = links.resolve_link("../../experimental/foo/x.md", "a", "SKILL.md", catalog=catalog)
        self.assertEqual(resolved.kind, links.LinkKind.INVALID)

class DestinationAndAmbiguityTest(unittest.TestCase):
    def test_paths_with_spaces_stay_links_after_rendering(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "my guide (1).md"}})
        got = links.render_markdown(
            "[g](<my guide (1).md>)", source_skill="a", source_file="SKILL.md",
            profile=links.Profile.MCP_TOOLS, catalog=catalog,
        )
        self.assertEqual(got, "[g](<my guide (1).md>)")
        self.assertEqual(len(links.extract_links(got)), 1)

    def test_lint_flags_a_link_that_names_two_different_files(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "setup.md", "references/setup.md", "references/a.md"}})
        codes = [
            issue.code
            for issue in links.lint_markdown(
                "[s](setup.md)", source_skill="a", source_file="references/a.md", catalog=catalog
            )
        ]
        self.assertEqual(codes, [links.ISSUE_AMBIGUOUS_LINK])
        # Read as a filesystem reads it, the link is not ambiguous.
        self.assertEqual(
            links.lint_markdown(
                "[s](setup.md)", source_skill="a", source_file="references/a.md",
                catalog=catalog, prefer_file_relative=True,
            ),
            [],
        )


class PublishRenderTest(unittest.TestCase):
    def _write(self, root: Path, files: dict[str, str]) -> None:
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def test_a_link_to_an_unknown_skill_is_not_hidden_in_a_partial_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                {
                    "skills/a/SKILL.md": "# A\n\n[gone](skill://databricks.com/left-out/SKILL.md) [typo](skill://databricks.com/typo/SKILL.md)\n",
                },
            )
            render_links.render_skill_links(root, partial=True, excluded={"left-out": "stable"})
            text = (root / "skills/a/SKILL.md").read_text()
            self.assertIn("(skill `left-out`, not included here)", text)
            self.assertTrue(validators.check_rendered_skill_links(root))

    def test_an_ambiguous_plain_path_keeps_the_file_a_filesystem_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                {
                    "skills/a/SKILL.md": "# A\n",
                    "skills/a/guide.md": "# Root\n",
                    "skills/a/references/guide.md": "# Sibling\n",
                    "skills/a/references/a.md": "[g](guide.md)\n",
                },
            )
            render_links.render_skill_links(root)
            self.assertEqual((root / "skills/a/references/a.md").read_text(), "[g](./guide.md)\n")
            self.assertEqual(render_links.render_skill_links(root), [])

    def test_no_text_is_added_inside_a_heading_of_a_partial_tree_or_a_setext_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                {
                    "skills/a/SKILL.md": "# A\n\n## See [B](../b/SKILL.md)\n\nSee [C](../c/SKILL.md)\n---\n\n[x](#see-b)\n",
                    "skills/c/SKILL.md": "# C\n",
                },
            )
            render_links.render_skill_links(root, partial=True, excluded={"b": "stable"})
            text = (root / "skills/a/SKILL.md").read_text()
            self.assertIn("## See B\n", text)
            self.assertIn("See [C](../c/SKILL.md)\n---", text)
            self.assertEqual(validators.check_rendered_skill_links(root), [])

    def test_a_label_is_not_added_inside_a_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                {
                    "skills/a/SKILL.md": "# A\n\n## See [B](../b/SKILL.md)\n\n[back](#see-b)\n",
                    "skills/b/SKILL.md": "# B\n",
                },
            )
            render_links.render_skill_links(root)
            self.assertIn("## See [B](../b/SKILL.md)\n", (root / "skills/a/SKILL.md").read_text())
            self.assertEqual(validators.check_rendered_skill_links(root), [])

    def test_bundles_can_be_left_out_of_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, {"plugins/databricks/claude/skills/a/SKILL.md": "# A\n\n[x](skill://databricks.com/a/SKILL.md)\n"})
            self.assertTrue(validators.check_rendered_skill_links(root))
            self.assertEqual(validators.check_rendered_skill_links(root, bundles=False), [])


class RenderTreeTest(unittest.TestCase):
    def _tree(self, root: Path) -> None:
        for name, files in {
            "a": {
                "SKILL.md": "# A\n\nSee [guide](references/guide.md) and [core](skill://databricks.com/b/SKILL.md).\n",
                "references/guide.md": "# Guide\n\n## Part\n\nBack: [up](SKILL.md), [file](skill://databricks.com/b/x.md#part), [sib](references/other.md).\n",
                "references/other.md": "# Other\n",
            },
            "b": {"SKILL.md": "# B\n", "x.md": "# X\n\n## Part\n"},
        }.items():
            for rel, text in files.items():
                path = root / "skills" / name / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)

    def test_render_then_check_and_second_render_is_a_no_op(self):

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            self.assertTrue(validators.check_rendered_skill_links(root))
            changed = render_links.render_skill_links(root)
            self.assertEqual(changed, ["skills/a/SKILL.md", "skills/a/references/guide.md"])
            self.assertEqual(
                (root / "skills/a/SKILL.md").read_text(),
                "# A\n\nSee [guide](references/guide.md) and [core](../b/SKILL.md) (skill `b`).\n",
            )
            self.assertIn(
                "[up](../SKILL.md), [file](../../b/x.md#part) (skill `b`, file `x.md`), [sib](other.md).",
                (root / "skills/a/references/guide.md").read_text(),
            )
            self.assertEqual(validators.check_rendered_skill_links(root), [])
            self.assertEqual(render_links.render_skill_links(root), [])

    def test_a_link_to_a_missing_skill_fails_the_gate_unless_the_tree_is_partial(self):

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "skills" / "a"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("# A\n\n[gone](skill://databricks.com/nope/SKILL.md)\n")
            render_links.render_skill_links(root)
            self.assertTrue(validators.check_rendered_skill_links(root))
            (skill / "SKILL.md").write_text("# A\n\n[gone](skill://databricks.com/nope/SKILL.md)\n")
            render_links.render_skill_links(root, partial=True)
            self.assertEqual(validators.check_rendered_skill_links(root), [])
            self.assertIn("(skill `nope`, not included here)", (skill / "SKILL.md").read_text())

    def test_the_gate_fails_on_a_raw_skill_uri_in_a_bundle(self):

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "plugins" / "databricks" / "claude" / "skills" / "a"
            bundle.mkdir(parents=True)
            (bundle / "SKILL.md").write_text("# A\n\n[x](skill://databricks.com/a/SKILL.md)\n")
            errors = validators.check_bundle_skill_links(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("plugins/databricks/claude/skills/a/SKILL.md:3", errors[0])
            self.assertIn("skill:// link", errors[0])

    def test_filesystem_rendering_is_idempotent_for_every_vector(self):
        for vector in _VECTORS["vectors"]:
            if "expected" not in vector:
                continue
            catalog = _vector_catalog(vector)
            once = links.render_markdown(
                vector["input_markdown"], source_skill=vector["source_skill"],
                source_file=vector["source_file"], profile=links.Profile.FILESYSTEM, catalog=catalog,
            )
            twice = links.render_markdown(
                once, source_skill=vector["source_skill"], source_file=vector["source_file"],
                profile=links.Profile.FILESYSTEM, catalog=catalog,
            )
            self.assertEqual(once, twice, vector["id"])


class RenderedSiblingTest(unittest.TestCase):
    def test_a_sibling_stays_file_relative_when_the_skill_root_has_that_name(self):
        catalog = links.SkillCatalog(
            {"a": {"SKILL.md", "other.md", "references/other.md", "references/guide.md"}}
        )
        got = links.render_markdown(
            "[s](references/other.md)", source_skill="a", source_file="references/guide.md",
            profile=links.Profile.FILESYSTEM, catalog=catalog,
        )
        self.assertEqual(got, "[s](./other.md)")
        resolved = links.resolve_link("./other.md", "a", "references/guide.md", catalog=catalog)
        assert resolved.address is not None
        self.assertEqual(resolved.address.path, "references/other.md")


class ShippedFilesTest(unittest.TestCase):
    def test_links_to_files_a_channel_does_not_serve_become_mentions(self):
        catalog = links.SkillCatalog(
            {"a": {"SKILL.md", "kept.md", "dropped.md", "d/x.md"}},
            shipped={"a": {"SKILL.md", "kept.md"}},
        )
        text = "[k](kept.md) [x](dropped.md) [d](d/)"
        got = links.render_markdown(
            text, source_skill="a", source_file="SKILL.md",
            profile=links.Profile.MCP_TOOLS, catalog=catalog,
        )
        self.assertEqual(
            got,
            "[k](kept.md) x (not included here) d (not included here)",
        )


class SecondRoundTest(unittest.TestCase):
    def test_a_plain_path_can_be_read_as_a_filesystem_reads_it(self):
        catalog = links.SkillCatalog({"a": {"SKILL.md", "guide.md", "references/guide.md", "references/a.md"}})
        root_first = links.resolve_link("guide.md", "a", "references/a.md", catalog=catalog)
        file_first = links.resolve_link(
            "guide.md", "a", "references/a.md", catalog=catalog, prefer_file_relative=True
        )
        assert root_first.address is not None and file_first.address is not None
        self.assertEqual(root_first.address.path, "guide.md")
        self.assertEqual(file_first.address.path, "references/guide.md")

    def test_an_unclosed_fence_in_a_block_quote_ends_with_the_quote(self):
        text = "> ```\n> [hidden](h.md)\n\n[shown](s.md)\n"
        self.assertEqual([link.destination for link in links.extract_links(text)], ["s.md"])

    def test_block_quote_headings_are_indexed_and_entities_leave_slugs(self):
        slugs = [heading.slug for heading in links.extract_headings("> ## Hi there\n## Q&amp;A\n")]
        self.assertEqual(slugs, ["hi-there", "qa"])

    def test_backslash_escapes_in_a_destination(self):
        resolved = links.resolve_link("a\\_b.md", "a", "SKILL.md")
        assert resolved.address is not None
        self.assertEqual(resolved.address.path, "a_b.md")

    def test_a_uri_keeps_a_hash_in_a_file_name_inside_the_path(self):
        address = links.SkillAddress("databricks.com", "a", "x#y.md", "part")
        self.assertEqual(address.uri, "skill://databricks.com/a/x%23y.md#part")
        resolved = links.resolve_link(address.uri, "b", "SKILL.md")
        assert resolved.address is not None
        self.assertEqual((resolved.address.path, resolved.address.anchor), ("x#y.md", "part"))


class CatalogTest(unittest.TestCase):
    def test_from_directories_and_lint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "skills" / "a" / "references").mkdir(parents=True)
            (root / "skills" / "a" / "SKILL.md").write_text("# A\n")
            (root / "skills" / "a" / "references" / "x.md").write_text("## Heading One\n")
            (root / "experimental" / "e").mkdir(parents=True)
            (root / "experimental" / "e" / "SKILL.md").write_text("# E\n")
            catalog = links.SkillCatalog.from_directories(root / "skills", root / "experimental")
            self.assertEqual(catalog.skills, frozenset({"a", "e"}))
            self.assertEqual(catalog.tier("e"), links.TIER_EXPERIMENTAL)
            self.assertTrue(catalog.is_directory("a", "references"))
            text = (
                "[ok](references/x.md#heading-one) [bad](references/x.md#nope) "
                "[gone](references/none.md) [exp](../../experimental/e/SKILL.md) [t](references/x.md \"t\")"
            )
            codes = [
                issue.code
                for issue in links.lint_markdown(
                    text, source_skill="a", source_file="SKILL.md", catalog=catalog
                )
            ]
            self.assertEqual(
                codes,
                [
                    links.ISSUE_DANGLING_ANCHOR,
                    links.ISSUE_DANGLING_FILE,
                    links.ISSUE_STABLE_LINKS_TO_EXPERIMENTAL,
                    links.ISSUE_UNSUPPORTED_FORM,
                ],
            )


if __name__ == "__main__":
    unittest.main()
