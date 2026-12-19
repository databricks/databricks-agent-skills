#!/usr/bin/env python3
"""Show a Unity Catalog table's schema and sample rows."""

from __future__ import annotations

import argparse
import json
import os
import runpy
import subprocess
import sys
import unicodedata
from pathlib import Path

graph = runpy.run_path(str(Path(__file__).with_name("pipeline-graph-renderer.py")))
cli = graph["cli"]
clean_text = graph["clean_text"]

MAX_PREVIEW_ROWS = 100


def _read_table(args: argparse.Namespace) -> dict:
    metadata = cli(["tables", "get", args.table], args.profile, 30)
    fields = metadata.get("columns") if isinstance(metadata, dict) else None
    if not isinstance(fields, list) or not fields or any(not isinstance(c, dict) or not c.get("name") for c in fields):
        raise ValueError("No column metadata available for this table")
    columns = [{"name": col["name"], "type": col.get("type_text") or col.get("type_name") or "—"} for col in fields]
    table = {"table": args.table, "table_type": metadata.get("table_type"), "columns": columns}
    if not args.schema:
        command = ["pipelines", "show", args.table, "--limit", str(args.limit)]
        if args.warehouse_id:
            command.extend(["--warehouse-id", args.warehouse_id])
        rows = cli(command, args.profile, 120)
        # Don't silently drop a column added between the metadata and sample reads.
        names = {col["name"] for col in columns}
        if not isinstance(rows, list) or any(not isinstance(row, dict) or row.keys() != names for row in rows):
            raise ValueError("Preview columns differ from the table schema. Retry the preview.")
        table["rows"] = rows
    return table


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text if not unicodedata.combining(c))


def _cell(text: str, width: int, numeric: bool = False) -> str:
    if _width(text) > width:
        text = text[: width - 1]
        while _width(text) >= width:
            text = text[:-1]
        text += "…"
    pad = " " * (width - _width(text))
    return pad + text if numeric else text + pad


def _render(table: dict, width: int, color: bool, limit: int) -> str:
    def paint(text: str, rgb: str) -> str:
        return f"\033[38;2;{rgb}m{text}\033[0m" if color else text

    def muted(text: str) -> str:
        return paint(text, "167;165;165")

    def heading(text: str) -> str:
        return paint(text, "255;103;75")

    columns = table["columns"]
    names = [clean_text(c["name"]) for c in columns]
    types = [clean_text(c["type"]) for c in columns]
    types = [t.upper() if "<" not in t else t for t in types]
    kind = (table["table_type"] or "TABLE").replace("_", " ").capitalize()
    lines = [heading("◆") + " "]
    used = 2
    for char in clean_text(table["table"]):
        size = _width(char)
        if used + size > width:
            lines.append("  ")
            used = 2
        lines[-1] += char
        used += size
    for label in (clean_text(kind), f"{len(columns)} {'column' if len(columns) == 1 else 'columns'}"):
        if used + 5 + _width(label) > width:
            lines.append("  " + muted(label))
            used = 2 + _width(label)
        else:
            lines[-1] += muted("  ·  " + label)
            used += 5 + _width(label)
    lines.extend(["", "  " + heading("Columns")])
    name_width = min(max(6, *map(_width, names)), (width - 9) // 2)
    type_width = min(max(4, *map(_width, types)), width - 9 - name_width)

    def rule(chars: str) -> str:
        return "  " + muted(chars[0] + "─" * (name_width + 2) + chars[1] + "─" * (type_width + 2) + chars[2])

    def schema_row(name: str, dtype: str) -> str:
        bar = muted("│")
        return f"  {bar} {name} {bar} {dtype} {bar}"

    lines.extend(
        [rule("┌┬┐"), schema_row(muted("Column".ljust(name_width)), muted("Type".ljust(type_width))), rule("├┼┤")]
    )
    for name, dtype in zip(names, types):
        lines.append(schema_row(paint(_cell(name, name_width), "251;190;175"), _cell(dtype, type_width)))
    lines.append(rule("└┴┘"))
    if "rows" not in table:
        return "\n".join(lines)

    rows = table["rows"]
    count = f"{len(rows)} {'row' if len(rows) == 1 else 'rows'}"
    lines.extend(["", "  " + heading("Preview") + "  " + muted(count)])
    if not rows:
        lines.append(muted("  No rows returned."))
        return "\n".join(lines)

    values = [[clean_text(row[c["name"]]) if row[c["name"]] is not None else "NULL" for c in columns] for row in rows]
    numeric = {"TINYINT", "SMALLINT", "INT", "BIGINT", "FLOAT", "DOUBLE", "DECIMAL"}
    right = [dtype.partition("(")[0] in numeric for dtype in types]
    # Reserve room for at least two columns so the first can repeat as a row reference.
    cap = min(40, (width - 4) // 2)
    widths = [min(cap, max(_width(name), *(_width(row[i]) for row in values))) for i, name in enumerate(names)]
    group = [0]
    remaining = width - 2 - widths[0]

    def display(indices: list[int]) -> None:
        def line(row: list[str]) -> str:
            return "  " + "  ".join(_cell(row[i], widths[i], right[i]) for i in indices).rstrip()

        lines.append(muted(line(names)))
        lines.extend(line(row) for row in values)

    for i in range(1, len(columns)):
        if widths[i] + 2 > remaining:
            display(group)
            lines.append("")
            group = [0]
            remaining = width - 2 - widths[0]
        group.append(i)
        remaining -= widths[i] + 2
    display(group)
    footer = f"  Showing {count}"
    if len(rows) == limit and limit < MAX_PREVIEW_ROWS:
        hint = f"Use --limit {min(MAX_PREVIEW_ROWS, max(20, limit * 2))}"
        footer += ("  ·  " if len(footer) + 5 + len(hint) <= width else "\n  ") + hint
    lines.extend(["", muted(footer)])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", help="catalog.schema.table")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--warehouse-id")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--limit", type=int, default=5, help=f"Sample 1 to {MAX_PREVIEW_ROWS} rows (default 5)")
    options.add_argument("--schema", action="store_true")
    parser.add_argument("--max-width", type=int)
    parser.add_argument("--output", "-o", choices=("text", "json"), default="text")
    args = parser.parse_args()
    parts = args.table.split(".")
    if len(parts) != 3 or not all(parts):
        parser.error("Expected catalog.schema.table")
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.limit > MAX_PREVIEW_ROWS:
        parser.error(f"--limit cannot exceed {MAX_PREVIEW_ROWS} rows")
    width = args.max_width if args.max_width is not None else graph["terminal_width"]()
    if args.output == "text" and width < 24:
        parser.error("Use at least 24 columns or --output json")
    try:
        table = _read_table(args)
        if args.output == "json":
            print(json.dumps(table, indent=2))
        else:
            print(_render(table, width, sys.stdout.isatty() and "NO_COLOR" not in os.environ, args.limit))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Could not preview table: {clean_text(error)}\n")


if __name__ == "__main__":
    main()
