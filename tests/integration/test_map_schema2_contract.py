"""Contract tests for the schema-2 screen map (DC-12, R-C1).

Proves the committed sample map (``engine/samples/``) is sound and that
every schema-2 rule reports its named breakage: the digest addresses
screens by bundle page title, routes and personas resolve through the
config's named files, the owner's ``marked`` switch pairs with regions
and the measuring inputs, and every switch-off carries a structured
reason with a measured value and a date. Requirement and acceptance
traces live in
``.requirements/20261127T134915Z_m3a_map_schema2/REQUIREMENTS.md``;
the DC-14 additions (``expected_clicks``, showable titles, finite
tolerances, ``never_compared`` names and labels) in
``.requirements/20261127T203523Z_m3c_judge_plain_adaptation/REQUIREMENTS.md``.
"""

import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SAMPLES = _ROOT / "engine" / "samples"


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


INGEST = _load("ingest_for_map_contract", _ROOT / "engine" / "ingest.py")
BG = _load("bundle_generator_for_map_contract", _ROOT / "tests" / "bundle_generator.py")
JUDGE = _load("judge_for_map_contract", _ROOT / "engine" / "judge.py")
CONFIG = _load("config_for_map_contract", _ROOT / "engine" / "config.py")

def _load_inputs(config_path: Path) -> tuple[dict, frozenset[str], frozenset[str]]:
    """Load a config and the map, route manifest and persona list it names.

    The three paths resolve relative to the config file's directory (R6).

    Args:
        config_path: The config file's path.

    Returns:
        The parsed map body, the served route paths and the persona
        names.

    Raises:
        ValueError: When a path field is missing from the config or a
            named file does not exist.
    """
    config = json.loads(config_path.read_text(encoding="utf-8"))
    fields = ("map_path", "route_manifest_path", "persona_list_path")
    for field in fields:
        if field not in config:
            raise ValueError(f"the config must name {field}")
    base = config_path.parent
    named: dict[str, object] = {}
    for field in fields:
        path = base / str(config[field])
        if not path.is_file():
            raise ValueError(f"{field} names a file that does not exist: {config[field]}")
        named[field] = json.loads(path.read_text(encoding="utf-8"))
    routes = named["route_manifest_path"]
    personas = named["persona_list_path"]
    if not isinstance(routes, list) or not all(isinstance(item, str) for item in routes):
        raise ValueError("the route manifest must be a list of paths")
    if not isinstance(personas, list) or not all(isinstance(item, str) for item in personas):
        raise ValueError("the persona list must be a list of names")
    return named["map_path"], frozenset(routes), frozenset(personas)


@pytest.fixture(scope="module")
def contract() -> tuple[dict, frozenset[str], frozenset[str], frozenset[str], dict[str, str]]:
    """Build the contract's inputs: sample files plus the fixture digest.

    The digest and the per-page markup come from the synthetic bundle
    (M0's generator through M1's strict ingest), never from a real
    export (R-I1).

    Returns:
        The sample map body, the served routes, the personas, the
        digest's page titles and each page's normalized markup by title.
    """
    body, routes, personas = _load_inputs(_SAMPLES / "design-compare.json")
    unpacked = INGEST.ingest(BG.build_bundle())
    digest = INGEST.digest_of(unpacked)
    titles = frozenset(digest["pages"])
    markup = {page.title: page.normalized_markup for page in unpacked.pages}
    return body, routes, personas, titles, markup


def check_map(
    body: dict,
    digest_titles: frozenset[str],
    page_markup: dict[str, str],
    routes: frozenset[str],
    personas: frozenset[str],
) -> list[str]:
    """Check a schema-2 screen map against the things it points at.

    The rules live in the engine (``judge.check_map_contract``, DC-30), so the
    contract this test checks is the contract a real run enforces.

    Args:
        body: The parsed map document.
        digest_titles: The bundle page titles the design digest carries.
        page_markup: Each digest page's normalized markup, by title.
        routes: The served route paths from the config's route manifest.
        personas: The persona names from the config's persona list.

    Returns:
        One message per problem; empty when the map is sound.
    """
    return JUDGE.check_map_contract(body, digest_titles, page_markup, routes, personas)


def _screen(body: dict, index: int) -> dict:
    """Return the screen entry at ``index``.

    Args:
        body: The parsed map body.
        index: The screen's position (0 marked alpha, 1 unmarked beta,
            2 unmarked alpha state).

    Returns:
        The screen entry.
    """
    return body["screens"][index]


def _region(body: dict, index: int) -> dict:
    """Return a region of the first (marked) screen.

    Args:
        body: The parsed map body.
        index: The region's position (0 header, 1 card, 2 badge,
            3 body_text, 4 nav_list).

    Returns:
        The region entry.
    """
    return _screen(body, 0)["regions"][index]


def _mutated(body: dict, change) -> dict:
    """Deep-copy a map body and apply one breakage to the copy.

    Args:
        body: The sound map body.
        change: A callable that edits the copy in place.

    Returns:
        The broken copy.
    """
    broken = copy.deepcopy(body)
    change(broken)
    return broken


def _clicks(*entries, **changes):
    """Build a breakage that adds ``expected_clicks`` to the marked screen.

    Args:
        *entries: The list's entries; one sound entry when none is given and
            ``changes`` is used to bend it.
        **changes: Fields replaced on the sound entry.

    Returns:
        A callable that switches the screen's navigation on and adds the list.
    """
    listed = list(entries) or [{"label": "docs", "side": "design", "reason": "A prototype control.", **changes}]

    def change(body: dict) -> None:
        """Apply the breakage.

        Args:
            body: The map copy.
        """
        screen = _screen(body, 0)
        screen.pop("navigation")
        screen.pop("reasons")
        screen.update(expected_clicks=listed)

    return change


def test_a_sound_expected_clicks_list_passes(contract) -> None:
    """A marked screen with navigation on may say why a click line is expected."""
    body, routes, personas, titles, markup = contract
    assert check_map(_mutated(body, _clicks()), titles, markup, routes, personas) == []


def test_a_sound_design_file_declaration_passes(contract) -> None:
    """A marked screen may name the export file its design page carries (DC-35)."""
    body, routes, personas, titles, markup = contract
    changed = _mutated(body, lambda b: _screen(b, 0).update(design_file="Alpha.dc.html"))
    assert check_map(changed, titles, markup, routes, personas) == []


def test_an_empty_never_compared_list_is_sound(contract) -> None:
    """A project may have nothing it deliberately never compares."""
    body, routes, personas, titles, markup = contract
    changed = _mutated(body, lambda b: b.update(never_compared=[]))
    assert check_map(changed, titles, markup, routes, personas) == []


def test_a_sound_screen_viewport_and_nav_scope_pass(contract) -> None:
    """A marked screen may name the size it is measured at and its product area (DC-13)."""
    body, routes, personas, titles, markup = contract
    changed = _mutated(
        body, lambda b: _screen(b, 0).update(viewport={"width": 390, "height": 844}, nav_scope="#dc-root main")
    )
    assert check_map(changed, titles, markup, routes, personas) == []


def test_the_committed_sample_map_is_sound(contract) -> None:
    """The committed sample map passes the contract test (AC-1, §4 R-C1)."""
    body, routes, personas, titles, markup = contract
    problems = check_map(body, titles, markup, routes, personas)
    assert problems == [], f"the committed sample map has problems: {problems}"


def test_the_config_names_all_three_paths(tmp_path: Path) -> None:
    """A config missing a path field is reported (AC-7, R6)."""
    broken = json.loads((_SAMPLES / "design-compare.json").read_text(encoding="utf-8"))
    del broken["persona_list_path"]
    (tmp_path / "config.json").write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ValueError, match="must name persona_list_path"):
        _load_inputs(tmp_path / "config.json")


def test_a_named_file_that_does_not_exist_is_reported(tmp_path: Path) -> None:
    """A config naming a missing file is reported (AC-7, R6)."""
    for name in ("design-compare.json", "map.json", "routes.json", "personas.json"):
        (tmp_path / name).write_text((_SAMPLES / name).read_text(encoding="utf-8"), encoding="utf-8")
    config = json.loads((tmp_path / "design-compare.json").read_text(encoding="utf-8"))
    config["route_manifest_path"] = "missing.json"
    (tmp_path / "design-compare.json").write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError, match="does not exist"):
        _load_inputs(tmp_path / "design-compare.json")


# One breakage per rule: a label, the edit that breaks a copy of the sound map, and a substring the problem
# must contain. The contract is checked on it twice: directly, and as a real run reads a project (DC-30).
_BREAKAGES = [
        # --- R1 / AC-2: document shape ---------------------------------
        ("a wrong schema version", lambda b: b.update(schema=1), "schema must be 2"),
        (
            "a schema that is not an integer",
            lambda b: b.update(schema=2.0),
            "schema must be 2",
        ),
        ("a missing default", lambda b: b.pop("defaults"), "defaults need numeric"),
        ("a non-numeric default", lambda b: b["defaults"].update(layout_px="8"), "defaults need numeric"),
        (
            "an unknown key in defaults",
            lambda b: b["defaults"].update(extra=1),
            "unknown key(s) in defaults",
        ),
        ("a zero default", lambda b: b["defaults"].update(delta_e=0), "must be above zero"),
        (
            "a never_compared entry missing its label",
            lambda b: b["never_compared"][0].pop("label"),
            "exactly name, label and reason",
        ),
        (
            "a blank never_compared reason",
            lambda b: b["never_compared"][0].update(reason=" "),
            "needs a reason of 1 to 200",
        ),
        (
            "an over-long never_compared reason",
            lambda b: b["never_compared"][0].update(reason="r" * 201),
            "1 to 200 characters",
        ),
        ("an emptied screen list", lambda b: b.update(screens=[]), "at least one screen"),
        ("an unknown top-level key", lambda b: b.update(extra=1), "unknown key"),
        ("an unknown screen key", lambda b: _screen(b, 0).update(extra=1), "unknown key"),
        ("an unknown region key", lambda b: _region(b, 0).update(extra=1), "unknown key"),
        # --- R2 / AC-3: addressing -------------------------------------
        (
            "a title not in the digest",
            lambda b: _screen(b, 2).update(title="Ghost screen"),
            "not in the design digest",
        ),
        ("a blank title", lambda b: _screen(b, 0).update(title="  "), "non-empty title"),
        (
            "a title and state pair listed twice",
            lambda b: b["screens"].append(copy.deepcopy(_screen(b, 0))),
            "already addressed",
        ),
        (
            "a step with two actions",
            lambda b: _screen(b, 2).update(state=[{"click": "Alpha", "select": "Alpha"}]),
            "exactly one of click or select",
        ),
        (
            "a step with no action",
            lambda b: _screen(b, 2).update(state=[{}]),
            "exactly one of click or select",
        ),
        (
            "a step with a blank label",
            lambda b: _screen(b, 2).update(state=[{"click": "  "}]),
            "a step needs a non-empty label",
        ),
        (
            "a step label missing from the page",
            lambda b: _screen(b, 2).update(state=[{"select": "Quota reached"}]),
            "does not occur",
        ),
        # --- R3 / AC-4: counterpart ------------------------------------
        (
            "a route not in the manifest",
            lambda b: _screen(b, 1).update(route="/nope"),
            "not in the route manifest",
        ),
        (
            "a route with a scheme",
            lambda b: _screen(b, 1).update(route="https://evil.example/beta"),
            "names no scheme or host",
        ),
        (
            "a route on another host",
            lambda b: _screen(b, 1).update(route="//evil.example/beta"),
            "names no scheme or host",
        ),
        (
            "a query over an unserved path",
            lambda b: _screen(b, 1).update(route="/ghost?x=1"),
            "only when its path is served",
        ),
        (
            "a persona not in the list",
            lambda b: _screen(b, 0).update(persona="nobody"),
            "not in the persona list",
        ),
        ("a bad origin", lambda b: _screen(b, 1).update(origin="staging"), "origin must be public or seeded"),
        (
            "a public screen with a persona",
            lambda b: _screen(b, 1).update(persona="active"),
            "a public screen carries no persona",
        ),
        (
            "a seeded screen without a persona",
            lambda b: _screen(b, 0).pop("persona"),
            "a seeded screen needs a persona",
        ),
        (
            "a blank no_counterpart",
            lambda b: _screen(b, 2).update(no_counterpart=" "),
            "1 to 200 characters",
        ),
        (
            "an over-long no_counterpart",
            lambda b: _screen(b, 2).update(no_counterpart="r" * 201),
            "1 to 200 characters",
        ),
        (
            "a marked screen with no counterpart",
            lambda b: _screen(b, 2).update(marked=True),
            "cannot be marked",
        ),
        # --- R4 / AC-5: the owner switch and the measuring inputs ------
        ("a marked screen without regions", lambda b: _screen(b, 0).pop("regions"), "needs regions"),
        (
            "an unmarked screen with regions",
            lambda b: _screen(b, 1).update(
                regions=[{"name": "x", "label": "X", "design": "a", "app": "b"}]
            ),
            "carries no regions",
        ),
        (
            "a marked screen without a ready selector",
            lambda b: _screen(b, 0).pop("ready"),
            "needs a ready selector",
        ),
        ("a marked screen without prepare", lambda b: _screen(b, 0).pop("prepare"), "needs prepare"),
        (
            "a marked screen without fonts",
            lambda b: _screen(b, 0).pop("fonts_required"),
            "needs fonts_required",
        ),
        (
            "an unmarked screen with a ready selector",
            lambda b: _screen(b, 1).update(ready="#x"),
            "an unmarked screen carries no ready",
        ),
        # --- DC-13 (M3b): the measuring spec's screen-level keys --------
        (
            "a viewport on an unmarked screen",
            lambda b: _screen(b, 1).update(viewport={"width": 390, "height": 844}),
            "an unmarked screen carries no viewport",
        ),
        (
            "a nav_scope on an unmarked screen",
            lambda b: _screen(b, 1).update(nav_scope="#dc-root main"),
            "an unmarked screen carries no nav_scope",
        ),
        (
            "a viewport that is not an object",
            lambda b: _screen(b, 0).update(viewport="wide"),
            "exactly width and height",
        ),
        (
            "a viewport with an unknown key",
            lambda b: _screen(b, 0).update(viewport={"width": 100, "height": 100, "depth": 2}),
            "exactly width and height",
        ),
        (
            "a viewport with a missing height",
            lambda b: _screen(b, 0).update(viewport={"width": 100}),
            "exactly width and height",
        ),
        (
            "a fractional viewport width",
            lambda b: _screen(b, 0).update(viewport={"width": 1.5, "height": 100}),
            "positive integer",
        ),
        (
            "a boolean viewport height",
            lambda b: _screen(b, 0).update(viewport={"width": 100, "height": True}),
            "positive integer",
        ),
        (
            "a zero viewport height",
            lambda b: _screen(b, 0).update(viewport={"width": 100, "height": 0}),
            "positive integer",
        ),
        (
            "a nav_scope that is not a string",
            lambda b: _screen(b, 0).update(nav_scope=3),
            "non-empty selector string",
        ),
        (
            "a blank nav_scope",
            lambda b: _screen(b, 0).update(nav_scope="  "),
            "non-empty selector string",
        ),
        # --- DC-30 (R11): what the measuring child reads as string[] ----
        (
            "a prepare entry that is a number",
            lambda b: _screen(b, 0).update(prepare=[1]),
            "every prepare entry must be a non-empty string",
        ),
        (
            "a blank prepare entry",
            lambda b: _screen(b, 0).update(prepare=["#a", " "]),
            "every prepare entry must be a non-empty string",
        ),
        (
            "a fonts_required entry that is null",
            lambda b: _screen(b, 0).update(fonts_required=[None]),
            "every fonts_required entry must be a non-empty string",
        ),
        # --- DC-35: the design file declaration -------------------------
        (
            "a design file with a slash",
            lambda b: _screen(b, 0).update(design_file="sub/Tokens.dc.html"),
            "plain file name",
        ),
        (
            "a design file with whitespace",
            lambda b: _screen(b, 0).update(design_file="Tokens .dc.html"),
            "plain file name",
        ),
        (
            "a design file with a control character",
            lambda b: _screen(b, 0).update(design_file="\u0000x.dc.html"),
            "plain file name",
        ),
        (
            "an empty design file",
            lambda b: _screen(b, 0).update(design_file=""),
            "plain file name",
        ),
        (
            "a design file over the cap",
            lambda b: _screen(b, 0).update(design_file="A" * 201),
            "plain file name",
        ),
        (
            "a design file that is not a string",
            lambda b: _screen(b, 0).update(design_file=17),
            "plain file name",
        ),
        (
            "a design file on an unmarked screen",
            lambda b: _screen(b, 1).update(design_file="Beta.dc.html"),
            "only for a marked screen",
        ),
        # --- R5 / AC-6: regions, tolerances, switch-offs, reasons ------
        ("a region name listed twice", lambda b: _region(b, 1).update(name="header"), "listed twice"),
        ("a non-snake_case region name", lambda b: _region(b, 0).update(name="Header"), "snake_case"),
        ("an empty selector", lambda b: _region(b, 0).update(design=" "), "non-empty design selector"),
        ("a region without a label", lambda b: _region(b, 0).pop("label"), "needs a display label"),
        ("a label that is the name", lambda b: _region(b, 0).update(label="header"), "needs a display label"),
        ("a label with markup", lambda b: _region(b, 0).update(label="Header <b>"), "needs a display label"),
        (
            "a label past 40 characters",
            lambda b: _region(b, 0).update(label="r" * 41),
            "needs a display label",
        ),
        (
            "a layout_px that is neither number nor object",
            lambda b: _region(b, 0).update(layout_px="8"),
            "positive number or an x/y/w/h object",
        ),
        (
            "a null reasons object",
            lambda b: _region(b, 2).update(reasons=None),
            "reasons must be an object",
        ),
        (
            "relative_to naming an unknown region",
            lambda b: _region(b, 1).update(relative_to="ghost"),
            "must name another region",
        ),
        (
            "relative_to naming the region itself",
            lambda b: _region(b, 0).update(relative_to="header"),
            "must name another region",
        ),
        (
            "a bad axis in layout_px",
            lambda b: _region(b, 1).update(layout_px={"z": 1}),
            "x/y/w/h",
        ),
        (
            "a zero axis tolerance",
            lambda b: _region(b, 1).update(layout_px={"x": 0, "y": None}),
            "must be above zero",
        ),
        ("a zero region delta_e", lambda b: _region(b, 1).update(delta_e=0), "must be above zero"),
        ("colours spelled true", lambda b: _region(b, 2).update(colours=True), "may only be false"),
        ("texts spelled true", lambda b: _region(b, 3).update(texts=True), "may only be false"),
        ("counts spelled true", lambda b: _region(b, 4).update(counts=True), "may only be false"),
        (
            "container spelled false",
            lambda b: _region(b, 4).update(container=False),
            "may only be true",
        ),
        (
            "counts off without the container opt-in",
            lambda b: _region(b, 2).update(counts=False),
            "needs container: true",
        ),
        (
            "an off marker without a reason",
            lambda b: _region(b, 2).update(reasons={}),
            "carries no reason",
        ),
        (
            "a reason without an off marker",
            lambda b: _region(b, 1)["reasons"].update(
                colours={"measured": 1, "date": "2026-11-07", "text": "x"}
            ),
            "names no off marker",
        ),
        (
            "a non-numeric measured value",
            lambda b: _region(b, 2)["reasons"]["colours"].update(measured="3.1"),
            "measured must be a number",
        ),
        (
            "an unparseable date",
            lambda b: _region(b, 2)["reasons"]["colours"].update(date="2026-13-01"),
            "ISO date",
        ),
        (
            "a blank reason text",
            lambda b: _region(b, 2)["reasons"]["colours"].update(text=" "),
            "1 to 200 characters",
        ),
        (
            "an over-long reason text",
            lambda b: _region(b, 2)["reasons"]["colours"].update(text="r" * 201),
            "1 to 200 characters",
        ),
        (
            "navigation spelled true",
            lambda b: _screen(b, 0).update(navigation=True),
            "navigation may only be false",
        ),
        (
            "navigation off without a reason",
            lambda b: _screen(b, 0).pop("reasons"),
            "without a reason",
        ),
        (
            "a screen-level reason without an off marker",
            lambda b: _screen(b, 1).update(
                reasons={"navigation": {"measured": 1, "date": "2026-11-07", "text": "x"}}
            ),
            "names no off marker",
        ),
        # --- DC-14: what the judge also refuses at run time --------------
        ("a null region delta_e", lambda b: _region(b, 1).update(delta_e=None), "delta_e must be above zero"),
        (
            "an infinite region delta_e",
            lambda b: _region(b, 1).update(delta_e=float("inf")),
            "delta_e must be above zero",
        ),
        (
            "an infinite layout_px",
            lambda b: _region(b, 0).update(layout_px=float("inf")),
            "must be above zero",
        ),
        (
            "an infinite axis tolerance",
            lambda b: _region(b, 1)["layout_px"].update(x=float("inf")),
            "must be above zero",
        ),
        (
            "an infinite default",
            lambda b: b["defaults"].update(layout_px=float("inf")),
            "defaults must be above zero",
        ),
        (
            "a default that is not a number at all",
            lambda b: b["defaults"].update(delta_e=float("nan")),
            "defaults must be above zero",
        ),
        ("a title with markup", lambda b: _screen(b, 0).update(title="Alpha <b>"), "not a showable title"),
        ("a title with a newline", lambda b: _screen(b, 0).update(title="Alpha\nscreen"), "not a showable title"),
        ("a title past 200 characters", lambda b: _screen(b, 0).update(title="a" * 201), "not a showable title"),
        (
            "a never_compared name with a space",
            lambda b: b["never_compared"][0].update(name="Footer note"),
            "name must be snake_case",
        ),
        (
            "a never_compared name past 40 characters",
            lambda b: b["never_compared"][0].update(name="a" * 41),
            "name must be snake_case",
        ),
        (
            "a never_compared label with markup",
            lambda b: b["never_compared"][0].update(label="<b>"),
            "label must be 1 to 40",
        ),
        (
            "a never_compared label past 40 characters",
            lambda b: b["never_compared"][0].update(label="a" * 41),
            "label must be 1 to 40",
        ),
        (
            "a never_compared name listed twice",
            lambda b: b["never_compared"].append(dict(b["never_compared"][0])),
            "never_compared name is listed twice",
        ),
        ("an empty expected_clicks list", lambda b: _screen(b, 0).update(expected_clicks=[]), "non-empty list"),
        (
            "expected_clicks on an unmarked screen",
            lambda b: _screen(b, 1).update(expected_clicks=[{"label": "a", "side": "page", "reason": "x"}]),
            "only for a marked screen",
        ),
        (
            "expected_clicks with navigation off",
            lambda b: _screen(b, 0).update(expected_clicks=[{"label": "a", "side": "page", "reason": "x"}]),
            "only for a marked screen",
        ),
        ("an expected click with an extra key", _clicks(extra=1), "exactly label, side and reason"),
        ("an expected click label with a digit", _clicks(label="docs 2"), "normalised form"),
        ("an expected click on an unknown side", _clicks(side="neither"), "side must be one of"),
        ("an expected click without a reason", _clicks(reason=" "), "a reason must be"),
        (
            "an expected click listed twice",
            _clicks(
                {"label": "docs", "side": "design", "reason": "x"},
                {"label": "docs", "side": "page", "reason": "y"},
            ),
            "listed twice",
        ),
]


@pytest.mark.parametrize(("label", "change", "expected"), _BREAKAGES)
def test_each_rule_fails_on_a_broken_copy(contract, label, change, expected) -> None:
    """Each schema-2 rule fails on its named breakage (AC-2..AC-6).

    Args:
        contract: The sample contract inputs.
        label: The breakage's name in the case list.
        change: The edit that breaks the copy.
        expected: A substring the reported problem must contain.
    """
    body, routes, personas, titles, markup = contract
    problems = check_map(_mutated(body, change), titles, markup, routes, personas)
    assert any(expected in problem for problem in problems), (
        f"{label}: expected a problem containing {expected!r}, got {problems}"
    )


@pytest.fixture(scope="module")
def sample_project(tmp_path_factory) -> Path:
    """Copy the committed sample project once, for the real-run table.

    Args:
        tmp_path_factory: The session's temporary-folder factory.

    Returns:
        The copy's root; each case rewrites its ``map.json``.
    """
    root = tmp_path_factory.mktemp("sample_project") / "project"
    shutil.copytree(_SAMPLES, root)
    return root


@pytest.mark.parametrize(("label", "change", "expected"), _BREAKAGES)
def test_each_rule_also_stops_a_real_run(sample_project, label, change, expected) -> None:
    """The contract this file checks is the contract a real run enforces (DC-30).

    The same breakage, applied to the sample project's own ``map.json``, makes
    ``judge.validate_project`` refuse the project with that problem named. A
    non-finite number in a case is written as ``Infinity`` or ``NaN``, which
    Python's JSON reader accepts, as it does for a real map.

    Args:
        sample_project: The copied sample project.
        label: The breakage's name in the case list.
        change: The edit that breaks the copy.
        expected: A substring the refusal must contain.
    """
    body = json.loads((_SAMPLES / "map.json").read_text(encoding="utf-8"))
    change(body)
    (sample_project / "map.json").write_text(json.dumps(body), encoding="utf-8")
    config = CONFIG.load_config(sample_project / "design-compare.json")
    with pytest.raises(JUDGE.InputError) as refused:
        JUDGE.validate_project(config)
    assert expected in str(refused.value), f"{label}: {refused.value}"
