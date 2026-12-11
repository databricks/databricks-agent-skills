#!/usr/bin/env python3
"""Prepare explicit Genie Migrate requests locally; never submit them."""

import argparse
import json
import re
from pathlib import Path


PROJECT_PATTERN = re.compile(r"projects/[1-9][0-9]*\Z")
MAX_BATCH_SIZE = 500
MAX_SKILL_PATHS = 10
MAX_SKILL_PARAMETER_BYTES = 1000
RESERVED_PREFIXES = ("migration-code-conversion", "migration-chunking")


def normalize_skills(paths):
    """Mirror local shape/parameter checks; the service checks allowed roots/access."""
    if len(paths) > MAX_SKILL_PATHS:
        raise ValueError("At most 10 skill paths may be selected")
    normalized = []
    names = set()
    for original in paths:
        path = original.strip().rstrip("/")
        if not path.startswith("/Workspace/"):
            path = "/Workspace/" + path.lstrip("/")
        parts = path.split("/")[1:]
        if len(parts) < 3 or any(part in ("", ".", "..") for part in parts) or "\\" in path:
            raise ValueError("Skill paths must be canonical workspace folder paths")
        name = parts[-1]
        if name.startswith(RESERVED_PREFIXES):
            raise ValueError("A selected skill name uses a reserved prefix")
        if name in names:
            raise ValueError("Selected skill folder names must be unique")
        names.add(name)
        normalized.append(path)
    # Jobs measures the array serialized inside a JSON string, not raw path bytes.
    array = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    encoded = json.dumps(array, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_SKILL_PARAMETER_BYTES:
        raise ValueError("Encoded skill selection paths exceed 1000 bytes")
    return normalized


def make_requests(project, names, paths, batch_size=MAX_BATCH_SIZE, start_over=False, *, no_custom_skills=False):
    """Build exact-scope request bodies, preserving input order and opaque IDs."""
    if not PROJECT_PATTERN.fullmatch(project):
        raise ValueError("Project must have the form projects/<positive-numeric-id>")
    if not isinstance(names, list) or not names:
        raise ValueError("Names input must be a non-empty JSON array")
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError("Batch size must be between 1 and 500")
    prefix = project + "/files/"
    seen = set()
    for name in names:
        if not isinstance(name, str) or not name.startswith(prefix):
            raise ValueError("Every file name must belong to the selected project")
        file_id = name[len(prefix):]
        if (
            not 1 <= len(file_id) <= 63
            or file_id in (".", "..")
            or any(char in file_id for char in "/\\?#%")
            or any(char.isspace() or ord(char) < 32 for char in file_id)
        ):
            raise ValueError("File IDs must be opaque, single, URL-safe resource segments")
        if name in seen:
            raise ValueError("Duplicate file names are not allowed")
        seen.add(name)
    if paths and no_custom_skills:
        raise ValueError("Cannot select paths and disable custom skills in the same run")
    skills = normalize_skills(paths)
    batches = []
    for offset in range(0, len(names), batch_size):
        request = {
            "names": names[offset:offset + batch_size],
            "start_over": start_over,
        }
        if skills:
            request["skill_selection"] = {"mode": "EXPLICIT", "paths": list(skills)}
        elif no_custom_skills:
            request["skill_selection"] = {"mode": "EXPLICIT"}
        batches.append(request)
    return batches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="projects/<project-id>")
    parser.add_argument("--names", type=Path, required=True, help="JSON array of exact file names")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--skill-path", action="append", default=[], help="Repeat for each selected folder")
    selection.add_argument("--no-custom-skills", action="store_true", help="Disable custom skills for these runs")
    parser.add_argument("--batch-size", type=int, default=MAX_BATCH_SIZE)
    parser.add_argument("--start-over", action="store_true", help="Prepare a rebuild for a SQL-source project targeting SQL or PySpark")
    parser.add_argument("--output-dir", type=Path, required=True, help="A new directory; never overwritten")
    args = parser.parse_args()
    try:
        names = json.loads(args.names.read_text(encoding="utf-8"))
        requests = make_requests(
            args.project, names, args.skill_path, args.batch_size, args.start_over,
            no_custom_skills=args.no_custom_skills,
        )
        # Validate all inputs before creating output. Existing plans are never overwritten.
        args.output_dir.mkdir(parents=True, exist_ok=False)
        batches = []
        for index, request in enumerate(requests, 1):
            filename = f"request-{index:04d}.json"
            (args.output_dir / filename).write_text(
                json.dumps(request, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            batches.append({"request_file": filename, "file_count": len(request["names"])})
        plan = {
            "project": args.project,
            "file_count": len(names),
            "batch_size": args.batch_size,
            "skill_selection": requests[0].get("skill_selection", {"mode": "AUTO"}),
            "start_over": args.start_over,
            "batches": batches,
        }
        (args.output_dir / "plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Cannot prepare batches: {exc}\n")
    print(f"Prepared {len(requests)} request(s) for {len(names)} files in {args.output_dir}")
    print("No requests submitted. Verify review state, target, access, and workspace limits before execution.")


if __name__ == "__main__":
    main()
