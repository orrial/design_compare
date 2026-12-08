"""Contract tests between the judge and its neighbours (DC-14, M3c).

The judge, the plain layer, the config loader and the screen-map contract each hold a part of the
same rules. These tests prove the parts agree: the sample map is accepted by both map checks, a
broken map is refused by both, everything the judge writes can be read back by the plain layer, the
shared limits are equal, and the judge runs as a script. Requirement and acceptance traces live in
``.requirements/20261127T203523Z_m3c_judge_plain_adaptation/REQUIREMENTS.md``.
"""

import copy
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_SAMPLES = _ENGINE / "samples"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The module's file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


JUDGE = _load("judge_for_judge_contract", _ENGINE / "judge.py")
PLAIN = _load("plain_for_judge_contract", _ENGINE / "plain.py")
CONFIG = _load("config_for_judge_contract", _ENGINE / "config.py")
MAP = _load("map_contract_for_judge_contract", _ROOT / "tests" / "integration" / "test_map_schema2_contract.py")

# Literal copies of what the map contract is documented to accept (design doc, M3a and M3d). The judge's
# constants must equal them; the contract itself reuses the judge's constants, so these stay an outside check.
_SNAKE = r"[a-z][a-z0-9_]{0,63}"
_DISPLAY = r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}"
_TOP_KEYS = frozenset({"schema", "defaults", "never_compared", "screens", "_comment"})
_SCREEN_KEYS = frozenset(
    {
        "title",
        "state",
        "marked",
        "route",
        "origin",
        "persona",
        "no_counterpart",
        "ready",
        "prepare",
        "fonts_required",
        "regions",
        "navigation",
        "reasons",
        "expected_clicks",
        "viewport",
        "nav_scope",
        "design_file",
    }
)
_REGION_KEYS = frozenset(
    {
        "name",
        "label",
        "design",
        "app",
        "layout_px",
        "delta_e",
        "relative_to",
        "container",
        "counts",
        "colours",
        "texts",
        "reasons",
    }
)


def _sample() -> dict:
    """Read the committed sample map.

    Returns:
        A fresh copy of the map.
    """
    return json.loads((_SAMPLES / "map.json").read_text(encoding="utf-8"))


def _check_map(body: dict) -> list[str]:
    """Run the map contract with inputs that suit every title in the map.

    Titles, markup, routes and personas are not what these tests are about, so they are taken from the
    sound sample map itself.

    Args:
        body: The map to check.

    Returns:
        The contract's problem list.
    """
    sound = _sample()["screens"]
    titles = frozenset(screen["title"] for screen in sound)
    markup = dict.fromkeys(titles, "Alpha")
    routes = frozenset(screen["route"].partition("?")[0] for screen in sound if "route" in screen)
    personas = frozenset(screen["persona"] for screen in sound if "persona" in screen)
    return MAP.check_map(body, titles, markup, routes, personas)


def _loader_refusal(tmp_path: Path, body: dict) -> str | None:
    """Run the judge's loader over a map.

    Args:
        tmp_path: A folder to write the map into.
        body: The map.

    Returns:
        The refusal message, or ``None`` when the map loads.
    """
    path = tmp_path / "map.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    try:
        JUDGE.load_map(path)
    except JUDGE.InputError as error:
        return str(error)
    return None


def test_both_map_checks_accept_the_sample_map(tmp_path: Path) -> None:
    """The committed sample loads unchanged and passes the contract (AC1.2, AC2.7)."""
    assert _loader_refusal(tmp_path, _sample()) is None
    assert _check_map(_sample()) == []


def _first(body: dict) -> dict:
    """Return the sample map's marked screen.

    Args:
        body: The map.

    Returns:
        The screen.
    """
    return body["screens"][0]


def _region(body: dict, index: int) -> dict:
    """Return a region of the marked screen.

    Args:
        body: The map.
        index: 0 header, 1 card, 2 badge, 3 body_text, 4 nav_list.

    Returns:
        The region.
    """
    return _first(body)["regions"][index]


def _clicks_on(body: dict, entries: list) -> None:
    """Switch the click check on and record expected clicks.

    Args:
        body: The map.
        entries: The ``expected_clicks`` value.
    """
    del _first(body)["navigation"], _first(body)["reasons"]
    _first(body)["expected_clicks"] = entries


def _switch(body: dict, index: int, **values: object) -> None:
    """Change a switch on a region and drop its reasons, so only the switch is wrong.

    Args:
        body: The map.
        index: The region's position.
        **values: The new values.
    """
    _region(body, index).pop("reasons")
    _region(body, index).update(values)


def _navigation_true(body: dict) -> None:
    """Spell the screen's click switch ``true``, without the reason it no longer needs.

    Args:
        body: The map.
    """
    del _first(body)["reasons"]
    _first(body)["navigation"] = True


def _container_as_text(body: dict) -> None:
    """Make the container flag text, without the count switch that depends on it.

    Args:
        body: The map.
    """
    del _region(body, 4)["counts"]
    _switch(body, 4, container="yes")


# (case, breakage, words of the loader's refusal, words of the contract's problem). Each breakage leaves
# everything else sound, so a row fails when the rule it names is removed from either side. Region 2 (badge)
# is the one renamed because no other region is placed inside it.
_BROKEN: list[tuple[str, Callable[[dict], object], str, str]] = [
    ("another schema", lambda b: b.update(schema=1), "unsupported schema", "schema must be 2"),
    ("no screens", lambda b: b.update(screens=[]), "lacks a screen list", "at least one screen"),
    ("a zero default", lambda b: b["defaults"].update(delta_e=0), "default tolerances", "defaults must be above"),
    (
        "an infinite default",
        lambda b: b["defaults"].update(layout_px=float("inf")),
        "default tolerances",
        "defaults must be above",
    ),
    ("an unknown screen key", lambda b: _first(b).update(extra=1), "unknown screen key", "on a screen"),
    ("an unknown region key", lambda b: _region(b, 0).update(extra=1), "unknown region key", "on a region"),
    ("no title", lambda b: _first(b).pop("title"), "needs a title", "non-empty title"),
    ("a title with markup", lambda b: _first(b).update(title="<b>"), "needs a title", "not a showable title"),
    ("no marked switch", lambda b: _first(b).pop("marked"), "marked must be", "marked must be"),
    ("marked as text", lambda b: _first(b).update(marked="yes"), "marked must be", "marked must be"),
    ("marked without regions", lambda b: _first(b).pop("regions"), "needs regions", "needs regions"),
    (
        "an address listed twice",
        lambda b: b["screens"].append(copy.deepcopy(_first(b))),
        "same title and state twice",
        "already addressed",
    ),
    ("a region name twice", lambda b: _region(b, 2).update(name="header"), "listed twice", "names are unique"),
    ("a region name with a capital", lambda b: _region(b, 2).update(name="Badge"), "snake_case", "snake_case"),
    ("a label with markup", lambda b: _region(b, 0).update(label="<b>"), "needs a label", "needs a display label"),
    ("a null delta_e", lambda b: _region(b, 1).update(delta_e=None), "delta_e is not", "delta_e must be"),
    ("a null layout_px", lambda b: _region(b, 0).update(layout_px=None), "layout_px is not", "layout_px must be"),
    (
        "an infinite axis",
        lambda b: _region(b, 1)["layout_px"].update(x=float("inf")),
        "layout_px is not",
        "layout_px.x must be",
    ),
    ("an unknown axis", lambda b: _region(b, 0).update(layout_px={"z": 1}), "layout_px is not", "x/y/w/h"),
    (
        "colours spelled true",
        lambda b: _switch(b, 2, colours=True),
        "colours may only be false",
        "colours may only be false",
    ),
    ("texts spelled true", lambda b: _switch(b, 3, texts=True), "texts may only be false", "texts may only be false"),
    (
        "counts spelled true",
        lambda b: _switch(b, 4, counts=True),
        "counts may only be false",
        "counts may only be false",
    ),
    ("navigation spelled true", _navigation_true, "navigation may only be false", "navigation may only be false"),
    ("container as text", _container_as_text, "container must be", "container is the opt-in"),
    (
        "a bad relative_to",
        lambda b: _region(b, 1).update(relative_to="ghost"),
        "relative_to must name",
        "must name another region",
    ),
    ("never_compared that is no list", lambda b: b.update(never_compared={}), "must be a list", "must be a list"),
    (
        "a never_compared name with a space",
        lambda b: b["never_compared"][0].update(name="a b"),
        "a name must be",
        "name must be snake_case",
    ),
    (
        "a never_compared label with markup",
        lambda b: b["never_compared"][0].update(label="<b>"),
        "a label must be",
        "label must be 1 to 40",
    ),
    ("empty expected_clicks", lambda b: _clicks_on(b, []), "non-empty list", "non-empty list"),
    (
        "expected_clicks with navigation off",
        lambda b: _first(b).update(expected_clicks=[{"label": "a", "side": "page", "reason": "x"}]),
        "only for a marked screen",
        "only for a marked screen",
    ),
]


@pytest.mark.parametrize(
    ("change", "loader_words", "contract_words"),
    [case[1:] for case in _BROKEN],
    ids=[case[0] for case in _BROKEN],
)
def test_both_map_checks_refuse_the_same_broken_map(
    tmp_path: Path, change: Callable[[dict], object], loader_words: str, contract_words: str
) -> None:
    """A map the contract refuses never reaches a verdict, and the reverse (AC2.7).

    Args:
        tmp_path: The test's folder.
        change: The breakage.
        loader_words: What the loader's refusal must say.
        contract_words: What one of the contract's problems must say.
    """
    body = _sample()
    change(body)
    refusal = _loader_refusal(tmp_path, body)
    assert refusal is not None and loader_words in refusal, refusal
    problems = _check_map(body)
    assert any(contract_words in problem for problem in problems), problems


# ---------------------------------------------------------------------------
# What the judge writes, the plain layer reads (AC8.4)
# ---------------------------------------------------------------------------


def _box(x: int = 0, y: int = 0, w: int = 100, h: int = 50) -> dict:
    """Build a measured box.

    Args:
        x: Left edge.
        y: Top edge.
        w: Width.
        h: Height.

    Returns:
        The box.
    """
    return {"x": x, "y": y, "w": w, "h": h}


def _measured(box: dict | None = None, bg: str | None = "rgb(18, 20, 23)", **extra: object) -> dict:
    """Build a measured region.

    Args:
        box: The box; a default one when omitted.
        bg: The background colour, or ``None``.
        **extra: Further fields, such as ``children``.

    Returns:
        The region.
    """
    return {"box": _box() if box is None else box, "bg": bg, "border": None, **extra}


def _clicked(label: str, landing: str) -> dict:
    """Build a clicked design item.

    Args:
        label: The item's label.
        landing: The design's fingerprint after the click.

    Returns:
        The item.
    """
    return {"label": label, "kind": "button", "landing": landing}


def _linked(label: str, host: str, path: str) -> dict:
    """Build a design link that was read, not clicked.

    Args:
        label: The item's label.
        host: The address's host.
        path: The address's path.

    Returns:
        The item.
    """
    return {"label": label, "kind": "link", "host": host, "path": path}


def _page(label: str, kind: str = "link", route: str | None = None, external: str | None = None) -> dict:
    """Build a clickable item of the real page.

    Args:
        label: The item's label.
        kind: ``link`` or ``button``.
        route: Where a link of the site goes.
        external: The host of a link to another site.

    Returns:
        The item.
    """
    return {"label": label, "kind": kind, "route": route, "external": external}


def _judged(tmp_path: Path) -> dict:
    """Judge the sample map against measurements that produce every kind of record.

    The test's copy of the map switches the click check and the item count on, which the committed
    sample switches off, and marks the second screen so a click can land on another screen.

    Args:
        tmp_path: The test's folder.

    Returns:
        The marked screen's result as the judge wrote it to the report.
    """
    body = _sample()
    screen = _first(body)
    del screen["navigation"], screen["reasons"]
    del _region(body, 4)["counts"], _region(body, 4)["reasons"]
    other = body["screens"][1]
    other.update(marked=True, regions=[{"name": "header", "label": "Header", "design": "h1", "app": "h1"}])
    design = {
        "header": _measured(),
        "card": _measured(),
        "badge": _measured(),
        "body_text": _measured(),
        "nav_list": _measured(children=5),
    }
    page = {
        "header": _measured(_box(w=150)),
        "card": _measured(_box(x=40), bg="rgb(200, 20, 23)"),
        "badge": _measured() | {"box": None, "bg": None},
        "body_text": _measured(bg=None),
        "nav_list": _measured(children=3),
    }
    sides = {}
    for side, regions, string, block in (("design", design, "plan", 500), ("app", page, "usage", 700)):
        sides[side] = {
            "regions": regions,
            "blocks": [_box(x=block, w=60, h=60)],
            "page_box": {"w": 1000, "h": 800},
            "truncated": 0,
            "texts": {"screen": [{"text": string, "region": "header"}], "truncated": 0},
        }
    here, there, unlisted = "a" * 16, "b" * 16, "c" * 16
    navigation = {
        "design": {
            "here": here,
            "items": [
                _clicked("billing", there),
                _clicked("usage", here),
                _clicked("plans", unlisted),
                _linked("docs", "docs.example.com", "/"),
                _linked("home", "app.example.com", "/home"),
                _linked("help", "help.example.com", "/"),
                _linked("terms", "terms.example.com", "/"),
            ],
            "truncated": 0,
        },
        "app": {
            "items": [
                _page("billing", route=other["route"]),
                _page("usage", route="/usage"),
                _page("help", kind="button"),
                _page("plans", route="/plans"),
                _page("docs", route="/docs"),
                _page("home", external="elsewhere.example.com"),
                _page("sign out", route="/logout"),
            ],
            "truncated": 0,
        },
    }
    plain_sides = {"regions": {"header": _measured()}}
    measurement = {
        "schema": JUDGE.SCHEMA,
        "project": "chromium",
        "screens": [
            {"title": screen["title"], "status": "measured", "navigation": navigation, **sides},
            {
                "title": other["title"],
                "status": "measured",
                "design": plain_sides,
                "app": plain_sides,
                "navigation": {
                    "design": {"here": there, "items": [], "truncated": 0},
                    "app": {"items": [], "truncated": 0},
                },
            },
        ],
    }
    (tmp_path / "measure").mkdir()
    (tmp_path / "measure" / "chromium.measure.json").write_text(json.dumps(measurement), encoding="utf-8")
    (tmp_path / "map.json").write_text(json.dumps(body), encoding="utf-8")
    code = JUDGE.run(
        tmp_path / "map.json",
        tmp_path / "measure",
        tmp_path / "out",
        projects=("chromium",),
        site_hosts=frozenset({"app.example.com"}),
    )
    assert code == 0
    report = json.loads((tmp_path / "out" / "fidelity.json").read_text(encoding="utf-8"))
    return report["screens"]["chromium"][0]


def test_every_record_the_judge_writes_parses_in_the_plain_layer(tmp_path: Path) -> None:
    """Every finding kind and the blocks, texts and navigation records are readable (AC8.4).

    Args:
        tmp_path: The test's folder.
    """
    result = _judged(tmp_path)
    assert result["verdict"] == "differs", result
    assert PLAIN.parse_title(result["title"]) == "Alpha screen"
    regions = PLAIN.parse_regions(result["regions"])
    findings = [PLAIN.parse_finding(raw, regions) for raw in result["findings"]]
    assert {finding.kind for finding in findings} == set(PLAIN.KINDS)
    assert any(finding.anchor for finding in findings)
    blocks = PLAIN.parse_blocks(result["blocks"])
    assert blocks["design"].unlisted and blocks["app"].unlisted
    texts = PLAIN.parse_texts(result["texts"], regions)
    assert texts.design and texts.app
    navigation = PLAIN.parse_navigation(result["navigation"])
    assert {entry.result for entry in navigation.items} == set(PLAIN.NAV_RESULTS)
    assert {entry.design.to for entry in navigation.items if entry.design} == set(PLAIN._NAV_DESIGN_TO)
    assert {entry.page.to for entry in navigation.items if entry.page} == set(PLAIN._NAV_PAGE_TO)
    assert all(PLAIN.nav_shown(entry) and PLAIN.nav_sentence(entry) for entry in navigation.items)


# ---------------------------------------------------------------------------
# Shared rules are equal (AC9.2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("judge_name", "plain_name"),
    [
        ("MAX_CHILDREN", "MAX_CHILDREN"),
        ("MAX_SHOWN_TEXTS", "MAX_TEXTS_SHOWN"),
        ("MAX_SHOWN_NAV", "MAX_NAV_SHOWN"),
        ("MAX_TITLE_LEN", "MAX_TITLE_LEN"),
        ("MAX_BLOCKS", "MAX_BLOCK_BOXES"),
        ("BLOCK_LIMIT", "BOX_LIMIT"),
    ],
)
def test_the_judge_and_the_plain_layer_share_their_caps(judge_name: str, plain_name: str) -> None:
    """What the judge may write, the readers accept.

    Args:
        judge_name: The judge's constant.
        plain_name: The plain layer's constant.
    """
    assert getattr(JUDGE, judge_name) == getattr(PLAIN, plain_name)


def test_the_judges_text_cap_fits_the_plain_layers_display_pattern() -> None:
    """The longest text the judge keeps is the longest the readers show."""
    assert PLAIN.DISPLAY.fullmatch("a" * JUDGE.MAX_TEXT_LEN)
    assert not PLAIN.DISPLAY.fullmatch("a" * (JUDGE.MAX_TEXT_LEN + 1))


def test_the_site_host_pattern_is_the_same_in_the_config_and_the_judge() -> None:
    """A host the config accepts can match a read link."""
    assert CONFIG._SITE_HOST.pattern == JUDGE._HOST.pattern


@pytest.mark.parametrize(
    "title",
    [
        "Overview",
        "Übersicht — 概要",
        "a" * 200,
        "a" * 201,
        "",
        "   ",
        "a <b",
        "a> b",
        "a\nb",
        "a\tb",
        "a\u2028b",
        "a\u2029b",
        "a\u202eb",
        "a\ud800b",
        "a\ue000b",
        "a\u0378b",
        3,
        None,
    ],
)
def test_the_title_rule_is_the_same_everywhere(title: object) -> None:
    """The judge, the plain layer and the map contract answer alike.

    Args:
        title: A candidate title.
    """
    allowed = JUDGE.is_title(title)
    assert PLAIN.is_title(title) is allowed
    body = _sample()
    _first(body)["title"] = title
    refused_by_the_contract = any("title" in problem and "digest" not in problem for problem in _check_map(body))
    assert refused_by_the_contract is not allowed


def test_the_region_patterns_match_the_map_contract() -> None:
    """Names and labels are held to one shape."""
    assert JUDGE._REGION_NAME.pattern.removesuffix(r"\Z") == _SNAKE
    assert JUDGE._REGION_LABEL.pattern.removesuffix(r"\Z") == _DISPLAY
    assert PLAIN.DISPLAY.pattern == _DISPLAY


def test_the_known_keys_match_the_map_contract() -> None:
    """The loader knows the contract's keys, exactly (DC-13 moved viewport and nav_scope into the map)."""
    assert JUDGE.REGION_KEYS == _REGION_KEYS
    assert JUDGE.SCREEN_KEYS == _SCREEN_KEYS
    assert JUDGE._CONTRACT_TOP_KEYS == _TOP_KEYS


def test_every_supported_browser_has_a_plain_name() -> None:
    """A configured browser is never shown as an internal word."""
    for browser in CONFIG.SUPPORTED_BROWSERS:
        assert PLAIN.browser_name(browser) != browser


# ---------------------------------------------------------------------------
# The command line (AC7.4)
# ---------------------------------------------------------------------------


def test_the_judge_runs_as_a_script_from_any_directory(tmp_path: Path) -> None:
    """The script finds its config module beside itself, not in the current folder.

    Args:
        tmp_path: The test's folder.
    """
    config = json.loads((_SAMPLES / "design-compare.json").read_text(encoding="utf-8"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    done = subprocess.run(
        [
            sys.executable,
            str(_ENGINE / "judge.py"),
            "--config",
            str(_SAMPLES / "design-compare.json"),
            "--measure-dir",
            str(tmp_path / "measure"),
            "--out-dir",
            str(tmp_path / "out"),
        ],
        cwd=elsewhere,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    report = json.loads((tmp_path / "out" / "fidelity.json").read_text(encoding="utf-8"))
    assert report["measure_dir_found"] is False
    assert report["projects_missing"] == config["browser_projects"]


# ---------------------------------------------------------------------------
# The refresh flow (DC-15, M4a)
# ---------------------------------------------------------------------------

INGEST = _load("ingest_for_judge_contract", _ENGINE / "ingest.py")
BG = _load("bundle_generator_for_judge_contract", _ROOT / "tests" / "bundle_generator.py")
MUT = _load("mutate_bundle_for_judge_contract", _ROOT / "tests" / "mutate_bundle.py")


def _project(tmp_path: Path, html: str) -> tuple[Path, Path, list[str]]:
    """Build a one-canvas project the config loader and the judge both accept.

    Args:
        tmp_path: The test's folder.
        html: The canvas bundle's text.

    Returns:
        The project root, the bundle's path and the judge's command line.
    """
    root = tmp_path / "project"
    bundle = root / "export" / "canvas" / "canvas.html"
    bundle.parent.mkdir(parents=True)
    bundle.write_text(html, encoding="utf-8")
    # The sample's own map, route manifest and persona list: the whole map contract reads all three (DC-30).
    for name in ("map.json", "routes.json", "personas.json"):
        (root / name).write_text((_SAMPLES / name).read_text(encoding="utf-8"), encoding="utf-8")
    (root / "fonts").mkdir()
    (root / "login-states").mkdir()
    # A project that adopts the convention carries the folder; ``ingest record`` writes only into it.
    (root / "refresh-manifests").mkdir()
    (root / CONFIG.CONFIG_FILENAME).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "design_export_path": "export",
                "map_path": "map.json",
                "route_manifest_path": "routes.json",
                "persona_list_path": "personas.json",
                "app_start_command": "npm run dev",
                "app_origin": "http://127.0.0.1:3000",
                "login_storage_state_paths": {},
                "font_source": "fonts",
                "browser_projects": ["chromium"],
            }
        ),
        encoding="utf-8",
    )
    argv = [
        "--config",
        str(root / CONFIG.CONFIG_FILENAME),
        "--measure-dir",
        str(tmp_path / "measure"),
        "--out-dir",
        str(tmp_path / "out"),
    ]
    return root, bundle, argv


def _staleness_of(out_dir: Path) -> dict:
    """Read the run's one staleness record.

    Args:
        out_dir: The report folder.

    Returns:
        The canvas's staleness record.
    """
    report = json.loads((out_dir / "fidelity.json").read_text(encoding="utf-8"))
    (record,) = report["staleness"]
    return record


def test_the_refresh_flow_records_reads_and_re_records(tmp_path: Path) -> None:
    """The record ``ingest record`` writes at the convention is the one the judge reads (AC2.1, AC3.3, AC3.4).

    Args:
        tmp_path: The test's folder.
    """
    html = BG.build_bundle()
    root, bundle, argv = _project(tmp_path, html)
    manifest = root / "refresh-manifests" / "canvas.json"
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-11-20"]) == 0
    assert JUDGE.main(list(argv), today=date(2026, 11, 25)) == 0
    recorded = _staleness_of(tmp_path / "out")
    assert (recorded["refresh_manifest"], recorded["export_date"], recorded["age_days"]) == (
        "recorded",
        "2026-11-20",
        5,
    )
    assert recorded["design_refreshed"] is False and recorded["changed"] == []
    bundle.write_text(MUT.flip_heading_byte(html), encoding="utf-8")
    assert JUDGE.main(list(argv), today=date(2026, 11, 25)) == 0
    refreshed = _staleness_of(tmp_path / "out")
    assert refreshed["design_refreshed"] is True and refreshed["changed"] == ["Alpha screen"]
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-11-26", "--force"]) == 0
    assert JUDGE.main(list(argv), today=date(2026, 11, 25)) == 0
    re_recorded = _staleness_of(tmp_path / "out")
    assert re_recorded["design_refreshed"] is False and re_recorded["age_days"] == -1
