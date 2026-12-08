"""L1 unit suite: the design-comparison judge (KAN-227, epic KAN-198 A15).

``e2e/scripts/design_compare.py`` reads the measurements the Playwright spec
writes (boxes and effective colours of named regions, for the design page and
for the real page) and the screen map, and decides, per region, whether the
real page differs from the design: layout (box position and size beyond a
tolerance) and colour (CIEDE2000 distance beyond a tolerance). It is advisory,
so it exits 0 for every verdict and 2 only when its own input is unusable. No
browser and no network is involved.

The colour reference values are the published test pairs of Sharma, Wu and
Dalal, "The CIEDE2000 Color-Difference Formula: Implementation Notes,
Supplementary Test Data, and Mathematical Observations" (2005), so the
implementation is checked against numbers it did not produce.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

_SCRIPTS = Path(__file__).resolve().parents[2] / "e2e" / "scripts"


def _load() -> ModuleType:
    """Load the judge script as a module by file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("design_compare_l1", _SCRIPTS / "design_compare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dc = _load()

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
        assert out["title"] == "Overview page"
        assert [(r["name"], r["label"]) for r in out["regions"]] == [
            ("sidebar", "sidebar label"),
            ("nav", "nav label"),
        ]

    def test_a_skipped_screen_keeps_its_title_and_regions(self):
        """A skipped screen keeps its title and regions."""
        out = dc.judge_screen(marked_screen(), measured_screen(status="skipped", reason="no phone layout"), DEFAULTS)
        assert out["verdict"] == "not_compared"
        assert out["title"] == "Overview page" and [r["name"] for r in out["regions"]] == ["sidebar"]

    def test_an_error_screen_keeps_its_title_and_regions(self):
        """An error screen keeps its title and regions."""
        out = dc.judge_screen(marked_screen(), None, DEFAULTS)
        assert out["verdict"] == "error"
        assert out["title"] == "Overview page" and [r["name"] for r in out["regions"]] == ["sidebar"]

    def test_a_screen_without_a_title_falls_back_to_its_id(self):
        """A screen without a title falls back to its id."""
        screen = marked_screen()
        screen.pop("title")
        assert dc.judge_screen(screen, measured_screen(), DEFAULTS)["title"] == "overview"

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

    def test_the_committed_map_gives_titles_and_says_what_is_not_checked(self):
        """The committed map gives both screens a title and says what is not checked on the table."""
        screen_map_body = dc.load_map(Path(__file__).resolve().parents[2] / "e2e" / "design_compare" / "screens.json")
        titles = {}
        checked = {}
        for screen in screen_map_body["screens"]:
            if screen.get("marked") is not True:
                continue
            regions = {spec["name"]: measured(box()) for spec in screen["regions"]}
            defaults = screen_map_body["defaults"]
            result = dc.judge_screen(screen, measured_screen(sid=screen["id"], regions=regions), defaults)
            titles[screen["id"]] = result["title"]
            checked.update({(screen["id"], r["name"]): r["checked"] for r in result["regions"]})
        # Marking is the owner's and no count is pinned (KAN-227): more screens may be marked; these two keep titles.
        assert (titles["overview"], titles["signin"]) == ("Overview", "Sign-in")
        assert checked[("overview", "repos_table")] == ["left edge", "width"]
        assert checked[("overview", "topbar")] == ["left edge", "top edge", "width", "height", "colour"]

    def test_the_usage_screen_no_longer_passes_for_a_match(self):
        """The Chromium boxes of 2026-11-17 (design and page) show the three differences Usage was hiding (KAN-332)."""
        screen_map_body = dc.load_map(Path(__file__).resolve().parents[2] / "e2e" / "design_compare" / "screens.json")
        usage = next(s for s in screen_map_body["screens"] if s["id"] == "usage")
        design = {
            "nav_active": box(12, 150, 200, 36),
            "usage_card": box(253, 92, 485.5, 342.13),
            "repo_sizes": box(766.5, 175.84, 485.5, 243.28),
            "plans": box(253, 498.13, 999, 254),
        }
        page = {
            "nav_active": box(12, 150, 200, 36),
            "usage_card": box(253, 92, 485.5, 442.88),
            "repo_sizes": box(766.5, 188.38, 485.5, 181),
            "plans": box(253, 605.31, 999, 307.38),
        }
        screen = measured_screen(sid="usage", regions=design)
        screen["design"] = {"regions": {name: measured(b) for name, b in design.items()}}
        screen["app"] = {"regions": {name: measured(b) for name, b in page.items()}}
        out = dc.judge_screen(usage, screen, screen_map_body["defaults"])
        assert out["verdict"] == "differs"
        assert {(f["region"], f["axis"]) for f in out["findings"]} == {
            ("usage_card", "h"),  # 342.1 against 442.9: the card holds more than sample figures
            ("repo_sizes", "y"),  # 12.5 px lower; its height (sample row count) stays off
            ("plans", "y"),
            ("plans", "h"),
        }

    def test_a_screen_without_a_title_falls_back_to_its_id_in_words(self):
        """A screen without a title falls back to its id written as words."""
        screen = marked_screen(sid="usage_meter")
        screen.pop("title")
        out = dc.judge_screen(screen, measured_screen(sid="usage_meter"), DEFAULTS)
        assert out["title"] == "usage meter"

    def test_the_written_report_holds_titles_and_labels(self, run):
        """The written report holds titles and labels."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        (result,) = read(out / "chromium-desktop.fidelity.json")["screens"]
        assert result["title"] == "Overview page" and result["regions"][0]["label"] == "sidebar label"


def screen_map(*screens, defaults=None):
    """Build a minimal screen map.

    Args:
        *screens: The screen entries.
        defaults: The tolerances; the usual ones when omitted.

    Returns:
        The map as ``screens.json`` stores it.
    """
    return {"schema": 1, "defaults": defaults or DEFAULTS, "screens": list(screens)}


def marked_screen(sid="overview", regions=("sidebar",)):
    """Build a marked screen entry.

    Args:
        sid: The screen id.
        regions: Region names.

    Returns:
        The entry.
    """
    return {
        "id": sid,
        "marked": True,
        "design": {"page": "console.dc.html"},
        "app": {"route": "/console", "persona": "active"},
        "title": "Overview page",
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
    return {"schema": 1, "project": project, "screens": list(screens)}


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
    body: dict[str, Any] = {"id": sid, "status": status, **extra}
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
            marked_screen(), {"id": "overview", "status": "skipped", "reason": "design has no phone layout"}, DEFAULTS
        )
        # KAN-278 added the display names (title, regions); everything else is as before.
        assert {k: v for k, v in out.items() if k not in ("title", "regions")} == {
            "id": "overview",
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
            "id": "overview",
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
        out = dc.judge_screen(marked_screen(), {"id": "overview", "status": "weird"}, DEFAULTS)
        assert out["verdict"] == "error"

    def test_a_measured_screen_without_both_sides_is_an_error(self):
        """A measured screen without both sides is an error."""
        out = dc.judge_screen(
            marked_screen(), {"id": "overview", "status": "measured", "design": {"regions": {}}}, DEFAULTS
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
        marked["design"]["viewport"] = {"width": 1360, "height": 1000}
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
        out = dc.judge_screen(marked_screen(), {"id": "overview", "status": "skipped", "reason": "no phone"}, DEFAULTS)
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
        (result,) = read(out / "chromium-desktop.fidelity.json")["screens"]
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
        verdicts = {s["id"]: s["verdict"] for s in read(out / "chromium-desktop.fidelity.json")["screens"]}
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

    def go(map_body, *measures, extra=()):
        """Write the map and measurement files, run the judge and report where it wrote.

        Args:
            map_body: The screen map.
            *measures: One measurement body per project file.
            extra: Further command-line arguments.

        Returns:
            ``(exit code, output folder)``.
        """
        write(tmp_path / "map.json", map_body)
        for index, body in enumerate(measures):
            write(tmp_path / "measure" / f"m{index}.measure.json", body)
        (tmp_path / "measure").mkdir(exist_ok=True)
        code = dc.main(
            [
                "--map",
                str(tmp_path / "map.json"),
                "--measure-dir",
                str(tmp_path / "measure"),
                "--out-dir",
                str(tmp_path / "out"),
                *extra,
            ]
        )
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
        out = dc.judge_screen(marked_screen(), {"id": "overview", "status": "skipped", "reason": "no phone"}, DEFAULTS)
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
        (result,) = read(out / "chromium-desktop.fidelity.json")["screens"]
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


def page_link(label, route):
    """Build one page link that goes to a route of the portal (KAN-279).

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
    screen["app"] = {"route": route, "persona": "active"}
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
    context = dc.navigation_context([OVERVIEW, TOKENS], {"overview": overview, "tokens": tokens})
    return dc.judge_screen(OVERVIEW, overview, DEFAULTS, context)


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
                id="a design navigation that leaves the portal on the page",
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
                id="the design opens an unlisted screen, the page leaves the portal",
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
        context = dc.navigation_context(
            [OVERVIEW, TOKENS, other], {"overview": overview, "tokens": tokens, "usage": usage}
        )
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
        context = dc.navigation_context([OVERVIEW, quota], {"overview": overview, "overview_quota": quota_measured})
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
        routeless["app"] = None
        skipped = measured_screen("tokens", status="skipped", reason="phone")
        measured = {"overview": with_navigation("overview", nav_data([], [])), "tokens": skipped}
        context = dc.navigation_context([OVERVIEW, TOKENS, routeless], measured)
        assert context["landings"] == {fp("a"): ("/console", "Overview")}


SITE_HOME = {"to": "route", "name": None, "route": "/"}


class TestDesignLinks:
    """A design link to another address is read, not clicked, and compared like a page link (KAN-336)."""

    @pytest.mark.parametrize(
        ("design", "page", "result", "design_dest", "page_dest"),
        [
            pytest.param(
                design_link("back to orrial.dev", "orrial.dev", "/"),
                page_link("back to orrial.dev", "/"),
                "same",
                SITE_HOME,
                SITE_HOME,
                id="the public site's host names the portal route of the same path",
            ),
            pytest.param(
                design_link("tokens", "www.orrial.dev", "/console/tokens"),
                page_link("tokens", "/console/tokens"),
                "same",
                TOKENS_ROUTE,
                TOKENS_ROUTE,
                id="a site route the map names carries the screen title",
            ),
            pytest.param(
                design_link("back to orrial.dev", "orrial.dev", "/"),
                page_link("back to orrial.dev", "/console/login"),
                "differs",
                SITE_HOME,
                {"to": "route", "name": None, "route": "/console/login"},
                id="another route of the portal",
            ),
            pytest.param(
                design_link("back to orrial.dev", "orrial.dev", "/?from=cancel"),
                page_link("back to orrial.dev", "/"),
                "differs",
                {"to": "route", "name": None, "route": "/?from=cancel"},
                SITE_HOME,
                id="a route is compared exactly, query included",
            ),
            pytest.param(
                design_link("docs", "github.com", "/orrial/uml_tool"),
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
                design_link("back to orrial.dev", "example.com", "/"),
                page_link("back to orrial.dev", "/"),
                "differs",
                {"to": "external", "name": "example.com", "route": None},
                SITE_HOME,
                id="a host that is not the public site is another site, never a portal route",
            ),
            pytest.param(
                design_link("back to orrial.dev", "orrial.dev", "/"),
                page_button("back to orrial.dev"),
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
        (entry,) = judge_nav([design_link("pricing", "orrial.dev", "/pricing")], [])["navigation"]["items"]
        assert entry == {
            "label": "pricing",
            "result": "only_design",
            "design": {"to": "route", "name": None, "route": "/pricing"},
            "page": None,
        }

    def test_a_label_that_is_read_once_and_clicked_once_is_not_guessed(self):
        """Two design items of one label, a link and a click, name two destinations: unmapped."""
        out = judge_nav(
            [design_link("tokens", "orrial.dev", "/console/tokens"), nav_click("tokens", fp("b"))],
            [page_link("tokens", "/console/tokens")],
        )
        (entry,) = out["navigation"]["items"]
        assert entry["result"] == "unmapped"

    def test_an_expected_entry_still_matches_a_read_link_line(self):
        """The expected-clicks key is label and side, whatever kind of design item made the line."""
        screen = {**OVERVIEW, "expected_clicks": [{"label": "pricing", "side": "design", "reason": "r"}]}
        overview = with_navigation("overview", nav_data([design_link("pricing", "orrial.dev", "/pricing")], []))
        context = dc.navigation_context([screen], {"overview": overview})
        assert "navigation" not in dc.judge_screen(screen, overview, DEFAULTS, context)

    @pytest.mark.parametrize(
        "item",
        [
            pytest.param(design_link("a", "orrial.dev", "/", kind="button"), id="a read item that is not a link"),
            pytest.param({**design_link("a", "orrial.dev", "/"), "landing": fp("b")}, id="a read item with a landing"),
            pytest.param(design_link("a", "Orrial.dev", "/"), id="a host that is not lower case"),
            pytest.param(design_link("a", "[::1]", "/"), id="a host with brackets"),
            pytest.param(design_link("a", "orrial.dev", "pricing"), id="a path without a leading slash"),
            pytest.param(design_link("a", "orrial.dev", "//evil.example/"), id="a path that is another site"),
            pytest.param({"label": "a", "kind": "link", "host": "orrial.dev"}, id="a host without a path"),
            pytest.param({"label": "a", "kind": "link", "path": "/"}, id="a path without a host"),
        ],
    )
    def test_a_malformed_read_link_is_that_screens_error(self, item):
        """A read design item must be a link with a plain host and a portal-shaped path, and no landing."""
        out = judge_nav([item], [])
        assert out["verdict"] == "error" and "navigation" in out["reason"]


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
        report = read(out / "chromium-desktop.fidelity.json")
        results = {screen["id"]: screen for screen in report["screens"]}
        assert [entry["result"] for entry in results["overview"]["navigation"]["items"]] == ["differs", "same"]
        assert "navigation" not in results["tokens"]
        assert {screen["verdict"] for screen in report["screens"]} == {"match"}

    def test_a_malformed_record_is_one_screens_error_and_the_run_still_exits_zero(self, run):
        """Hostile navigation in one screen never stops the judge or reddens the job."""
        bad = nav_data([], [])
        bad["design"]["items"] = "x"
        tokens = with_navigation("tokens", nav_data([], [], here=fp("b")))
        code, out = run(
            screen_map(OVERVIEW, TOKENS), measurement("chromium-desktop", with_navigation("overview", bad), tokens)
        )
        assert code == 0
        verdicts = {s["id"]: s["verdict"] for s in read(out / "chromium-desktop.fidelity.json")["screens"]}
        assert verdicts == {"overview": "error", "tokens": "match"}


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
    context = dc.navigation_context([screen, TOKENS], {"overview": overview, "tokens": tokens})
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
DIFFERS = ("manage in stripe", [nav_click("manage in stripe", fp("a"))], [page_link("manage in stripe", "/portal")])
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

    def test_the_committed_billing_entries_hide_both_stripe_lines(self):
        """The design has two Stripe buttons and the page two portal links, so the map records both lines (KAN-337)."""
        screen_map = dc.load_map(Path(__file__).resolve().parents[2] / "e2e" / "design_compare" / "screens.json")
        entries = next(s for s in screen_map["screens"] if s["id"] == "billing")["expected_clicks"]
        labels = ("manage in stripe", "open billing portal")
        # Both buttons do nothing on click in the design; both links open the portal on the page.
        design = [nav_click(label, fp("a")) for label in labels]
        page = [page_link(label, "/console/billing/portal") for label in labels]
        assert "navigation" not in judge_expected(entries, design, page)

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
        context = dc.navigation_context([screen], {"overview": overview})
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
        report = read(out / "chromium-desktop.fidelity.json")
        results = {s["id"]: s for s in report["screens"]}
        assert [item["label"] for item in results["overview"]["navigation"]["items"]] == ["delete account"]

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
            pytest.param({"app": None}, id="a screen with no real page"),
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

    def test_a_well_formed_list_loads(self, tmp_path):
        """Two entries with a name, a label and a reason load."""
        listed = [never(), never("top_bar_subtitle", "Top bar subtitle")]
        assert self._load(tmp_path, listed)["never_compared"] == listed

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param({"name": "a"}, id="not a list"),
            pytest.param([], id="an empty list"),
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
    """The map key ``design.nav_scope`` (KAN-279): one selector for the design's product area."""

    def test_the_loader_accepts_a_selector_string(self, tmp_path):
        """A non-empty string is accepted."""
        screen = marked_screen()
        screen["design"]["nav_scope"] = "#dc-root > div"
        write(tmp_path / "map.json", screen_map(screen))
        assert dc.load_map(tmp_path / "map.json")["screens"]

    @pytest.mark.parametrize("value", ["", "   ", None, 1, True, ["a"], {"a": 1}])
    def test_the_loader_refuses_anything_else(self, tmp_path, value):
        """An empty, blank or non-string scope is refused, naming the key."""
        screen = marked_screen()
        screen["design"]["nav_scope"] = value
        write(tmp_path / "map.json", screen_map(screen))
        with pytest.raises(dc.InputError, match="nav_scope"):
            dc.load_map(tmp_path / "map.json")


class TestMain:
    """The command line: files written, exit codes, summary counts."""

    def test_exit_zero_and_files_written_for_a_clean_run(self, run):
        """Exit zero and files written for a clean run."""
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        assert read(out / "chromium-desktop.fidelity.json")["screens"][0]["verdict"] == "match"
        assert read(out / "summary.json")["findings"] == 0

    def test_differences_still_exit_zero(self, run):
        """Differences still exit zero."""
        screen = measured_screen()
        screen["app"] = {"regions": {"sidebar": measured(box(w=900))}}
        code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", screen))
        assert code == 0
        assert read(out / "summary.json")["findings"] == 1

    def test_an_empty_measure_folder_writes_a_summary_and_no_project_files(self, run, tmp_path):
        """An empty measure folder writes a summary and no project files."""
        code, out = run(screen_map(marked_screen()))
        assert code == 0
        assert read(out / "summary.json")["projects"] == []
        assert list(out.glob("*.fidelity.json")) == []

    def test_a_missing_measure_folder_means_the_spec_did_not_run_and_is_not_exit_two(self, tmp_path):
        """A missing measure folder means the spec did not run and is not exit two."""
        write(tmp_path / "map.json", screen_map(marked_screen()))
        code = dc.main(
            [
                "--map",
                str(tmp_path / "map.json"),
                "--measure-dir",
                str(tmp_path / "nope"),
                "--out-dir",
                str(tmp_path / "out"),
            ]
        )
        assert code == 0
        summary = read(tmp_path / "out" / "summary.json")
        assert summary["projects"] == [] and summary["measure_dir_found"] is False

    def test_the_summary_names_the_expected_projects_that_left_no_measurement(self, run):
        """The summary names the expected projects that left no measurement."""
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        summary = read(out / "summary.json")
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
        assert read(out / "summary.json")["coverage"] == {"lowest": 0.6, "highest": 1.2}
        assert "regions cover 0.6% to 1.2% of each screen" in capsys.readouterr().err

    def test_without_any_blocks_record_the_coverage_is_unknown_not_zero(self, run, capsys):
        """No screen carries a blocks record (an older producer): the summary says null and the line stays quiet."""
        _code, out = run(screen_map(marked_screen()), measurement("chromium-desktop", measured_screen()))
        assert read(out / "summary.json")["coverage"] is None
        assert "cover" not in capsys.readouterr().err

    def test_a_screen_nobody_compared_does_not_count_towards_the_coverage(self, run):
        """A skipped screen has no record, so it cannot lower the coverage figure."""
        skipped = {"id": "overview", "status": "skipped", "reason": "no phone"}
        _code, out = run(screen_map(marked_screen()), measurement("iphone", skipped))
        assert read(out / "summary.json")["coverage"] is None

    def test_the_numbers_never_change_a_verdict(self):
        """Low coverage, 50 unlisted blocks and a 500 px taller page are still a match (owner decision, KAN-332)."""
        many = [box(10 + 70 * (n % 10), 300 + 70 * (n // 10), 60, 60) for n in range(50)]  # distinct, so none merge
        screen = measured_screen(blocks=many, page_box={"w": 1000, "h": 800})
        screen["app"]["page_box"] = {"w": 1000, "h": 1300}
        out = dc.judge_screen(marked_screen(), screen, DEFAULTS)
        assert out["verdict"] == "match" and out["findings"] == []
        assert len(out["blocks"]["app"]["unlisted"]) == 50 and out["blocks"]["app"]["page_height"] == 1300.0

    def test_no_project_is_missing_when_all_five_measured(self, run):
        """No project is missing when all five measured."""
        measures = [measurement(name, measured_screen()) for name in dc.EXPECTED_PROJECTS]
        _code, out = run(screen_map(marked_screen()), *measures)
        assert read(out / "summary.json")["projects_missing"] == []

    def test_a_missing_map_is_exit_two(self, tmp_path):
        """A missing map is exit two."""
        (tmp_path / "m").mkdir()
        code = dc.main(
            [
                "--map",
                str(tmp_path / "nope.json"),
                "--measure-dir",
                str(tmp_path / "m"),
                "--out-dir",
                str(tmp_path / "out"),
            ]
        )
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
        code = dc.main(
            [
                "--map",
                str(tmp_path / "map.json"),
                "--measure-dir",
                str(tmp_path / "measure"),
                "--out-dir",
                str(tmp_path / "out"),
            ]
        )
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
        unmarked = {
            "id": "tokens",
            "marked": False,
            "design": {"page": "console.dc.html"},
            "app": {"route": "/console/tokens", "persona": "active"},
        }
        orphan = {
            "id": "plan",
            "marked": False,
            "design": {"page": "console.dc.html"},
            "app": None,
            "no_counterpart": "no change-plan page yet",
        }
        code, out = run(
            screen_map(marked_screen(), unmarked, unmarked | {"id": "usage"}, orphan),
            measurement("chromium-desktop", measured_screen()),
        )
        assert code == 0
        counts = read(out / "summary.json")["status_counts"]
        assert counts == {"marked": 1, "not_marked": 2, "no_counterpart": 1}

    def test_summary_counts_compared_skipped_and_errors_across_projects(self, run):
        """Summary counts compared skipped and errors across projects."""
        ok = measurement("chromium-desktop", measured_screen())
        phone = measurement("iphone", {"id": "overview", "status": "skipped", "reason": "design has no phone layout"})
        missing = measurement("firefox-desktop")
        code, out = run(screen_map(marked_screen()), ok, phone, missing)
        assert code == 0
        summary = read(out / "summary.json")
        assert (summary["compared"], summary["not_compared"], summary["errors"]) == (1, 1, 1)
        assert summary["projects"] == ["chromium-desktop", "firefox-desktop", "iphone"]

    def test_every_screen_the_map_marks_appears_in_every_project_file(self, run):
        """Every screen the map marks appears in every project file."""
        second = marked_screen("signin") | {"app": {"route": "/console/login", "persona": None}}
        code, out = run(screen_map(marked_screen(), second), measurement("chromium-desktop", measured_screen()))
        assert code == 0
        verdicts = {s["id"]: s["verdict"] for s in read(out / "chromium-desktop.fidelity.json")["screens"]}
        assert verdicts == {"overview": "match", "signin": "error"}

    def test_a_screen_measured_but_not_in_the_map_is_ignored(self, run):
        """A screen measured but not in the map is ignored."""
        code, out = run(
            screen_map(marked_screen()), measurement("chromium-desktop", measured_screen(), measured_screen("ghost"))
        )
        assert code == 0
        assert [s["id"] for s in read(out / "chromium-desktop.fidelity.json")["screens"]] == ["overview"]

    def test_the_out_dir_is_created_even_with_no_input_files(self, run):
        """The out dir is created even with no input files."""
        code, out = run(screen_map())
        assert code == 0 and out.is_dir()
