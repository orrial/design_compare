"""Unit tests for the design-export map updater (DC-47).

Proves that map_updater.update() correctly extracts screen titles from
canvas HTML bundles and upserts stub entries into map.json.
Traces to DC-47 in
``.requirements/20261222T170000Z_dc47_setup_action/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _ROOT / "app" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by path.

    Args:
        name: The module name to register in ``sys.modules``.
        path: The file to load.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MAP_UPDATER = _load("map_updater_under_test", _SCRIPTS / "map_updater.py")

# Canvas in the current text/x-dc format (STATES keys are screen names).
_CANVAS_XDC = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {"Screen One": {"s": {}}, "Screen Two": {"s": {}}};'
    '</script></body></html>'
)

# Canvas in the legacy __bundler/template format (iframe titles are screen names).
_CANVAS_BUNDLER = (
    '<!DOCTYPE html><html><head></head><body>'
    '<script type="__bundler/template">'
    '"<html><body>'
    '<iframe title=\\"Screen One\\"></iframe>'
    '<iframe title=\\"Screen Two\\"></iframe>'
    '</body></html>"'
    '</script></body></html>'
)

# Alias used by most tests — the current format.
_CANVAS_HTML = _CANVAS_XDC

# Canvas HTML with no recognised block.
_CANVAS_NO_TEMPLATE = "<!DOCTYPE html><html><body></body></html>"

_EMPTY_MAP: dict = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [],
}


def _write_canvas(export_dir: Path, canvas_name: str, html: str) -> None:
    """Write a canvas HTML file under export_dir/canvas_name/canvas_name.html.

    Args:
        export_dir: The design-export root directory.
        canvas_name: The canvas subfolder name.
        html: The HTML content to write.
    """
    canvas_dir = export_dir / canvas_name
    canvas_dir.mkdir(parents=True, exist_ok=True)
    (canvas_dir / f"{canvas_name}.html").write_text(html, encoding="utf-8")


def test_adds_titles_from_a_single_canvas(tmp_path: Path) -> None:
    """Titles found in a single canvas are added as stub entries."""
    _write_canvas(tmp_path, "my-canvas", _CANVAS_HTML)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == ["Screen One", "Screen Two"]
    screens = json.loads(map_path.read_text())["screens"]
    assert len(screens) == 2
    assert screens[0] == {"title": "Screen One", "marked": False, "route": "REPLACE-ME"}
    assert screens[1] == {"title": "Screen Two", "marked": False, "route": "REPLACE-ME"}


def test_adds_titles_from_multiple_canvases(tmp_path: Path) -> None:
    """Titles from several canvases are all added."""
    canvas_b = (
        '<!DOCTYPE html><html><body>'
        '<script type="__bundler/template">'
        '"<html><body><iframe title=\\"Screen Three\\"></iframe></body></html>"'
        '</script></body></html>'
    )
    _write_canvas(tmp_path, "canvas-a", _CANVAS_HTML)
    _write_canvas(tmp_path, "canvas-b", canvas_b)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert set(added) == {"Screen One", "Screen Two", "Screen Three"}


def test_skips_titles_already_in_map(tmp_path: Path) -> None:
    """Titles already present in map.json are not duplicated."""
    existing_map = dict(_EMPTY_MAP)
    existing_map["screens"] = [{"title": "Screen One", "marked": True, "route": "/one"}]
    _write_canvas(tmp_path, "canvas", _CANVAS_HTML)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(existing_map), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == ["Screen Two"]
    screens = json.loads(map_path.read_text())["screens"]
    assert len(screens) == 2
    # Existing entry is unchanged.
    assert screens[0] == {"title": "Screen One", "marked": True, "route": "/one"}


def test_does_not_write_when_nothing_new(tmp_path: Path) -> None:
    """map.json is not touched when all titles are already present."""
    existing_map = dict(_EMPTY_MAP)
    existing_map["screens"] = [
        {"title": "Screen One", "marked": False, "route": "REPLACE-ME"},
        {"title": "Screen Two", "marked": False, "route": "REPLACE-ME"},
    ]
    _write_canvas(tmp_path, "canvas", _CANVAS_HTML)
    map_path = tmp_path / "map.json"
    original_bytes = json.dumps(existing_map).encode()
    map_path.write_bytes(original_bytes)

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == []
    assert map_path.read_bytes() == original_bytes


def test_existing_entries_are_not_modified(tmp_path: Path) -> None:
    """update() never alters fields on entries that were already present."""
    existing_map = dict(_EMPTY_MAP)
    existing_map["screens"] = [
        {"title": "Screen One", "marked": True, "route": "/real-route", "regions": []}
    ]
    _write_canvas(tmp_path, "canvas", _CANVAS_HTML)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(existing_map), encoding="utf-8")

    MAP_UPDATER.update(tmp_path, map_path)

    screens = json.loads(map_path.read_text())["screens"]
    assert screens[0] == {"title": "Screen One", "marked": True, "route": "/real-route", "regions": []}


def test_canvas_with_no_bundler_template_is_skipped(tmp_path: Path) -> None:
    """A canvas file without any recognised block is ignored gracefully."""
    _write_canvas(tmp_path, "canvas", _CANVAS_NO_TEMPLATE)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == []


def test_xdc_format_extracts_states_keys(tmp_path: Path) -> None:
    """Titles are extracted from STATES keys in the text/x-dc format."""
    _write_canvas(tmp_path, "canvas", _CANVAS_XDC)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == ["Screen One", "Screen Two"]


def test_bundler_template_format_still_works(tmp_path: Path) -> None:
    """Legacy __bundler/template iframe-title extraction is still supported."""
    _write_canvas(tmp_path, "canvas", _CANVAS_BUNDLER)
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == ["Screen One", "Screen Two"]


def test_dc_html_extension_is_found(tmp_path: Path) -> None:
    """Files with the .dc.html extension are discovered and parsed."""
    canvas_dir = tmp_path / "canvas"
    canvas_dir.mkdir()
    (canvas_dir / "canvas.dc.html").write_text(_CANVAS_XDC, encoding="utf-8")
    map_path = tmp_path / "map.json"
    map_path.write_text(json.dumps(_EMPTY_MAP), encoding="utf-8")

    added = MAP_UPDATER.update(tmp_path, map_path)

    assert added == ["Screen One", "Screen Two"]
