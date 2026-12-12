#!/usr/bin/env python3
"""Read a pipeline's event history and draw its recorded dependencies. Python 3.10+."""

import argparse
import json
import shutil
import subprocess
import textwrap
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID

TYPE_GLYPH = {"STREAMING_TABLE": "◫", "MATERIALIZED_VIEW": "▣", "VIEW": "◎", "SINK": "⇥", "SOURCE": "◈"}
COUNT_LABELS = {
    "num_output_rows": "output rows",
    "num_upserted_rows": "upserted",
    "num_deleted_rows": "deleted",
    "dropped_records": "dropped",
    "warned_records": "warned",
}
Point = tuple[int, int]
Edge = tuple[str, str]


def cli(args: list[str], profile: str, timeout: float) -> dict:
    result = subprocess.run(
        ["databricks", *args, "--profile", profile, "-o", "json"], capture_output=True, text=True, timeout=timeout
    )
    if result.returncode:
        raise ValueError(f"Databricks command failed: {' '.join(args[:3])}: " + clean_text(result.stderr.strip())[:400])
    return json.loads(result.stdout)


def pages(path: str, params: dict, key: str, profile: str, deadline: float | None) -> Iterator[dict]:
    seen = set()
    while True:
        timeout = 120 if deadline is None else min(120, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError("Historical topology search budget exhausted")
        page = cli(["api", "get", path, "--json", json.dumps(params)], profile, timeout)
        yield from page.get(key, [])
        token = page.get("next_page_token")
        if not token:
            return
        if token in seen:
            raise ValueError("Repeated pagination token; history is incomplete")
        seen.add(token)
        # Continuation tokens encode the filter.
        params = {"max_results": params["max_results"], "page_token": token}


def clean_text(value: Any) -> str:
    return "".join(c if not unicodedata.category(c).startswith("C") else " " for c in str(value))


def terminal_text(value: str) -> str:
    return clean_text(unicodedata.normalize("NFC", value)).encode("ascii", "backslashreplace").decode("ascii")


@dataclass
class Events:
    datasets: dict[str, str]
    flows: dict[str, dict]
    progress: dict[str, dict]
    unassociated: dict[str, dict] = field(default_factory=dict)


@dataclass
class AcquisitionIncomplete(ValueError):
    selected: dict
    data: Events
    reason: str
    stage: str

    def __str__(self) -> str:
        return self.reason


def collect(pipeline_id: str, update_id: str, profile: str, deadline: float | None) -> Events:
    update_id = str(UUID(update_id))
    events = pages(
        f"/api/2.0/pipelines/{pipeline_id}/events",
        {"filter": f"update_id = '{update_id}'", "max_results": 250},
        "events",
        profile,
        deadline,
    )
    datasets, flows, progress = {}, {}, {}
    try:
        # API order is newest first across pages.
        for event in events:
            origin = event.get("origin") or {}
            if origin.get("update_id", update_id) != update_id:
                continue
            details = event.get("details") or {}
            kind = event.get("event_type")
            if kind in ("dataset_definition", "flow_definition"):
                name = origin.get("dataset_name" if kind == "dataset_definition" else "flow_name")
                definition = details.get(kind)
                if not name or not isinstance(definition, dict) or not definition:
                    raise ValueError(f"Incomplete {kind} event; topology is unavailable")
                if kind == "dataset_definition":
                    datasets.setdefault(name, definition.get("dataset_type", "UNKNOWN"))
                else:
                    flows.setdefault(name, definition)
            elif kind == "flow_progress" and origin.get("flow_name"):
                fp = details.get("flow_progress") or {}
                current = progress.setdefault(origin["flow_name"], {"metrics": {}})
                status = fp.get("status")
                if status and "status" not in current:
                    current.update(status=status, timestamp=event.get("timestamp", ""))
                values = {**(fp.get("metrics") or {}), **(fp.get("data_quality") or {})}
                for key in COUNT_LABELS:
                    if values.get(key) is not None:
                        current["metrics"].setdefault(key, (values[key], event.get("timestamp", "")))
    except (ValueError, TimeoutError, subprocess.TimeoutExpired) as error:
        reason = str(error) if isinstance(error, ValueError) else "60-second budget exhausted"
        raise AcquisitionIncomplete({}, Events({}, {}, progress), reason, "selected-update acquisition") from error
    return Events(datasets, flows, progress)


def select_update(pipeline_id: str, profile: str, update_id: str | None, failed: bool) -> tuple[dict, dict, Events]:
    path = f"/api/2.0/pipelines/{pipeline_id}/updates"
    history = pages(path, {"max_results": 100}, "updates", profile, time.monotonic() + 60)
    if update_id:
        selected = cli(["pipelines", "get-update", pipeline_id, update_id], profile, 120)["update"]
    else:
        try:
            selected = next((u for u in history if not failed or u.get("state") == "FAILED"), None)
        except (TimeoutError, subprocess.TimeoutExpired) as error:
            raise ValueError("Update selection incomplete: 60-second budget exhausted") from error
        if selected is None:
            raise ValueError("No failed update found" if failed else "No updates found")
    try:
        data = collect(pipeline_id, selected["update_id"], profile, time.monotonic() + 60)
    except AcquisitionIncomplete as error:
        error.selected = selected
        raise
    if data.datasets or data.flows:
        return selected, selected, data
    deadline = time.monotonic() + 60
    past_selected = False
    fallback = selected, selected, data
    try:
        for candidate in pages(path, {"max_results": 100}, "updates", profile, deadline):
            if not past_selected:
                past_selected = candidate["update_id"] == selected["update_id"]
                continue
            older = collect(pipeline_id, candidate["update_id"], profile, deadline)
            if older.flows:
                return selected, candidate, Events(older.datasets, older.flows, {}, data.progress)
            if older.datasets and not fallback[2].datasets:
                fallback = selected, candidate, Events(older.datasets, {}, {}, data.progress)
    except (TimeoutError, subprocess.TimeoutExpired, ValueError) as error:
        reason = str(error) if isinstance(error, ValueError) else "60-second budget exhausted"
        raise AcquisitionIncomplete(selected, data, reason, "historical topology search") from error
    return fallback


def status_lines(progress: dict | None) -> list[str]:
    if progress is None:
        return ["○ no execution data"]
    status = progress.get("status", "UNKNOWN")
    glyph = {"COMPLETED": "✓", "FAILED": "✗", "EXCLUDED": "▲", "SKIPPED": "▲", "RUNNING": "●"}.get(status, "○")
    result = [f"{glyph} {terminal_text(status)}"]
    for key, label in COUNT_LABELS.items():
        if key in progress["metrics"]:
            value, _ = progress["metrics"][key]
            if isinstance(value, str) and value.isascii() and value.isdecimal():
                value = int(value)
            result.append(f"{value:,} {label}" if type(value) is int else f"{label}: unsupported count")
    metrics = result[1:]
    result = result[:1]
    for metric in metrics:
        if len(result) > 1 and len(result[-1]) + len(metric) + 3 <= 55:
            result[-1] += " · " + metric
        else:
            result.append(metric)
    if not any(k in progress["metrics"] for k in ("num_output_rows", "num_upserted_rows", "num_deleted_rows")):
        result.append("no row count recorded")
    return result


class Node:
    def __init__(self, name: str, kind: str, lines: list[str], full: bool = False):
        self.name, self.kind = name, kind
        self.lines = [
            clean_text(line) if full else line if len(line) <= 57 else line[:28] + "…" + line[-28:] for line in lines
        ]
        self.width = max(
            15, max(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line) for line in self.lines) + 4
        )
        self.width += 1 - self.width % 2
        self.height = len(self.lines) + 2
        self.height += 1 - self.height % 2


def flow_output(flow: dict) -> str | None:
    return flow.get("output_dataset") or flow.get("output_sink")


def build(data: Events, full: bool = False) -> tuple[dict[str, Node], list[Edge], str]:
    datasets = dict(data.datasets)
    for flow in data.flows.values():
        if not flow_output(flow):
            raise ValueError("A flow definition has no output dataset; graph is incomplete")
        if flow.get("flow_type", "UNKNOWN") == "UNKNOWN" and not (
            flow.get("input_datasets") or flow.get("input_sources")
        ):
            raise ValueError("Flow inputs unavailable for UNKNOWN definition; dependencies are unknown")
        if flow.get("output_sink"):
            datasets[flow_output(flow)] = "SINK"
        else:
            datasets.setdefault(flow_output(flow), "UNKNOWN")
    namespaces = {n.rsplit(".", 1)[0] for n in datasets if n.count(".") >= 2}
    prefix = next(iter(namespaces)) + "." if len(namespaces) == 1 else ""
    output_flows: dict[str, list[str]] = {}
    for name, flow in data.flows.items():
        output_flows.setdefault(flow_output(flow), []).append(name)
    nodes, edges = {}, set()
    display = clean_text if full else terminal_text
    for name, kind in datasets.items():
        label = name[len(prefix) :] if not full and prefix and name.startswith(prefix) else name
        lines = [f"{TYPE_GLYPH.get(kind, '□')} {display(label)}", display(kind.replace("_", " "))]
        flows = output_flows.get(name, [])
        if not flows:
            lines.append("○ no execution data")
        for flow_name in sorted(flows):
            flow = data.flows[flow_name]
            flow_type = flow.get("flow_type", "UNKNOWN") + (" ONCE" if flow.get("once") else "")
            if len(flows) > 1 or flow_name != name:
                flow_label = flow_name[len(prefix) :] if prefix and flow_name.startswith(prefix) else flow_name
                lines.append(f"{display(flow_label)} [{display(flow_type)}]")
            elif flow_type not in ("VIEW", kind):
                lines.append(f"[{display(flow_type)}]")
            lines.extend(status_lines(data.progress.get(flow_name)))
        nodes[name] = Node(name, kind, lines, full)
    for flow in data.flows.values():
        target = flow_output(flow)
        # Match recorded identifiers; never guess a namespace.
        sources = [{"name": n, "source_type": "TABLE", "internal": True} for n in flow.get("input_datasets") or []]
        sources += flow.get("input_sources") or []
        for source in sources:
            name = source.get("name")
            if not name:
                raise ValueError("A flow source has no name; graph is incomplete")
            source_type = (source.get("source_type") or "SOURCE").removeprefix("SOURCE_TYPE_")
            internal = source.get("internal") is True
            if internal and name in datasets:
                key = name
            else:
                # TABLE and DELTA can describe the same read.
                if source_type.upper() in {"DELTA", "TABLE"}:
                    source_type = "TABLE"
                key = "source:" + json.dumps([internal, source_type, name])
                scope = "INTERNAL" if internal else "EXTERNAL"
                nodes.setdefault(
                    key,
                    Node(key, "SOURCE", [f"◈ {display(name)}", f"{scope} {display(source_type)}", "○ source"], full),
                )
            edges.add((key, target))
    return nodes, sorted(edges), prefix


def focus_graph(nodes: dict[str, Node], edges: list[Edge], query: str) -> tuple[dict, list]:
    datasets = [n for n in nodes if nodes[n].kind != "SOURCE"]
    matches = [n for n in datasets if n == query]
    if not matches:
        matches = [n for n in datasets if n.rsplit(".", 1)[-1] == query]
    if not matches:
        matches = [n for n in datasets if query.casefold() in n.casefold()]
    if len(matches) != 1:
        raise ValueError("Focus must identify one dataset; matches: " + ", ".join(map(clean_text, matches)))
    focus = matches[0]
    keep = {focus}
    for source, target in edges:
        if source == focus or target == focus:
            keep.update((source, target))
    return {k: v for k, v in nodes.items() if k in keep}, [e for e in edges if set(e) <= keep]


def levels(nodes: dict, edges: list[Edge]) -> list[list[str]]:
    remaining = set(nodes)
    result = []
    while remaining:
        row = sorted(remaining - {t for s, t in edges if s in remaining})
        if not row:
            raise ValueError("Recorded dependencies contain a cycle; cannot draw a DAG")
        result.append(row)
        remaining.difference_update(row)
    parents = {n: [] for n in nodes}
    children = {n: [] for n in nodes}
    for source, target in edges:
        parents[target].append(source)
        children[source].append(target)
    rank = {n: i for i, row in enumerate(result) for n in row}
    # Align short branches with their join inputs.
    for row in reversed(result):
        for n in row:
            if children[n]:
                rank[n] = min(rank[c] for c in children[n]) - 1
    result = [[n for n in sorted(nodes) if rank[n] == i] for i in range(len(result))]
    component = {}
    for root in sorted(nodes):
        pending = [root]
        while pending:
            n = pending.pop()
            if n not in component:
                component[n] = root
                pending.extend(parents[n] + children[n])
    # Reduce crossings within each component.
    for _ in range(4):
        for rows, neighbors in ((result, parents), (list(reversed(result)), children)):
            order = {n: i for row in result for i, n in enumerate(row)}
            for row in rows:
                row.sort(
                    key=lambda n: (
                        component[n],
                        sum(order[p] for p in neighbors[n]) / len(neighbors[n]) if neighbors[n] else order[n],
                        order[n],
                    )
                )
                order.update({n: i for i, n in enumerate(row)})
    return result


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int

    def port(self, orientation: str, outgoing: bool) -> Point:
        if orientation == "tb":
            return self.x + self.width // 2, self.y + (self.height - 1 if outgoing else 0)
        return self.x + (self.width - 1 if outgoing else 0), self.y + self.height // 2


@dataclass
class Drawing:
    boxes: dict[str, Box]
    routes: dict[Edge, list[Point]]
    orientation: str

    def bounds(self) -> tuple[int, int, int, int]:
        points = [p for path in self.routes.values() for p in path]
        for b in self.boxes.values():
            points.extend([(b.x, b.y), (b.x + b.width - 1, b.y + b.height - 1)])
        return (
            min(x for x, _ in points),
            min(y for _, y in points),
            max(x for x, _ in points),
            max(y for _, y in points),
        )


def place(
    nodes: dict[str, Node],
    rows: list[list[str]],
    edges: list[Edge],
    orientation: str,
    gap: int,
    width_limit: int | None,
) -> dict[str, Box]:
    sizes = {n: node.width if orientation == "tb" else node.height for n, node in nodes.items()}
    centers, offsets = {}, {}
    for row in rows:
        offset = 0
        for n in row:
            offsets[n] = offset + sizes[n] // 2
            offset += sizes[n] + 4
        centers.update({n: offsets[n] - offset // 2 for n in row})
    parents = {n: [] for n in nodes}
    children = {n: [] for n in nodes}
    for source, target in edges:
        parents[target].append(source)
        children[source].append(target)
    for _ in range(4):
        for sweep, neighbors in ((rows, parents), (list(reversed(rows)), children)):
            for row in sweep:
                blocks = []
                for n in row:
                    peers = neighbors[n]
                    desired = sum(centers[p] for p in peers) / len(peers) if peers else centers[n]
                    blocks.append((desired - offsets[n], [n]))
                    while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
                        b, right = blocks.pop()
                        a, left = blocks.pop()
                        blocks.append(((a * len(left) + b * len(right)) / (len(left) + len(right)), left + right))
                for shift, names in blocks:
                    if orientation == "tb" and width_limit is not None:
                        span = offsets[row[-1]] + sizes[row[-1]] // 2 + 1
                        shift = max(0, min(shift, width_limit - span))
                    centers.update({n: round(shift) + offsets[n] for n in names})
    start = min(centers[n] - sizes[n] // 2 for n in nodes)
    depth, boxes = 0, {}
    for row in rows:
        for name in row:
            node = nodes[name]
            offset = centers[name] - sizes[name] // 2 - start
            x, y = (offset, depth) if orientation == "tb" else (depth, offset)
            boxes[name] = Box(x, y, node.width, node.height)
        depth += max(nodes[n].height if orientation == "tb" else nodes[n].width for n in row) + gap
    return boxes


def path_points(vertices: list[Point]) -> list[Point]:
    result = [vertices[0]]
    for end in vertices[1:]:
        x, y = result[-1]
        dx, dy = end[0] - x, end[1] - y
        if dx and dy:
            raise ValueError("Non-orthogonal edge")
        count = abs(dx or dy)
        step = (dx // count, dy // count) if count else (0, 0)
        result.extend((x + i * step[0], y + i * step[1]) for i in range(1, count + 1))
    return result


def directions(path: list[Point], i: int) -> frozenset[Point]:
    p = path[i]
    return frozenset((path[j][0] - p[0], path[j][1] - p[1]) for j in (i - 1, i + 1) if 0 <= j < len(path))


def compatible(edge: Edge, path: list[Point], routes: dict[Edge, list[Point]]) -> bool:
    index = {p: i for i, p in enumerate(path)}
    crossings = set()
    junctions = set()
    for other, previous in routes.items():
        prefix = suffix = 0
        if edge[0] == other[0]:
            for p, q in zip(path, previous):
                if p != q:
                    break
                prefix += 1
        if edge[1] == other[1]:
            for p, q in zip(reversed(path), reversed(previous)):
                if p != q:
                    break
                suffix += 1
        for j, p in enumerate(previous):
            if p not in index:
                continue
            i = index[p]
            a, b = directions(path, i), directions(previous, j)
            if a not in (HORIZONTAL, VERTICAL) or b not in (HORIZONTAL, VERTICAL):
                junctions.add(p)
            if (i < prefix and j < prefix) or (i >= len(path) - suffix and j >= len(previous) - suffix):
                continue
            if i == len(path) - 2 or j == len(previous) - 2:
                return False
            if not (a in (HORIZONTAL, VERTICAL) and b in (HORIZONTAL, VERTICAL) and a != b):
                return False
            crossings.add(p)
    # Crossings must not coincide with junctions.
    return not crossings.intersection(junctions)


HORIZONTAL = frozenset({(-1, 0), (1, 0)})
VERTICAL = frozenset({(0, -1), (0, 1)})


def route_candidates(start: Point, end: Point, boxes: dict[str, Box], orientation: str) -> Iterator[list[Point]]:
    # Transpose LR to TB.
    swap = (lambda p: (p[1], p[0])) if orientation == "lr" else (lambda p: p)
    sx, sy = swap(start)
    tx, ty = swap(end)
    if sx == tx:
        yield path_points([start, end])
    rails = sorted(range(sy + 2, ty - 1), key=lambda y: abs(y - (sy + ty) / 2))
    for rail in rails:
        yield path_points([swap(p) for p in [(sx, sy), (sx, rail), (tx, rail), (tx, ty)]])
    bounds = [swap(p)[0] for b in boxes.values() for p in [(b.x, b.y), (b.x + b.width - 1, b.y + b.height - 1)]]
    # Shortcuts need lanes outside the cards.
    for offset in range(2, 2 * len(boxes) + 5, 2):
        for lane in (min(bounds) - offset, max(bounds) + offset):
            for extra in (0, 1, 2):
                if sy + 2 + extra >= ty - 2 - extra:
                    continue
                points = [
                    (sx, sy),
                    (sx, sy + 2 + extra),
                    (lane, sy + 2 + extra),
                    (lane, ty - 2 - extra),
                    (tx, ty - 2 - extra),
                    (tx, ty),
                ]
                yield path_points([swap(p) for p in points])


def route_graph(
    nodes: dict[str, Node], boxes: dict[str, Box], edges: list[Edge], orientation: str, deadline: float
) -> Drawing | None:
    occupied = {
        p
        for b in boxes.values()
        for p in ((x, y) for x in range(b.x, b.x + b.width) for y in range(b.y, b.y + b.height))
    }
    routes = {}
    work_budget = 5000000
    ordered = sorted(
        edges,
        key=lambda e: (
            sum(abs(a - b) for a, b in zip(boxes[e[0]].port(orientation, True), boxes[e[1]].port(orientation, False))),
            e,
        ),
    )
    for edge in ordered:
        start, end = boxes[edge[0]].port(orientation, True), boxes[edge[1]].port(orientation, False)
        for path in route_candidates(start, end, boxes, orientation):
            work_budget -= len(path) * (len(routes) + 1)
            if work_budget < 0 or time.monotonic() >= deadline:
                return None
            if len(set(path)) != len(path) or any(p in occupied for p in path[1:-1]):
                continue
            if compatible(edge, path, routes):
                routes[edge] = path
                # Reject ambiguous junctions.
                if visible_connections_match(nodes, Drawing(boxes, routes, orientation), deadline):
                    break
                del routes[edge]
        else:
            return None
    return Drawing(boxes, routes, orientation)


def choose_drawing(
    nodes: dict[str, Node], edges: list[Edge], orientation: str, max_width: int | None
) -> Drawing | None:
    if not nodes or (max_width is not None and len(nodes) > 100):
        return None
    if len(nodes) > 500 or len(edges) > 2000:
        return None
    deadline = time.monotonic() + 10
    rows = levels(nodes, edges)
    candidates = []
    for orient in ["lr", "tb"] if orientation == "auto" else [orientation]:
        for gap in (5, 9, 15):
            if time.monotonic() >= deadline:
                break
            boxes = place(nodes, rows, edges, orient, gap, None)
            if max_width is not None and max(b.x + b.width for b in boxes.values()) > max_width:
                boxes = place(nodes, rows, edges, orient, gap, max_width)
                if max(b.x + b.width for b in boxes.values()) > max_width:
                    continue
            if sum(b.width * b.height for b in boxes.values()) > 250000:
                return None
            drawing = route_graph(nodes, boxes, edges, orient, deadline)
            if drawing:
                left, top, right, bottom = drawing.bounds()
                if max_width is None or right - left + 1 <= max_width:
                    candidates.append(drawing)
                    break
    return min(
        candidates,
        key=lambda d: (
            d.bounds()[3] - d.bounds()[1] if max_width is not None else d.orientation != "lr",
            d.orientation != "lr",
        ),
        default=None,
    )


def render_text(nodes: dict[str, Node], drawing: Drawing) -> str:
    left, top, right, bottom = drawing.bounds()
    canvas = [[" "] * (right - left + 1) for _ in range(bottom - top + 1)]

    def put(p: Point, text: str) -> None:
        x, y = p[0] - left, p[1] - top
        canvas[y][x : x + len(text)] = list(text)

    for name, b in drawing.boxes.items():
        lines = nodes[name].lines + [""] * (b.height - 2 - len(nodes[name].lines))
        put((b.x, b.y), "╭" + "─" * (b.width - 2) + "╮")
        for i, line in enumerate(lines, 1):
            put((b.x, b.y + i), "│ " + line.ljust(b.width - 4) + " │")
        put((b.x, b.y + b.height - 1), "╰" + "─" * (b.width - 2) + "╯")
    connections: dict[Point, set] = {}
    passages: dict[Point, set] = {}
    arrows = set()
    for path in drawing.routes.values():
        for i, point in enumerate(path):
            dirs = directions(path, i)
            connections.setdefault(point, set()).update(dirs)
            passages.setdefault(point, set()).add(dirs)
        arrows.add(path[-2])
    glyphs = {
        "D": "│",
        "U": "│",
        "L": "─",
        "R": "─",
        "DU": "│",
        "LR": "─",
        "DR": "┌",
        "DL": "┐",
        "RU": "└",
        "LU": "┘",
        "DLR": "┬",
        "LRU": "┴",
        "DRU": "├",
        "DLU": "┤",
        "DLRU": "┼",
    }
    names = {(0, 1): "D", (0, -1): "U", (-1, 0): "L", (1, 0): "R"}
    ports = {p for path in drawing.routes.values() for p in (path[0], path[-1])}
    for point, dirs in connections.items():
        if point in ports:
            dirs.update(HORIZONTAL if drawing.orientation == "tb" else VERTICAL)
        key = "".join(sorted(names[d] for d in dirs))
        glyph = glyphs[key]
        if HORIZONTAL in passages[point] and VERTICAL in passages[point]:
            glyph = "╪"
        if point in arrows:
            glyph = "▼" if drawing.orientation == "tb" else "▶"
        put(point, glyph)
    result = "\n".join("".join(row).rstrip() for row in canvas)
    if "╪" in result:
        result += "\n╪ = crossing; paths do not join."
    return result


def visible_connections_match(nodes: dict[str, Node], drawing: Drawing, deadline: float) -> bool:
    left, top, right, bottom = drawing.bounds()
    if time.monotonic() >= deadline or (right - left + 1) * (bottom - top + 1) > 1000000:
        return False
    lines = render_text(nodes, drawing).splitlines()
    alphabet = {
        "│": "UD",
        "─": "LR",
        "┌": "RD",
        "┐": "LD",
        "└": "RU",
        "┘": "LU",
        "┬": "LRD",
        "┴": "LRU",
        "├": "UDR",
        "┤": "UDL",
        "┼": "UDLR",
        "╪": "UDLR",
        "▼": "UD",
        "▶": "LR",
    }
    steps = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}
    opposite = {"U": "D", "D": "U", "L": "R", "R": "L"}
    forward = "D" if drawing.orientation == "tb" else "R"
    targets = {box.port(drawing.orientation, False): n for n, box in drawing.boxes.items()}

    def char(p: Point) -> str:
        x, y = p[0] - left, p[1] - top
        return lines[y][x] if 0 <= y < len(lines) and 0 <= x < len(lines[y]) else " "

    for source, box in drawing.boxes.items():
        expected = {t for s, t in drawing.routes if s == source}
        if not expected:
            continue
        x, y = box.port(drawing.orientation, True)
        dx, dy = steps[forward]
        todo, seen, reached = [((x + dx, y + dy), forward)], set(), set()
        while todo:
            if time.monotonic() >= deadline:
                return False
            point, incoming = todo.pop()
            if (point, incoming) in seen:
                continue
            seen.add((point, incoming))
            if point in targets:
                reached.add(targets[point])
                continue
            glyph = char(point)
            choices = incoming if glyph in ("╪", "▼", "▶") else alphabet.get(glyph, "")
            for direction in choices:
                if direction in (opposite[incoming], opposite[forward]):
                    continue
                dx, dy = steps[direction]
                neighbor = point[0] + dx, point[1] + dy
                if opposite[direction] in alphabet.get(char(neighbor), ""):
                    todo.append((neighbor, direction))
        if reached != expected:
            return False
    return True


def pipeline_link(auth: dict, pipeline_id: str) -> str:
    details = auth.get("details") or {}
    config = details.get("configuration") or {}

    def value(v: Any) -> Any:
        return v.get("value") if isinstance(v, dict) else v

    host = value(details.get("host")) or value(config.get("host"))
    if not isinstance(host, str) or urlsplit(host).scheme != "https" or not urlsplit(host).netloc:
        raise ValueError("Workspace host unavailable from auth describe; cannot construct pipeline link")
    workspace = value(config.get("workspace_id")) or auth.get("workspace_id")
    return (
        host.rstrip("/")
        + "/pipelines/"
        + quote(pipeline_id, safe="")
        + ("?" + urlencode({"o": workspace}) if workspace else "")
    )


def render_svg(nodes: dict[str, Node], drawing: Drawing, title: str, provenance: str, link: str) -> str:
    left, top, right, bottom = drawing.bounds()
    scale_x, scale_y = 8, 18
    width = max(800, (right - left + 1) * scale_x + 40)
    title_lines = textwrap.wrap(clean_text(title), int((width - 40) / 9)) or [""]
    header_height = 60 + 20 * len(title_lines)
    notes = textwrap.wrap(provenance + " Generated snapshot; static, not live.", int((width - 40) / 7))
    height = (bottom - top + 1) * scale_y + header_height + 40 + 18 * len(notes)
    root = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        viewBox=f"0 0 {width} {height}",
        width=str(width),
        height=str(height),
        attrib={"font-family": "DejaVu Sans Mono, monospace"},
    )

    def element(tag: str, text: str | None = None, **attrs: Any) -> ET.Element:
        el = ET.SubElement(root, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})
        el.text = clean_text(text) if text is not None else None
        return el

    def xy(p: Point) -> Point:
        return (p[0] - left) * scale_x + 20, (p[1] - top) * scale_y + header_height

    element("rect", width=width, height=height, fill="#f5f6f8")
    for i, line in enumerate(title_lines):
        element("text", line, x=20, y=28 + 20 * i, font_size=15, font_weight=600, fill="#17222b")
    anchor = element("a", href=link)
    ET.SubElement(
        anchor, "text", x="20", y=str(header_height - 30), fill="#2272b4", attrib={"font-size": "12"}
    ).text = "Open pipeline in Databricks"
    for b in drawing.boxes.values():
        x, y = xy((b.x, b.y))
        element(
            "rect",
            x=x + 2,
            y=y + 2,
            width=(b.width - 1) * scale_x,
            height=(b.height - 1) * scale_y,
            rx=8,
            fill="#e3e6ea",
        )
    envelopes = {
        edge: (min(x for x, _ in path), min(y for _, y in path), max(x for x, _ in path), max(y for _, y in path))
        for edge, path in drawing.routes.items()
    }

    def overlaps(a: tuple, b: tuple) -> bool:
        return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]

    crossings: dict[Point, set] = {}
    for edge, path in drawing.routes.items():
        coords = [xy(p) for p in path]
        # Disjoint envelopes keep curves from adding crossings.
        envelope = envelopes[edge]
        clear = all(other == edge or not overlaps(envelope, area) for other, area in envelopes.items()) and all(
            name in edge or not overlaps(envelope, (b.x, b.y, b.x + b.width - 1, b.y + b.height - 1))
            for name, b in drawing.boxes.items()
        )
        if clear:
            (sx, sy), (tx, ty) = coords[0], coords[-1]
            middle = (sy + ty) / 2 if drawing.orientation == "tb" else (sx + tx) / 2
            controls = f"{sx},{middle} {tx},{middle}" if drawing.orientation == "tb" else f"{middle},{sy} {middle},{ty}"
            d = f"M{sx},{sy} C{controls} {tx},{ty}"
        else:
            d = "M" + " L".join(f"{x},{y}" for x, y in coords)
            for i, point in enumerate(path):
                crossings.setdefault(point, set()).add(directions(path, i))
        element("path", d=d, fill="none", stroke="#8a97a3", stroke_width=1.5)
    # Edge outlines would erase shared-trunk branches.
    for point, passages in crossings.items():
        if HORIZONTAL in passages and VERTICAL in passages:
            x, y = xy(point)
            element("circle", cx=x, cy=y, r=3, fill="#f5f6f8")
            element("path", d=f"M{x - 4},{y} H{x + 4}", fill="none", stroke="#8a97a3", stroke_width=1.5)
    for name, b in drawing.boxes.items():
        x, y = xy((b.x, b.y))
        w, h = (b.width - 1) * scale_x, (b.height - 1) * scale_y
        element("rect", x=x, y=y, width=w, height=h, rx=8, fill="#ffffff", stroke="#e3e6ea")
        for i, line in enumerate(nodes[name].lines):
            color = {"✓": "#1a7f4b", "✗": "#c03e2b", "▲": "#9a6a00"}.get(line[:1], "#5f6b76")
            element(
                "text",
                line,
                x=x + 12,
                y=y + 22 + i * scale_y,
                font_size=12,
                fill="#17222b" if i == 0 else color,
                font_weight=600 if i == 0 else 400,
            )
    # Cards must not mask arrow tips.
    for path in drawing.routes.values():
        x, y = xy(path[-1])
        points = (
            f"{x-4},{y-7} {x+4},{y-7} {x},{y}" if drawing.orientation == "tb" else f"{x-7},{y-4} {x-7},{y+4} {x},{y}"
        )
        element("polygon", points=points, fill="#5f6b76")
    for i, note in enumerate(notes):
        element("text", note, x=20, y=height - 18 * (len(notes) - i), font_size=11, fill="#5f6b76")
    return ET.tostring(root, encoding="unicode")


def default_output(pipeline_id: str) -> Path:
    return Path("artifacts") / f"{UUID(pipeline_id)}-dag.svg"


def update_time(value: Any) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat(timespec="seconds")
    return clean_text(value or "time unknown")


def run(args: argparse.Namespace) -> None:
    link = pipeline_link(cli(["auth", "describe"], args.profile, 120), args.pipeline_id)
    try:
        pipe = cli(["pipelines", "get", args.pipeline_id], args.profile, 120)
        title = clean_text(pipe.get("name", args.pipeline_id))
        try:
            selected, graph_update, data = select_update(args.pipeline_id, args.profile, args.update_id, args.failed)
        except AcquisitionIncomplete as error:
            print(f"{title}: {error.stage} incomplete ({clean_text(error.reason)}).")
            print("Dependencies remain unknown. Open the pipeline in Databricks for its graph.")
            print(f"Execution data: update {error.selected['update_id']} ({error.selected.get('state', 'UNKNOWN')}).")
            for flow, progress in sorted(error.data.progress.items()):
                print(terminal_text(flow) + ": " + "; ".join(status_lines(progress)))
            print("Read " + datetime.now(timezone.utc).isoformat(timespec="seconds"))
            return
        read_time = datetime.now(timezone.utc).isoformat(timespec="seconds")
        provenance = (
            f"Graph: update {graph_update['update_id']} ({update_time(graph_update.get('creation_time'))}). "
            f"Statuses/last reported metrics: update {selected['update_id']} "
            f"({selected.get('state', 'UNKNOWN')}). Read {read_time}."
        )
        if graph_update["update_id"] != selected["update_id"]:
            provenance += " Historical topology; no verified association with selected execution data."
        unassociated = {**data.unassociated, **{f: p for f, p in data.progress.items() if f not in data.flows}}
        if unassociated:
            provenance += " Unassociated selected-update flows: " + "; ".join(
                terminal_text(f) + ": " + ", ".join(status_lines(p)) for f, p in sorted(unassociated.items())
            )
        if not data.flows:
            print(
                f"{title}: {len(data.datasets)} datasets; "
                f"no flow metadata recorded in update {graph_update['update_id']}."
            )
            print("Dependencies are unknown. Missing flow events do not establish independence.")
            print(provenance)
            return
        nodes, edges, prefix = build(data, full=args.format == "svg")
        if args.focus:
            total_nodes = len(nodes)
            nodes, edges = focus_graph(nodes, edges, args.focus)
            provenance = (
                f"Focused subset ({len(nodes)}/{total_nodes} nodes): {clean_text(args.focus)} "
                "and immediate parents/children only. " + provenance
            )
        visible_flows = [f for f, definition in data.flows.items() if flow_output(definition) in nodes]
        drawing = choose_drawing(nodes, edges, args.orientation, args.max_width if args.format == "text" else None)
        if drawing is None:
            print(
                f"{title}: {len(nodes)} nodes, {len(edges)} dependencies; "
                "drawing exceeds node, width, or routing limits."
            )
            for label, values in [
                ("type", (n.kind for n in nodes.values())),
                ("flow status", (data.progress.get(f, {}).get("status", "NO_DATA") for f in visible_flows)),
            ]:
                print(f"By {label}: " + ", ".join(f"{v} {k}" for k, v in sorted(Counter(values).items())))
            failed = [f for f in visible_flows if data.progress.get(f, {}).get("status") == "FAILED"]
            if failed:
                print("Failed flows: " + ", ".join(map(clean_text, failed)))
            print(
                "Use --focus <dataset>, or request an HTML/SVG snapshot for the full graph."
                if args.format == "text"
                else "SVG routing limit reached; open the pipeline in Databricks for the full graph."
            )
        elif args.format == "svg":
            output = Path(args.out) if args.out else default_output(args.pipeline_id)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render_svg(nodes, drawing, title, provenance, link), encoding="utf-8")
            print(output.resolve())
        else:
            print(terminal_text(title))
            if prefix:
                print("Namespace: " + terminal_text(prefix.rstrip(".")))
            print(render_text(nodes, drawing))
        print(provenance)
    finally:
        print(link)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pipeline_id", type=lambda s: str(UUID(s)))
    parser.add_argument("--profile", required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--update-id", type=lambda s: str(UUID(s)))
    selection.add_argument("--failed", action="store_true")
    parser.add_argument("--max-width", type=int, default=shutil.get_terminal_size((160, 24)).columns)
    parser.add_argument("--orientation", choices=["auto", "tb", "lr"], default="auto")
    parser.add_argument("--format", choices=["text", "svg"], default="text")
    parser.add_argument("--out", help="SVG output path (default: artifacts/<pipeline-id>-dag.svg)")
    parser.add_argument("--focus", help="Dataset and its immediate parents and children only")
    args = parser.parse_args()
    if args.max_width < 1:
        parser.error("--max-width must be positive")
    try:
        run(args)
    except (ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, clean_text(error) + "\n")


if __name__ == "__main__":
    main()
