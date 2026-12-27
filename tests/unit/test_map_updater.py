"""Unit tests for the design-export pre-fill parser (DC-47, DC-49).

Proves that :mod:`map_updater` names screens the way the engine's ingest
does, reads untrusted exports within fixed limits, and upserts stub entries
into ``map.json``. Every export is built in this repository. Traces to
``.requirements/20261227T150056Z_prefill_real_export/REQUIREMENTS.md``.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import subprocess
import sys
import tracemalloc
import zlib
from html import escape
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "app" / "scripts" / "map_updater.py"
_SAMPLE = _ROOT / "engine" / "samples" / "export" / "sample-canvas" / "sample.html"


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


MAP_UPDATER = _load("map_updater_under_test", _SCRIPT)
INGEST = _load("ingest_for_map_updater_test", _ROOT / "engine" / "ingest.py")
GENERATOR = _load("bundle_generator_for_map_updater_test", _ROOT / "tests" / "bundle_generator.py")

# Page titles as the shell writes them (HTML escaped) and the shorter gallery
# labels beside them: the two differ in every real export.
_PAGES = (
    ("Sample Console \u00b7 Overview", "Overview"),
    ("Sample Console \u00b7 Usage &amp; quota", "Usage &amp; quota"),
)
_TITLES = ["Sample Console \u00b7 Overview", "Sample Console \u00b7 Usage & quota"]

_EMPTY_MAP: dict = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [],
}


def _export(states: str | None = None) -> str:
    """Build a two-page export, optionally with a hand-added ``STATES`` block.

    Args:
        states: The text after ``const STATES =``; no block when ``None``.

    Returns:
        The bundled export as HTML.
    """
    pages = [GENERATOR.PageSpec(title=title, label=label, screen="s") for title, label in _PAGES]
    html = GENERATOR.build_bundle(pages=pages)
    if states is not None:
        block = f'<script type="text/x-dc">const STATES = {states};</script>\n</body>'
        html = html.replace("</body>\n</html>", f"{block}\n</html>")
    return html


def _raw_export(shells: list[bytes]) -> str:
    """Build the smallest export holding the given gzipped page shells.

    Args:
        shells: One gzip stream per page.

    Returns:
        An export with only the two sections the parser reads.
    """
    manifest = {
        f"page-{number}": {"mime": "text/html", "compressed": True, "data": base64.b64encode(shell).decode("ascii")}
        for number, shell in enumerate(shells)
    }
    return (
        f'<script type="__bundler/manifest">{json.dumps(manifest)}</script>'
        f'<script type="__bundler/page_order">{json.dumps(list(manifest))}</script>'
    )


def _gzip(payload: bytes, padding_mib: int = 0) -> bytes:
    """Gzip a payload followed by zero bytes, without holding them in memory.

    Args:
        payload: The bytes at the start of the stream.
        padding_mib: How many MiB of zeros follow.

    Returns:
        The gzip stream.
    """
    packer = zlib.compressobj(wbits=31)
    parts = [packer.compress(payload)]
    chunk = bytes(1024 * 1024)
    parts.extend(packer.compress(chunk) for _ in range(padding_mib))
    parts.append(packer.flush())
    return b"".join(parts)


def _project(tmp_path: Path, screens: list[dict] | None = None, export: str | None = None) -> tuple[Path, Path]:
    """Lay out an export folder with one canvas and a map.

    Args:
        tmp_path: The project root.
        screens: Entries the map already holds.
        export: The canvas bundle; the default two-page export when ``None``.

    Returns:
        The export folder and the map file.
    """
    export_dir = tmp_path / "design-export"
    (export_dir / "Canvas").mkdir(parents=True)
    (export_dir / "Canvas" / "Canvas.dc.html").write_text(export or _export(), encoding="utf-8")
    map_path = export_dir / "map.json"
    map_path.write_text(json.dumps({**_EMPTY_MAP, "screens": screens or []}), encoding="utf-8")
    return export_dir, map_path


# -- page_titles: the one rule for a screen name (R1) -------------------------


def test_page_titles_reads_page_titles_not_gallery_labels() -> None:
    """Each name is the page's <title>, entities decoded, in page order."""
    assert MAP_UPDATER.page_titles(_export()) == _TITLES


def test_page_titles_reads_the_committed_sample_export() -> None:
    """The sample export kept in this repository yields its two page titles."""
    assert MAP_UPDATER.page_titles(_SAMPLE.read_text(encoding="utf-8")) == ["Alpha screen", "Beta screen"]


# Any title the engine accepts. Braces are left out only because the fixture
# repeats the title in page markup, where they would read as a template hole.
_TITLE_TEXT = st.text(
    alphabet=st.characters(exclude_categories=("C", "Zl", "Zp"), exclude_characters="<>{}"),
    min_size=1,
    max_size=40,
)


@settings(max_examples=25, deadline=None)
@given(titles=st.lists(_TITLE_TEXT, min_size=1, max_size=3, unique=True))
def test_page_titles_matches_ingest_for_any_title(titles: list[str]) -> None:
    """The reader and the engine's ingest name the same pages identically."""
    pages = [GENERATOR.PageSpec(title=escape(title, quote=False), label="Label", screen="s") for title in titles]
    html = GENERATOR.build_bundle(pages=pages)

    assert MAP_UPDATER.page_titles(html) == [page.title for page in INGEST.ingest(html).pages] == titles


# -- page_titles: untrusted input (R5) ----------------------------------------


def test_page_titles_unpacks_only_the_head_of_a_page() -> None:
    """A page that expands to 200 MiB yields its title in a fraction of that memory."""
    html = _raw_export([_gzip(b"<title>Big</title>", padding_mib=200)])

    tracemalloc.start()
    try:
        titles = MAP_UPDATER.page_titles(html)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert titles == ["Big"]
    assert peak < 16 * 1024 * 1024


def test_page_titles_refuses_more_pages_than_the_limit() -> None:
    """An export listing more than 1,000 pages is refused."""
    html = _raw_export([_gzip(b"<title>Same</title>")] * 1001)

    with pytest.raises(ValueError, match="1001 pages"):
        MAP_UPDATER.page_titles(html)


def test_page_titles_refuses_a_page_list_that_repeats_a_page() -> None:
    """One page listed many times is refused, as ingest refuses it."""
    html = _raw_export([_gzip(b"<title>Same</title>")])
    html = html.replace('["page-0"]', json.dumps(["page-0"] * 3))

    with pytest.raises(ValueError, match="page_order"):
        MAP_UPDATER.page_titles(html)


def test_page_titles_refuses_a_title_the_map_could_not_hold() -> None:
    """A title over the engine's map limit of 200 characters is refused."""
    assert MAP_UPDATER.page_titles(_raw_export([_gzip(b"<title>" + b"x" * 200 + b"</title>")])) == ["x" * 200]

    with pytest.raises(ValueError, match="longer than 200"):
        MAP_UPDATER.page_titles(_raw_export([_gzip(b"<title>" + b"x" * 201 + b"</title>")]))


def test_page_titles_refuses_a_file_that_is_not_an_export() -> None:
    """A plain HTML file is refused, never read as an export with no screens."""
    with pytest.raises(ValueError, match="not a bundled design export"):
        MAP_UPDATER.page_titles("<!DOCTYPE html><html><body></body></html>")


def test_page_titles_refuses_a_page_without_a_title() -> None:
    """A page the reader cannot name stops the read, so no list comes out short."""
    html = _raw_export([_gzip(b"<title>One</title>"), _gzip(b"<html></html>")])

    with pytest.raises(ValueError, match="page 2 has no <title>"):
        MAP_UPDATER.page_titles(html)


# -- _parse_states_json (DC-43) -----------------------------------------------


def test_parse_states_json_valid_returns_dict() -> None:
    """A well-formed STATES block parses to its dict."""
    assert MAP_UPDATER._parse_states_json('const STATES = {"A": {}};') == {"A": {}}


def test_parse_states_json_bad_json_returns_none() -> None:
    """A STATES block that is not valid JSON parses to None."""
    assert MAP_UPDATER._parse_states_json("const STATES = { not: valid };") is None


def test_parse_states_json_no_block_returns_none() -> None:
    """HTML without a STATES block parses to None."""
    assert MAP_UPDATER._parse_states_json("<!DOCTYPE html><html></html>") is None


# -- extract_states_data: personas and routes (R3) ----------------------------


def test_extract_states_data_without_a_block_gives_titles_only() -> None:
    """A fresh export has screen names but no personas and no routes."""
    assert MAP_UPDATER.extract_states_data(_export()) == (_TITLES, [], [])


def test_extract_states_data_block_feeds_personas_and_routes_only() -> None:
    """STATES keys name no screen; its demo and screen values are collected once, in order."""
    states = json.dumps(
        {
            "Other A": {"s": {"demo": "admin", "screen": "overview"}},
            "Other B": {"s": {"demo": "admin"}},
            "Other C": {"s": {"screen": "usage"}},
            "Other D": {"s": {}},
        }
    )

    assert MAP_UPDATER.extract_states_data(_export(states)) == (_TITLES, ["admin"], ["/overview", "/usage"])


def test_extract_states_data_invalid_block_counts_as_absent() -> None:
    """A STATES block that is not JSON costs no titles."""
    assert MAP_UPDATER.extract_states_data(_export("{ not: valid }")) == (_TITLES, [], [])


@pytest.mark.parametrize(
    "block",
    [
        pytest.param('{"A": ' + "[" * 100_000 + "]" * 100_000 + "}", id="nested-too-deep"),
        pytest.param('{"A": ' + "9" * 5000 + "}", id="number-too-long"),
    ],
)
def test_extract_states_data_block_the_parser_gives_up_on_costs_no_titles(block: str) -> None:
    """A STATES block that JSON parsing cannot finish counts as absent."""
    assert MAP_UPDATER.extract_states_data(_export(block)) == (_TITLES, [], [])


def test_extract_states_data_ignores_values_that_are_not_text() -> None:
    """A number or list where a name belongs is skipped, and titles stay."""
    states = json.dumps({"A": {"s": {"demo": 1, "screen": ["x"]}}, "B": {"s": {"demo": "user", "screen": 5}}})

    assert MAP_UPDATER.extract_states_data(_export(states)) == (_TITLES, ["user"], [])


# -- update and the script entry point ----------------------------------------


def test_update_adds_one_stub_per_page_title(tmp_path: Path) -> None:
    """Every page title missing from the map gets a stub entry."""
    export_dir, map_path = _project(tmp_path)

    assert MAP_UPDATER.update(export_dir, map_path) == _TITLES
    screens = json.loads(map_path.read_text(encoding="utf-8"))["screens"]
    assert screens == [{"title": title, "marked": False, "route": "REPLACE-ME"} for title in _TITLES]


def test_update_adds_only_missing_titles_and_keeps_existing_entries(tmp_path: Path) -> None:
    """An entry the owner edited is left exactly as it was."""
    edited = {"title": _TITLES[0], "marked": True, "route": "/real", "regions": []}
    export_dir, map_path = _project(tmp_path, [edited])

    assert MAP_UPDATER.update(export_dir, map_path) == _TITLES[1:]
    assert json.loads(map_path.read_text(encoding="utf-8"))["screens"][0] == edited


def test_update_does_not_write_when_nothing_is_new(tmp_path: Path) -> None:
    """The map's bytes are untouched when every title is present."""
    export_dir, map_path = _project(tmp_path, [{"title": title} for title in _TITLES])
    before = map_path.read_bytes()

    assert MAP_UPDATER.update(export_dir, map_path) == []
    assert map_path.read_bytes() == before


def test_update_refuses_a_canvas_with_two_html_files(tmp_path: Path) -> None:
    """The engine takes exactly one bundle per canvas folder, and so does the script."""
    export_dir, map_path = _project(tmp_path)
    (export_dir / "Canvas" / "preview.html").write_text("x", encoding="utf-8")

    with pytest.raises(ValueError, match="2 .html files"):
        MAP_UPDATER.update(export_dir, map_path)


def test_script_mode_resolves_map_path_from_the_repository_root(tmp_path: Path) -> None:
    """``map_path`` is read as the engine reads it: relative to the project root."""
    _, map_path = _project(tmp_path)
    config = {"design_export_path": "design-export", "map_path": "design-export/map.json"}
    (tmp_path / "design-compare.json").write_text(json.dumps(config), encoding="utf-8")

    subprocess.run([sys.executable, str(_SCRIPT), str(tmp_path)], check=True, capture_output=True)

    titles = [screen["title"] for screen in json.loads(map_path.read_text(encoding="utf-8"))["screens"]]
    assert titles == _TITLES
