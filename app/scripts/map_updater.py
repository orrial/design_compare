"""Update design-export/map.json with stub entries from canvas HTML bundles.

Scans each canvas subfolder under ``export_dir`` for a ``*.html`` or
``*.dc.html`` bundle, extracts screen names from the ``text/x-dc`` ``STATES``
block (current format) or from ``__bundler/template`` iframes (legacy format),
and upserts a stub entry for every name not already in ``map_path``. Existing
entries are never modified. This module is committed into the target repository
by the welcome PR and invoked by the setup GitHub Action.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _parse_states_json(html: str) -> dict[str, Any] | None:
    """Parse the STATES block from a canvas HTML bundle.

    Walks the string from the opening brace of ``const STATES = { ... }`` to
    find the balanced closing brace, then deserialises the JSON object.

    Args:
        html: The full HTML text of a canvas bundle.

    Returns:
        The parsed STATES dict, or ``None`` when no STATES block is present or
        the block is not valid JSON.
    """
    m = re.search(r'const STATES\s*=\s*(\{)', html)
    if not m:
        return None
    start = m.start(1)
    depth = 0
    for i, ch in enumerate(html[start:]):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start : start + i + 1])
                except json.JSONDecodeError:
                    return None
    return None


def _titles_from_xdc(html: str) -> list[str]:
    """Extract screen titles from a ``text/x-dc`` STATES block.

    The ``text/x-dc`` script tag contains ``const STATES = { "Title": {...},
    ... }``. The top-level keys are the screen state names.

    Args:
        html: The full HTML text of a canvas bundle.

    Returns:
        A list of screen titles in declaration order, or an empty list when
        no ``STATES`` block is found.
    """
    states = _parse_states_json(html)
    return list(states.keys()) if states is not None else []


def _titles_from_bundler_template(html: str) -> list[str]:
    """Extract screen titles from a legacy ``__bundler/template`` block.

    The template block contains a JSON-encoded HTML string with one
    ``<iframe title="...">`` per screen.

    Args:
        html: The full HTML text of a canvas bundle.

    Returns:
        A list of screen titles in declaration order, or an empty list when
        no template block is found.
    """
    m = re.search(r'type="__bundler/template">(.+?)</script>', html, re.DOTALL)
    if not m:
        return []
    try:
        template_html = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    return re.findall(r'<iframe[^>]+title="([^"]+)"', template_html)


def _extract_titles(html: str) -> list[str]:
    """Extract screen titles from a canvas HTML bundle.

    Tries the current ``text/x-dc`` format first, then falls back to the
    legacy ``__bundler/template`` format.

    Args:
        html: The full HTML text of a canvas bundle.

    Returns:
        A list of screen titles in discovery order.
    """
    titles = _titles_from_xdc(html)
    if not titles:
        titles = _titles_from_bundler_template(html)
    return titles


def extract_states_data(html: str) -> tuple[list[str], list[str], list[str]]:
    """Extract titles, persona demos, and route screens from a canvas HTML bundle.

    Parses the ``text/x-dc`` STATES block first. Each state entry's ``s``
    object may carry ``demo`` (a persona variant) and ``screen`` (a route
    slug). Falls back to the legacy ``__bundler/template`` format for titles
    when no STATES block is present; demos and screens are always empty in that
    case.

    Args:
        html: The full HTML text of a canvas bundle.

    Returns:
        A 3-tuple ``(titles, demos, screens)`` where ``titles`` are STATES
        top-level keys, ``demos`` are unique ``s.demo`` values in declaration
        order, and ``screens`` are unique ``s.screen`` values prefixed with
        ``/`` in declaration order. All three lists are empty when no
        recognised block is found.
    """
    # Guard: if a STATES regex is present but _parse_states_json returns None
    # (bad JSON or unclosed brace), preserve the original behaviour of
    # returning empty lists rather than falling through to the bundler path.
    if re.search(r'const STATES\s*=\s*\{', html):
        states = _parse_states_json(html)
        if states is None:
            return [], [], []
        titles = list(states.keys())
        # Use dicts as ordered sets for insertion-order dedup.
        seen_demos: dict[str, None] = {}
        seen_screens: dict[str, None] = {}
        for entry in states.values():
            raw_s = entry.get("s") if isinstance(entry, dict) else None
            s = raw_s if isinstance(raw_s, dict) else {}
            if "demo" in s:
                seen_demos[s["demo"]] = None
            if "screen" in s:
                seen_screens["/" + s["screen"]] = None
        return titles, list(seen_demos), list(seen_screens)

    # Fall back to legacy bundler template for titles; demos and screens are
    # not available in this format.
    return _titles_from_bundler_template(html), [], []


def update(export_dir: Path, map_path: Path) -> list[str]:
    """Add stub map entries for canvas screen titles not already in the map.

    Reads every ``*.html`` and ``*.dc.html`` file found in each immediate
    subdirectory of ``export_dir``, extracts screen titles, and appends a
    stub entry for each title absent from ``map_path``. Writes ``map_path``
    only when at least one new entry is added.

    Args:
        export_dir: The design-export root directory (contains canvas
            subfolders, each holding one or more canvas bundles).
        map_path: Path to ``map.json``; must already exist with a valid
            schema-2 structure.

    Returns:
        A list of titles that were added, in discovery order.  Empty when
        nothing changed.
    """
    map_data = json.loads(map_path.read_text(encoding="utf-8"))
    existing = {s["title"] for s in map_data.get("screens", [])}

    added: list[str] = []
    for canvas_dir in sorted(export_dir.iterdir()):
        if not canvas_dir.is_dir():
            continue
        # Prefer .dc.html files; fall back to any .html file.
        html_files = sorted(canvas_dir.glob("*.dc.html")) or sorted(canvas_dir.glob("*.html"))
        if not html_files:
            continue
        for html_file in html_files:
            html = html_file.read_text(encoding="utf-8")
            for title in _extract_titles(html):
                if title not in existing:
                    map_data["screens"].append(
                        {"title": title, "marked": False, "route": "REPLACE-ME"}
                    )
                    existing.add(title)
                    added.append(title)

    if added:
        map_path.write_text(
            json.dumps(map_data, indent=2) + "\n", encoding="utf-8"
        )
    return added


if __name__ == "__main__":
    import sys

    # Invoked by the GitHub Actions setup workflow from the repo root.
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    config = json.loads((root / "design-compare.json").read_text(encoding="utf-8"))
    export_dir = root / config["design_export_path"]
    map_path = export_dir / config["map_path"]
    added = update(export_dir, map_path)
    if added:
        print(f"Added {len(added)} screen(s): {added}")
    else:
        print("No new screens found.")
