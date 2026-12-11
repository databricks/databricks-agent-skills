#!/usr/bin/env python3
"""Tests for skill content digests (skillsgen/digest.py) and their place in the manifest.

Stdlib-only; run with:
  python3 -m unittest discover -s tests -p "*_test.py"
"""
import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("skills", _REPO / "scripts" / "skills.py")
assert _spec is not None
assert _spec.loader is not None
skills = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(skills)


def _skill_md(name: str, version: str | None = '"0.1.0"', uri: str | None = None) -> str:
    metadata = []
    if version is not None:
        metadata.append(f"  version: {version}")
    if uri is not None:
        metadata.append(f"  databricks-uri: {uri}")
    block = "metadata:\n" + "\n".join(metadata) + "\n" if metadata else ""
    return f"---\nname: {name}\ndescription: A skill.\n{block}---\n\n# {name}\n"


class SkillDigestTest(unittest.TestCase):
    FILES = {"SKILL.md": b"# skill\n", "references/a.md": b"a\n", "assets/icon.png": b"\x89PNG\x00"}

    def test_digest_pins_algorithm(self):
        # Any reader can recompute the digest from a path and SHA-256 listing.
        expected = hashlib.sha256()
        for path, content in sorted(self.FILES.items()):
            expected.update(f"{path}\0{hashlib.sha256(content).hexdigest()}\n".encode())
        digest, _ = skills.digest_files(self.FILES)
        self.assertEqual(digest, "sha256:" + expected.hexdigest())

    def test_same_input_same_digest(self):
        self.assertEqual(skills.digest_files(self.FILES), skills.digest_files(dict(self.FILES)))

    def test_order_independent(self):
        reordered = dict(reversed(list(self.FILES.items())))
        self.assertEqual(skills.digest_files(self.FILES)[0], skills.digest_files(reordered)[0])

    def test_one_byte_change_changes_digest(self):
        changed = {**self.FILES, "references/a.md": b"b\n"}
        self.assertNotEqual(skills.digest_files(self.FILES)[0], skills.digest_files(changed)[0])

    def test_renamed_added_or_removed_file_changes_digest(self):
        base = skills.digest_files(self.FILES)[0]
        renamed = {("references/c.md" if p == "references/a.md" else p): c for p, c in self.FILES.items()}
        added = {**self.FILES, "extra.md": b""}
        removed = {p: c for p, c in self.FILES.items() if p != "references/a.md"}
        for variant in (renamed, added, removed):
            self.assertNotEqual(base, skills.digest_files(variant)[0])

    def test_per_file_digests(self):
        _, file_digests = skills.digest_files(self.FILES)
        self.assertEqual(sorted(file_digests), sorted(self.FILES))
        for path, content in self.FILES.items():
            self.assertEqual(file_digests[path], "sha256:" + hashlib.sha256(content).hexdigest())

    def test_digest_is_not_a_plain_concatenation(self):
        # "a" + "bc" and "ab" + "c" must not collide.
        first = skills.skill_digest({"a": "bc"})
        second = skills.skill_digest({"ab": "c"})
        self.assertNotEqual(first, second)


class ManifestDigestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        skill = self.root / "skills" / "alpha"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_text(_skill_md("alpha"))
        (skill / "references" / "a.md").write_text("a\n")

    def _entry(self) -> dict:
        return skills.generate_manifest(self.root)["skills"]["alpha"]

    def test_entry_carries_digests_of_its_files(self):
        entry = self._entry()
        self.assertEqual(sorted(entry["file_digests"]), entry["files"])
        contents = {path: (self.root / "skills" / "alpha" / path).read_bytes() for path in entry["files"]}
        self.assertEqual((entry["digest"], entry["file_digests"]), skills.digest_files(contents))

    def test_manifest_is_deterministic_and_tracks_changes(self):
        before = self._entry()
        self.assertEqual(before, self._entry())
        (self.root / "skills" / "alpha" / "references" / "a.md").write_text("b\n")
        after = self._entry()
        self.assertNotEqual(before["digest"], after["digest"])
        self.assertNotEqual(before["file_digests"]["references/a.md"], after["file_digests"]["references/a.md"])
        self.assertEqual(before["file_digests"]["SKILL.md"], after["file_digests"]["SKILL.md"])

    def test_existing_keys_are_unchanged(self):
        # Additive: a reader of the earlier format sees the same keys and values.
        self.assertTrue({"version", "description", "repo_dir", "files"} <= set(self._entry()))


if __name__ == "__main__":
    unittest.main()
