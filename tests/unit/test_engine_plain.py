"""L1 unit suite: the engine's plain-language layer (R-C3, DC-14; carried from KAN-278).

``engine/plain.py`` is the one place that validates a finding and its display text, writes the
sentence a person reads, folds the same difference seen in several browsers into one, and orders
differences by how large they are. The readers import it, so they cannot describe a difference in
two ways. No file, browser or network is involved; the module is pure.

What is pinned here: the exact wording (golden sentences), the folding rule (within 1 of the
cluster's smallest value, compared in whole hundredths, no chaining), the order, and the trust
boundary (a hostile or malformed record is refused, never shown).
"""

from __future__ import annotations

import importlib.util
import math
import random
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

_ENGINE = Path(__file__).resolve().parents[2] / "engine"


def _load() -> ModuleType:
    """Load the plain-language module by file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("engine_plain_l1", _ENGINE / "plain.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dp = _load()

LABELS = {"topbar": "Top bar", "card": "Sign-in card", "header": "Page header", "meter": "Usage card"}


def layout(region="topbar", axis="h", delta=-10.0, tolerance=8, relative_to=None, **extra) -> dict[str, Any]:
    """Build a raw layout finding as the judge writes it.

    Args:
        region: The region id.
        axis: ``x``, ``y``, ``w`` or ``h``.
        delta: Page value minus design value.
        tolerance: The tolerance that was exceeded.
        relative_to: The anchor region id, for a relative position.
        **extra: Fields to add or override.

    Returns:
        The finding.
    """
    body: dict[str, Any] = {
        "kind": "layout",
        "region": region,
        "label": LABELS.get(region, "Some block"),
        "axis": axis,
        "design": 100,
        "app": 100 + delta if isinstance(delta, (int, float)) else 0,
        "delta": delta,
        "tolerance": tolerance,
        "text": "judge text that must never be shown",
    }
    if relative_to is not None:
        body["relative_to"] = relative_to
    body.update(extra)
    return body


def colour(region="topbar", prop="bg", delta_e=3.5, tolerance=3.0, **extra) -> dict[str, Any]:
    """Build a raw colour finding.

    Args:
        region: The region id.
        prop: ``bg`` or ``border``.
        delta_e: The measured distance.
        tolerance: The tolerance that was exceeded.
        **extra: Fields to add or override.

    Returns:
        The finding.
    """
    body: dict[str, Any] = {
        "kind": "colour",
        "region": region,
        "label": LABELS.get(region, "Some block"),
        "property": prop,
        "design": "rgb(1, 2, 3)",
        "app": "rgb(4, 5, 6)",
        "delta_e": delta_e,
        "tolerance": tolerance,
    }
    body.update(extra)
    return body


REGIONS = {name: dp.Region(label, ()) for name, label in LABELS.items()}


def parse(raw: dict[str, Any]):
    """Parse a raw finding with the usual region names known.

    Args:
        raw: The finding.

    Returns:
        The parsed finding.
    """
    return dp.parse_finding(raw, REGIONS)


def say(raw: dict[str, Any]) -> str:
    """Write the sentence for a raw finding.

    Args:
        raw: The finding.

    Returns:
        The sentence.
    """
    return dp.describe(parse(raw))


class TestSentences:
    """The wording a person reads."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (layout(axis="h", delta=-10.0), "Top bar is 10 px shorter than in the design"),
            (layout(axis="h", delta=12.0), "Top bar is 12 px taller than in the design"),
            (layout(axis="w", delta=-48.0), "Top bar is 48 px narrower than in the design"),
            (layout(axis="w", delta=159.84), "Top bar is 160 px wider than in the design"),
            (layout(region="card", axis="y", delta=-62.0), "Sign-in card sits 62 px higher than in the design"),
            (layout(region="card", axis="y", delta=20.0), "Sign-in card sits 20 px lower than in the design"),
            (layout(region="card", axis="x", delta=24.0), "Sign-in card sits 24 px further right than in the design"),
            (layout(region="card", axis="x", delta=-24.0), "Sign-in card sits 24 px further left than in the design"),
            (layout(axis="h", delta=0.4, tolerance=0.3), "Top bar is 1 px taller than in the design"),
            (colour(prop="bg", delta_e=3.5), "Top bar background colour is slightly different from the design"),
            (colour(prop="border", delta_e=3.5), "Top bar border colour is slightly different from the design"),
            (colour(prop="bg", delta_e=6.0), "Top bar background colour is clearly different from the design"),
            (colour(prop="bg", delta_e=5.99), "Top bar background colour is slightly different from the design"),
            (
                {
                    "kind": "colour_missing",
                    "region": "topbar",
                    "label": "Top bar",
                    "property": "border",
                    "side": "design",
                },
                "Top bar has a border colour on the page that the design does not",
            ),
            (
                {"kind": "colour_missing", "region": "topbar", "label": "Top bar", "property": "bg", "side": "app"},
                "Top bar has a background colour in the design that the page lacks",
            ),
            (
                {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "app"},
                "Top bar is missing from the page",
            ),
            (
                {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "design"},
                "Top bar is missing from the design",
            ),
            (
                {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "both"},
                "Top bar is missing from both the page and the design",
            ),
        ],
    )
    def test_golden_sentences(self, raw, expected):
        """Golden sentences."""
        assert say(raw) == expected

    def test_a_relative_position_names_the_anchor_by_its_validated_label(self):
        """A relative position names the anchor by its validated label."""
        raw = layout(region="header", axis="y", delta=5.0, relative_to="card")
        assert say(raw) == "Page header sits 5 px lower than in the design (measured inside Sign-in card)"

    def test_a_relative_size_has_no_anchor_note(self):
        """A relative region's width is not a position, so it has no anchor note."""
        raw = layout(region="header", axis="w", delta=20.0, relative_to="card")
        assert "measured inside" not in say(raw)

    def test_the_judges_own_text_is_never_used(self):
        """The judge's own text is never used."""
        assert "never be shown" not in say(layout())

    def test_a_pixel_amount_is_never_below_one(self):
        """A pixel amount is never below one."""
        assert " 1 px " in say(layout(axis="h", delta=-0.2, tolerance=0.1))


class TestParse:
    """The trust boundary: what is refused."""

    def test_a_good_finding_parses(self):
        """A good finding parses."""
        finding = parse(layout())
        assert finding.kind == "layout" and finding.label == "Top bar" and finding.axis == "h"

    @pytest.mark.parametrize(
        "label",
        [
            "<script>alert(1)</script>",
            'Top "bar"',
            "Top\nbar",
            "",
            "x" * 41,
            "meter_first",
            "@octocat",
            "Top bar\n",
            " Top",
        ],
    )
    def test_a_hostile_label_is_refused(self, label):
        """A hostile label is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(label=label))

    @pytest.mark.parametrize("region", ["", "a b", "x" * 65, "<b>", "a\n"])
    def test_a_bad_region_id_is_refused(self, region):
        """A bad region id is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(region=region))

    @pytest.mark.parametrize("tolerance", [0, -1, math.inf, math.nan, True, "8", None])
    def test_a_tolerance_that_is_not_a_positive_number_is_refused(self, tolerance):
        """A tolerance that is not a positive number is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(tolerance=tolerance))

    @pytest.mark.parametrize("huge", [10**400, -(10**400)])
    @pytest.mark.parametrize("field", ["delta", "tolerance"])
    def test_a_huge_integer_is_refused_not_an_overflow(self, huge, field):
        """A huge JSON integer is a PlainError, never an OverflowError."""
        with pytest.raises(dp.PlainError):
            parse(layout(**{field: huge}))
        with pytest.raises(dp.PlainError):
            parse(colour(delta_e=huge))

    @pytest.mark.parametrize("delta", [math.inf, -math.inf, math.nan, 1e9, True, "5", None])
    def test_a_delta_that_is_not_a_sane_number_is_refused(self, delta):
        """A delta that is not a sane number is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(delta=delta))

    @pytest.mark.parametrize("tolerance", [0, -1, math.nan, None])
    def test_a_colour_tolerance_that_is_not_above_zero_is_refused(self, tolerance):
        """A colour tolerance that is not above zero is refused."""
        with pytest.raises(dp.PlainError):
            parse(colour(tolerance=tolerance))

    @pytest.mark.parametrize("delta_e", [math.inf, math.nan, -1, 1e9, True, None])
    def test_a_bad_delta_e_is_refused(self, delta_e):
        """A bad delta E is refused."""
        with pytest.raises(dp.PlainError):
            parse(colour(delta_e=delta_e))

    @pytest.mark.parametrize(
        "raw",
        [
            layout(kind="mystery"),
            layout(axis="z"),
            colour(prop="outline"),
            {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "elsewhere"},
            {"kind": "colour_missing", "region": "topbar", "label": "Top bar", "property": "bg", "side": "both"},
            "not an object",
            None,
            [],
        ],
    )
    def test_a_malformed_finding_is_refused(self, raw):
        """A malformed finding is refused."""
        with pytest.raises(dp.PlainError):
            parse(raw)

    def test_a_relative_to_that_names_no_region_is_refused(self):
        """A relative_to that names no region of the screen is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(axis="y", relative_to="ghost"))

    def test_a_relative_to_with_a_bad_name_is_refused(self):
        """A relative_to with a bad name is refused."""
        with pytest.raises(dp.PlainError):
            parse(layout(axis="y", relative_to="<b>"))

    def test_the_regions_parse_regions_returns_work_directly_as_the_anchor_source(self):
        """The mapping parse_regions returns works directly as the anchor source."""
        regions = dp.parse_regions(
            [
                {"name": "card", "label": "Sign-in card", "checked": []},
                {"name": "header", "label": "Page header", "checked": []},
            ]
        )
        finding = dp.parse_finding(layout(region="header", axis="y", delta=5.0, relative_to="card"), regions)
        assert dp.describe(finding).endswith("(measured inside Sign-in card)")

    def test_regions_are_validated_with_their_labels_and_checked_words(self):
        """Regions are validated with their labels and checked words."""
        regions = dp.parse_regions([{"name": "topbar", "label": "Top bar", "checked": ["width", "colour"]}])
        assert regions == {"topbar": dp.Region("Top bar", ("width", "colour"))}

    @pytest.mark.parametrize(
        "raw",
        [
            [{"name": "topbar", "label": "<b>", "checked": []}],
            [{"name": "topbar", "label": "Top bar", "checked": ["<b>"]}],
            [{"name": "topbar", "label": "Top bar", "checked": "width"}],
            [{"name": "topbar", "label": "Top bar"}],
            [{"name": "a b", "label": "Top bar", "checked": []}],
            [{"name": "topbar", "label": "Top bar", "checked": []}] * 2,
            {"name": "topbar"},
            [{"name": "r%d" % i, "label": "Top bar", "checked": []} for i in range(201)],
        ],
    )
    def test_bad_regions_are_refused(self, raw):
        """Bad regions are refused."""
        with pytest.raises(dp.PlainError):
            dp.parse_regions(raw)

    @pytest.mark.parametrize(
        "title",
        [
            pytest.param("<script>", id="markup"),
            pytest.param("a > b", id="a closing angle bracket"),
            pytest.param("a < b", id="an opening angle bracket"),
            pytest.param("a\ud800b", id="a lone surrogate"),
            pytest.param("a\ue000b", id="a private-use character"),
            pytest.param("a\u0378b", id="an unassigned code point"),
            pytest.param("", id="empty"),
            pytest.param("   ", id="blank"),
            pytest.param("x" * 201, id="past 200 characters"),
            pytest.param("a\nb", id="a newline"),
            pytest.param("a\u2028b", id="a line separator"),
            pytest.param("a\u2029b", id="a paragraph separator"),
            pytest.param("a\u202eb", id="a direction override"),
            pytest.param(None, id="null"),
            pytest.param(3, id="a number"),
        ],
    )
    def test_a_bad_title_is_refused(self, title):
        """A title that could break out of its place is refused."""
        with pytest.raises(dp.PlainError):
            dp.parse_title(title)

    @pytest.mark.parametrize(
        "title",
        ["Sign-in", "Billing & plans", "Console — Usage (beta)", "Übersicht", "x" * 200],
    )
    def test_a_good_title_is_returned_as_written(self, title):
        """A design export's own title passes, whatever its alphabet."""
        assert dp.parse_title(title) == title


class TestSize:
    """How large a finding is, as a multiple of its tolerance."""

    def test_layout_is_the_gap_over_the_tolerance(self):
        """Layout is the gap over the tolerance."""
        assert dp.size(parse(layout(delta=-66.0, tolerance=8))) == pytest.approx(8.25)

    def test_colour_is_the_distance_over_the_tolerance(self):
        """Colour is the distance over the tolerance."""
        assert dp.size(parse(colour(delta_e=3.2, tolerance=3.0))) == pytest.approx(3.2 / 3.0)

    def test_layout_and_colour_are_capped_at_99(self):
        """Layout and colour are capped at 99."""
        assert dp.size(parse(layout(delta=800.0, tolerance=8))) == 99.0
        assert dp.size(parse(colour(delta_e=900.0, tolerance=1.0))) == 99.0

    def test_a_one_sided_colour_counts_two_and_a_missing_region_a_hundred(self):
        """A one-sided colour counts two and a missing region a hundred."""
        one = {"kind": "colour_missing", "region": "topbar", "label": "Top bar", "property": "bg", "side": "app"}
        gone = {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "app"}
        assert dp.size(parse(one)) == 2.0 and dp.size(parse(gone)) == 100.0


def fold_one(**by_project: list[dict[str, Any]]):
    """Fold raw findings given per browser.

    Args:
        **by_project: Browser project name to its raw findings.

    Returns:
        The differences.
    """
    return dp.fold({name: [parse(raw) for raw in raws] for name, raws in by_project.items()})


class TestFold:
    """Several browsers, one difference."""

    def test_the_same_gap_in_three_browsers_is_one_difference_naming_all_three(self):
        """The same gap in three browsers is one difference naming all three."""
        out = fold_one(a=[layout()], b=[layout()], c=[layout()])
        assert len(out) == 1 and out[0].projects == ("a", "b", "c")

    def test_a_pair_across_a_rounding_boundary_is_one_difference(self):
        """A pair across a rounding boundary is one difference."""
        out = fold_one(a=[layout(delta=-190.4)], b=[layout(delta=-190.6)])
        assert len(out) == 1

    def test_exactly_one_apart_folds_even_where_floats_disagree(self):
        """Exactly one apart folds even where floating point disagrees."""
        assert 128.3 - 127.3 > 1.0
        out = fold_one(a=[layout(delta=-127.3)], b=[layout(delta=-128.3)])
        assert len(out) == 1

    def test_hundredths_are_rounded_not_truncated(self):
        """Hundredths are rounded, not truncated (9.28 * 100 is 927.999...)."""
        assert int(9.28 * 100) != round(9.28 * 100)
        assert len(fold_one(a=[layout(delta=-9.28)], b=[layout(delta=-10.28)])) == 1

    def test_more_than_one_apart_is_two_differences(self):
        """More than one apart is two differences."""
        out = fold_one(a=[layout(delta=-189.5)], b=[layout(delta=-190.6)])
        assert len(out) == 2

    def test_opposite_directions_never_fold(self):
        """Opposite directions never fold."""
        assert len(fold_one(a=[layout(delta=-10)], b=[layout(delta=10)])) == 2

    def test_different_axes_regions_and_kinds_never_fold(self):
        """Different axes, regions and kinds never fold."""
        out = fold_one(
            a=[layout(axis="h", delta=-10), layout(axis="w", delta=-10), layout(region="card", axis="h", delta=-10)],
            b=[colour(delta_e=10)],
        )
        assert len(out) == 4

    def test_a_chain_of_small_steps_does_not_melt_into_one(self):
        """A chain of small steps does not melt into one."""
        out = fold_one(a=[layout(delta=-10.0)], b=[layout(delta=-10.9)], c=[layout(delta=-11.8)])
        assert [d.projects for d in out] == [("c",), ("a", "b")]

    def test_the_sentence_follows_the_largest_value(self):
        """The sentence follows the largest value."""
        (out,) = fold_one(a=[layout(delta=-10.0)], b=[layout(delta=-10.6)])
        assert out.text == "Top bar is 11 px shorter than in the design"

    def test_colour_folds_on_the_distance_and_the_property(self):
        """Colour folds on the distance and the property."""
        assert len(fold_one(a=[colour(delta_e=4.0)], b=[colour(delta_e=4.9)])) == 1
        assert len(fold_one(a=[colour(prop="bg")], b=[colour(prop="border")])) == 2

    def test_one_sided_colour_and_missing_fold_only_with_the_same_side(self):
        """One-sided colour and missing regions fold only with the same side."""

        def one(side):
            """Build a one-sided colour finding."""
            return {"kind": "colour_missing", "region": "topbar", "label": "Top bar", "property": "bg", "side": side}

        def gone(side):
            """Build a missing-region finding."""
            return {"kind": "missing", "region": "topbar", "label": "Top bar", "side": side}

        assert len(fold_one(a=[one("app")], b=[one("app")])) == 1
        assert len(fold_one(a=[one("app")], b=[one("design")])) == 2
        assert len(fold_one(a=[gone("app")], b=[gone("both")])) == 2

    def test_a_browser_with_no_findings_is_simply_absent(self):
        """A browser with no findings is simply absent."""
        out = fold_one(a=[layout()], b=[])
        assert out[0].projects == ("a",)

    def test_differences_are_ordered_largest_first_then_by_label_then_text(self):
        """Differences are ordered largest first, then by label, then by text."""
        out = fold_one(
            a=[
                colour(delta_e=3.2),
                layout(delta=-66.0),
                {"kind": "missing", "region": "meter", "label": "Usage card", "side": "app"},
                layout(region="card", axis="h", delta=-16.0),
                layout(region="header", axis="h", delta=-16.0),
            ]
        )
        assert [d.label for d in out] == ["Usage card", "Top bar", "Page header", "Sign-in card", "Top bar"]
        assert out[0].size == 100.0 and out[1].size > out[-1].size

    def test_a_capped_gap_still_sorts_below_a_missing_region(self):
        """A capped gap still sorts below a missing region."""
        gone = {"kind": "missing", "region": "meter", "label": "Usage card", "side": "app"}
        out = fold_one(a=[layout(delta=-800.0), gone])
        assert [d.kind for d in out] == ["missing", "layout"] and out[1].size == 99.0

    def test_equal_size_and_label_are_ordered_by_sentence(self):
        """Equal size and label are ordered by sentence."""
        out = fold_one(a=[layout(axis="w", delta=-16.0), layout(axis="h", delta=-16.0)])
        assert [d.text for d in out] == sorted(d.text for d in out)

    def test_one_sided_colours_of_different_properties_never_fold(self):
        """One-sided colours of different properties never fold."""
        bg = {"kind": "colour_missing", "region": "topbar", "label": "Top bar", "property": "bg", "side": "app"}
        border = {**bg, "property": "border"}
        assert len(fold_one(a=[bg], b=[border])) == 2

    def test_differences_of_one_kind_at_different_sizes_share_a_key(self):
        """Two differences of the same region, kind, axis and direction share a key; others do not."""
        out = fold_one(a=[layout(delta=-10.0), layout(axis="w", delta=-10.0)], b=[layout(delta=-18.0)])
        heights = [d for d in out if "shorter" in d.text]
        assert len(heights) == 2 and heights[0].key == heights[1].key
        (width,) = [d for d in out if "narrower" in d.text]
        assert width.key != heights[0].key

    def test_an_empty_input_folds_to_nothing(self):
        """An empty input folds to nothing."""
        assert dp.fold({}) == [] and dp.fold({"a": []}) == []


finding_values = st.lists(
    st.tuples(
        st.sampled_from(["a", "b", "c"]),
        st.sampled_from(["topbar", "card"]),
        st.sampled_from(["h", "w"]),
        st.floats(min_value=9.0, max_value=40.0, allow_nan=False).map(lambda v: round(v, 2)),
        st.sampled_from([-1, 1]),
    ),
    min_size=1,
    max_size=14,
    unique_by=lambda t: (t[0], t[1], t[2], t[4]),
)


def _fold_from(rows):
    """Fold generated layout rows.

    Args:
        rows: ``(project, region, axis, size, sign)`` tuples.

    Returns:
        The differences.
    """
    by_project: dict[str, list[Any]] = {}
    for project, region, axis, size, sign in rows:
        by_project.setdefault(project, []).append(parse(layout(region=region, axis=axis, delta=size * sign)))
    return dp.fold(by_project)


class TestFoldProperties:
    """Properties that must hold for every input."""

    @given(rows=finding_values, seed=st.integers(0, 10_000))
    @settings(max_examples=150, deadline=None)
    def test_the_order_of_the_input_never_changes_the_result(self, rows, seed):
        """The order of the input never changes the result."""
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        assert _fold_from(rows) == _fold_from(shuffled)

    @given(rows=finding_values)
    @settings(max_examples=150, deadline=None)
    def test_every_finding_lands_in_exactly_one_difference(self, rows):
        """Every finding lands in exactly one difference."""
        out = _fold_from(rows)
        assert sum(len(d.values) for d in out) == len(rows)

    @given(rows=finding_values)
    @settings(max_examples=150, deadline=None)
    def test_the_members_of_a_difference_are_within_one_of_its_smallest(self, rows):
        """The members of a difference are within one of its smallest."""
        for d in _fold_from(rows):
            assert round(max(d.values) * 100) - round(min(d.values) * 100) <= 100

    @given(rows=finding_values)
    @settings(max_examples=100, deadline=None)
    def test_the_result_is_sorted_largest_first(self, rows):
        """The result is sorted largest first."""
        sizes = [d.size for d in _fold_from(rows)]
        assert sizes == sorted(sizes, reverse=True)


def count(region="topbar", design=3, app=2, **extra) -> dict[str, Any]:
    """Build a raw count finding as the judge writes it (KAN-283).

    Args:
        region: The region id.
        design: How many items the design holds.
        app: How many items the page holds.
        **extra: Fields to add or override.

    Returns:
        The finding.
    """
    body: dict[str, Any] = {
        "kind": "count",
        "region": region,
        "label": "Top row",
        "design": design,
        "app": app,
        "text": "judge text that must never be shown",
    }
    body.update(extra)
    return body


class TestCounts:
    """The child-count finding (KAN-283): validation, wording, ranking, folding."""

    @pytest.mark.parametrize(
        ("design", "app", "expected"),
        [
            (3, 2, "Top row: 2 items on the page, 3 in the design"),
            (2, 3, "Top row: 3 items on the page, 2 in the design"),
            (1, 2, "Top row: 2 items on the page, 1 in the design"),
            (2, 1, "Top row: 1 item on the page, 2 in the design"),
            (4, 0, "Top row: 0 items on the page, 4 in the design"),
            (0, 4, "Top row: 4 items on the page, 0 in the design"),
        ],
    )
    def test_golden_sentences(self, design, app, expected):
        """The sentence names the page first, uses the noun once, and agrees with a lone item."""
        assert say(count(design=design, app=app)) == expected

    def test_the_judges_own_text_is_never_used(self):
        """The judge's own text is never shown."""
        assert "never be shown" not in say(count())

    def test_every_kind_has_its_own_sentence_size_and_parser(self):
        """A kind added to KINDS needs a sample, a sentence, a size and a parser: none falls through to "missing"."""
        base = {"region": "topbar", "label": "Top bar", "side": "app"}
        samples = {
            "layout": layout(),
            "colour": colour(),
            "colour_missing": {"kind": "colour_missing", "property": "bg", **base},
            "missing": {"kind": "missing", **base},
            "count": count(),
        }
        assert set(samples) == set(dp.KINDS)
        for kind, raw in samples.items():
            finding = parse(raw)
            assert (kind == "missing") == ("is missing from" in dp.describe(finding)), kind
            assert dp.size(finding) > 0 and dp.fold({"a": [finding]})[0].kind == kind

    def test_a_kind_without_a_parser_is_refused_not_read_as_missing(self, monkeypatch):
        """A kind that passes the allow-list but has no branch fails loudly (guards the next added kind)."""
        monkeypatch.setattr(dp, "KINDS", (*dp.KINDS, "novel"))
        with pytest.raises(dp.PlainError, match="no parser"):
            parse({"kind": "novel", "region": "topbar", "label": "Top bar"})

    def test_a_good_finding_parses_with_both_numbers(self):
        """A good count finding keeps both integers and no axis, property or tolerance."""
        finding = parse(count(design=3, app=2))
        assert (finding.kind, finding.design_count, finding.app_count) == ("count", 3, 2)
        assert finding.axis is None and finding.prop is None and finding.tolerance is None

    def test_the_cap_is_inclusive(self):
        """Exactly the cap parses; the contract test pins it equal to the judge's."""
        assert dp.MAX_CHILDREN == 1000
        assert parse(count(design=1000, app=0)).design_count == 1000

    @pytest.mark.parametrize("bad", [True, 2.5, "3", -1, 1001, 10**30, None, [3], float("nan")])
    @pytest.mark.parametrize("field", ["design", "app"])
    def test_a_number_that_is_not_a_sane_count_is_refused(self, bad, field):
        """A bool, float, string, negative, over-cap, huge, missing or NaN count is refused."""
        with pytest.raises(dp.PlainError):
            parse(count(**{field: bad}))

    def test_a_missing_number_is_refused(self):
        """A count finding without one of its numbers is refused."""
        raw = count()
        del raw["app"]
        with pytest.raises(dp.PlainError):
            parse(raw)

    def test_equal_numbers_are_a_contradiction_and_refused(self):
        """A count finding that states equal numbers is a producer fault, not a difference."""
        with pytest.raises(dp.PlainError):
            parse(count(design=2, app=2))

    def test_a_hostile_label_or_region_is_refused_like_any_finding(self):
        """The shared label and region rules apply."""
        with pytest.raises(dp.PlainError):
            parse(count(label="<b>"))
        with pytest.raises(dp.PlainError):
            parse(count(region="a b"))

    def test_other_kinds_carry_no_counts(self):
        """Layout and colour findings keep ``None`` for the counts."""
        assert parse(layout()).design_count is None and parse(colour()).app_count is None

    def test_a_count_is_as_large_as_a_missing_region(self):
        """A count difference ranks with a missing region and above any capped gap."""
        gone = {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "app"}
        assert dp.size(parse(count())) == dp.size(parse(gone)) == 100.0
        assert dp.size(parse(count())) > dp.size(parse(layout(delta=-800.0)))

    def test_item_count_is_a_word_a_matching_region_can_list(self):
        """``item count`` is one of the words regions say they were checked on."""
        regions = dp.parse_regions([{"name": "topbar", "label": "Top bar", "checked": ["width", "item count"]}])
        assert regions["topbar"].checked == ("width", "item count")

    def test_the_same_numbers_in_three_browsers_are_one_difference(self):
        """The same two numbers in three browsers fold into one difference naming all three."""
        out = fold_one(a=[count()], b=[count()], c=[count()])
        assert len(out) == 1 and out[0].projects == ("a", "b", "c")
        assert out[0].text == "Top row: 2 items on the page, 3 in the design" and out[0].kind == "count"

    def test_different_numbers_are_separate_differences_sharing_a_key(self):
        """3 against 2 and 4 against 2 stay apart (never folded under one number) but share a key."""
        out = fold_one(a=[count(design=3, app=2)], b=[count(design=3, app=2)], c=[count(design=4, app=2)])
        assert sorted(d.projects for d in out) == [("a", "b"), ("c",)]
        assert out[0].key == out[1].key

    def test_numbers_one_apart_never_fold(self):
        """Counts one apart are still different counts (the pixel window must not apply)."""
        assert len(fold_one(a=[count(design=3, app=2)], b=[count(design=2, app=1)])) == 2

    def test_a_swapped_pair_is_not_the_same_difference(self):
        """2 on the page and 3 in the design is not 3 on the page and 2 in the design."""
        assert len(fold_one(a=[count(design=3, app=2)], b=[count(design=2, app=3)])) == 2

    def test_a_count_never_folds_with_another_kind_or_region(self):
        """A count and a missing region of one region, or counts of two regions, stay apart."""
        gone = {"kind": "missing", "region": "topbar", "label": "Top bar", "side": "app"}
        assert len(fold_one(a=[count(), gone])) == 2
        assert len(fold_one(a=[count(), count(region="card")])) == 2

    def test_a_count_sorts_with_missing_regions_above_layout_gaps(self):
        """Counts and missing regions come first, then layout and colour by size."""
        out = fold_one(a=[layout(delta=-800.0), count(), colour(delta_e=60.0)])
        assert [d.kind for d in out] == ["count", "layout", "colour"]


class TestBrowsersAndVerdicts:
    """Names and the worst verdict."""

    def test_known_projects_have_display_names(self):
        """The engine's configured browser has a display name."""
        assert dp.browser_name("chromium") == "Chromium"

    def test_an_unknown_project_is_called_by_its_own_name(self):
        """An unknown project is called by its own name."""
        assert dp.browser_name("edge-desktop") == "edge-desktop"

    def test_the_worst_verdict_wins(self):
        """The worst verdict wins."""
        assert dp.worst_verdict(["match", "differs", "error"]) == "error"
        assert dp.worst_verdict(["match", "differs"]) == "differs"
        assert dp.worst_verdict(["match", "match"]) == "match"

    def test_projects_not_compared_do_not_count(self):
        """Projects not compared do not count."""
        assert dp.worst_verdict(["not_compared", "match"]) == "match"
        assert dp.worst_verdict(["not_compared"]) is None
        assert dp.worst_verdict([]) is None

    def test_an_unknown_verdict_is_refused_not_ignored(self):
        """An unknown verdict is refused, not ignored."""
        with pytest.raises(dp.PlainError):
            dp.worst_verdict(["match", "fine"])

    def test_a_list_of_names_reads_naturally(self):
        """A list of names reads naturally."""
        assert dp.join_words(["Chromium"]) == "Chromium"
        assert dp.join_words(["Chromium", "Firefox"]) == "Chromium and Firefox"
        assert dp.join_words(["Chromium", "Firefox", "WebKit"]) == "Chromium, Firefox and WebKit"


def blocks_record(**over: Any) -> dict[str, Any]:
    """Build a blocks record as the judge writes it.

    Args:
        **over: Fields to override on either side, keyed ``design_...`` / ``app_...``;
            a value of ``None`` removes the field.

    Returns:
        The record.
    """
    side = {"coverage": 38.6, "unlisted": [{"x": 0, "y": 0, "w": 60, "h": 60}], "truncated": 0}
    body = {"design": dict(side), "app": dict(side)}
    for key, value in over.items():
        which, _, field = key.partition("_")
        if value is None:
            body[which].pop(field, None)
        else:
            body[which][field] = value
    return body


class TestBlocks:
    """The blocks record: validation and the shared sentences (KAN-282)."""

    def test_an_absent_record_is_no_data_never_a_fault(self):
        """An absent record is no data, never a fault."""
        assert dp.parse_blocks(None) is None

    def test_a_record_parses_to_both_sides(self):
        """A record parses to both sides."""
        out = dp.parse_blocks(blocks_record())
        assert out is not None
        assert out["app"].coverage == 38.6
        assert out["app"].unlisted == [{"x": 0, "y": 0, "w": 60, "h": 60}]
        assert out["design"].truncated == 0

    def test_truncated_defaults_to_zero_when_absent(self):
        """A side without a truncation count reads zero."""
        out = dp.parse_blocks(blocks_record(design_truncated=None))
        assert out is not None and out["design"].truncated == 0

    def test_the_page_height_is_read_when_present_and_none_when_absent(self):
        """A record from an older producer has no page height; that is no data, not a fault (KAN-332)."""
        old = dp.parse_blocks(blocks_record())
        assert old is not None and old["app"].page_height is None and old["design"].page_height is None
        new = dp.parse_blocks(blocks_record(app_page_height=1023, design_page_height=810.5))
        assert new is not None and new["app"].page_height == 1023.0 and new["design"].page_height == 810.5

    @pytest.mark.parametrize(
        "bad", [0, -1, True, "tall", None, float("nan"), float("inf"), 10**9, dp.BOX_LIMIT + 1, 1e999]
    )
    def test_a_present_page_height_that_is_not_a_positive_bounded_number_is_refused(self, bad):
        """A present page height must be a positive, finite, bounded number, like every other number (KAN-332)."""
        record = blocks_record()
        record["app"]["page_height"] = bad  # set directly: the helper would treat None as "remove the field"
        with pytest.raises(dp.PlainError):
            dp.parse_blocks(record)

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda record: record.update(app="nope"),
            lambda record: record.update(design=None),
            lambda record: record["app"].update(coverage="big"),
            lambda record: record["app"].update(coverage=100.5),
            lambda record: record["app"].update(coverage=-1),
            lambda record: record["app"].update(unlisted="many"),
            lambda record: record["app"].update(unlisted=[{"x": 0, "y": 0, "w": 60}]),  # a side is missing
            lambda record: record["app"].update(unlisted=[{"x": 10**9, "y": 0, "w": 60, "h": 60}]),  # over the bound
            lambda record: record["app"].update(unlisted=[{"x": 0, "y": 0, "w": -5, "h": 60}]),
            lambda record: record["app"].update(unlisted=[{"x": 0, "y": 0, "w": 60, "h": 60}] * 201),  # over the cap
            lambda record: record["app"].update(truncated=-1),
            lambda record: record["app"].update(truncated=True),
        ],
    )
    def test_a_hostile_record_is_refused(self, mutate):
        """A hostile record is refused, never shown."""
        record = blocks_record()
        mutate(record)
        with pytest.raises(dp.PlainError):
            dp.parse_blocks(record)

    def test_the_comment_sentence_names_both_sides_like_the_ticket(self):
        """The comment sentence names both sides like the ticket's example."""
        assert (
            dp.blocks_sentence(5, 3) == "5 blocks on the page and 3 in the design are not compared (see the report)"
        )

    def test_the_comment_sentence_holds_one_side_alone_and_agrees_with_a_singular(self):
        """The comment sentence holds one side alone, and the verb agrees with a singular."""
        assert dp.blocks_sentence(5, 0) == "5 blocks on the page are not compared (see the report)"
        assert dp.blocks_sentence(0, 1) == "1 block in the design is not compared (see the report)"

    def test_zero_blocks_on_both_sides_has_no_sentence(self):
        """Zero blocks on both sides has no sentence."""
        assert dp.blocks_sentence(0, 0) == ""

    def test_the_report_line_names_the_coverages_the_counts_and_the_truncation(self):
        """The report line names the coverages, the counts and the truncation per side."""
        record = dp.parse_blocks(blocks_record(app_coverage=41.2, design_coverage=38.6, design_truncated=2))
        assert record is not None
        assert dp.blocks_report_line(record) == (
            "The listed regions cover 38.6% of the design and 41.2% of the page; "
            "1 block on the page and 1 in the design are not compared "
            "(2 more in the design were not counted)."
        )

    def test_the_report_line_without_truncation_or_design_blocks(self):
        """The report line without truncation or design blocks."""
        record = dp.parse_blocks(blocks_record(design_unlisted=[], design_coverage=100.0))
        assert record is not None
        assert dp.blocks_report_line(record) == (
            "The listed regions cover 100% of the design and 38.6% of the page; "
            "1 block on the page is not compared."
        )


class TestAnchor:
    """The anchor's region id, carried for the readers' compared-here check (KAN-284)."""

    def test_a_relative_position_carries_the_anchor_id_and_the_label(self):
        """The finding keeps the shown label and gains the region id."""
        out = parse(layout(region="card", axis="y", delta=-62.0, relative_to="header"))
        assert out.anchor == "header"
        assert out.anchor_label == LABELS["header"]

    def test_a_size_has_no_anchor_and_an_absolute_position_has_none_either(self):
        """Only a relative position carries an anchor, and only on its position axes."""
        assert parse(layout(region="card", axis="h", delta=-6.0, relative_to="header")).anchor is None
        assert parse(layout(axis="h", delta=-6.0)).anchor is None

    def test_an_unknown_anchor_is_refused(self):
        """An anchor that names no region of the screen is refused, as before."""
        with pytest.raises(dp.PlainError):
            parse(layout(region="card", axis="y", delta=-1.0, relative_to="ghost"))

    def test_the_folded_difference_carries_the_largest_finding_s_anchor(self):
        """The difference carries the anchor of the finding it was written from."""
        out = fold_one(
            chromium=[layout(region="card", axis="y", delta=-5.0, relative_to="header")],
            firefox=[layout(region="card", axis="y", delta=-5.4, relative_to="header")],
        )
        assert len(out) == 1 and out[0].anchor == "header"

    def test_a_difference_without_an_anchor_carries_none(self):
        """An absolute difference carries no anchor."""
        out = fold_one(chromium=[layout(axis="h", delta=-10.0)])
        assert len(out) == 1 and out[0].anchor is None


def texts_record(**over: Any) -> dict[str, Any]:
    """Build a texts record as the judge writes it (KAN-284).

    Args:
        **over: Fields to override on the record; a value of ``None`` removes the field.

    Returns:
        The record.
    """
    entry = {"text": "connect", "region": "topbar"}
    body: dict[str, Any] = {
        "design": [entry, {"text": "usage", "region": None}],
        "app": [{"text": "overview", "region": None}],
        "design_hidden": 2,
        "app_hidden": 1,
        "design_truncated": 0,
        "app_truncated": 0,
    }
    for key, value in over.items():
        if value is None:
            body.pop(key, None)
        else:
            body[key] = value
    return body


class TestTexts:
    """The one-sided texts record: validation, the display gate and the wording (KAN-284)."""

    def test_an_absent_record_is_no_data_never_a_fault(self):
        """An absent record is no data, never a fault."""
        assert dp.parse_texts(None, REGIONS) is None

    def test_a_record_parses_to_the_shown_entries_and_the_counts(self):
        """A record parses to the shown entries with their regions and the counts."""
        out = dp.parse_texts(texts_record(), REGIONS)
        assert out is not None
        assert out.design == [dp.TextEntry("connect", "topbar"), dp.TextEntry("usage", None)]
        assert out.app == [dp.TextEntry("overview", None)]
        assert (out.design_hidden, out.app_hidden, out.design_truncated, out.app_truncated) == (2, 1, 0, 0)

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda record: record.update(design_hidden=None),  # a key of the six is missing
            lambda record: record.update(extra=1),  # a key the record does not hold
            lambda record: record.update(design="nope"),
            lambda record: record.update(app=[{"text": "a"}]),  # the entry key set is wrong
            lambda record: record.update(app=["not an object"]),
            lambda record: record.update(app=[{"text": 7, "region": None}]),
            lambda record: record.update(app=[{"text": "overview", "region": "ghost"}]),  # unknown region
            lambda record: record.update(app=[{"text": "overview", "region": "Nav!"}]),  # not a plain name
            lambda record: record.update(app=[{"text": "a", "region": None}] * 41),  # over the shown cap
            lambda record: record.update(design_hidden=-1),
            lambda record: record.update(app_hidden=True),
            lambda record: record.update(design_truncated="3"),
        ],
    )
    def test_a_hostile_record_is_refused(self, mutate):
        """A record of the wrong shape is refused: the producer is at fault."""
        record = texts_record()
        mutate(record)
        with pytest.raises(dp.PlainError):
            dp.parse_texts(record, REGIONS)

    def test_hostile_string_content_is_not_a_fault_the_gate_withholds_it(self):
        """Markup, mentions, links, over-long strings: shape-legal, withheld by the gate, never a fault."""
        hostile = texts_record(
            app=[{"text": "<script>alert(1)</script>", "region": None}, {"text": "@owner", "region": None},
                 {"text": "[link](https://evil.example)", "region": None}, {"text": "w" * 5000, "region": None}]
        )
        out = dp.parse_texts(hostile, REGIONS)
        assert out is not None and len(out.app) == 4
        assert all(not dp.text_shown(entry.text) for entry in out.app)

    def test_the_display_gate_passes_only_plain_text(self):
        """Letters, digits, spaces and hyphens up to 40 characters pass; nothing else does."""
        assert dp.text_shown("connect")
        assert dp.text_shown("2fa is gone")
        assert dp.text_shown("A B-C")
        assert not dp.text_shown("<script>")
        assert not dp.text_shown("@owner")
        assert not dp.text_shown("[link](https://x)")
        assert not dp.text_shown("w" * 41)
        assert not dp.text_shown("with\nnewline")
        assert not dp.text_shown(7)

    def test_the_comment_sentence_agrees_with_the_ticket(self):
        """The comment's count line is the ticket's example, and the verb agrees with a singular."""
        assert dp.texts_sentence(3) == "3 texts are on one side only (see the report)"
        assert dp.texts_sentence(1) == "1 text is on one side only (see the report)"
        assert dp.texts_sentence(0) == ""

    def test_the_hidden_phrase_says_more_when_something_was_shown(self):
        """With shown texts, the hidden count reads as an addition, with a singular verb."""
        assert dp.texts_hidden_words(2, 4) == "and 4 more texts that are not shown"
        assert dp.texts_hidden_words(1, 1) == "and 1 more text that is not shown"

    def test_the_hidden_phrase_stands_alone_when_nothing_was_shown(self):
        """With nothing shown, the hidden count stands alone."""
        assert dp.texts_hidden_words(0, 4) == "4 texts that are not shown"
        assert dp.texts_hidden_words(0, 1) == "1 text that is not shown"

    def test_no_hidden_texts_has_no_phrase(self):
        """Zero hidden texts have no phrase."""
        assert dp.texts_hidden_words(3, 0) == ""
        assert dp.texts_hidden_words(0, 0) == ""


def nav_dest(to, name=None, route=None) -> dict[str, Any]:
    """Build one destination as the judge writes it (KAN-279).

    Args:
        to: The kind of destination.
        name: The screen title or the host, or ``None``.
        route: The route, or ``None``.

    Returns:
        The destination.
    """
    return {"to": to, "name": name, "route": route}


def nav_entry(label="tokens", result="differs", design=None, page=None) -> dict[str, Any]:
    """Build one navigation entry as the judge writes it (KAN-279).

    Args:
        label: The normalised label.
        result: ``same``, ``differs``, ``only_design``, ``only_page`` or ``unmapped``.
        design: The design side's destination (the Tokens screen by default).
        page: The page side's destination (the usage route by default).

    Returns:
        The entry.
    """
    return {
        "label": label,
        "result": result,
        "design": design if design is not None else nav_dest("screen", "Tokens", "/console/tokens"),
        "page": page if page is not None else nav_dest("route", None, "/console/usage"),
    }


def nav_record(*entries, more=0, design_truncated=0, app_truncated=0) -> dict[str, Any]:
    """Build a navigation record as the judge writes it (KAN-279).

    Args:
        *entries: The entries.
        more: How many entries the judge's cap dropped.
        design_truncated: How many design items the collection cap dropped.
        app_truncated: How many page items the collection cap dropped.

    Returns:
        The record.
    """
    return {
        "items": list(entries) or [nav_entry()],
        "more": more,
        "design_truncated": design_truncated,
        "app_truncated": app_truncated,
    }


class TestNavigation:
    """The navigation record: validation, the display gates and the wording (KAN-279)."""

    def test_an_absent_record_is_no_data_never_a_fault(self):
        """An absent record is no data."""
        assert dp.parse_navigation(None) is None

    def test_a_record_parses_to_entries_and_counts(self):
        """A record parses to its entries, with typed destinations, and its counts."""
        out = dp.parse_navigation(nav_record(more=2, design_truncated=1, app_truncated=3))
        assert out is not None
        (entry,) = out.items
        assert entry.label == "tokens" and entry.result == "differs"
        assert entry.design == dp.NavDest("screen", "Tokens", "/console/tokens")
        assert entry.page == dp.NavDest("route", None, "/console/usage")
        assert (out.more, out.design_truncated, out.app_truncated) == (2, 1, 3)

    def test_an_entry_may_lack_one_side(self):
        """A one-sided entry carries ``None`` for the other side."""
        entry = nav_entry(result="only_page")
        entry["design"] = None
        out = dp.parse_navigation(nav_record(entry))
        assert out is not None and out.items[0].design is None

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda record: record.pop("more"),
            lambda record: record.update(extra=1),
            lambda record: record.update(items="nope"),
            lambda record: record.update(items=[nav_entry()] * (dp.MAX_NAV_SHOWN + 1)),
            lambda record: record.update(items=["not an object"]),
            lambda record: record.update(items=[{**nav_entry(), "extra": 1}]),
            lambda record: record.update(items=[nav_entry(label=7)]),
            lambda record: record.update(items=[nav_entry(result="maybe")]),
            # a page button on the design side (a design link names a route or a host since KAN-336, never an action)
            lambda record: record.update(items=[nav_entry(design=nav_dest("action"))]),
            # a design kind on the page side
            lambda record: record.update(items=[nav_entry(page=nav_dest("screen", "A", "/x"))]),
            # destination keys
            lambda record: record.update(items=[nav_entry(design={"to": "stays"})]),
            lambda record: record.update(items=[nav_entry(design=nav_dest("screen", 5, "/x"))]),
            lambda record: record.update(items=[nav_entry(design=nav_dest("screen", "A", 5))]),
            lambda record: record.update(more=-1),
            lambda record: record.update(more=True),
            lambda record: record.update(design_truncated="3"),
            lambda record: record.update(app_truncated=dp.NUMBER_LIMIT + 1),
        ],
    )
    def test_a_hostile_record_is_refused(self, mutate):
        """A record of the wrong shape is refused: the producer is at fault."""
        record = nav_record()
        mutate(record)
        with pytest.raises(dp.PlainError):
            dp.parse_navigation(record)

    def test_hostile_string_content_is_not_a_fault_the_gate_withholds_it(self):
        """Markup, mentions, links, over-long strings: shape-legal, then withheld by the gates, never a fault."""
        labels = [
            "<script>alert(1)</script>",
            "<b>bold<b>",  # markup made only of letters and angle brackets
            "x<y",
            "@owner",
            "[x](https://evil.example)",
            "w" * 5000,
            "a\nb",
            "https://x.example",
        ]
        out = dp.parse_navigation(nav_record(*[nav_entry(label=label) for label in labels]))
        assert out is not None and len(out.items) == len(labels)
        assert not any(dp.nav_shown(entry) for entry in out.items)

    def test_the_label_gate_passes_plain_text_with_a_little_punctuation(self):
        """Real menu labels such as "usage & quota" pass; markup, mentions, links and newlines do not."""
        for label in ("tokens", "usage & quota", "don't", "sign-in", "log in with github", "a. b, c"):
            out = dp.parse_navigation(nav_record(nav_entry(label=label)))
            assert out is not None and dp.nav_shown(out.items[0]), label

    def test_a_line_lists_the_matching_labels(self):
        """Matching entries are listed as labels in one line; none, no line."""
        assert dp.nav_matches_line(["tokens", "billing"]) == "Same destination in both: tokens, billing."
        assert dp.nav_matches_line([]) == ""

    @pytest.mark.parametrize(
        ("entry", "sentence"),
        [
            pytest.param(
                nav_entry(),
                '"tokens": in the design it opens Tokens; on the page it goes to /console/usage.',
                id="differs",
            ),
            pytest.param(
                nav_entry(design=nav_dest("stays"), page=nav_dest("route", "Billing", "/console/billing")),
                '"tokens": in the design it does nothing; on the page it goes to Billing.',
                id="the design does nothing",
            ),
            pytest.param(
                nav_entry(page=nav_dest("action")),
                '"tokens": in the design it opens Tokens; on the page it is a button, not a link.',
                id="a button on the page",
            ),
            pytest.param(
                nav_entry(page=nav_dest("external", "github.com")),
                '"tokens": in the design it opens Tokens; on the page it goes to github.com.',
                id="another site",
            ),
            pytest.param(
                {**nav_entry(result="only_design"), "page": None},
                '"tokens" is clickable in the design only (it opens Tokens).',
                id="only in the design",
            ),
            pytest.param(
                {**nav_entry(result="only_page"), "design": None},
                '"tokens" is a link on the page only (it goes to /console/usage).',
                id="only on the page",
            ),
            pytest.param(
                nav_entry(design=nav_dest("unmapped"), result="unmapped"),
                '"tokens": the destinations cannot be compared. In the design it opens a screen the map does not list; '
                "on the page it goes to /console/usage.",
                id="unmapped",
            ),
        ],
    )
    def test_each_kind_has_its_own_sentence(self, entry, sentence):
        """Each result is worded from the validated fields only."""
        out = dp.parse_navigation(nav_record(entry))
        assert out is not None
        assert dp.nav_sentence(out.items[0]) == sentence

    @pytest.mark.parametrize(
        ("page", "phrase"),
        [
            pytest.param(
                nav_dest("route", None, "/console/auth/cancelled?trip=login"),
                "goes to /console/auth/cancelled.",
                id="the query is never printed",
            ),
            pytest.param(
                nav_dest("route", None, "/console/<b>"),
                "goes to another page of the site",
                id="a path that is not plain",
            ),
            pytest.param(
                nav_dest("route", "<b>x</b>", "/console/x"),
                "goes to /console/x",
                id="a name that is not plain falls back to the path",
            ),
            pytest.param(
                nav_dest("external", "evil.example/<x>"), "goes to another site", id="a host that is not plain"
            ),
            pytest.param(nav_dest("route", None, "/"), "goes to /.", id="the root"),
        ],
    )
    def test_a_destination_that_is_not_plain_degrades_to_generic_words(self, page, phrase):
        """Hostile destination strings turn into generic words, never into printed text, and never a fault."""
        out = dp.parse_navigation(nav_record(nav_entry(page=page)))
        assert out is not None
        assert phrase in dp.nav_sentence(out.items[0])

    @pytest.mark.parametrize(
        ("design", "sentence"),
        [
            pytest.param(
                nav_dest("route", None, "/"),
                '"tokens": in the design it goes to /; on the page it goes to /console/usage.',
                id="a design link to the public site",
            ),
            pytest.param(
                nav_dest("external", "github.com"),
                '"tokens": in the design it goes to github.com; on the page it goes to /console/usage.',
                id="a design link to another site",
            ),
        ],
    )
    def test_a_read_design_link_is_worded_like_a_page_link(self, design, sentence):
        """A design link that was read, not clicked (KAN-336), says where it goes, as a page link does."""
        out = dp.parse_navigation(nav_record(nav_entry(design=design)))
        assert out is not None
        assert dp.nav_sentence(out.items[0]) == sentence

    @pytest.mark.parametrize(
        ("page", "phrase"),
        [
            pytest.param(nav_dest("route", "Billing & plans", "/billing"), "goes to Billing & plans.", id="a title"),
            pytest.param(nav_dest("route", "x" * 201, "/billing"), "goes to /billing.", id="an over-long name"),
        ],
    )
    def test_a_destination_is_named_by_the_title_rule(self, page, phrase):
        """A screen title that passes the title rule names the destination; any other falls back to the path."""
        out = dp.parse_navigation(nav_record(nav_entry(page=page)))
        assert out is not None
        assert phrase in dp.nav_sentence(out.items[0])

    def test_a_design_screen_title_is_printed_as_written(self):
        """A design destination uses the same title rule."""
        out = dp.parse_navigation(nav_record(nav_entry(design=nav_dest("screen", "Usage & quota", "/usage"))))
        assert out is not None
        assert "opens Usage & quota" in dp.nav_sentence(out.items[0])

    def test_a_design_screen_name_that_is_not_plain_degrades_too(self):
        """A screen title with markup is not printed."""
        out = dp.parse_navigation(nav_record(nav_entry(design=nav_dest("screen", "<i>x</i>", "/console/tokens"))))
        assert out is not None
        sentence = dp.nav_sentence(out.items[0])
        assert "<" not in sentence and "opens another screen" in sentence

    def test_the_comment_counts_what_is_different_and_not_what_cannot_be_compared(self):
        """Only differs, design-only and page-only entries are counted; same and unmapped are not."""
        out = dp.parse_navigation(
            nav_record(
                nav_entry(result="differs"),
                nav_entry(label="b", result="only_design"),
                nav_entry(label="c", result="only_page"),
                nav_entry(label="d", result="unmapped"),
                nav_entry(label="e", result="same"),
            )
        )
        assert out is not None and dp.nav_count(out) == 3

    def test_the_comment_sentence_agrees_with_the_count(self):
        """The comment's line names the count with the right verb and never a label."""
        tail = "to a different place or {} on one side only (see the report)"
        assert dp.nav_sentence_line(3) == "3 clicks lead " + tail.format("exist")
        assert dp.nav_sentence_line(1) == "1 click leads " + tail.format("exists")
        assert dp.nav_sentence_line(0) == ""

    def test_the_hidden_phrase_counts_entries_that_are_not_shown(self):
        """Entries the label gate withheld, and entries the judge's cap dropped, are counted in words."""
        assert dp.nav_hidden_words(2, 3) == "and 3 more clicks that are not shown"
        assert dp.nav_hidden_words(0, 1) == "1 click that is not shown"
        assert dp.nav_hidden_words(4, 0) == ""


def measured_blocks(
    app_coverage: float = 24.0,
    design_coverage: float = 28.0,
    app_unlisted: int = 0,
    design_unlisted: int = 0,
    app_height: float | None = 1023.0,
    design_height: float | None = 810.0,
) -> dict[str, dp.Blocks]:
    """Build a validated blocks record for the measured-facts tests (KAN-332).

    Args:
        app_coverage: The page side's coverage.
        design_coverage: The design side's coverage.
        app_unlisted: How many unlisted blocks the page side has.
        design_unlisted: How many unlisted blocks the design side has.
        app_height: The page side's document height, or ``None`` for an older producer.
        design_height: The design side's document height, or ``None``.

    Returns:
        The record as :func:`design_plain.parse_blocks` returns it.
    """
    box = {"x": 0.0, "y": 0.0, "w": 60.0, "h": 60.0}
    return {
        "design": dp.Blocks(design_coverage, [box] * design_unlisted, 0, design_height),
        "app": dp.Blocks(app_coverage, [box] * app_unlisted, 0, app_height),
    }


def measured_texts(app: int = 0, design: int = 0) -> dp.Texts:
    """Build a validated texts record with the given shown counts (KAN-332).

    Args:
        app: How many shown texts are on the page only.
        design: How many shown texts are in the design only.

    Returns:
        The record.
    """
    return dp.Texts(
        [dp.TextEntry(f"d{n}", None) for n in range(design)],
        [dp.TextEntry(f"a{n}", None) for n in range(app)],
        0,
        0,
        0,
        0,
    )


class TestMeasuredFacts:
    """How much of a page was measured: the fold across browsers and the one sentence (KAN-332)."""

    def test_no_blocks_record_folds_to_nothing(self):
        """A screen no compared browser has a blocks record for says nothing about what was measured."""
        assert dp.fold_measured([], []) is None

    def test_one_browser_folds_to_its_own_numbers(self):
        """One browser's record is the screen's numbers; the height difference is the page minus the design."""
        got = dp.fold_measured([measured_blocks(app_unlisted=5, design_unlisted=3)], [measured_texts(app=3)])
        assert got == dp.Measured(28.0, 24.0, 3, 5, 0, 3, 213.0)

    def test_the_lowest_coverage_the_largest_counts_and_the_largest_height_difference_win(self):
        """Three browsers: the cautious coverage, the largest unlisted and text counts, the biggest height gap."""
        records = [
            measured_blocks(24.0, 28.0, app_unlisted=5, app_height=1023, design_height=810),
            measured_blocks(20.5, 30.0, app_unlisted=2, app_height=780, design_height=1000),
            measured_blocks(26.0, 27.0, design_unlisted=4, app_height=900, design_height=900),
        ]
        texts = [measured_texts(app=1, design=2), measured_texts(app=4, design=0)]
        got = dp.fold_measured(records, texts)
        assert got == dp.Measured(27.0, 20.5, 4, 5, 2, 4, -220.0)

    def test_a_height_missing_on_a_side_leaves_the_difference_out(self):
        """An older producer wrote no page height: the difference is not known, never zero."""
        got = dp.fold_measured([measured_blocks(app_height=None)], [])
        assert got is not None and got.height_difference is None
        # Another browser that does have both heights still supplies it.
        both = dp.fold_measured([measured_blocks(app_height=None), measured_blocks()], [])
        assert both is not None and both.height_difference == 213.0

    def test_the_sentence_names_every_number(self):
        """The ticket's example: coverage, blocks, texts and the height difference in one sentence."""
        got = dp.measured_sentence(dp.Measured(28.0, 24.0, 3, 5, 0, 3, 213.0))
        assert got == (
            "Measured: the listed regions cover 24% of the page and 28% of the design; "
            "5 blocks on the page and 3 in the design are not compared; "
            "3 texts on the page only; the page is 213 px taller than the design."
        )

    def test_zero_blocks_and_zero_texts_leave_their_clauses_out_but_coverage_and_height_stay(self):
        """Nothing to say about blocks or texts: those clauses are not printed; coverage and height always are."""
        got = dp.measured_sentence(dp.Measured(100.0, 100.0, 0, 0, 0, 0, 0.0))
        assert got == (
            "Measured: the listed regions cover 100% of the page and 100% of the design; "
            "the page and the design are the same height."
        )

    @pytest.mark.parametrize(
        ("difference", "words"),
        [
            (213.0, "the page is 213 px taller than the design"),
            (-36.4, "the page is 36 px shorter than the design"),
            (0.49, "the page and the design are the same height"),
            (-0.49, "the page and the design are the same height"),
            (0.5, "the page is 1 px taller than the design"),
        ],
    )
    def test_the_height_clause(self, difference, words):
        """Whole pixels, taller or shorter by the sign, and the same height under half a pixel."""
        assert dp.measured_sentence(dp.Measured(10.0, 10.0, 0, 0, 0, 0, difference)).endswith(f"; {words}.")

    def test_the_short_form_leaves_the_blocks_and_texts_clauses_to_their_own_lines(self):
        """The comment has its own blocks and texts lines, so its sentence has neither clause (KAN-332)."""
        got = dp.measured_sentence(dp.Measured(28.0, 24.0, 3, 5, 0, 3, 213.0), with_counts=False)
        assert got == (
            "Measured: the listed regions cover 24% of the page and 28% of the design; "
            "the page is 213 px taller than the design."
        )

    def test_an_unknown_height_difference_is_not_mentioned(self):
        """No height data, no height clause."""
        got = dp.measured_sentence(dp.Measured(10.0, 10.0, 0, 0, 0, 0, None))
        assert got == "Measured: the listed regions cover 10% of the page and 10% of the design."

    def test_texts_on_the_design_side_only_and_on_both(self):
        """The text clause carries its noun once, like the blocks clause."""
        only_design = dp.measured_sentence(dp.Measured(10.0, 10.0, 0, 0, 2, 0, None))
        assert "; 2 texts in the design only." in only_design
        both = dp.measured_sentence(dp.Measured(10.0, 10.0, 0, 0, 1, 1, None))
        assert "; 1 text on the page only and 1 in the design only." in both


def _token_rules() -> ModuleType:
    """Load the token rules, to hold the wording's gates to what the judge really writes.

    Returns:
        The module.
    """
    spec = importlib.util.spec_from_file_location("engine_tokens_for_plain", _ENGINE / "tokens.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def tokens_object(**changes: Any) -> dict[str, Any]:
    """Build a ``tokens`` object as the judge writes it, with one drifting colour.

    Args:
        **changes: Keys to override.

    Returns:
        The object.
    """
    return {
        "freshness": "unknown",
        "compared": {"colours": 2, "font_families": 1, "text_styles": 0},
        "not_compared": [
            {"title": "Overview", "kinds": ["text_styles"], "reason": "the design system lists no text styles"},
            {"title": "Billing", "kinds": ["font_families", "text_styles"], "reason": "the screen was not measured"},
        ],
        "drift": [drift_entry()],
        "drift_left_out": 0,
        "not_compared_left_out": 0,
        "values_left_out": 0,
        "elements_left_out": 0,
        **changes,
    }


def drift_entry(kind: str = "text_colour", **changes: Any) -> dict[str, Any]:
    """Build one drift entry.

    Args:
        kind: The entry's kind.
        **changes: Keys to override.

    Returns:
        The entry.
    """
    value = (
        {"family": "Zed Sans", "size": "14px", "weight": "700", "line_height": "20px"}
        if kind == "text_style"
        else {"value": "rgb(250, 0, 0)"}
    )
    return {
        "kind": kind,
        **value,
        "count": 3,
        "screens": [{"title": "Overview", "count": 3, "example": "p#a"}],
        "screens_left_out": 0,
        **changes,
    }


def _sentence(entry: dict[str, Any]) -> str:
    """Word one raw drift entry with visible marks.

    Args:
        entry: The raw entry.

    Returns:
        The sentence.
    """
    (parsed,) = dp.parse_tokens(tokens_object(drift=[entry])).drift
    return dp.token_drift_sentence(parsed, lambda text: f"[{text}]", lambda title, state: title)


class TestTokenWords:
    """The token section's sentences (DC-19, F6): one wording for the report and the comment."""

    def test_each_kind_reads_as_a_sentence_with_every_untrusted_string_marked(self) -> None:
        """The value, the screen and the example go through the caller's mark."""
        assert _sentence(drift_entry()) == "Text colour [rgb(250, 0, 0)] is not in the tokens: 3 elements on [Overview], for example [p#a]."
        assert _sentence(drift_entry("background_colour")).startswith("Background colour [rgb(250, 0, 0)] is not")
        assert _sentence(drift_entry("border_colour")).startswith("Border colour [rgb(250, 0, 0)] is not")
        assert _sentence(drift_entry("font_family", value="Other", count=1)).startswith(
            "Font family [Other] is not in the tokens: 1 element on"
        )
        assert _sentence(drift_entry("text_style")).startswith(
            "Text style [Zed Sans 14px, weight 700, line height 20px] is not in the tokens:"
        )

    def test_screens_past_the_named_ones_are_counted_and_long_names_cut(self) -> None:
        """No screen disappears silently, and one name cannot swell the sentence."""
        screens = [{"title": "A", "count": 1, "example": "p"}, {"title": "B" * 150, "count": 1, "example": "h1"}]
        text = _sentence(drift_entry(screens=screens, screens_left_out=4))
        assert f"on [A], [{'B' * 80}…] and 4 more screens, for example [p]." in text

    def test_what_was_checked_what_was_not_and_freshness_are_stated(self) -> None:
        """The status lines carry the counts, each reason with its screen count and the unknown freshness."""
        lines = dp.token_status_lines(dp.parse_tokens(tokens_object()))
        assert lines == [
            dp.TOKENS_INTRO,
            "Checked: colours on 2 screens and font families on 1 screen.",
            "Not checked on 1 screen: text styles — the design system lists no text styles.",
            "Not checked on 1 screen: font families and text styles — the screen was not measured.",
            "Whether the tokens are up to date with the design system is unknown.",
        ]

    def test_none_found_is_said_only_of_what_was_checked(self) -> None:
        """With nothing checked the section says so, and never that nothing was found."""
        clean = dp.token_status_lines(dp.parse_tokens(tokens_object(drift=[])))
        assert clean[-1] == "No colour or font outside the tokens was found in what was checked."
        nothing = dict.fromkeys(("colours", "font_families", "text_styles"), 0)
        unchecked = dp.token_status_lines(dp.parse_tokens(tokens_object(drift=[], compared=nothing)))
        assert unchecked[1] == "Nothing was checked."
        assert not any("found" in line for line in unchecked)
        assert not any("Matches the design" in line for line in clean + unchecked)

    def test_none_found_is_not_said_when_entries_were_dropped(self) -> None:
        """An empty list with a left-out count is not a clean result."""
        lines = dp.token_status_lines(dp.parse_tokens(tokens_object(drift=[], drift_left_out=3)))
        assert not any("No colour or font" in line for line in lines)

    def test_everything_left_out_is_counted(self) -> None:
        """Each of the four counts has its own line; zero counts say nothing."""
        assert dp.token_left_out_lines(dp.parse_tokens(tokens_object())) == []
        cut = tokens_object(drift_left_out=50, values_left_out=1, elements_left_out=7, not_compared_left_out=2)
        assert dp.token_left_out_lines(dp.parse_tokens(cut)) == [
            "50 more values outside the tokens are not listed: the list is capped.",
            "1 distinct page value past the per-screen limit was not checked.",
            "7 page elements past the limit were not read.",
            "2 more not-checked records are not listed.",
        ]

    def test_every_reason_the_judge_writes_passes_the_gate(self) -> None:
        """The gate that keeps a reason inert still admits each reason the rules can give."""
        rules = _token_rules()
        reasons = [rules.NOT_MEASURED, rules.NO_EXPORT_TOKENS, rules.NO_VALUES, rules.UNREADABLE, *rules._UNAVAILABLE.values()]
        reasons += [f"the design system lists no {word}" for word in rules._PLURALS.values()]
        reasons += [f"the design system lists too many {word} to check" for word in rules._PLURALS.values()]
        records = [{"title": "A", "kinds": ["colours"], "reason": reason} for reason in reasons]
        assert len(dp.parse_tokens(tokens_object(not_compared=records)).not_compared) == len(reasons)
        # And the gate admits nothing else.
        assert dp.TOKEN_REASONS == set(reasons)

    @pytest.mark.parametrize(
        "changes",
        [
            {"compared": None},
            {"compared": {"colours": -1, "font_families": 0, "text_styles": 0}},
            {"not_compared": "x"},
            {"not_compared": [{"title": "A", "kinds": [], "reason": "x"}]},
            {"not_compared": [{"title": "A", "kinds": ["shadows"], "reason": "x"}]},
            {"not_compared": [{"title": "A", "kinds": ["colours"], "reason": "ping @team"}]},
            {"not_compared": [{"title": "A", "kinds": ["colours"], "reason": "any other words"}]},
            {"not_compared": [{"title": "A", "kinds": ["colours", "colours"], "reason": "the screen was not measured"}]},
            {"not_compared": [{"title": "A", "kinds": ["text_styles", "colours"], "reason": "the screen was not measured"}]},
            {"drift": [drift_entry("shadow")]},
            {"drift": [drift_entry(value="x" * 81)]},
            {"drift": [drift_entry(count=True)]},
            {"drift": [drift_entry(screens=[])]},
            {"drift": [drift_entry(screens=[{"title": "<b>", "count": 1, "example": "p"}])]},
            {"drift": [drift_entry(screens=[{"title": "A", "count": 1, "example": "x" * 61}])]},
            {"drift": [drift_entry()] * 201},
            {"drift_left_out": "many"},
        ],
    )
    def test_a_tampered_object_is_refused(self, changes: dict[str, Any]) -> None:
        """The file comes from the pull request's run: anything off-shape is refused whole."""
        with pytest.raises(dp.PlainError):
            dp.parse_tokens(tokens_object(**changes))
