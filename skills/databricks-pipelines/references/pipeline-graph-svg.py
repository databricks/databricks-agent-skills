"""SVG drawing for pipeline-graph-renderer.py, styled like the workspace pipeline graph."""

from __future__ import annotations

import textwrap
import unicodedata
import xml.etree.ElementTree as ET
from typing import Any

SVG_ICONS = {  # Databricks UI icons: 16x16, stroked with currentColor.
    "table": '<path d="M3.72 2.5h8.56c.674 0 1.22.546 1.22 1.22v8.56c0 .674-.546 1.22-1.22 1.22H3.72c-.674 0-1.22-.546'
    '-1.22-1.22V3.72c0-.674.546-1.22 1.22-1.22Z"/><path d="M2.5 6.5h11M6.5 6.5v7M9.5 6.5v7" stroke-linecap="butt"/>',
    "stream": '<path d="M6.5 13.5H3.72a1.22 1.22 0 0 1-1.22-1.22V3.72c0-.674.546-1.22 1.22-1.22h8.56c.674 0 1.22.546 '
    '1.22 1.22V7.5"/><path d="M2.5 6.5h11M6.5 6.5v7" stroke-linecap="butt"/><path d="M9.297 10.745q1.105-.883 2.21 0 '
    '1.106.885 2.212 0m-4.508 2.288q1.105-.885 2.211 0 1.105.883 2.211 0"/>',
    "lightning": '<path d="M6.5 13.5H3.72a1.22 1.22 0 0 1-1.22-1.22V3.72c0-.674.546-1.22 1.22-1.22h8.56c.674 0 1.22.546'
    ' 1.22 1.22V6.5"/><path d="M2.5 6.5h11M6.5 6.5v7" stroke-linecap="butt"/><path d="m11.71 8.458-2.287 2.973h3.66l'
    '-2.288 2.974"/>',
    "glasses": '<path d="M2.5 12.5V3.72c0-.674.546-1.22 1.22-1.22h8.56c.674 0 1.22.546 1.22 1.22V7.5"/><path d="M2.5 '
    '6.5h11" stroke-linecap="butt"/><path d="M6.5 6.5v1"/><path d="M8.915 10.288v1.372a1.83 1.83 0 0 1-3.66 0v-.915c0-'
    ".505.41-.915.915-.915h2.288c.252 0 .457.205.457.458Zm0 0h1.83m0 0v1.372a1.83 1.83 0 0 0 3.66 0v-.915c0-.505-.41-"
    '.915-.915-.915h-2.287a.457.457 0 0 0-.458.458Z"/>',
    "cloud-db": '<path d="M5.5 12.502h-.93A3.2 3.2 0 0 1 4.369 6.1a3.67 3.67 0 0 1 7.262.924 2.7 2.7 0 0 1 1.923.573"/>'
    '<path d="M13.473 10.69c0 .549-1.337.995-2.985.995s-2.985-.446-2.985-.995m5.97 0c0-.549-1.337-.995-2.985-.995s-'
    '2.985.446-2.985.995m5.97 0v2.321c0 .55-1.337.995-2.985.995s-2.985-.446-2.985-.995V10.69"/>',
    "folder-cloud": '<path d="M6.538 13.5H2.8a1.3 1.3 0 0 1-1.299-1.3V3.75A1.3 1.3 0 0 1 2.8 2.45h2.555a1.3 1.3 0 0 1 '
    '1.085.585l.527.78a1.3 1.3 0 0 0 1.098.585h5.136A1.3 1.3 0 0 1 14.5 5.7v1.137"/><path d="M13.021 13.906h-2.486a1.95'
    ' 1.95 0 0 1-1.83-1.21 2.32 2.32 0 0 1 .188-2.295 1.93 1.93 0 0 1 3.605.685h.523a1.36 1.36 0 0 1 0 2.82Z"/>',
    "check": '<path d="M10.6 6.05 7.025 9.624 5.4 8m9.1 0a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z"/>',
    "x": '<path d="M9.95 6.05 6.05 9.95m0-3.9 3.9 3.9M14.5 8a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z"/>',
    "sync": '<path d="M2.48 8a5.52 5.52 0 0 1 10.616-2.429M13.52 8a5.52 5.52 0 0 1-10.616 2.429" stroke-linecap="butt"/>'
    '<path d="M11.312 5.571h2.208V3.363M4.688 10.429H2.48v2.208"/>',
    "skip": '<path d="M2.733 6.219A5.76 5.76 0 0 1 13.076 4.268l1.41 1.226" stroke-linecap="butt"/><path d="M14.486 '
    '3.08v2.414h-2.415"/><circle cx="8.45" cy="9.599" r="1.125" fill="currentColor" stroke="none"/>',
    "stop": '<circle cx="8" cy="8" r="6.5"/><rect x="6.05" y="6.05" width="3.9" height="3.9" rx=".65"/>',
    "dots": '<circle cx="8" cy="8" r="6.498"/><circle cx="5.535" cy="8" r=".549" fill="currentColor" stroke="none"/>'
    '<circle cx="8" cy="8" r=".549" fill="currentColor" stroke="none"/><circle cx="10.465" cy="8" r=".549" '
    'fill="currentColor" stroke="none"/>',
}
DATASET_ICON = {"STREAMING_TABLE": "stream", "MATERIALIZED_VIEW": "lightning", "TABLE": "table", "SINK": "cloud-db"}
RUNNING_STATES = {"RUNNING", "PLANNING", "STARTING", "INITIALIZING", "SETTING_UP_TABLES"}
TEXT, SUBTLE, BORDER, EDGE, LINK = "#3d3d3d", "#696969", "#e5e5e5", "#8396a5", "#2272b4"
SUCCESS, DANGER, WHITE, MUTED = "#2b8045", "#cc3f3a", "#ffffff", "#efefef"
STATUS_STYLES = {  # status: (icon, icon color, card border, card fill); status is the card's outline.
    "COMPLETED": ("check", SUCCESS, SUCCESS, WHITE),
    "FAILED": ("x", DANGER, DANGER, "#fbf0f0"),
    "SKIPPED": ("skip", SUBTLE, BORDER, MUTED),
    "EXCLUDED": ("skip", SUBTLE, BORDER, MUTED),
    "STOPPED": ("stop", SUBTLE, BORDER, MUTED),
    "CANCELED": ("stop", SUBTLE, BORDER, MUTED),
    **{state: ("sync", LINK, LINK, WHITE) for state in RUNNING_STATES},
}
DEFS = f"""<defs>
  <pattern id="dots" width="8" height="8" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="{BORDER}"/></pattern>
  <marker id="arrow" markerWidth="12.5" markerHeight="12.5" viewBox="-10 -10 20 20" orient="auto">
    <polyline points="-5,-4 0,0 -5,4 -5,-4" fill="{EDGE}" stroke="{EDGE}" stroke-linejoin="round"/>
  </marker>
</defs>"""


def clean_text(value: Any) -> str:
    """Drop control characters, which XML cannot carry; matches the renderer's helper."""
    return "".join(c if not unicodedata.category(c).startswith("C") else " " for c in str(value))


def card_status(statuses: list) -> str | None:
    """One status for a card that several flows write: failed, then running, then anything but completed."""
    known = [s for s in statuses if s]
    for status in ["FAILED", *RUNNING_STATES]:
        if status in known:
            return status
    return next((s for s in known if s != "COMPLETED"), known[0] if known else None)


def fit(text: str, width: float, char_width: float) -> str:
    """Ellipsize to the card; Inter averages about char_width px per character, and wide (CJK) characters double."""
    limit, sizes = width / char_width, [2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text]
    if sum(sizes) <= limit:
        return text
    used = 1  # The ellipsis.
    for i, size in enumerate(sizes):
        used += size
        if used > limit:
            return text[:i] + "…"
    return text


NODE_WIDTH, NODE_HEIGHT, RANK_SEP, NODE_SEP = 250, 100, 100, 50  # The workspace graph's node size and spacing.


def card_footer(node: Any) -> list[str]:
    if node.kind == "SOURCE":
        return []
    footer = node.lines[2:]
    if len(node.statuses) == 1 and card_status(node.statuses):
        # The status icon replaces a single flow's status line.
        footer.remove(next(line for line in footer if line[:1] in "✓✗●▲○"))
    return ["No execution data" if line == "○ no execution data" else line for line in footer]


def card_height(node: Any) -> int:
    footer = card_footer(node)
    return 50 if not footer else 55 + 18 * len(footer)


def node_size(node: Any) -> tuple[int, int]:
    """Layout box: the card, centered in at least the workspace graph's 250x100 node box."""
    return NODE_WIDTH, max(NODE_HEIGHT, card_height(node))


def render_svg(
    nodes: dict, positions: dict, edges: list, orientation: str, title: str, provenance: str, link: str, namespace: str
) -> str:
    """Draw nodes at positions: each name maps to the top-left of its node_size box, in pixels."""
    margin = 24
    right = max(x + node_size(nodes[n])[0] for n, (x, _) in positions.items())
    bottom = max(y + node_size(nodes[n])[1] for n, (_, y) in positions.items())
    width = max(800, right + 2 * margin)
    title_lines = textwrap.wrap(clean_text(title), (width - 2 * margin) // 9) or [""]
    # Leaves room for the type label above the first row of cards.
    graph_top = 80 + 22 * len(title_lines) + (18 if namespace else 0)
    graph_bottom = graph_top + bottom
    notes = textwrap.wrap(provenance + " Generated snapshot; static, not live.", (width - 2 * margin) // 7)
    height = graph_bottom + 48 + 18 * len(notes)
    font = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "font-family": font})
    root.attrib.update(viewBox=f"0 0 {width} {height}", width=str(width), height=str(height))
    root.append(ET.fromstring(DEFS))

    def element(tag: str, text: str | None = None, parent: ET.Element = root, **attrs: Any) -> ET.Element:
        el = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})
        el.text = None if text is None else clean_text(text)
        return el

    def icon(name: str, x: float, y: float, color: str) -> None:
        group = element("g", transform=f"translate({x},{y}) scale(.9375)", fill="none", stroke=color, color=color)
        group.attrib.update({"stroke-linecap": "round", "stroke-linejoin": "round"})
        group.extend(ET.fromstring(f"<g>{SVG_ICONS[name]}</g>"))

    cards = {}
    for name, (x, y) in positions.items():
        h = card_height(nodes[name])
        cards[name] = (x + margin, y + graph_top + (node_size(nodes[name])[1] - h) / 2, NODE_WIDTH, h)

    element("rect", width=width, height=height, fill=WHITE)
    element("rect", y=graph_top - 40, width=width, height=graph_bottom - graph_top + 64, fill="url(#dots)")
    for i, line in enumerate(title_lines):
        element("text", line, x=margin, y=32 + 22 * i, font_size=16, font_weight=600, fill="#171717")
    if namespace:
        element("text", "Namespace: " + namespace, x=margin, y=32 + 22 * len(title_lines), font_size=12, fill=SUBTLE)
    anchor = element("a", href=link)
    element("text", "Open pipeline in Databricks", anchor, x=margin, y=graph_top - 52, font_size=13, fill=LINK)

    # Like the workspace graph (react-flow getBezierPath), every edge is one Bézier curve between the cards'
    # handles, drawn beneath the cards.
    for source, target in edges:
        (sx, sy, sw, sh), (tx, ty, tw, th) = cards[source], cards[target]
        if orientation == "tb":
            (sx, sy), (tx, ty) = (sx + sw / 2, sy + sh), (tx + tw / 2, ty)
            mid = (sy + ty) / 2
            d = f"M{sx},{sy} C{sx},{mid} {tx},{mid} {tx},{ty}"
        else:
            (sx, sy), (tx, ty) = (sx + sw, sy + sh / 2), (tx, ty + th / 2)
            mid = (sx + tx) / 2
            d = f"M{sx},{sy} C{mid},{sy} {mid},{ty} {tx},{ty}"
        element("path", d=d, fill="none", stroke=EDGE, stroke_width=1.5, marker_end="url(#arrow)")

    for name, (x, y, w, h) in cards.items():
        node = nodes[name]
        status = card_status(node.statuses)
        is_source = node.kind == "SOURCE"
        footer = card_footer(node)
        icon_name, icon_color, stroke, fill = STATUS_STYLES.get(status, ("dots", SUBTLE, BORDER, WHITE))
        kind = node.lines[1].capitalize()
        element("text", "Source: " + kind if is_source else kind, x=x, y=y - 7, font_size=12, fill=SUBTLE)
        element("rect", x=x, y=y, width=w, height=h, rx=8, fill=fill, stroke=stroke)
        failed = status == "FAILED"
        element("rect", x=x + 12, y=y + 12, width=26, height=26, rx=8, fill="#eeb1af" if failed else "#f2f2f2")
        kind_icon = ("folder-cloud" if "FILES" in node.lines[1] else "table") if is_source else None
        icon(kind_icon or DATASET_ICON.get(node.kind, "glasses"), x + 17.5, y + 17.5, DANGER if failed else SUBTLE)
        label = node.lines[0][2:]
        if is_source:
            name_text = element("text", fit(label, w - 58, 7), x=x + 46, y=y + 22, font_size=13, fill=TEXT)
            element("text", kind, x=x + 46, y=y + 36, font_size=11, fill=SUBTLE)
        else:
            name_text = element("text", fit(label, w - 76, 7), x=x + 46, y=y + 29.5, font_size=13, fill=TEXT)
        element("title", label if is_source else node.name, name_text)
        if status:
            icon(icon_name, x + w - 27, y + 17.5, icon_color)
        if footer:
            element("path", d=f"M{x + 12},{y + 42.5} H{x + w - 12}", stroke=BORDER)
        for i, line in enumerate(footer):
            color = {"✓": SUCCESS, "✗": DANGER, "●": LINK}.get(line[:1], SUBTLE)
            element("text", fit(line, w - 24, 6.4), x=x + 12, y=y + 60 + i * 18, font_size=12, fill=color)

    for i, note in enumerate(notes):
        element("text", note, x=margin, y=height - 14 - 18 * (len(notes) - 1 - i), font_size=12, fill=SUBTLE)
    return ET.tostring(root, encoding="unicode")
