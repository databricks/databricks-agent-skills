#!/usr/bin/env python3
"""Unit tests for the databricks-context SessionStart hook.

Covers the pure pieces (config parsing, sanitization, platform dialects) and
the build_context wiring around them. Stdlib-only; run the suite with:
python3 -m unittest discover -s tests -p "*_test.py"
"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_HOOKS_DIR = Path(__file__).resolve().parent.parent / "hooks"
_spec = importlib.util.spec_from_file_location(
    "databricks_context", _HOOKS_DIR / "databricks-context.py"
)
ctx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctx)


class ConfigProfilesTest(unittest.TestCase):
    def _write_cfg(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
        f.write(text)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_parses_profiles_and_skips_internal_sections(self):
        cfg = self._write_cfg(
            "[DEFAULT]\nhost = https://x\n\n[__settings__]\nfoo = 1\n\n[prod]\nhost = https://y\n"
        )
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": cfg}):
            path, names, default = ctx.config_profiles()
        self.assertEqual(path, cfg)
        self.assertEqual(names, ["DEFAULT", "prod"])
        self.assertIsNone(default)

    def test_default_profile_from_settings(self):
        cfg = self._write_cfg(
            "[DEFAULT]\nhost = https://x\n\n[__settings__]\ndefault_profile = prod\n\n"
            "[prod]\nhost = https://y\n"
        )
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": cfg}):
            _, names, default = ctx.config_profiles()
        self.assertEqual(names, ["DEFAULT", "prod"])
        self.assertEqual(default, "prod")

    def test_default_profile_key_outside_settings_ignored(self):
        cfg = self._write_cfg(
            "[__settings__]\nfoo = 1\n\n[prod]\ndefault_profile = nope\nhost = https://y\n"
        )
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": cfg}):
            _, _, default = ctx.config_profiles()
        self.assertIsNone(default)

    def test_missing_file_gives_no_profiles(self):
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": "/nonexistent/nope.cfg"}):
            _, names, default = ctx.config_profiles()
        self.assertEqual(names, [])
        self.assertIsNone(default)

    def test_oversized_file_is_skipped(self):
        cfg = self._write_cfg("[DEFAULT]\n" + "x = y\n" * 200_000)
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": cfg}):
            _, names, _ = ctx.config_profiles()
        self.assertEqual(names, [])


class SanitizeTest(unittest.TestCase):
    def test_strips_control_chars_and_newlines(self):
        self.assertEqual(ctx._sanitize("a\nb\x00c"), "a b c")

    def test_truncates_long_values(self):
        out = ctx._sanitize("x" * 200, limit=10)
        self.assertTrue(out.endswith("…"))
        self.assertLessEqual(len(out), 10)

    def test_plain_value_unchanged(self):
        self.assertEqual(ctx._sanitize("e2-dogfood"), "e2-dogfood")


class BuildContextTest(unittest.TestCase):
    def test_cli_missing_points_at_setup(self):
        with mock.patch.object(ctx.shutil, "which", return_value=None):
            out = ctx.build_context()
        self.assertIn("/databricks:setup", out)

    def test_no_profiles_message_uses_basename_only(self):
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": "/secret/dir/custom.cfg"}), \
             mock.patch.object(ctx.shutil, "which", return_value="/usr/bin/databricks"), \
             mock.patch.object(ctx, "cli_version", return_value=(1, 2, 3)):
            out = ctx.build_context()
        self.assertIn("custom.cfg", out)
        self.assertNotIn("/secret/dir", out)

    def test_default_profile_shown_in_banner(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
        f.write("[__settings__]\ndefault_profile = prod\n\n[prod]\nhost = https://y\n")
        f.close()
        self.addCleanup(os.unlink, f.name)
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": f.name}), \
             mock.patch.object(ctx.shutil, "which", return_value="/usr/bin/databricks"), \
             mock.patch.object(ctx, "cli_version", return_value=(1, 2, 3)):
            out = ctx.build_context()
        self.assertIn("Default profile", out)
        self.assertIn("`prod`", out)

    def _banner_with_profiles(self, env):
        f = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
        f.write("[__settings__]\ndefault_profile = prod\n\n[prod]\nhost = https://y\n\n[dev]\nhost = https://z\n")
        f.close()
        self.addCleanup(os.unlink, f.name)
        with mock.patch.dict(os.environ, {"DATABRICKS_CONFIG_FILE": f.name, **env}), \
             mock.patch.object(ctx.shutil, "which", return_value="/usr/bin/databricks"), \
             mock.patch.object(ctx, "cli_version", return_value=(1, 2, 3)):
            return ctx.build_context()

    def test_without_env_profile_the_user_chooses(self):
        out = self._banner_with_profiles({"DATABRICKS_CONFIG_PROFILE": ""})
        self.assertIn("Never auto-select a profile", out)
        # A profile that the user names with --profile is their choice too, so it is used without asking.
        self.assertIn("unless the user gave one with `--profile` or DATABRICKS_CONFIG_PROFILE", out)

    def test_env_profile_is_used_without_asking(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("DATABRICKS_HOST", None)
            out = self._banner_with_profiles({"DATABRICKS_CONFIG_PROFILE": "dev"})
        self.assertNotIn("Never auto-select", out)
        self.assertNotIn("Default profile", out)
        self.assertIn("`dev`, so the environment already selects the workspace", out)
        self.assertIn("commands without `--profile` use that profile", out)
        self.assertIn("do not ask which profile to use unless", out)

    def test_env_host_overrides_the_env_profile(self):
        out = self._banner_with_profiles(
            {"DATABRICKS_CONFIG_PROFILE": "dev", "DATABRICKS_HOST": "https://x"}
        )
        self.assertIn("overrides that profile's host", out)
        self.assertNotIn("use that profile", out)


class PlatformTest(unittest.TestCase):
    """The --platform flag picks command names and the output envelope."""

    def test_default_platform_is_claude(self):
        self.assertEqual(ctx._platform_from_argv([]), "claude")
        self.assertEqual(ctx._platform_from_argv(["--other", "x"]), "claude")

    def test_cursor_platform_parsed(self):
        self.assertEqual(ctx._platform_from_argv(["--platform", "cursor"]), "cursor")
        self.assertEqual(ctx._platform_from_argv(["--platform=cursor"]), "cursor")

    def test_unknown_platform_falls_back_to_claude(self):
        # A wiring typo must degrade to a working hook, never a broken one.
        self.assertEqual(ctx._platform_from_argv(["--platform", "vim"]), "claude")
        self.assertEqual(ctx._platform_from_argv(["--platform"]), "claude")

    def test_cursor_banner_uses_cursor_command_names(self):
        with mock.patch.object(ctx.shutil, "which", return_value=None):
            out = ctx.build_context(platform="cursor")
        self.assertIn("/databricks-setup", out)
        self.assertNotIn("/databricks:setup", out)

    def test_claude_output_envelope(self):
        out = json.loads(ctx.render_output("banner", "claude"))
        self.assertEqual(
            out["hookSpecificOutput"],
            {"hookEventName": "SessionStart", "additionalContext": "banner"},
        )

    def test_cursor_output_envelope(self):
        out = json.loads(ctx.render_output("banner", "cursor"))
        self.assertEqual(out, {"additional_context": "banner"})


if __name__ == "__main__":
    unittest.main()
