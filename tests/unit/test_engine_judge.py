"""L1 unit suite: the engine's judge (R-C2, R-C3, DC-14; carried from KAN-227).

``engine/judge.py`` reads the measurements the measuring spec writes (boxes and effective
colours of named regions, for the design page and for the real page), the schema-2 screen map
and the config, and decides, per region, whether the real page differs from the design: layout
(box position and size beyond a tolerance) and colour (CIEDE2000 distance beyond a tolerance).
Findings are advisory, so it exits 0 for every verdict and 2 only when the pipeline itself is
broken: unusable input or a stale map. No browser and no network is involved.

The colour reference values are the published test pairs of Sharma, Wu and Dalal, "The
CIEDE2000 Color-Difference Formula: Implementation Notes, Supplementary Test Data, and
Mathematical Observations" (2005), so the implementation is checked against numbers it did not
produce.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

_ENGINE = Path(__file__).resolve().parents[2] / "engine"


def _load() -> ModuleType:
    """Load the judge module by file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("engine_judge_l1", _ENGINE / "judge.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dc = _load()


def _load_at(name: str, path: Path) -> ModuleType:
    """Load another repo module by file path.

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

# (Lab 1, Lab 2, published delta E 2000), from Sharma et al. 2005, Table 1.
SHARMA = [
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485), 2.8615),
    ((50.0, 2.8361, -74.0200), (50.0, 0.0, -82.7485), 3.4412),
    ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
    ((50.0, -1.0, 2.0), (50.0, 0.0, 0.0), 2.3669),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0009), 7.1792),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
    ((50.0, 2.5, 0.0), (61.0, -5.0, 29.0), 22.8977),
    ((50.0, 2.5, 0.0), (56.0, -27.0, -3.0), 31.9030),
    ((50.0, 2.5, 0.0), (58.0, 24.0, 15.0), 19.4535),
]


class TestDeltaE:
    """CIEDE2000 and the colour parsing in front of it."""

    @pytest.mark.parametrize(("lab1", "lab2", "expected"), SHARMA)
    def test_matches_the_published_reference_pairs(self, lab1, lab2, expected):
        """Matches the published reference pairs."""
        assert dc.delta_e_2000(lab1, lab2) == pytest.approx(expected, abs=5e-5)

    def test_equal_colours_are_zero_apart(self):
        """Equal colours are zero apart."""
        assert dc.colour_distance("rgb(18, 20, 23)", "rgb(18, 20, 23)") == 0.0

    def test_black_and_white_are_far_apart(self):
        """Black and white are far apart."""
        assert dc.colour_distance("rgb(0, 0, 0)", "rgb(255, 255, 255)") == pytest.approx(100.0, abs=0.01)

    def test_rgb_to_lab_known_points(self):
        # sRGB white is L 100 and black is L 0 under D65.
        """Rgb to lab known points."""
        white = dc.rgb_to_lab((255, 255, 255))
        black = dc.rgb_to_lab((0, 0, 0))
        assert white == pytest.approx((100.0, 0.0, 0.0), abs=0.01)
        assert black == pytest.approx((0.0, 0.0, 0.0), abs=0.01)

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("rgb(18, 20, 23)", (18, 20, 23)),
            ("rgb(18,20,23)", (18, 20, 23)),
            ("rgba(18, 20, 23, 1)", (18, 20, 23)),
            ("rgba(18, 20, 23, 0.5)", (18, 20, 23)),
            ("rgba(0, 0, 0, 0)", None),
            ("transparent", None),
            ("rgb(0 0 0 / 0)", None),
            ("rgb(1 2 3)", (1, 2, 3)),
        ],
    )
    def test_parse_css_colour(self, text, expected):
        """Parse css colour."""
        assert dc.parse_css_colour(text) == expected

    @pytest.mark.parametrize("text", ["", "red", "rgb(1,2)", "rgb(300, 0, 0)", "#fff", "rgb(a, b, c)", "rgb(١, 2, 3)"])
    def test_parse_css_colour_refuses_what_it_cannot_read(self, text):
        """Parse css colour refuses what it cannot read."""
        with pytest.raises(ValueError, match="colour"):
            dc.parse_css_colour(text)

    @given(
        st.tuples(st.integers(0, 255), st.integers(0, 255), st.integers(0, 255)),
        st.tuples(st.integers(0, 255), st.integers(0, 255), st.integers(0, 255)),
    )
    def test_distance_is_symmetric_and_never_negative(self, a, b):
        """Distance is symmetric and never negative."""
        ca, cb = f"rgb({a[0]}, {a[1]}, {a[2]})", f"rgb({b[0]}, {b[1]}, {b[2]})"
        assert dc.colour_distance(ca, cb) >= 0.0
        assert dc.colour_distance(ca, cb) == pytest.approx(dc.colour_distance(cb, ca), abs=1e-9)
        assert dc.colour_distance(ca, ca) == 0.0


def box(x=0, y=0, w=100, h=50):
    """Build a measured box.

    Args:
        x: Left edge in CSS pixels.
        y: Top edge in CSS pixels.
        w: Width in CSS pixels.
        h: Height in CSS pixels.

    Returns:
        The box as the measurement file stores it.
    """
    return {"x": x, "y": y, "w": w, "h": h}


def measured(box_=None, bg="rgb(18, 20, 23)", border=None):
    """Build one measured region.

    Args:
        box_: The box, or ``None`` for a region that was not found.
        bg: The effective background colour, or ``None``.
        border: The border colour, or ``None`` when there is no border.

    Returns:
        The region as the measurement file stores it.
    """
    return {"box": box_, "bg": bg, "border": border}


DEFAULTS = {"layout_px": 8, "delta_e": 3.0}


class TestCompareRegion:
    """The per-region decision."""

    def test_identical_regions_have_no_findings(self):
        """Identical regions have no findings."""
        spec = {"name": "sidebar"}
        assert dc.compare_region(spec, measured(box()), measured(box()), DEFAULTS) == []

    def test_a_difference_at_the_tolerance_is_allowed_and_one_over_is_not(self):
        """A difference at the tolerance is allowed and one over is not."""
        spec = {"name": "sidebar"}
        at = dc.compare_region(spec, measured(box(w=100)), measured(box(w=108)), DEFAULTS)
        over = dc.compare_region(spec, measured(box(w=100)), measured(box(w=109)), DEFAULTS)
        assert at == []
        assert [(f["kind"], f["axis"], f["design"], f["app"], f["delta"]) for f in over] == [
            ("layout", "w", 100, 109, 9)
        ]

    def test_each_axis_is_judged_on_its_own(self):
        """Each axis is judged on its own."""
        spec = {"name": "nav"}
        findings = dc.compare_region(spec, measured(box(0, 0, 100, 50)), measured(box(20, 30, 100, 90)), DEFAULTS)
        assert sorted(f["axis"] for f in findings) == ["h", "x", "y"]

    def test_a_negative_difference_counts_too(self):
        """A negative difference counts too."""
        spec = {"name": "nav"}
        findings = dc.compare_region(spec, measured(box(x=50)), measured(box(x=10)), DEFAULTS)
        assert [(f["axis"], f["delta"]) for f in findings] == [("x", -40)]

    def test_region_tolerance_overrides_the_default(self):
        """Region tolerance overrides the default."""
        spec = {"name": "table", "layout_px": 20}
        assert dc.compare_region(spec, measured(box(w=100)), measured(box(w=118)), DEFAULTS) == []

    def test_one_axis_can_have_its_own_tolerance_and_one_can_be_switched_off(self):
        """One axis can have its own tolerance and one can be switched off."""
        spec = {"name": "table", "layout_px": {"h": None, "w": 1}}
        findings = dc.compare_region(spec, measured(box(w=100, h=50)), measured(box(w=103, h=500)), DEFAULTS)
        assert [f["axis"] for f in findings] == ["w"]

    def test_a_colour_difference_above_the_tolerance_is_a_finding(self):
        """A colour difference above the tolerance is a finding."""
        spec = {"name": "card"}
        findings = dc.compare_region(
            spec, measured(box(), bg="rgb(18, 20, 23)"), measured(box(), bg="rgb(60, 20, 23)"), DEFAULTS
        )
        assert len(findings) == 1
        assert findings[0]["kind"] == "colour"
        assert findings[0]["property"] == "bg"
        assert findings[0]["delta_e"] > 3.0
        assert findings[0]["design"] == "rgb(18, 20, 23)"
        assert findings[0]["app"] == "rgb(60, 20, 23)"

    def test_a_colour_difference_within_the_tolerance_is_not(self):
        """A colour difference within the tolerance is not."""
        spec = {"name": "card"}
        findings = dc.compare_region(
            spec, measured(box(), bg="rgb(18, 20, 23)"), measured(box(), bg="rgb(19, 20, 23)"), DEFAULTS
        )
        assert findings == []

    def test_a_colour_exactly_at_its_tolerance_is_allowed(self):
        """A colour exactly at its tolerance is allowed."""
        grey_a, grey_b = "rgb(18, 20, 23)", "rgb(40, 20, 23)"
        exact = dc.colour_distance(grey_a, grey_b)
        spec = {"name": "card", "delta_e": exact}
        assert dc.compare_region(spec, measured(box(), bg=grey_a), measured(box(), bg=grey_b), DEFAULTS) == []

    def test_the_tolerance_is_checked_on_the_exact_distance_not_the_rounded_one(self):
        # Find a grey whose distance from black has a third decimal that rounding drops.
        """The tolerance is checked on the exact distance not the rounded one."""
        for level in range(1, 256):
            grey = f"rgb({level}, {level}, {level})"
            exact = dc.colour_distance("rgb(0, 0, 0)", grey)
            if exact - round(exact, 2) > 1e-4:
                break
        else:  # pragma: no cover - the loop always finds one
            pytest.fail("no grey with a droppable third decimal")
        spec = {"name": "card", "delta_e": round(exact, 2)}
        found = dc.compare_region(spec, measured(box(), bg="rgb(0, 0, 0)"), measured(box(), bg=grey), DEFAULTS)
        assert [f["kind"] for f in found] == ["colour"]

    def test_an_axis_a_per_axis_table_does_not_name_uses_the_default_tolerance(self):
        """An axis a per axis table does not name uses the default tolerance."""
        spec = {"name": "table", "layout_px": {"w": 1}}
        found = dc.compare_region(spec, measured(box(x=0)), measured(box(x=20)), DEFAULTS)
        assert [f["axis"] for f in found] == ["x"]

    def test_colours_false_skips_the_colour_check_but_keeps_layout(self):
        """Colours false skips the colour check but keeps layout."""
        spec = {"name": "wrap", "colours": False}
        design = measured(box(w=100), bg="rgb(0, 0, 0)", border="rgb(1, 1, 1)")
        app = measured(box(w=200), bg="rgb(200, 200, 200)", border=None)
        found = dc.compare_region(spec, design, app, DEFAULTS)
        assert [(f["kind"], f["axis"]) for f in found] == [("layout", "w")]

    def test_colours_true_or_absent_keeps_the_colour_check(self):
        """Colours true or absent keeps the colour check."""
        design, app = measured(box(), bg="rgb(0, 0, 0)"), measured(box(), bg="rgb(200, 200, 200)")
        for spec in ({"name": "a"}, {"name": "a", "colours": True}):
            assert [f["kind"] for f in dc.compare_region(spec, design, app, DEFAULTS)] == ["colour"]

    def test_region_delta_e_overrides_the_default(self):
        """Region delta e overrides the default."""
        spec = {"name": "card", "delta_e": 60.0}
        findings = dc.compare_region(
            spec, measured(box(), bg="rgb(0, 0, 0)"), measured(box(), bg="rgb(120, 120, 120)"), DEFAULTS
        )
        assert findings == []

    def test_border_is_compared_when_both_sides_have_one(self):
        """Border is compared when both sides have one."""
        spec = {"name": "card"}
        findings = dc.compare_region(
            spec, measured(box(), border="rgb(35, 39, 43)"), measured(box(), border="rgb(200, 145, 82)"), DEFAULTS
        )
        assert [(f["kind"], f["property"]) for f in findings] == [("colour", "border")]

    def test_a_border_on_one_side_only_is_a_finding(self):
        """A border on one side only is a finding."""
        spec = {"name": "card"}
        findings = dc.compare_region(
            spec, measured(box(), border="rgb(35, 39, 43)"), measured(box(), border=None), DEFAULTS
        )
        assert [(f["kind"], f["property"], f["side"]) for f in findings] == [("colour_missing", "border", "app")]

    def test_a_transparent_border_counts_as_no_border(self):
        """A transparent border counts as no border."""
        spec = {"name": "card"}
        findings = dc.compare_region(
            spec, measured(box(), border="rgba(0, 0, 0, 0)"), measured(box(), border=None), DEFAULTS
        )
        assert findings == []

    def test_a_background_on_one_side_only_is_a_finding(self):
        """A background on one side only is a finding."""
        spec = {"name": "card"}
        findings = dc.compare_region(spec, measured(box(), bg=None), measured(box(), bg="rgb(1, 2, 3)"), DEFAULTS)
        assert [(f["kind"], f["property"], f["side"]) for f in findings] == [("colour_missing", "bg", "design")]

    def test_a_region_missing_on_the_app_side_is_one_finding_and_no_other(self):
        """A region missing on the app side is one finding and no other."""
        spec = {"name": "cta"}
        findings = dc.compare_region(spec, measured(box()), measured(None, bg=None), DEFAULTS)
        assert [(f["kind"], f["side"]) for f in findings] == [("missing", "app")]

    def test_a_region_missing_on_the_design_side(self):
        """A region missing on the design side."""
        spec = {"name": "cta"}
        findings = dc.compare_region(spec, measured(None, bg=None), measured(box()), DEFAULTS)
        assert [(f["kind"], f["side"]) for f in findings] == [("missing", "design")]

    def test_a_region_missing_on_both_sides_says_so(self):
        """A region missing on both sides says so."""
        spec = {"name": "cta"}
        findings = dc.compare_region(spec, measured(None, bg=None), measured(None, bg=None), DEFAULTS)
        assert [(f["kind"], f["side"]) for f in findings] == [("missing", "both")]

    def test_relative_to_takes_x_and_y_from_the_anchor_on_each_side(self):
        # The card sits at 299 inside the design's mock window and at 342 on the real page; the heading's
        # distance from the card is the same on both sides, so there is no finding.
        """Relative to takes x and y from the anchor on each side."""
        spec = {"name": "heading", "relative_to": "card"}
        design = measured(box(x=299 + 30, y=400 + 24, w=200, h=30))
        app = measured(box(x=342 + 30, y=300 + 24, w=200, h=30))
        found = dc.compare_region(
            spec, design, app, DEFAULTS, design_anchor=box(x=299, y=400), app_anchor=box(x=342, y=300)
        )
        assert found == []

    def test_relative_to_still_reports_a_real_offset_inside_the_anchor(self):
        """Relative to still reports a real offset inside the anchor."""
        spec = {"name": "heading", "relative_to": "card"}
        design = measured(box(x=299 + 30, y=400 + 24, w=200, h=30))
        app = measured(box(x=342 + 60, y=300 + 24, w=200, h=30))
        found = dc.compare_region(
            spec, design, app, DEFAULTS, design_anchor=box(x=299, y=400), app_anchor=box(x=342, y=300)
        )
        assert [(f["axis"], f["design"], f["app"]) for f in found] == [("x", 30, 60)]

    def test_relative_to_does_not_change_width_and_height(self):
        """Relative to does not change width and height."""
        spec = {"name": "heading", "relative_to": "card"}
        found = dc.compare_region(
            spec,
            measured(box(10, 10, 200, 30)),
            measured(box(10, 10, 300, 30)),
            DEFAULTS,
            design_anchor=box(0, 0),
            app_anchor=box(0, 0),
        )
        assert [f["axis"] for f in found] == ["w"]

    def test_relative_to_with_a_missing_anchor_skips_x_and_y_but_keeps_size(self):
        """Relative to with a missing anchor skips x and y but keeps size."""
        spec = {"name": "heading", "relative_to": "card"}
        found = dc.compare_region(
            spec,
            measured(box(500, 500, 200, 30)),
            measured(box(0, 0, 300, 30)),
            DEFAULTS,
            design_anchor=box(0, 0),
            app_anchor=None,
        )
        assert [f["axis"] for f in found] == ["w"]

    def test_every_finding_names_its_region_and_has_text(self):
        """Every finding names its region and has text."""
        spec = {"name": "sidebar"}
        findings = dc.compare_region(spec, measured(box(w=100)), measured(box(w=200), bg="rgb(200, 0, 0)"), DEFAULTS)
        assert findings
        assert all(f["region"] == "sidebar" and f["text"] for f in findings)


class TestDisplayNames:
    """KAN-278: findings and screens carry the words a person reads, never only internal ids."""

    def test_every_finding_carries_the_regions_display_label(self):
        """Every finding carries the region's display label."""
        spec = {"name": "meter_first", "label": "Usage card"}
        design = measured(box(w=100), border=None)
        app = measured(box(w=200), bg="rgb(200, 0, 0)", border="rgb(1, 2, 3)")
        findings = dc.compare_region(spec, design, app, DEFAULTS)
        kinds = {f["kind"] for f in findings}
        assert {"layout", "colour", "colour_missing"} <= kinds
        assert all(f["label"] == "Usage card" for f in findings)

    def test_a_missing_region_finding_carries_the_label_too(self):
        """A missing-region finding carries the label too."""
        spec = {"name": "meter_first", "label": "Usage card"}
        (finding,) = dc.compare_region(spec, measured(box()), measured(None), DEFAULTS)
        assert finding["kind"] == "missing" and finding["label"] == "Usage card"

    def test_a_region_without_a_label_falls_back_to_its_name_in_words(self):
        """A region without a label falls back to its name written as words."""
        findings = dc.compare_region({"name": "meter_first"}, measured(box(w=100)), measured(box(w=200)), DEFAULTS)
        assert findings and all(f["label"] == "meter first" for f in findings)

    def test_a_result_carries_the_screen_title_and_every_region_with_its_label(self):
        """A result carries the screen title and every region with its label."""
        both = {"sidebar": measured(box()), "nav": measured(box())}
        out = dc.judge_screen(marked_screen(regions=("sidebar", "nav")), measured_screen(regions=both), DEFAULTS)
        assert out["title"] == "Overview"
        assert [(r["name"], r["label"]) for r in out["regions"]] == [
            ("sidebar", "sidebar label"),
            ("nav", "nav label"),
        ]

    def test_a_skipped_screen_keeps_its_title_and_regions(self):
        """A skipped screen keeps its title and regions."""
        out = dc.judge_screen(marked_screen(), measured_screen(status="skipped", reason="no phone layout"), DEFAULTS)
        assert out["verdict"] == "not_compared"
        assert out["title"] == "Overview" and [r["name"] for r in out["regions"]] == ["sidebar"]

    def test_an_error_screen_keeps_its_title_and_regions(self):
        """An error screen keeps its title and regions."""
        out = dc.judge_screen(marked_screen(), None, DEFAULTS)
        assert out["verdict"] == "error"
        assert out["title"] == "Overview" and [r["name"] for r in out["regions"]] == ["sidebar"]

    def test_a_region_lists_what_is_checked_on_it(self):
        """A region lists what is checked on it, from the map's switches."""
        screen = marked_screen(regions=("table", "plain"))
        screen["regions"][0].update(layout_px={"y": None, "h": None}, colours=False)
        both = {"table": measured(box()), "plain": measured(box())}
        out = dc.judge_screen(screen, measured_screen(regions=both), DEFAULTS)
        checked = {r["name"]: r["checked"] for r in out["regions"]}
        assert checked["table"] == ["left edge", "width"]
        assert checked["plain"] == ["left edge", "top edge", "width", "height", "colour"]

    def test_a_relative_position_finding_names_its_anchor_and_a_size_finding_does_not(self):
        """A relative x or y finding carries the anchor's plain name; a width finding does not."""
        spec = {"name": "header", "relative_to": "card"}
        anchor_d, anchor_a = {"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 0, "y": 0, "w": 10, "h": 10}
        findings = dc.compare_region(
            spec,
            measured(box(x=20, y=20, w=100)),
            measured(box(x=60, y=60, w=200)),
            DEFAULTS,
            design_anchor=anchor_d,
            app_anchor=anchor_a,
        )
        by_axis = {f["axis"]: f for f in findings if f["kind"] == "layout"}
        assert by_axis["x"]["relative_to"] == "card" and by_axis["y"]["relative_to"] == "card"
        assert "relative_to" not in by_axis["w"]

    def test_a_non_relative_finding_has_no_relative_to(self):
        """A non-relative finding has no relative_to."""
        findings = dc.compare_region({"name": "card"}, measured(box(x=0)), measured(box(x=50)), DEFAULTS)
        assert findings and all("relative_to" not in f for f in findings)

    @pytest.mark.parametrize("bad", [0, -1, 0.0])
    @pytest.mark.parametrize("key", ["layout_px", "delta_e"])
    def test_a_map_with_a_non_positive_default_tolerance_is_refused(self, tmp_path, bad, key):
        """A map with a non-positive default tolerance is refused."""
        body = screen_map(marked_screen(), defaults={**DEFAULTS, key: bad})
        write(tmp_path / "map.json", body)
        with pytest.raises(dc.InputError):
            dc.load_map(tmp_path / "map.json")

    @pytest.mark.parametrize(
        ("region_change", "what"),
        [
            ({"delta_e": 0}, "delta_e zero"),
            ({"delta_e": -1}, "delta_e negative"),
            ({"layout_px": 0}, "scalar layout zero"),
            ({"layout_px": -4}, "scalar layout negative"),
            ({"layout_px": {"h": 0}}, "axis table zero"),
            ({"layout_px": {"w": -1, "h": None}}, "axis table negative"),
            ({"delta_e": float("nan")}, "delta_e not a number"),
        ],
    )
    def test_a_region_with_a_non_positive_tolerance_is_refused(self, tmp_path, region_change, what):
        """A region with a non-positive tolerance is refused."""
        screen = marked_screen()
        screen["regions"][0].update(region_change)
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        with pytest.raises(dc.InputError):
            dc.load_map(tmp_path / "map.json")

    def test_a_switched_off_axis_is_not_a_tolerance_of_zero(self, tmp_path):
        """A null axis (switched off) is accepted."""
        screen = marked_screen()
        screen["regions"][0]["layout_px"] = {"y": None, "h": None}
        write(tmp_path / "map.json", screen_map(screen))
        assert dc.load_map(tmp_path / "map.json")["screens"]

    def test_a_map_with_a_region_that_is_not_an_object_is_an_input_error(self, tmp_path):
        """A region that is not an object is an input error, not a crash."""
        screen = marked_screen()
        screen["regions"] = ["sidebar"]
        write(tmp_path / "map.json", screen_map(screen))
        with pytest.raises(dc.InputError):
            dc.load_map(tmp_path / "map.json")

    def test_the_written_report_holds_titles_and_labels(self, run):
        """The written report holds titles and labels."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert result["title"] == "Overview" and result["regions"][0]["label"] == "sidebar label"


# The title a fixture screen gets for a short id; any other id is its own title.
TITLES = {
    "overview": "Overview",
    "tokens": "Tokens",
    "billing": "Billing",
    "usage": "Usage",
    "overview_quota": "Overview with quota reached",
}
# The browser names the run fixture configures.
PROJECTS = ("chromium-desktop", "firefox-desktop", "webkit-desktop", "iphone", "pixel")


def title_of(sid):
    """Give a fixture id its screen title.

    Args:
        sid: The short id a test uses.

    Returns:
        The title the map entry and the measurement carry.
    """
    return TITLES.get(sid, sid)


def by_address(*measured_screens):
    """Key measured screens the way a run does.

    Args:
        *measured_screens: The measured screens.

    Returns:
        The screens by their address.
    """
    return {dc.screen_address(screen): screen for screen in measured_screens}


def screen_map(*screens, defaults=None):
    """Build a minimal screen map.

    Args:
        *screens: The screen entries.
        defaults: The tolerances; the usual ones when omitted.

    Returns:
        The schema-2 map.
    """
    return {"schema": 2, "defaults": defaults or DEFAULTS, "screens": list(screens)}


def marked_screen(sid="overview", regions=("sidebar",)):
    """Build a marked screen entry.

    Args:
        sid: The screen id.
        regions: Region names.

    Returns:
        The entry.
    """
    return {
        "title": title_of(sid),
        "marked": True,
        "route": "/console",
        "origin": "seeded",
        "persona": "active",
        "regions": [{"name": name, "label": f"{name} label", "design": "d", "app": "a"} for name in regions],
    }


def measurement(project="chromium-desktop", *screens):
    """Build a measurement file body.

    Args:
        project: The browser project's name.
        *screens: The measured screens.

    Returns:
        The measurement as the spec writes it.
    """
    return {"schema": 2, "project": project, "screens": list(screens)}


def measured_screen(
    sid="overview", regions=None, status="measured", blocks=None, page_box=None, truncated=None, **extra
):
    """Build one measured screen.

    Args:
        sid: The screen id.
        regions: Region name to measured region, used for both sides.
        status: ``measured`` or ``skipped``.
        blocks: The large visible blocks, written to both sides when given.
        page_box: The document scroll box, written to both sides when given.
        truncated: How many blocks the cap dropped, written to both sides when given.
        **extra: Further fields, for example ``reason``.

    Returns:
        The screen as the spec writes it.
    """
    regions = {"sidebar": measured(box())} if regions is None else regions
    body: dict[str, Any] = {"title": title_of(sid), "status": status, **extra}
    if status == "measured":
        body["design"] = {"regions": regions}
        body["app"] = {"regions": regions}
        for side in (body["design"], body["app"]):
            if blocks is not None:
                side["blocks"] = blocks
            if page_box is not None:
                side["page_box"] = page_box
            if truncated is not None:
                side["truncated"] = truncated
    return body


class TestJudgeScreen:
    """The per-screen verdict."""

    def test_match_when_there_are_no_findings(self):
        """Match when there are no findings."""
        out = dc.judge_screen(marked_screen(), measured_screen(), DEFAULTS)
        assert out["verdict"] == "match" and out["findings"] == []

    def test_differs_when_a_region_has_a_finding(self):
        """Differs when a region has a finding."""
        screen = measured_screen()
        screen["app"] = {"regions": {"sidebar": measured(box(w=500))}}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "differs" and len(out["findings"]) == 1

    def test_skipped_is_not_compared_and_keeps_the_reason(self):
        """Skipped is not compared and keeps the reason."""
        out = dc.judge_screen(
            marked_screen(), {"title": "Overview", "status": "skipped", "reason": "design has no phone layout"}, DEFAULTS
        )
        # The region list is for the readers; everything else is the verdict record.
        assert {k: v for k, v in out.items() if k != "regions"} == {
            "title": "Overview",
            "verdict": "not_compared",
            "reason": "design has no phone layout",
            "findings": [],
        }

    def test_a_marked_screen_with_no_measurement_is_an_error(self):
        """A marked screen with no measurement is an error."""
        out = dc.judge_screen(marked_screen(), None, DEFAULTS)
        assert out["verdict"] == "error" and "no measurement" in out["reason"]

    def test_a_region_the_map_names_but_the_measurement_lacks_is_an_error(self):
        """A region the map names but the measurement lacks is an error."""
        out = dc.judge_screen(marked_screen(regions=("sidebar", "cta")), measured_screen(), DEFAULTS)
        assert out["verdict"] == "error" and "cta" in out["reason"]

    def test_an_unreadable_colour_is_an_error_naming_the_region(self):
        """An unreadable colour is an error naming the region."""
        screen = measured_screen(regions={"sidebar": measured(box(), bg="red")})
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "sidebar" in out["reason"]

    def test_judge_screen_resolves_relative_to_from_the_anchor_region(self):
        """Judge screen resolves relative to from the anchor region."""
        spec = marked_screen(regions=("card", "heading"))
        spec["regions"][1]["relative_to"] = "card"
        screen = {
            "title": "Overview",
            "status": "measured",
            "design": {
                "regions": {"card": measured(box(299, 400, 600, 200)), "heading": measured(box(329, 424, 200, 30))}
            },
            "app": {
                "regions": {"card": measured(box(342, 300, 600, 200)), "heading": measured(box(372, 324, 200, 30))}
            },
        }
        # The card itself differs in position (axes x and y are not switched off here), the heading does not.
        out = dc.judge_screen(spec, screen, DEFAULTS)
        assert {f["region"] for f in out["findings"]} == {"card"}

    @pytest.mark.parametrize(
        "broken",
        [
            {"x": 0, "y": 0, "w": 100},  # a side of the box is missing
            "not a box",
            [1, 2, 3, 4],
            {"x": 0, "y": 0, "w": "wide", "h": 50},
            {"x": None, "y": 0, "w": 100, "h": 50},
        ],
    )
    def test_a_malformed_box_is_that_screens_error_never_a_crash(self, broken):
        """A malformed box is that screens error never a crash."""
        screen = measured_screen(regions={"sidebar": {"box": broken, "bg": "rgb(1, 2, 3)", "border": None}})
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "sidebar" in out["reason"] and "malformed" in out["reason"]

    def test_an_unknown_status_is_an_error(self):
        """An unknown status is an error."""
        out = dc.judge_screen(marked_screen(), {"title": "Overview", "status": "weird"}, DEFAULTS)
        assert out["verdict"] == "error"

    def test_a_measured_screen_without_both_sides_is_an_error(self):
        """A measured screen without both sides is an error."""
        out = dc.judge_screen(
            marked_screen(), {"title": "Overview", "status": "measured", "design": {"regions": {}}}, DEFAULTS
        )
        assert out["verdict"] == "error"


class TestBlocks:
    """The blocks no listed region covers (KAN-282): classification, coverage, the record."""

    def test_a_block_inside_a_listed_region_is_covered(self):
        """A block inside a listed region is covered."""
        assert dc.classify_blocks([box(10, 10, 50, 50)], [box(0, 0, 100, 100)]) == []

    def test_a_block_containing_a_listed_region_is_covered(self):
        """A block containing a listed region is covered."""
        assert dc.classify_blocks([box(0, 0, 200, 200)], [box(50, 50, 10, 10)]) == []

    def test_a_block_outside_every_region_is_unlisted(self):
        """A block outside every region is unlisted."""
        kept = box(200, 10, 60, 60)
        assert dc.classify_blocks([kept], [box(0, 0, 100, 100)]) == [kept]

    def test_a_region_with_no_box_covers_nothing(self):
        """A region with no box covers nothing: there was nothing there that was compared."""
        kept = box(200, 10, 60, 60)
        assert dc.classify_blocks([kept], [None]) == [kept]

    def test_an_unlisted_block_inside_an_earlier_one_is_dropped(self):
        """An unlisted block inside an earlier unlisted block is dropped (outermost wins)."""
        outer, inner = box(0, 0, 300, 300), box(10, 10, 60, 60)
        assert dc.classify_blocks([outer, inner], []) == [outer]

    def test_two_equal_unlisted_blocks_are_reported_once(self):
        """Two equal unlisted blocks are reported once (the earlier in document order)."""
        first, second = box(0, 0, 300, 300), box(0, 0, 300, 300)
        assert dc.classify_blocks([first, second], []) == [first]

    def test_a_later_block_that_contains_an_earlier_one_changes_nothing(self):
        """A later block that contains an earlier one is listed too (document order wins)."""
        inner, outer = box(10, 10, 60, 60), box(0, 0, 300, 300)
        assert dc.classify_blocks([inner, outer], []) == [inner, outer]

    def test_coverage_is_the_union_share_of_the_page(self):
        """Coverage is the union share of the page, overlaps counted once."""
        page = {"w": 1000, "h": 800}
        assert dc.coverage_percent([box(0, 0, 400, 400)], page) == 20.0
        assert dc.coverage_percent([box(0, 0, 200, 200), box(200, 0, 200, 200)], page) == 10.0
        assert dc.coverage_percent([box(0, 0, 400, 400), box(100, 0, 400, 400)], page) == 25.0

    def test_a_region_partly_outside_the_page_counts_where_it_is_inside(self):
        """A region partly outside the page counts only where it is inside."""
        page = {"w": 1000, "h": 1000}
        # Clipped to 100 by 300 of the 400 by 400 box: 30,000 of 1,000,000.
        assert dc.coverage_percent([box(900, 700, 400, 400)], page) == 3.0

    def test_regions_with_no_box_contribute_nothing_to_the_coverage(self):
        """Regions with no box contribute nothing to the coverage."""
        assert dc.coverage_percent([None, None], {"w": 1000, "h": 800}) == 0.0

    @pytest.mark.parametrize("page", [{"w": 0, "h": 800}, {"w": 1000, "h": -1}])
    def test_a_non_positive_page_box_is_an_error_not_a_division_by_zero(self, page):
        """A non-positive page box is an error, not a division by zero."""
        with pytest.raises(ValueError):
            dc.coverage_percent([box()], page)

    def test_a_measured_screen_gains_a_blocks_record_and_keeps_its_verdict(self):
        """A measured screen gains a blocks record and keeps its verdict."""
        screen = measured_screen()
        screen["design"]["blocks"] = [box(10, 10, 40, 40)]  # inside the sidebar region: covered
        screen["app"]["blocks"] = [box(500, 10, 60, 60)]  # outside every region: unlisted
        screen["design"]["page_box"] = screen["app"]["page_box"] = {"w": 1000, "h": 800}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "match" and out["findings"] == []
        assert out["blocks"]["design"] == {"coverage": 0.6, "unlisted": [], "truncated": 0, "page_height": 800.0}
        assert out["blocks"]["app"] == {
            "coverage": 0.6,
            "unlisted": [box(500, 10, 60, 60)],
            "truncated": 0,
            "page_height": 800.0,
        }

    def test_a_screen_drawn_in_another_window_records_no_page_height(self):
        """The design is drawn in its own window there, so the two heights are not comparable (KAN-332)."""
        screen = measured_screen(blocks=[], page_box={"w": 1000, "h": 800})
        marked = marked_screen()
        marked["viewport"] = {"width": 1360, "height": 1000}
        out = dc.judge_screen(marked, screen, DEFAULTS)
        assert "page_height" not in out["blocks"]["design"] and "page_height" not in out["blocks"]["app"]
        assert out["blocks"]["app"]["coverage"] == 0.6  # nothing else about the record changes

    def test_each_side_records_its_own_page_height(self):
        """Each side's page height is its own page box height, so the readers can state a difference (KAN-332)."""
        screen = measured_screen()
        screen["design"]["blocks"] = screen["app"]["blocks"] = []
        screen["design"]["page_box"] = {"w": 1280, "h": 810}
        screen["app"]["page_box"] = {"w": 1280, "h": 1023}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["blocks"]["design"]["page_height"] == 810.0
        assert out["blocks"]["app"]["page_height"] == 1023.0

    def test_a_measurement_without_blocks_writes_no_record(self):
        """A measurement without blocks (an older producer) writes no record and no error."""
        assert "blocks" not in dc.judge_screen(marked_screen(), measured_screen(), DEFAULTS)

    def test_a_skipped_screen_writes_no_blocks_record(self):
        """A skipped screen writes no blocks record."""
        out = dc.judge_screen(marked_screen(), {"title": "Overview", "status": "skipped", "reason": "no phone"}, DEFAULTS)
        assert "blocks" not in out

    def test_block_data_on_one_side_only_is_an_error(self):
        """Block data on one side only is a fault of the producer, not a record."""
        screen = measured_screen()
        screen["design"]["blocks"] = []
        screen["design"]["page_box"] = {"w": 1000, "h": 800}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "blocks" in out["reason"]

    def test_truncated_is_carried_into_the_record(self):
        """The truncation count is carried into the record."""
        screen = measured_screen(blocks=[], page_box={"w": 1000, "h": 800}, truncated=7)
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "match"
        assert out["blocks"]["design"]["truncated"] == 7 and out["blocks"]["app"]["truncated"] == 7

    def test_exactly_the_cap_of_blocks_is_accepted(self):
        """Exactly the cap of blocks is accepted; one more is refused (tested by the hostile cases)."""
        blocks = [box(500 + index, 10, 40, 40) for index in range(200)]
        screen = measured_screen(blocks=blocks, page_box={"w": 1000, "h": 800})
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "match" and len(out["blocks"]["design"]["unlisted"]) == 200

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda side: side.update(blocks="not a list"),
            lambda side: side.update(blocks=["not a box"]),
            lambda side: side.update(blocks=[{"x": 0, "y": 0, "w": 40}]),  # a side of the box is missing
            lambda side: side.update(blocks=[{"x": True, "y": 0, "w": 40, "h": 40}]),
            lambda side: side.update(blocks=[{"x": 10**9, "y": 0, "w": 40, "h": 40}]),
            lambda side: side.update(blocks=[{"x": 0, "y": 0, "w": -5, "h": 40}]),
            lambda side: side.update(blocks=[box()] * 201),  # over the cap
            lambda side: side.update(truncated=-1),
            lambda side: side.update(truncated=True),
            lambda side: side.update(truncated="3"),
            lambda side: side.pop("page_box"),
            lambda side: side.update(page_box={"w": 0, "h": 800}),
            lambda side: side.update(page_box={"w": float("nan"), "h": 800}),
            lambda side: side.update(page_box={"x": 0, "y": 0}),  # no w or h
        ],
    )
    def test_hostile_block_data_is_that_screens_error_never_a_crash(self, mutate):
        """Hostile block data is that screen's error, naming blocks, never a crash."""
        screen = measured_screen(blocks=[], page_box={"w": 1000, "h": 800})
        for side in (screen["design"], screen["app"]):
            mutate(side)
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "blocks" in out["reason"]

    def test_run_writes_blocks_into_the_fidelity_file(self, run):
        """The written fidelity file carries the blocks record."""
        screen = measured_screen(blocks=[box(500, 10, 60, 60)], page_box={"w": 1000, "h": 800})
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", screen))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert result["blocks"]["app"]["unlisted"] == [box(500, 10, 60, 60)]


class TestCountOnlyRegionsCoverNothing:
    """A region with nothing compared on its box covers no block (KAN-283 x KAN-282)."""

    OFF = {"x": None, "y": None, "w": None, "h": None}

    @staticmethod
    def _judged(**region_keys):
        """Judge a screen with one 500 by 200 region and one block inside it, on a 1000 by 800 page.

        Args:
            **region_keys: Keys for the region's map entry.

        Returns:
            The judged screen result.
        """
        spec = marked_screen(regions=("row",))
        spec["regions"][0].update(container=True, **region_keys)
        regions = {"row": counted(2, box_=box(0, 0, 500, 200))}
        screen = measured_screen(regions=regions, blocks=[box(10, 10, 100, 100)], page_box={"w": 1000, "h": 800})
        return dc.judge_screen(spec, screen, DEFAULTS)

    def test_a_region_compared_only_by_its_count_covers_nothing(self):
        """Every axis and the colours off: the block inside stays unlisted and the coverage stays zero."""
        out = self._judged(layout_px=self.OFF, colours=False)
        assert out["blocks"]["app"]["unlisted"] == [box(10, 10, 100, 100)]
        assert out["blocks"]["app"]["coverage"] == 0.0 and out["blocks"]["design"]["coverage"] == 0.0

    def test_a_region_with_any_axis_on_still_covers(self):
        """One axis on is a comparison of the box, so the region covers as before."""
        out = self._judged(layout_px={**self.OFF, "w": 8}, colours=False)
        assert out["blocks"]["app"]["unlisted"] == [] and out["blocks"]["app"]["coverage"] == 12.5

    def test_a_region_with_only_its_colour_compared_still_covers(self):
        """Colours on, every axis off: the colour of the box is compared, so the region covers."""
        out = self._judged(layout_px=self.OFF)
        assert out["blocks"]["app"]["unlisted"] == [] and out["blocks"]["app"]["coverage"] == 12.5

    def test_a_region_with_nothing_switched_off_covers_as_before(self):
        """The usual region is untouched by the rule."""
        assert self._judged()["blocks"]["app"]["coverage"] == 12.5


class TestCountKeys:
    """The map keys of the child-count check (KAN-283): ``container`` and ``counts``."""

    @pytest.mark.parametrize(
        "keys",
        [{"container": True}, {"container": True, "counts": False}, {"container": False}],
    )
    def test_the_loader_accepts_a_container_and_the_off_switch(self, tmp_path, keys):
        """A container, a container with the count off, and a plain ``container: false`` are accepted."""
        screen = marked_screen()
        screen["regions"][0].update(keys)
        write(tmp_path / "map.json", screen_map(screen))
        assert dc.load_map(tmp_path / "map.json")["screens"]

    @pytest.mark.parametrize(
        "keys",
        [
            {"container": "yes"},
            {"container": 1},
            {"container": None},
            {"container": True, "counts": True},  # spelling the default is noise
            {"container": True, "counts": 0},
            {"container": True, "counts": None},
            {"counts": False},  # a switch on a region that is not counted
            {"container": False, "counts": False},
        ],
    )
    def test_the_loader_refuses_any_other_spelling(self, tmp_path, keys):
        """Anything but a boolean container, and ``counts`` other than ``false`` on a container, is refused."""
        screen = marked_screen()
        screen["regions"][0].update(keys)
        write(tmp_path / "map.json", screen_map(screen))
        with pytest.raises(dc.InputError, match="container|counts"):
            dc.load_map(tmp_path / "map.json")


def counted(children, **extra):
    """Build one measured container region.

    Args:
        children: The measured child count, or ``None`` to leave the field out.
        **extra: Fields to override, for example ``box_``.

    Returns:
        The region as the measurement file stores it, with ``children`` when given.
    """
    region = measured(extra.pop("box_", box()))
    if children is not None:
        region["children"] = children
    return region


ROW = {"name": "top_cards", "label": "Top row", "container": True}


class TestChildCounts:
    """The child-count check (KAN-283): when it fires, what it says, and what it refuses."""

    def test_equal_counts_give_no_finding(self):
        """Equal counts on both sides are a match."""
        assert dc.compare_region(ROW, counted(3), counted(3), DEFAULTS) == []

    def test_more_items_on_the_page_is_a_count_finding(self):
        """More items on the page than in the design is one count finding with both numbers."""
        (finding,) = dc.compare_region(ROW, counted(2), counted(3), DEFAULTS)
        assert finding == {
            "kind": "count",
            "region": "top_cards",
            "label": "Top row",
            "design": 2,
            "app": 3,
            "text": "2 items in the design and 3 on the page",
        }

    def test_more_items_in_the_design_is_a_count_finding(self):
        """More items in the design than on the page: the numbers keep their sides."""
        (finding,) = dc.compare_region(ROW, counted(3), counted(2), DEFAULTS)
        assert (finding["kind"], finding["design"], finding["app"]) == ("count", 3, 2)

    def test_zero_on_one_side_is_a_finding(self):
        """An empty container against a full one is a finding, not a skipped check."""
        (finding,) = dc.compare_region(ROW, counted(0), counted(4), DEFAULTS)
        assert (finding["design"], finding["app"]) == (0, 4)
        assert dc.compare_region(ROW, counted(0), counted(0), DEFAULTS) == []

    def test_the_off_switch_silences_a_container(self):
        """``counts: false`` means no finding even when the numbers differ, and no children are required."""
        spec = {**ROW, "counts": False}
        assert dc.compare_region(spec, counted(2), counted(3), DEFAULTS) == []
        assert dc.compare_region(spec, counted(None), counted(None), DEFAULTS) == []

    @pytest.mark.parametrize("flag", [{}, {"container": False}])
    def test_a_region_that_is_not_a_container_is_never_counted(self, flag):
        """Without ``container: true`` the numbers are not read, even when the measurement carries them."""
        spec = {"name": "bar", "label": "Bar", **flag}
        assert dc.compare_region(spec, counted(2), counted(3), DEFAULTS) == []

    def test_a_container_missing_on_a_side_says_missing_and_nothing_about_counts(self):
        """A region found on one side only keeps its single ``missing`` finding."""
        findings = dc.compare_region(ROW, counted(3), counted(None, box_=None), DEFAULTS)
        assert [f["kind"] for f in findings] == ["missing"]

    def test_a_count_finding_sits_beside_a_layout_finding(self):
        """The count does not replace the box check: both findings are reported."""
        findings = dc.compare_region(ROW, counted(2), counted(3, box_=box(w=500)), DEFAULTS)
        assert sorted(f["kind"] for f in findings) == ["count", "layout"]

    def test_the_count_is_judged_even_when_the_colours_are_switched_off(self):
        """``colours: false`` must not skip the count (the early return sits after it)."""
        spec = {**ROW, "colours": False}
        assert [f["kind"] for f in dc.compare_region(spec, counted(2), counted(3), DEFAULTS)] == ["count"]

    @pytest.mark.parametrize("bad", [True, 2.5, "3", -1, 1001, [3], None])
    @pytest.mark.parametrize("side", ["design", "app"])
    def test_a_count_that_is_not_a_sane_integer_is_refused(self, bad, side):
        """A bool, float, string, negative, over-cap, list or missing count raises, so the screen errors."""
        pair = {"design": counted(3), "app": counted(3)}
        pair[side] = counted(bad)
        with pytest.raises(ValueError, match="children"):
            dc.compare_region(ROW, pair["design"], pair["app"], DEFAULTS)

    def test_the_cap_is_inclusive(self):
        """Exactly the cap is accepted; one more is refused (the hostile cases cover 1001)."""
        assert dc.MAX_CHILDREN == 1000
        assert dc.compare_region(ROW, counted(1000), counted(1000), DEFAULTS) == []
        (finding,) = dc.compare_region(ROW, counted(1000), counted(0), DEFAULTS)
        assert finding["design"] == 1000

    def test_a_count_difference_makes_the_screen_differ(self):
        """The screen verdict follows the finding like any other."""
        spec = marked_screen(regions=("top_cards",))
        spec["regions"][0]["container"] = True
        screen = measured_screen(regions={"top_cards": counted(3)})
        screen["app"] = {"regions": {"top_cards": counted(2)}}
        out = dc.judge_screen(spec, screen, DEFAULTS)
        assert out["verdict"] == "differs"
        assert [f["kind"] for f in out["findings"]] == ["count"]

    def test_a_bad_count_is_that_screens_error_naming_the_region(self):
        """A hostile count is an error for the screen, naming the region and the field."""
        spec = marked_screen(regions=("top_cards",))
        spec["regions"][0]["container"] = True
        out = dc.judge_screen(spec, measured_screen(regions={"top_cards": counted("many")}), DEFAULTS)
        assert out["verdict"] == "error" and "top_cards" in out["reason"]

    def test_a_counted_container_lists_item_count_among_what_is_checked(self):
        """What a match covers now includes the item count, only where it is judged."""
        spec = marked_screen(regions=("row", "off", "plain"))
        spec["regions"][0]["container"] = True
        spec["regions"][1].update(container=True, counts=False)
        regions = {"row": counted(2), "off": counted(2), "plain": counted(None)}
        out = dc.judge_screen(spec, measured_screen(regions=regions), DEFAULTS)
        checked = {r["name"]: r["checked"] for r in out["regions"]}
        assert checked["row"] == ["left edge", "top edge", "width", "height", "colour", "item count"]
        assert "item count" not in checked["off"] and "item count" not in checked["plain"]

    @pytest.mark.parametrize("bad", [None, True, 2.5, -1, 1001])
    def test_the_error_names_the_field_and_the_side(self, bad):
        """The screen's error says it is the children count, and on which side, not just "malformed"."""
        spec = marked_screen(regions=("top_cards",))
        spec["regions"][0]["container"] = True
        screen = measured_screen(regions={"top_cards": counted(3)})
        screen["app"] = {"regions": {"top_cards": counted(bad)}}
        reason = dc.judge_screen(spec, screen, DEFAULTS)["reason"]
        assert "top_cards" in reason and "page children" in reason

    def test_run_judges_the_other_screens_when_one_has_a_bad_count(self, run):
        """One screen's hostile count never stops the rest of the run."""
        bad_map, good_map = marked_screen("bad", ("row",)), marked_screen("good", ("row",))
        bad_map["regions"][0]["container"] = good_map["regions"][0]["container"] = True
        bad = measured_screen("bad", regions={"row": counted(True)})
        good = measured_screen("good", regions={"row": counted(3)})
        code, out = run(screen_map(bad_map, good_map), measurement("chromium-desktop", bad, good))
        assert code == 0
        verdicts = {s["title"]: s["verdict"] for s in fidelity_screens(out)}
        assert verdicts == {"bad": "error", "good": "match"}


def write(path: Path, body: object) -> Path:
    """Write JSON to a path, creating its folder.

    Args:
        path: Where to write.
        body: The value to serialise.

    Returns:
        The path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


@pytest.fixture
def run(tmp_path):
    """Run the judge on a map and measurement files, return (exit code, out folder).

    Args:
        tmp_path: The test's temporary folder.

    Returns:
        A function taking the map and a list of measurement bodies.
    """

    def go(map_body, *measures):
        """Write the map and measurement files, run the judge and report where it wrote.

        Args:
            map_body: The screen map.
            *measures: One measurement body per project file.

        Returns:
            ``(exit code, output folder)``.
        """
        write(tmp_path / "map.json", map_body)
        for index, body in enumerate(measures):
            write(tmp_path / "measure" / f"m{index}.measure.json", body)
        (tmp_path / "measure").mkdir(exist_ok=True)
        code = dc.run(tmp_path / "map.json", tmp_path / "measure", tmp_path / "out", projects=PROJECTS)
        return code, tmp_path / "out"

    return go


def read(path: Path) -> Any:
    """Read a JSON file.

    Args:
        path: The file.

    Returns:
        The parsed value.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def fidelity_screens(out: Path, project: str = "chromium-desktop") -> list[dict[str, Any]]:
    """Read one browser's screen results from the single fidelity file.

    Args:
        out: The output folder.
        project: The browser whose screens to read.

    Returns:
        The browser's screen-result list.
    """
    return read(out / "fidelity.json")["screens"][project]


def texts(*entries, truncated=0):
    """Build one side's measured texts record (KAN-284).

    Args:
        *entries: The collected text entries, in document order.
        truncated: How many qualifying strings the cap dropped.

    Returns:
        The record as the spec writes it.
    """
    return {"screen": list(entries), "truncated": truncated}


def text(value, region=None):
    """Build one collected text entry (KAN-284).

    Args:
        value: The normalised string.
        region: The nearest listed region's map name, or ``None``.

    Returns:
        The entry as the spec writes it.
    """
    return {"text": value, "region": region}


class TestTexts:
    """The headings and labels found on one side only (KAN-284): measured texts in, record out, map switch."""

    @staticmethod
    def _both(design, app, regions=("sidebar",)):
        """Build a measured screen whose sides carry the given texts.

        Args:
            design: The design side's ``texts`` value.
            app: The page side's ``texts`` value.
            regions: The screen's region names.

        Returns:
            The measured screen.
        """
        screen = measured_screen(regions={name: measured(box()) for name in regions})
        screen["design"]["texts"] = design
        screen["app"]["texts"] = app
        return screen

    def test_a_one_sided_text_is_listed_with_its_region_and_the_verdict_stands(self):
        """A text only the design has is listed; the verdict is untouched (advisory, like the blocks)."""
        out = dc.judge_screen(
            marked_screen(),
            self._both(texts(text("connect", "sidebar")), texts()),
            DEFAULTS,
        )
        assert out["verdict"] == "match" and out["findings"] == []
        assert out["texts"] == {
            "design": [{"text": "connect", "region": "sidebar"}],
            "app": [],
            "design_hidden": 0,
            "app_hidden": 0,
            "design_truncated": 0,
            "app_truncated": 0,
        }

    def test_a_text_on_both_sides_is_not_listed(self):
        """A text both sides have is nobody's one-sided text."""
        out = dc.judge_screen(
            marked_screen(),
            self._both(texts(text("repositories")), texts(text("repositories"))),
            DEFAULTS,
        )
        assert "texts" not in out

    def test_one_sided_texts_are_deduplicated_keeping_the_first_region(self):
        """The same string collected twice is listed once, with the first occurrence's region."""
        screen = self._both(
            texts(text("connect", "sidebar"), text("connect", None), text("usage")),
            texts(),
            regions=("sidebar", "nav"),
        )
        out = dc.judge_screen(marked_screen(regions=("sidebar", "nav")), screen, DEFAULTS)
        assert out["texts"]["design"] == [{"text": "connect", "region": "sidebar"}, {"text": "usage", "region": None}]

    def test_the_show_rule_shows_only_letters_and_counts_the_rest(self):
        """Amounts and digit-bearing words are hidden; a multi-word letters-only heading is shown."""
        screen = self._both(
            texts(text("log in with github"), text("10.00 pln"), text("2fa"), text("sign-in")),
            texts(),
        )
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["texts"]["design"] == [{"text": "log in with github", "region": None}]
        assert out["texts"]["design_hidden"] == 3

    def test_a_region_switched_off_drops_its_texts_without_counting_them_hidden(self):
        """``texts: false`` removes a region's strings from the record entirely: off is off."""
        screen = marked_screen(regions=("sidebar", "nav"))
        screen["regions"][0]["texts"] = False
        measured = self._both(
            texts(text("sample repo", "sidebar"), text("connect", "nav")),
            texts(),
            regions=("sidebar", "nav"),
        )
        out = dc.judge_screen(screen, measured, DEFAULTS)
        # The switched-off string is one-sided (the page lacks it) and still vanishes, uncounted.
        assert out["texts"]["design"] == [{"text": "connect", "region": "nav"}]
        assert out["texts"]["app"] == []
        assert out["texts"]["design_hidden"] == 0 and out["texts"]["app_hidden"] == 0

    def test_the_shown_list_is_capped_and_the_rest_is_hidden(self):
        """Beyond 40 shown strings per side, the record hides the rest and says how many."""
        # Letters only: the judge receives already-normalised strings, so these must pass the show rule.
        entries = [text(f"word {chr(97 + index % 26)}{'y' * (index // 26)}", None) for index in range(50)]
        out = dc.judge_screen(marked_screen(), self._both(texts(*entries), texts()), DEFAULTS)
        assert len(out["texts"]["design"]) == 40
        assert out["texts"]["design_hidden"] == 10

    def test_a_measurement_without_texts_writes_no_record(self):
        """A measurement without texts (an older producer) writes no record and no error."""
        assert "texts" not in dc.judge_screen(marked_screen(), measured_screen(), DEFAULTS)

    def test_a_skipped_screen_writes_no_texts_record(self):
        """A skipped screen writes no texts record."""
        out = dc.judge_screen(marked_screen(), {"title": "Overview", "status": "skipped", "reason": "no phone"}, DEFAULTS)
        assert "texts" not in out

    def test_nothing_one_sided_writes_no_record(self):
        """A screen whose texts all match writes no record: there is nothing for it to say."""
        assert "texts" not in dc.judge_screen(
            marked_screen(), self._both(texts(text("overview")), texts(text("overview"))), DEFAULTS
        )

    def test_empty_text_lists_are_legitimate_data_not_a_fault(self):
        """An empty screen list is a side with no headings, not a fault; with nothing to say, no record."""
        out = dc.judge_screen(marked_screen(), self._both(texts(), texts()), DEFAULTS)
        assert out["verdict"] == "match" and "texts" not in out

    def test_truncation_alone_gives_the_record_something_to_say(self):
        """A dropped count is carried even when nothing is one-sided: under-collection must be visible."""
        out = dc.judge_screen(
            marked_screen(),
            self._both(texts(truncated=3), texts(truncated=0)),
            DEFAULTS,
        )
        assert out["texts"]["design_truncated"] == 3 and out["texts"]["app_truncated"] == 0
        assert out["texts"]["design"] == [] and out["texts"]["design_hidden"] == 0

    def test_texts_data_on_one_side_only_is_an_error(self):
        """Texts on one side only is a fault of the producer, not a record."""
        screen = measured_screen()
        screen["design"]["texts"] = texts()
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "texts" in out["reason"]

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda side: side.update(texts="not an object"),
            lambda side: side.update(texts={"screen": "not a list"}),
            lambda side: side.update(texts={"screen": ["not an object"]}),
            lambda side: side.update(texts={"screen": [{"text": 7, "region": None}]}),
            lambda side: side.update(texts={"screen": [{"text": "", "region": None}]}),
            lambda side: side.update(texts={"screen": [{"text": "w" * 41, "region": None}]}),
            lambda side: side.update(texts={"screen": [{"text": "connect", "region": "ghost"}]}),
            lambda side: side.update(texts={"screen": [{"text": "connect", "region": 7}]}),
            lambda side: side.update(texts={"screen": [{"text": "a", "region": None}] * 201}),
            lambda side: side.update(texts={"screen": [], "truncated": -1}),
            lambda side: side.update(texts={"screen": [], "truncated": True}),
            lambda side: side.update(texts={"screen": [], "truncated": "3"}),
        ],
    )
    def test_hostile_text_data_is_that_screens_error_never_a_crash(self, mutate):
        """Hostile text data is that screen's error, naming texts, never a crash."""
        screen = measured_screen()
        for side in (screen["design"], screen["app"]):
            mutate(side)
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and "texts" in out["reason"]

    def test_exactly_the_cap_of_measured_texts_is_accepted(self):
        """Exactly 200 measured entries are accepted; the cap drops nothing at the judge."""
        entries = [text(f"word {'y' * (index // 26)}{chr(97 + index % 26)}", None) for index in range(200)]
        out = dc.judge_screen(marked_screen(), self._both(texts(*entries), texts()), DEFAULTS)
        assert out["verdict"] == "match" and len(out["texts"]["design"]) == 40

    @pytest.mark.parametrize("value", [True, 0, None])
    def test_the_map_refuses_a_texts_key_that_is_not_false(self, tmp_path, value):
        """``texts`` may only be false: spelling the default is noise, anything else is a typo."""
        screen = marked_screen()
        screen["regions"][0]["texts"] = value
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        with pytest.raises(dc.InputError, match="texts"):
            dc.load_map(tmp_path / "map.json")

    def test_the_map_accepts_texts_false(self, tmp_path):
        """``texts: false`` is accepted on any region."""
        screen = marked_screen()
        screen["regions"][0]["texts"] = False
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        assert dc.load_map(tmp_path / "map.json")["screens"]

    def test_the_map_refuses_a_relative_to_that_names_the_region_itself(self, tmp_path):
        """A region cannot be its own anchor."""
        screen = marked_screen(regions=("sidebar", "nav"))
        screen["regions"][0]["relative_to"] = "sidebar"
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        with pytest.raises(dc.InputError, match="relative_to"):
            dc.load_map(tmp_path / "map.json")

    def test_the_map_refuses_a_relative_to_that_names_no_region(self, tmp_path):
        """An anchor must be a region of the same screen."""
        screen = marked_screen(regions=("sidebar", "nav"))
        screen["regions"][1]["relative_to"] = "ghost"
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        with pytest.raises(dc.InputError, match="relative_to"):
            dc.load_map(tmp_path / "map.json")

    def test_the_map_accepts_a_relative_to_that_names_another_region(self, tmp_path):
        """A valid anchor is accepted."""
        screen = marked_screen(regions=("sidebar", "nav"))
        screen["regions"][1]["relative_to"] = "sidebar"
        (tmp_path / "map.json").write_text(json.dumps(screen_map(screen)), encoding="utf-8")
        assert dc.load_map(tmp_path / "map.json")["screens"]

    def test_run_writes_texts_into_the_fidelity_file(self, run):
        """The written fidelity file carries the texts record."""
        measured = self._both(texts(text("connect", "sidebar")), texts())
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert result["texts"]["design"] == [{"text": "connect", "region": "sidebar"}]


def fp(char):
    """Build a 16-character fingerprint from one hex digit (KAN-279).

    Args:
        char: One hexadecimal digit.

    Returns:
        The fingerprint the spec would write for a screen's text.
    """
    return char * 16


def nav_click(label, landing, kind="button"):
    """Build one clicked design item (KAN-279).

    Args:
        label: The normalised label.
        landing: The fingerprint of the design after the click.
        kind: ``button`` or ``link``.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": kind, "landing": landing}


def design_link(label, host, path, kind="link"):
    """Build one design link that was read, not clicked (KAN-336).

    Args:
        label: The normalised label.
        host: The address's host.
        path: The address's path and query.
        kind: ``link``; anything else is a producer fault.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": kind, "host": host, "path": path}


def design_file_link(label, file, kind="link"):
    """Build one design link to another file of the export (DC-35).

    Args:
        label: The normalised label.
        file: The export file the link opens, a plain file name.
        kind: ``link``; anything else is a producer fault.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": kind, "file": file}


def page_link(label, route):
    """Build one page link that goes to a route of the site (KAN-279).

    Args:
        label: The normalised label.
        route: Path and query.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": "link", "route": route, "external": None}


def page_external(label, host):
    """Build one page link that goes to another site (KAN-279).

    Args:
        label: The normalised label.
        host: The other site's host.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": "link", "route": None, "external": host}


def page_button(label):
    """Build one page button, an action without a destination (KAN-279).

    Args:
        label: The normalised label.

    Returns:
        The entry as the spec writes it.
    """
    return {"label": label, "kind": "button", "route": None, "external": None}


def nav_data(design_items, page_items, here=None, design_truncated=0, page_truncated=0):
    """Build a screen's measured navigation (KAN-279).

    Args:
        design_items: The clicked design items.
        page_items: The page's items.
        here: The design's own fingerprint before any click.
        design_truncated: How many design items the cap dropped.
        page_truncated: How many page items the cap dropped.

    Returns:
        The ``navigation`` value as the spec writes it.
    """
    return {
        "design": {"here": here or fp("a"), "items": list(design_items), "truncated": design_truncated},
        "app": {"items": list(page_items), "truncated": page_truncated},
    }


def routed_screen(sid, route, title):
    """Build a marked screen with its own route and title (KAN-279).

    Args:
        sid: The screen id.
        route: The real route the map pairs with it.
        title: The display title.

    Returns:
        The map entry.
    """
    screen = marked_screen(sid)
    screen["route"] = route
    screen["title"] = title
    return screen


OVERVIEW = routed_screen("overview", "/console", "Overview")
TOKENS = routed_screen("tokens", "/console/tokens", "Tokens")


def with_navigation(sid, navigation):
    """Build a measured screen that carries navigation (KAN-279).

    Args:
        sid: The screen id.
        navigation: The ``navigation`` value, or ``None`` to leave the key out.

    Returns:
        The measured screen.
    """
    screen = measured_screen(sid)
    if navigation is not None:
        screen["navigation"] = navigation
    return screen


def judge_nav(design_items, page_items, here=None, **extra):
    """Judge the Overview screen's navigation, with Tokens as a second screen whose own state is ``b``.

    Args:
        design_items: The clicked design items of Overview.
        page_items: The page's items of Overview.
        here: Overview's own fingerprint (``a`` by default).
        **extra: Further :func:`nav_data` arguments.

    Returns:
        The judged Overview result.
    """
    overview = with_navigation("overview", nav_data(design_items, page_items, here, **extra))
    tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
    context = dc.navigation_context([OVERVIEW, TOKENS], by_address(overview, tokens), site_hosts=SITE_HOSTS)
    return dc.judge_screen(OVERVIEW, overview, DEFAULTS, context)


# The hosts a config would list as the compared site's own.
SITE_HOSTS = frozenset({"app.example.com", "www.app.example.com"})
TOKENS_SCREEN = {"to": "screen", "name": "Tokens", "route": "/console/tokens"}
TOKENS_ROUTE = {"to": "route", "name": "Tokens", "route": "/console/tokens"}


class TestNavigation:
    """Where clicks lead (KAN-279): measured navigation in, record out, the verdict untouched."""

    @pytest.mark.parametrize(
        ("design", "page", "result", "design_dest", "page_dest"),
        [
            pytest.param(
                nav_click("tokens", fp("b")),
                page_link("tokens", "/console/tokens"),
                "same",
                TOKENS_SCREEN,
                TOKENS_ROUTE,
                id="same route",
            ),
            pytest.param(
                nav_click("tokens", fp("b")),
                page_link("tokens", "/console/usage"),
                "differs",
                TOKENS_SCREEN,
                {"to": "route", "name": None, "route": "/console/usage"},
                id="a link pointed at another route",
            ),
            pytest.param(
                nav_click("overview", fp("a")),
                page_link("overview", "/console"),
                "same",
                {"to": "stays", "name": None, "route": None},
                {"to": "route", "name": "Overview", "route": "/console"},
                id="the current menu item: the design stays, the page links to itself",
            ),
            pytest.param(
                nav_click("billing", fp("a")),
                page_link("billing", "/console/billing"),
                "differs",
                {"to": "stays", "name": None, "route": None},
                {"to": "route", "name": None, "route": "/console/billing"},
                id="the design goes nowhere, the page has a link",
            ),
            pytest.param(
                nav_click("tokens", fp("b")),
                page_button("tokens"),
                "differs",
                TOKENS_SCREEN,
                {"to": "action", "name": None, "route": None},
                id="a design navigation that is a button on the page",
            ),
            pytest.param(
                nav_click("tokens", fp("b")),
                page_external("tokens", "github.com"),
                "differs",
                TOKENS_SCREEN,
                {"to": "external", "name": "github.com", "route": None},
                id="a design navigation that leaves the site on the page",
            ),
            pytest.param(
                nav_click("help", fp("f")),
                page_link("help", "/console/tokens"),
                "unmapped",
                {"to": "unmapped", "name": None, "route": None},
                TOKENS_ROUTE,
                id="an unlisted design landing against a listed route is not guessed",
            ),
            pytest.param(
                nav_click("help", fp("f")),
                page_link("help", "/console/help"),
                "unmapped",
                {"to": "unmapped", "name": None, "route": None},
                {"to": "route", "name": None, "route": "/console/help"},
                id="neither destination is in the map",
            ),
            pytest.param(
                nav_click("log in", fp("f")),
                page_external("log in", "github.com"),
                "unmapped",
                {"to": "unmapped", "name": None, "route": None},
                {"to": "external", "name": "github.com", "route": None},
                id="the design opens an unlisted screen, the page leaves the site",
            ),
            pytest.param(
                nav_click("connect", fp("f")),
                page_button("connect"),
                "unmapped",
                {"to": "unmapped", "name": None, "route": None},
                {"to": "action", "name": None, "route": None},
                id="an unlisted design screen against a page button is not guessed",
            ),
        ],
    )
    def test_each_pairing_is_classified(self, design, page, result, design_dest, page_dest):
        """The same label on both sides is the same, different, or unmapped, never guessed."""
        out = judge_nav([design], [page])
        assert out["verdict"] == "match" and out["findings"] == []
        (entry,) = out["navigation"]["items"]
        assert entry == {"label": design["label"], "result": result, "design": design_dest, "page": page_dest}

    def test_a_design_only_item_that_goes_somewhere_is_listed(self):
        """A design click that moves the screen, with no clickable item of that label on the page, is design only."""
        out = judge_nav([nav_click("export", fp("b"))], [])
        (entry,) = out["navigation"]["items"]
        assert entry == {"label": "export", "result": "only_design", "design": TOKENS_SCREEN, "page": None}

    def test_a_page_only_link_is_listed(self):
        """A page link whose label no design item has is page only."""
        out = judge_nav([], [page_link("help", "/console/tokens")])
        (entry,) = out["navigation"]["items"]
        assert entry == {"label": "help", "result": "only_page", "design": None, "page": TOKENS_ROUTE}

    def test_actions_are_not_navigation(self):
        """A button that goes nowhere in the design and is a button on the page, or on one side only, is no entry."""
        out = judge_nav(
            [nav_click("disconnect", fp("a")), nav_click("re-sync", fp("a"))],
            [page_button("disconnect"), page_button("sign out")],
        )
        assert "navigation" not in out

    def test_a_label_collected_twice_with_one_destination_is_one_entry(self):
        """Duplicate labels with the same destination collapse into one entry."""
        out = judge_nav(
            [nav_click("tokens", fp("b")), nav_click("tokens", fp("b"))],
            [page_link("tokens", "/console/tokens"), page_link("tokens", "/console/tokens")],
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same"

    @pytest.mark.parametrize(
        ("design", "page"),
        [
            pytest.param(
                [nav_click("tokens", fp("b"))],
                [page_link("tokens", "/console/tokens"), page_link("tokens", "/console/usage")],
                id="the page has two destinations for one label",
            ),
            pytest.param(
                [nav_click("tokens", fp("b")), nav_click("tokens", fp("f"))],
                [page_link("tokens", "/console/tokens")],
                id="the design has two destinations for one label",
            ),
        ],
    )
    def test_a_label_with_two_destinations_on_one_side_is_not_guessed(self, design, page):
        """Which of two destinations a label stands for cannot be told, so the entry is unmapped."""
        (entry,) = judge_nav(design, page)["navigation"]["items"]
        assert entry["result"] == "unmapped"

    def test_a_link_beats_a_button_of_the_same_label(self):
        """A label that is both a link and a button on the page is judged by its link."""
        out = judge_nav([nav_click("tokens", fp("b"))], [page_button("tokens"), page_link("tokens", "/console/tokens")])
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same"

    def test_a_landing_shared_by_screens_of_different_routes_names_nothing(self):
        """Two screens with one fingerprint but different routes are ambiguous, so the landing is unmapped."""
        overview = with_navigation(
            "overview", nav_data([nav_click("tokens", fp("b"))], [page_link("tokens", "/console/tokens")])
        )
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        other = routed_screen("usage", "/console/usage", "Usage")
        usage = with_navigation("usage", nav_data([], [], here=fp("b")))
        context = dc.navigation_context([OVERVIEW, TOKENS, other], by_address(overview, tokens, usage))
        out = dc.judge_screen(OVERVIEW, overview, DEFAULTS, context)
        (entry,) = out["navigation"]["items"]
        assert entry["design"] == {"to": "unmapped", "name": None, "route": None}
        assert entry["result"] == "unmapped"

    def test_screens_of_one_route_share_it_without_ambiguity(self):
        """Screens of one route (three overviews) resolve a landing to that route, so a route compares equal."""
        quota = routed_screen("overview_quota", "/console", "Overview with quota reached")
        overview = with_navigation(
            "overview", nav_data([nav_click("overview", fp("c"))], [page_link("overview", "/console")])
        )
        quota_measured = with_navigation("overview_quota", nav_data([], [], here=fp("c")))
        context = dc.navigation_context([OVERVIEW, quota], by_address(overview, quota_measured))
        out = dc.judge_screen(OVERVIEW, overview, DEFAULTS, context)
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same"

    def test_the_cap_drops_matches_first_and_counts_what_it_drops(self):
        """More entries than the cap are counted, not listed, and the matching ones are the ones dropped."""
        shared = [f"shared{i}" for i in range(25)]
        design = [nav_click(f"design{i}", fp("b")) for i in range(35)] + [nav_click(label, fp("b")) for label in shared]
        page = [page_link(f"page{i}", "/console/tokens") for i in range(35)] + [
            page_link(label, "/console/tokens") for label in shared
        ]
        out = judge_nav(design, page)
        nav = out["navigation"]
        assert len(nav["items"]) == dc.MAX_SHOWN_NAV == 60
        assert nav["more"] == 35  # 95 entries in all: 70 one-sided, 25 matching
        assert "same" not in {entry["result"] for entry in nav["items"]}

    def test_a_difference_is_listed_before_matches(self):
        """The differing entry comes first even when it is the last item collected."""
        out = judge_nav(
            [nav_click("tokens", fp("b")), nav_click("billing", fp("a"))],
            [page_link("tokens", "/console/tokens"), page_link("billing", "/console/billing")],
        )
        assert [entry["result"] for entry in out["navigation"]["items"]] == ["differs", "same"]

    def test_the_truncation_counts_are_carried(self):
        """What the collection cap dropped is named even when nothing else is listed."""
        out = judge_nav([], [], design_truncated=3, page_truncated=2)
        assert out["navigation"] == {"items": [], "more": 0, "design_truncated": 3, "app_truncated": 2}

    def test_nothing_to_state_writes_no_record(self):
        """Empty sides and no truncation leave the result without a navigation key."""
        assert "navigation" not in judge_nav([], [])

    def test_an_older_producer_has_no_record_and_no_fault(self):
        """A measurement with no navigation key is no data, not an error."""
        out = dc.judge_screen(OVERVIEW, with_navigation("overview", None), DEFAULTS)
        assert out["verdict"] == "match" and "navigation" not in out

    def test_navigation_on_one_side_only_is_an_error(self):
        """A record with one side missing is that screen's error."""
        navigation = nav_data([], [])
        del navigation["app"]
        out = dc.judge_screen(OVERVIEW, with_navigation("overview", navigation), DEFAULTS)
        assert out["verdict"] == "error" and "navigation" in out["reason"]

    @pytest.mark.parametrize(
        "mutate",
        [
            pytest.param(lambda n: n.update(design="x"), id="design is not an object"),
            pytest.param(lambda n: n["design"].update(here="not-a-fingerprint"), id="here is not a fingerprint"),
            pytest.param(lambda n: n["design"].update(here=None), id="here is missing"),
            pytest.param(lambda n: n["design"].update(items="x"), id="design items are not a list"),
            pytest.param(
                lambda n: n["design"].update(items=[nav_click("a", fp("b"))] * (dc.MAX_NAV_ITEMS + 1)),
                id="too many design items",
            ),
            pytest.param(
                lambda n: n["app"].update(items=[page_button("a")] * (dc.MAX_NAV_ITEMS + 1)), id="too many page items"
            ),
            pytest.param(
                lambda n: n["design"].update(items=[{"label": "a", "kind": "button"}]), id="design item without landing"
            ),
            pytest.param(lambda n: n["design"].update(items=[nav_click("", fp("b"))]), id="empty label"),
            pytest.param(lambda n: n["design"].update(items=[nav_click("x" * 41, fp("b"))]), id="label over the cap"),
            pytest.param(lambda n: n["design"].update(items=[nav_click("a", "xyz")]), id="landing not a fingerprint"),
            pytest.param(
                lambda n: n["design"].update(items=[nav_click("a", fp("b"), kind="menu")]), id="design kind unknown"
            ),
            pytest.param(
                lambda n: n["app"].update(items=[{**page_link("a", "/x"), "kind": "menu"}]), id="page kind unknown"
            ),
            pytest.param(
                lambda n: n["app"].update(items=[page_link("a", "console")]), id="route without a leading slash"
            ),
            pytest.param(
                lambda n: n["app"].update(items=[page_link("a", "//evil.example/x")]), id="route that is another site"
            ),
            pytest.param(lambda n: n["app"].update(items=[page_link("a", "/" + "x" * 300)]), id="route over the cap"),
            pytest.param(
                lambda n: n["app"].update(items=[{**page_link("a", "/x"), "external": "github.com"}]),
                id="a link with a route and a host",
            ),
            pytest.param(
                lambda n: n["app"].update(items=[{**page_button("a"), "route": "/x"}]), id="a button with a route"
            ),
            pytest.param(
                lambda n: n["app"].update(items=[{"label": "a", "kind": "link", "route": None, "external": None}]),
                id="a link with no destination",
            ),
            pytest.param(lambda n: n["app"].update(items=[page_external("a", "x" * 200)]), id="host over the cap"),
            pytest.param(lambda n: n["design"].update(truncated=-1), id="negative truncation"),
            pytest.param(lambda n: n["app"].update(truncated=True), id="truncation is a boolean"),
        ],
    )
    def test_hostile_measured_input_is_that_screens_error(self, mutate):
        """Any shape violation is that screen's error naming navigation, never a crash and never a record."""
        navigation = nav_data([nav_click("a", fp("b"))], [page_link("a", "/console/tokens")])
        mutate(navigation)
        out = dc.judge_screen(OVERVIEW, with_navigation("overview", navigation), DEFAULTS)
        assert out["verdict"] == "error" and "navigation" in out["reason"]
        assert "navigation" not in out

    def test_the_verdict_and_findings_are_untouched_by_navigation(self):
        """A navigation difference never turns a matching screen into a differing one."""
        out = judge_nav([nav_click("tokens", fp("b"))], [page_link("tokens", "/console/usage")])
        assert out["verdict"] == "match" and out["findings"] == []
        assert out["navigation"]["items"][0]["result"] == "differs"

    def test_a_measured_screen_alone_gets_a_context_of_its_own(self):
        """Without a run-wide context the screen is judged against its own state only."""
        screen = with_navigation(
            "overview", nav_data([nav_click("tokens", fp("b"))], [page_link("tokens", "/console/tokens")])
        )
        out = dc.judge_screen(OVERVIEW, screen, DEFAULTS)
        (entry,) = out["navigation"]["items"]
        assert entry["design"]["to"] == "unmapped" and entry["result"] == "unmapped"

    def test_a_screen_that_switched_navigation_off_has_no_record(self):
        """A screen with ``navigation: false`` is not judged, whatever was measured."""
        off = {**OVERVIEW, "navigation": False}
        screen = with_navigation(
            "overview", nav_data([nav_click("tokens", fp("b"))], [page_link("tokens", "/console/usage")])
        )
        out = dc.judge_screen(off, screen, DEFAULTS)
        assert out["verdict"] == "match" and "navigation" not in out

    def test_the_context_skips_screens_that_were_not_measured_or_have_no_route(self):
        """Skipped, unmeasured and routeless screens add nothing to the table."""
        routeless = marked_screen("connect")
        del routeless["route"]
        routeless["no_counterpart"] = "no page yet"
        skipped = measured_screen("tokens", status="skipped", reason="phone")
        measured = by_address(with_navigation("overview", nav_data([], [])), skipped)
        context = dc.navigation_context([OVERVIEW, TOKENS, routeless], measured)
        assert context["landings"] == {fp("a"): ("/console", "Overview")}


SITE_HOME = {"to": "route", "name": None, "route": "/"}


class TestDesignLinks:
    """A design link to another address is read, not clicked, and compared like a page link (KAN-336)."""

    @pytest.mark.parametrize(
        ("design", "page", "result", "design_dest", "page_dest"),
        [
            pytest.param(
                design_link("back to the site", "app.example.com", "/"),
                page_link("back to the site", "/"),
                "same",
                SITE_HOME,
                SITE_HOME,
                id="a site host names the app route of the same path",
            ),
            pytest.param(
                design_link("tokens", "www.app.example.com", "/console/tokens"),
                page_link("tokens", "/console/tokens"),
                "same",
                TOKENS_ROUTE,
                TOKENS_ROUTE,
                id="a site route the map names carries the screen title",
            ),
            pytest.param(
                design_link("back to the site", "app.example.com", "/"),
                page_link("back to the site", "/console/login"),
                "differs",
                SITE_HOME,
                {"to": "route", "name": None, "route": "/console/login"},
                id="another route of the site",
            ),
            pytest.param(
                design_link("back to the site", "app.example.com", "/?from=cancel"),
                page_link("back to the site", "/"),
                "differs",
                {"to": "route", "name": None, "route": "/?from=cancel"},
                SITE_HOME,
                id="a route is compared exactly, query included",
            ),
            pytest.param(
                design_link("docs", "github.com", "/acme/tool"),
                page_external("docs", "github.com"),
                "same",
                {"to": "external", "name": "github.com", "route": None},
                {"to": "external", "name": "github.com", "route": None},
                id="another site is compared by host only",
            ),
            pytest.param(
                design_link("docs", "github.com", "/"),
                page_external("docs", "gitlab.com"),
                "differs",
                {"to": "external", "name": "github.com", "route": None},
                {"to": "external", "name": "gitlab.com", "route": None},
                id="another host",
            ),
            pytest.param(
                design_link("back to the site", "example.com", "/"),
                page_link("back to the site", "/"),
                "differs",
                {"to": "external", "name": "example.com", "route": None},
                SITE_HOME,
                id="a host the config does not list is another site, never an app route",
            ),
            pytest.param(
                design_link("back to the site", "app.example.com", "/"),
                page_button("back to the site"),
                "differs",
                SITE_HOME,
                {"to": "action", "name": None, "route": None},
                id="a design link that is a button on the page",
            ),
        ],
    )
    def test_each_pairing_is_classified(self, design, page, result, design_dest, page_dest):
        """A read design link against each kind of page item."""
        out = judge_nav([design], [page])
        assert out["verdict"] == "match" and out["findings"] == []
        (entry,) = out["navigation"]["items"]
        assert entry == {"label": design["label"], "result": result, "design": design_dest, "page": page_dest}

    def test_a_design_only_link_is_listed(self):
        """A read design link with no item of that label on the page is design only."""
        (entry,) = judge_nav([design_link("pricing", "app.example.com", "/pricing")], [])["navigation"]["items"]
        assert entry == {
            "label": "pricing",
            "result": "only_design",
            "design": {"to": "route", "name": None, "route": "/pricing"},
            "page": None,
        }

    def test_a_label_that_is_read_once_and_clicked_once_is_not_guessed(self):
        """Two design items of one label, a link and a click, name two destinations: unmapped."""
        out = judge_nav(
            [design_link("tokens", "app.example.com", "/console/tokens"), nav_click("tokens", fp("b"))],
            [page_link("tokens", "/console/tokens")],
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "unmapped"

    def test_an_expected_entry_still_matches_a_read_link_line(self):
        """The expected-clicks key is label and side, whatever kind of design item made the line."""
        screen = {**OVERVIEW, "expected_clicks": [{"label": "pricing", "side": "design", "reason": "r"}]}
        overview = with_navigation("overview", nav_data([design_link("pricing", "app.example.com", "/pricing")], []))
        context = dc.navigation_context([screen], by_address(overview), site_hosts=SITE_HOSTS)
        assert "navigation" not in dc.judge_screen(screen, overview, DEFAULTS, context)

    @pytest.mark.parametrize(
        "item",
        [
            pytest.param(design_link("a", "app.example.com", "/", kind="button"), id="a read item that is not a link"),
            pytest.param({**design_link("a", "app.example.com", "/"), "landing": fp("b")}, id="a read item with a landing"),
            pytest.param(design_link("a", "Orrial.dev", "/"), id="a host that is not lower case"),
            pytest.param(design_link("a", "[::1]", "/"), id="a host with brackets"),
            pytest.param(design_link("a", "app.example.com", "pricing"), id="a path without a leading slash"),
            pytest.param(design_link("a", "app.example.com", "//evil.example/"), id="a path that is another site"),
            pytest.param({"label": "a", "kind": "link", "host": "app.example.com"}, id="a host without a path"),
            pytest.param({"label": "a", "kind": "link", "path": "/"}, id="a path without a host"),
            pytest.param({**design_file_link("a", "A.dc.html"), "landing": fp("b")}, id="a file item with a landing"),
            pytest.param(
                {**design_file_link("a", "A.dc.html"), "host": "app.example.com", "path": "/"},
                id="a file item with a host",
            ),
            pytest.param(design_file_link("a", "A.dc.html", kind="button"), id="a file item that is not a link"),
            pytest.param(design_file_link("a", ""), id="an empty file"),
            pytest.param(design_file_link("a", "sub/A.dc.html"), id="a file with a slash"),
            pytest.param(design_file_link("a", "A dc.html"), id="a file with whitespace"),
            pytest.param(design_file_link("a", "A\x00"), id="a file with a control character"),
            pytest.param(design_file_link("a", "A\x7f"), id="a file with a delete character"),
            pytest.param(design_file_link("a", "A" * 201), id="a file over the cap"),
        ],
    )
    def test_a_malformed_read_link_is_that_screens_error(self, item):
        """A read design item must be a link with a plain host and an app-shaped path, and no landing."""
        out = judge_nav([item], [])
        assert out["verdict"] == "error" and "navigation" in out["reason"]

    def test_a_page_item_carrying_a_file_is_that_screens_error(self):
        """A page item knows routes and hosts only; a file key on it is a producer fault (DC-35)."""
        out = judge_nav([], [{**page_link("a", "/x"), "file": "A.dc.html"}])
        assert out["verdict"] == "error" and "navigation" in out["reason"]


def file_judge_nav(design_items, page_items, screens=(), expected_clicks=None):
    """Judge Overview's navigation with file declarations in the context (DC-35).

    Args:
        design_items: Overview's design items.
        page_items: Overview's page items.
        screens: Further map screens whose declarations join the context; Overview declares its own file.
        expected_clicks: The screen's expected-clicks entries, or ``None`` for none.

    Returns:
        The judged Overview result.
    """
    screen = {**OVERVIEW, "design_file": "Overview.dc.html"}
    if expected_clicks is not None:
        screen["expected_clicks"] = expected_clicks
    overview = with_navigation("overview", nav_data(design_items, page_items))
    tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
    listed = [screen, TOKENS, *screens]
    context = dc.navigation_context(listed, by_address(overview, tokens), site_hosts=SITE_HOSTS)
    return dc.judge_screen(screen, overview, DEFAULTS, context)


TOKENS_DECLARED = {**TOKENS, "design_file": "Tokens.dc.html"}
OVERVIEW_FILE = {"to": "screen", "name": "Overview", "route": "/console"}


class TestDesignFileLinks:
    """A design link to a file of the export resolves through the map's declaration (DC-35)."""

    def test_the_own_file_link_matches_the_page_link_to_itself(self):
        """The design's current menu item links to the screen's own file: the page links to itself, so same."""
        out = file_judge_nav([design_file_link("overview", "Overview.dc.html")], [page_link("overview", "/console")])
        (entry,) = out["navigation"]["items"]
        assert entry == {
            "label": "overview",
            "result": "same",
            "design": OVERVIEW_FILE,
            "page": {"to": "route", "name": "Overview", "route": "/console"},
        }

    def test_a_declared_file_matches_the_page_link_to_its_screen(self):
        """A file the map declares resolves to that screen, and the page link to its route makes the line same."""
        out = file_judge_nav(
            [design_file_link("tokens", "Tokens.dc.html")], [page_link("tokens", "/console/tokens")], (TOKENS_DECLARED,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry == {
            "label": "tokens",
            "result": "same",
            "design": {"to": "screen", "name": "Tokens", "route": "/console/tokens"},
            "page": {"to": "route", "name": "Tokens", "route": "/console/tokens"},
        }

    def test_a_declared_file_against_another_route_differs(self):
        """The file resolves to Tokens, the page link goes elsewhere: a difference."""
        out = file_judge_nav(
            [design_file_link("tokens", "Tokens.dc.html")], [page_link("tokens", "/console/usage")], (TOKENS_DECLARED,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "differs"
        assert entry["design"] == {"to": "screen", "name": "Tokens", "route": "/console/tokens"}

    def test_an_undeclared_file_is_unmapped(self):
        """A file no screen declares names nothing: the line is advisory, never a difference."""
        out = file_judge_nav([design_file_link("pricing", "Pricing.dc.html")], [])
        (entry,) = out["navigation"]["items"]
        assert entry == {
            "label": "pricing",
            "result": "only_design",
            "design": {"to": "unmapped", "name": None, "route": None},
            "page": None,
        }

    def test_a_file_item_against_a_page_button_differs(self):
        """A file that resolves to a screen against a page button of the same label is a difference."""
        out = file_judge_nav(
            [design_file_link("tokens", "Tokens.dc.html")], [page_button("tokens")], (TOKENS_DECLARED,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "differs"

    def test_one_label_naming_two_files_is_not_guessed(self):
        """Two file items of one label name two destinations: unmapped."""
        usage = {**TOKENS, "title": "Usage", "design_file": "Usage.dc.html"}
        out = file_judge_nav(
            [design_file_link("menu", "Tokens.dc.html"), design_file_link("menu", "Usage.dc.html")],
            [page_link("menu", "/console/tokens")],
            (TOKENS_DECLARED, usage),
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "unmapped"

    def test_one_file_declared_by_screens_of_one_route_is_one_entry(self):
        """The state screens of one page share the file and the route: one entry serves them all."""
        state = {
            **routed_screen("overview_state", "/console", "Overview"),
            "state": [{"click": "Quota reached"}],
            "design_file": "Overview.dc.html",
        }
        out = file_judge_nav(
            [design_file_link("overview", "Overview.dc.html")], [page_link("overview", "/console")], (state,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same" and entry["design"] == OVERVIEW_FILE

    def test_one_file_declared_by_screens_of_one_route_with_two_titles_names_no_title(self):
        """Titles that differ on one route follow the routes rule: the destination carries no title."""
        quota = {
            **routed_screen("overview_quota", "/console", "Overview with quota reached"),
            "design_file": "Overview.dc.html",
        }
        out = file_judge_nav(
            [design_file_link("overview", "Overview.dc.html")],
            [page_link("overview", "/console")],
            (quota,),
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same"
        assert entry["design"] == {"to": "screen", "name": None, "route": "/console"}
        assert entry["page"] == {"to": "route", "name": "Overview", "route": "/console"}

    def test_one_file_declared_by_screens_of_different_routes_names_nothing(self):
        """Two screens claim the file for different routes: it names nothing, so the line is unmapped."""
        other = {**TOKENS, "design_file": "Overview.dc.html"}
        out = file_judge_nav(
            [design_file_link("overview", "Overview.dc.html")], [page_link("overview", "/console")], (other,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "unmapped" and entry["design"] == {"to": "unmapped", "name": None, "route": None}

    def test_routes_that_differ_only_by_a_query_name_nothing(self):
        """A query makes a different route, so a file claimed for both routes names nothing (DC-35)."""
        other = {**TOKENS, "route": "/console/tokens?ref=docs", "design_file": "Overview.dc.html"}
        out = file_judge_nav(
            [design_file_link("overview", "Overview.dc.html")], [page_link("overview", "/console")], (other,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "unmapped"

    def test_a_declaration_on_a_switched_off_screen_still_resolves(self):
        """The declaration is map knowledge: a navigation-off screen's file still names its route."""
        off = {**TOKENS_DECLARED, "navigation": False}
        out = file_judge_nav(
            [design_file_link("tokens", "Tokens.dc.html")], [page_link("tokens", "/console/tokens")], (off,)
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same"
        assert entry["design"] == {"to": "screen", "name": "Tokens", "route": "/console/tokens"}

    def test_the_context_builds_the_file_table_from_the_map_alone(self):
        """Declarations join the table whatever the run measured or switched off."""
        off = {**TOKENS_DECLARED, "navigation": False}
        context = dc.navigation_context([OVERVIEW, off], {})
        assert context["design_files"] == {"Tokens.dc.html": ("/console/tokens", "Tokens")}
        doubled = [{**OVERVIEW, "design_file": "Same.dc.html"}, {**TOKENS, "design_file": "Same.dc.html"}]
        assert dc.navigation_context(doubled, {})["design_files"]["Same.dc.html"] is None

    def test_the_single_screen_fallback_resolves_only_its_own_declaration(self):
        """Without a run-wide context, another screen's declaration is unknown, so the line is unmapped."""
        overview = with_navigation("overview", nav_data([design_file_link("tokens", "Tokens.dc.html")], []))
        out = dc.judge_screen(OVERVIEW, overview, DEFAULTS)
        (entry,) = out["navigation"]["items"]
        assert entry["design"] == {"to": "unmapped", "name": None, "route": None}

    def test_the_single_screen_fallback_still_resolves_the_own_declaration(self):
        """The fallback builds the context from the screen itself, so its own declared file resolves."""
        screen = {**OVERVIEW, "design_file": "Overview.dc.html"}
        overview = with_navigation(
            "overview",
            nav_data([design_file_link("overview", "Overview.dc.html")], [page_link("overview", "/console")]),
        )
        out = dc.judge_screen(screen, overview, DEFAULTS)
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "same" and entry["design"] == OVERVIEW_FILE

    def test_a_declaration_moves_a_pinned_line_back_into_the_record(self):
        """A recorded file item's side is ``both``, so a ``(label, page)`` pin for the label stops filtering it."""
        pin = [
            {"label": "tokens", "side": "page", "reason": "the design's menu links to files the engine cannot follow"}
        ]
        screen = {**OVERVIEW, "expected_clicks": pin}
        overview = with_navigation(
            "overview",
            nav_data([design_file_link("tokens", "Tokens.dc.html")], [page_link("tokens", "/console/tokens")]),
        )
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        # No declaration yet: the file names nothing, the line reads unmapped — the pin does not filter it.
        context = dc.navigation_context([screen, TOKENS], by_address(overview, tokens))
        (entry,) = dc.judge_screen(screen, overview, DEFAULTS, context)["navigation"]["items"]
        assert entry["result"] == "unmapped"
        # Declared: the file resolves to Tokens, so the same line reads same.
        declared = {**TOKENS, "design_file": "Tokens.dc.html"}
        context = dc.navigation_context([screen, declared], by_address(overview, tokens))
        (entry,) = dc.judge_screen(screen, overview, DEFAULTS, context)["navigation"]["items"]
        assert entry["result"] == "same"


class TestNavigationRun:
    """The whole run: one screen's click is resolved by another screen's own measurement (KAN-279)."""

    def test_a_landing_is_resolved_against_every_screen_of_the_project(self, run):
        """Overview's click on Tokens matches the state Tokens measured, and a wrong link is reported."""
        overview = with_navigation(
            "overview",
            nav_data(
                [nav_click("tokens", fp("b")), nav_click("billing", fp("c"))],
                [page_link("tokens", "/console/tokens"), page_link("billing", "/console/usage")],
            ),
        )
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        billing = with_navigation("billing", nav_data([], [], here=fp("c")))
        billing_screen = routed_screen("billing", "/console/billing", "Billing")
        code, out = run(
            screen_map(OVERVIEW, TOKENS, billing_screen),
            measurement("chromium-desktop", overview, tokens, billing),
        )
        assert code == 0
        report = fidelity_screens(out)
        results = {screen["title"]: screen for screen in report}
        assert [entry["result"] for entry in results["Overview"]["navigation"]["items"]] == ["differs", "same"]
        assert "navigation" not in results["Tokens"]
        assert {screen["verdict"] for screen in report} == {"match"}

    def test_a_malformed_record_is_one_screens_error_and_the_run_still_exits_zero(self, run):
        """Hostile navigation in one screen never stops the judge or reddens the job."""
        bad = nav_data([], [])
        bad["design"]["items"] = "x"
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        code, out = run(
            screen_map(OVERVIEW, TOKENS), measurement("chromium-desktop", with_navigation("overview", bad), tokens)
        )
        assert code == 0
        verdicts = {s["title"]: s["verdict"] for s in fidelity_screens(out)}
        assert verdicts == {"Overview": "error", "Tokens": "match"}


class TestNavigationSwitch:
    """The screen-level switch ``navigation: false`` (KAN-279), for a design that carries state across clicks."""

    def test_the_loader_accepts_false(self, tmp_path):
        """Only the literal false is accepted."""
        screen = marked_screen()
        screen["navigation"] = False
        write(tmp_path / "map.json", screen_map(screen))
        assert dc.load_map(tmp_path / "map.json")["screens"]

    @pytest.mark.parametrize("value", [True, None, 0, 1, "false", "no"])
    def test_the_loader_refuses_any_other_spelling(self, tmp_path, value):
        """Spelling the default, or anything but false, is refused, naming the key."""
        screen = marked_screen()
        screen["navigation"] = value
        write(tmp_path / "map.json", screen_map(screen))
        with pytest.raises(dc.InputError, match="navigation"):
            dc.load_map(tmp_path / "map.json")


def judge_expected(entries, design_items, page_items):
    """Judge the Overview screen's navigation with an ``expected_clicks`` list on it (KAN-299).

    Args:
        entries: The screen's ``expected_clicks`` list.
        design_items: The clicked design items of Overview.
        page_items: The page's items of Overview.

    Returns:
        The judged Overview result.
    """
    screen = {**OVERVIEW, "expected_clicks": entries}
    overview = with_navigation("overview", nav_data(design_items, page_items))
    tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
    context = dc.navigation_context([screen, TOKENS], by_address(overview, tokens))
    return dc.judge_screen(screen, overview, DEFAULTS, context)


def expect(label, side, reason="Approved by the owner."):
    """Build one ``expected_clicks`` entry (KAN-299).

    Args:
        label: The normalised label.
        side: ``design``, ``page`` or ``both``.
        reason: Why the difference is not a fault.

    Returns:
        The entry as the map writes it.
    """
    return {"label": label, "side": side, "reason": reason}


# One line of each kind the report can carry: where the design goes (unlisted screen c, or nowhere), what the page has.
ONLY_DESIGN = ("reveal", [nav_click("reveal", fp("c"))], [])
ONLY_PAGE = ("delete account", [], [page_link("delete account", "/console/account/delete")])
DIFFERS = ("manage in stripe", [nav_click("manage in stripe", fp("a"))], [page_link("manage in stripe", "/stripe")])
UNMAPPED = ("try again", [nav_click("try again", fp("c"))], [page_button("try again")])


class TestExpectedClicks:
    """Expected clicks (KAN-299): a recorded line is left out, everything else is still reported."""

    @pytest.mark.parametrize(
        ("line", "side"),
        [
            pytest.param(ONLY_DESIGN, "design", id="only in the design"),
            pytest.param(ONLY_PAGE, "page", id="only on the page"),
            pytest.param(DIFFERS, "both", id="a different destination"),
            pytest.param(UNMAPPED, "both", id="a landing the map does not list"),
        ],
    )
    def test_a_recorded_line_disappears(self, line, side):
        """An entry with the line's label and side removes it; with nothing left there is no record at all."""
        label, design, page = line
        assert "navigation" not in judge_expected([expect(label, side)], design, page)

    @pytest.mark.parametrize("line", [ONLY_DESIGN, ONLY_PAGE, DIFFERS, UNMAPPED])
    def test_without_the_entry_the_line_is_reported(self, line):
        """The same measurement without an entry still reports its line (the entry is what hides it)."""
        label, design, page = line
        items = judge_expected([expect("something else", "design")], design, page)["navigation"]["items"]
        assert [item["label"] for item in items] == [label]

    @pytest.mark.parametrize(
        ("line", "wrong_sides"),
        [
            pytest.param(ONLY_DESIGN, ["page", "both"], id="only in the design"),
            pytest.param(ONLY_PAGE, ["design", "both"], id="only on the page"),
            pytest.param(DIFFERS, ["design", "page"], id="a different destination"),
            pytest.param(UNMAPPED, ["design", "page"], id="a landing the map does not list"),
        ],
    )
    def test_the_side_is_part_of_the_match(self, line, wrong_sides):
        """An entry with the right label and another side hides nothing: the situation changed, so it must show."""
        label, design, page = line
        for side in wrong_sides:
            items = judge_expected([expect(label, side)], design, page)["navigation"]["items"]
            assert [item["label"] for item in items] == [label], side

    def test_only_the_recorded_lines_go_and_the_rest_keep_their_order(self):
        """Three lines, the middle one recorded: the other two stay, differences first as before."""
        design = [*ONLY_DESIGN[1], *ONLY_PAGE[1], *DIFFERS[1]]
        page = [*ONLY_DESIGN[2], *ONLY_PAGE[2], *DIFFERS[2]]
        record = judge_expected([expect("manage in stripe", "both")], design, page)["navigation"]
        assert [(item["label"], item["result"]) for item in record["items"]] == [
            ("reveal", "only_design"),
            ("delete account", "only_page"),
        ]
        assert record["more"] == 0

    def test_the_cap_count_is_taken_after_the_entries(self):
        """A recorded line does not count towards the shown limit or the "and N more" figure."""
        names = [f"{a}{b}" for a in "abcdefgh" for b in "abcdefgh"]
        # 40 lines only in the design and 30 only on the page: 70 lines, 10 past the shown limit.
        design = [nav_click(name, fp("c")) for name in names[:40]]
        page = [page_link(name + "z", f"/p/{index}") for index, name in enumerate(names[:30])]
        without = judge_expected([expect("zz", "design")], design, page)["navigation"]
        recorded = judge_expected([expect(design[0]["label"], "design")], design, page)["navigation"]
        assert (len(without["items"]), without["more"]) == (dc.MAX_SHOWN_NAV, 10)
        assert (len(recorded["items"]), recorded["more"]) == (dc.MAX_SHOWN_NAV, 9)

    def test_a_truncated_collection_keeps_the_record_even_when_every_line_is_recorded(self):
        """Lines dropped by the collection cap are still stated, so the record stays."""
        label, design, page = ONLY_DESIGN
        overview = with_navigation("overview", nav_data(design, page, design_truncated=2))
        screen = {**OVERVIEW, "expected_clicks": [expect(label, "design")]}
        context = dc.navigation_context([screen], by_address(overview))
        result = dc.judge_screen(screen, overview, DEFAULTS, context)
        assert result["navigation"] == {"items": [], "more": 0, "design_truncated": 2, "app_truncated": 0}

    def test_a_whole_run_writes_only_the_unrecorded_lines(self, run):
        """Through the command line: the report file keeps the unrecorded line and not the recorded one."""
        design = [*ONLY_DESIGN[1], *ONLY_PAGE[1]]
        page = [*ONLY_DESIGN[2], *ONLY_PAGE[2]]
        screen = {**OVERVIEW, "expected_clicks": [expect("reveal", "design")]}
        overview = with_navigation("overview", nav_data(design, page))
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        code, out = run(screen_map(screen, TOKENS), measurement("chromium-desktop", overview, tokens))
        assert code == 0
        report = fidelity_screens(out)
        results = {s["title"]: s for s in report}
        assert [item["label"] for item in results["Overview"]["navigation"]["items"]] == ["delete account"]

    @pytest.mark.parametrize("side", ["design", "page", "both"])
    def test_a_line_that_is_the_same_on_both_sides_is_never_hidden(self, side):
        """``same`` is no difference and has no side: an entry of any side leaves it in the matches."""
        design, page = [nav_click("overview", fp("a"))], [page_link("overview", "/console")]
        items = judge_expected([expect("overview", side)], design, page)["navigation"]["items"]
        assert [(item["label"], item["result"]) for item in items] == [("overview", "same")]

    def test_a_screen_without_the_key_is_judged_as_before(self):
        """The key is optional: a screen without it reports every line."""
        label, design, page = ONLY_DESIGN
        result = judge_nav(design, page)
        assert [item["label"] for item in result["navigation"]["items"]] == [label]


class TestExpectedClicksKey:
    """The map key ``expected_clicks`` (KAN-299): the loader refuses anything that could hide the wrong thing."""

    def _load(self, tmp_path, value, **screen_keys):
        """Write a one-screen map carrying ``expected_clicks`` and load it.

        Args:
            tmp_path: The test's folder.
            value: The ``expected_clicks`` value.
            **screen_keys: Further keys to set on the screen.

        Returns:
            The loaded map.
        """
        screen = marked_screen()
        screen["expected_clicks"] = value
        screen.update(screen_keys)
        write(tmp_path / "map.json", screen_map(screen))
        return dc.load_map(tmp_path / "map.json")

    def test_the_loader_accepts_a_sound_list(self, tmp_path):
        """A list of well-formed entries loads."""
        loaded = self._load(tmp_path, [expect("reveal", "design"), expect("delete account", "page")])
        assert len(loaded["screens"][0]["expected_clicks"]) == 2

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param([], id="an empty list"),
            pytest.param(None, id="null"),
            pytest.param({"reveal": "design"}, id="an object"),
            pytest.param(["reveal"], id="an entry that is not an object"),
            pytest.param([{"label": "reveal", "side": "design"}], id="a missing reason"),
            pytest.param([{"label": "reveal", "reason": "r"}], id="a missing side"),
            pytest.param([{"side": "design", "reason": "r"}], id="a missing label"),
            pytest.param([{**expect("reveal", "design"), "wildcard": "*"}], id="an extra key"),
            pytest.param([expect("", "design")], id="an empty label"),
            pytest.param([expect("Delete account", "page")], id="a label with capitals"),
            pytest.param([expect("delete  account", "page")], id="a label with a double space"),
            pytest.param([expect("step 2", "page")], id="a label with a digit"),
            pytest.param([expect("x" * (dc.MAX_TEXT_LEN + 1), "design")], id="a label past the text limit"),
            pytest.param([expect(3, "design")], id="a label that is not text"),
            pytest.param([expect("reveal", "other")], id="an unknown side"),
            pytest.param([expect("reveal", "Design")], id="a side in the wrong case"),
            pytest.param([expect("reveal", "design", "")], id="an empty reason"),
            pytest.param([expect("reveal", "design", "   ")], id="a blank reason"),
            pytest.param([expect("reveal", "design", None)], id="a reason that is not text"),
            pytest.param([expect("reveal", "design", "r" * 201)], id="a reason past 200 characters"),
            pytest.param([expect("reveal", "design"), expect("reveal", "both")], id="a label used twice"),
        ],
    )
    def test_the_loader_refuses_a_malformed_list(self, tmp_path, value):
        """Each malformed list is refused, naming the key."""
        with pytest.raises(dc.InputError, match="expected_clicks"):
            self._load(tmp_path, value)

    @pytest.mark.parametrize(
        "screen_keys",
        [
            pytest.param({"navigation": False}, id="navigation off"),
            pytest.param({"marked": False}, id="a screen that is not marked"),
            pytest.param({"no_counterpart": "none"}, id="a screen with no real page"),
        ],
    )
    def test_the_loader_refuses_entries_on_a_screen_that_has_no_clicks_check(self, tmp_path, screen_keys):
        """Nothing could match an entry there, so it is a map error and not a silent no-op."""
        with pytest.raises(dc.InputError, match="expected_clicks"):
            self._load(tmp_path, [expect("reveal", "design")], **screen_keys)


def never(name="footer_plan_line", label="Footer plan line", reason="It holds real values, so it is not compared."):
    """Build one ``never_compared`` entry.

    Args:
        name: The entry's id.
        label: The display label.
        reason: Why it is not compared.

    Returns:
        The entry as the map stores it.
    """
    return {"name": name, "label": label, "reason": reason}


class TestNeverComparedKey:
    """The map key ``never_compared`` (KAN-332): what the comparison deliberately does not look at."""

    def _load(self, tmp_path, value):
        """Write a one-screen map with the given list and load it.

        Args:
            tmp_path: The test's temporary folder.
            value: The ``never_compared`` value, or the string ``"absent"`` to leave the key out.

        Returns:
            The loaded map.
        """
        body = screen_map(marked_screen())
        if value != "absent":
            body["never_compared"] = value
        write(tmp_path / "map.json", body)
        return dc.load_map(tmp_path / "map.json")

    def test_the_key_is_optional(self, tmp_path):
        """A map without the key loads."""
        assert "never_compared" not in self._load(tmp_path, "absent")

    def test_an_empty_list_loads(self, tmp_path):
        """Schema 2 requires the key, so a project with nothing left out writes an empty list."""
        assert self._load(tmp_path, [])["never_compared"] == []

    def test_a_well_formed_list_loads(self, tmp_path):
        """Two entries with a name, a label and a reason load."""
        listed = [never(), never("top_bar_subtitle", "Top bar subtitle")]
        assert self._load(tmp_path, listed)["never_compared"] == listed

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param({"name": "a"}, id="not a list"),
            pytest.param(["footer_plan_line"], id="an entry that is not an object"),
            pytest.param([{"name": "a", "label": "A"}], id="a missing reason"),
            pytest.param([{**never(), "extra": 1}], id="an extra key"),
            pytest.param([never(name="Footer")], id="a name with a capital"),
            pytest.param([never(name="footer plan")], id="a name with a space"),
            pytest.param([never(name="")], id="an empty name"),
            pytest.param([never(label="")], id="an empty label"),
            pytest.param([never(label="x" * (dc.MAX_TEXT_LEN + 1))], id="a label past the text limit"),
            pytest.param([never(label="Plan <b>")], id="a label with markup"),
            pytest.param([never(reason="")], id="an empty reason"),
            pytest.param([never(reason="   ")], id="a blank reason"),
            pytest.param([never(reason=None)], id="a reason that is not text"),
            pytest.param([never(reason="r" * (dc.MAX_REASON_LEN + 1))], id="a reason past the limit"),
            pytest.param([never(), never()], id="a name used twice"),
        ],
    )
    def test_the_loader_refuses_a_malformed_list(self, tmp_path, value):
        """Each malformed list is refused, naming the key."""
        with pytest.raises(dc.InputError, match="never_compared"):
            self._load(tmp_path, value)


class TestNavScopeKey:
    """The screen key ``nav_scope`` (KAN-279): one selector for the design's product area."""

    def test_the_loader_accepts_a_selector_string(self, tmp_path):
        """A non-empty string is accepted."""
        screen = marked_screen()
        screen["nav_scope"] = "#dc-root > div"
        write(tmp_path / "map.json", screen_map(screen))
        assert dc.load_map(tmp_path / "map.json")["screens"]

    @pytest.mark.parametrize("value", ["", "   ", None, 1, True, ["a"], {"a": 1}])
    def test_the_loader_refuses_anything_else(self, tmp_path, value):
        """An empty, blank or non-string scope is refused, naming the key."""
        screen = marked_screen()
        screen["nav_scope"] = value
        write(tmp_path / "map.json", screen_map(screen))
        with pytest.raises(dc.InputError, match="nav_scope"):
            dc.load_map(tmp_path / "map.json")


class TestMain:
    """The command line: files written, exit codes, summary counts."""

    def test_exit_zero_and_files_written_for_a_clean_run(self, run):
        """Exit zero and files written for a clean run."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        assert fidelity_screens(out)[0]["verdict"] == "match"
        assert read(out / "fidelity.json")["findings"] == 0

    def test_differences_still_exit_zero(self, run):
        """Differences still exit zero."""
        screen = measured_screen()
        screen["app"] = {"regions": {"sidebar": measured(box(w=900))}}
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", screen))
        assert code == 0
        assert read(out / "fidelity.json")["findings"] == 1

    def test_an_empty_measure_folder_writes_the_contract_and_nothing_else(self, run, tmp_path):
        """An empty measure folder writes the contract and no other file (AC-F1.2, AC-F2.1)."""
        code, out = run(screen_map(marked_screen()))
        assert code == 0
        assert read(out / "fidelity.json")["projects"] == []
        assert reports(out) == ["fidelity.json"]

    def test_a_missing_measure_folder_means_the_spec_did_not_run_and_is_not_exit_two(self, tmp_path):
        """A missing measure folder means the spec did not run and is not exit two."""
        write(tmp_path / "map.json", screen_map(marked_screen()))
        code = dc.run(tmp_path / "map.json", tmp_path / "nope", tmp_path / "out", projects=PROJECTS)
        assert code == 0
        summary = read(tmp_path / "out" / "fidelity.json")
        assert summary["projects"] == [] and summary["measure_dir_found"] is False

    def test_the_summary_names_the_expected_projects_that_left_no_measurement(self, run):
        """The summary names the expected projects that left no measurement."""
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        summary = read(out / "fidelity.json")
        assert summary["projects_missing"] == ["firefox-desktop", "webkit-desktop", "iphone", "pixel"]

    def test_the_summary_states_the_lowest_and_highest_coverage_of_the_screens(self, run, capsys):
        """Per screen the lower side and the lowest browser; then the range over the screens (KAN-332)."""

        def screen_in(sid, design_height, app_height):
            """Build a screen whose two sides have pages of the given heights (a 4800 px region on each)."""
            body = measured_screen(sid=sid, blocks=[])
            body["design"]["page_box"] = {"w": 1000, "h": design_height}
            body["app"]["page_box"] = {"w": 1000, "h": app_height}
            return body

        # Screen a: 0.6 in Chromium on both sides, 2.4 in Firefox, so 0.6. Screen b: design 2.4, page 1.2, so 1.2.
        chromium = measurement("chromium-desktop", screen_in("a", 800, 800), screen_in("b", 200, 400))
        firefox = measurement("firefox-desktop", screen_in("a", 200, 200), screen_in("b", 200, 400))
        _code, out = run(screen_map(marked_screen("a"), marked_screen("b")), chromium, firefox)
        assert read(out / "fidelity.json")["coverage"] == {"lowest": 0.6, "highest": 1.2}
        assert "regions cover 0.6% to 1.2% of each screen" in capsys.readouterr().err

    def test_without_any_blocks_record_the_coverage_is_unknown_not_zero(self, run, capsys):
        """No screen carries a blocks record (an older producer): the summary says null and the line stays quiet."""
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert read(out / "fidelity.json")["coverage"] is None
        assert "cover" not in capsys.readouterr().err

    def test_a_screen_nobody_compared_does_not_count_towards_the_coverage(self, run):
        """A skipped screen has no record, so it cannot lower the coverage figure."""
        skipped = {"title": "Overview", "status": "skipped", "reason": "no phone"}
        _code, out = run(screen_map(marked_screen()), measurement("iphone", skipped))
        assert read(out / "fidelity.json")["coverage"] is None

    def test_the_numbers_never_change_a_verdict(self):
        """Low coverage, 50 unlisted blocks and a 500 px taller page are still a match (owner decision, KAN-332)."""
        many = [box(10 + 70 * (n % 10), 300 + 70 * (n // 10), 60, 60) for n in range(50)]  # distinct, so none merge
        screen = measured_screen(blocks=many, page_box={"w": 1000, "h": 800})
        screen["app"]["page_box"] = {"w": 1000, "h": 1300}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "match" and out["findings"] == []
        assert len(out["blocks"]["app"]["unlisted"]) == 50 and out["blocks"]["app"]["page_height"] == 1300.0

    def test_no_project_is_missing_when_all_five_measured(self, run):
        """No configured browser is missing when every one measured."""
        measures = [measurement(name, measured_screen()) for name in PROJECTS]
        _code, out = run(screen_map(marked_screen()), *measures)
        assert read(out / "fidelity.json")["projects_missing"] == []

    def test_a_missing_map_is_exit_two(self, tmp_path):
        """A missing map is exit two."""
        (tmp_path / "m").mkdir()
        code = dc.run(tmp_path / "nope.json", tmp_path / "m", tmp_path / "out", projects=PROJECTS)
        assert code == 2

    def test_a_map_with_the_wrong_schema_is_exit_two(self, run):
        """A map with the wrong schema is exit two."""
        code, _ = run({"schema": 99, "defaults": DEFAULTS, "screens": []})
        assert code == 2

    def test_a_measurement_with_the_wrong_schema_is_exit_two(self, run):
        """A measurement with the wrong schema is exit two."""
        code, _ = run(screen_map(marked_screen()), {"schema": 99, "project": "p", "screens": []})
        assert code == 2

    def test_a_measurement_that_is_not_json_is_exit_two(self, run, tmp_path):
        """A measurement that is not json is exit two."""
        write(tmp_path / "map.json", screen_map(marked_screen()))
        (tmp_path / "measure").mkdir()
        (tmp_path / "measure" / "x.measure.json").write_text("{not json", encoding="utf-8")
        code = dc.run(tmp_path / "map.json", tmp_path / "measure", tmp_path / "out", projects=PROJECTS)
        assert code == 2

    def test_two_files_for_the_same_project_are_exit_two(self, run):
        """Two files for the same project are exit two."""
        body = measurement("chromium-desktop", measured_screen())
        code, _ = run(screen_map(marked_screen()), body, body)
        assert code == 2

    @pytest.mark.parametrize("name", ["../escape", "a/b", "", "x" * 65, "has space"])
    def test_an_unsafe_project_name_is_exit_two(self, run, name):
        """An unsafe project name is exit two."""
        code, _ = run(screen_map(marked_screen()), measurement(name, measured_screen()))
        assert code == 2

    def test_summary_counts_the_map_by_status(self, run):
        """Summary counts the map by status."""
        unmarked = {"title": "Tokens", "marked": False, "route": "/console/tokens"}
        orphan = {"title": "Plan", "marked": False, "no_counterpart": "no change-plan page yet"}
        code, out = run(
            screen_map(marked_screen(), unmarked, unmarked | {"title": "Usage"}, orphan),
            measurement("chromium-desktop", measured_screen()),
        )
        assert code == 0
        counts = read(out / "fidelity.json")["status_counts"]
        assert counts == {"marked": 1, "not_marked": 2, "no_counterpart": 1}

    def test_summary_counts_compared_skipped_and_errors_across_projects(self, run):
        """Summary counts compared skipped and errors across projects."""
        ok = measurement("chromium-desktop", measured_screen())
        phone = measurement("iphone", {"title": "Overview", "status": "skipped", "reason": "design has no phone layout"})
        missing = measurement("firefox-desktop")
        code, out = run(screen_map(marked_screen()), ok, phone, missing)
        assert code == 0
        summary = read(out / "fidelity.json")
        assert (summary["compared"], summary["not_compared"], summary["errors"]) == (1, 1, 1)
        assert summary["projects"] == ["chromium-desktop", "firefox-desktop", "iphone"]

    def test_every_screen_the_map_marks_appears_in_every_project_file(self, run):
        """Every screen the map marks appears in every project file."""
        second = marked_screen("signin") | {"route": "/console/login"}
        code, out = run(screen_map(marked_screen(), second), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        verdicts = {s["title"]: s["verdict"] for s in fidelity_screens(out)}
        assert verdicts == {"Overview": "match", "signin": "error"}

    def test_a_screen_measured_but_not_in_the_map_is_ignored(self, run):
        """A screen measured but not in the map is ignored."""
        code, out = run(
            screen_map(marked_screen()), measurement("chromium-desktop", measured_screen(), measured_screen("ghost"))
        )
        assert code == 0
        assert [s["title"] for s in fidelity_screens(out)] == ["Overview"]

    def test_the_out_dir_is_created_even_with_no_input_files(self, run):
        """The out dir is created even with no input files."""
        code, out = run(screen_map(marked_screen()))
        assert code == 0 and out.is_dir()


# ---------------------------------------------------------------------------
# Schema 2 and the config (DC-14, M3c)
# ---------------------------------------------------------------------------

LOADING = [{"select": "Loading"}]


def with_state(entry, state=LOADING):
    """Give a map screen or a measured screen a within-page state.

    Args:
        entry: The screen.
        state: The state steps.

    Returns:
        A copy of the screen carrying ``state``.
    """
    return {**entry, "state": state}


def wide(sid="overview"):
    """Build a measured screen whose page region is much wider than the design's.

    Args:
        sid: The screen's short id.

    Returns:
        The measured screen.
    """
    screen = measured_screen(sid)
    screen["app"] = {"regions": {"sidebar": measured(box(w=900))}}
    return screen


def absent(sid="overview", side="design", region="sidebar"):
    """Build a measured screen where one side's selector matched nothing.

    Args:
        sid: The screen's short id.
        side: ``design`` or ``app``.
        region: The region that matched nothing.

    Returns:
        The measured screen, with an explicit null box on that side.
    """
    screen = measured_screen(sid)
    screen[side] = {"regions": {**screen[side]["regions"], region: measured(None, bg=None)}}
    return screen


def reports(out):
    """List the judge's output files in a folder.

    Args:
        out: The output folder.

    Returns:
        The file names, sorted; empty when the folder is absent.
    """
    return sorted(path.name for path in out.glob("*.json")) if out.is_dir() else []


class TestAddresses:
    """A screen is its title and state, in the map, the measurement and the result."""

    def test_two_states_of_one_title_each_get_their_own_measurement(self, run):
        """The state picks the measurement, and the result carries it."""
        plain_screen, loading = marked_screen(), with_state(marked_screen())
        code, out = run(
            screen_map(plain_screen, loading),
            measurement("chromium-desktop", with_state(wide()), measured_screen()),
        )
        assert code == 0
        results = fidelity_screens(out)
        assert [(r["title"], r.get("state"), r["verdict"]) for r in results] == [
            ("Overview", None, "match"),
            ("Overview", LOADING, "differs"),
        ]

    def test_a_result_of_a_stateless_screen_has_no_state_key(self):
        """The key is written only when the map has it."""
        assert "state" not in dc.judge_screen(marked_screen(), measured_screen(), DEFAULTS)

    def test_a_measurement_of_another_state_does_not_stand_in(self, run):
        """A marked state without its own measurement is that screen's error."""
        code, out = run(screen_map(with_state(marked_screen())), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert result["verdict"] == "error" and "no measurement" in result["reason"]

    def test_an_absent_state_equals_null(self):
        """A producer that writes a null state names the same screen."""
        assert dc.screen_address({"title": "A"}) == dc.screen_address({"title": "A", "state": None})

    def test_key_order_inside_a_step_does_not_change_the_address(self):
        """The address is canonical."""
        first = {"title": "A", "state": [{"click": "x", "select": "y"}]}
        second = {"state": [{"select": "y", "click": "x"}], "title": "A"}
        assert dc.screen_address(first) == dc.screen_address(second)

    def test_a_screen_listed_twice_in_one_measurement_is_exit_two(self, run, capsys):
        """Two records of one screen mean the producer is broken."""
        code, _ = run(screen_map(marked_screen()), measurement("chromium-desktop", wide(), measured_screen()))
        assert code == 2
        assert "same screen twice" in capsys.readouterr().err

    def test_a_malformed_address_in_a_measurement_never_crashes(self, run):
        """A list as a title matches nothing; the marked screen is an error and the run goes on."""
        odd = {**measured_screen(), "title": ["Overview"], "state": {"a": 1}}
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", odd))
        assert code == 0
        assert fidelity_screens(out)[0]["verdict"] == "error"

    def test_coverage_counts_two_states_of_one_title_separately(self, run):
        """The range runs over screens, and each state is a screen."""
        small = measured_screen(blocks=[], page_box={"w": 1000, "h": 800})
        large = with_state(measured_screen(blocks=[], page_box={"w": 1000, "h": 200}))
        _code, out = run(
            screen_map(marked_screen(), with_state(marked_screen())),
            measurement("chromium-desktop", small, large),
        )
        assert read(out / "fidelity.json")["coverage"] == {"lowest": 0.6, "highest": 2.5}


class TestStaleMap:
    """A design selector that matches nothing fails the run as a stale map, never as a finding (R-C3)."""

    def test_a_missing_design_region_is_exit_two_and_names_it(self, run, capsys):
        """The message names the browser, the screen and the region."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", absent()))
        error = capsys.readouterr().err
        assert code == 2
        assert "stale map" in error
        assert "chromium-desktop: screen 'Overview', region sidebar" in error
        assert reports(out) == []

    def test_a_region_missing_on_both_sides_is_stale_too(self, run):
        """The design side decides."""
        screen = absent()
        screen["app"] = screen["design"]
        code, _ = run(screen_map(marked_screen()), measurement("chromium-desktop", screen))
        assert code == 2

    def test_the_state_of_a_stale_screen_is_named(self, run, capsys):
        """Two states of one title are told apart in the message."""
        code, _ = run(
            screen_map(with_state(marked_screen())), measurement("chromium-desktop", with_state(absent()))
        )
        assert code == 2
        assert '"select": "Loading"' in capsys.readouterr().err

    def test_a_stale_region_after_a_malformed_one_still_fails_the_run(self, run):
        """Judging stops at the first bad region; the staleness pass does not."""
        screen = absent(region="cta")
        screen["design"]["regions"]["sidebar"] = {"box": "nonsense"}
        screen["app"] = {"regions": {"sidebar": measured(box()), "cta": measured(box())}}
        code, _ = run(screen_map(marked_screen(regions=("sidebar", "cta"))), measurement("chromium-desktop", screen))
        assert code == 2

    def test_a_stale_region_in_the_second_browser_leaves_no_report_of_the_first(self, run, capsys):
        """Every browser is checked before anything is written, and every hit is named."""
        code, out = run(
            screen_map(marked_screen(), marked_screen("tokens")),
            measurement("chromium-desktop", measured_screen(), measured_screen("tokens")),
            measurement("firefox-desktop", absent(), absent("tokens")),
        )
        error = capsys.readouterr().err
        assert code == 2
        assert "'Overview'" in error and "'Tokens'" in error and "chromium-desktop" not in error
        assert reports(out) == []

    def test_a_region_missing_on_the_page_only_is_a_finding(self, run):
        """An absence on the page is a real difference."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", absent(side="app")))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert [(f["kind"], f["side"]) for f in result["findings"]] == [("missing", "app")]

    @pytest.mark.parametrize("side", ["design", "app"])
    def test_a_region_without_a_box_key_is_that_screens_error(self, run, side):
        """A broken record is neither a finding nor a stale map.

        Args:
            side: The side that is broken.
        """
        screen = measured_screen()
        screen[side] = {"regions": {"sidebar": {}}}
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", screen))
        assert code == 0
        (result,) = fidelity_screens(out)
        assert result["verdict"] == "error" and result["findings"] == []

    def test_an_unmarked_screens_measurement_is_never_stale(self, run):
        """Only marked screens are compared."""
        unmarked = {"title": "Tokens", "marked": False}
        code, _ = run(
            screen_map(marked_screen(), unmarked),
            measurement("chromium-desktop", measured_screen(), absent("tokens")),
        )
        assert code == 0

    def test_a_skipped_screen_is_never_stale(self, run):
        """Nothing was looked for on a skipped screen."""
        skipped = {**absent(), "status": "skipped", "reason": "no phone"}
        code, _ = run(screen_map(marked_screen()), measurement("chromium-desktop", skipped))
        assert code == 0

    @pytest.mark.parametrize(
        ("map_body", "bodies"),
        [
            pytest.param({"schema": 1}, [measured_screen()], id="an unusable map"),
            pytest.param(screen_map(marked_screen()), [absent()], id="a stale map"),
            pytest.param(screen_map(marked_screen()), [measured_screen()] * 2, id="a broken measurement"),
        ],
    )
    def test_a_failed_run_removes_earlier_reports(self, run, tmp_path, map_body, bodies):
        """After any exit 2 nothing old is left to read; other files stay.

        Args:
            map_body: The screen map.
            bodies: The measured screens.
        """
        out = tmp_path / "out"
        out.mkdir()
        for name in ("fidelity.json", "summary.json", "old.fidelity.json", "notes.json"):
            (out / name).write_text("{}", encoding="utf-8")
        code, _ = run(map_body, measurement("chromium-desktop", *bodies))
        assert code == 2
        assert reports(out) == ["notes.json"]


class TestTheFidelityFile:
    """The judge writes one versioned contract file (R-D5, DC-17)."""

    def test_a_run_writes_exactly_one_file_with_the_pinned_shape(self, run, tmp_path):
        """The one file carries schema_version 3, the rollup and the screens, keys in order (AC-F1.1).

        Legacy files an older engine left are gone too, on a success as on an exit 2 (AC-F3.1).
        """
        out = tmp_path / "out"
        out.mkdir()
        for name in ("summary.json", "old.fidelity.json"):
            (out / name).write_text("{}", encoding="utf-8")
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        assert reports(out) == ["fidelity.json"]
        report = read(out / "fidelity.json")
        assert list(report) == [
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
        ]
        assert report["schema_version"] == 3
        assert list(report["screens"]) == ["chromium-desktop"]
        (result,) = fidelity_screens(out)
        assert result["verdict"] == "match"

    def test_the_no_measurement_run_writes_the_contract_with_the_empty_shapes(self, tmp_path):
        """No measurement folder still writes the file: no projects, no screens, the folder holds nothing else (AC-F1.2)."""
        write(tmp_path / "map.json", screen_map(marked_screen()))
        assert dc.run(tmp_path / "map.json", tmp_path / "nope", tmp_path / "out", projects=PROJECTS) == 0
        out = tmp_path / "out"
        report = read(out / "fidelity.json")
        assert (report["projects"], report["measure_dir_found"], report["screens"]) == ([], False, {})
        assert reports(out) == ["fidelity.json"]


def break_screen(change):
    """Build a map whose one marked screen was changed.

    Args:
        change: A function that mutates the screen.

    Returns:
        The map.
    """
    screen = marked_screen()
    change(screen)
    return screen_map(screen)


class TestLoaderGuards:
    """The loader refuses what would change a verdict silently (design doc, M3c)."""

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            pytest.param(screen_map(), "screen list", id="no screens"),
            pytest.param(screen_map("overview"), "not an object", id="a screen that is not an object"),
            pytest.param(break_screen(lambda s: s.update(app={})), "unknown screen key", id="a schema-1 key"),
            pytest.param(break_screen(lambda s: s.pop("title")), "needs a title", id="no title"),
            pytest.param(break_screen(lambda s: s.update(title="  ")), "needs a title", id="a blank title"),
            pytest.param(break_screen(lambda s: s.update(title="<b>x</b>")), "needs a title", id="markup"),
            pytest.param(break_screen(lambda s: s.update(title="a\nb")), "needs a title", id="a newline"),
            pytest.param(break_screen(lambda s: s.pop("marked")), "marked must be", id="no marked"),
            pytest.param(break_screen(lambda s: s.update(marked="true")), "marked must be", id="marked as text"),
            pytest.param(break_screen(lambda s: s.pop("regions")), "needs regions", id="marked without regions"),
            pytest.param(break_screen(lambda s: s.update(regions=[])), "needs regions", id="marked, empty regions"),
            pytest.param(screen_map(marked_screen(), marked_screen()), "twice", id="an address twice"),
            pytest.param(
                screen_map(marked_screen(regions=("a", "a"))), "listed twice", id="a region name twice"
            ),
        ],
    )
    def test_a_bad_screen_is_refused(self, tmp_path, body, message):
        """Each broken screen is refused, saying why.

        Args:
            body: The broken map.
            message: Words of the refusal.
        """
        write(tmp_path / "map.json", body)
        with pytest.raises(dc.InputError, match=message):
            dc.load_map(tmp_path / "map.json")

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            pytest.param({"layout_pix": 2}, "unknown region key", id="a typo key"),
            pytest.param({"name": "Side bar"}, "snake_case", id="a name with a space"),
            pytest.param({"name": None}, "snake_case", id="no name"),
            pytest.param({"name": "a" * 65}, "snake_case", id="a name past the cap"),
            pytest.param({"label": None}, "label", id="no label"),
            pytest.param({"label": "<b>"}, "label", id="a label with markup"),
            pytest.param({"label": "x" * 41}, "label", id="a label past the cap"),
            pytest.param({"layout_px": None}, "layout_px", id="layout null"),
            pytest.param({"layout_px": "8"}, "layout_px", id="layout as text"),
            pytest.param({"layout_px": True}, "layout_px", id="layout as boolean"),
            pytest.param({"layout_px": float("inf")}, "layout_px", id="layout infinite"),
            pytest.param({"layout_px": {"z": 4}}, "layout_px", id="an unknown axis"),
            pytest.param({"layout_px": {"x": "4"}}, "layout_px", id="an axis as text"),
            pytest.param({"delta_e": None}, "delta_e", id="delta null"),
            pytest.param({"delta_e": True}, "delta_e", id="delta as boolean"),
            pytest.param({"delta_e": float("inf")}, "delta_e", id="delta infinite"),
            pytest.param({"colours": True}, "colours", id="colours spelled true"),
            pytest.param({"colours": 0}, "colours", id="colours as zero"),
        ],
    )
    def test_a_bad_region_is_refused(self, tmp_path, change, message):
        """Each broken region is refused, saying why.

        Args:
            change: The breakage.
            message: Words of the refusal.
        """
        write(tmp_path / "map.json", break_screen(lambda s: s["regions"][0].update(change)))
        with pytest.raises(dc.InputError, match=message):
            dc.load_map(tmp_path / "map.json")

    @pytest.mark.parametrize("bad", [float("inf"), float("nan"), "8", None, True])
    @pytest.mark.parametrize("key", ["layout_px", "delta_e"])
    def test_a_default_tolerance_must_be_a_finite_number(self, tmp_path, key, bad):
        """Neither default can be switched off or made infinite.

        Args:
            key: The default tolerance's name.
            bad: The unusable value.
        """
        write(tmp_path / "map.json", screen_map(marked_screen(), defaults={**DEFAULTS, key: bad}))
        with pytest.raises(dc.InputError, match="default tolerances"):
            dc.load_map(tmp_path / "map.json")


class TestToleranceSource:
    """The map's defaults are the only fallback; a config value must agree with them."""

    def _run(self, tmp_path, stated, defaults=None):
        """Run the judge with stated config tolerances.

        Args:
            tmp_path: The test's folder.
            stated: The keys the config states.
            defaults: The map's defaults; the usual ones when omitted.

        Returns:
            The exit code.
        """
        write(tmp_path / "map.json", screen_map(marked_screen(), defaults=defaults))
        return dc.run(
            tmp_path / "map.json",
            tmp_path / "measure",
            tmp_path / "out",
            projects=("chromium",),
            stated_tolerances=stated,
        )

    @pytest.mark.parametrize("stated", [None, {}, {"layout_px": 8}, {"delta_e": 3}, {"layout_px": 8.0, "delta_e": 3.0}])
    def test_no_statement_or_an_agreeing_one_runs(self, tmp_path, stated):
        """Nothing stated, or the same number, is no conflict.

        Args:
            stated: The tolerance keys the config states.
        """
        assert self._run(tmp_path, stated) == 0

    def test_nothing_stated_runs_with_any_map_defaults(self, tmp_path):
        """A map with its own defaults needs no config value."""
        assert self._run(tmp_path, {}, defaults={"layout_px": 12, "delta_e": 5.0}) == 0

    @pytest.mark.parametrize(
        ("stated", "words"),
        [
            pytest.param({"layout_px": 10}, ("layout_px = 10", "says 8"), id="another number"),
            pytest.param({"delta_e": None}, ("delta_e = null", "says 3.0"), id="null"),
            pytest.param({"layout_px": {"x": 8, "y": 8}}, ('"x": 8', "says 8"), id="a per-axis object"),
        ],
    )
    def test_a_differing_statement_is_exit_two_naming_both_values(self, tmp_path, capsys, stated, words):
        """The message names the key and both values.

        Args:
            stated: The tolerance keys the config states.
            words: Words the error output must contain.
        """
        assert self._run(tmp_path, stated) == 2
        error = capsys.readouterr().err
        assert all(word in error for word in words), error


class TestSiteHosts:
    """Without a list of site hosts every read design link is another site."""

    def test_no_list_makes_every_host_another_site(self):
        """The default context knows no site host."""
        overview = with_navigation(
            "overview", nav_data([design_link("home", "app.example.com", "/")], [page_link("home", "/")])
        )
        (entry,) = dc.judge_screen(OVERVIEW, overview, DEFAULTS)["navigation"]["items"]
        assert entry["design"] == {"to": "external", "name": "app.example.com", "route": None}
        assert entry["result"] == "differs"


def contract_sound(map_body):
    """Add what the whole map contract needs and the loader never reads (DC-30).

    The command-line tests are about the config's wiring, not about the map, so their maps get the
    fields a real map carries: the never-compared list and the measuring inputs of a marked screen.

    Args:
        map_body: A map built with :func:`screen_map`.

    Returns:
        A copy that the contract accepts.
    """
    sound = {"never_compared": [], **map_body}
    sound["screens"] = [
        {"ready": "#r", "prepare": [], "fonts_required": ["x"], **screen} if screen.get("marked") else screen
        for screen in map_body["screens"]
    ]
    return sound


def cli_bundle():
    """Build the design bundle of the command-line projects: pages titled like the screens they pair with.

    Returns:
        The bundle's text.
    """
    return _BG.build_bundle(titles=("Overview", "Tokens"))


def project(tmp_path, map_body, **config):
    """Write a minimal project the config loader and the whole map contract accept.

    Args:
        tmp_path: The project folder.
        map_body: The screen map.
        **config: Extra or replacement config fields.

    Returns:
        The config file's path.
    """
    (tmp_path / "export" / "canvas").mkdir(parents=True)
    (tmp_path / "export" / "canvas" / "bundle.html").write_text(cli_bundle(), encoding="utf-8")
    (tmp_path / "fonts").mkdir()
    write(tmp_path / "map.json", contract_sound(map_body))
    write(tmp_path / "routes.json", ["/console", "/console/tokens"])
    write(tmp_path / "personas.json", ["active"])
    body = {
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
        **config,
    }
    write(tmp_path / "design-compare.json", body)
    return tmp_path / "design-compare.json"


class TestCommandLine:
    """``main``: everything about the project comes from the config."""

    def _main(self, tmp_path, config_path):
        """Run ``main`` with the usual folders.

        Args:
            tmp_path: The test's folder.
            config_path: The config file.

        Returns:
            The exit code.
        """
        return dc.main(
            [
                "--config",
                str(config_path),
                "--measure-dir",
                str(tmp_path / "measure"),
                "--out-dir",
                str(tmp_path / "out"),
            ]
        )

    def test_the_map_and_the_browsers_come_from_the_config(self, tmp_path):
        """The configured browser without a measurement is named as missing."""
        config_path = project(tmp_path, screen_map(marked_screen()))
        write(tmp_path / "measure" / "m.measure.json", measurement("other", measured_screen()))
        assert self._main(tmp_path, config_path) == 0
        summary = read(tmp_path / "out" / "fidelity.json")
        assert (summary["projects"], summary["projects_missing"]) == (["other"], ["chromium"])
        assert fidelity_screens(tmp_path / "out", "other")[0]["title"] == "Overview"

    def test_the_config_site_hosts_reach_the_click_check(self, tmp_path):
        """A listed host names the app route of the same path."""
        config_path = project(tmp_path, screen_map(OVERVIEW), site_hosts=["app.example.com"])
        measured_nav = nav_data([design_link("home", "app.example.com", "/")], [page_link("home", "/")])
        write(
            tmp_path / "measure" / "m.measure.json",
            measurement("chromium", with_navigation("overview", measured_nav)),
        )
        assert self._main(tmp_path, config_path) == 0
        (result,) = fidelity_screens(tmp_path / "out", "chromium")
        assert result["navigation"]["items"][0]["result"] == "same"

    def test_a_disagreeing_config_tolerance_is_exit_two(self, tmp_path, capsys):
        """The stated value reaches the guard."""
        config_path = project(tmp_path, screen_map(marked_screen()), default_tolerances={"layout_px": 20})
        assert self._main(tmp_path, config_path) == 2
        assert "default_tolerances.layout_px = 20" in capsys.readouterr().err

    def test_an_unstated_tolerance_runs_with_a_map_that_differs_from_the_engine_defaults(self, tmp_path):
        """The loader's filled defaults are not a statement."""
        body = screen_map(marked_screen(), defaults={"layout_px": 20, "delta_e": 9.0})
        assert self._main(tmp_path, project(tmp_path, body)) == 0

    def test_a_difference_between_the_app_and_the_design_still_exits_zero(self, tmp_path):
        """Findings stay advisory under the whole map contract: only a broken map fails the run (DC-30, R8)."""
        config_path = project(tmp_path, screen_map(marked_screen()))
        differing = measured_screen("overview")
        # The two sides share one regions object, so the app side gets its own.
        differing["app"] = {**differing["app"], "regions": {"sidebar": measured(box(w=500))}}
        write(tmp_path / "measure" / "m.measure.json", measurement("chromium", differing))
        assert self._main(tmp_path, config_path) == 0
        assert read(tmp_path / "out" / "fidelity.json")["findings"] > 0

    def test_an_unusable_config_is_exit_two_with_its_message_and_leaves_no_old_report(self, tmp_path, capsys):
        """The config loader's message is shown, and the old reports are gone."""
        config_path = project(tmp_path, screen_map(marked_screen()), surprise=1)
        (tmp_path / "out").mkdir()
        (tmp_path / "out" / "fidelity.json").write_text("{}", encoding="utf-8")
        (tmp_path / "out" / "summary.json").write_text("{}", encoding="utf-8")
        assert self._main(tmp_path, config_path) == 2
        assert "unknown config field(s): surprise" in capsys.readouterr().err
        # The pre-created contract and legacy rollup are both gone, cleared before the config was read.
        assert reports(tmp_path / "out") == []

    def test_the_config_defaults_to_the_pinned_name_in_the_current_folder(self, tmp_path, monkeypatch):
        """Without ``--config`` the file is found by its name."""
        project(tmp_path, screen_map(marked_screen()))
        monkeypatch.chdir(tmp_path)
        assert dc.main(["--measure-dir", "measure", "--out-dir", "out"]) == 0
        assert (tmp_path / "out" / "fidelity.json").is_file()

    def test_the_command_line_takes_the_canvases_from_the_config_and_a_passed_date(self, tmp_path, capsys):
        """``main`` reads the config's canvases and the injected date reaches the line (AC4.4)."""
        config_path = project(tmp_path, screen_map(marked_screen()))
        (tmp_path / "export" / "canvas" / "bundle.html").write_text(cli_bundle(), encoding="utf-8")
        record_manifest(
            (
                "canvas",
                tmp_path / "export" / "canvas" / "bundle.html",
                "refresh-manifests/canvas.json",
                tmp_path / "refresh-manifests" / "canvas.json",
            ),
            cli_bundle(),
        )
        assert dc.main(
            ["--config", str(config_path), "--measure-dir", str(tmp_path / "measure"), "--out-dir", str(tmp_path / "out")],
            today=date(2026, 11, 29),
        ) == 0
        summary = read(tmp_path / "out" / "fidelity.json")
        assert summary["staleness"][0]["refresh_manifest"] == "recorded"
        assert summary["staleness"][0]["age_days"] == 4
        assert "canvas: design export dated 2026-11-25, 4 days old; design unchanged" in capsys.readouterr().err

    @pytest.mark.parametrize("missing", ["--measure-dir", "--out-dir"])
    def test_the_run_folders_are_required(self, tmp_path, missing):
        """The workflow owns the run layout, so there is no default folder.

        Args:
            missing: The argument left out.
        """
        folders = {"--measure-dir": "measure", "--out-dir": "out"}
        del folders[missing]
        with pytest.raises(SystemExit) as stopped:
            dc.main([word for pair in folders.items() for word in pair])
        assert stopped.value.code == 2


def anchored_screen():
    """Build a marked screen whose first region is placed inside the second.

    Returns:
        The map entry: ``card`` is ``relative_to`` ``head``, which is listed after it.
    """
    screen = marked_screen(regions=("card", "head"))
    screen["regions"][0]["relative_to"] = "head"
    return screen


def anchored_measurement(head):
    """Build the measurement of :func:`anchored_screen`.

    Args:
        head: The anchor region's record, sound or not.

    Returns:
        The measured screen.
    """
    return measured_screen(regions={"card": measured(box()), "head": head})


class TestBrokenRecords:
    """A broken record is that screen's error: never a crash, a match or a finding (AC2.4)."""

    @pytest.mark.parametrize(
        "head",
        [None, [], "head", 3, {"box": [1, 2]}, {"box": "wide"}],
        ids=["null", "a list", "text", "a number", "a box that is a list", "a box that is text"],
    )
    def test_a_broken_anchor_listed_later_is_the_screens_error(self, head):
        """The region that reads the anchor first does not crash on it.

        Args:
            head: The broken anchor record.
        """
        out = dc.judge_screen(anchored_screen(), anchored_measurement(head), DEFAULTS)
        assert out["verdict"] == "error" and out["findings"] == []

    def test_a_broken_screen_in_the_second_browser_still_leaves_a_whole_report(self, run):
        """The one contract file holds every browser's screens."""
        code, out = run(
            screen_map(anchored_screen()),
            measurement("chromium-desktop", anchored_measurement(measured(box()))),
            measurement("firefox-desktop", anchored_measurement(None)),
        )
        assert code == 0
        assert reports(out) == ["fidelity.json"]
        assert list(read(out / "fidelity.json")["screens"]) == ["chromium-desktop", "firefox-desktop"]

    @pytest.mark.parametrize("side", ["design", "app"])
    @pytest.mark.parametrize(
        "value", [float("nan"), float("inf"), 10**400, "8", True], ids=["nan", "infinity", "huge", "text", "boolean"]
    )
    def test_a_box_value_that_is_not_a_finite_number_is_never_a_match(self, side, value):
        """A value that compares false with every tolerance must not pass as agreement.

        Args:
            side: Which side carries it.
            value: The unusable number.
        """
        screen = measured_screen()
        screen[side] = {"regions": {"sidebar": measured({**box(), "w": value})}}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and out["findings"] == []

    @pytest.mark.parametrize("side", ["design", "app"])
    def test_a_broken_box_beside_a_missing_one_is_not_a_finding(self, side):
        """The present box is checked before the absent one is reported.

        Args:
            side: The side whose box is unusable; the other side's is null.
        """
        screen = measured_screen()
        other = "app" if side == "design" else "design"
        screen[side] = {"regions": {"sidebar": measured({**box(), "w": float("nan")})}}
        screen[other] = {"regions": {"sidebar": measured(None, bg=None)}}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error" and out["findings"] == []

    def test_a_huge_block_number_is_the_screens_error(self):
        """A number too large for a float does not crash the run."""
        screen = measured_screen(blocks=[box(x=10**400)], page_box={"w": 1000, "h": 800})
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "error"


class TestReviewGaps:
    """Requirement cases the first round of tests did not pin."""

    def test_a_schema_1_measurement_is_refused(self, run, capsys):
        """The predecessor's measurement format is not read."""
        body = {**measurement("chromium-desktop", measured_screen()), "schema": 1}
        code, _ = run(screen_map(marked_screen()), body)
        assert code == 2
        assert "unsupported schema" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "record",
        [
            pytest.param(None, id="no measurement"),
            pytest.param({"status": "skipped", "reason": "no phone"}, id="skipped"),
            pytest.param({"status": "broken"}, id="unknown status"),
        ],
    )
    def test_a_result_without_a_comparison_keeps_the_state(self, record):
        """Two states of one title stay apart in every verdict.

        Args:
            record: The screen's measurement.
        """
        out = dc.judge_screen(with_state(marked_screen()), record, DEFAULTS)
        assert (out["title"], out["state"]) == ("Overview", LOADING)

    def test_every_stated_tolerance_is_checked(self, tmp_path, capsys):
        """An agreeing first value does not excuse a differing second one."""
        write(tmp_path / "map.json", screen_map(marked_screen()))
        code = dc.run(
            tmp_path / "map.json",
            tmp_path / "measure",
            tmp_path / "out",
            projects=("chromium",),
            stated_tolerances={"layout_px": 8, "delta_e": 9},
        )
        assert code == 2
        assert "default_tolerances.delta_e = 9" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Convergence status (DC-15, M4a, R-D1)
# ---------------------------------------------------------------------------


class TestConvergence:
    """Every map screen gets one of R-D1's three words, recorded, never a gate."""

    def test_convergence_lists_every_screen_once_in_map_order(self, run):
        """Marked, unmarked, stateful and no-counterpart screens appear in map order."""
        unmarked = {"title": "Tokens", "marked": False, "route": "/console/tokens"}
        orphan = {"title": "Plan", "marked": False, "no_counterpart": "no change-plan page yet"}
        code, out = run(
            screen_map(marked_screen(), unmarked, with_state(marked_screen(), LOADING), orphan),
            measurement("chromium-desktop", measured_screen()),
        )
        assert code == 0
        assert read(out / "fidelity.json")["convergence"] == [
            {"title": "Overview", "status": "no differences in the measured part"},
            {"title": "Tokens", "status": "not measured"},
            {"title": "Overview", "state": LOADING, "status": "not measured"},
            {"title": "Plan", "status": "not measured"},
        ]

    def test_a_screen_compared_clean_reads_no_differences(self, run):
        """A marked screen whose regions agree within tolerance is clean (R-D1 AC 1)."""
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "no differences in the measured part"

    def test_a_screen_with_a_finding_reads_differs_and_exits_zero(self, run):
        """A tolerance breach is ``differs`` and the exit code stays 0 (R-D1 AC 2)."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", wide()))
        assert code == 0
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "differs"

    def test_a_marked_screen_with_no_measurement_reads_not_measured(self, run):
        """No measurement files at all: the screen is ``not measured``, not an error (R-D1 AC 3)."""
        code, out = run(screen_map(marked_screen()))
        assert code == 0
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "not measured"

    def test_a_skipped_screen_reads_not_measured(self, run):
        """A browser that skipped the screen left no verdict, so ``not measured``."""
        skipped = {"title": "Overview", "status": "skipped", "reason": "design has no phone layout"}
        _code, out = run(screen_map(marked_screen()), measurement("iphone", skipped))
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "not measured"

    def test_a_broken_record_reads_not_measured(self, run):
        """A screen the judge could not compare is ``not measured``."""
        broken = {"title": "Overview", "status": "broken"}
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", broken))
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "not measured"

    def test_a_difference_in_one_browser_outranks_a_match(self, run):
        """One browser's finding is the screen's status, whatever another browser found."""
        _code, out = run(
            screen_map(marked_screen()),
            measurement("chromium-desktop", measured_screen()),
            measurement("firefox-desktop", wide()),
        )
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "differs"

    def test_a_match_in_one_browser_outranks_another_browsers_error(self, run):
        """An error in one browser must not hide another browser's clean comparison."""
        _code, out = run(
            screen_map(marked_screen()),
            measurement("chromium-desktop", measured_screen()),
            measurement("firefox-desktop"),
        )
        assert read(out / "fidelity.json")["convergence"][0]["status"] == "no differences in the measured part"

    def test_the_status_fold_ranks_difference_over_match_over_no_verdict(self):
        """The fold over any mix of per-browser verdicts gives one of the three words (AC1.6, AC1.8)."""
        fold = dc._convergence_status
        assert fold(["match", "differs"]) == "differs"
        assert fold(["differs", "not_compared"]) == "differs"
        assert fold(["match"]) == "no differences in the measured part"
        assert fold(["match", "error"]) == "no differences in the measured part"
        assert fold(["error", "not_compared"]) == "not measured"
        assert fold([]) == "not measured"


# ---------------------------------------------------------------------------
# Export staleness (DC-15, M4a, R-D2)
# ---------------------------------------------------------------------------

_ING = _load_at("ingest_m4a", _ENGINE / "ingest.py")
_BG = _load_at("bundle_generator_m4a", _ENGINE.parent / "tests" / "bundle_generator.py")
_MUT = _load_at("mutate_bundle_m4a", _ENGINE.parent / "tests" / "mutate_bundle.py")


def staleness_project(tmp_path, bundle_text):
    """Write a one-canvas project tree and describe it the way ``run`` takes it.

    Args:
        tmp_path: The test's temporary folder, the project root.
        bundle_text: The canvas bundle's text.

    Returns:
        The ``(name, bundle path, manifest path string, manifest file path)`` canvas.
    """
    bundle = tmp_path / "export" / "canvas-a" / "canvas.html"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text(bundle_text, encoding="utf-8")
    return (
        "canvas-a",
        bundle,
        "refresh-manifests/canvas-a.json",
        tmp_path / "refresh-manifests" / "canvas-a.json",
    )


def record_manifest(canvas, bundle_text, export_date="2026-11-25"):
    """Record a refresh manifest for a canvas, at the convention's place.

    Args:
        canvas: The canvas tuple ``staleness_project`` built.
        bundle_text: The bundle text the record describes.
        export_date: The export date the record carries.
    """
    canvas[3].parent.mkdir(parents=True, exist_ok=True)
    _ING.write_manifest(canvas[3], _ING.digest_of(_ING.ingest(bundle_text, source=canvas[0])), export_date)


def run_staleness(tmp_path, today, *canvases, map_body=None):
    """Run the judge with canvases and a fixed date, no measurements.

    Args:
        tmp_path: The test's temporary folder.
        today: The run's date.
        *canvases: The canvas tuples.
        map_body: The screen map; the usual one-screen map when omitted.

    Returns:
        ``(exit code, output folder)``.
    """
    write(tmp_path / "map.json", map_body or screen_map(marked_screen()))
    code = dc.run(
        tmp_path / "map.json", tmp_path / "measure", tmp_path / "out", projects=PROJECTS,
        canvases=list(canvases), today=today,
    )
    return code, tmp_path / "out"


class TestStaleness:
    """Each canvas's export age and changed pages, from its recorded manifest (R-D2)."""

    def test_a_canvas_without_a_record_reads_missing_and_never_reads_the_bundle(self, tmp_path):
        """Missing is data: exit 0, the record's path named, the bundle left unread (AC3.2)."""
        canvas = staleness_project(tmp_path, "<html>not a design export</html>")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        summary = read(out / "fidelity.json")
        assert summary["as_of"] == "2026-11-29"
        assert summary["staleness"] == [
            {
                "canvas": "canvas-a",
                "refresh_manifest_path": "refresh-manifests/canvas-a.json",
                "refresh_manifest": "missing",
                "line": "canvas-a: export age unknown: no refresh manifest at refresh-manifests/canvas-a.json",
            }
        ]

    def test_an_unchanged_bundle_reads_recorded_with_its_age(self, tmp_path):
        """A matching bundle: the recorded date, the age to the run's date, no refresh (AC3.3)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        record_manifest(canvas, _BG.build_bundle())
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        assert read(out / "fidelity.json")["staleness"] == [
            {
                "canvas": "canvas-a",
                "refresh_manifest_path": "refresh-manifests/canvas-a.json",
                "refresh_manifest": "recorded",
                "export_date": "2026-11-25",
                "age_days": 4,
                "design_refreshed": False,
                "changed": [],
                "added": [],
                "removed": [],
                "line": "canvas-a: design export dated 2026-11-25, 4 days old; design unchanged",
            }
        ]

    def test_a_changed_bundle_reads_refreshed_naming_the_pages(self, tmp_path):
        """Changed, added and removed pages are named, sorted; the age is the recorded one (AC3.4)."""
        original = _BG.build_bundle()
        canvas = staleness_project(tmp_path, original)
        record_manifest(canvas, original, export_date="2026-11-20")
        canvas[1].write_text(_MUT.dropped_page(_MUT.flip_heading_byte(_MUT.added_page(original))), encoding="utf-8")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        entry = read(out / "fidelity.json")["staleness"][0]
        assert entry["design_refreshed"] is True
        assert (entry["changed"], entry["added"], entry["removed"]) == (
            ["Alpha screen"],
            ["Gamma screen"],
            ["Beta screen"],
        )
        assert entry["age_days"] == 9

    def test_a_record_dated_after_the_run_gives_a_negative_age(self, tmp_path):
        """The age is the truth of the two dates, never clamped (AC3.8)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        record_manifest(canvas, _BG.build_bundle(), export_date="2026-12-05")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        assert read(out / "fidelity.json")["staleness"][0]["age_days"] == -6

    def test_a_record_that_is_not_utf8_text_reads_unusable(self, tmp_path):
        """A binary dropped in place of the record is unusable data, never a crash (AC3.5)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        canvas[3].parent.mkdir(parents=True, exist_ok=True)
        canvas[3].write_bytes(b"\xff\xfe\x00-not-utf-8")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        (entry,) = read(out / "fidelity.json")["staleness"]
        assert entry["refresh_manifest"] == "unusable"
        assert "UTF-8" in entry["problem"]

    def test_an_unreadable_record_reads_unusable(self, tmp_path):
        """A record that cannot be read at all — here a folder — is unusable data (AC3.5)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        canvas[3].parent.mkdir(parents=True, exist_ok=True)
        canvas[3].mkdir()
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        (entry,) = read(out / "fidelity.json")["staleness"]
        assert entry["refresh_manifest"] == "unusable"
        assert "cannot be read" in entry["problem"]

    @pytest.mark.parametrize(
        ("instant", "local_hours", "expected"),
        [
            # East of UTC the local date is already tomorrow; west of UTC it is still yesterday.
            (datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc), 9, "2026-11-29"),
            (datetime(2026, 11, 30, 1, 30, tzinfo=timezone.utc), -8, "2026-11-30"),
        ],
        ids=["machine-east-of-utc", "machine-west-of-utc"],
    )
    def test_without_an_injected_date_the_run_dates_itself_from_the_utc_clock(
        self, tmp_path, monkeypatch, instant, local_hours, expected
    ):
        """The default date is the UTC clock's, on a machine in any zone (AC3.1, DC-22 Q5).

        The clock is one real instant; asked for a zone it answers that instant in that zone, and
        asked for none it answers in the machine's zone (``local_hours`` from UTC). Code that reads
        a local clock therefore gets a different date than UTC in one of the two cases.

        Args:
            tmp_path: The project folder.
            monkeypatch: The patching fixture.
            instant: The frozen moment, in UTC.
            local_hours: The simulated machine's offset from UTC.
            expected: The date the UTC clock gives at that moment.
        """

        class FixedDatetime:
            """Stand-in for the judge's ``datetime`` with one frozen instant."""

            @staticmethod
            def now(tz=None):
                """Answer the frozen instant in the given zone, or in the machine's zone.

                Args:
                    tz: The zone the judge asks for, or None for the machine's own.

                Returns:
                    The instant as seen in that zone (naive when no zone was asked for).
                """
                if tz is None:
                    return instant.astimezone(timezone(timedelta(hours=local_hours))).replace(tzinfo=None)
                return instant.astimezone(tz)

        monkeypatch.setattr(dc, "datetime", FixedDatetime)
        code, out = run_staleness(tmp_path, None)
        assert code == 0
        assert read(out / "fidelity.json")["as_of"] == expected

    @pytest.mark.parametrize(
        ("text", "problem_fragment"),
        [
            ("not json {", "not valid JSON"),
            ("[1]", "not a JSON object"),
            ('{"schema_version": 99, "pages": {}}', "schema_version"),
            ('{"schema_version": 1, "pages": "nope", "export_date": "2026-11-25"}', "pages"),
            ('{"schema_version": 1, "pages": {}}', "export_date"),
            ('{"schema_version": 1, "pages": {}, "export_date": "20261125"}', "YYYY-MM-DD"),
            ('{"schema_version": 1, "pages": {}, "export_date": "2026-13-40"}', "calendar"),
        ],
    )
    def test_an_unusable_record_reads_unusable_and_stays_green(self, tmp_path, text, problem_fragment):
        """A broken record names its problem, never the file's absolute path, and never gates (AC3.5).

        Args:
            text: The record file's text.
            problem_fragment: Words the problem must carry.
        """
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        canvas[3].parent.mkdir(parents=True, exist_ok=True)
        canvas[3].write_text(text, encoding="utf-8")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        (entry,) = read(out / "fidelity.json")["staleness"]
        assert entry["refresh_manifest"] == "unusable"
        assert problem_fragment in entry["problem"]
        assert str(tmp_path) not in entry["problem"]

    def test_a_broken_bundle_with_a_record_is_exit_two_with_nothing_written(self, tmp_path, capsys):
        """A bundle the engine cannot unpack is a broken pipeline, not an unusable record (AC3.6)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        record_manifest(canvas, _BG.build_bundle())
        canvas[1].write_text("garbage", encoding="utf-8")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 2
        err = capsys.readouterr().err
        assert "canvas-a" in err
        assert err.count("\n") == 1
        assert reports(out) == []

    def test_a_run_without_canvases_records_no_staleness(self, tmp_path):
        """No canvases, no staleness records (AC3.7, unit layer)."""
        code, out = run_staleness(tmp_path, date(2026, 11, 29))
        assert code == 0
        assert read(out / "fidelity.json")["staleness"] == []

    @pytest.mark.parametrize("record_state", ["missing", "unusable", "recorded"])
    def test_adding_a_record_changes_no_verdict_or_count(self, tmp_path, record_state):
        """With or without a record — missing, unusable or recorded — the judging is the same (AC4.5).

        Args:
            record_state: Which record the second run sees.
        """
        write(tmp_path / "map.json", screen_map(marked_screen()))
        write(tmp_path / "measure" / "m.measure.json", measurement("chromium-desktop", wide()))
        first = dc.run(tmp_path / "map.json", tmp_path / "measure", tmp_path / "out", projects=PROJECTS)
        plain = read(tmp_path / "out" / "fidelity.json")
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        canvas[3].parent.mkdir(parents=True, exist_ok=True)
        if record_state == "unusable":
            canvas[3].write_text("not json {", encoding="utf-8")
        elif record_state == "recorded":
            record_manifest(canvas, _BG.build_bundle())
        second = dc.run(
            tmp_path / "map.json", tmp_path / "measure", tmp_path / "out", projects=PROJECTS,
            canvases=[canvas], today=date(2026, 11, 29),
        )
        recorded = read(tmp_path / "out" / "fidelity.json")
        assert (first, second) == (0, 0)
        for field in ("compared", "findings", "errors", "status_counts", "coverage", "convergence"):
            assert plain[field] == recorded[field]

    def test_the_lines_follow_the_judge_line_one_per_canvas_in_canvas_order(self, tmp_path, capsys):
        """Missing, unusable and recorded canvases each get their line, after the judge line (AC4.1)."""
        good = staleness_project(tmp_path, _BG.build_bundle())
        record_manifest(good, _BG.build_bundle())
        missing = ("a", good[1], "refresh-manifests/a.json", tmp_path / "refresh-manifests" / "a.json")
        broken = ("b", good[1], "refresh-manifests/b.json", tmp_path / "refresh-manifests" / "b.json")
        broken[3].parent.mkdir(parents=True, exist_ok=True)
        broken[3].write_text("not json {", encoding="utf-8")
        code, _ = run_staleness(tmp_path, date(2026, 11, 29), missing, broken, good)
        assert code == 0
        assert capsys.readouterr().err.splitlines() == [
            "judge: 0 projects, 0 screens compared, 0 findings, 0 errors",
            "a: export age unknown: no refresh manifest at refresh-manifests/a.json",
            "b: export age unknown: the refresh manifest at refresh-manifests/b.json is unusable:"
            " it is not valid JSON; record it again",
            "canvas-a: design export dated 2026-11-25, 4 days old; design unchanged",
        ]

    def test_a_refreshed_canvas_line_names_the_pages_in_m1s_words(self, tmp_path, capsys):
        """The changed, added and removed pages join the refreshed line in that order (AC4.2)."""
        original = _BG.build_bundle()
        canvas = staleness_project(tmp_path, original)
        record_manifest(canvas, original, export_date="2026-11-20")
        canvas[1].write_text(_MUT.dropped_page(_MUT.flip_heading_byte(_MUT.added_page(original))), encoding="utf-8")
        code, _ = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        assert capsys.readouterr().err.splitlines()[-1] == (
            "canvas-a: design export dated 2026-11-20, 9 days old; design refreshed — review the findings;"
            " changed pages: Alpha screen; added pages: Gamma screen; removed pages: Beta screen"
        )

    def test_every_record_carries_its_printed_line_verbatim(self, tmp_path, capsys):
        """Each staleness record holds the line the run printed, byte for byte (DC-16, F7).

        The readers quote the record's ``line`` instead of recomposing it,
        so one composer writes the sentence (the design doc's "M4b").
        """
        good = staleness_project(tmp_path, _BG.build_bundle())
        record_manifest(good, _BG.build_bundle())
        missing = ("a", good[1], "refresh-manifests/a.json", tmp_path / "refresh-manifests" / "a.json")
        broken = ("b", good[1], "refresh-manifests/b.json", tmp_path / "refresh-manifests" / "b.json")
        broken[3].parent.mkdir(parents=True, exist_ok=True)
        broken[3].write_text("not json {", encoding="utf-8")
        code, out = run_staleness(tmp_path, date(2026, 11, 29), missing, broken, good)
        assert code == 0
        printed = capsys.readouterr().err.splitlines()
        lines = {entry["canvas"]: entry["line"] for entry in read(out / "fidelity.json")["staleness"]}
        assert lines["a"] == printed[1]
        assert lines["b"] == printed[2]
        assert lines["canvas-a"] == printed[3]

    def test_a_canvas_name_with_line_breaks_stays_on_one_line(self):
        """The canvas name is a folder name from the pull request; the whole line is cleaned (DC-16)."""
        record = {
            "canvas": "a\n\n@someone",
            "refresh_manifest": "missing",
            "refresh_manifest_path": "refresh-manifests/a\n\n@someone.json",
        }
        line = dc._staleness_line(record)
        assert "\n" not in line
        assert line.startswith("a  @someone: export age unknown")

    def test_a_title_with_control_characters_stays_on_one_line(self, tmp_path, capsys):
        """A page title's control characters are shown replaced; the line count holds (AC4.6)."""
        canvas = staleness_project(tmp_path, _BG.build_bundle())
        canvas[3].parent.mkdir(parents=True, exist_ok=True)
        canvas[3].write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "export_date": "2026-11-25",
                    "digest_sha256": "0" * 64,
                    "pages": {"bad\u0007title\nhere": {}},
                }
            ),
            encoding="utf-8",
        )
        code, out = run_staleness(tmp_path, date(2026, 11, 29), canvas)
        assert code == 0
        err = capsys.readouterr().err
        assert err.count("\n") == 2
        assert "removed pages: bad title here" in err
        # The record keeps the raw title; only the shown line is cleaned (AC4.6).
        assert read(out / "fidelity.json")["staleness"][0]["removed"] == ["bad\u0007title\nhere"]


class TestTokenConformance:
    """DC-19: the judge puts the token rules' result beside the comparison, never into it."""

    @staticmethod
    def record(value="rgb(250, 0, 0)"):
        """Build the overview screen's token record using one colour against a one-colour source.

        Args:
            value: The colour the page uses; unlisted by default.

        Returns:
            The record as the measuring stage writes it.
        """
        return {
            "title": title_of("overview"),
            "status": "read",
            "source": {"colours": ["rgb(1, 2, 3)"], "families": [], "text_styles": [], "over_limit": []},
            "colours": [{"property": "text", "value": value, "count": 3, "example": "p"}],
            "texts": [],
            "values_left_out": 0,
            "elements_left_out": 0,
        }

    @staticmethod
    def file(*records):
        """Wrap records as a token file's text.

        Args:
            *records: The screen records.

        Returns:
            The file's text.
        """
        return json.dumps({"schema": 1, "project": "chromium-desktop", "screens": list(records)})

    @staticmethod
    def go(run, tmp_path, content):
        """Run the judge with one measured and one skipped screen and a token file.

        Args:
            run: The ``run`` fixture.
            tmp_path: The test's folder.
            content: The token file's text, or ``None`` for no file.

        Returns:
            ``(exit code, the written report, the file's bytes)``.
        """
        path = tmp_path / "measure" / "chromium-desktop.tokens.json"
        path.parent.mkdir(exist_ok=True)
        path.unlink(missing_ok=True)
        if content is not None:
            path.write_text(content, encoding="utf-8")
        measure = measurement(
            "chromium-desktop", measured_screen(), measured_screen("signup", status="skipped", reason="no phone layout")
        )
        code, out = run(screen_map(marked_screen(), marked_screen("signup")), measure)
        return code, read(out / "fidelity.json"), (out / "fidelity.json").read_bytes()

    def test_drift_is_written_before_the_screens(self, run, tmp_path):
        """The report gains ``tokens`` between the coverage and the screens."""
        code, report, _ = self.go(run, tmp_path, self.file(self.record()))
        assert code == 0
        assert list(report)[-3:] == ["coverage", "tokens", "screens"]
        assert report["tokens"]["compared"] == {"colours": 1, "font_families": 0, "text_styles": 0}
        assert [(e["kind"], e["value"], e["count"]) for e in report["tokens"]["drift"]] == [
            ("text_colour", "rgb(250, 0, 0)", 3)
        ]
        assert {
            "title": title_of("signup"),
            "kinds": ["colours", "font_families", "text_styles"],
            "reason": "the screen was not measured",
        } in report["tokens"]["not_compared"]

    def test_token_drift_changes_nothing_else(self, run, tmp_path, capsys):
        """Verdicts, counts, convergence, coverage and printed lines are the same with and without drift (E-3)."""
        _, clean, _ = self.go(run, tmp_path, self.file(self.record(value="rgb(1, 2, 3)")))
        clean_printed = capsys.readouterr().err
        _, drifting, _ = self.go(run, tmp_path, self.file(self.record()))
        assert capsys.readouterr().err == clean_printed
        assert clean["tokens"]["drift"] == [] and drifting["tokens"]["drift"]
        assert {k: v for k, v in drifting.items() if k != "tokens"} == {k: v for k, v in clean.items() if k != "tokens"}

    @pytest.mark.parametrize("content", [None, "not json", "{}"], ids=["missing", "garbage", "wrong-shape"])
    def test_an_unusable_token_file_is_a_stated_reason(self, run, tmp_path, content):
        """No token file, or a broken one, still exits 0 and says why the screen was not checked."""
        code, report, _ = self.go(run, tmp_path, content)
        assert code == 0
        assert report["errors"] == 0
        assert {record["title"]: record["reason"] for record in report["tokens"]["not_compared"]} == {
            title_of("overview"): "the token record is unreadable",
            title_of("signup"): "the screen was not measured",
        }

    def test_the_written_object_is_held_to_its_byte_bound(self, run, tmp_path, monkeypatch):
        """The judge cuts what it writes, and counts what it cut (F9)."""
        load = dc._tokens_module
        loaded = []

        def tight():
            """Load the rules with a bound a few entries overrun.

            Returns:
                The module.
            """
            module = load()
            module.MAX_TOKENS_BYTES = 1_500
            loaded.append(module)
            return module

        monkeypatch.setattr(dc, "_tokens_module", tight)
        record = self.record()
        record["colours"] = [{**record["colours"][0], "value": f"rgb({i}, 0, 0)"} for i in range(20)]
        code, report, _ = self.go(run, tmp_path, self.file(record))
        assert code == 0
        tokens = report["tokens"]
        assert loaded[0].written_size(tokens) <= 1_500
        assert tokens["drift_left_out"] == 20 - len(tokens["drift"]) > 0

    def test_every_measured_browsers_token_file_is_read(self, run, tmp_path):
        """Drift that only the second browser saw is reported (F4)."""
        (tmp_path / "measure").mkdir()
        for project, value in (("chromium-desktop", "rgb(1, 2, 3)"), ("firefox-desktop", "rgb(250, 0, 0)")):
            body = {"schema": 1, "project": project, "screens": [self.record(value=value)]}
            (tmp_path / "measure" / f"{project}.tokens.json").write_text(json.dumps(body), encoding="utf-8")
        code, out = run(
            screen_map(marked_screen()),
            measurement("chromium-desktop", measured_screen()),
            measurement("firefox-desktop", measured_screen()),
        )
        assert code == 0
        assert [entry["value"] for entry in read(out / "fidelity.json")["tokens"]["drift"]] == ["rgb(250, 0, 0)"]

    def test_the_same_inputs_write_the_same_bytes(self, run, tmp_path):
        """Two runs on one set of inputs are byte-identical (F5)."""
        content = self.file(self.record())
        assert self.go(run, tmp_path, content)[2] == self.go(run, tmp_path, content)[2]
