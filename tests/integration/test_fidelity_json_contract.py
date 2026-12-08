"""The ``fidelity.json`` contract: field pins, key order and doc⇄code sync (R-D5, DC-17).

The judge's output is one versioned file. This suite pins its field
sets at every level and presence state against real runs, and keeps
``docs/fidelity-schema.md`` equal to the pins: a field removed,
renamed or listed on one side only fails while ``schema_version`` is
3, and the doc's current version must be the engine's constant.
Known limit, stated so the mechanism is not over-trusted: a reviewed
rename that updates these tables and the doc but skips the bump
passes every check here — the review flow guards that case.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_SAMPLES = _ENGINE / "samples"
_DOC = _ROOT / "docs" / "fidelity-schema.md"


def _load(name: str, path: Path) -> Any:
    """Load a module by path, as the judge loads its siblings.

    Args:
        name: The module name to register.
        path: The module's file.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_JUDGE = _load("judge_for_fidelity_contract", _ENGINE / "judge.py")
_ING = _load("ingest_for_fidelity_contract", _ENGINE / "ingest.py")
_BG = _load("bundle_generator_for_fidelity_contract", _ROOT / "tests" / "bundle_generator.py")

#: The contract's field tables: what the doc must list and the runs must write.
_TOP_LEVEL = (
    "schema_version",
    "as_of",
    "measure_dir_found",
    "projects",
    "projects_missing",
    "status_counts",
    "convergence",
    "staleness",
    "compared",
    "not_compared",
    "errors",
    "findings",
    "coverage",
    "tokens",
    "screens",
)
_CONVERGENCE_ENTRY = ("title", "state", "status")
_STALENESS_BASE = ("canvas", "refresh_manifest_path", "refresh_manifest", "line")
_STALENESS_UNUSABLE = ("problem",)
_STALENESS_RECORDED = ("export_date", "age_days", "design_refreshed", "changed", "added", "removed")
_STATUS_COUNTS = ("marked", "not_marked", "no_counterpart")
_COVERAGE = ("lowest", "highest")
_SCREEN_CORE = ("title", "verdict", "findings", "regions")
_SCREEN_BASE = _SCREEN_CORE + ("state",)
_SCREEN_REASON = ("reason",)
_SCREEN_RECORDS = ("blocks", "texts", "navigation")
_REGION = ("name", "label", "checked")
_BLOCKS = ("design", "app", "coverage", "unlisted", "truncated", "page_height")
_TEXTS = ("design", "app", "design_hidden", "app_hidden", "design_truncated", "app_truncated")
_NAVIGATION = ("items", "more", "design_truncated", "app_truncated")
_NAV_ITEM = ("label", "result", "design", "page")
_DESTINATION = ("to", "name", "route")
_TOKENS = (
    "freshness",
    "compared",
    "not_compared",
    "drift",
    "drift_left_out",
    "not_compared_left_out",
    "values_left_out",
    "elements_left_out",
)
_TOKEN_KINDS = ("colours", "font_families", "text_styles")
_TOKEN_NOT_COMPARED = ("title", "state", "kinds", "reason")
_TOKEN_DRIFT_BASE = ("kind", "count", "screens", "screens_left_out")
_TOKEN_STYLE = ("family", "size", "weight", "line_height")
_TOKEN_DRIFT_SCREEN = ("title", "state", "count", "example")
_FINDING_BASE = ("kind", "region", "label", "text")
_FINDING_FIELDS = {
    "layout": ("axis", "design", "app", "delta", "tolerance", "relative_to"),
    "missing": ("side",),
    "colour": ("property", "design", "app", "delta_e", "tolerance"),
    "colour_missing": ("property", "side", "design", "app"),
    "count": ("design", "app"),
}

#: The schema document's field sections and the pins each must equal.
_DOC_SECTIONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("Top level", frozenset(_TOP_LEVEL)),
    ("convergence[]", frozenset(_CONVERGENCE_ENTRY)),
    ("staleness[]", frozenset(_STALENESS_BASE) | frozenset(_STALENESS_UNUSABLE) | frozenset(_STALENESS_RECORDED)),
    ("status_counts", frozenset(_STATUS_COUNTS)),
    ("coverage", frozenset(_COVERAGE)),
    ("screens.<browser>", frozenset(_SCREEN_BASE) | frozenset(_SCREEN_REASON) | frozenset(_SCREEN_RECORDS)),
    ("findings", frozenset(_FINDING_BASE) | frozenset(f for fields in _FINDING_FIELDS.values() for f in fields)),
    ("regions[]", frozenset(_REGION)),
    ("blocks", frozenset(_BLOCKS)),
    ("texts", frozenset(_TEXTS)),
    ("navigation", frozenset(_NAVIGATION) | frozenset(_NAV_ITEM) | frozenset(_DESTINATION)),
    ("tokens", frozenset(_TOKENS)),
    ("tokens.compared", frozenset(_TOKEN_KINDS)),
    ("tokens.not_compared[]", frozenset(_TOKEN_NOT_COMPARED)),
    ("tokens.drift[]", frozenset(_TOKEN_DRIFT_BASE) | {"value"} | frozenset(_TOKEN_STYLE)),
    ("tokens.drift[].screens[]", frozenset(_TOKEN_DRIFT_SCREEN)),
)


def _doc_fields() -> dict[str, set[str]]:
    """Parse the schema document's field tables, section by section.

    A section is a ``## `` heading (backticks stripped, the text before
    an em-dash kept); its fields are the backticked first cells of its
    table rows.

    Returns:
        The section name to the field names it lists.
    """
    sections: dict[str, set[str]] = {}
    current: str | None = None
    for line in _DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current = line[3:].replace("`", "").split(" — ")[0].strip()
            sections.setdefault(current, set())
        elif current is not None:
            found = re.match(r"^\|\s*`([^`]+)`", line)
            if found:
                sections[current].add(found.group(1))
    return sections


def _measured(x: float = 10, y: float = 10, w: float = 100, h: float = 40, **extra: Any) -> dict[str, Any]:
    """Build one measured region.

    Args:
        x: The box's left edge.
        y: The box's top edge.
        w: The box's width.
        h: The box's height.
        **extra: Further keys the region carries (``bg``, ``border``, ``children``) or
            overrides (``box``), ``None`` included.

    Returns:
        The region as the measuring spec writes it: the box a dict of
        its four axes, as the spec measures it.
    """
    body: dict[str, Any] = {"box": {"x": x, "y": y, "w": w, "h": h}, "bg": "rgb(1, 2, 3)", "border": "rgb(4, 5, 6)"}
    body.update(extra)
    return body


def _map_screen(title: str, names: tuple[str, ...], *, state: str | None = None, marked: bool = True) -> dict[str, Any]:
    """Build one schema-2 map screen.

    Args:
        title: The screen's title.
        names: The names of the screen's regions.
        state: The screen's state, when it has one.
        marked: Whether the screen is marked for comparison.

    Returns:
        The map screen.
    """
    body: dict[str, Any] = {
        "title": title,
        "marked": marked,
        "regions": [{"name": name, "label": f"{name} label", "design": f".{name}", "app": f".{name}"} for name in names],
    }
    if state is not None:
        body["state"] = state
    return body


def _judge_measured_run(tmp_path: Path) -> Path:
    """Run the judge over a map and measurements producing every record state.

    The map marks ``Overview`` (measured, differing, every finding kind
    and all three optional records), ``Billing`` (measured, matching,
    no records), ``Loading`` in state ``busy`` (skipped by the spec),
    and ``Ghost`` (no measurement at all, an error); ``Tokens`` is
    unmarked. Three canvases: ``canvas-a`` with a recorded refresh
    manifest, ``canvas-b`` without one, ``canvas-c`` with an unusable
    one.

    Args:
        tmp_path: The test's folder.

    Returns:
        The output folder the judge wrote.
    """
    overview = _map_screen("Overview", ("sidebar", "card", "foot", "list"), marked=True)
    overview["route"] = "/console"
    overview["regions"][3]["container"] = True
    body = {
        "schema": _JUDGE.SCHEMA,
        "defaults": {"layout_px": 8, "delta_e": 3.0},
        "screens": [
            overview,
            _map_screen("Billing", ("sidebar",)),
            _map_screen("Loading", ("sidebar",), state="busy"),
            _map_screen("Ghost", ("sidebar",)),
            _map_screen("Tokens", ("sidebar",), marked=False),
        ],
    }
    list_region = {"box": {"x": 10, "y": 200, "w": 100, "h": 30}, "children": 5, "bg": "rgb(1, 2, 3)", "border": "rgb(4, 5, 6)"}
    overview_side = {
        "regions": {
            "sidebar": _measured(w=100),
            "card": _measured(y=60, h=50),
            "foot": {"box": {"x": 10, "y": 120, "w": 100, "h": 30}, "bg": None, "border": "rgb(4, 5, 6)"},
            "list": {**list_region, "children": 5},
        },
        "blocks": [{"x": 500, "y": 10, "w": 60, "h": 60}],
        "page_box": {"w": 1000, "h": 800},
        "truncated": 0,
        "texts": {"screen": [{"text": "plan", "region": "sidebar"}], "truncated": 0},
    }
    app_side = {
        "regions": {
            "sidebar": _measured(w=180, bg="rgb(250, 0, 0)"),
            "card": {"box": None, "bg": None, "border": None},
            "foot": {"box": {"x": 10, "y": 120, "w": 100, "h": 30}, "bg": "rgb(250, 0, 0)", "border": "rgb(4, 5, 6)"},
            "list": {**list_region, "children": 3},
        },
        "blocks": [{"x": 500, "y": 10, "w": 60, "h": 60}],
        "page_box": {"w": 1000, "h": 800},
        "truncated": 0,
        "texts": {"screen": [{"text": "usage", "region": "sidebar"}], "truncated": 0},
    }
    here = "a" * 16
    measurement = {
        "schema": _JUDGE.SCHEMA,
        "project": "chromium",
        "screens": [
            {
                "title": "Overview",
                "status": "measured",
                "design": overview_side,
                "app": app_side,
                "navigation": {
                    "design": {
                        "here": here,
                        "items": [
                            {"label": "home", "kind": "link", "landing": here},
                            {"label": "beta", "kind": "link", "landing": here},
                        ],
                        "truncated": 0,
                    },
                    "app": {
                        "items": [
                            {"label": "home", "kind": "link", "route": "/console", "external": None},
                            {"label": "beta", "kind": "link", "route": None, "external": "else.example.com"},
                            {"label": "gamma", "kind": "link", "route": "/logout", "external": None},
                        ],
                        "truncated": 0,
                    },
                },
            },
            {
                "title": "Billing",
                "status": "measured",
                "design": {"regions": {"sidebar": _measured()}},
                "app": {"regions": {"sidebar": _measured()}},
            },
            {"title": "Loading", "state": "busy", "status": "skipped", "reason": "no phone"},
        ],
    }
    (tmp_path / "measure").mkdir()
    (tmp_path / "measure" / "chromium.measure.json").write_text(json.dumps(measurement), encoding="utf-8")
    # Overview's source lists colours only; Billing's lists everything and its page drifts in every kind.
    style = {"family": "Zed Sans", "size": "14px", "weight": "400", "line_height": "20px"}
    token_records = [
        {
            "title": title,
            "status": "read",
            "source": {"colours": ["rgb(1, 2, 3)"], "families": families, "text_styles": styles, "over_limit": []},
            "colours": [{"property": "text", "value": "rgb(250, 0, 0)", "count": 1, "example": "p"}],
            "texts": [
                {**style, "family": "Other", "count": 1, "example": "p"},
                {**style, "size": "99px", "count": 1, "example": "h1"},
            ],
            "values_left_out": 0,
            "elements_left_out": 0,
        }
        for title, families, styles in (("Overview", [], []), ("Billing", ["Zed Sans"], [style]))
    ]
    (tmp_path / "measure" / "chromium.tokens.json").write_text(
        json.dumps({"schema": 1, "project": "chromium", "screens": token_records}), encoding="utf-8"
    )
    (tmp_path / "map.json").write_text(json.dumps(body), encoding="utf-8")
    canvases = []
    for name in ("canvas-a", "canvas-b", "canvas-c"):
        bundle = tmp_path / "export" / name / "canvas.html"
        bundle.parent.mkdir(parents=True, exist_ok=True)
        bundle.write_text(_BG.build_bundle(), encoding="utf-8")
        canvases.append((name, bundle, f"refresh-manifests/{name}.json", tmp_path / "refresh-manifests" / f"{name}.json"))
    manifest = canvases[0][3]
    manifest.parent.mkdir(parents=True, exist_ok=True)
    _ING.write_manifest(manifest, _ING.digest_of(_ING.ingest(_BG.build_bundle(), source="canvas-a")), "2026-11-25")
    # Canvas-c's record is junk: the unusable state's field set is pinned against this real record too.
    canvases[2][3].write_text("not json {", encoding="utf-8")
    out = tmp_path / "out"
    assert _JUDGE.run(
        tmp_path / "map.json",
        tmp_path / "measure",
        out,
        projects=("chromium",),
        canvases=canvases,
        today=date(2026, 11, 29),
    ) == 0
    return out


def test_the_sample_run_writes_the_contract_with_the_pinned_top_level(tmp_path: Path) -> None:
    """A run without measurements writes the one file: keys in order, the empty shapes (AC-F1.1, F1.2).

    Args:
        tmp_path: The test's folder.
    """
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
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    report = json.loads((tmp_path / "out" / "fidelity.json").read_text(encoding="utf-8"))
    assert list(report) == list(_TOP_LEVEL)
    assert report["schema_version"] == _JUDGE.FIDELITY_SCHEMA_VERSION == 3
    assert (report["measure_dir_found"], report["projects"], report["screens"]) == (False, [], {})
    assert report["coverage"] is None
    assert list(report["tokens"]) == list(_TOKENS)
    assert list(report["tokens"]["compared"]) == list(_TOKEN_KINDS)
    assert report["tokens"]["drift"] == []
    (record,) = report["staleness"]
    assert set(record) == set(_STALENESS_BASE)
    assert record["refresh_manifest"] == "missing"


def test_a_measured_run_writes_every_record_state(tmp_path: Path) -> None:
    """Field sets per level and presence state, from a real run (AC-F5.1, AC-F7.1).

    Args:
        tmp_path: The test's folder.
    """
    out = _judge_measured_run(tmp_path)
    report = json.loads((out / "fidelity.json").read_text(encoding="utf-8"))
    assert list(report) == list(_TOP_LEVEL)
    assert report["schema_version"] == 3
    assert list(report["status_counts"]) == list(_STATUS_COUNTS)
    assert list(report["coverage"]) == list(_COVERAGE)
    assert list(report["screens"]) == ["chromium"]

    # One status per map screen, in map order; the state-ed screen carries its state.
    assert [entry["title"] for entry in report["convergence"]] == ["Overview", "Billing", "Loading", "Ghost", "Tokens"]
    for entry in report["convergence"]:
        assert set(entry) <= set(_CONVERGENCE_ENTRY) and {"title", "status"} <= set(entry)
    loading = report["convergence"][2]
    assert loading["state"] == "busy"

    staleness_a, staleness_b, staleness_c = report["staleness"]
    assert set(staleness_a) == set(_STALENESS_BASE) | set(_STALENESS_RECORDED)
    assert (staleness_a["export_date"], staleness_a["age_days"]) == ("2026-11-25", 4)
    assert set(staleness_b) == set(_STALENESS_BASE)
    assert set(staleness_c) == set(_STALENESS_BASE) | set(_STALENESS_UNUSABLE)
    assert staleness_c["refresh_manifest"] == "unusable"

    results = {result["title"]: result for result in report["screens"]["chromium"]}

    # The differing screen carries every finding kind and all three records.
    overview = results["Overview"]
    assert set(overview) == set(_SCREEN_CORE) | set(_SCREEN_RECORDS)
    kinds = {finding["kind"] for finding in overview["findings"]}
    assert kinds == set(_FINDING_FIELDS)
    for finding in overview["findings"]:
        assert set(finding) <= set(_FINDING_BASE) | set(_FINDING_FIELDS[finding["kind"]])
        assert set(_FINDING_BASE) <= set(finding)
    layout = next(f for f in overview["findings"] if f["kind"] == "layout")
    assert {"axis", "design", "app", "delta", "tolerance"} <= set(layout)
    for region in overview["regions"]:
        assert list(region) == list(_REGION)
    for side in ("design", "app"):
        assert set(overview["blocks"][side]) == set(_BLOCKS) - {"design", "app"}
    assert list(overview["texts"]["design"][0]) == ["text", "region"]
    assert set(overview["texts"]) == set(_TEXTS)
    assert set(overview["navigation"]) == set(_NAVIGATION)
    for item in overview["navigation"]["items"]:
        assert set(item) == set(_NAV_ITEM)
        for destination in (item["design"], item["page"]):
            assert destination is None or set(destination) == set(_DESTINATION)

    # The match screen carries the bare shape; a skipped screen and an unmeasured one carry the reason.
    assert set(results["Billing"]) == set(_SCREEN_CORE)
    assert set(results["Loading"]) == set(_SCREEN_BASE) | set(_SCREEN_REASON)
    assert (results["Loading"]["verdict"], results["Loading"]["reason"]) == ("not_compared", "no phone")
    assert set(results["Ghost"]) == set(_SCREEN_CORE) | set(_SCREEN_REASON)
    assert results["Ghost"]["verdict"] == "error"

    tokens = report["tokens"]
    assert list(tokens) == list(_TOKENS)
    assert tokens["compared"] == {"colours": 2, "font_families": 1, "text_styles": 1}
    for record in tokens["not_compared"]:
        assert set(record) <= set(_TOKEN_NOT_COMPARED) and {"title", "kinds", "reason"} <= set(record)
    assert next(r for r in tokens["not_compared"] if r["title"] == "Loading")["state"] == "busy"
    assert {entry["kind"] for entry in tokens["drift"]} == {"text_colour", "font_family", "text_style"}
    for entry in tokens["drift"]:
        value = _TOKEN_STYLE if entry["kind"] == "text_style" else ("value",)
        assert list(entry) == ["kind", *value, "count", "screens", "screens_left_out"]
        for screen in entry["screens"]:
            assert list(screen) == ["title", "count", "example"]


@pytest.mark.parametrize(("section", "expected"), _DOC_SECTIONS, ids=[section for section, _expected in _DOC_SECTIONS])
def test_the_schema_document_lists_the_fields_of(section: str, expected: frozenset[str]) -> None:
    """The doc's field rows equal the pins, both directions (AC-F5.2, AC-F6.1).

    Args:
        section: The schema document section.
        expected: The field names the pins carry for it.
    """
    listed = _doc_fields()
    assert listed[section] == set(expected), f"{section}: doc {sorted(listed[section])} vs pins {sorted(expected)}"


def test_the_schema_document_has_no_field_section_the_pins_do_not_name() -> None:
    """A field section added to the doc without a pin entry fails here, not silently (AC-F5.2)."""
    assert set(_doc_fields()) - {"Version history"} == {section for section, _expected in _DOC_SECTIONS}


def test_the_schema_document_names_the_current_version() -> None:
    """The doc's current version is the engine's constant (AC-F5.3)."""
    stated = re.search(r"The current version is \*\*(\d+)\*\*", _DOC.read_text(encoding="utf-8"))
    assert stated, "the schema document must state its current version"
    assert int(stated.group(1)) == _JUDGE.FIDELITY_SCHEMA_VERSION


def test_the_version_history_records_the_lineage() -> None:
    """The history names the current version and the retired schema-2 output (AC-F5.3, F6)."""
    history = _DOC.read_text(encoding="utf-8").split("## Version history")[1]
    versions = {int(found) for found in re.findall(r"^\| (\d+) \|", history, flags=re.MULTILINE)}
    assert {2, _JUDGE.FIDELITY_SCHEMA_VERSION} <= versions
