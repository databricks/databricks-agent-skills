"""Command-line entry point for the skills generator (sync / generate / validate)."""

import argparse
import json
import sys
from pathlib import Path

from skillsgen.common import META_FILE, load_meta
from skillsgen.discovery import check_codex_metadata, ensure_codex_metadata
from skillsgen.generate import generate_all
from skillsgen.manifest import (
    check_catalog_rules,
    check_manifest_file_references,
    validate_manifest,
)
from skillsgen.plugins import (
    check_generated_plugins,
    check_meta_skill_coverage,
    check_scoped_sources,
)
from skillsgen.bundle import check_generated_bundle
from skillsgen.commands import check_command_templates
from skillsgen.routing import (
    check_generated_routing,
    check_routing_coverage,
    check_routing_patterns,
)
from skillsgen.hooks import (
    check_generated_hooks,
    check_no_orphan_hook_scripts,
)
from skillsgen.validators import (
    check_codex_plugin,
    check_copilot_plugin,
    check_cursor_plugin,
    check_plugin_components,
    check_routing_tables,
    check_skill_cli_command_groups,
    check_bundle_skill_links,
    check_rendered_skill_links,
    check_skill_file_references,
    check_skill_frontmatter,
    skill_catalog_budget_warnings,
    skill_catalog_row_tokens,
    SKILL_CATALOG_TOKEN_LIMIT,
    check_skill_project_files,
)
from skillsgen.render_links import render_skill_links


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manage skills: sync shared assets, generate manifest, validate."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="generate",
        choices=[
            "sync",
            "generate",
            "validate",
            "validate-committed-manifest",
            "render-links",
            "check-rendered",
        ],
        help=(
            "sync: ensure every skill has assets + agents/openai.yaml. "
            "generate: sync + (re)build manifest.json (default). "
            "validate: check assets, metadata, and manifest are up to date. "
            "validate-committed-manifest: before regenerating, check that any "
            "committed manifest.json points only at files present in the repo. "
            "render-links ROOT: rewrite the links of the skills under ROOT for "
            "readers that follow them from their own file (in place). "
            "check-rendered [ROOT]: fail if a skill under ROOT or a plugin bundle holds "
            "a link that is not rendered or does not resolve."
        ),
    )
    parser.add_argument(
        "root",
        nargs="?",
        help="the tree render-links and check-rendered work on (default: this repository)",
    )

    parser.add_argument(
        "--skills-only",
        action="store_true",
        help="check-rendered: check the skill folders but not the plugin bundles",
    )
    args = parser.parse_args()
    if args.root and args.mode not in ("render-links", "check-rendered"):
        parser.error(f"{args.mode} works on this repository and takes no root")
    if args.mode == "render-links" and not args.root:
        # Without a root this would rewrite the editable source in place.
        parser.error("render-links needs the ROOT of the tree to render")
    repo_root = Path(__file__).resolve().parent.parent.parent

    match args.mode:
        case "sync":
            written = ensure_codex_metadata(repo_root)
            print(f"Wrote {written} Codex-metadata file(s)")

        case "generate":
            # The whole sequence (asset sync first, bundle last) lives in
            # generate_all so this CLI and the release bump cannot drift.
            try:
                result = generate_all(repo_root)
            except ValueError as exc:
                print(f"ERROR: cannot generate: {exc}", file=sys.stderr)
                sys.exit(1)
            manifest = result["manifest"]
            print(f"Wrote {result['assets']} Codex-metadata file(s)")
            print(f"Generated {repo_root / 'manifest.json'}")
            print(
                f"Found {len(manifest['skills'])} skill(s): "
                f"{', '.join(manifest['skills'].keys())}"
            )
            print(
                f"Generated {result['plugins']} plugin manifest file(s) from {META_FILE}"
            )
            print(f"Generated {result['routing']} routing file(s) from {META_FILE}")
            print(f"Generated {result['hooks']} hook-wiring file(s) from {META_FILE}")
            print(
                f"Generated {result['bundle']} file(s) in the plugins/databricks/ bundle"
            )

        case "render-links":
            root = Path(args.root) if args.root else repo_root
            changed = render_skill_links(root)
            print(f"Rendered links in {len(changed)} file(s) under {root}")

        case "check-rendered":
            root = Path(args.root) if args.root else repo_root
            rendered_errors = check_rendered_skill_links(root, bundles=not args.skills_only)
            if rendered_errors:
                print(
                    f"ERROR: {root} holds links that readers of published files cannot follow:",
                    file=sys.stderr,
                )
                for err in rendered_errors:
                    print(f"  - {err}", file=sys.stderr)
                sys.exit(1)
            print(f"All links under {root} are rendered and resolve.")

        case "validate-committed-manifest":
            errors = check_manifest_file_references(repo_root)
            if errors:
                print(
                    "ERROR: committed manifest.json points at missing or invalid "
                    "skill files:",
                    file=sys.stderr,
                )
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                sys.exit(1)

            if (repo_root / "manifest.json").exists():
                print("Committed manifest.json references existing skill files.")
            else:
                print("No committed manifest.json found; skipped file-reference check.")

        case "validate":
            ok = True

            metadata_errors = check_codex_metadata(repo_root)
            if metadata_errors:
                print(
                    "ERROR: Skill assets / Codex metadata are out of sync:",
                    file=sys.stderr,
                )
                for err in metadata_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            frontmatter_errors = check_skill_frontmatter(repo_root)
            if frontmatter_errors:
                print(
                    "ERROR: skill SKILL.md frontmatter is invalid:",
                    file=sys.stderr,
                )
                for err in frontmatter_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            catalog_tokens = sum(skill_catalog_row_tokens(repo_root).values())
            print(
                f"Skill catalog: about {catalog_tokens} of "
                f"{SKILL_CATALOG_TOKEN_LIMIT} tokens for Codex-based agents."
            )
            for warning in skill_catalog_budget_warnings(repo_root):
                print(f"WARNING: {warning}", file=sys.stderr)

            cli_command_errors = check_skill_cli_command_groups(repo_root)
            if cli_command_errors:
                print(
                    "ERROR: skill metadata.cli_command_groups is invalid:",
                    file=sys.stderr,
                )
                for err in cli_command_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            project_files_errors = check_skill_project_files(repo_root)
            if project_files_errors:
                print(
                    "ERROR: skill metadata.project_files is invalid:",
                    file=sys.stderr,
                )
                for err in project_files_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            reference_errors = check_skill_file_references(repo_root)
            if reference_errors:
                print(
                    "ERROR: skill files reference paths that do not exist:",
                    file=sys.stderr,
                )
                for err in reference_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            bundle_link_errors = check_bundle_skill_links(repo_root)
            if bundle_link_errors:
                print(
                    "ERROR: a plugin bundle holds links that readers of the copied "
                    "files cannot follow (unrendered skill:// link or broken path):",
                    file=sys.stderr,
                )
                for err in bundle_link_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            catalog_rules_errors = check_catalog_rules(repo_root)
            if catalog_rules_errors:
                print("ERROR: catalog rules file is invalid:", file=sys.stderr)
                for err in catalog_rules_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            if not validate_manifest(repo_root):
                ok = False

            try:
                meta = load_meta(repo_root)
            except (OSError, json.JSONDecodeError) as exc:
                print(
                    f"ERROR: cannot read {META_FILE} (the plugin source of truth): {exc}",
                    file=sys.stderr,
                )
                meta = None
                ok = False

            if meta is not None:
                coverage_errors = check_meta_skill_coverage(repo_root, meta)
                if coverage_errors:
                    print(
                        f"ERROR: {META_FILE} \"skills\" is out of sync with skills/:",
                        file=sys.stderr,
                    )
                    for err in coverage_errors:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                drift_errors = check_generated_plugins(repo_root, meta)
                if drift_errors:
                    print(
                        "ERROR: generated plugin manifests are out of date with "
                        f"{META_FILE}:",
                        file=sys.stderr,
                    )
                    for err in drift_errors:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                routing_drift = check_generated_routing(repo_root, meta)
                if routing_drift:
                    print(
                        "ERROR: generated routing files are out of date with "
                        f"{META_FILE}:",
                        file=sys.stderr,
                    )
                    for err in routing_drift:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                routing_coverage = check_routing_coverage(repo_root, meta)
                if routing_coverage:
                    print(
                        "ERROR: a stable product skill is missing a routing row in "
                        f"{META_FILE}:",
                        file=sys.stderr,
                    )
                    for err in routing_coverage:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                pattern_errors = check_routing_patterns(repo_root, meta)
                if pattern_errors:
                    print(
                        f"ERROR: a routing regex in {META_FILE} does not compile "
                        "(it would crash the prompt router in a real install):",
                        file=sys.stderr,
                    )
                    for err in pattern_errors:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                hook_drift = check_generated_hooks(repo_root, meta)
                if hook_drift:
                    print(
                        "ERROR: generated hook-wiring files are out of date with "
                        f"{META_FILE}:",
                        file=sys.stderr,
                    )
                    for err in hook_drift:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                orphan_hooks = check_no_orphan_hook_scripts(repo_root, meta)
                if orphan_hooks:
                    print(
                        f"ERROR: orphaned hook script(s) not wired into {META_FILE} "
                        '"hooks":',
                        file=sys.stderr,
                    )
                    for err in orphan_hooks:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                source_errors = check_scoped_sources(meta)
                if source_errors:
                    print(
                        "ERROR: a marketplace catalog source is not scoped to the "
                        "plugins/databricks/ bundle:",
                        file=sys.stderr,
                    )
                    for err in source_errors:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

                bundle_drift = check_generated_bundle(repo_root, meta)
                if bundle_drift:
                    print(
                        "ERROR: the plugins/databricks/ bundle is out of date with "
                        "the source (it is a generated copy):",
                        file=sys.stderr,
                    )
                    for err in bundle_drift:
                        print(f"  - {err}", file=sys.stderr)
                    ok = False

            component_errors = check_plugin_components(repo_root)
            if component_errors:
                print(
                    "ERROR: plugin components (hooks/ + commands/) are misconfigured:",
                    file=sys.stderr,
                )
                for err in component_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            cursor_errors = check_cursor_plugin(repo_root)
            if cursor_errors:
                print(
                    "ERROR: .cursor-plugin manifest / components are misconfigured:",
                    file=sys.stderr,
                )
                for err in cursor_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            codex_errors = check_codex_plugin(repo_root)
            if codex_errors:
                print(
                    "ERROR: Codex plugin manifests / hooks are misconfigured:",
                    file=sys.stderr,
                )
                for err in codex_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            copilot_errors = check_copilot_plugin(repo_root)
            if copilot_errors:
                print(
                    "ERROR: Copilot plugin manifests / hooks are misconfigured:",
                    file=sys.stderr,
                )
                for err in copilot_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            routing_errors = check_routing_tables(repo_root)
            if routing_errors:
                print(
                    "ERROR: routing tables (router + Cursor rule) are out of sync:",
                    file=sys.stderr,
                )
                for err in routing_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            template_errors = check_command_templates(repo_root)
            if template_errors:
                print(
                    "ERROR: command templates (commands/*.md) are malformed:",
                    file=sys.stderr,
                )
                for err in template_errors:
                    print(f"  - {err}", file=sys.stderr)
                ok = False

            if not ok:
                print(
                    "\nRun `python3 scripts/skills.py generate` to regenerate "
                    "manifest.json and every target's plugin.json + marketplace.json "
                    f"from {META_FILE}, then commit the result. For coverage errors, "
                    f"add the missing skill to {META_FILE} \"skills\" first.",
                    file=sys.stderr,
                )
                sys.exit(1)

            print("Everything is up to date.")
