"""Unit tests for the token-conformance rules (DC-19, M5).

Each test proves one behaviour of ``engine/tokens.py``: what counts as
drift (F3), what is stated as not compared (F4), how bad records and
files are absorbed (F8) and the bounds (F9). Traces to the ACs in
``.requirements/20261203T144825Z_m5_token_conformance/REQUIREMENTS.md``.
Every family and colour is invented: the rules know no design system.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

_ENGINE = Path(__file__).resolve().parents[2] / "engine"


def _load() -> ModuleType:
    """Load the token rules by file path, the way every suite here does.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("engine_tokens_l1", _ENGINE / "tokens.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tk = _load()

INK = "rgb(1, 2, 3)"
PAPER = "rgb(200, 201, 202)"
ROGUE = "rgb(250, 0, 0)"


def address(screen: dict[str, Any]) -> str:
    """Name a screen the way the judge does.

    Args:
        screen: Anything with ``title`` and optionally ``state``.

    Returns:
        The address string.
    """
    return json.dumps([screen.get("title"), screen.get("state")], sort_keys=True)


def style(family: str = "Zed Sans", size: str = "14px", weight: str = "400", line_height: str = "20px") -> dict[str, str]:
    """Build one text style.

    Args:
        family: The family.
        size: The size.
        weight: The weight.
        line_height: The line height.

    Returns:
        The style mapping.
    """
    return {"family": family, "size": size, "weight": weight, "line_height": line_height}


def source(colours: tuple[str, ...] = (INK, PAPER), families: tuple[str, ...] = ("Zed Sans",), styles: tuple[dict[str, str], ...] = (style(),), over: tuple[str, ...] = ()) -> dict[str, Any]:
    """Build a resolved token source.

    Args:
        colours: The listed colours.
        families: The listed families.
        styles: The listed text styles.
        over: The kinds whose list was cut.

    Returns:
        The source mapping.
    """
    return {"colours": list(colours), "families": list(families), "text_styles": list(styles), "over_limit": list(over)}


def colour(value: str, prop: str = "text", count: int = 1, example: str = "p") -> dict[str, Any]:
    """Build one colour a page uses.

    Args:
        value: The computed colour.
        prop: ``text``, ``background`` or ``border``.
        count: How many elements.
        example: One element.

    Returns:
        The entry.
    """
    return {"property": prop, "value": value, "count": count, "example": example}


def used(count: int = 1, example: str = "p", **kwargs: str) -> dict[str, Any]:
    """Build one text style a page uses.

    Args:
        count: How many elements.
        example: One element.
        **kwargs: Overrides for :func:`style`.

    Returns:
        The entry.
    """
    return {**style(**kwargs), "count": count, "example": example}


def read(colours: tuple = (), texts: tuple = (), src: dict[str, Any] | None = None, title: str = "A", **extra: Any) -> dict[str, Any]:
    """Build one screen's read record.

    Args:
        colours: The page's colours.
        texts: The page's text styles.
        src: The token source; :func:`source` by default.
        title: The screen's title.
        **extra: Overrides.

    Returns:
        The record.
    """
    return {
        "title": title,
        "status": "read",
        "source": source() if src is None else src,
        "colours": list(colours),
        "texts": list(texts),
        "values_left_out": 0,
        "elements_left_out": 0,
        **extra,
    }


def judge(*records: dict[str, Any], marked: list[dict[str, Any]] | None = None, unmeasured: tuple[str, ...] = ()) -> dict[str, Any]:
    """Judge one browser's records.

    Args:
        *records: The token records, one per screen.
        marked: The marked map screens; one per record when omitted.
        unmeasured: Titles the browser did not measure.

    Returns:
        The ``tokens`` object.
    """
    marked = [{"title": r["title"]} for r in records] if marked is None else marked
    measured = {"chromium": {address(s) for s in marked if s["title"] not in unmeasured}}
    keyed = {"chromium": {address(r): r for r in records}}
    return tk.judge_tokens(marked, measured, keyed, address)


def drift_of(result: dict[str, Any]) -> list[tuple[str, str, int]]:
    """Summarise drift entries.

    Args:
        result: A ``tokens`` object.

    Returns:
        ``(kind, value or style, count)`` per entry.
    """
    return [
        (e["kind"], e.get("value") or "/".join(e[k] for k in ("family", "size", "weight", "line_height")), e["count"])
        for e in result["drift"]
    ]


class TestDriftRules:
    """F3: membership, per canvas."""

    def test_listed_values_never_drift(self) -> None:
        result = judge(read(colours=(colour(INK), colour(PAPER, "background")), texts=(used(),)))
        assert result["drift"] == []
        assert result["compared"] == {"colours": 1, "font_families": 1, "text_styles": 1}
        assert result["not_compared"] == []
        assert result["freshness"] == "unknown"

    def test_each_colour_property_is_its_own_kind(self) -> None:
        result = judge(read(colours=(colour(ROGUE, "text", 2), colour(ROGUE, "background"), colour(ROGUE, "border", 3))))
        assert drift_of(result) == [("text_colour", ROGUE, 2), ("background_colour", ROGUE, 1), ("border_colour", ROGUE, 3)]
        assert result["drift"][0]["screens"] == [{"title": "A", "count": 2, "example": "p"}]
        assert result["drift"][0]["screens_left_out"] == 0

    def test_a_wrong_family_is_reported_once_and_not_as_a_wrong_style(self) -> None:
        result = judge(read(texts=(used(count=2, family="Other", size="99px"), used(count=3, family="Other"))))
        assert drift_of(result) == [("font_family", "Other", 5)]

    def test_a_listed_family_in_an_unlisted_combination_is_a_style_drift(self) -> None:
        result = judge(read(texts=(used(weight="700"),)))
        assert drift_of(result) == [("text_style", "Zed Sans/14px/700/20px", 1)]
        entry = result["drift"][0]
        assert "value" not in entry and entry["weight"] == "700"

    def test_family_case_is_ignored(self) -> None:
        assert judge(read(texts=(used(family="ZED SANS"),)))["drift"] == []

    def test_each_screen_is_judged_by_its_own_canvas_source(self) -> None:
        first = read(colours=(colour(ROGUE),), title="A")
        second = read(colours=(colour(ROGUE),), title="B", src=source(colours=(ROGUE,)))
        result = judge(first, second)
        assert drift_of(result) == [("text_colour", ROGUE, 1)]
        assert [s["title"] for s in result["drift"][0]["screens"]] == ["A"]

    def test_one_value_across_screens_is_one_entry_summing_counts(self) -> None:
        result = judge(read(colours=(colour(ROGUE, count=2),), title="A"), read(colours=(colour(ROGUE, count=5, example="h1"),), title="B"))
        assert drift_of(result) == [("text_colour", ROGUE, 7)]
        assert result["drift"][0]["screens"] == [{"title": "A", "count": 2, "example": "p"}, {"title": "B", "count": 5, "example": "h1"}]

    def test_across_browsers_the_largest_count_is_taken_per_screen(self) -> None:
        marked = [{"title": "A"}]
        measured = {name: {address(marked[0])} for name in ("chromium", "firefox")}
        records = {
            "chromium": {address(marked[0]): read(colours=(colour(ROGUE, count=2),))},
            "firefox": {address(marked[0]): read(colours=(colour(ROGUE, count=9),))},
        }
        result = tk.judge_tokens(marked, measured, records, address)
        assert drift_of(result) == [("text_colour", ROGUE, 9)]
        assert result["compared"]["colours"] == 1

    def test_entries_are_ordered_by_kind_then_count_then_value(self) -> None:
        result = judge(read(colours=(colour("rgb(9, 9, 9)"), colour("rgb(8, 8, 8)"), colour("rgb(7, 7, 7)", count=4), colour(ROGUE, "border", 99))))
        assert [e["value"] for e in result["drift"]] == ["rgb(7, 7, 7)", "rgb(8, 8, 8)", "rgb(9, 9, 9)", ROGUE]

    def test_a_screen_state_is_carried(self) -> None:
        state = [{"select": "Empty"}]
        record = {**read(colours=(colour(ROGUE),)), "state": state}
        result = judge(record, marked=[{"title": "A", "state": state}])
        assert result["drift"][0]["screens"][0]["state"] == state

    @settings(max_examples=60)
    @given(st.lists(st.sampled_from([INK, PAPER]), max_size=8), st.lists(st.sampled_from(["text", "background", "border"]), min_size=1))
    def test_no_listed_colour_is_ever_drift(self, values: list[str], props: list[str]) -> None:
        colours = tuple(colour(value, props[i % len(props)]) for i, value in enumerate(values))
        assert judge(read(colours=colours))["drift"] == []

    @settings(max_examples=60)
    @given(st.permutations(["A", "B", "C", "D"]))
    def test_the_order_of_the_records_does_not_change_the_result(self, order: list[str]) -> None:
        marked = [{"title": t} for t in ("A", "B", "C", "D")]
        by_title = {t: read(colours=(colour(f"rgb({i}, 0, 0)", count=i + 1), colour(ROGUE)), title=t) for i, t in enumerate("ABCD")}
        assert judge(*[by_title[t] for t in order], marked=marked) == judge(*[by_title[t] for t in "ABCD"], marked=marked)


NO_EXPORT = "the design export carries no design system tokens"
UNREADABLE = "the token record is unreadable"


def reasons(result: dict[str, Any]) -> list[tuple[str, tuple[str, ...], str]]:
    """Summarise the not-compared records.

    Args:
        result: A ``tokens`` object.

    Returns:
        ``(title, kinds, reason)`` per record.
    """
    return [(r["title"], tuple(r["kinds"]), r["reason"]) for r in result["not_compared"]]


ALL = ("colours", "font_families", "text_styles")


class TestNotCompared:
    """F4: every gap is stated, none is a failure."""

    @pytest.mark.parametrize(
        ("record", "reason"),
        [
            ({"title": "A", "status": "no_source"}, NO_EXPORT),
            ({"title": "A", "status": "unavailable", "reason": "reader_failed"}, "the page's styles could not be read"),
            ({"title": "A", "status": "unavailable", "reason": "block_too_large"}, "the design export's token block is too large to read"),
            (read(src=source(colours=(), families=(), styles=())), "the token block gave no values"),
        ],
    )
    def test_a_record_without_a_usable_source_gives_its_reason_for_all_kinds(self, record: dict, reason: str) -> None:
        result = judge(record)
        assert reasons(result) == [("A", ALL, reason)]
        assert result["compared"] == {"colours": 0, "font_families": 0, "text_styles": 0}
        assert result["drift"] == []

    def test_a_colour_only_source_compares_colours_and_says_why_not_the_rest(self) -> None:
        result = judge(read(colours=(colour(ROGUE),), texts=(used(),), src=source(families=(), styles=())))
        assert drift_of(result) == [("text_colour", ROGUE, 1)]
        assert result["compared"] == {"colours": 1, "font_families": 0, "text_styles": 0}
        assert reasons(result) == [
            ("A", ("font_families",), "the design system lists no font families"),
            ("A", ("text_styles",), "the design system lists no text styles"),
        ]

    def test_a_list_over_its_bound_is_never_judged_against_in_part(self) -> None:
        result = judge(read(colours=(colour(ROGUE),), src=source(over=("colours",))))
        assert result["drift"] == []
        assert reasons(result) == [("A", ("colours",), "the design system lists too many colours to check")]

    def test_over_the_bound_is_said_even_when_every_list_is_empty(self) -> None:
        result = judge(read(src=source(colours=(), families=(), styles=(), over=("text_styles",))))
        assert ("A", ("text_styles",), "the design system lists too many text styles to check") in reasons(result)

    def test_an_unmeasured_screen_says_so(self) -> None:
        result = judge(read(colours=(colour(ROGUE),)), unmeasured=("A",))
        assert reasons(result) == [("A", ALL, "the screen was not measured")]
        assert result["drift"] == []

    def test_a_measured_screen_without_a_record_is_unreadable(self) -> None:
        result = judge(marked=[{"title": "A"}])
        assert reasons(result) == [("A", ALL, UNREADABLE)]


class TestAcrossBrowsers:
    """F4/F9: a kind is compared when any browser could compare it."""

    @pytest.mark.parametrize("broken", ["chromium", "firefox"])
    def test_one_browsers_bad_record_does_not_hide_anothers_good_one(self, broken: str) -> None:
        marked = [{"title": "A"}]
        measured = {name: {address(marked[0])} for name in ("chromium", "firefox")}
        records = {
            name: {address(marked[0]): {"title": "A", "status": "what"} if name == broken else read(colours=(colour(ROGUE),))}
            for name in measured
        }
        result = tk.judge_tokens(marked, measured, records, address)
        assert result["compared"] == {"colours": 1, "font_families": 1, "text_styles": 1}
        assert result["not_compared"] == []
        assert drift_of(result) == [("text_colour", ROGUE, 1)]

    def test_the_left_out_counts_take_the_largest_browser_not_the_sum(self) -> None:
        marked = [{"title": "A"}]
        measured = {name: {address(marked[0])} for name in ("chromium", "firefox")}
        records = {
            name: {address(marked[0]): read(values_left_out=n, elements_left_out=10 - n)}
            for name, n in (("chromium", 5), ("firefox", 3))
        }
        result = tk.judge_tokens(marked, measured, records, address)
        assert (result["values_left_out"], result["elements_left_out"]) == (5, 7)


class TestBadRecords:
    """F8: the record comes from the pull request's own run, so it is validated, never trusted."""

    @pytest.mark.parametrize(
        "change",
        [
            {"status": "what"},
            {"status": "unavailable"},
            {"source": None},
            {"source": {"colours": "x"}},
            {"source": {**source(), "colours": [1]}},
            {"source": {**source(), "text_styles": [{"family": "Z"}]}},
            {"colours": "x"},
            {"colours": [None]},
            {"colours": [{**colour(INK), "property": "shadow"}]},
            {"colours": [{**colour(INK), "count": -1}]},
            {"colours": [{**colour(INK), "count": True}]},
            {"colours": [{**colour(INK), "count": 10**30}]},
            {"colours": [{**colour(INK), "value": "x" * 81}]},
            {"colours": [{**colour(INK), "example": "x" * 61}]},
            {"colours": [colour(INK)] * 201},
            {"texts": [{"family": "Z"}]},
            {"values_left_out": "many"},
        ],
    )
    def test_a_malformed_record_is_that_screens_reason_not_a_crash(self, change: dict) -> None:
        result = judge({**read(colours=(colour(ROGUE),)), **change})
        assert reasons(result) == [("A", ALL, UNREADABLE)]
        assert result["drift"] == []

    @pytest.mark.parametrize(
        "content",
        ["not json", "[]", '{"schema": 2, "screens": []}', '{"schema": 1, "screens": 3}', "[" * 100_000],
        ids=["not-json", "not-an-object", "wrong-schema", "screens-not-a-list", "too-deeply-nested"],
    )
    def test_a_bad_token_file_reads_as_no_records(self, tmp_path: Path, content: str) -> None:
        (tmp_path / "chromium.tokens.json").write_text(content, encoding="utf-8")
        assert tk.load_records(tmp_path, ["chromium"], address) == {"chromium": {}}

    def test_a_missing_or_oversized_file_reads_as_no_records(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        assert tk.load_records(tmp_path, ["chromium"], address) == {"chromium": {}}
        body = {"schema": 1, "project": "chromium", "screens": [read()]}
        (tmp_path / "chromium.tokens.json").write_text(json.dumps(body), encoding="utf-8")
        assert list(tk.load_records(tmp_path, ["chromium"], address)["chromium"]) == [address({"title": "A"})]
        monkeypatch.setattr(tk, "MAX_FILE_BYTES", 10)
        assert tk.load_records(tmp_path, ["chromium"], address) == {"chromium": {}}


class TestBounds:
    """F9: bounded, counted, and no kind crowded out."""

    def test_the_pages_left_out_counts_are_summed_over_screens(self) -> None:
        result = judge(read(title="A", values_left_out=50, elements_left_out=3), read(title="B", values_left_out=1))
        assert (result["values_left_out"], result["elements_left_out"]) == (51, 3)

    def test_entries_past_the_bound_are_counted(self) -> None:
        screens = [read(colours=tuple(colour(f"rgb({i}, {n}, 0)") for i in range(125)), title=f"S{n}") for n in range(2)]
        result = judge(*screens)
        assert len(result["drift"]) == tk.MAX_DRIFT == 200
        assert result["drift_left_out"] == 50

    def test_a_cut_takes_from_each_kind_in_turn(self) -> None:
        colours = tuple(colour(f"rgb({i}, 0, 0)", count=100) for i in range(150))
        borders = tuple(colour(f"rgb({i}, 1, 0)", "border", 100) for i in range(150))
        result = judge(read(colours=colours[:100] + borders[:100], texts=(used(family="Other"),), title="A"), read(colours=colours[100:], title="B"))
        kinds = [e["kind"] for e in result["drift"]]
        assert kinds.count("font_family") == 1
        assert kinds == sorted(kinds, key=tk.DRIFT_KINDS.index)

    def test_share_keeps_the_given_order_and_takes_each_kind_in_turn(self) -> None:
        entries = [{"kind": "text_colour", "n": i} for i in range(5)] + [{"kind": "font_family", "n": 9}]
        assert [e["n"] for e in tk.share(entries, 3)] == [0, 1, 9]
        assert tk.share(entries, 10) == entries
        assert tk.share(entries, 0) == []

    def test_an_entry_names_ten_screens_and_counts_the_rest(self) -> None:
        result = judge(*[read(colours=(colour(ROGUE),), title=f"S{i:02}") for i in range(13)])
        entry = result["drift"][0]
        assert entry["count"] == 13
        assert [s["title"] for s in entry["screens"]] == [f"S{i:02}" for i in range(10)]
        assert entry["screens_left_out"] == 3

    def test_maximum_token_data_fits_its_byte_bound_and_says_what_it_dropped(self) -> None:
        title = "é" * 200
        screens = [
            read(colours=tuple(colour("é" * 76 + f"{i:04}", example="é" * 60) for i in range(200)), title=f"{n}{title}"[:200])
            for n in range(12)
        ]
        result = judge(*screens)
        fitted = tk.fit(result)
        assert tk.written_size(fitted) <= tk.MAX_TOKENS_BYTES
        assert len(fitted["drift"]) < len(result["drift"])
        assert fitted["drift_left_out"] == result["drift_left_out"] + len(result["drift"]) - len(fitted["drift"])

    def test_not_compared_is_cut_when_dropping_drift_is_not_enough(self, monkeypatch: pytest.MonkeyPatch) -> None:
        result = judge(*[{"title": f"S{i}", "status": "no_source"} for i in range(50)])
        monkeypatch.setattr(tk, "MAX_TOKENS_BYTES", 2_000)
        fitted = tk.fit(result)
        assert tk.written_size(fitted) <= 2_000
        assert fitted["not_compared_left_out"] == 50 - len(fitted["not_compared"]) > 0

    def test_a_result_within_the_bound_is_untouched(self) -> None:
        result = judge(read(colours=(colour(ROGUE),)))
        assert tk.fit(result) == result

    def test_the_size_bound_covers_what_the_file_would_gain(self, tmp_path: Path) -> None:
        result = judge(read(colours=(colour("é " * 20),)))
        without, with_tokens = tmp_path / "a.json", tmp_path / "b.json"
        # The judge's own writer shape, with the platform's line endings.
        without.write_text(json.dumps({"x": 1, "screens": {}}, indent=2) + "\n", encoding="utf-8")
        with_tokens.write_text(json.dumps({"x": 1, "tokens": result, "screens": {}}, indent=2) + "\n", encoding="utf-8")
        assert with_tokens.stat().st_size - without.stat().st_size <= tk.written_size(result)
