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


# ---------------------------------------------------------------------------
# DC-44: extract_states_data tests
# ---------------------------------------------------------------------------

# xdc canvas with demo/screen on two entries and one entry without either.
_CANVAS_XDC_WITH_STATES = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {'
    '"Overview": {"s": {"demo": "admin", "screen": "overview"}}, '
    '"Dashboard": {"s": {"demo": "user", "screen": "dashboard"}}, '
    '"Sign_in": {"s": {}}'
    '};'
    '</script></body></html>'
)

# xdc canvas where one entry has only s.demo and another has only s.screen.
_CANVAS_XDC_ASYMMETRIC = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {'
    '"DemoOnly": {"s": {"demo": "admin"}}, '
    '"ScreenOnly": {"s": {"screen": "home"}}'
    '};'
    '</script></body></html>'
)

# xdc canvas where both entries share the same s.demo value.
_CANVAS_XDC_SHARED_DEMO = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {'
    '"Screen A": {"s": {"demo": "admin", "screen": "screen_a"}}, '
    '"Screen B": {"s": {"demo": "admin", "screen": "screen_b"}}'
    '};'
    '</script></body></html>'
)

# xdc canvas where no entry has s.demo or s.screen.
_CANVAS_XDC_NO_DEMOS_SCREENS = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {"Screen One": {"s": {}}, "Screen Two": {"s": {}}};'
    '</script></body></html>'
)


# ---------------------------------------------------------------------------
# _parse_states_json direct tests (DC-43 cleanup)
# ---------------------------------------------------------------------------

# A minimal xdc canvas with valid STATES JSON.
_CANVAS_XDC_MINIMAL_STATES = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = {"A": {}};'
    '</script></body></html>'
)

# A canvas whose STATES block is syntactically present but not valid JSON.
_CANVAS_XDC_MALFORMED_STATES = (
    '<!DOCTYPE html><html><body>'
    '<script type="text/x-dc">'
    'const STATES = { not: valid };'
    '</script></body></html>'
)


def test_parse_states_json_valid_returns_dict() -> None:
    """_parse_states_json returns the parsed dict for a well-formed STATES block.

    Traces to DC-43 cleanup AC-2.
    """
    result = MAP_UPDATER._parse_states_json(_CANVAS_XDC_MINIMAL_STATES)

    assert result == {"A": {}}


def test_parse_states_json_bad_json_returns_none() -> None:
    """_parse_states_json returns None when the STATES block is not valid JSON.

    Exercises the JSONDecodeError guard path. Traces to DC-43 cleanup AC-2.
    """
    result = MAP_UPDATER._parse_states_json(_CANVAS_XDC_MALFORMED_STATES)

    assert result is None


def test_parse_states_json_no_block_returns_none() -> None:
    """_parse_states_json returns None when no STATES block is present.

    Traces to DC-43 cleanup AC-2.
    """
    result = MAP_UPDATER._parse_states_json(_CANVAS_NO_TEMPLATE)

    assert result is None


def test_extract_states_data_full() -> None:
    """extract_states_data returns titles, demos, and screens from a full xdc canvas.

    Traces to DC-44 AC-1.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_XDC_WITH_STATES)

    assert titles == ["Overview", "Dashboard", "Sign_in"]
    assert demos == ["admin", "user"]
    assert screens == ["/overview", "/dashboard"]


def test_extract_states_data_no_demo_no_screen() -> None:
    """When no entry has s.demo or s.screen, demos and screens are empty.

    Traces to DC-44 AC-3.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_XDC_NO_DEMOS_SCREENS)

    assert titles == ["Screen One", "Screen Two"]
    assert demos == []
    assert screens == []


def test_extract_states_data_bundler_format() -> None:
    """Legacy bundler format yields titles but empty demos and screens.

    Traces to DC-44 AC-4.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_BUNDLER)

    assert titles == ["Screen One", "Screen Two"]
    assert demos == []
    assert screens == []


def test_extract_states_data_no_block() -> None:
    """HTML with no recognised block returns three empty lists.

    Traces to DC-44 AC-5.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_NO_TEMPLATE)

    assert titles == []
    assert demos == []
    assert screens == []


def test_extract_states_data_malformed_states_returns_empty() -> None:
    """extract_states_data returns three empty lists when STATES JSON is malformed.

    Exercises the guard path: STATES pattern present, _parse_states_json returns
    None, falls back to ([], [], []) rather than the bundler template.

    Traces to DC-43 cleanup AC-2.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_XDC_MALFORMED_STATES)

    assert (titles, demos, screens) == ([], [], [])


def test_extract_states_data_independent_skips() -> None:
    """s.demo and s.screen are skipped independently per entry.

    One entry with only s.demo, another with only s.screen. Each key is
    collected from the entry that has it, regardless of the other.

    Traces to DC-44 AC-2.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_XDC_ASYMMETRIC)

    assert titles == ["DemoOnly", "ScreenOnly"]
    assert demos == ["admin"]    # only DemoOnly contributes
    assert screens == ["/home"]  # only ScreenOnly contributes


def test_extract_states_data_deduplicates() -> None:
    """Shared s.demo values are deduplicated in insertion order.

    Traces to DC-44 AC-1.
    """
    titles, demos, screens = MAP_UPDATER.extract_states_data(_CANVAS_XDC_SHARED_DEMO)

    assert titles == ["Screen A", "Screen B"]
    assert demos == ["admin"]  # appears twice in source, returned once
    assert screens == ["/screen_a", "/screen_b"]
