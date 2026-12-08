"""L1 unit suite: the M2 render half's Python side (DC-11).

``engine/render.py`` owns the two Python halves of the offline renderer:
the render manifest (the one unpack-authoritative input the TS renderer
consumes) and the shared URL↔family font-pin contract core (the same
test the engine runs on its sample project that the private repo, M1b, will
run on its real pages). These tests prove each manifest mapping against
bundles built by ``tests/bundle_generator.py`` and each named contract
breakage against hand-built pins; the sample project's committed font
source is judged by the L2 contract suite. Requirement and acceptance
traces live in
``.requirements/20261127T143233Z_m2_offline_renderer/REQUIREMENTS.md``.
"""

from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_TESTS = _ROOT / "tests"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo script module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The script's file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RENDER = _load("render_under_test", _ROOT / "engine" / "render.py")
INGEST = _load("ingest_for_render", _ROOT / "engine" / "ingest.py")
BG = _load("bundle_generator_for_render", _TESTS / "bundle_generator.py")

TITLES = ("Alpha screen", "Beta screen")

# The fixture face: the pin the generator's pages reference, as the three
# representations the contract hands around (a page face, a source pin,
# and the file its URL names).
FIXTURE_FONT_URL = "https://fonts.gstatic.com/s/schibstedgrotesk/v1/example-Regular.woff2"
PAGE_FACE = {"url": FIXTURE_FONT_URL, "family": "Schibsted Grotesk"}

# The parser and file-name cases both halves run (the TS half in
# ``engine/render.spec.ts``), so the two cannot drift apart.
PIN_CASES = json.loads((_TESTS / "fixtures" / "font_pin_cases.json").read_text(encoding="utf-8"))


def _unpacked() -> ModuleType:
    """Ingest a fresh fixture bundle and return the unpack.

    Returns:
        The strict unpack.
    """
    return INGEST.ingest(BG.build_bundle())


def _payload(entry: dict[str, object]) -> bytes:
    """Decode one bundle manifest entry the way the export stores it.

    Args:
        entry: The nested-manifest entry (``data``, ``compressed``).

    Returns:
        The entry's content bytes.
    """
    blob = base64.b64decode(str(entry["data"]))
    return gzip.decompress(blob) if entry["compressed"] else blob


# --- AC-1: the render manifest --------------------------------------------


def test_render_manifest_maps_the_fixture_page() -> None:
    """The manifest mirrors the unpack: shell, ordered resources, ext urls (AC-1)."""
    bundle = BG.build_bundle()
    reference = BG.unpack_bundle(bundle)
    manifest = RENDER.render_manifest(INGEST.ingest(bundle), TITLES[0])
    assert manifest["schema_version"] == 1
    assert manifest["title"] == TITLES[0]
    assert manifest["shell_html"] == reference.pages[TITLES[0]].raw_html
    nested = reference.pages[TITLES[0]].manifest
    assert [resource["uuid"] for resource in manifest["resources"]] == list(nested)
    assert [resource["mime"] for resource in manifest["resources"]] == [
        nested[key]["mime"] for key in nested
    ]
    served = [base64.b64decode(resource["content_base64"]) for resource in manifest["resources"]]
    assert served == [_payload(entry) for entry in nested.values()]
    assert served[0].startswith(b"/* synthetic design runtime")
    assert manifest["cdn_urls"] == [entry["id"] for entry in reference.pages[TITLES[0]].ext_resources]


def test_render_manifest_of_page_two_is_independent() -> None:
    """Each page gets its own manifest; page two's resources are page two's (AC-1)."""
    bundle = BG.build_bundle()
    manifest = RENDER.render_manifest(INGEST.ingest(bundle), TITLES[1])
    nested = BG.unpack_bundle(bundle).pages[TITLES[1]].manifest
    assert [resource["uuid"] for resource in manifest["resources"]] == list(nested)


def test_render_manifest_rejects_unknown_title_naming_it() -> None:
    """An unknown title fails naming the title and the available ones (AC-1)."""
    with pytest.raises(RENDER.RenderError) as raised:
        RENDER.render_manifest(_unpacked(), "No such screen")
    assert "No such screen" in str(raised.value)
    assert TITLES[0] in str(raised.value)


# --- AC-1: the CLI spawn surface -------------------------------------------


def test_cli_writes_the_manifest_json(tmp_path: Path) -> None:
    """The CLI writes one page's render manifest to the given path (AC-1)."""
    html = BG.build_bundle()
    bundle = tmp_path / "bundle.html"
    bundle.write_text(html, encoding="utf-8")
    out = tmp_path / "alpha.json"
    assert RENDER.main([str(bundle), TITLES[0], str(out)]) == 0
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert manifest == RENDER.render_manifest(INGEST.ingest(html), TITLES[0])


def test_cli_failure_exits_non_zero_naming_the_cause(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Unknown title or broken bundle: exit 1 naming the cause (R1)."""
    bundle = tmp_path / "bundle.html"
    bundle.write_text(BG.build_bundle(), encoding="utf-8")
    assert RENDER.main([str(bundle), "No such screen", str(tmp_path / "out.json")]) == 1
    assert "No such screen" in capsys.readouterr().err
    broken = tmp_path / "broken.html"
    broken.write_text(BG.build_bundle(bad_hole=True), encoding="utf-8")
    assert RENDER.main([str(broken), TITLES[0], str(tmp_path / "out.json")]) == 1
    assert "a + b" in capsys.readouterr().err


# --- R6: the shared URL↔family contract core -------------------------------


def test_font_pins_parse_url_and_family() -> None:
    """The parser reads quoted and bare families from @font-face rules."""
    css = (
        '@font-face { font-family: "Schibsted Grotesk";'
        f' src: url("{FIXTURE_FONT_URL}") format("woff2"); }}\n'
        "@font-face { font-family: IBM Plex Mono;"
        " src: url(https://fonts.gstatic.com/s/ibmplexmono/v1/x.woff2); }\n"
    )
    pins = RENDER.font_pins(css)
    assert pins == [
        {"url": FIXTURE_FONT_URL, "family": "Schibsted Grotesk"},
        {"url": "https://fonts.gstatic.com/s/ibmplexmono/v1/x.woff2", "family": "IBM Plex Mono"},
    ]


def test_page_font_pins_keep_only_google_urls() -> None:
    """Embedded-blob faces are the runtime's business; only Google URLs pin."""
    markup = (
        '@font-face { font-family: "Embedded"; src: url("https://design.test/abc.woff2"); }\n'
        '@font-face { font-family: "Schibsted Grotesk"; src: url("' + FIXTURE_FONT_URL + '"); }\n'
    )
    assert RENDER.page_font_pins(markup) == [{"url": FIXTURE_FONT_URL, "family": "Schibsted Grotesk"}]


def _files_dir(tmp_path: Path, *names: str) -> Path:
    """Create a font source's ``files/`` folder holding the given names.

    Args:
        tmp_path: The pytest temp directory.
        names: The file names to create (their bytes are never read).

    Returns:
        The ``files/`` folder.
    """
    files_dir = tmp_path / "files"
    files_dir.mkdir()
    for name in names:
        (files_dir / name).write_bytes(b"the contract never reads a font's bytes")
    return files_dir


def test_a_source_that_answers_every_page_face_has_no_problems(tmp_path: Path) -> None:
    """A pin, its file and the page face it answers: the contract holds (R6)."""
    files_dir = _files_dir(tmp_path, "example-Regular.woff2")
    assert RENDER.font_source_problems([PAGE_FACE], files_dir, [PAGE_FACE]) == []


def test_a_page_face_no_pin_answers_fails_naming_the_url(tmp_path: Path) -> None:
    """A pin whose URL was edited leaves the page's URL unanswered (R-B3)."""
    edited = [{**PAGE_FACE, "url": FIXTURE_FONT_URL.replace("/v1/", "/v2/")}]
    files_dir = _files_dir(tmp_path, "example-Regular.woff2")
    problems = RENDER.font_source_problems(edited, files_dir, [PAGE_FACE])
    assert any(FIXTURE_FONT_URL in problem and "no font pin answers it" in problem for problem in problems)


def test_a_pin_whose_family_disagrees_fails_naming_both_families(tmp_path: Path) -> None:
    """A pin whose family was edited contradicts the page's face (R-B3)."""
    edited = [{**PAGE_FACE, "family": "Some Other Sans"}]
    files_dir = _files_dir(tmp_path, "example-Regular.woff2")
    problems = RENDER.font_source_problems(edited, files_dir, [PAGE_FACE])
    assert any("'Some Other Sans'" in problem and "'Schibsted Grotesk'" in problem for problem in problems)


def test_a_pin_without_its_file_fails_naming_it(tmp_path: Path) -> None:
    """A pin whose woff2 is missing fails naming the URL and the file (R6)."""
    problems = RENDER.font_source_problems([PAGE_FACE], _files_dir(tmp_path), [PAGE_FACE])
    assert any(
        f"font pin {FIXTURE_FONT_URL}'s file files/example-Regular.woff2 does not exist in the font source"
        == problem
        for problem in problems
    )


def test_duplicate_basename_fails_naming_both_urls() -> None:
    """Two pinned URLs sharing a file name fail: one file cannot answer two faces (R6)."""
    source_pins = [
        {"url": "https://fonts.gstatic.com/s/a/v1/font.woff2", "family": "A"},
        {"url": "https://fonts.gstatic.com/s/b/v1/font.woff2", "family": "B"},
    ]
    problems = RENDER.font_source_problems(source_pins, Path("unused"), [])
    assert any("a/v1/font.woff2" in problem and "b/v1/font.woff2" in problem for problem in problems)


def test_non_plain_basename_fails_naming_the_url() -> None:
    """A basename that could escape ``files/`` or arrive encoded fails (R6).

    ``..`` is only dangerous as the *last* segment (the derivation takes
    just that one, so mid-URL dots cannot traverse); an encoded separator
    in a file name cannot be resolved at all.
    """
    for bad, basename in (
        ("https://fonts.gstatic.com/s/a/v1/sub%2Fdir.woff2", "sub%2Fdir.woff2"),
        ("https://fonts.gstatic.com/s/a/v1/..", ".."),
    ):
        problems = RENDER.font_source_problems([{"url": bad, "family": "A"}], Path("unused"), [])
        assert problems == [
            f"font pin {bad}'s file name '{basename}' is not a plain name; it cannot sit under files/"
        ]


def test_the_same_url_pinned_twice_fails() -> None:
    """The same URL under two families is a contradiction, not a fallback (R6)."""
    source_pins = [
        {"url": FIXTURE_FONT_URL, "family": "A"},
        {"url": FIXTURE_FONT_URL, "family": "B"},
    ]
    problems = RENDER.font_source_problems(source_pins, Path("unused"), [])
    assert (
        f"font pin {FIXTURE_FONT_URL} is pinned more than once ('A' and 'B'); keep one @font-face rule per URL"
        in problems
    )


def test_a_pin_no_page_references_is_allowed(tmp_path: Path) -> None:
    """The source may carry families the pages never reference (R6)."""
    other = {"url": "https://fonts.gstatic.com/s/ibmplexmono/v1/x.woff2", "family": "IBM Plex Mono"}
    files_dir = _files_dir(tmp_path, "example-Regular.woff2", "x.woff2")
    assert RENDER.font_source_problems([PAGE_FACE, other], files_dir, [PAGE_FACE]) == []


@pytest.mark.parametrize("case", PIN_CASES["css"], ids=lambda case: case["name"])
def test_font_source_css_parses_as_the_shared_cases_say(case: dict[str, object]) -> None:
    """The font source's stylesheet yields exactly the shared cases' pins (R6)."""
    assert RENDER.font_pins(case["text"]) == case["pins"]


@pytest.mark.parametrize("case", PIN_CASES["markup"], ids=lambda case: case["name"])
def test_page_markup_parses_as_the_shared_cases_say(case: dict[str, object]) -> None:
    """Page markup drops CSS comments in style blocks and nothing else (R6)."""
    assert RENDER.page_font_pins(case["text"]) == case["pins"]


@pytest.mark.parametrize("name", PIN_CASES["plain_names"])
def test_a_plain_file_name_is_accepted(tmp_path: Path, name: str) -> None:
    """Names Google really serves, leading hyphen included, are plain (R6)."""
    pin = {"url": f"https://fonts.gstatic.com/s/a/v1/{name}", "family": "A"}
    assert RENDER.font_source_problems([pin], _files_dir(tmp_path, name), [pin]) == []


@pytest.mark.parametrize("name", PIN_CASES["refused_names"])
def test_a_refused_file_name_fails_naming_it(name: str) -> None:
    """A leading dot, ``..``, ``%`` or ``?`` in a file name fails (R6)."""
    pin = {"url": f"https://fonts.gstatic.com/s/a/v1/{name}", "family": "A"}
    assert RENDER.font_source_problems([pin], Path("unused"), []) == [
        f"font pin {pin['url']}'s file name '{name}' is not a plain name; it cannot sit under files/"
    ]


def test_a_face_many_pages_reference_is_reported_once() -> None:
    """One missing pin is one problem, however many pages ask for it."""
    assert len(RENDER.font_source_problems([], Path("unused"), [PAGE_FACE, PAGE_FACE])) == 1
