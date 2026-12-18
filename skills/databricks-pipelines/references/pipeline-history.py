#!/usr/bin/env python3
"""Show recent pipeline updates without starting a run."""

from __future__ import annotations

import argparse
import json
import os
import re
import runpy
import subprocess
import sys
import textwrap
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

graph = runpy.run_path(str(Path(__file__).with_name("pipeline-graph-renderer.py")))
pages = graph["pages"]
clean_text = graph["clean_text"]


def _outputs(data) -> list[dict]:
    inputs = set()
    for flow in data.flows.values():
        inputs.update(flow.get("input_datasets") or [])
        inputs.update(s.get("name") for s in flow.get("input_sources") or [] if s.get("internal"))

    targets = {name: graph["flow_output"](flow) for name, flow in data.flows.items()}
    leaves = {target for target in targets.values() if target and target not in inputs}
    outputs = []
    for name, target in sorted(targets.items()):
        if target not in leaves:
            continue
        progress = data.progress.get(name, {})
        if progress.get("status") in {"EXCLUDED", "SKIPPED"}:
            continue
        count, _ = progress.get("metrics", {}).get("num_output_rows", (None, None))
        if isinstance(count, str) and count.isascii() and count.isdecimal():
            count = int(count)
        if type(count) is not int or count < 0:
            count = None
        outputs.append({"dataset": target, "flow": name, "num_output_rows": count})
    return outputs


def _output_lines(outputs: list[dict]) -> list[str]:
    writers = Counter(output["dataset"] for output in outputs)
    names = Counter(target.rsplit(".", 1)[-1] for target in writers)
    lines = []
    for output in outputs:
        target = output["dataset"]
        short = target.rsplit(".", 1)[-1]
        label = short if names[short] == 1 else target
        if writers[target] > 1:
            label += f" ({output['flow']})"
        count = output["num_output_rows"]
        rows = "— rows" if count is None else f"{count:,} {'row' if count == 1 else 'rows'}"
        lines.append(f"{rows} in {label}")
    return lines or ["—"]


def _exception_message(exception: dict, code: str) -> str:
    message = (exception.get("message") or "").removeprefix(f"[{code}]").strip()
    params = exception.get("message_parameters") or {}
    if code == "UNAUTHORIZED_ACCESS":
        # The first line often says only "Unauthorized access". Omit the principal from the report.
        report = params.get("report") or message
        denied = re.search(r"does not have ([A-Z_ ]+) on [\w ]+ '([^'\r\n]+)'", report)
        if denied:
            return f"Missing {denied[1]} on {denied[2]}"
    if code.endswith("UC_TABLE_ALREADY_EXISTS") and params.get("identifier"):
        return params["identifier"]
    if not message:
        return ""
    # Keep stack frames and source code out of the summary.
    lines = message.splitlines()
    summary = lines[-1] if lines[0].startswith("Traceback (most recent call last)") else lines[0]
    return summary.rstrip(":")


def _failure(pipeline_id: str, update_id: str, profile: str, deadline: float) -> str | None:
    events = pages(
        f"/api/2.0/pipelines/{pipeline_id}/events",
        {"filter": f"update_id = '{update_id}'", "max_results": 250},
        "events",
        profile,
        deadline,
    )
    for event in events:
        if (event.get("origin") or {}).get("update_id") != update_id or event.get("level") != "ERROR":
            continue
        for exception in (event.get("error") or {}).get("exceptions") or []:
            code = exception.get("error_class") or ""
            message = _exception_message(exception, code)
            if code or message:
                reason = " — ".join(filter(None, (code, message)))
                return textwrap.shorten(reason, width=80, placeholder="…")
    return None


def _details(update: dict, pipeline_id: str, profile: str, deadline: float) -> dict:
    try:
        if update["state"] == "FAILED":
            return {"failure": _failure(pipeline_id, str(UUID(update["update_id"])), profile, deadline)}
        if update["state"] == "COMPLETED" and not (update.get("validate_only") or update.get("test_only")):
            return {"outputs": _outputs(graph["collect"](pipeline_id, update["update_id"], profile, deadline))}
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {"details_unavailable": True}
    return {}


def _detail_lines(update: dict) -> list[str]:
    if "outputs" in update:
        return _output_lines(update["outputs"])
    kind = "test only" if update["test_only"] else "dry run" if update["validate_only"] else ""
    if update.get("details_unavailable"):
        return ["details unavailable"]
    if update["state"] == "FAILED":
        failure = update.get("failure") or "—"
        return [f"{kind} · {failure}" if kind else failure]
    return [kind or "—"]


def _timing(update: dict, now: datetime) -> tuple[str, int | None]:
    if update.get("creation_time") is None:
        return "—", None
    start = datetime.fromtimestamp(update["creation_time"] / 1000, timezone.utc)
    days = (now.date() - start.date()).days
    elapsed = int((now - start).total_seconds())
    if days == 1:
        when = f"yesterday {start:%H:%M}"
    elif days > 1:
        when = f"{days} days ago {start:%H:%M}"
    elif elapsed < 0:
        when = f"{start:%Y-%m-%d %H:%M}"
    elif elapsed >= 3600:
        when = f"{elapsed // 3600}h ago"
    else:
        when = f"{elapsed // 60}m ago" if elapsed >= 60 else "just now"

    if update.get("end_time"):
        end = datetime.fromisoformat(update["end_time"].replace("Z", "+00:00"))
        elapsed = int((end - start).total_seconds())
    elif update["state"] != "RUNNING":
        return when, None
    return when, elapsed if elapsed >= 0 else None


def _render(rows: list[tuple[str, str, str, list[str]]], color: bool) -> str:
    def paint(text: str, style: str) -> str:
        return f"\033[{style}m{text}\033[0m" if color else text

    lines = [paint("Run history", "1;38;2;245;112;82")]
    width = max(10, max(len("ok" if state == "COMPLETED" else state) for state, *_ in rows) + 4)
    when_width = max(18, max(len(when) for _, when, _, _ in rows) + 2)
    duration_width = max(10, max(len(duration) for _, _, duration, _ in rows) + 2)
    for state, when, duration, details in rows:
        if state == "COMPLETED":
            status = paint("✓", "38;2;90;201;116") + " ok" + " " * (width - 4)
        elif state == "FAILED":
            status = paint("✗ FAILED", "38;2;218;53;91") + " " * (width - 8)
        else:
            status = (("■ " if state == "CANCELED" else "● ") + state).ljust(width)
        timing = f"{when:<{when_width}}{duration:<{duration_width}}"
        prefix = f"  {status}{paint(timing, '90')}"
        for detail in details:
            text = " ".join(clean_text(detail).split())
            lines.append(prefix + paint(text, "90"))
            prefix = " " * (2 + width + len(timing))
    return "\n".join(lines)


def _select_updates(pipeline_id: str, profile: str, limit: int, last_failure: bool, deadline: float) -> list[dict]:
    result = graph["cli"](["pipelines", "history", pipeline_id], profile, deadline - time.monotonic())
    if not isinstance(result, dict) or "Updates" not in result:
        raise ValueError("Unexpected response from databricks pipelines history")
    updates = result["Updates"]
    if updates is None:
        return []
    if not isinstance(updates, list):
        raise ValueError("Unexpected response from databricks pipelines history")

    # The CLI omits end_time and explore_only. A new run can shift the API pages between reads.
    metadata = pages(
        f"/api/2.0/pipelines/{pipeline_id}/updates",
        {"max_results": 100 if last_failure else min(limit, 100)},
        "updates",
        profile,
        deadline,
    )
    by_id = {}

    def supplement(update: dict) -> None:
        update_id = update["update_id"]
        if update_id not in by_id:
            try:
                for row in metadata:
                    by_id[row["update_id"]] = {k: row[k] for k in ("end_time", "explore_only") if k in row}
                    if row["update_id"] == update_id:
                        break
            except (ValueError, OSError, subprocess.TimeoutExpired):
                print(
                    "Could not read extra update details. Some durations and run types may be missing.", file=sys.stderr
                )
        for key, value in by_id.pop(update_id, {}).items():
            update.setdefault(key, value)

    selected = []
    for update in updates:
        if not isinstance(update, dict) or not update.get("update_id") or not update.get("state"):
            raise ValueError("Unexpected response from databricks pipelines history")
        if last_failure and not selected and update["state"] != "FAILED":
            continue
        if "explore_only" not in update or "end_time" not in update:
            supplement(update)
        if update.get("explore_only"):
            continue
        selected.append(update)
        if len(selected) == limit:
            break
    return selected


def history(
    pipeline_id: str, profile: str, limit: int, last_failure: bool, now: datetime, color: bool, output: str
) -> str:
    deadline = time.monotonic() + 60
    selected = _select_updates(pipeline_id, profile, limit, last_failure, deadline)
    runs = []
    for update in selected:
        when, seconds = _timing(update, now)
        runs.append(
            {
                "update_id": update["update_id"],
                "state": clean_text(update["state"]),
                "creation_time": update.get("creation_time"),
                "when": when,
                "duration_seconds": seconds,
                "validate_only": bool(update.get("validate_only")),
                "test_only": bool(update.get("test_only")),
                **_details(update, pipeline_id, profile, deadline),
            }
        )
    if output == "json":
        return json.dumps({"pipeline_id": pipeline_id, "updates": runs}, indent=2)
    if not runs:
        return "Run history\n  " + ("No failed updates found." if last_failure else "No updates recorded yet.")
    rows = []
    for run in runs:
        seconds = run["duration_seconds"]
        duration = "—" if seconds is None else f"{seconds // 60}m {seconds % 60:02}s"
        rows.append((run["state"], run["when"], duration, _detail_lines(run)))
    return _render(rows, color)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pipeline_id", type=lambda value: str(UUID(value)))
    parser.add_argument("--profile", required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--output", "-o", choices=("text", "json"), default="text")
    parser.add_argument("--last-failure", action="store_true")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    try:
        now = datetime.now(timezone.utc)
        print(history(args.pipeline_id, args.profile, args.limit, args.last_failure, now, color, args.output))
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Could not read pipeline history: {clean_text(error)}\n")


if __name__ == "__main__":
    main()
