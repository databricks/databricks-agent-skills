#!/usr/bin/env python3
"""Unit tests for the plugin.meta.json -> plugin manifests generator.

P1 made plugin.meta.json the single source of truth and generates every
target's plugin.json + marketplace.json from it, with a CI drift guard. These
tests pin that machinery (byte-reproducible generation, drift detection, skill
coverage) so a future refactor of a build_* renderer can't silently change a
target's output. Stdlib-only; run with:
  python3 -m unittest discover -s tests -p "*_test.py"
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("skills", _REPO / "scripts" / "skills.py")
assert _spec is not None
assert _spec.loader is not None
skills = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(skills)


class GeneratedPluginsTest(unittest.TestCase):
    def setUp(self):
        self.meta = skills.load_meta(_REPO)

    def test_repo_is_canonical(self):
        # The committed plugin manifests must equal what the generator produces
        # from plugin.meta.json, and every skill must be covered. This pins the
        # committed state even if the validate wiring changes.
        self.assertEqual(skills.check_generated_plugins(_REPO, self.meta), [])
        self.assertEqual(skills.check_meta_skill_coverage(_REPO, self.meta), [])

    def test_generate_roundtrips_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            written = skills.generate_plugins(root, self.meta)
            self.assertEqual(written, len(skills.generated_plugin_files(self.meta)))
            self.assertEqual(skills.check_generated_plugins(root, self.meta), [])

    def test_each_dir_has_generated_marker(self):
        # Every generated-manifest directory ships a README marker so a reader
        # browsing the folder sees it is generated.
        files = skills.generated_plugin_files(self.meta)
        for directory in skills._GENERATED_MANIFEST_DIRS:
            self.assertIn(f"{directory}/README.md", files)

    def test_content_drift_detected(self):
        # The root generated set is now the marketplace catalogs (the four
        # plugin.json moved into the bundle). Edit a catalog and expect drift.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skills.generate_plugins(root, self.meta)
            target = root / ".claude-plugin" / "marketplace.json"
            data = json.loads(target.read_text())
            data["description"] = "drifted"
            target.write_text(json.dumps(data, indent=2) + "\n")
            errors = skills.check_generated_plugins(root, self.meta)
            self.assertTrue(
                any("out of date" in e and ".claude-plugin/marketplace.json" in e for e in errors),
                errors,
            )

    def test_formatting_drift_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skills.generate_plugins(root, self.meta)
            target = root / ".agents" / "plugins" / "marketplace.json"
            # Same content, non-canonical formatting (4-space + sorted keys).
            data = json.loads(target.read_text())
            target.write_text(json.dumps(data, indent=4, sort_keys=True) + "\n")
            errors = skills.check_generated_plugins(root, self.meta)
            self.assertTrue(
                any("canonical generated form" in e for e in errors), errors
            )

    def test_missing_file_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skills.generate_plugins(root, self.meta)
            (root / ".cursor-plugin" / "marketplace.json").unlink()
            errors = skills.check_generated_plugins(root, self.meta)
            self.assertTrue(
                any("Missing generated file .cursor-plugin/marketplace.json" in e for e in errors),
                errors,
            )

    def test_keyword_composition(self):
        kw = skills.build_keywords(self.meta)
        skill_kws = [s["keyword"] for s in self.meta["skills"].values()]
        expected = [
            *self.meta["keywords_lead"],
            *skill_kws,
            *self.meta["keywords_tail"],
        ]
        self.assertEqual(kw, expected)
        # No duplicate keywords (lead/tail must not collide with a skill keyword).
        self.assertEqual(len(kw), len(set(kw)))

    def test_all_targets_share_one_version(self):
        versions = {
            build(self.meta)["version"]
            for build in (
                skills.build_claude_plugin,
                skills.build_codex_plugin,
                skills.build_copilot_plugin,
                skills.build_cursor_plugin,
                skills.build_antigravity_plugin,
            )
        }
        self.assertEqual(versions, {self.meta["version"]})

    def test_name_is_databricks_everywhere(self):
        # The plugin name keys Cursor/Claude installs; the generator must never
        # emit anything but "databricks".
        for build in (
            skills.build_claude_plugin,
            skills.build_codex_plugin,
            skills.build_copilot_plugin,
            skills.build_cursor_plugin,
            skills.build_antigravity_plugin,
        ):
            self.assertEqual(build(self.meta)["name"], "databricks")

    def test_claude_plugin_has_no_hooks_key(self):
        # hooks/hooks.json is auto-loaded by Claude Code; declaring it double-loads.
        self.assertNotIn("hooks", skills.build_claude_plugin(self.meta))


class MetaSkillCoverageTest(unittest.TestCase):
    def _make_skill(self, root: Path, name: str) -> None:
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\n---\n")

    def test_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            meta = {"skills": {"databricks-core": {"keyword": "cli"}}}
            self.assertEqual(skills.check_meta_skill_coverage(root, meta), [])

    def test_disk_skill_missing_from_meta(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            self._make_skill(root, "databricks-newthing")
            meta = {"skills": {"databricks-core": {"keyword": "cli"}}}
            errors = skills.check_meta_skill_coverage(root, meta)
            self.assertTrue(any("databricks-newthing" in e for e in errors), errors)

    def test_meta_entry_without_disk_skill(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            meta = {
                "skills": {
                    "databricks-core": {"keyword": "cli"},
                    "databricks-ghost": {"keyword": "ghost"},
                }
            }
            errors = skills.check_meta_skill_coverage(root, meta)
            self.assertTrue(any("databricks-ghost" in e for e in errors), errors)

    def test_missing_keyword(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            meta = {"skills": {"databricks-core": {}}}
            errors = skills.check_meta_skill_coverage(root, meta)
            self.assertTrue(any("keyword" in e for e in errors), errors)


class ManifestFileReferenceTest(unittest.TestCase):
    def _make_skill(
        self,
        root: Path,
        name: str,
        repo_dir: str = "skills",
        files: tuple[str, ...] = (),
    ) -> None:
        skill_dir = root / repo_dir / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        for file_rel in files:
            target = skill_dir / file_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"{file_rel}\n")

    def _write_manifest(self, root: Path, manifest_skills: dict) -> None:
        manifest = {"version": "2", "skills": manifest_skills}
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    def test_absent_manifest_is_ok_for_source_only_mirror(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(skills.check_manifest_file_references(Path(d)), [])

    def test_existing_skill_files_are_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core", files=("references/setup.md",))
            self._write_manifest(
                root,
                {
                    "databricks-core": {
                        "repo_dir": "skills",
                        "files": ["SKILL.md", "references/setup.md"],
                    }
                },
            )
            self.assertEqual(skills.check_manifest_file_references(root), [])

    def test_missing_skill_directory_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._write_manifest(
                root,
                {
                    "databricks-ai-runtime": {
                        "repo_dir": "skills",
                        "files": ["SKILL.md"],
                    }
                },
            )
            errors = skills.check_manifest_file_references(root)
            self.assertTrue(
                any(
                    "databricks-ai-runtime" in e
                    and "skills/databricks-ai-runtime" in e
                    for e in errors
                ),
                errors,
            )

    def test_missing_skill_file_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            self._write_manifest(
                root,
                {
                    "databricks-core": {
                        "repo_dir": "skills",
                        "files": ["SKILL.md", "references/missing.md"],
                    }
                },
            )
            errors = skills.check_manifest_file_references(root)
            self.assertTrue(
                any(
                    "references/missing.md" in e and "does not exist" in e
                    for e in errors
                ),
                errors,
            )

    def test_unsafe_manifest_file_path_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")
            self._write_manifest(
                root,
                {
                    "databricks-core": {
                        "repo_dir": "skills",
                        "files": ["SKILL.md", "../outside.md"],
                    }
                },
            )
            errors = skills.check_manifest_file_references(root)
            self.assertTrue(any("unsafe file path" in e for e in errors), errors)

    def test_committed_manifest_commands_are_checked(self):
        # A hand-edited manifest must not carry a malformed `commands` value past
        # the same gate that checks the files list.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-core")

            def write(commands):
                self._write_manifest(
                    root,
                    {
                        "databricks-core": {
                            "repo_dir": "skills",
                            "files": ["SKILL.md"],
                            "commands": commands,
                        }
                    },
                )

            write(["bundle", "air"])
            self.assertEqual(skills.check_manifest_file_references(root), [])
            bad_values = {
                "not a list": "bundle",
                "non-string entry": [1],
                "uppercase": ["Bundle"],
                "duplicate": ["bundle", "bundle"],
                "trailing newline": ["bundle\n"],
            }
            for label, commands in bad_values.items():
                with self.subTest(label=label):
                    write(commands)
                    errors = skills.check_manifest_file_references(root)
                    self.assertTrue(
                        any("databricks-core" in e and "commands" in e for e in errors),
                        errors,
                    )


class SkillFrontmatterTest(unittest.TestCase):
    def _make_skill(self, root: Path, name: str, description: str) -> None:
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {description}\n---\n"
        )

    def test_repo_skills_are_clean(self):
        # Pins the databricks-app-design fix and guards every shipped skill: no
        # SKILL.md may carry a description a strict YAML parser would reject.
        self.assertEqual(skills.check_skill_frontmatter(_REPO), [])

    def test_unquoted_colon_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root, "databricks-bad", "Use when answering questions: pick a chart."
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("databricks-bad" in e and "unquoted ':'" in e for e in errors),
                errors,
            )

    def test_quoted_colon_ok(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root, "databricks-good", '"Use when answering questions: pick a chart."'
            )
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def test_unquoted_no_colon_ok(self):
        # The common, valid shape: a plain bare scalar with no colon. Guards
        # against the regex over-matching and flagging legitimate descriptions.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root, "databricks-plain", "Use when building dashboards and charts."
            )
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def _make_skill_raw(self, root: Path, dirname: str, frontmatter: str) -> None:
        # For shapes _make_skill can't express (block scalars, absent fields).
        skill_dir = root / "skills" / dirname
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n")

    def test_long_name_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            name = "databricks-" + "x" * skills.MAX_SKILL_NAME_LEN
            self._make_skill(root, name, "Use when building dashboards.")
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character name" in e for e in errors), errors
            )

    def test_name_at_limit_ok(self):
        # Boundary: exactly at the cap must pass, so the check is > and not >=.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            name = "d" * skills.MAX_SKILL_NAME_LEN
            self._make_skill(root, name, "Use when building dashboards.")
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def test_missing_name_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill_raw(
                root, "databricks-nameless", "description: Use when charting."
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("missing a 'name'" in e for e in errors), errors
            )

    def test_long_description_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            desc = "word " * (skills.MAX_SKILL_DESCRIPTION_LEN // 4)
            self._make_skill(root, "databricks-verbose", desc)
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_description_at_limit_ok(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            desc = "d" * skills.MAX_SKILL_DESCRIPTION_LEN
            self._make_skill(root, "databricks-atlimit", desc)
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def test_block_scalar_description_over_limit_flagged(self):
        # The regression a first-line-only regex misses: a folded scalar's
        # `description:` line holds just the two-character '>-' indicator, so
        # the cap has to be applied to the RESOLVED value. databricks-dbsql
        # ships this shape, which is why it matters.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            line = "filler " * 30
            body = "name: databricks-folded\ndescription: >-\n" + "".join(
                f"  {line.strip()}\n" for _ in range(8)
            )
            self._make_skill_raw(root, "databricks-folded", body.rstrip("\n"))
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_block_scalar_description_under_limit_ok(self):
        # Control for the above: the same folded shape, short, must not flag.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            body = (
                "name: databricks-folded-ok\ndescription: >-\n"
                "  Use when building dashboards\n  and charts.\n"
            )
            self._make_skill_raw(root, "databricks-folded-ok", body.rstrip("\n"))
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    # The three holes review found in measuring a description by delegating to
    # discovery.extract_description_from_skill. Each let an over-limit
    # description pass silently, which is the exact failure the check exists to
    # stop, so each gets a flagging test and a short control.

    def test_literal_triple_dash_in_description_still_measured(self):
        # extract_description_from_skill ends the frontmatter at the first '---'
        # ANYWHERE, so a description containing one was truncated to a few
        # characters and sailed past the limit. Measured from the frontmatter
        # block instead, which only closes on a delimiter line.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tail = "z" * (skills.MAX_SKILL_DESCRIPTION_LEN + 100)
            self._make_skill_raw(
                root,
                "databricks-dashes",
                f'name: databricks-dashes\ndescription: "start --- {tail}"',
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_short_description_containing_triple_dash_ok(self):
        # Control for the above: the '---' must not itself trip anything.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill_raw(
                root,
                "databricks-dashes-ok",
                'name: databricks-dashes-ok\ndescription: "before --- after"',
            )
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def test_block_scalar_header_with_trailing_comment_measured(self):
        # `>- # note` is a valid header but was not one of the six bare forms,
        # so it fell through as a plain scalar and measured as the header token.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            body = "\n".join("  " + "w" * 100 for _ in range(15))
            self._make_skill_raw(
                root,
                "databricks-hdrcomment",
                f"name: databricks-hdrcomment\ndescription: >- # note\n{body}",
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_block_scalar_indentation_indicator_measured(self):
        # Same class of gap for an explicit indentation indicator such as `>2`.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            body = "\n".join("  " + "w" * 100 for _ in range(15))
            self._make_skill_raw(
                root,
                "databricks-indent",
                f"name: databricks-indent\ndescription: >2\n{body}",
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_short_block_scalar_with_trailing_comment_ok(self):
        # Control: the header forms above must not flag when the body is short.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill_raw(
                root,
                "databricks-hdr-ok",
                "name: databricks-hdr-ok\ndescription: >- # note\n"
                "  Use when building dashboards\n  and charts.",
            )
            self.assertEqual(skills.check_skill_frontmatter(root), [])

    def test_plain_multiline_description_measured(self):
        # A plain (unquoted) scalar can run onto indented continuation lines.
        # Measuring only the `description:` line let a short opening line hide
        # an over-limit folded body - the exact violation this check exists for.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            body = "\n".join("  " + "w" * 100 for _ in range(15))
            self._make_skill_raw(
                root,
                "databricks-plainmulti",
                f"name: databricks-plainmulti\ndescription: Short first line\n{body}",
            )
            errors = skills.check_skill_frontmatter(root)
            self.assertTrue(
                any("character description" in e for e in errors), errors
            )

    def test_short_plain_multiline_description_ok(self):
        # Control: folding continuation lines must not flag a short value, and a
        # sibling key at column 0 must end the run rather than be folded in.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill_raw(
                root,
                "databricks-plainmulti-ok",
                "name: databricks-plainmulti-ok\n"
                "description: Use when building\n  dashboards and charts.\n"
                "parent: databricks-core",
            )
            self.assertEqual(skills.check_skill_frontmatter(root), [])


class SkillCatalogBudgetTest(unittest.TestCase):
    def _make_skill(self, root: Path, parent: str, name: str, description: str) -> None:
        skill_dir = root / parent / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {description}\n---\n"
        )

    def test_row_cost_matches_codex_estimate(self):
        # Codex writes "- databricks-a: Do a → b. (file: r1/databricks-a/SKILL.md)"
        # and charges ceil(bytes / 4) with the newline: 61 bytes ("→" is 3), 16 tokens.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "skills", "databricks-a", "Do a → b.")
            self.assertEqual(skills.skill_catalog_row_tokens(root), {"databricks-a": 16})

    def test_under_budget_gives_no_warning(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for i in range(30):
                self._make_skill(root, "skills", f"databricks-s{i:02d}", "x" * 500)
            self.assertEqual(skills.skill_catalog_budget_warnings(root), [])

    def test_over_budget_names_only_the_descriptions_the_agent_cuts(self):
        # Over the budget, each description gets an equal share; shorter ones stay whole.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for i in range(30):
                self._make_skill(root, "skills", f"databricks-long{i:02d}", "x" * 700)
            for i in range(5):
                self._make_skill(root, "skills", f"databricks-short{i}", "y" * 100)
            warnings = skills.skill_catalog_budget_warnings(root)
            self.assertEqual(len(warnings), 1, warnings)
            self.assertIn(str(skills.SKILL_CATALOG_TOKEN_LIMIT), warnings[0])
            self.assertIn("databricks-long00 (700 characters)", warnings[0])
            self.assertIn("databricks-long29 (700 characters)", warnings[0])
            self.assertNotIn("databricks-short", warnings[0])

    def test_experimental_skills_are_not_counted(self):
        # The agent bundles only the stable skills.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "skills", "databricks-a", "Short.")
            for i in range(30):
                self._make_skill(root, "experimental", f"databricks-e{i:02d}", "x" * 900)
            self.assertEqual(list(skills.skill_catalog_row_tokens(root)), ["databricks-a"])
            self.assertEqual(skills.skill_catalog_budget_warnings(root), [])


class SkillFileReferenceTest(unittest.TestCase):
    def _make_skill(self, root: Path, body: str, reference: str = "") -> None:
        skill_dir = root / "skills" / "databricks-demo"
        (skill_dir / "references").mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: databricks-demo\ndescription: Demo.\n---\n{body}\n"
        )
        (skill_dir / "references" / "cheatsheet.md").write_text(reference)
        (skill_dir / "references" / "patterns.md").write_text("# Top\n")

    def test_repo_skills_are_clean(self):
        self.assertEqual(skills.check_skill_file_references(_REPO), [])

    def test_bare_name_of_own_file_flagged(self):
        # The databricks-app-design failure: agents resolved the bare name
        # into the wrong skill.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See `cheatsheet.md`.")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("'references/cheatsheet.md'", errors[0])

    def test_root_and_file_relative_paths_ok(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root,
                "See `references/cheatsheet.md` and [patterns](references/patterns.md#top).",
                reference="Pairs with `patterns.md` and [patterns](patterns.md).",
            )
            self.assertEqual(skills.check_skill_file_references(root), [])

    def test_broken_link_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "", reference="See [x](references/missing.md).")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("link target 'references/missing.md'", errors[0])

    def test_dangling_anchor_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See [x](references/patterns.md#nope).")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("heading that does not exist", errors[0])

    def test_unsupported_link_forms_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root,
                'See [a][p] and [b](references/patterns.md "t").\n\n[p]: references/patterns.md',
            )
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 2, errors)
            self.assertTrue(all("unsupported link form" in e for e in errors), errors)

    def test_stable_link_to_experimental_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See [e](../../experimental/databricks-exp/SKILL.md).")
            exp = root / "experimental" / "databricks-exp"
            exp.mkdir(parents=True)
            (exp / "SKILL.md").write_text("---\nname: databricks-exp\ndescription: E.\n---\n")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("experimental skill 'databricks-exp'", errors[0])

    def test_source_cannot_use_skill_uris_or_root_relative_links_yet(self):
        # The public channel copies source files unchanged until the cutover, so a
        # source link has to work on disk: file-relative, no skill:// links.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root,
                "See [u](skill://databricks.com/databricks-demo/references/patterns.md).",
                reference="Pairs with [p](references/patterns.md) and [q](patterns.md).",
            )
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 2, errors)
            self.assertIn("skill:// link", errors[0])
            self.assertIn("must resolve relative to this file", errors[1])
            self.assertIn("references/cheatsheet.md:1", errors[1].replace("skills/databricks-demo/", ""))

    def test_a_root_relative_folder_link_is_flagged_and_a_skill_in_two_tiers_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See [f](references/).")
            (root / "skills/databricks-demo/references/sub").mkdir()
            (root / "skills/databricks-demo/references/sub/x.md").write_text("x\n")
            (root / "skills/databricks-demo/references/a.md").write_text("[f](references/sub/)\n")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("must resolve relative to this file", errors[0])
            (root / "experimental/databricks-demo").mkdir(parents=True)
            (root / "experimental/databricks-demo/SKILL.md").write_text("---\nname: databricks-demo\ndescription: D.\n---\n")
            self.assertIn("in both", skills.check_skill_file_references(root)[0])

    def test_an_ambiguous_plain_link_is_read_as_a_filesystem_reads_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "Top.")
            skill = root / "skills/databricks-demo"
            (skill / "guide.md").write_text("# Wrong\n")
            (skill / "references/guide.md").write_text("# Right\n")
            (skill / "references/a.md").write_text("[ok](guide.md#right)\n[bad](guide.md#wrong)\n")
            errors = skills.check_skill_file_references(root)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("a.md:2", errors[0])

    def test_a_skill_in_both_tiers_does_not_hide_the_other_errors(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See [x](missing.md).")
            (root / "experimental/databricks-demo").mkdir(parents=True)
            (root / "experimental/databricks-demo/SKILL.md").write_text("---\nname: databricks-demo\ndescription: D.\n---\n")
            errors = skills.check_skill_file_references(root)
            self.assertTrue(any("in both" in error for error in errors), errors)
            self.assertTrue(any("missing.md" in error for error in errors), errors)

    def test_single_staged_skill_may_skip_cross_skill_links(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "See [c](../databricks-core/SKILL.md).")
            self.assertEqual(len(skills.check_skill_file_references(root)), 1)
            self.assertEqual(
                skills.check_skill_file_references(root, check_cross_skill=False), []
            )

    def test_fence_with_longer_opener_hides_inner_fence_lines(self):
        # A four-backtick fence hides an inner ``` line and the link inside.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "````md\n```\n[x](missing.md)\n```\n````")
            self.assertEqual(skills.check_skill_file_references(root), [])

    def test_unrelated_names_urls_and_fences_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root,
                "Edit `server/agent.md`; see [docs](https://example.com/cheatsheet.md).\n"
                "```\ncat cheatsheet.md `cheatsheet.md`\n```",
            )
            self.assertEqual(skills.check_skill_file_references(root), [])


class BundleTest(unittest.TestCase):
    """The per-provider bundles under plugins/databricks/<provider>/."""

    # Source dirs the per-provider build copies/renders from.
    _SRC_DIRS = ("skills", "hooks", "commands", "rules", "assets")

    def setUp(self):
        self.meta = skills.load_meta(_REPO)

    def test_repo_bundle_is_canonical(self):
        # The committed bundle equals a fresh build (copies + generated
        # plugin.json + rendered commands), with no missing or extra files.
        self.assertEqual(skills.check_generated_bundle(_REPO, self.meta), [])

    def _seed(self, root: Path) -> Path:
        # Copy the real source tree (skills/, the generated wiring+routing in
        # hooks/ and rules/, the command templates, assets/) so a per-provider
        # build can run, then build the bundle.
        for d in self._SRC_DIRS:
            shutil.copytree(_REPO / d, root / d)
        for name in ("LICENSE", "NOTICE"):
            shutil.copyfile(_REPO / name, root / name)
        skills.generate_bundle(root, self.meta)
        return root

    def test_generate_bundle_roundtrips_clean(self):
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            self.assertEqual(skills.check_generated_bundle(root, self.meta), [])

    def test_every_bundle_includes_root_license_and_notice(self):
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            for provider in ("claude", "codex", "copilot", "cursor", "antigravity"):
                for name in ("LICENSE", "NOTICE"):
                    self.assertEqual(
                        (root / "plugins" / "databricks" / provider / name).read_bytes(),
                        (root / name).read_bytes(),
                    )

    def test_copied_file_drift_detected(self):
        # Hand-editing a copied file inside a provider folder must fail the check.
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            (root / "plugins/databricks/claude/skills/databricks-core/SKILL.md").write_text("tampered")
            errors = skills.check_generated_bundle(root, self.meta)
            self.assertTrue(any("out of date" in e for e in errors), errors)

    def test_extra_file_detected(self):
        # A hand-added file in a provider folder (no source) must be flagged.
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            (root / "plugins/databricks/codex/skills/STRAY.md").write_text("hand-added")
            errors = skills.check_generated_bundle(root, self.meta)
            self.assertTrue(
                any("STRAY.md" in e and "not produced by the generator" in e for e in errors),
                errors,
            )

    def test_generated_plugin_json_drift_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            target = root / "plugins/databricks/claude/.claude-plugin/plugin.json"
            data = json.loads(target.read_text())
            data["version"] = "9.9.9"
            target.write_text(json.dumps(data, indent=2) + "\n")
            errors = skills.check_generated_bundle(root, self.meta)
            self.assertTrue(
                any("claude/.claude-plugin/plugin.json" in e and "out of date" in e for e in errors),
                errors,
            )

    def test_copilot_has_no_router(self):
        # Each provider folder ships only what it uses: Copilot's wiring does not
        # reference the router, so no router script or routing data is copied.
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            cph = root / "plugins/databricks/copilot/hooks"
            self.assertFalse((cph / "databricks-router.py").exists())
            self.assertFalse((cph / "_routing_data.json").exists())
            self.assertTrue((cph / "databricks-context.py").exists())

    def test_copilot_bundle_uses_root_hooks_file(self):
        # VS Code treats .github/plugin/plugin.json as a Copilot-format plugin;
        # its hook auto-discovery looks for hooks.json at the plugin root, not
        # hooks/hooks.json (the Claude-format location).
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            cph = root / "plugins/databricks/copilot"
            self.assertTrue((cph / "hooks.json").exists())
            self.assertFalse((cph / "hooks" / "hooks.json").exists())

    def test_bundle_skips_unpublished_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for dd in self._SRC_DIRS:
                shutil.copytree(_REPO / dd, root / dd)
            for name in ("LICENSE", "NOTICE"):
                shutil.copyfile(_REPO / name, root / name)
            noise = root / "skills" / "databricks-core" / "__pycache__"
            noise.mkdir(parents=True, exist_ok=True)
            (noise / "x.pyc").write_text("x")
            (root / "skills" / "databricks-core" / ".DS_Store").write_text("x")
            for filename in skills.UNPUBLISHED_FILENAMES:
                (root / "skills" / "databricks-core" / filename).write_text("x")
            skills.generate_bundle(root, self.meta)
            seeded = root / "plugins/databricks/claude/skills/databricks-core"
            self.assertFalse((seeded / ".DS_Store").exists())
            self.assertFalse((seeded / "__pycache__").exists())
            for filename in skills.UNPUBLISHED_FILENAMES:
                self.assertFalse((seeded / filename).exists())


class ScopedSourcesTest(unittest.TestCase):
    """Every marketplace catalog points a scoped source at its provider subfolder."""

    def setUp(self):
        self.meta = skills.load_meta(_REPO)
        self.subdir = self.meta["marketplace"]["source"]["subdir"]

    def test_repo_catalogs_are_scoped(self):
        self.assertEqual(skills.check_scoped_sources(self.meta), [])

    def test_each_catalog_points_at_its_provider_subfolder(self):
        # Currently ref "main" (the bundle is committed there); the tag-pinning
        # follow-up flips marketplace.source.ref_template to "v{version}".
        self.assertEqual(skills.marketplace_ref(self.meta), "main")
        claude = skills.build_claude_marketplace(self.meta)["plugins"][0]["source"]
        self.assertEqual(claude["path"], f"{self.subdir}/claude")
        self.assertEqual(claude["ref"], "main")
        codex = skills.build_codex_marketplace(self.meta)["plugins"][0]["source"]
        self.assertEqual(codex["path"], f"{self.subdir}/codex")

    def test_cursor_source_is_bare_provider_subfolder_no_ref(self):
        # Cursor cannot pin a ref; its source is the bare relative subfolder.
        cursor = skills.build_cursor_marketplace(self.meta)["plugins"][0]["source"]
        self.assertEqual(cursor, f"{self.subdir}/cursor")

    def test_wrong_subfolder_rejected(self):
        # check_scoped_sources requires each catalog's path to be its own provider
        # subfolder; a source pointing elsewhere (here the whole repo) must fail.
        bad = json.loads(json.dumps(self.meta))
        bad["marketplace"]["source"]["subdir"] = "."
        self.assertTrue(skills.check_scoped_sources(bad))


class GenerateAllTest(unittest.TestCase):
    """The one generate sequence shared by the CLI and the release bump.

    The release bump (bump_version.py) and `skills.py generate` once held two
    hand-maintained copies of the step list; the release copy dropped the
    per-skill asset sync, so a release regenerated everything except the bundled
    icons and then failed its own validate on "Stale 'assets/databricks.png'".
    Both now call generate_all, and these tests pin that it (a) re-syncs stale
    assets and (b) leaves a self-consistent tree.
    """

    # Source dirs generate_all reads from. rules/ is intentionally omitted: it is
    # produced by generate_routing (rules/databricks-routing.mdc + README), so it
    # need not -- and in a source-only checkout cannot -- be seeded. Keeping it out
    # lets this test run on the bare mirror too, not just the published tree.
    # catalog/ holds the rules file the manifest names, so it must be seeded too.
    _SRC_DIRS = ("skills", "hooks", "commands", "assets", "metaplugin", "catalog")

    def setUp(self):
        self.meta = skills.load_meta(_REPO)

    def _seed(self, root: Path) -> Path:
        for d in self._SRC_DIRS:
            shutil.copytree(_REPO / d, root / d)
        for name in ("LICENSE", "NOTICE"):
            shutil.copyfile(_REPO / name, root / name)
        return root

    def _meta_at(self, version: str) -> dict:
        # The committed-version source (version.meta.json) is excluded from the
        # source-only mirror, so build a version-matched meta explicitly rather
        # than relying on load_meta to resolve one.
        meta = dict(self.meta)
        meta["version"] = version
        return meta

    def test_generate_all_roundtrips_clean(self):
        # A full generate from source must satisfy EVERY drift check, so a
        # regression that drops or mis-orders any sub-step is caught here. The
        # bundle check alone is not enough: it validates the bundle against the
        # root wiring it copied, not the root wiring against meta, and it never
        # sees the root marketplace catalogs or manifest.json (neither ships in
        # the bundle). So assert each generated surface independently.
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            skills.generate_all(root, version_override="9.9.9")
            meta = self._meta_at("9.9.9")
            self.assertEqual(skills.check_codex_metadata(root), [])
            self.assertEqual(skills.check_generated_plugins(root, meta), [])
            self.assertEqual(skills.check_generated_routing(root, meta), [])
            self.assertEqual(skills.check_generated_hooks(root, meta), [])
            self.assertTrue(skills.validate_manifest(root))
            self.assertEqual(skills.check_manifest_file_references(root), [])
            self.assertEqual(skills.check_generated_bundle(root, meta), [])

    def test_generate_all_resyncs_stale_skill_asset(self):
        # The exact regression: a stale per-skill icon must be re-synced by the
        # generate sequence, not survive it.
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            stale = root / "skills/databricks-core/assets/databricks.png"
            stale.write_bytes(b"STALE")
            self.assertTrue(
                any(
                    "Stale 'assets/databricks.png'" in e and "databricks-core" in e
                    for e in skills.check_codex_metadata(root)
                ),
                "expected the corrupted icon to be flagged before generate_all",
            )
            skills.generate_all(root, version_override="9.9.9")
            self.assertEqual(skills.check_codex_metadata(root), [])

    def test_generate_all_excludes_unpublished_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = self._seed(Path(d))
            core = root / "skills/databricks-core"
            for filename in skills.UNPUBLISHED_FILENAMES:
                (core / filename).write_text("universe-only")

            result = skills.generate_all(root, version_override="9.9.9")

            core_manifest = result["manifest"]["skills"]["databricks-core"]
            manifest_files = set(core_manifest["files"])
            self.assertTrue(manifest_files.isdisjoint(skills.UNPUBLISHED_FILENAMES))
            bundled_core = root / "plugins/databricks/claude/skills/databricks-core"
            for filename in skills.UNPUBLISHED_FILENAMES:
                self.assertFalse((bundled_core / filename).exists())


# -- catalog rules file ----------------------------------------------------------
# The catalog rules file is a release asset, not a plugin bundle member.
# These are unittest.TestCase methods, not bare pytest functions: the public
# mirror's CI runs `unittest discover`, which would silently skip bare functions.


def _write_rules(root: Path, text: str) -> None:
    target = root / skills.CATALOG_RULES_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


class CatalogRulesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_repo_rules_file_is_clean(self):
        self.assertEqual(skills.check_catalog_rules(_REPO), [])

    def test_manifest_names_rules_file(self):
        _write_rules(self.root, "rule\n")
        manifest = skills.generate_manifest(self.root)
        self.assertEqual(manifest["catalog_rules"], skills.CATALOG_RULES_PATH)

    def test_guard_key_is_additive(self):
        # Guard: with the key removed, the manifest is what it was before this
        # change, so a CLI that ignores the key sees no other difference.
        _write_rules(self.root, "rule\n")
        manifest = skills.generate_manifest(self.root)
        self.assertEqual(sorted(manifest), sorted(["//", "catalog_rules", "skills", "version"]))
        without_key = {k: v for k, v in manifest.items() if k != "catalog_rules"}
        self.assertEqual(without_key["version"], "2")
        self.assertEqual(sorted(without_key), ["//", "skills", "version"])

    def test_committed_manifest_differs_only_by_catalog_rules(self):
        committed = json.loads((_REPO / "manifest.json").read_text())
        generated = skills.generate_manifest(_REPO)
        self.assertEqual(committed.pop("catalog_rules"), skills.CATALOG_RULES_PATH)
        generated.pop("catalog_rules")
        self.assertEqual(committed, generated)

    def test_rules_file_is_outside_every_plugin_bundle(self):
        bundle = _REPO / skills.BUNDLE_DIR
        bundled = [p for p in bundle.rglob("*") if p.is_file()]
        self.assertFalse(any(p.name == "rules.md" and p.parent.name == "catalog" for p in bundled))
        self.assertFalse(skills.CATALOG_RULES_PATH.startswith(("plugins/", "skills/")))

    def test_over_budget_is_rejected(self):
        _write_rules(self.root, "x" * (skills.CATALOG_RULES_MAX_CHARS + 1))
        errors = skills.check_catalog_rules(self.root)
        self.assertTrue(any("701 characters" in e and "budget is 700" in e for e in errors), errors)

    def test_at_budget_is_ok(self):
        _write_rules(self.root, "x" * skills.CATALOG_RULES_MAX_CHARS)
        self.assertEqual(skills.check_catalog_rules(self.root), [])

    def test_budget_counts_characters_not_bytes(self):
        # 700 characters, but 1400 UTF-8 bytes: still within the budget.
        _write_rules(self.root, "\u00e9" * skills.CATALOG_RULES_MAX_CHARS)
        self.assertEqual(skills.check_catalog_rules(self.root), [])

    def test_missing_rules_file_is_rejected(self):
        errors = skills.check_catalog_rules(self.root)
        self.assertTrue(any("does not exist" in e and skills.CATALOG_RULES_PATH in e for e in errors), errors)

    def test_manifest_naming_missing_rules_file_is_detected(self):
        (self.root / "manifest.json").write_text(
            json.dumps({"version": "2", "catalog_rules": "catalog/rules.md", "skills": {}}) + "\n"
        )
        errors = skills.check_manifest_file_references(self.root)
        self.assertTrue(any("catalog_rules names 'catalog/rules.md'" in e for e in errors), errors)

    def test_manifest_with_unsafe_rules_path_is_detected(self):
        (self.root / "manifest.json").write_text(
            json.dumps({"version": "2", "catalog_rules": "../rules.md", "skills": {}}) + "\n"
        )
        errors = skills.check_manifest_file_references(self.root)
        self.assertTrue(any("not a safe relative path" in e for e in errors), errors)


def _write_metadata_skill(root: Path, name: str, metadata_lines: str) -> None:
    """Write a test skill whose `metadata:` block holds `metadata_lines` after its version."""
    skill_dir = root / "skills" / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Test skill.\nmetadata:\n"
        f"  version: \"1.0.0\"\n{metadata_lines}---\n\n# {name}\n"
    )


class CliCommandsTest(unittest.TestCase):
    """`metadata.cli_command_groups` maps a skill to CLI command groups.

    The field is additive: the manifest copies it to `commands` only when it is
    non-empty, so a skill without it has no `commands` key and existing entries
    are unchanged.
    """

    def _make_skill(self, root: Path, name: str, metadata_lines: str) -> None:
        _write_metadata_skill(root, name, metadata_lines)

    def test_field_becomes_commands_key(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            # A quoted string of comma-separated groups; the manifest emits a list.
            self._make_skill(root, "databricks-bundle", '  cli_command_groups: "bundle, air"\n')
            entry = skills.generate_manifest(root)["skills"]["databricks-bundle"]
            self.assertEqual(entry["commands"], ["bundle", "air"])
            self.assertEqual(entry["version"], "1.0.0")

    def test_single_group_string_becomes_one_entry_list(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-dabs", '  cli_command_groups: "bundle"\n')
            entry = skills.generate_manifest(root)["skills"]["databricks-dabs"]
            self.assertEqual(entry["commands"], ["bundle"])

    def test_skill_without_field_has_no_commands_key(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-plain", "")
            entry = skills.generate_manifest(root)["skills"]["databricks-plain"]
            self.assertNotIn("commands", entry)
            self.assertEqual(
                set(entry),
                {"version", "description", "repo_dir", "files", "digest", "file_digests"},
            )

    def test_empty_list_omits_commands_key(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-empty", '  cli_command_groups: ""\n')
            entry = skills.generate_manifest(root)["skills"]["databricks-empty"]
            self.assertNotIn("commands", entry)
            self.assertEqual(skills.check_skill_cli_command_groups(root), [])

    def test_multi_word_command_paths_become_commands(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root,
                "databricks-compute",
                '  cli_command_groups: "clusters, jobs submit, account network-connectivity"\n',
            )
            entry = skills.generate_manifest(root)["skills"]["databricks-compute"]
            self.assertEqual(
                entry["commands"], ["clusters", "jobs submit", "account network-connectivity"]
            )
            self.assertEqual(skills.check_skill_cli_command_groups(root), [])

    def test_group_and_its_sub_path_on_different_skills_pass(self):
        # The CLI picks the longest listed prefix, so a sub-path is not a shared group.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-jobs", '  cli_command_groups: "jobs"\n')
            self._make_skill(root, "databricks-compute", '  cli_command_groups: "jobs submit"\n')
            self.assertEqual(skills.check_skill_cli_command_groups(root), [])

    def test_group_claimed_by_two_skills_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-one", '  cli_command_groups: "bundle"\n')
            self._make_skill(root, "databricks-two", '  cli_command_groups: "bundle, air"\n')
            errors = skills.check_skill_cli_command_groups(root)
            self.assertEqual(len(errors), 1, errors)
            # Both skills are named, whichever one the directory walk reaches first.
            self.assertIn("'bundle'", errors[0])
            self.assertIn("databricks-one", errors[0])
            self.assertIn("databricks-two", errors[0])

    def test_invalid_values_are_rejected(self):
        bad_values = {
            "list form": "  cli_command_groups: [bundle]\n",
            "unquoted": "  cli_command_groups: bundle\n",
            "block list": "  cli_command_groups:\n    - bundle\n",
            "uppercase": '  cli_command_groups: "Bundle"\n',
            "duplicate": '  cli_command_groups: "bundle, bundle"\n',
            "underscore": '  cli_command_groups: "my_group"\n',
            "double space": '  cli_command_groups: "jobs  submit"\n',
            "word starts with a digit": '  cli_command_groups: "jobs 2submit"\n',
            "tab between words": '  cli_command_groups: "jobs\tsubmit"\n',
            "uppercase sub-path": '  cli_command_groups: "jobs Submit"\n',
            "trailing comma": '  cli_command_groups: "bundle,"\n',
            "mismatched quote": "  cli_command_groups: \"bundle'\n",
        }
        for label, metadata_lines in bad_values.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self._make_skill(root, "databricks-bad", metadata_lines)
                errors = skills.check_skill_cli_command_groups(root)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("databricks-bad", errors[0])
                with self.assertRaises(ValueError):
                    skills.generate_manifest(root)

    def test_unplaceable_key_fails_closed(self):
        # A `cli_command_groups` key the reader cannot place under a plain `metadata:`
        # must raise, not silently drop the mapping.
        frontmatter = {
            "top level": "cli_command_groups: [bundle]\n",
            "flow mapping": "metadata: {cli_command_groups: [bundle]}\n",
            "nested under a sub-key": (
                "metadata:\n  version: \"1.0.0\"\n  extra:\n    cli_command_groups: [bundle]\n"
            ),
        }
        for label, text in frontmatter.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                skill_dir = root / "skills" / "databricks-odd"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(
                    f"---\nname: databricks-odd\ndescription: Test skill.\n{text}---\n\n# x\n"
                )
                with self.assertRaises(ValueError):
                    skills.read_cli_command_groups(skill_dir)

        # A quoted `metadata` parent is valid YAML. It must still place the field, not
        # read as no field at all, which would drop the mapping without an error.
        with tempfile.TemporaryDirectory() as d:
            skill_dir = Path(d) / "skills" / "databricks-quoted"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: databricks-quoted\ndescription: Test skill.\n"
                '"metadata":\n  cli_command_groups: "bundle"\n---\n\n# x\n'
            )
            self.assertEqual(skills.read_cli_command_groups(skill_dir), ["bundle"])

    def test_plain_yaml_forms_are_read(self):
        # Comments and a trailing comment on `metadata:` do not hide the field.
        text = (
            "metadata:  # note\n"
            "# a column-0 comment inside the block\n"
            "  version: \"1.0.0\"\n"
            "  cli_command_groups: 'bundle, air'\n"
        )
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skill_dir = root / "skills" / "databricks-forms"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                f"---\nname: databricks-forms\ndescription: Test skill.\n{text}---\n\n# x\n"
            )
            self.assertEqual(skills.read_cli_command_groups(skill_dir), ["bundle", "air"])

    def _read_metadata_block(self, metadata_lines: str) -> list[str]:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skill_dir = root / "skills" / "databricks-yaml"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: databricks-yaml\ndescription: Test skill.\n"
                f"metadata:\n  version: \"1.0.0\"\n{metadata_lines}---\n\n# x\n"
            )
            return skills.read_cli_command_groups(skill_dir)

    def test_quoted_key_is_read(self):
        # A quoted key is valid YAML and must not be dropped with no error.
        for key in ('"cli_command_groups"', "'cli_command_groups'"):
            with self.subTest(key=key):
                self.assertEqual(
                    self._read_metadata_block(f'  {key}: "bundle"\n'), ["bundle"]
                )

    def test_quoted_key_with_bad_value_is_rejected(self):
        with self.assertRaises(ValueError):
            self._read_metadata_block('  "cli_command_groups": [bundle]\n')

    def test_trailing_comment_after_value_is_read(self):
        # `"bundle"  # dabs` is valid YAML; the comment is not part of the value.
        self.assertEqual(
            self._read_metadata_block('  cli_command_groups: "bundle"  # dabs\n'),
            ["bundle"],
        )
        with self.assertRaises(ValueError):
            # A comment with no space before `#` is not a YAML comment.
            self._read_metadata_block('  cli_command_groups: "bundle"# dabs\n')

    def test_valid_value_passes_check(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-ok", '  cli_command_groups: "compute-migrations"\n')
            self.assertEqual(skills.check_skill_cli_command_groups(root), [])

    def test_repo_mapped_skills(self):
        self.assertEqual(skills.check_skill_cli_command_groups(_REPO), [])
        dabs = _REPO / "skills" / "databricks-dabs"
        self.assertEqual(skills.read_cli_command_groups(dabs), ["bundle"])
        docs = _REPO / "skills" / "databricks-docs"
        self.assertEqual(skills.read_cli_command_groups(docs), [])
        manifest = skills.generate_manifest(_REPO)["skills"]
        self.assertEqual(manifest["databricks-dabs"]["commands"], ["bundle"])
        self.assertNotIn("commands", manifest["databricks-docs"])

    def test_key_text_in_prose_is_not_a_field(self):
        # `cli_command_groups:` inside a description, plain or in a block scalar, is
        # text. It must neither raise nor count as the field.
        plain = (
            "---\nname: databricks-prose\n"
            "description: Use cli_command_groups: bundle to map a skill.\n"
            "metadata:\n  version: \"1.0.0\"\n---\n\n# x\n"
        )
        block = (
            "---\nname: databricks-prose\n"
            "description: >-\n  Covers the field.\n  cli_command_groups: air\n"
            "  \"cli_command_groups\": bundle\n"
            "metadata:\n  version: \"1.0.0\"\n---\n\n# x\n"
        )
        for label, text in {"plain": plain, "block scalar": block}.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                skill_dir = root / "skills" / "databricks-prose"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(text)
                self.assertEqual(skills.read_cli_command_groups(skill_dir), [])
                self.assertEqual(skills.check_skill_cli_command_groups(root), [])
                entry = skills.generate_manifest(root)["skills"]["databricks-prose"]
                self.assertNotIn("commands", entry)

    def test_generate_writes_nothing_for_invalid_field(self):
        # generate must reject the field before it writes any output, so a bad
        # SKILL.md leaves no partial manifest, plugins or assets behind.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-bad", '  cli_command_groups: "Bundle"\n')
            with self.assertRaises(ValueError) as ctx:
                skills.generate_all(root, version_override="9.9.9")
            self.assertIn("databricks-bad", str(ctx.exception))
            self.assertFalse((root / "manifest.json").exists())
            self.assertFalse((root / "plugins").exists())
            self.assertFalse((root / "skills" / "databricks-bad" / "assets").exists())


class ProjectFilesTest(unittest.TestCase):
    """`metadata.project_files` lists the glob patterns that point to a skill's project.

    The manifest copies the list to `project_files` only when the field is set. The
    reader fails closed the same way `metadata.cli_command_groups` does.
    """

    def _make_skill(self, root: Path, name: str, metadata_lines: str) -> None:
        _write_metadata_skill(root, name, metadata_lines)

    def test_field_becomes_project_files_list(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(
                root, "databricks-dabs", '  project_files: "databricks.yml, resources/*.yml"\n'
            )
            entry = skills.generate_manifest(root)["skills"]["databricks-dabs"]
            self.assertEqual(entry["project_files"], ["databricks.yml", "resources/*.yml"])
            self.assertEqual(skills.check_skill_project_files(root), [])

    def test_skill_without_field_has_no_project_files_key(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._make_skill(root, "databricks-plain", "")
            entry = skills.generate_manifest(root)["skills"]["databricks-plain"]
            self.assertNotIn("project_files", entry)

    def test_valid_patterns_pass(self):
        valid = {
            "single level": '  project_files: "*.sql"\n',
            "one subfolder": '  project_files: "*/app.yaml, */app.yml"\n',
            "character classes": '  project_files: "[a-z]?.yml, [^x]*.py"\n',
            "trailing comment": '  project_files: "*.sql"  # dbsql\n',
        }
        for label, metadata_lines in valid.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self._make_skill(root, "databricks-ok", metadata_lines)
                self.assertEqual(skills.check_skill_project_files(root), [])
                skills.generate_manifest(root)

    def test_invalid_values_are_rejected(self):
        bad_values = {
            "list form": "  project_files: [databricks.yml]\n",
            "unquoted": "  project_files: databricks.yml\n",
            "block list": "  project_files:\n    - databricks.yml\n",
            "mismatched quote": "  project_files: \"databricks.yml'\n",
            "empty": '  project_files: ""\n',
            "blank": '  project_files: "  "\n',
            "trailing comma": '  project_files: "databricks.yml,"\n',
            "empty entry": '  project_files: "a.yml,,b.yml"\n',
            "duplicate": '  project_files: "a.yml, a.yml"\n',
            "absolute": '  project_files: "/etc/app.yaml"\n',
            "parent folder": '  project_files: "../app.yaml"\n',
            "dot level": '  project_files: "./app.yaml"\n',
            "empty level": '  project_files: "resources//x.yml"\n',
            "three levels": '  project_files: "a/b/c.yml"\n',
            "backslash": '  project_files: "resources\\x.yml"\n',
            "double star": '  project_files: "**/*.yml"\n',
            "unclosed class": '  project_files: "[a.yml"\n',
            "only wildcards": '  project_files: "*/*"\n',
            "space at level start": '  project_files: "resources/ *.yml"\n',
            "quote mark": "  project_files: 'it''s.yml'\n",
            "trailing slash": '  project_files: "resources/"\n',
        }
        for label, metadata_lines in bad_values.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self._make_skill(root, "databricks-bad", metadata_lines)
                errors = skills.check_skill_project_files(root)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("databricks-bad", errors[0])
                with self.assertRaises(ValueError):
                    skills.generate_manifest(root)

    def test_unplaceable_key_fails_closed(self):
        frontmatter = {
            "top level": 'project_files: "databricks.yml"\n',
            "flow mapping": 'metadata: {project_files: "databricks.yml"}\n',
            "nested under a sub-key": (
                'metadata:\n  version: "1.0.0"\n  extra:\n    project_files: "databricks.yml"\n'
            ),
            "list item": 'metadata:\n  version: "1.0.0"\n  - project_files: "databricks.yml"\n',
        }
        for label, text in frontmatter.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                skill_dir = root / "skills" / "databricks-odd"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(
                    f"---\nname: databricks-odd\ndescription: Test skill.\n{text}---\n\n# x\n"
                )
                with self.assertRaises(ValueError):
                    skills.read_project_files(skill_dir)

    def test_quoted_key_is_read(self):
        for key in ('"project_files"', "'project_files'"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self._make_skill(root, "databricks-quoted", f'  {key}: "*.sql"\n')
                self.assertEqual(
                    skills.read_project_files(root / "skills" / "databricks-quoted"), ["*.sql"]
                )

    def test_key_under_another_mapping_is_ignored_by_the_reader(self):
        # The reader reads keys only at the top level or directly under `metadata:`. A key
        # under any other mapping is ignored here.
        frontmatter = {
            "typo'd parent": 'meta:\n  project_files: "databricks.yml"\n',
            "examples item": 'examples:\n  - project_files: "*.sql"\n',
        }
        for label, text in frontmatter.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                skill_dir = root / "skills" / "databricks-odd"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(
                    f"---\nname: databricks-odd\ndescription: Test skill.\n{text}"
                    'metadata:\n  version: "1.0.0"\n---\n\n# x\n'
                )
                self.assertEqual(skills.read_project_files(skill_dir), [])

    def test_key_text_in_prose_is_not_a_field(self):
        plain = (
            "---\nname: databricks-prose\n"
            'description: Use project_files: "*.sql" for SQL projects.\n'
            "metadata:\n  version: \"1.0.0\"\n---\n\n# x\n"
        )
        block = (
            "---\nname: databricks-prose\n"
            "description: >-\n  Covers the field.\n  project_files: \"*.sql\"\n"
            "metadata:\n  version: \"1.0.0\"\n---\n\n# x\n"
        )
        for label, text in {"plain": plain, "block scalar": block}.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                skill_dir = root / "skills" / "databricks-prose"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(text)
                self.assertEqual(skills.read_project_files(skill_dir), [])
                self.assertEqual(skills.check_skill_project_files(root), [])
                entry = skills.generate_manifest(root)["skills"]["databricks-prose"]
                self.assertNotIn("project_files", entry)

    def test_glob_levels_follow_go_path_match(self):
        # Each expectation is what the field accepts for one entry. Where Go's path.Match
        # accepts a pattern the field does not, the field refuses it on purpose: `[!...]`
        # (path.Match has no `!` negation), a reversed range, `**` (path.Match reads it as
        # one `*`), and a file name with no letter or digit outside `[...]` (it matches
        # nearly every file). The values for the other entries come from running Go's
        # path.Match (go1.27) on each one.
        expected = {
            "*": False,
            "?": False,
            "**": False,
            "[**]": False,
            "[!": False,
            "[z-a]": False,
            "*.yml": True,
            "*.*": False,
            "[^.]*": False,
            "*_*": False,
            "*-*": False,
            "[a-z]*": False,
            "x[!a": False,
            "..env": True,
            "a..yml": True,
            "[!]": False,
            "a,b.yml": False,
            " a.yml": False,
            "it's.yml": False,
            "[a-z]?.yml": True,
            "[^x]*.py": True,
            "[a]": False,
            "[a]]": False,
            "a]b": True,
            "[^^]": False,
            "[^!]": False,
            "[a!]": False,
            "[^!a]": False,
            "[*]": False,
            "[?]": False,
            "[!a]": False,
            "[!_]*.yml": False,
            "[a": False,
            "[": False,
            "x[": False,
            "[ab": False,
            "[]": False,
            "[]a]": False,
            "[^]": False,
            "[^]a]": False,
            "[-a]": False,
            "[a-]": False,
            "[a-b-c]": False,
            "[a-z": False,
            "[a-]b]": False,
            "[a-c-]": False,
            "x[]y": False,
            "[a--]": False,
            "[--a]": False,
        }
        for level, accepted in expected.items():
            with self.subTest(level=level):
                error = skills.project_files_error([level])
                self.assertEqual(error is None, accepted, error)

    def test_repo_skills_map_their_project_files(self):
        self.assertEqual(skills.check_skill_project_files(_REPO), [])
        manifest = skills.generate_manifest(_REPO)["skills"]
        self.assertEqual(
            manifest["databricks-dabs"]["project_files"],
            [
                "databricks.yml",
                "databricks.yaml",
                "bundle.yml",
                "bundle.yaml",
                "resources/*.yml",
                "resources/*.yaml",
            ],
        )
        self.assertEqual(
            manifest["databricks-apps"]["project_files"],
            ["app.yaml", "app.yml", "*/app.yaml", "*/app.yml"],
        )
        self.assertEqual(manifest["databricks-dbsql"]["project_files"], ["*.sql", "*/*.sql"])
        # Pipeline projects are found by a `pipelines:` key inside YAML, which a file glob
        # cannot express, so the pipelines skill maps no project files.
        self.assertNotIn("project_files", manifest["databricks-pipelines"])

    def test_committed_manifest_rejects_invalid_project_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            skill_dir = root / "skills" / "databricks-bad"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text("---\nname: databricks-bad\n---\n")
            manifest = {
                "version": "2",
                "skills": {
                    "databricks-bad": {
                        "repo_dir": "skills",
                        "files": ["SKILL.md"],
                        "project_files": ["../app.yaml"],
                    }
                },
            }
            (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            errors = skills.check_manifest_file_references(root)
            self.assertTrue(any("project_files" in e for e in errors), errors)


class QuotedValueTest(unittest.TestCase):
    """A quoted description may span lines and name a metadata key, and the readers accept it.

    A key on a continuation line under another key is text. The readers place keys only at
    the top level and directly under `metadata:`.
    """

    # Each key, and a value for it. The description repeats the value unquoted.
    FIELDS = (
        ("cli_command_groups", "bundle"),
        ("project_files", "*.sql"),
    )
    # The reader for each key. A test calls it on a SKILL.md it has just written.
    READERS = {
        "cli_command_groups": skills.read_cli_command_groups,
        "project_files": skills.read_project_files,
    }
    # Each form puts `{key}: {value}` on a continuation line of a description.
    DESCRIPTION_FORMS = {
        "double quoted": 'description: "Covers bundles. Set\n  {key}: {value} in metadata."\n',
        "single quoted": "description: 'Covers bundles. Set\n  {key}: {value} in metadata.'\n",
        "single quotes doubled": (
            "description: 'It''s the field. Set\n  {key}: {value} in metadata.'\n"
        ),
        "double quotes escaped": (
            'description: "Say \\"hi\\". Set\n  {key}: {value} in metadata."\n'
        ),
        "quoted on the next line": (
            'description:\n  "Covers bundles. Set\n  {key}: {value} in metadata."\n'
        ),
        "literal block": "description: |\n  Covers bundles. Set\n  {key}: {value} in metadata.\n",
        "literal block with a quote": (
            'description: |\n  Say "hi. Set\n  {key}: {value} in metadata.\n'
        ),
        "folded block": "description: >-\n  Covers bundles. Set\n  {key}: {value} in metadata.\n",
        "folded block with an apostrophe": "description: >-\n  Don't stop. Set\n  {key}: {value}\n",
        "block on the next line": "description:\n  |\n  Covers bundles. Set\n  {key}: {value}\n",
        "tagged double quoted": (
            'description: !!str "Covers bundles. Set\n  {key}: {value} in metadata."\n'
        ),
        "anchored single quoted": (
            "description: &d 'Covers bundles. Set\n  {key}: {value} in metadata.'\n"
        ),
        "plain key with spaces": (
            'other key: "Covers bundles. Set\n  {key}: {value} in metadata."\n'
        ),
    }

    def _write_frontmatter(
        self, root: Path, frontmatter: str, name: str = "databricks-quoted"
    ) -> Path:
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(f"---\n{frontmatter}---\n\n# x\n")
        return skill_dir

    def _skill_dir(self, root: Path, frontmatter: str) -> Path:
        return self._write_frontmatter(root, f"name: databricks-quoted\n{frontmatter}")

    def test_quoted_description_naming_a_key_is_text(self):
        for key, value in self.FIELDS:
            for form, template in self.DESCRIPTION_FORMS.items():
                description = template.format(key=key, value=value)
                for has_field in (False, True):
                    with self.subTest(key=key, form=form, has_field=has_field):
                        with tempfile.TemporaryDirectory() as d:
                            root = Path(d)
                            metadata = f'  {key}: "{value}"\n' if has_field else ""
                            skill_dir = self._skill_dir(
                                root, f'{description}metadata:\n  version: "1.0.0"\n{metadata}'
                            )
                            expected = [value] if has_field else []
                            self.assertEqual(self.READERS[key](skill_dir), expected)
                            entry = skills.generate_manifest(root)["skills"]["databricks-quoted"]
                            self.assertEqual(entry["version"], "1.0.0")

    def test_quote_continuing_a_plain_value_is_text(self):
        # A line that continues a plain value is text, even if it starts with a list dash
        # or a quote. That quote must not hide the keys that follow it.
        forms = {
            "list dash": 'description: Steps are\n  - "first step\n',
            "quote": 'description: Steps are\n  "first step\n',
        }
        for key, value in self.FIELDS:
            for form, description in forms.items():
                with self.subTest(key=key, form=form), tempfile.TemporaryDirectory() as d:
                    skill_dir = self._skill_dir(
                        Path(d), f'{description}metadata:\n  version: "1.0.0"\n  {key}: "{value}"\n'
                    )
                    self.assertEqual(self.READERS[key](skill_dir), [value])

    def test_valid_yaml_forms_read_as_expected(self):
        # Valid YAML that a line scanner can misread. Each one reads as its expected value.
        examples = {
            "continuation of a quoted description": (
                "name: databricks-example\n"
                'description: "Covers bundles. Set\n'
                '  cli_command_groups: bundle in metadata."\n'
                "metadata:\n"
                '  version: "1.0.0"\n'
                '  cli_command_groups: "bundle"\n',
                "cli_command_groups",
                ["bundle"],
            ),
            "block body under a list-item mapping": (
                "name: databricks-example\n"
                "description: Example\n"
                "examples:\n"
                "  - title: foo\n"
                "    body: |\n"
                "      cli_command_groups: x\n"
                "metadata:\n"
                '  version: "1.0.0"\n'
                '  cli_command_groups: "bundle"\n',
                "cli_command_groups",
                ["bundle"],
            ),
            "sibling key outside metadata after a list-item mapping": (
                "name: databricks-example\n"
                "description: Example\n"
                "items:\n"
                "  - note:\n"
                "      |\n"
                "      example text\n"
                '    project_files: "*.sql"\n',
                "project_files",
                [],
            ),
            "flow mapping in metadata": (
                "name: databricks-example\n"
                "description: Example\n"
                "metadata:\n"
                '  {author: "Databricks"}\n',
                "cli_command_groups",
                [],
            ),
            "dash-only plain continuation": (
                "name: databricks-example\n"
                "description: Use\n"
                "  -\n"
                '  "from" without quotes\n',
                "cli_command_groups",
                [],
            ),
            "escaped quote in a quoted key": (
                "name: databricks-example\n"
                "description: Example\n"
                "metadata:\n"
                "  'owner''s name': Databricks\n"
                '  project_files: "*.sql"\n',
                "project_files",
                ["*.sql"],
            ),
            "block body under a list-item mapping, project_files": (
                "name: databricks-example\n"
                "description: Example\n"
                "examples:\n"
                "  - title: foo\n"
                "    body: |\n"
                "      project_files: x\n"
                "metadata:\n"
                '  version: "1.0.0"\n'
                '  project_files: "*.sql"\n',
                "project_files",
                ["*.sql"],
            ),
            "block scalar after a list-item sibling": (
                "name: databricks-example\n"
                "description: Example\n"
                "examples:\n"
                "  - title: foo\n"
                "    note: |\n"
                "      project_files: example\n"
                "metadata:\n"
                '  version: "1.0.0"\n'
                '  project_files: "*.sql"\n',
                "project_files",
                ["*.sql"],
            ),
            "flow mapping as a list item": (
                "name: databricks-example\n"
                "description: Example\n"
                "examples:\n"
                '  - {foo: "bar"}\n'
                "metadata:\n"
                '  version: "1.0.0"\n'
                '  cli_command_groups: "bundle"\n',
                "cli_command_groups",
                ["bundle"],
            ),
        }
        for label, (frontmatter, key, expected) in examples.items():
            with self.subTest(example=label), tempfile.TemporaryDirectory() as d:
                skill_dir = self._write_frontmatter(Path(d), frontmatter)
                self.assertEqual(self.READERS[key](skill_dir), expected)

    def test_key_placed_outside_metadata_is_still_refused(self):
        cases = {
            "top level after a plain continuation": (
                'description: Covers\n  - "foo\n{key}: {value}"\n'
            ),
            "repeated under metadata": (
                'metadata:\n  version: "1.0.0"\n  {key}: "{value}"\n  {key}: "{value}"\n'
            ),
            "multi-line flow mapping": (
                'metadata: {{\n  version: "1.0.0", {key}: "{value}"\n}}\n'
            ),
            "nested under a sub-key of metadata": (
                'metadata:\n  version: "1.0.0"\n  extra:\n    {key}: "{value}"\n'
            ),
        }
        for key, value in self.FIELDS:
            for label, template in cases.items():
                with self.subTest(key=key, case=label), tempfile.TemporaryDirectory() as d:
                    skill_dir = self._skill_dir(Path(d), template.format(key=key, value=value))
                    with self.assertRaisesRegex(ValueError, "direct child|more than once"):
                        self.READERS[key](skill_dir)


if __name__ == "__main__":
    unittest.main()
