"""L2 contract suite: the design-comparison screen map (KAN-227, epic KAN-198 A15).

``e2e/design_compare/screens.json`` says which design screen corresponds to which
real route and fixture customer, which screens the owner marked as redesigned, and
how to measure the marked ones. Three readers depend on it (the measuring spec, the
judge and the PR comment), so a wrong entry would show up as a confusing finding or a
crash in CI. This suite checks the map against the things it points at: the route
manifest (``e2e/routes.json``), the fixture customers (``e2e/fixtures/personas.json``)
and the design files themselves (``design/console/``). The rules live in
:func:`check_map` so each one can be shown to fail on a broken copy of the map.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = ROOT / "e2e" / "design_compare" / "screens.json"
ROUTES: dict[str, set[str]] = {}
for _route in json.loads((ROOT / "e2e" / "routes.json").read_text(encoding="utf-8"))["routes"]:
    ROUTES.setdefault(_route["path"], set()).add(_route["method"])
PERSONAS = set(json.loads((ROOT / "e2e" / "fixtures" / "personas.json").read_text(encoding="utf-8"))["personas"])
DESIGN_DIR = ROOT / "design" / "console"
PAGES = ("console.dc.html", "login.dc.html")
DESIGN_TEXT = {page: (DESIGN_DIR / page).read_text(encoding="utf-8") for page in PAGES}

MIN_SCREENS = 10
ORIGINS = ("public", "seeded")
AXES = {"x", "y", "w", "h"}
REGION_KEYS = {
    "name",
    "label",
    "design",
    "app",
    "layout_px",
    "delta_e",
    "relative_to",
    "colours",
    "container",
    "counts",
    "texts",
}
# At most 64 characters, the longest name the comment poster accepts (pr_feedback.py), and no trailing newline.
_SNAKE = re.compile(r"[a-z][a-z0-9_]{0,63}")
# KAN-278: the words a person reads in the report and the comment. Plain letters, digits, spaces and hyphens
# only, so a label can be shown anywhere without escaping surprises, and short enough for a sentence.
_DISPLAY = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}")


def _is_number(value: object) -> bool:
    """Tell whether a JSON value is a number and not a boolean.

    Args:
        value: Any parsed JSON value.

    Returns:
        ``True`` for an int or float that is not a bool.
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_tolerance(where: str, region: dict[str, Any]) -> list[str]:
    """Check one region's tolerance fields.

    Args:
        where: A label for messages, ``screen/region``.
        region: The region entry.

    Returns:
        The problems found, empty when the entry is sound.
    """
    problems: list[str] = []
    layout = region.get("layout_px")
    if isinstance(layout, dict):
        for axis, value in layout.items():
            if axis not in AXES or not (value is None or _is_number(value)):
                problems.append(f"{where}: layout_px entry {axis!r} must be x, y, w or h with a number or null")
    elif layout is not None and not _is_number(layout):
        problems.append(f"{where}: layout_px must be a number or a per-axis table")
    if "delta_e" in region and not _is_number(region["delta_e"]):
        problems.append(f"{where}: delta_e must be a number")
    # KAN-278: a zero tolerance would make the report divide by zero; the judge refuses it too.
    for key, value in (("delta_e", region.get("delta_e")), ("layout_px", layout)):
        numbers = list(value.values()) if isinstance(value, dict) else [value]
        if any(_is_number(n) and n <= 0 for n in numbers):
            problems.append(f"{where}: {key} must be above zero (use null to switch an axis off)")
    if "colours" in region and not isinstance(region["colours"], bool):
        problems.append(f"{where}: colours must be true or false")
    # KAN-283: a container is counted; `counts` may only switch that off, and only on a container.
    container = region.get("container", False)
    if not isinstance(container, bool):
        problems.append(f"{where}: container must be true or false")
    if "counts" in region and (region["counts"] is not False or container is not True):
        problems.append(f"{where}: counts may only be false, and only on a container region")
    # KAN-284: the one-sided text check may only be switched off, on any region.
    if "texts" in region and region["texts"] is not False:
        problems.append(f"{where}: texts may only be false")
    return problems


def _check_regions(sid: str, screen: dict[str, Any]) -> list[str]:
    """Check the regions of a marked screen.

    Args:
        sid: The screen id.
        screen: The marked screen's entry.

    Returns:
        The problems found.
    """
    problems: list[str] = []
    regions = screen.get("regions")
    if not isinstance(regions, list) or not regions:
        return [f"{sid}: a marked screen needs regions"]
    names = [r.get("name") for r in regions if isinstance(r, dict)]
    for region in regions:
        name = region.get("name", "?") if isinstance(region, dict) else "?"
        where = f"{sid}/{name}"
        if not isinstance(region, dict) or not isinstance(name, str) or not _SNAKE.fullmatch(name):
            problems.append(f"{where}: a region needs a snake_case name")
            continue
        if names.count(name) > 1:
            problems.append(f"{where}: region name used twice")
        for key in sorted(set(region) - REGION_KEYS):
            problems.append(f"{where}: unknown key {key!r}")
        label = region.get("label")
        if not isinstance(label, str) or not _DISPLAY.fullmatch(label):
            problems.append(f'{where}: a region needs a display label: add "label" (plain words, max 40)')
        for side in ("design", "app"):
            if not isinstance(region.get(side), str) or not region[side].strip():
                problems.append(f"{where}: no {side} selector")
        anchor = region.get("relative_to")
        if anchor is not None and (anchor == name or anchor not in names):
            problems.append(f"{where}: relative_to must name another region of the screen")
        problems += _check_tolerance(where, region)
    return problems


def _check_marked(sid: str, screen: dict[str, Any]) -> list[str]:
    """Check what a marked screen needs beyond a real counterpart.

    Args:
        sid: The screen id.
        screen: The marked screen's entry.

    Returns:
        The problems found.
    """
    problems = _check_regions(sid, screen)
    title = screen.get("title")
    if not isinstance(title, str) or not _DISPLAY.fullmatch(title):
        problems.append(f'{sid}: a marked screen needs a display title: add "title" (plain words, max 40)')
    design = screen["design"]
    fonts = screen.get("fonts_required")
    if not isinstance(fonts, list) or not fonts or not all(isinstance(f, str) and f for f in fonts):
        problems.append(f"{sid}: a marked screen needs fonts_required")
    if not isinstance(design.get("prepare"), list):
        problems.append(f"{sid}: a marked screen needs design.prepare (a list, possibly empty)")
    if not isinstance(design.get("ready"), str) or not design["ready"].strip():
        problems.append(f"{sid}: a marked screen needs design.ready")
    # KAN-279: the design's product area is one selector, and the screen-level switch may only be false.
    if "nav_scope" in design and not (isinstance(design["nav_scope"], str) and design["nav_scope"].strip()):
        problems.append(f"{sid}: design.nav_scope must be a non-empty selector string")
    if "navigation" in screen and screen["navigation"] is not False:
        problems.append(f"{sid}: navigation may only be false")
    viewport = design.get("viewport")
    if viewport is not None and not (
        isinstance(viewport, dict)
        and set(viewport) == {"width", "height"}
        and all(_is_number(v) for v in viewport.values())
    ):
        problems.append(f"{sid}: design.viewport needs a width and a height")
    return problems


def _check_app(sid: str, screen: dict[str, Any], routes: dict[str, set[str]], personas: set[str]) -> list[str]:
    """Check the real-page side of a screen.

    Args:
        sid: The screen id.
        screen: The screen's entry.
        routes: The methods the portal serves, by path (``e2e/routes.json``).
        personas: The fixture customers.

    Returns:
        The problems found.
    """
    app = screen.get("app")
    if app is None:
        problems = []
        if not str(screen.get("no_counterpart", "")).strip():
            problems.append(f"{sid}: a screen with no real page must say why (no_counterpart)")
        if screen.get("marked") is True:
            problems.append(f"{sid}: a screen with no real page cannot be marked")
        return problems
    problems = []
    # A query string stays part of what the browser opens (the cancelled screen needs ?trip=login), but the manifest
    # lists paths only.
    parts = urlsplit(str(app.get("route")))
    path = parts.path
    # The spec opens this on the portal's own origin: an absolute or protocol-relative URL would open another host.
    if parts.scheme or parts.netloc:
        problems.append(f"{sid}: route {app.get('route')!r} must be a path on the portal, not a URL")
    elif path not in routes:
        problems.append(f"{sid}: route {app.get('route')!r} is not in e2e/routes.json")
    elif "GET" not in routes[path]:
        # KAN-280: Connect pointed at a path the console accepts only for the form post (a visit answers 405).
        problems.append(
            f"{sid}: route {path!r} has no GET entry in e2e/routes.json (it accepts {sorted(routes[path])} only), "
            "so there is no page to compare"
        )
    if app.get("origin") not in ORIGINS:
        problems.append(f"{sid}: origin must be one of {ORIGINS}")
    persona = app.get("persona")
    if persona is not None and persona not in personas:
        problems.append(f"{sid}: persona {persona!r} is not a fixture customer")
    if app.get("origin") == "public" and persona is not None:
        problems.append(f"{sid}: the public portal has no login files, so a public screen has no persona")
    return problems


def _check_steps(sid: str, screen: dict[str, Any], design_text: dict[str, str]) -> list[str]:
    """Check how a screen's design state is reached.

    Marked screens carry steps too (KAN-280): the measuring spec performs them before it measures.

    Args:
        sid: The screen id.
        screen: The screen's entry.
        design_text: The design files' text by page name.

    Returns:
        The problems found.
    """
    problems = []
    steps = screen["design"].get("steps", [])
    if not isinstance(steps, list):
        return [f"{sid}: steps must be a list"]
    for step in steps:
        keys = set(step) if isinstance(step, dict) else set()
        if len(keys) != 1 or not keys <= {"click", "select"}:
            problems.append(f"{sid}: a step is exactly one of click or select")
            continue
        label = next(iter(step.values()))
        if not isinstance(label, str) or label not in design_text[screen["design"]["page"]]:
            problems.append(f"{sid}: step label {label!r} does not occur in the design file")
    return problems


# ---- KAN-299: expected clicks ---------------------------------------------------------------------------------------

EXPECTED_SIDES = ("design", "page", "both")
MAX_LABEL_LEN = 40
MAX_REASON_LEN = 200
PORTAL_SRC = ROOT / "services" / "portal" / "src" / "portal"
# The words of a clickable thing as the sources write them: the text between two tags, or a macro's first argument.
_TEXT_NODE = re.compile(r">([^<>{}]+)<")
_BUTTON_MACRO = re.compile(r'o\.(?:button|link)\("([^"]+)"')
_SCRIPT_STRING = re.compile(r"'([^'\n]+)'")


def normalise_label(text: str) -> str:
    """Write a label the way the page and design readers do.

    Args:
        text: Any text.

    Returns:
        Lower case, no digits, single spaces, no outer space.
    """
    return " ".join(re.sub(r"[0-9]", "", text.lower()).split())


def element_texts(source: str, *, script_strings: bool = False) -> set[str]:
    """List the normalised texts a source file puts between tags or hands to a button macro.

    Args:
        source: The text of a design file, a portal template or a portal module.
        script_strings: Also take the design's single-quoted script strings (its labels such as "Reveal" or
            "Continue to Stripe to cancel" are set by script, not written between tags).

    Returns:
        The non-empty normalised texts. A label that is only a word in a sentence is not in this set.
    """
    found = _TEXT_NODE.findall(source) + _BUTTON_MACRO.findall(source)
    if script_strings:
        found += _SCRIPT_STRING.findall(source)
    return {label for label in (normalise_label(text) for text in found) if label}


def _portal_labels() -> set[str]:
    """Collect the element texts of every portal template and module.

    Returns:
        The union of :func:`element_texts` over ``services/portal/src/portal``.
    """
    labels: set[str] = set()
    for path in [*PORTAL_SRC.rglob("*.html"), *PORTAL_SRC.rglob("*.py")]:
        labels |= element_texts(path.read_text(encoding="utf-8"))
    return labels


PAGE_LABELS = _portal_labels()


def _check_expected_clicks(
    sid: str, screen: dict[str, Any], design_text: dict[str, str], page_labels: set[str]
) -> list[str]:
    """Check a screen's ``expected_clicks`` list (KAN-299).

    Args:
        sid: The screen id.
        screen: The screen's entry.
        design_text: The design files' text by page name.
        page_labels: The element texts of the portal (:data:`PAGE_LABELS`).

    Returns:
        The problems found, empty when the list is sound or absent.
    """
    if "expected_clicks" not in screen:
        return []
    entries = screen["expected_clicks"]
    if not isinstance(entries, list) or not entries:
        return [f"{sid}: expected_clicks must be a non-empty list"]
    problems: list[str] = []
    if screen.get("marked") is not True or not isinstance(screen.get("app"), dict) or screen.get("navigation") is False:
        problems.append(f"{sid}: expected_clicks is only for a marked screen with a real page and navigation on")
    design_labels = element_texts(design_text[screen["design"]["page"]], script_strings=True)
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"label", "side", "reason"}:
            problems.append(f"{sid}: an expected_clicks entry is exactly label, side and reason")
            continue
        label, side, reason = entry["label"], entry["side"], entry["reason"]
        where = f"{sid}/{label}"
        if not isinstance(label, str) or not 0 < len(label) <= MAX_LABEL_LEN or label != normalise_label(label):
            problems.append(f"{where}: expected_clicks label must be 1 to {MAX_LABEL_LEN} characters, normalised")
            continue
        if side not in EXPECTED_SIDES:
            problems.append(f"{where}: expected_clicks side must be one of {EXPECTED_SIDES}")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_REASON_LEN:
            problems.append(f"{where}: expected_clicks reason must be 1 to {MAX_REASON_LEN} characters")
        if label in seen:
            problems.append(f"{where}: expected_clicks label listed twice")
        seen.add(label)
        # An entry must name something that still exists, so it cannot outlive the control it recorded.
        if side in ("design", "both") and label not in design_labels:
            problems.append(f"{where}: expected_clicks label is not a text of the design file")
        if side in ("page", "both") and label not in page_labels:
            problems.append(f"{where}: expected_clicks label is not a text of the portal")
    return problems


def check_map(
    body: dict[str, Any],
    routes: dict[str, set[str]] = ROUTES,
    personas: set[str] = PERSONAS,
    design_text: dict[str, str] = DESIGN_TEXT,
    page_labels: set[str] = PAGE_LABELS,
) -> list[str]:
    """Check a screen map against the things it points at.

    Args:
        body: The parsed ``screens.json``.
        routes: The methods the portal serves, by path (``e2e/routes.json``).
        personas: The fixture customers (``personas.json``).
        design_text: The design files' text by page name.
        page_labels: The portal's element texts, for the expected-clicks entries that name the page.

    Returns:
        One message per problem; empty when the map is sound.
    """
    problems: list[str] = []
    if body.get("schema") != 1:
        problems.append("schema must be 1")
    defaults = body.get("defaults", {})
    if not (_is_number(defaults.get("layout_px")) and _is_number(defaults.get("delta_e"))):
        problems.append("defaults need numeric layout_px and delta_e")
    elif defaults["layout_px"] <= 0 or defaults["delta_e"] <= 0:
        problems.append("defaults must be above zero")
    screens = body.get("screens", [])
    # A floor, not a pin: the owner changes which screens are marked, but an emptied map must fail.
    if len(screens) < MIN_SCREENS:
        problems.append(f"fewer than {MIN_SCREENS} screens are listed")
    ids = [s.get("id") for s in screens]
    for screen in screens:
        sid = screen.get("id")
        if not isinstance(sid, str) or not _SNAKE.fullmatch(sid) or ids.count(sid) > 1:
            problems.append(f"{sid!r}: screen ids are unique snake_case names")
            continue
        if not isinstance(screen.get("marked"), bool):
            problems.append(f"{sid}: marked must be true or false")
        if screen.get("design", {}).get("page") not in design_text:
            problems.append(f"{sid}: design.page must be one of {sorted(design_text)}")
            continue
        problems += _check_app(sid, screen, routes, personas)
        problems += _check_steps(sid, screen, design_text)
        problems += _check_expected_clicks(sid, screen, design_text, page_labels)
        if screen.get("marked") is True:
            problems += _check_marked(sid, screen)
        elif screen.get("regions"):
            problems.append(f"{sid}: an unmarked screen must not carry regions")
    return problems


SYSTEM_DESIGN_PATH = ROOT / ".system_design" / "SYSTEM_DESIGN.md"
TABLE_HEADER = "| Screen | Region | Switched off | Reason |"
# Overview and Sign-in were marked in KAN-227; their switch-offs are explained in that ticket's own section.
KAN_227_SCREENS = {"overview", "signin"}
AXIS_WORDS = (("x", "left edge"), ("y", "top edge"), ("w", "width"), ("h", "height"))


def switched_off(region: dict[str, Any]) -> set[str]:
    """List what a region's entry switches off, in the words the design document uses.

    Args:
        region: One region entry of a marked screen.

    Returns:
        A subset of ``left edge``, ``top edge``, ``width``, ``height``, ``colour`` and ``item count``.
    """
    layout = region.get("layout_px")
    off = {word for axis, word in AXIS_WORDS if isinstance(layout, dict) and axis in layout and layout[axis] is None}
    if region.get("colours") is False:
        off.add("colour")
    # KAN-283: a container whose count is switched off.
    if region.get("container") is True and region.get("counts") is False:
        off.add("item count")
    # KAN-284: a region whose one-sided text check is switched off.
    if region.get("texts") is False:
        off.add("texts")
    return off


def _has_number(layout: object) -> bool:
    """Tell whether a ``layout_px`` entry sets any numeric tolerance.

    Args:
        layout: The region's ``layout_px`` value: absent, a number or a per-axis table.

    Returns:
        True when a number (not null) is set for any axis.
    """
    values = layout.values() if isinstance(layout, dict) else [layout]
    return any(_is_number(v) for v in values)


def table_problems(screen_map: dict[str, Any], design_text: str) -> list[str]:
    """Compare the design document's tolerance table with the map's switch-offs.

    Args:
        screen_map: The parsed screen map.
        design_text: The text of ``SYSTEM_DESIGN.md``.

    Returns:
        The differences found, empty when the table lists exactly the switch-offs the map makes.
    """
    assert TABLE_HEADER in design_text, f"SYSTEM_DESIGN.md has no table headed {TABLE_HEADER!r}"
    # The table is the run of pipe rows under its header; each row is screen, region, what is off, reason.
    lines = design_text.split(TABLE_HEADER, 1)[1].splitlines()[2:]
    rows: dict[tuple[str, str], set[str]] = {}
    for line in lines:
        if not line.startswith("|"):
            break
        screen, region, off = (cell.strip() for cell in line.strip("|").split("|")[:3])
        rows[(screen, region)] = {word.strip() for word in off.split(",")}
    wanted: dict[tuple[str, str], set[str]] = {}
    for screen in screen_map["screens"]:
        if not screen["marked"] or screen["id"] in KAN_227_SCREENS:
            continue
        for region in screen["regions"]:
            if switched_off(region):
                wanted[(screen["title"], region["label"])] = switched_off(region)
    # A table can only list switch-offs; a looser number would hide a difference with no row to explain it.
    problems = [
        f"{(screen['title'], region['label'])}: the map widens a tolerance; "
        "only null (axis off) or colours false is allowed"
        for screen in screen_map["screens"]
        if screen["marked"] and screen["id"] not in KAN_227_SCREENS
        for region in screen["regions"]
        if "delta_e" in region or _has_number(region.get("layout_px"))
    ]
    problems += [
        f"{key}: the map switches off {sorted(off)} but the table has no row"
        for key, off in wanted.items()
        if key not in rows
    ]
    problems += [f"{key}: the table has a row but the map switches nothing off" for key in rows if key not in wanted]
    problems += [
        f"{key}: the table says {sorted(rows[key])}, the map {sorted(wanted[key])}"
        for key in wanted
        if key in rows and rows[key] != wanted[key]
    ]
    return problems


def test_the_tolerance_table_lists_exactly_the_switch_offs_in_the_map(screen_map):
    """The tolerance table in SYSTEM_DESIGN.md and the map's switch-offs say the same thing (KAN-280)."""
    assert table_problems(screen_map, SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_a_switch_off_missing_from_the_table_or_added_to_it_is_reported(screen_map):
    """A planted difference in either direction is caught."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][0]["colours"] = True
    assert any("Current menu item" in p and "table has a row" in p for p in table_problems(broken, text))
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][1]["layout_px"] = {"y": None}
    assert any("Token list" in p and "the table says" in p for p in table_problems(broken, text))
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][1]["layout_px"] = {"y": None, "h": None, "w": None}
    assert any("Token list" in p and "'width'" in p for p in table_problems(broken, text))
    dropped = "\n".join(line for line in text.splitlines() if not line.startswith("| Tokens | Token list |"))
    assert any("Token list" in p and "no row" in p for p in table_problems(screen_map, dropped))


def test_a_count_switched_off_needs_a_row_in_the_table(screen_map):
    """A container whose count is switched off is a switch-off like any other: it needs its row and reason (KAN-283)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][1].update(container=True, counts=False)
    assert any("Token list" in p and "item count" in p and "the table says" in p for p in table_problems(broken, text))
    assert switched_off({"container": True, "counts": False}) == {"item count"}
    # A counted container, or counts left alone, switches nothing off.
    assert switched_off({"container": True}) == set()


def test_a_texts_switch_off_needs_a_row_in_the_table(screen_map):
    """A region whose texts are switched off is a switch-off like any other: it needs its row and reason (KAN-284)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][1]["texts"] = False
    # Token list already has a row (top edge, height), so the texts switch-off shows as a mismatch, not a missing row.
    problems = table_problems(broken, text)
    assert any("Token list" in p and "'texts'" in p and "the table says" in p for p in problems)
    assert switched_off({"texts": False}) == {"texts"}


def test_the_repositories_tables_texts_are_switched_off(screen_map):
    """Sample repository names differ by construction: both repositories tables drop their texts (KAN-284)."""
    overview = {r["name"]: r for r in _screen(screen_map, "overview")["regions"]}
    quota = {r["name"]: r for r in _screen(screen_map, "overview_quota")["regions"]}
    assert overview["repos_table"]["texts"] is False and quota["repos_table"]["texts"] is False
    # Everything else is compared: the menu, the top bar and the sign-in card are where real gaps show.
    assert overview["nav"].get("texts") is None and quota["quota_banner"].get("texts") is None


def test_usage_compares_what_it_was_hiding(screen_map):
    """Usage compares its card height and the Repository sizes top edge, and lists the Plans block (KAN-332)."""
    usage = {r["name"]: r for r in _screen(screen_map, "usage")["regions"]}
    assert switched_off(usage["usage_card"]) == set()
    # The row count is sample data (three rows in the design, two on the page): only the height stays off.
    assert switched_off(usage["repo_sizes"]) == {"height"}
    assert usage["plans"]["label"] == "Plans block"
    assert switched_off(usage["plans"]) == set() and usage["plans"].get("layout_px") is None
    assert usage["plans"].get("colours") is None


def test_the_map_comment_names_the_navigation_keys(screen_map):
    """The map documents the navigation keys for the tools that read them (KAN-279)."""
    assert "nav_scope" in screen_map["_comment"] and "`navigation: false`" in screen_map["_comment"]


def test_the_sign_in_screens_scope_the_design_to_its_product_area(screen_map):
    """The sign-in design draws prototype controls above the product; both sign-in screens exclude them (KAN-279)."""
    scopes = {
        s["id"]: s["design"].get("nav_scope") for s in screen_map["screens"] if s["design"]["page"] == "login.dc.html"
    }
    assert scopes and all(scope == "#dc-root .sc-host > div > div:nth-child(3)" for scope in scopes.values())
    # The console design has no prototype control that is a button, so it needs no scope.
    console = [s for s in screen_map["screens"] if s["design"]["page"] == "console.dc.html"]
    assert console and all("nav_scope" not in s["design"] for s in console)


def test_every_screen_that_switches_navigation_off_is_named_in_the_design_section(screen_map):
    """A screen-level switch-off needs its reason in SYSTEM_DESIGN, which names the screen id in code font (KAN-279)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.index("**Where clicks lead (KAN-279, A15i).**")
    section = text[start : text.index("**Stripe test-mode billing journeys", start)]
    off = [s["id"] for s in screen_map["screens"] if s.get("navigation") is False]
    assert off == ["overview_quota", "overview_no_repositories"]
    for sid in off:
        assert f"`{sid}`" in section, f"{sid} switches navigation off but the design section does not name it"


# KAN-299: what the owner approved on 2026-11-16 (ticket items 1-12 and 14; item 13 is "Fix design" and stays reported).
APPROVED_EXPECTED_CLICKS = {
    ("overview", "disconnect", "both"),
    ("overview", "connect a repository", "both"),
    ("tokens", "reveal", "design"),
    *(
        (sid, "delete account", "page")
        for sid in ("overview", "tokens", "usage", "mcp", "billing", "plan", "cancel")
    ),
    ("mcp", "mint a token", "page"),
    ("plan", "cancel your plan", "page"),
    ("plan", "back to your billing page", "page"),
    ("billing", "manage in stripe", "both"),
    # KAN-337: the design's Stripe card has its own button, which the page also has, so it is a second line.
    ("billing", "open billing portal", "both"),
    ("cancel", "continue to stripe to cancel", "both"),
    ("signin_cancelled", "try again", "both"),
    # KAN-331: the design's Plans buttons do nothing; the page's open Change plan. Owner accepted both as expected.
    ("usage", "downgrade", "both"),
    ("usage", "talk to us", "both"),
}


def _committed_expected_clicks(screen_map: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """List every ``expected_clicks`` entry of the map with its screen id.

    Args:
        screen_map: The parsed map.

    Returns:
        ``(screen id, entry)`` pairs in map order.
    """
    return [(s["id"], e) for s in screen_map["screens"] for e in s.get("expected_clicks", [])]


def test_the_committed_expected_clicks_are_exactly_the_approved_ones(screen_map):
    """An entry hides a line from every report, so adding or dropping one is a deliberate edit (KAN-299)."""
    committed = {(sid, e["label"], e["side"]) for sid, e in _committed_expected_clicks(screen_map)}
    assert committed == APPROVED_EXPECTED_CLICKS
    assert len(_committed_expected_clicks(screen_map)) == len(APPROVED_EXPECTED_CLICKS) == 19
    # The one line the owner chose to fix in the design stays visible: no entry may hide it.
    labels = {(sid, entry["label"]) for sid, entry in _committed_expected_clicks(screen_map)}
    assert ("signin_cancelled", "back to orrial.dev") not in labels


def expected_clicks_section(text: str) -> str:
    """Cut the "Expected clicks (KAN-299)" paragraph and its table out of SYSTEM_DESIGN.

    Args:
        text: The whole design document.

    Returns:
        The text from the paragraph's first words up to the "Cost" paragraph.
    """
    start = text.index("*Expected clicks (KAN-299).*")
    return text[start : text.index("*Cost.* Each design click", start)]


def expected_clicks_table_problems(screen_map: dict[str, Any], section: str) -> list[str]:
    """Check that the design section's table carries every map entry: screen, label, side and reason.

    Args:
        screen_map: The parsed map.
        section: The text from :func:`expected_clicks_section`.

    Returns:
        One message per entry that has no table row with all four, word for word.
    """
    rows = [line for line in section.splitlines() if line.startswith("|")]
    problems = []
    for sid, entry in _committed_expected_clicks(screen_map):
        listed = any(
            f"`{sid}`" in row
            and f'"{entry["label"]}"' in row
            and f"| {entry['side']} |" in row
            and entry["reason"] in row
            for row in rows
        )
        if not listed:
            problems.append(f"{sid}/{entry['label']} is not listed in the design section with its side and reason")
    return problems


def test_every_expected_click_is_listed_in_the_design_section_with_its_reason(screen_map):
    """SYSTEM_DESIGN lists each entry's screen, label, side and reason word for word, so they cannot drift (KAN-299)."""
    section = expected_clicks_section(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8"))
    assert expected_clicks_table_problems(screen_map, section) == []


@pytest.mark.parametrize(
    ("label", "change"),
    [
        ("a changed reason", lambda s: s.replace("there is nothing to reveal later", "nothing to see")),
        ("a changed side", lambda s: s.replace('"reveal" | design |', '"reveal" | both |')),
        ("a changed label", lambda s: s.replace('"reveal"', '"unveil"')),
        ("a missing row", lambda s: "\n".join(line for line in s.splitlines() if '"reveal"' not in line)),
    ],
)
def test_the_design_table_check_fails_on_a_broken_copy(screen_map, label, change):
    """Each way the table can drift from the map is reported, so the check is shown to bite (KAN-299)."""
    section = expected_clicks_section(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8"))
    broken = change(section)
    assert broken != section, label
    assert any("tokens/reveal" in problem for problem in expected_clicks_table_problems(screen_map, broken)), label


NEVER_COMPARED_HEADER = "| Item | Label | Why it is not compared |"
# KAN-332: what the owner decided on 2026-11-17 is deliberately not compared, both parts of the console frame that hold
# the account's real values where the design prints sample data.
APPROVED_NEVER_COMPARED = {"footer_plan_line", "top_bar_subtitle"}


def never_compared_rows(text: str) -> list[tuple[str, str, str]]:
    """Read the design document's table of deliberately not compared items.

    Args:
        text: The whole design document.

    Returns:
        ``(name, label, reason)`` per row, in document order.
    """
    assert NEVER_COMPARED_HEADER in text, f"SYSTEM_DESIGN.md has no table headed {NEVER_COMPARED_HEADER!r}"
    lines = text[text.index(NEVER_COMPARED_HEADER) :].splitlines()[2:]
    rows = []
    for line in lines:
        if not line.startswith("|"):
            break
        name, label, reason = (cell.strip() for cell in line.strip().strip("|").split("|"))
        rows.append((name.strip("`"), label, reason))
    return rows


def never_compared_problems(screen_map: dict[str, Any], text: str) -> list[str]:
    """Compare the document's table with the map's ``never_compared`` list, both ways.

    Args:
        screen_map: The parsed map.
        text: The whole design document.

    Returns:
        One message per difference; empty when the table and the map say the same, word for word.
    """
    wanted = {e["name"]: (e["label"], e["reason"]) for e in screen_map.get("never_compared", [])}
    listed = {name: (label, reason) for name, label, reason in never_compared_rows(text)}
    problems = [f"{name}: the map lists it but the table has no row" for name in wanted if name not in listed]
    problems += [f"{name}: the table has a row but the map does not list it" for name in listed if name not in wanted]
    problems += [
        f"{name}: the table says {listed[name]!r}, the map {wanted[name]!r}"
        for name in wanted
        if name in listed and listed[name] != wanted[name]
    ]
    return problems


def test_the_map_lists_exactly_the_approved_never_compared_items(screen_map):
    """An entry says "this is not checked"; adding or dropping one is a deliberate edit (KAN-332)."""
    assert {e["name"] for e in screen_map["never_compared"]} == APPROVED_NEVER_COMPARED
    assert len(screen_map["never_compared"]) == len(APPROVED_NEVER_COMPARED)


def test_the_design_table_lists_exactly_the_never_compared_items_with_their_reasons(screen_map):
    """SYSTEM_DESIGN and the map say the same thing, word for word, so neither can change alone (KAN-332)."""
    assert never_compared_problems(screen_map, SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("label", "change", "expected"),
    [
        ("a changed reason", lambda s: s.replace("text check never reads it", "nobody reads it", 1), "the table says"),
        ("a changed label", lambda s: s.replace("| Footer plan line |", "| Plan line |"), "the table says"),
        (
            "a missing row",
            lambda s: "\n".join(line for line in s.splitlines() if "`top_bar_subtitle`" not in line),
            "has no row",
        ),
        (
            "an extra row",
            lambda s: s.replace(
                "| `top_bar_subtitle` |", "| `sidebar_footer` | Sidebar footer | A reason. |\n| `top_bar_subtitle` |"
            ),
            "the map does not list it",
        ),
    ],
)
def test_the_never_compared_check_fails_on_a_broken_copy(screen_map, label, change, expected):
    """Each way the table can drift from the map is reported, so the check is shown to bite (KAN-332)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = change(text)
    assert broken != text, label
    assert any(expected in problem for problem in never_compared_problems(screen_map, broken)), label


def test_the_map_comment_names_the_never_compared_key(screen_map):
    """The map documents the key for the tools that read it (KAN-332)."""
    assert "`never_compared`" in screen_map["_comment"]


def test_the_map_comment_names_the_expected_clicks_key(screen_map):
    """The map documents the key for the tools that read it (KAN-299)."""
    assert "`expected_clicks`" in screen_map["_comment"]


def test_the_map_comment_names_the_texts_key(screen_map):
    """The map documents the texts key for the three tools that read it."""
    assert "`texts: false`" in screen_map["_comment"]


@pytest.mark.parametrize(
    "change",
    [
        {"layout_px": 30},
        {"layout_px": {"x": 40}},
        {"layout_px": {"y": None, "h": None, "w": 20}},
        {"delta_e": 10},
    ],
)
def test_a_widened_tolerance_on_a_new_screen_is_refused(screen_map, change):
    """No tolerance is widened to hide a difference: only switching an axis or the colours off is allowed (KAN-280)."""
    broken = copy.deepcopy(screen_map)
    _screen(broken, "tokens")["regions"][1].update(change)
    problems = table_problems(broken, SYSTEM_DESIGN_PATH.read_text(encoding="utf-8"))
    assert any("widens" in p and "Token list" in p for p in problems), problems


def test_overview_counts_its_usage_cards_and_its_menu_and_compares_nothing_else_of_the_row(screen_map):
    """Overview marks the top row and the menu as containers; the row is compared by its count alone (KAN-283)."""
    regions = {r["name"]: r for r in _screen(screen_map, "overview")["regions"]}
    assert regions["usage_cards"]["container"] is True and regions["nav"]["container"] is True
    # Its first card is compared as meter_first and its wrapper paints differently, so nothing else of the row is.
    assert regions["usage_cards"]["layout_px"] == {"x": None, "y": None, "w": None, "h": None}
    assert regions["usage_cards"]["colours"] is False
    # Neither is switched off: a count that is silenced by default would be no check.
    assert all("counts" not in r for r in regions.values())


def test_the_quota_screen_does_not_repeat_the_overview_row_count(screen_map):
    """The same row on the quota screen is not counted again: that difference is reported once, on Overview."""
    quota = {r["name"]: r for r in _screen(screen_map, "overview_quota")["regions"]}
    assert "container" not in quota["usage_cards"]


def test_the_map_comment_names_the_count_keys(screen_map):
    """The map documents its own keys for the three tools that read it."""
    assert "`container: true`" in screen_map["_comment"] and "`counts: false`" in screen_map["_comment"]


def test_connect_is_unmarked_and_says_where_the_list_lives(screen_map):
    """The Connect screen is unmarked, keeps its steps and says why it has no page (KAN-280, owner decision)."""
    connect = _screen(screen_map, "connect")
    assert connect["app"] is None
    assert connect["marked"] is False
    assert connect["design"]["steps"]
    assert "Overview" in connect["no_counterpart"]
    assert "form post" in connect["no_counterpart"]


def test_a_route_may_carry_a_query_when_its_path_is_served(screen_map):
    """A route may carry a query when its path is served (the cancelled screen needs ``?trip=login``)."""
    broken = copy.deepcopy(screen_map)
    _screen(broken, "overview")["app"].update(route="/console?x=1")
    assert check_map(broken) == []


@pytest.fixture(scope="module")
def screen_map() -> dict[str, Any]:
    """Load the committed screen map.

    Returns:
        The parsed map.
    """
    return json.loads(MAP_PATH.read_text(encoding="utf-8"))


def test_the_committed_map_is_sound(screen_map):
    """The committed map is sound."""
    assert check_map(screen_map) == []


def test_every_marked_screen_has_a_real_counterpart_and_every_other_is_either_mapped_or_explained(screen_map):
    """Every marked screen has a real counterpart and every other is either mapped or explained."""
    for screen in screen_map["screens"]:
        assert (screen["app"] is not None) or screen["no_counterpart"].strip()


def _mutated(screen_map: dict[str, Any], change) -> list[str]:
    """Check a broken copy of the map.

    Args:
        screen_map: The committed map.
        change: A function that breaks a deep copy of it in place.

    Returns:
        The problems the checker reports for the broken copy.
    """
    broken = copy.deepcopy(screen_map)
    change(broken)
    return check_map(broken)


def _screen(body: dict[str, Any], sid: str) -> dict[str, Any]:
    """Find a screen entry by id.

    Args:
        body: The map.
        sid: The screen id.

    Returns:
        The entry.
    """
    return next(s for s in body["screens"] if s["id"] == sid)


@pytest.mark.parametrize(
    ("label", "change", "expected"),
    [
        (
            "unknown route",
            lambda b: _screen(b, "tokens")["app"].update(route="/console/nope"),
            "not in e2e/routes.json",
        ),
        ("unknown persona", lambda b: _screen(b, "tokens")["app"].update(persona="nobody"), "not a fixture customer"),
        ("bad origin", lambda b: _screen(b, "tokens")["app"].update(origin="staging"), "origin must be"),
        ("marked without regions", lambda b: _screen(b, "overview").update(regions=[]), "needs regions"),
        (
            "region without an app selector",
            lambda b: _screen(b, "overview")["regions"][0].pop("app"),
            "no app selector",
        ),
        (
            "unmarked screen with regions",
            lambda b: _screen(b, "connect").update(regions=[{"name": "x", "design": "a", "app": "b"}]),
            "must not carry regions",
        ),
        (
            "step label not in the design",
            lambda b: _screen(b, "tokens")["design"]["steps"].append({"click": "No such label anywhere"}),
            "does not occur in the design file",
        ),
        (
            "step label not in the design, on a marked screen",
            lambda b: _screen(b, "overview")["design"].update(steps=[{"click": "No such label anywhere"}]),
            "does not occur in the design file",
        ),
        (
            "a step with two actions, on a marked screen",
            lambda b: _screen(b, "overview")["design"].update(steps=[{"click": "Tokens", "select": "Tokens"}]),
            "exactly one of click or select",
        ),
        (
            "steps that are not a list",
            lambda b: _screen(b, "overview")["design"].update(steps={"click": "Tokens"}),
            "steps must be a list",
        ),
        (
            "a route the console serves only for POST",
            lambda b: _screen(b, "overview")["app"].update(route="/console/connect"),
            "no GET entry",
        ),
        (
            "a query on an unknown path",
            lambda b: _screen(b, "overview")["app"].update(route="/console/nope?trip=login"),
            "not in e2e/routes.json",
        ),
        (
            "a route on another host",
            lambda b: _screen(b, "overview")["app"].update(route="//evil.example/console"),
            "must be a path on the portal",
        ),
        (
            "a route with a scheme",
            lambda b: _screen(b, "overview")["app"].update(route="http://evil.example/console"),
            "must be a path on the portal",
        ),
        ("too few screens", lambda b: b.update(screens=b["screens"][:5]), "fewer than"),
        (
            "no counterpart without a reason",
            lambda b: _screen(b, "payment_failed").update(no_counterpart=" "),
            "must say why",
        ),
        (
            "relative_to an unknown region",
            lambda b: _screen(b, "signin")["regions"][1].update(relative_to="ghost"),
            "relative_to must name",
        ),
        (
            "public screen with a persona",
            lambda b: _screen(b, "signin")["app"].update(persona="active"),
            "no login files",
        ),
        ("marked without fonts", lambda b: _screen(b, "overview").pop("fonts_required"), "needs fonts_required"),
        (
            "marked without a ready selector",
            lambda b: _screen(b, "overview")["design"].pop("ready"),
            "needs design.ready",
        ),
        ("marked without prepare", lambda b: _screen(b, "overview")["design"].pop("prepare"), "needs design.prepare"),
        (
            "a bad axis in layout_px",
            lambda b: _screen(b, "overview")["regions"][0].update(layout_px={"z": 1}),
            "layout_px entry",
        ),
        ("a marked screen with no counterpart", lambda b: _screen(b, "overview").update(app=None), "cannot be marked"),
        ("duplicate screen id", lambda b: _screen(b, "tokens").update(id="usage"), "unique snake_case"),
        ("unknown region key", lambda b: _screen(b, "overview")["regions"][0].update(colors=False), "unknown key"),
        (
            "a region name past the poster's 64 characters",
            lambda b: _screen(b, "overview")["regions"][0].update(name="r" * 65),
            "a region needs a snake_case name",
        ),
        (
            "a region name with a trailing newline",
            lambda b: _screen(b, "overview")["regions"][0].update(name="sidebar\n"),
            "a region needs a snake_case name",
        ),
        ("a screen id past 64 characters", lambda b: _screen(b, "tokens").update(id="s" * 65), "unique snake_case"),
        ("a zero default tolerance", lambda b: b["defaults"].update(layout_px=0), "must be above zero"),
        (
            "a zero region tolerance",
            lambda b: _screen(b, "overview")["regions"][0].update(delta_e=0),
            "must be above zero",
        ),
        (
            "a zero axis tolerance",
            lambda b: _screen(b, "overview")["regions"][0].update(layout_px={"h": 0}),
            "must be above zero",
        ),
        ("a marked screen without a title", lambda b: _screen(b, "overview").pop("title"), "needs a display title"),
        (
            "a title with markup",
            lambda b: _screen(b, "overview").update(title="<b>Overview</b>"),
            "needs a display title",
        ),
        ("a region without a label", lambda b: _screen(b, "overview")["regions"][0].pop("label"), "display label"),
        (
            "a label that is an internal id",
            lambda b: _screen(b, "overview")["regions"][0].update(label="meter_first"),
            "display label",
        ),
        (
            "a label past 40 characters",
            lambda b: _screen(b, "overview")["regions"][0].update(label="L" * 41),
            "display label",
        ),
        (
            "a label with a trailing newline",
            lambda b: _screen(b, "overview")["regions"][0].update(label="Top bar\n"),
            "display label",
        ),
        (
            "a container that is not a boolean",
            lambda b: _screen(b, "overview")["regions"][0].update(container="yes"),
            "container must be true or false",
        ),
        (
            "counts spelled true on a container",
            lambda b: _screen(b, "overview")["regions"][0].update(container=True, counts=True),
            "counts may only be false",
        ),
        (
            "counts as a number on a container",
            lambda b: _screen(b, "overview")["regions"][0].update(container=True, counts=0),
            "counts may only be false",
        ),
        (
            "counts off on a region that is not a container",
            lambda b: _screen(b, "overview")["regions"][0].update(counts=False),
            "counts may only be false",
        ),
        (
            "texts spelled true on a region",
            lambda b: _screen(b, "overview")["regions"][0].update(texts=True),
            "texts may only be false",
        ),
        (
            "texts as a number on a region",
            lambda b: _screen(b, "overview")["regions"][0].update(texts=0),
            "texts may only be false",
        ),
        (
            "texts as null on a region",
            lambda b: _screen(b, "overview")["regions"][0].update(texts=None),
            "texts may only be false",
        ),
        (
            "a blank nav_scope",
            lambda b: _screen(b, "signin")["design"].update(nav_scope="  "),
            "nav_scope must be a non-empty",
        ),
        (
            "a nav_scope that is not a string",
            lambda b: _screen(b, "signin")["design"].update(nav_scope=3),
            "nav_scope must be a non-empty",
        ),
        (
            "navigation spelled true",
            lambda b: _screen(b, "overview_quota").update(navigation=True),
            "navigation may only be false",
        ),
        (
            "navigation as a string",
            lambda b: _screen(b, "overview_quota").update(navigation="off"),
            "navigation may only be false",
        ),
        (
            "expected_clicks as an empty list",
            lambda b: _screen(b, "billing").update(expected_clicks=[]),
            "expected_clicks must be a non-empty list",
        ),
        (
            "an expected click with an extra key",
            lambda b: _screen(b, "billing")["expected_clicks"][0].update(pattern="*"),
            "exactly label, side and reason",
        ),
        (
            "an expected click with an unknown side",
            lambda b: _screen(b, "billing")["expected_clicks"][0].update(side="other"),
            "expected_clicks side must be one of",
        ),
        (
            "an expected click with a blank reason",
            lambda b: _screen(b, "billing")["expected_clicks"][0].update(reason="  "),
            "expected_clicks reason must be",
        ),
        (
            "an expected click with a reason past 200 characters",
            lambda b: _screen(b, "billing")["expected_clicks"][0].update(reason="r" * 201),
            "expected_clicks reason must be",
        ),
        (
            "an expected click whose label is not normalised",
            lambda b: _screen(b, "billing")["expected_clicks"][0].update(label="Delete Account"),
            "label must be 1 to 40 characters, normalised",
        ),
        (
            "an expected click listed twice",
            lambda b: _screen(b, "billing")["expected_clicks"].append(
                dict(_screen(b, "billing")["expected_clicks"][0])
            ),
            "expected_clicks label listed twice",
        ),
        (
            "an expected click that names nothing in the design",
            lambda b: _screen(b, "billing")["expected_clicks"].append(
                {"label": "no such button", "side": "design", "reason": "r"}
            ),
            "not a text of the design file",
        ),
        (
            "an expected click that names nothing in the portal",
            lambda b: _screen(b, "billing")["expected_clicks"].append(
                {"label": "no such button", "side": "page", "reason": "r"}
            ),
            "not a text of the portal",
        ),
        (
            "an expected click on a screen whose navigation is off",
            lambda b: _screen(b, "overview_quota").update(
                expected_clicks=[{"label": "delete account", "side": "page", "reason": "r"}]
            ),
            "only for a marked screen",
        ),
        (
            "relative_to naming the region itself",
            lambda b: _screen(b, "signin")["regions"][1].update(relative_to="header"),
            "relative_to must name another region",
        ),
    ],
)
def test_each_rule_fails_on_a_broken_copy(screen_map, label, change, expected):
    """Each rule fails on a broken copy."""
    problems = _mutated(screen_map, change)
    assert any(expected in p for p in problems), f"{label}: expected a problem containing {expected!r}, got {problems}"


# ---- KAN-298: the one widened tolerance, on Sign-in's GitHub button -------------------------------------------

LOGIN_TEMPLATE_PATH = ROOT / "services" / "portal" / "src" / "portal" / "templates" / "console" / "login.html"
DESIGN_LABEL = re.compile(r'has-text\("([^"]+)"\)')
PAGE_LABEL = re.compile(r'o\.button\("([^"]+)"')
MAX_BUTTON_WIDTH_TOLERANCE = 24


def signin_tolerance_problems(screen_map: dict[str, Any], login_html: str) -> list[str]:
    """Check the one numeric tolerance the Sign-in screen may carry.

    The map contract skips the KAN-227 screens, so nothing else polices a widened tolerance there. Sign-in
    may carry exactly one: the GitHub button's width, which covers the label difference ("Continue with
    GitHub" against the design's "Log in with GitHub") until the wording ticket (KAN-300) aligns them.

    Args:
        screen_map: The parsed screen map.
        login_html: The text of the portal's ``console/login.html``.

    Returns:
        The problems found, empty when Sign-in carries exactly that one tolerance and the labels still differ.
    """
    screen = next(s for s in screen_map["screens"] if s["id"] == "signin")
    numeric: dict[str, object] = {}
    for region in screen["regions"]:
        if "delta_e" in region:
            numeric[f"{region['name']}.delta_e"] = region["delta_e"]
        layout = region.get("layout_px")
        values = layout if isinstance(layout, dict) else {"all": layout}
        numeric.update({f"{region['name']}.{axis}": v for axis, v in values.items() if _is_number(v)})
    problems = []
    # Only extras are a problem here: removing the width tolerance is the intended end state (the label rule below).
    extra = set(numeric) - {"github_button.w"}
    if extra:
        problems.append(f"Sign-in may carry only the GitHub button's width tolerance, it also carries {sorted(extra)}")
    # The number is pinned so the exception cannot grow unnoticed (measured +20.75 px, KAN-298).
    if numeric.get("github_button.w", 0) > MAX_BUTTON_WIDTH_TOLERANCE:
        problems.append(f"the GitHub button's width tolerance may not exceed {MAX_BUTTON_WIDTH_TOLERANCE} px")
    # The tolerance exists only because the labels differ; once they match it must go.
    button = next(r for r in screen["regions"] if r["name"] == "github_button")
    design_label = DESIGN_LABEL.search(button["design"])
    page_label = PAGE_LABEL.search(login_html)
    assert design_label and page_label, "cannot read the two button labels"
    if design_label.group(1) == page_label.group(1) and "github_button.w" in numeric:
        problems.append("the button labels now match, so the width tolerance must be removed")
    return problems


def test_signin_carries_only_the_github_buttons_width_tolerance(screen_map):
    """The committed map has no tolerance on Sign-in: the labels match the design (KAN-298 added, KAN-300 removed)."""
    assert signin_tolerance_problems(screen_map, LOGIN_TEMPLATE_PATH.read_text(encoding="utf-8")) == []


def test_a_second_tolerance_on_signin_is_reported(screen_map):
    """A widened card height would hide a real difference with nothing else to catch it."""
    broken = copy.deepcopy(screen_map)
    card = next(r for r in _screen(broken, "signin")["regions"] if r["name"] == "card")
    card["layout_px"] = {"h": 12}
    problems = signin_tolerance_problems(broken, LOGIN_TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert any("card.h" in p for p in problems), problems


def test_a_wider_button_tolerance_is_reported(screen_map):
    """The exception is pinned at its measured size plus headroom, so raising it is a visible edit."""
    broken = copy.deepcopy(screen_map)
    button = next(r for r in _screen(broken, "signin")["regions"] if r["name"] == "github_button")
    button["layout_px"] = {"w": MAX_BUTTON_WIDTH_TOLERANCE + 1}
    problems = signin_tolerance_problems(broken, LOGIN_TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert any("may not exceed" in p for p in problems), problems


def test_the_width_tolerance_must_go_once_the_labels_match(screen_map):
    """Planting the tolerance back next to the matching labels makes it a problem (KAN-300 removed it)."""
    broken = copy.deepcopy(screen_map)
    button = next(r for r in _screen(broken, "signin")["regions"] if r["name"] == "github_button")
    button["layout_px"] = {"w": 24}
    problems = signin_tolerance_problems(broken, LOGIN_TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert any("labels now match" in p for p in problems), problems


# KAN-334: the Tokens screen's list sits 205 px higher on the page than in the design. The first reading (a misplaced
# create form) was wrong: the design's 143 px block above its list is the one-time "New token - shown once" panel. The
# table row and the decision bullet must keep saying so, with the numbers, so nobody "fixes" the form's position later.
TOKEN_LIST_ROW_PREFIX = "| Tokens | Token list |"
TOKEN_LIST_ROW_WORDS = ("New token", "shown once", "intro sentence", "160.4", "143", "28")
TOKEN_LIST_OLD_WORDING = "lays this block out differently"
TOKENS_BULLET_START = "- **The Tokens page's last differences from the design (KAN-334"
TOKENS_BULLET_PHRASES = (
    "160.38 + 143 + 28 = 331.38",
    "stays below the list",
    "Revoke all my tokens",
    "page-only",
    "Reveal",
    "Copy",
    "never stored",
    ".requirements/20261118T095000Z_tokens_design_differences/REQUIREMENTS.md",
    "steps/kan334_tokens_table_reason.md",
    "steps/kan334_tokens_design_decisions.md",
)


def token_list_row_problems(text: str) -> list[str]:
    """Check that the Token list row of the tolerance table names the real cause of the gap.

    Args:
        text: The whole design document.

    Returns:
        One message per missing word or leftover old wording; empty when the row explains the gap with its numbers.
    """
    rows = [line for line in text.splitlines() if line.startswith(TOKEN_LIST_ROW_PREFIX)]
    if len(rows) != 1:
        return [f"expected exactly one {TOKEN_LIST_ROW_PREFIX!r} row, found {len(rows)}"]
    problems = [f"the Token list row does not say {word!r}" for word in TOKEN_LIST_ROW_WORDS if word not in rows[0]]
    if TOKEN_LIST_OLD_WORDING in rows[0]:
        problems.append(f"the Token list row still says {TOKEN_LIST_OLD_WORDING!r} without a cause")
    return problems


def tokens_bullet(text: str) -> str | None:
    """Cut the KAN-334 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(TOKENS_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def tokens_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-334 bullet records the three decisions, the arithmetic and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase or unresolved link; empty when the bullet is complete.
    """
    bullet = tokens_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {TOKENS_BULLET_START!r}"]
    problems = [f"the KAN-334 bullet does not say {word!r}" for word in TOKENS_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan334_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-334 bullet links to steps/{name}, which does not exist")
    return problems


def test_the_token_list_row_says_why_the_list_sits_where_it_does():
    """The Token list row names the design's one-time panel and intro sentence and the measured numbers (KAN-334)."""
    assert token_list_row_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_the_design_section_records_the_tokens_decisions():
    """The KAN-334 bullet records the three owner decisions, the sum 160.38 + 143 + 28 and its links (KAN-334)."""
    assert tokens_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("label", "change", "expected"),
    [
        ("a dropped number", lambda s: s.replace("160.4", "160"), "160.4"),
        ("a dropped cause", lambda s: s.replace("shown once", "shown"), "shown once"),
        ("a dropped panel name", lambda s: s.replace("New token", "Panel"), "New token"),
        ("a dropped intro sentence", lambda s: s.replace("intro sentence", "intro"), "intro sentence"),
        ("a changed panel height", lambda s: s.replace("143", "144"), "143"),
        ("a changed margin", lambda s: s.replace("28", "29"), "28"),
        (
            "the old wording back",
            lambda s: s.replace("intro sentence", f"{TOKEN_LIST_OLD_WORDING}, intro sentence"),
            "still says",
        ),
    ],
)
def test_the_token_list_row_check_fails_on_a_broken_copy(label, change, expected):
    """Each way the Token list row can lose its explanation is reported (KAN-334)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(TOKEN_LIST_ROW_PREFIX))
    broken = text.replace(row, change(row))
    assert broken != text, label
    assert any(expected in problem for problem in token_list_row_problems(broken)), label


@pytest.mark.parametrize("phrase", TOKENS_BULLET_PHRASES)
def test_the_tokens_bullet_check_fails_when_a_phrase_is_removed(phrase):
    """Removing any recorded decision, number or link from the KAN-334 bullet is reported (KAN-334)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = tokens_bullet(text)
    assert bullet is not None
    broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
    assert any(phrase in problem for problem in tokens_bullet_problems(broken))


def test_the_tokens_bullet_check_fails_when_the_bullet_is_missing():
    """A document without the KAN-334 bullet is reported, not silently accepted (KAN-334)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in problem for problem in tokens_bullet_problems(text.replace("(KAN-334", "(KAN-0")))


# KAN-335: the MCP setup page. The tools column is the design's card of chips since this ticket, but the mapped region
# is the whole column and three page-only things stay in it, so its height check stays off. The two table rows and the
# decision bullet must keep saying how much is left and why (and that the design's configuration column has three
# cards too), so nobody "reduces it to a single snippet block" or switches the check on without reading the numbers.
MCP_CONFIG_ROW_PREFIX = "| MCP setup | Configuration card |"
MCP_CONFIG_ROW_WORDS = (
    "182.7 - 77.2 - 4 + 16 = 117.5",
    "two paragraphs",
    "Mint a token",
    "decision 2026-11-18",
    "773.3",
    "655.8",
)
MCP_TOOLS_ROW_PREFIX = "| MCP setup | Agent tools list |"
MCP_TOOLS_ROW_WORDS = (
    "605.3",
    "702.6",
    "97.3",
    "intro sentence",
    "What each tool does",
    "closing sentence",
    "31.5 + 41 + 25.8",
)
MCP_TOOLS_OLD_WORDING = "a list that much longer"
MCP_BULLET_START = "- **The MCP setup page's last differences from the design (KAN-335"
MCP_BULLET_PHRASES = (
    "three command cards",
    "What each tool does",
    "Paste as-is",
    "Owner decision 1",
    "Owner decision 2",
    "97.3",
    "fallback",
    ".requirements/20261118T103954Z_mcp_setup_design_differences/REQUIREMENTS.md",
    "steps/kan335_tools_chips_markup.md",
    "steps/kan335_tools_chips_css.md",
    "steps/kan335_tools_fold_out_spec.md",
    "steps/kan335_compare_map.md",
    "steps/kan335_design_decisions.md",
)
# The record of the unbuilt "Paste as-is" (KAN-300) that the bullet points to; it must still exist outside the bullet.
PASTE_AS_IS_RECORD = 'Not copied: the design\'s MCP "Paste as-is" (the page\'s token is shown once and'


def mcp_row_problems(text: str, prefix: str, words: tuple[str, ...], old_wording: str | None = None) -> list[str]:
    """Check one MCP row of the tolerance table for its measured words and numbers.

    Args:
        text: The whole design document.
        prefix: The start of the row, naming its screen and region.
        words: The words and numbers the row must contain.
        old_wording: A phrase the row must no longer contain, if any.

    Returns:
        One message per missing word or leftover old wording; empty when the row is complete.
    """
    rows = [line for line in text.splitlines() if line.startswith(prefix)]
    if len(rows) != 1:
        return [f"expected exactly one {prefix!r} row, found {len(rows)}"]
    problems = [f"the row {prefix!r} does not say {word!r}" for word in words if word not in rows[0]]
    if old_wording and old_wording in rows[0]:
        problems.append(f"the row {prefix!r} still says {old_wording!r}")
    return problems


def mcp_bullet(text: str) -> str | None:
    """Cut the KAN-335 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(MCP_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def mcp_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-335 bullet records the decisions, the numbers, the fallback and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase, unresolved link or lost pointer target; empty when the bullet is complete.
    """
    bullet = mcp_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {MCP_BULLET_START!r}"]
    problems = [f"the KAN-335 bullet does not say {word!r}" for word in MCP_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan335_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-335 bullet links to steps/{name}, which does not exist")
    # The bullet says the "Paste as-is" record lives elsewhere; that record must still be there.
    if PASTE_AS_IS_RECORD not in text.replace(bullet, ""):
        problems.append("the record of the unbuilt 'Paste as-is' (KAN-300) that the KAN-335 bullet points to is gone")
    return problems


def test_the_mcp_configuration_row_decomposes_its_height_gap():
    """The Configuration card row splits the 117.5 px into its parts, by owner decision (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, MCP_CONFIG_ROW_PREFIX, MCP_CONFIG_ROW_WORDS) == []


def test_the_mcp_tools_row_says_what_is_left_after_the_chips():
    """The Agent tools list row names the three page-only causes of the remaining 97.3 px (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, MCP_TOOLS_ROW_PREFIX, MCP_TOOLS_ROW_WORDS, MCP_TOOLS_OLD_WORDING) == []


def test_the_design_section_records_the_mcp_decisions():
    """The KAN-335 bullet records the decisions, the corrected reading, the fallback and its links (KAN-335)."""
    assert mcp_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_the_tools_height_check_stays_off_while_the_remainder_is_recorded(screen_map):
    """The fallback is real: the tools region's height is off in the map, as the row and the bullet say (KAN-335)."""
    region = next(r for r in _screen(screen_map, "mcp")["regions"] if r["name"] == "tools_card")
    assert region["layout_px"] == {"h": None}


@pytest.mark.parametrize("word", MCP_CONFIG_ROW_WORDS)
def test_the_mcp_configuration_row_check_fails_when_a_word_is_removed(word):
    """Removing any number or cause from the Configuration card row is reported (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(MCP_CONFIG_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in problem for problem in mcp_row_problems(broken, MCP_CONFIG_ROW_PREFIX, MCP_CONFIG_ROW_WORDS))


@pytest.mark.parametrize("word", MCP_TOOLS_ROW_WORDS)
def test_the_mcp_tools_row_check_fails_when_a_word_is_removed(word):
    """Removing any number or cause from the Agent tools list row is reported (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(MCP_TOOLS_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in problem for problem in mcp_row_problems(broken, MCP_TOOLS_ROW_PREFIX, MCP_TOOLS_ROW_WORDS))


def test_the_mcp_tools_row_check_fails_when_the_old_wording_comes_back():
    """Putting the old 'a list that much longer' reason back is reported (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(MCP_TOOLS_ROW_PREFIX))
    broken = text.replace(row, row + f" {MCP_TOOLS_OLD_WORDING}")
    problems = mcp_row_problems(broken, MCP_TOOLS_ROW_PREFIX, MCP_TOOLS_ROW_WORDS, MCP_TOOLS_OLD_WORDING)
    assert any("still says" in problem for problem in problems)


@pytest.mark.parametrize("phrase", MCP_BULLET_PHRASES)
def test_the_mcp_bullet_check_fails_when_a_phrase_is_removed(phrase):
    """Removing any recorded decision, number or link from the KAN-335 bullet is reported (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = mcp_bullet(text)
    assert bullet is not None
    broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
    assert any(phrase in problem for problem in mcp_bullet_problems(broken))


def test_the_mcp_bullet_check_fails_when_the_bullet_is_missing():
    """A document without the KAN-335 bullet is reported, not silently accepted (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in problem for problem in mcp_bullet_problems(text.replace("(KAN-335", "(KAN-0")))


def test_the_mcp_bullet_check_fails_when_the_paste_as_is_record_is_gone():
    """If the KAN-300 record the bullet points to is removed, the bullet's pointer is reported (KAN-335)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = text.replace(PASTE_AS_IS_RECORD, "Not copied: something else")
    assert any("is gone" in problem for problem in mcp_bullet_problems(broken))


# KAN-337: the Billing page. The owner kept the usage meters on Billing (2026-11-18), although the design has none
# there, so the Manage links' top edge and height checks stay off and the row and the decision bullet must keep
# saying why. The clicks check records BOTH Stripe lines: the design has two Stripe buttons, the page two links.
BILLING_ROW_PREFIX = "| Billing | Manage links |"
BILLING_ROW_WORDS = ("KAN-337", "decision 2026-11-18", "243.5", "162", "137", "380", "not widened")
BILLING_BULLET_START = "- **The Billing page's last differences from the design (KAN-337"
BILLING_BULLET_PHRASES = (
    "Owner decision: keep the usage meters",
    "no usage meters",
    "not the whole reason",
    "Agent's reasoning",
    "already built",
    "closing note",
    "manage in stripe",
    "open billing portal",
    "KAN-294",
    ".requirements/20261118T145700Z_billing_design_differences/REQUIREMENTS.md",
    "steps/kan337_clicks_entry.md",
    "steps/kan337_design_decisions.md",
)


def billing_bullet(text: str) -> str | None:
    """Cut the KAN-337 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(BILLING_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def billing_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-337 bullet records the decision, the corrections, the two Stripe lines and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase or unresolved step link; empty when the bullet is complete.
    """
    bullet = billing_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {BILLING_BULLET_START!r}"]
    problems = [f"the KAN-337 bullet does not say {word!r}" for word in BILLING_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan337_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-337 bullet links to steps/{name}, which does not exist")
    return problems


def test_the_billing_manage_links_row_records_the_kept_meters():
    """The Manage links row says the meters stay by owner decision and what that costs in px (KAN-337)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, BILLING_ROW_PREFIX, BILLING_ROW_WORDS) == []


def test_the_design_section_records_the_billing_decision():
    """The KAN-337 bullet records the decision, the corrections, the two Stripe lines and its links (KAN-337)."""
    assert billing_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_the_manage_links_position_checks_stay_off_while_the_meters_stay(screen_map):
    """The row says the checks are off and the tolerance is not widened; the map must agree (KAN-337)."""
    region = next(r for r in _screen(screen_map, "billing")["regions"] if r["name"] == "manage_list")
    assert region["layout_px"] == {"y": None, "h": None}


@pytest.mark.parametrize("word", BILLING_ROW_WORDS)
def test_the_billing_row_check_fails_when_a_word_is_removed(word):
    """Removing the decision, a number or the tolerance statement from the Manage links row is reported (KAN-337)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(BILLING_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in problem for problem in mcp_row_problems(broken, BILLING_ROW_PREFIX, BILLING_ROW_WORDS))


@pytest.mark.parametrize("phrase", BILLING_BULLET_PHRASES)
def test_the_billing_bullet_check_fails_when_a_phrase_is_removed(phrase):
    """Removing any recorded decision, correction or link from the KAN-337 bullet is reported (KAN-337)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = billing_bullet(text)
    assert bullet is not None
    broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
    assert any(phrase in problem for problem in billing_bullet_problems(broken))


def test_the_billing_bullet_check_fails_when_the_bullet_is_missing():
    """A document without the KAN-337 bullet is reported, not silently accepted (KAN-337)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in problem for problem in billing_bullet_problems(text.replace("(KAN-337", "(KAN-0")))


# KAN-338: the Change plan page. The owner kept the right column as the link only and the cards as they are, and asked
# for the 4 px that WebKit showed to be added to the page (2026-11-18). Nothing is switched on, nothing is widened, so
# the two rows must keep the measured reasons and the decision bullet must keep saying why. The map is unchanged.
PLAN_CARDS_ROW_PREFIX = "| Change plan | Plan cards |"
PLAN_CARDS_ROW_WORDS = (
    "KAN-338",
    "decision 2026-11-18",
    "305.4",
    "54.4",
    "21.4",
    "footer slot",
    "no extra rows",
    "158.4",
    "not widened",
)
PLAN_CARDS_OLD_WORDING = "card text differs"
PLAN_TABLE_ROW_PREFIX = "| Change plan | What changes table |"
PLAN_TABLE_ROW_WORDS = (
    "KAN-338",
    "decision 2026-11-18",
    "487.7",
    "513.8",
    "26.1",
    "50.4",
    "24.3",
    "one column per plan",
    "75.5",
    "11.5",
    "70.3",
    "16.7",
    "not widened",
)
PLAN_TABLE_OLD_WORDING = "the page prints its billing sentence above the table"
PLAN_BULLET_START = "- **The Change plan page's last differences from the design (KAN-338"
PLAN_BULLET_PHRASES = (
    "Decision 1: the right column stays the link",
    "plan *picker*",
    "checkout panel",
    "Reason given by the owner",
    "Decision 2: the plan cards stay",
    "no extra rows",
    "The Enterprise card differs on purpose",
    "footer slot",
    "54.4 px",
    "70.3",
    "Decision 3",
    "an inference and is marked so",
    "not WebKit wrapping",
    "console.dc.html",
    "o-plans-intro",
    "abs(delta) > tolerance",
    "If the report still shows more than 8 px",
    "fifteen screenshot baselines",
    "plans-active",
    "plans-quota",
    "e2e-baselines",
    ".requirements/20261118T221029Z_change_plan_design_differences/REQUIREMENTS.md",
    "steps/kan338_intro_gap.md",
    "steps/kan338_design_decisions.md",
)
KAN_300_PARAGRAPH_START = "**KAN-300 - the console speaks the design's words"
KAN_295_BULLET_START = "- **Change plan and Cancel plan use the two-column rule"


def plan_bullet(text: str) -> str | None:
    """Cut the KAN-338 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(PLAN_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def plan_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-338 bullet records the three decisions, the corrections, the fix and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase or unresolved step link, and one when the KAN-300 paragraph's open item (8)
        does not point to the bullet; empty when everything is there.
    """
    bullet = plan_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {PLAN_BULLET_START!r}"]
    problems = [f"the KAN-338 bullet does not say {word!r}" for word in PLAN_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan338_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-338 bullet links to steps/{name}, which does not exist")
    # The KAN-300 paragraph still says the right column "waits for the owner"; it must point at the answer.
    start = text.find(KAN_300_PARAGRAPH_START)
    paragraph = text[start : text.find("\n### ", start)] if start >= 0 else ""
    if "KAN-338" not in paragraph:
        problems.append("the KAN-300 paragraph's open item (8) does not point to the KAN-338 decisions")
    # KAN-295 calls the right column "copy ... until KAN-300 supplies it"; the owner's answer replaced that reading.
    start = text.find(KAN_295_BULLET_START)
    earlier = text[start : text.find("\n- **", start + 1)] if start >= 0 else ""
    if "KAN-338" not in earlier:
        problems.append("the KAN-295 bullet's right column sentence does not point to the KAN-338 decisions")
    return problems


def test_the_plan_cards_row_records_the_measured_height_gap_and_the_kept_cards():
    """The Plan cards row splits the 54.4 px into its parts and says the cards stay by owner decision (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, PLAN_CARDS_ROW_PREFIX, PLAN_CARDS_ROW_WORDS, PLAN_CARDS_OLD_WORDING) == []


def test_the_plan_table_row_records_why_the_table_sits_lower_and_is_taller():
    """The What changes table row splits the 26.1 px and names the table's shape as the cause of its height."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, PLAN_TABLE_ROW_PREFIX, PLAN_TABLE_ROW_WORDS, PLAN_TABLE_OLD_WORDING) == []


def test_the_design_section_records_the_change_plan_decisions():
    """The KAN-338 bullet records the decisions, the corrections, the fix, its limits and its links (KAN-338)."""
    assert plan_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_the_change_plan_checks_stay_as_the_rows_say(screen_map):
    """Nothing is switched on or widened by KAN-338: the three switch-offs of the rows are still in the map."""
    regions = {r["name"]: r for r in _screen(screen_map, "plan")["regions"]}
    assert regions["plan_cards"]["layout_px"] == {"h": None}
    assert regions["change_table"]["layout_px"] == {"y": None, "h": None}


@pytest.mark.parametrize("word", PLAN_CARDS_ROW_WORDS)
def test_the_plan_cards_row_check_fails_when_a_word_is_removed(word):
    """Removing the decision, a number or the cause from the Plan cards row is reported (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(PLAN_CARDS_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in p for p in mcp_row_problems(broken, PLAN_CARDS_ROW_PREFIX, PLAN_CARDS_ROW_WORDS))


@pytest.mark.parametrize("word", PLAN_TABLE_ROW_WORDS)
def test_the_plan_table_row_check_fails_when_a_word_is_removed(word):
    """Removing the decision, a number or the cause from the What changes table row is reported (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(PLAN_TABLE_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in p for p in mcp_row_problems(broken, PLAN_TABLE_ROW_PREFIX, PLAN_TABLE_ROW_WORDS))


@pytest.mark.parametrize(
    ("prefix", "words", "old"),
    [
        (PLAN_CARDS_ROW_PREFIX, PLAN_CARDS_ROW_WORDS, PLAN_CARDS_OLD_WORDING),
        (PLAN_TABLE_ROW_PREFIX, PLAN_TABLE_ROW_WORDS, PLAN_TABLE_OLD_WORDING),
    ],
)
def test_the_plan_rows_check_fails_when_the_old_wrong_reason_comes_back(prefix, words, old):
    """Putting the old reason (the page prints a sentence; the card text differs) back is reported (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(prefix))
    broken = text.replace(row, row + f" {old}")
    assert any("still says" in p for p in mcp_row_problems(broken, prefix, words, old))


@pytest.mark.parametrize("phrase", PLAN_BULLET_PHRASES)
def test_the_plan_bullet_check_fails_when_a_phrase_is_removed(phrase):
    """Removing any recorded decision, correction, limit or link from the KAN-338 bullet is reported (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = plan_bullet(text)
    assert bullet is not None
    broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
    assert any(phrase in p for p in plan_bullet_problems(broken))


def test_the_plan_bullet_check_fails_when_the_bullet_is_missing():
    """A document without the KAN-338 bullet is reported, not silently accepted (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in p for p in plan_bullet_problems(text.replace("(KAN-338", "(KAN-0")))


def test_the_plan_bullet_check_fails_when_the_kan_300_item_stops_pointing_to_it():
    """If the KAN-300 paragraph no longer points to the decisions, its 'waits for the owner' line is stale (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.find(KAN_300_PARAGRAPH_START)
    end = text.find("\n### ", start)
    broken = text[:start] + text[start:end].replace("KAN-338", "KAN-0") + text[end:]
    assert broken != text
    assert any("open item (8)" in p for p in plan_bullet_problems(broken))


def test_the_plan_bullet_check_fails_when_the_kan_295_sentence_stops_pointing_to_it():
    """If the KAN-295 bullet no longer points to the decisions, its 'copy until KAN-300' reading is stale (KAN-338)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.find(KAN_295_BULLET_START)
    end = text.find("\n- **", start + 1)
    broken = text[:start] + text[start:end].replace("KAN-338", "KAN-0") + text[end:]
    assert broken != text
    assert any("KAN-295 bullet" in p for p in plan_bullet_problems(broken))


# KAN-339: the Cancel plan page. The owner kept the page's single-sentence rows, kept the design's claims off the page
# and kept "How cancelling works" (2026-11-19). Nothing is switched on, nothing is widened, so the two rows must keep
# the measured reasons and the decision bullet must keep saying what each design claim is against the code. The map is
# unchanged.
CANCEL_LOSE_ROW_PREFIX = "| Cancel plan | What you lose list |"
CANCEL_LOSE_ROW_WORDS = (
    "KAN-339",
    "decision 2026-11-19",
    "175.84",
    "188.38",
    "12.54",
    "280.56",
    "150.56",
    "10.27",
    "single sentences",
    "not widened",
)
CANCEL_LOSE_OLD_WORDING = "the content differs, not the layout"
CANCEL_KEEP_ROW_PREFIX = "| Cancel plan | What you keep list |"
CANCEL_KEEP_ROW_WORDS = (
    "KAN-339",
    "decision 2026-11-19",
    "472.41",
    "334.38",
    "138.03",
    "226.61",
    "9.39",
    "three rows",
    "not widened",
)
CANCEL_KEEP_OLD_WORDING = "because the design's longer claims are not verified"
CANCEL_BULLET_START = "- **The Cancel plan page's last differences from the design (KAN-339"
CANCEL_BULLET_PHRASES = (
    "Decision 1: the Where to go chooser is already built",
    "Decision 2: the lose and keep rows stay single sentences",
    "Decision 3: no claim of the design appears on the page",
    "Decision 4: How cancelling works stays",
    "page-only",
    "Reason given by the owner",
    "has no Before you go",
    "within a minute",
    "60 seconds",
    "ENTITLEMENT_GATE_ENABLED",
    "_LOCKED_WHEN_SUSPENDED",
    "no sweep",
    "does not cascade",
    "ACTIVATE",
    "KAN-26",
    "no screenshot baseline moves",
    ".requirements/20261119T114358Z_cancel_plan_design_differences/REQUIREMENTS.md",
    "steps/kan339_design_decisions.md",
)
CANCEL_SECTION_START = "### 4.7.4 The cancel screen"


def cancel_bullet(text: str) -> str | None:
    """Cut the KAN-339 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(CANCEL_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def cancel_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-339 bullet records the decisions, the claims, the corrections and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase or unresolved step link, and one per earlier passage (the KAN-300 paragraph, the
        cancel screen section) that does not point to the bullet; empty when everything is there.
    """
    bullet = cancel_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {CANCEL_BULLET_START!r}"]
    problems = [f"the KAN-339 bullet does not say {word!r}" for word in CANCEL_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan339_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-339 bullet links to steps/{name}, which does not exist")
    # The KAN-300 paragraph says the two-part rows and the panel's removal "were not built; they wait for the owner".
    start = text.find(KAN_300_PARAGRAPH_START)
    paragraph = text[start : text.find("\n### ", start)] if start >= 0 else ""
    if "KAN-339" not in paragraph:
        problems.append("the KAN-300 paragraph's open item (8) does not point to the KAN-339 decisions")
    # KAN-295 still says the chooser and the two-part rows are "not built"; its sentences must point at the answer.
    start = text.find(KAN_295_BULLET_START)
    earlier = text[start : text.find("\n- **", start + 1)] if start >= 0 else ""
    if "KAN-339" not in earlier:
        problems.append("the KAN-295 bullet's Cancel plan 'not built' sentences do not point to the KAN-339 decisions")
    # The cancel screen section is where a reader of the page's copy looks first.
    start = text.find(CANCEL_SECTION_START)
    section = text[start : text.find("\n### ", start + 1)] if start >= 0 else ""
    if "KAN-339" not in section:
        problems.append("section 4.7.4 does not point to the KAN-339 decisions")
    return problems


def test_the_cancel_lose_row_records_the_measured_gap_and_the_kept_sentences():
    """The lose list row gives the measured numbers and says the sentences stay by owner decision (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, CANCEL_LOSE_ROW_PREFIX, CANCEL_LOSE_ROW_WORDS, CANCEL_LOSE_OLD_WORDING) == []


def test_the_cancel_keep_row_records_the_measured_gap_and_the_kept_sentences():
    """The keep list row gives the measured numbers and says the sentences stay by owner decision (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert mcp_row_problems(text, CANCEL_KEEP_ROW_PREFIX, CANCEL_KEEP_ROW_WORDS, CANCEL_KEEP_OLD_WORDING) == []


def test_the_design_section_records_the_cancel_plan_decisions():
    """The KAN-339 bullet records the decisions, the claim check, the corrections and its links (KAN-339)."""
    assert cancel_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


# KAN-331: the Usage and quota page. The owner chose the recorded options on 2026-11-19; the design document keeps the
# decisions, the corrections to the older statements and the measured result, and the older passages point at it.
USAGE_BULLET_START = "- **The Usage and quota page matches the design (KAN-331"
USAGE_BULLET_PHRASES = (
    "Decision 1: one commits card",
    "Decision 2: page-only content is folded into the design's blocks (owner)",
    "Decision 3: no forecast (owner)",
    "Decision 4: repository rows, amber from 90 percent (owner)",
    "size * 10 >= cap * 9",
    "near size cap",
    "Decision 5: one joined Plans panel",
    "Talk to us",
    "Decision 6",
    "o-usage-cols",
    "Decision 7",
    "the approved set is 19",
    "Measured result (Chromium, 2026-11-19",
    "263.42",
    "+5.14",
    "Reason given by the owner",
    ".requirements/20261119T163500Z_usage_page_design_match/REQUIREMENTS.md",
    "steps/kan331_usage_design_decisions.md",
    "steps/kan331_usage_clicks_and_specs.md",
)
# The older passages the bullet supersedes: each must name KAN-331 so a reader is not misled.
USAGE_POINTERS = (
    ("KAN-294 bullet", "- **Usage and quota, MCP setup and Billing use the design's two-column layout"),
    ("KAN-338 bullet", PLAN_BULLET_START),
)
USAGE_TOLERANCE_ROW_PREFIX = "| Usage and quota | Repository sizes |"


def usage_bullet(text: str) -> str | None:
    """Cut the KAN-331 decision bullet out of the design document.

    Args:
        text: The whole design document.

    Returns:
        The bullet from its first line to the line before the next top-level bullet, or ``None`` when it is absent.
    """
    start = text.find(USAGE_BULLET_START)
    if start < 0:
        return None
    end = text.find("\n- **", start + 1)
    return text[start:] if end < 0 else text[start:end]


def usage_bullet_problems(text: str) -> list[str]:
    """Check that the KAN-331 bullet records the decisions, the measured result and its links.

    Args:
        text: The whole design document.

    Returns:
        One message per missing phrase or unresolved step link, and one per older passage that does not name KAN-331;
        empty when everything is there.
    """
    bullet = usage_bullet(text)
    if bullet is None:
        return [f"SYSTEM_DESIGN.md has no bullet starting {USAGE_BULLET_START!r}"]
    problems = [f"the KAN-331 bullet does not say {word!r}" for word in USAGE_BULLET_PHRASES if word not in bullet]
    # A link that points nowhere would hide the steps from the next reader.
    for name in re.findall(r"\(\./steps/(kan331_[a-z_]+\.md)\)", bullet):
        if not (ROOT / ".system_design" / "steps" / name).is_file():
            problems.append(f"the KAN-331 bullet links to steps/{name}, which does not exist")
    # The older statements ("not built", "nothing is reworded") are true only up to this change.
    for label, start_text in USAGE_POINTERS:
        start = text.find(start_text)
        passage = text[start : text.find("\n- **", start + 1)] if start >= 0 else ""
        if "KAN-331" not in passage:
            problems.append(f"the {label} does not point to the KAN-331 decisions")
    row = next((line for line in text.splitlines() if line.startswith(USAGE_TOLERANCE_ROW_PREFIX)), "")
    if "KAN-331" not in row or "263.42" not in row:
        problems.append("the Usage 'Repository sizes' tolerance row does not record the KAN-331 result")
    return problems


def test_the_design_section_records_the_usage_page_decisions():
    """The KAN-331 bullet records the seven decisions, the measured result, the links and the pointers (KAN-331)."""
    assert usage_bullet_problems(SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")) == []


def test_the_usage_bullet_check_fails_when_a_phrase_is_removed():
    """Each recorded decision or number is shown to matter: removing one is reported (KAN-331)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = usage_bullet(text)
    assert bullet is not None
    for phrase in USAGE_BULLET_PHRASES:
        # Only the bullet's own copy is changed: a phrase such as "Talk to us" also occurs elsewhere in the document.
        broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
        assert broken != text, phrase
        assert any(phrase in problem for problem in usage_bullet_problems(broken)), phrase


def test_a_document_without_the_usage_bullet_is_reported():
    """A document with no KAN-331 bullet is reported, not silently accepted (KAN-331)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in problem for problem in usage_bullet_problems(text.replace("(KAN-331", "(KAN-0")))


def test_the_usage_checks_stay_as_the_row_says(screen_map):
    """KAN-331 widens nothing: the repository block's height stays off, the other Usage regions are compared fully."""
    regions = {r["name"]: r for r in _screen(screen_map, "usage")["regions"]}
    assert regions["repo_sizes"]["layout_px"] == {"h": None}
    assert "layout_px" not in regions["usage_card"] and "layout_px" not in regions["plans"]


def test_the_cancel_checks_stay_as_the_rows_say(screen_map):
    """Nothing is switched on or widened by KAN-339: the lose and keep lists keep their position checks off."""
    regions = {r["name"]: r for r in _screen(screen_map, "cancel")["regions"]}
    assert regions["lose_list"]["layout_px"] == {"y": None, "h": None}
    assert regions["keep_list"]["layout_px"] == {"y": None, "h": None}


@pytest.mark.parametrize("word", CANCEL_LOSE_ROW_WORDS)
def test_the_cancel_lose_row_check_fails_when_a_word_is_removed(word):
    """Removing the decision, a number or the cause from the lose list row is reported (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(CANCEL_LOSE_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in p for p in mcp_row_problems(broken, CANCEL_LOSE_ROW_PREFIX, CANCEL_LOSE_ROW_WORDS))


@pytest.mark.parametrize("word", CANCEL_KEEP_ROW_WORDS)
def test_the_cancel_keep_row_check_fails_when_a_word_is_removed(word):
    """Removing the decision, a number or the cause from the keep list row is reported (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(CANCEL_KEEP_ROW_PREFIX))
    broken = text.replace(row, row.replace(word, "REMOVED"))
    assert broken != text
    assert any(word in p for p in mcp_row_problems(broken, CANCEL_KEEP_ROW_PREFIX, CANCEL_KEEP_ROW_WORDS))


@pytest.mark.parametrize(
    ("prefix", "words", "old"),
    [
        (CANCEL_LOSE_ROW_PREFIX, CANCEL_LOSE_ROW_WORDS, CANCEL_LOSE_OLD_WORDING),
        (CANCEL_KEEP_ROW_PREFIX, CANCEL_KEEP_ROW_WORDS, CANCEL_KEEP_OLD_WORDING),
    ],
)
def test_the_cancel_rows_check_fails_when_the_old_reason_comes_back(prefix, words, old):
    """Putting the old, undecided reason back into a row is reported (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith(prefix))
    broken = text.replace(row, row + f" {old}")
    assert any("still says" in p for p in mcp_row_problems(broken, prefix, words, old))


@pytest.mark.parametrize("phrase", CANCEL_BULLET_PHRASES)
def test_the_cancel_bullet_check_fails_when_a_phrase_is_removed(phrase):
    """Removing any recorded decision, claim check, correction or link from the KAN-339 bullet is reported (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    bullet = cancel_bullet(text)
    assert bullet is not None
    broken = text.replace(bullet, bullet.replace(phrase, "REMOVED"))
    assert any(phrase in p for p in cancel_bullet_problems(broken))


def test_the_cancel_bullet_check_fails_when_the_bullet_is_missing():
    """A document without the KAN-339 bullet is reported, not silently accepted (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    assert any("no bullet" in p for p in cancel_bullet_problems(text.replace("(KAN-339", "(KAN-0")))


def test_the_cancel_bullet_check_fails_when_the_kan_300_item_stops_pointing_to_it():
    """If the KAN-300 paragraph no longer points to the decisions, its 'wait for the owner' line is stale (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.find(KAN_300_PARAGRAPH_START)
    end = text.find("\n### ", start)
    broken = text[:start] + text[start:end].replace("KAN-339", "KAN-0") + text[end:]
    assert broken != text
    assert any("open item (8)" in p for p in cancel_bullet_problems(broken))


def test_the_cancel_bullet_check_fails_when_the_kan_295_sentences_stop_pointing_to_it():
    """If the KAN-295 bullet no longer points to the decisions, its 'not built' lines are stale (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.find(KAN_295_BULLET_START)
    end = text.find("\n- **", start + 1)
    broken = text[:start] + text[start:end].replace("KAN-339", "KAN-0") + text[end:]
    assert broken != text
    assert any("KAN-295 bullet" in p for p in cancel_bullet_problems(broken))


def test_the_cancel_bullet_check_fails_when_the_step_link_points_nowhere():
    """A link to a step file that does not exist is reported, so the steps cannot be hidden by a typo (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    broken = text.replace("(./steps/kan339_design_decisions.md)", "(./steps/kan339_no_such_step.md)")
    assert broken != text
    assert any("does not exist" in p for p in cancel_bullet_problems(broken))


def test_the_cancel_bullet_check_fails_when_the_cancel_section_stops_pointing_to_it():
    """If section 4.7.4 no longer points to the decisions, its copy rules read as undecided (KAN-339)."""
    text = SYSTEM_DESIGN_PATH.read_text(encoding="utf-8")
    start = text.find(CANCEL_SECTION_START)
    end = text.find("\n### ", start + 1)
    broken = text[:start] + text[start:end].replace("KAN-339", "KAN-0") + text[end:]
    assert broken != text
    assert any("section 4.7.4" in p for p in cancel_bullet_problems(broken))
