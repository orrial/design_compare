"""Pre-fill ``map.json`` with the screens of a bundled design export.

A screen is named as design-compare's ingest names it: by the ``<title>`` of
its page. A hand-added ``const STATES`` block never names a screen; it only
supplies persona and route values. The receiver imports this module, and
``app/templates/design-compare.setup.yml`` carries a copy of
:func:`page_titles` for the customer's repository; tests hold both to
``engine/ingest.py``.

Exports are untrusted input, so the reader unpacks only the head of each page.
"""

from __future__ import annotations

import base64
import json
import re
import zlib
from html import unescape
from pathlib import Path
from typing import Any

#: Bytes of each page's HTML that are unpacked. The ``<title>`` sits in the
#: first few hundred; the limit keeps a hostile export from filling memory.
_HEAD_BYTES = 64 * 1024

#: Most pages read from one export.
_MAX_PAGES = 1000

#: Longest title the engine accepts in a map (``MAX_TITLE_LEN``).
_MAX_TITLE = 200


def page_titles(bundle: str) -> list[str]:
    """Read the screen names of a bundled design export.

    Walks the export's ``page_order`` and takes each page shell's ``<title>``,
    HTML entities decoded once. Sections are located by plain search, so the
    cost stays linear in the file's size, and embedded resources are never
    unpacked. Unlike the engine's ingest this does not validate the export.

    Args:
        bundle: The full HTML text of the bundled export.

    Returns:
        One title per page, in page order.

    Raises:
        ValueError: When the file is not a bundled export, its page list does
            not name each page once, it has more than :data:`_MAX_PAGES`
            pages, or a page has no ``<title>`` of at most :data:`_MAX_TITLE`
            characters.
        KeyError: When the export's manifest lacks a listed page or field.
        TypeError: When a manifest value has the wrong type.
        zlib.error: When a page does not decompress.
    """

    def section(name: str) -> Any:
        """Decode one outer section of the export.

        Args:
            name: The section type name.

        Returns:
            The section's JSON value.

        Raises:
            ValueError: When the section is absent or not valid JSON.
        """
        tag = f'<script type="__bundler/{name}">'
        start = bundle.find(tag)
        end = bundle.find("</script>", start + len(tag))
        if start < 0 or end < 0:
            raise ValueError(f"not a bundled design export: no {name} section")
        return json.loads(bundle[start + len(tag) : end])

    manifest = section("manifest")
    order = section("page_order")
    # Ingest's rule; a repeated entry would redo the same page's work.
    if order != list(manifest):
        raise ValueError("the export's page_order does not list each page once, in manifest order")
    if len(order) > _MAX_PAGES:
        raise ValueError(f"the export lists {len(order)} pages; at most {_MAX_PAGES} are read")

    titles: list[str] = []
    for key in order:
        entry = manifest[key]
        data = base64.b64decode(entry["data"])
        # Stop unpacking at the head: a small stream can expand without limit.
        if entry["compressed"]:
            data = zlib.decompressobj(wbits=31).decompress(data, _HEAD_BYTES)
        head = data[:_HEAD_BYTES].decode("utf-8", "replace").split('<script type="__bundler/')[0]
        match = re.search(r"<title>([^<]*)</title>", head)
        if match is None:
            raise ValueError(f"page {len(titles) + 1} has no <title>")
        title = unescape(match.group(1))
        if len(title) > _MAX_TITLE:
            raise ValueError(f"page {len(titles) + 1}: the title is longer than {_MAX_TITLE} characters")
        titles.append(title)
    return titles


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
                # Also over-long numbers and too-deep nesting: a block never costs titles.
                except (ValueError, RecursionError):
                    return None
    return None


def extract_states_data(html: str) -> tuple[list[str], list[str], list[str]]:
    """Extract screen titles, persona demos and route screens from an export.

    Titles come from :func:`page_titles`. Demos and screens exist only when the
    export carries a hand-added ``const STATES`` block, whose entries may hold
    ``s.demo`` (a persona) and ``s.screen`` (a route slug). A block that is not
    valid JSON counts as absent, and so does a value that is not text.

    Args:
        html: The full HTML text of the bundled export.

    Returns:
        A 3-tuple ``(titles, demos, screens)``: the page titles in page order,
        the unique demos, and the unique screens prefixed with ``/``.

    Raises:
        ValueError: When the export cannot be read; see :func:`page_titles`
            for the other errors.
    """
    titles = page_titles(html)
    # Use dicts as ordered sets for insertion-order dedup.
    seen_demos: dict[str, None] = {}
    seen_screens: dict[str, None] = {}
    for entry in (_parse_states_json(html) or {}).values():
        raw_s = entry.get("s") if isinstance(entry, dict) else None
        s = raw_s if isinstance(raw_s, dict) else {}
        if isinstance(s.get("demo"), str):
            seen_demos[s["demo"]] = None
        if isinstance(s.get("screen"), str):
            seen_screens["/" + s["screen"]] = None
    return titles, list(seen_demos), list(seen_screens)


def update(export_dir: Path, map_path: Path) -> list[str]:
    """Add stub map entries for page titles not already in the map.

    Reads the one ``*.html`` bundle of each canvas subfolder of
    ``export_dir`` and appends a stub entry for each title absent from
    ``map_path``. Writes ``map_path`` only when at least one entry is added.

    Args:
        export_dir: The design-export root directory.
        map_path: Path to ``map.json``; must already exist with a valid
            schema-2 structure.

    Returns:
        The titles that were added, in discovery order.

    Raises:
        ValueError: When a canvas folder holds several ``.html`` files or a
            bundle cannot be read; the map is left unchanged.
    """
    map_data = json.loads(map_path.read_text(encoding="utf-8"))
    existing = {s["title"] for s in map_data.get("screens", [])}

    added: list[str] = []
    for canvas_dir in sorted(export_dir.iterdir()):
        if not canvas_dir.is_dir():
            continue
        # The engine takes exactly one bundle per canvas; guessing would differ from it.
        bundles = sorted(canvas_dir.glob("*.html"))
        if len(bundles) > 1:
            raise ValueError(f"{canvas_dir} holds {len(bundles)} .html files; design-compare needs exactly one")
        for bundle in bundles:
            for title in page_titles(bundle.read_text(encoding="utf-8")):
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

    # Both paths are repository-relative, as the engine reads them.
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    config = json.loads((root / "design-compare.json").read_text(encoding="utf-8"))
    added = update(root / config["design_export_path"], root / config["map_path"])
    if added:
        print(f"Added {len(added)} screen(s): {added}")
    else:
        print("No new screens found.")
