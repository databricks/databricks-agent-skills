#!/usr/bin/env python3
"""Preview a published table or illustrate a proposed pipeline output offline."""

from __future__ import annotations

import argparse
import json
import os
import re
import runpy
import subprocess
import sys
import unicodedata
from pathlib import Path

graph = runpy.run_path(str(Path(__file__).with_name("pipeline-graph-renderer.py")))
cli = graph["cli"]
clean_text = graph["clean_text"]

MAX_PREVIEW_ROWS = 100
MARKDOWN_WIDTH = 48  # Allow for the chat gutter in a 50-column pane.


def _read_projection(schema_only: bool) -> dict:
    data = json.load(sys.stdin)
    name = data.get("table") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Expected a dataset name in the table field")
    columns = data.get("columns")
    if not isinstance(columns, list) or not columns:
        raise ValueError("Provide the projected columns in output order")
    source = data.get("schema_source", "code")
    if source not in ("code", "dry_run"):
        raise ValueError("Expected schema_source to be code or dry_run")
    names = set()
    fields = []
    for column in columns:
        if not isinstance(column, dict) or not all(isinstance(v, str) for v in column.values()):
            raise ValueError("Expected column names, types and expressions as strings")
        key = column.get("name", "").strip()
        if not key or key.casefold() in names:
            raise ValueError("Projected columns need distinct, nonempty names")
        names.add(key.casefold())
        fields.append({"name": key, "type": column.get("type") or "unknown", "from": column.get("from") or "—"})
    table = {"table": name, "columns": fields, "schema_source": source, "illustrative": True}
    if schema_only:
        return table
    rows = data.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5:
        raise ValueError("Provide one to five illustrative rows or use --schema")
    keys = [field["name"] for field in fields]
    if any(not isinstance(row, list) or len(row) != len(keys) for row in rows):
        raise ValueError("Each illustrative row must have one value per projected column")
    table["rows"] = [dict(zip(keys, row)) for row in rows]
    return table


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


def _render(table: dict, width: int, color: bool, limit: int, *, markdown: bool = False) -> str:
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
    if table.get("illustrative"):
        return _render_projection(table, names, types, width, markdown, heading, muted)

    name = clean_text(table["table"])
    kind = (table["table_type"] or "TABLE").replace("_", " ").capitalize()
    lines = [heading("◆") + " "]
    used = 2
    for char in name:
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
    lines.extend(_row_lines(table, names, types, width, muted))
    footer = f"  Showing {count}"
    if len(rows) == limit and limit < MAX_PREVIEW_ROWS:
        hint = f"Use --limit {min(MAX_PREVIEW_ROWS, max(20, limit * 2))}"
        footer += ("  ·  " if len(footer) + 5 + len(hint) <= width else "\n  ") + hint
    lines.extend(["", muted(footer)])
    return "\n".join(lines)


def _render_projection(table, names, types, width, markdown, heading, muted) -> str:
    name = clean_text(table["table"])
    title = "projected shape + example rows" if "rows" in table else "projected shape"
    lines = []
    # Keep arbitrary identifiers inside the data block, out of Markdown headings.
    if _width(name + " — " + title) <= width - 3 and (not markdown or re.fullmatch(r"[\w. -]+", name)):
        title = f"{name} — {title}"
    else:
        title = "Projected shape" if _width(title) > width - 3 else title.capitalize()
        lines.append("  " + _cell(name, width - 2).rstrip())
    sources = [clean_text(c["from"]) for c in table["columns"]]
    name_width = min(max(6, *map(_width, names)), (width - 6) // 3)
    type_width = min(max(4, *map(_width, types)), (width - 6 - name_width) // 2)
    available = width - name_width - type_width
    compact = max(map(_width, sources)) > available - 6
    indent, gap = ("", " ") if compact else ("  ", "  ")
    source_width = available - len(indent) - 2 * len(gap)
    lines.append(muted(f"{indent}{'column':<{name_width}}{gap}{'type':<{type_width}}{gap}from"))
    for name, dtype, source in zip(names, types, sources):
        origin = _cell(source, source_width).rstrip()
        lines.append(f"{indent}{_cell(name, name_width)}{gap}{_cell(dtype, type_width)}{gap}{origin}")
    if "rows" in table:
        lines.append("")
        lines.extend(_row_lines(table, names, types, width, muted, indent=indent))
    source = "Dry-run schema" if table["schema_source"] == "dry_run" else "Inferred from code"
    labels = ["Illustrative rows", source, "No live data queried."] if "rows" in table else [source]
    footer = indent + labels[0]
    for label in labels[1:]:
        if _width(footer + " · " + label) > width:
            lines.append(muted(footer))
            footer = indent + label
        else:
            footer += " · " + label
    lines.append(muted(footer))
    body = "\n".join(lines)
    if markdown:
        # A value containing backticks must not close the preview early.
        fence = "`" * max(3, 1 + max((len(run) for run in re.findall(r"`+", body)), default=0))
        return f"## {title}\n\n{fence}text\n{body}\n{fence}"
    return heading(title) + "\n" + body


def _row_lines(table, names, types, width, muted, *, indent="  ") -> list[str]:
    columns = table["columns"]
    rows = table["rows"]
    lines = []
    values = [[clean_text(row[c["name"]]) if row[c["name"]] is not None else "NULL" for c in columns] for row in rows]
    numeric = {"TINYINT", "SMALLINT", "INT", "BIGINT", "FLOAT", "DOUBLE", "DECIMAL"}
    right = [dtype.partition("(")[0] in numeric for dtype in types]
    # Reserve room for at least two columns so the first can repeat as a row reference.
    cap = min(40, (width - 4) // 2)
    widths = [min(cap, max(_width(name), *(_width(row[i]) for row in values))) for i, name in enumerate(names)]
    available = width - len(indent)
    wide = sum(widths) + 2 * (len(widths) - 1) > available
    gap = 1 if table.get("illustrative") and wide else 2
    group = [0]
    remaining = available - widths[0]

    def display(indices: list[int]) -> None:
        def line(row: list[str]) -> str:
            return indent + (" " * gap).join(_cell(row[i], widths[i], right[i]) for i in indices).rstrip()

        lines.append(muted(line(names)))
        lines.extend(line(row) for row in values)

    for i in range(1, len(columns)):
        if widths[i] + gap > remaining:
            display(group)
            lines.append("")
            group = [0]
            remaining = available - widths[0]
        group.append(i)
        remaining -= widths[i] + gap
    display(group)
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", nargs="?", help="catalog.schema.table for a published preview")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--profile")
    mode.add_argument("--projected", action="store_true", help="Read an illustrative projection as JSON from stdin")
    parser.add_argument("--warehouse-id")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--limit", type=int, help=f"Sample 1 to {MAX_PREVIEW_ROWS} rows (default 5)")
    options.add_argument("--schema", action="store_true")
    parser.add_argument("--max-width", type=int)
    parser.add_argument("--output", "-o", choices=("text", "json", "markdown"), default="text")
    args = parser.parse_args()
    markdown = args.output == "markdown"
    if markdown and not args.projected:
        parser.error("Markdown is only available for projected previews")
    if args.projected:
        if args.table is not None:
            parser.error("Pass the projected dataset name in the table field on stdin")
        if args.warehouse_id is not None or args.limit is not None:
            parser.error("--warehouse-id and --limit apply only to live previews")
    else:
        parts = (args.table or "").split(".")
        if len(parts) != 3 or not all(parts):
            parser.error("Expected catalog.schema.table")
    if args.limit is None:
        args.limit = 5
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.limit > MAX_PREVIEW_ROWS:
        parser.error(f"--limit cannot exceed {MAX_PREVIEW_ROWS} rows")
    width = args.max_width if args.max_width is not None else graph["terminal_width"]()
    if markdown and args.max_width is None:
        width = min(width, MARKDOWN_WIDTH)
    if args.output != "json" and width < 24:
        parser.error("Use at least 24 columns or --output json")
    try:
        table = _read_projection(args.schema) if args.projected else _read_table(args)
        if args.output == "json":
            print(json.dumps(table, indent=2))
        else:
            color = not markdown and sys.stdout.isatty() and "NO_COLOR" not in os.environ
            print(_render(table, width, color, args.limit, markdown=markdown))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Could not preview table: {clean_text(error)}\n")


if __name__ == "__main__":
    main()
