"""Update design-export/map.json with stub entries from canvas HTML bundles.

Scans each canvas subfolder under ``export_dir`` for a ``*.html`` bundle,
extracts screen titles from the ``__bundler/template`` JSON string, and
upserts a stub entry for every title not already in ``map_path``. Existing
entries are never modified. This module is committed into the target
repository by the welcome PR and invoked by the setup GitHub Action.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


def update(export_dir: Path, map_path: Path) -> list[str]:
    """Add stub map entries for canvas screen titles not already in the map.

    Reads every ``*.html`` file found in each immediate subdirectory of
    ``export_dir``, extracts screen titles from the ``__bundler/template``
    block, and appends a stub entry for each title absent from ``map_path``.
    Writes ``map_path`` only when at least one new entry is added.

    Args:
        export_dir: The design-export root directory (contains canvas
            subfolders, each holding exactly one ``*.html`` bundle).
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
        html_files = list(canvas_dir.glob("*.html"))
        if not html_files:
            continue
        # Extract the bundler template JSON string from the first HTML file.
        html = html_files[0].read_text(encoding="utf-8")
        template_match = re.search(
            r'type="__bundler/template">(.+?)</script>', html, re.DOTALL
        )
        if not template_match:
            continue
        template_html = json.loads(template_match.group(1))
        for title_match in re.finditer(r'<iframe[^>]+title="([^"]+)"', template_html):
            title = title_match.group(1)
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
