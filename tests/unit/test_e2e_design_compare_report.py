"""L1 unit suite: the HTML design-comparison report (KAN-278, epic KAN-198 A15c).

``e2e/scripts/design_compare_report.py`` reads the judge's reports and the measurement folder
(boxes and pictures) and writes one self-contained page, ``design-report.html``: the design and
the real page side by side at one scale, an overlay, red numbered outlines on the regions that
differ, the plain list of differences and the regions that match.

The page is built from files that pull-request code wrote and is opened by people, so most of
what is pinned here is the trust boundary: every string is escaped, the page can make no outside
request (checked by parsing the output, not by searching for substrings), the script is named
by its hash in the Content-Security-Policy, pictures are checked and capped, and bad data makes
an error block and exit 2 while a bad picture only leaves the picture out. No browser is
involved; a real-browser look is recorded in the step notes.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import struct
import sys
import zlib
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "e2e" / "scripts"


def _load() -> ModuleType:
    """Load the report builder as a module by file path.

    Returns:
        The loaded module.
    """
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    spec = importlib.util.spec_from_file_location("design_compare_report_l1", _SCRIPTS / "design_compare_report.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rb = _load()

CHROMIUM, FIREFOX, WEBKIT = "chromium-desktop", "firefox-desktop", "webkit-desktop"
REGIONS = [
    {"name": "topbar", "label": "Top bar", "checked": ["left edge", "top edge", "width", "height", "colour"]},
    {"name": "table", "label": "Repositories table", "checked": ["left edge", "width"]},
    {"name": "card", "label": "Usage card", "checked": ["left edge", "top edge", "width", "height", "colour"]},
]
BOXES = {
    "topbar": {"x": 128, "y": 0, "w": 256, "h": 64},
    "table": {"x": 0, "y": 100, "w": 640, "h": 200},
    "card": {"x": 640, "y": 100, "w": 320, "h": 150},
}


def png(width: int = 1280, height: int = 720, *, signature: bytes = b"\x89PNG\r\n\x1a\n", pad: int = 0) -> bytes:
    """Build a PNG with a valid header and a tiny, not necessarily decodable, body.

    Args:
        width: The width the header declares.
        height: The height the header declares.
        signature: The first eight bytes.
        pad: Extra bytes to append to the data chunk, to make the file bigger.

    Returns:
        The file's bytes.
    """

    def chunk(kind: bytes, data: bytes) -> bytes:
        """Frame one PNG chunk."""
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    # Random bytes do not compress, so a pad of N makes the file about N bytes bigger.
    body = random.Random(7).randbytes(pad) if pad else b"\x00"
    return signature + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(body)) + chunk(b"IEND", b"")


def layout(region="topbar", label="Top bar", axis="h", delta=-10.0, tolerance=8, **extra) -> dict[str, Any]:
    """Build a raw layout finding as the judge writes it.

    Args:
        region: The region id.
        label: The region's display label.
        axis: ``x``, ``y``, ``w`` or ``h``.
        delta: Page value minus design value.
        tolerance: The tolerance exceeded.
        **extra: Fields to add or override.

    Returns:
        The finding.
    """
    return {
        "kind": "layout",
        "region": region,
        "label": label,
        "axis": axis,
        "design": 100,
        "app": 100 + delta,
        "delta": delta,
        "tolerance": tolerance,
        "text": "judge text that must never be shown",
        **extra,
    }


def screen(sid="overview", verdict="differs", findings=None, title="Overview", blocks=None, **extra) -> dict[str, Any]:
    """Build one screen result as the judge writes it.

    Args:
        sid: The screen id.
        verdict: ``match``, ``differs``, ``not_compared`` or ``error``.
        findings: The raw findings; one top-bar gap when the verdict is ``differs`` and none are given.
        title: The display title.
        blocks: The blocks record, added when given.
        **extra: Fields to add or override, for example ``reason``.

    Returns:
        The screen result.
    """
    if findings is None:
        findings = [layout()] if verdict == "differs" else []
    body = {"id": sid, "title": title, "verdict": verdict, "findings": findings, "regions": REGIONS, **extra}
    if blocks is not None:
        body["blocks"] = blocks
    return body


class Run:
    """A fixture folder pair (reports and measurements) written the way the judge and the spec do."""

    def __init__(self, root: Path) -> None:
        """Create the folders.

        Args:
            root: A temporary folder.
        """
        self.report = root / "report"
        self.measure = root / "measure"
        self.report.mkdir()
        self.measure.mkdir()
        self.projects: list[str] = []

    def add(
        self,
        project: str,
        *screens: dict[str, Any],
        design_png: bytes | None = None,
        app_png: bytes | None = None,
        boxes: dict[str, dict[str, Any] | None] | None = None,
        app_boxes: dict[str, dict[str, Any] | None] | None = None,
    ) -> Run:
        """Write one project's fidelity report and measurement file.

        Args:
            project: The browser project name.
            *screens: Its screen results.
            design_png: The design picture's bytes (a 1280 by 720 PNG when omitted).
            app_png: The page picture's bytes (a 1280 by 720 PNG when omitted).
            boxes: Region boxes on the design side (the usual ones when omitted).
            app_boxes: Region boxes on the page side (the design's when omitted).

        Returns:
            This run, for chaining.
        """
        self.projects.append(project)
        (self.report / f"{project}.fidelity.json").write_text(
            json.dumps({"schema": 1, "project": project, "screens": list(screens)}), encoding="utf-8"
        )
        measured = []
        for item in screens:
            if item["verdict"] not in ("match", "differs"):
                continue
            sid = item["id"]
            names = {"design": f"{project}.{sid}.design.png", "app": f"{project}.{sid}.app.png"}
            (self.measure / names["design"]).write_bytes(design_png if design_png is not None else png())
            (self.measure / names["app"]).write_bytes(app_png if app_png is not None else png())
            side = boxes if boxes is not None else BOXES
            other = app_boxes if app_boxes is not None else side
            measured.append(
                {
                    "id": sid,
                    "status": "measured",
                    "design": {"regions": {k: {"box": v, "bg": None, "border": None} for k, v in side.items()}},
                    "app": {"regions": {k: {"box": v, "bg": None, "border": None} for k, v in other.items()}},
                    "images": names,
                }
            )
        (self.measure / f"{project}.measure.json").write_text(
            json.dumps({"schema": 1, "project": project, "screens": measured}), encoding="utf-8"
        )
        return self

    def summary(self, **extra: Any) -> Run:
        """Write ``summary.json`` for the projects added so far.

        Args:
            **extra: Fields to override.

        Returns:
            This run.
        """
        body = {
            "schema": 1,
            "measure_dir_found": True,
            "projects": sorted(self.projects),
            "projects_missing": [],
            "status_counts": {"marked": 1, "not_marked": 0, "no_counterpart": 0},
            "compared": 1,
            "not_compared": 0,
            "errors": 0,
            "findings": 1,
            **extra,
        }
        (self.report / "summary.json").write_text(json.dumps(body), encoding="utf-8")
        return self

    def build(self, **kwargs: Any):
        """Build the report.

        Args:
            **kwargs: Keyword arguments for the builder (for example ``max_bytes``).

        Returns:
            The builder's result.
        """
        return rb.build(self.report, self.measure, **kwargs)


@pytest.fixture
def run(tmp_path) -> Run:
    """Give a test an empty fixture run.

    Args:
        tmp_path: The test's temporary folder.

    Returns:
        The run.
    """
    return Run(tmp_path)


class Doc(HTMLParser):
    """A small parse of the report: every start tag with its attributes, the text, and the script."""

    def __init__(self, html: str) -> None:
        """Parse the page.

        Args:
            html: The report's text.
        """
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.stack: list[tuple[str, dict[str, str | None]]] = []
        self.text: list[tuple[tuple[str, ...], str]] = []
        self.script = ""
        self.head_first: tuple[str, dict[str, str | None]] | None = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        """Record a start tag."""
        entry = (tag, dict(attrs))
        self.tags.append(entry)
        if self.head_first is None and self.stack and self.stack[-1][0] == "head":
            self.head_first = entry
        if tag not in ("meta", "img", "input", "br", "link"):
            self.stack.append(entry)

    def handle_endtag(self, tag):
        """Record an end tag."""
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        """Record text with the tags it sits in."""
        if self.stack and self.stack[-1][0] == "script":
            self.script += data
        elif data.strip():
            self.text.append((tuple(t for t, _ in self.stack), data))

    def find(self, tag: str, cls: str | None = None) -> list[dict[str, str | None]]:
        """Find the attributes of every tag, optionally with a class.

        Args:
            tag: The tag name.
            cls: A class the tag must carry.

        Returns:
            The attribute dictionaries.
        """
        return [a for t, a in self.tags if t == tag and (cls is None or cls in (a.get("class") or "").split())]

    def words(self) -> str:
        """Join all the visible text.

        Returns:
            The text, one space between pieces.
        """
        return " ".join(d.strip() for _, d in self.text)


def doc_of(result) -> Doc:
    """Parse a built report.

    Args:
        result: The builder's result.

    Returns:
        The parsed page.
    """
    assert result.html is not None
    return Doc(result.html)


def basic(run: Run) -> Run:
    """Write a two-browser run with one top-bar gap in each.

    Args:
        run: The empty run.

    Returns:
        The run.
    """
    return run.add(CHROMIUM, screen()).add(FIREFOX, screen()).summary()


class TestNoInput:
    """Nothing to report is not a fault."""

    def test_no_summary_means_no_report_and_no_fault(self, run):
        """No summary means no report and no fault."""
        result = run.build()
        assert result.html is None and result.faults == ()

    def test_a_summary_of_a_run_that_measured_nothing_means_no_report(self, run):
        """A summary of a run that measured nothing means no report."""
        run.summary(measure_dir_found=False, projects=[])
        assert run.build().html is None

    def test_missing_folders_are_not_a_crash(self, tmp_path):
        """Missing folders are not a crash."""
        result = rb.build(tmp_path / "nope", tmp_path / "nada")
        assert result.html is None and result.faults == ()


class TestContent:
    """What a person sees."""

    def test_the_page_names_the_screen_and_the_plain_sentence(self, run):
        """The page names the screen and gives the plain sentence."""
        doc = doc_of(basic(run).build())
        text = doc.words()
        assert "Overview" in text and "Top bar is 10 px shorter than in the design" in text
        assert "px)" not in text and "judge text" not in text

    def test_a_difference_names_every_browser_that_shows_it(self, run):
        """A difference names every browser that shows it."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen()).add(WEBKIT, screen()).summary()
        assert "Chromium, Firefox and WebKit" in doc_of(run.build()).words()

    def test_the_heading_counts_differences_and_names_the_browsers_behind_it(self, run):
        """The heading counts differences and names the browsers behind it."""
        text = doc_of(basic(run).build()).words()
        assert "1 difference" in text and "Chromium and Firefox" in text

    def test_the_heading_names_only_the_browsers_that_differ(self, run):
        """One browser differs and one matches: the heading names the first only."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(verdict="match")).summary()
        doc = doc_of(run.build())
        headings = [data for tags, data in doc.text if tags[-2:] == ("h2", "span")]
        assert headings == ["1 difference in Chromium"]

    def test_a_difference_in_one_browser_says_the_others_are_within_the_limit(self, run):
        """A difference in one browser says the others are within the allowed difference."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(verdict="match")).summary()
        assert "Within the allowed difference in Firefox" in doc_of(run.build()).words()

    def test_a_browser_with_the_same_gap_at_another_size_is_not_called_within_the_limit(self, run):
        """A browser that has the same kind of gap at another size is not said to be within the limit."""
        run.add(CHROMIUM, screen(findings=[layout(delta=-10.0)])).add(WEBKIT, screen(findings=[layout(delta=-18.0)]))
        run.add(FIREFOX, screen(verdict="match")).summary()
        text = doc_of(run.build()).words()
        assert "Within the allowed difference in Firefox." in text
        assert "Within the allowed difference in Chromium" not in text
        assert "WebKit show it at a different size (see 2)" not in text
        assert "Chromium shows it at a different size (see 2)" in text
        assert "WebKit shows it at a different size (see 1)" in text

    def test_a_browser_without_this_difference_is_not_blamed_for_a_different_one(self, run):
        """Another region's difference in a browser does not stop it being within the limit for this one."""
        card = layout(region="card", label="Usage card", delta=-16.0)
        run.add(CHROMIUM, screen(findings=[layout(delta=-10.0), card])).add(FIREFOX, screen(findings=[layout()]))
        run.summary()
        text = doc_of(run.build()).words()
        assert "Within the allowed difference in Firefox." in text
        assert "different size" not in text

    def test_a_differing_screen_lists_only_the_untouched_regions_as_matching(self, run):
        """A region with a difference is not also listed under "Matches the design"."""
        text = doc_of(basic(run).build()).words()
        assert "Repositories table: checked" in text and "Usage card: checked" in text
        assert "Top bar: checked" not in text

    def test_a_difference_says_where_a_browser_could_not_be_compared(self, run):
        """A difference says in which browser the comparison failed."""
        run.add(CHROMIUM, screen()).add(
            FIREFOX, screen(verdict="error", reason="no measurement for this screen")
        ).summary()
        assert "Could not be compared in Firefox" in doc_of(run.build()).words()

    def test_a_clean_screen_says_so_lists_its_regions_and_has_no_outline(self, run):
        """A clean screen says so, lists its regions with what was checked, and has no outline."""
        run.add(CHROMIUM, screen(verdict="match", title="Sign-in")).summary()
        doc = doc_of(run.build())
        text = doc.words()
        assert "No differences in the measured part in Chromium" in text
        assert not doc.find("div", "box")
        assert "Repositories table" in text and "left edge and width" in text
        assert "not checked: top edge, height and colour" in text

    def test_the_worst_verdict_wins_and_all_browsers_are_named(self, run):
        """The worst verdict wins and all browsers are named."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(verdict="error", reason="boom")).add(
            WEBKIT, screen(verdict="match")
        ).summary()
        text = doc_of(run.build()).words()
        assert "Could not be compared" in text
        for name in ("Chromium", "Firefox", "WebKit"):
            assert name in text

    def test_phones_are_never_a_pass(self, run):
        """Browsers that were not compared are named once and never read as a pass."""
        run.add(CHROMIUM, screen(verdict="match")).add(
            "iphone", screen(verdict="not_compared", reason="design has no phone layout")
        ).summary()
        doc = doc_of(run.build())
        assert "Not compared in iphone: design has no phone layout" in doc.words()
        headings = [data for tags, data in doc.text if tags[-2:] == ("h2", "span")]
        assert headings == ["No differences in the measured part in Chromium"]

    @pytest.mark.parametrize("verdict", ["error", "not_compared"])
    def test_a_screen_no_browser_compared_never_lists_matches(self, run, verdict):
        """H1: with no browser compared, nothing can be said to match, and the screen is not counted as compared."""
        run.add(CHROMIUM, screen(verdict=verdict, reason="nothing to compare")).summary()
        text = doc_of(run.build()).words()
        assert "Matches the design" not in text and "checked:" not in text
        assert "0 screens compared" in text

    def test_regions_are_listed_as_matching_only_from_a_browser_that_compared(self, run):
        """H1: an erroring first browser does not hide the regions of the browser that did compare."""
        run.add(CHROMIUM, screen(verdict="error", reason="boom")).add(FIREFOX, screen(verdict="match")).summary()
        text = doc_of(run.build()).words()
        assert "Repositories table: checked" in text and "1 screen compared" in text

    def test_a_browser_with_no_measurement_is_named(self, run):
        """A browser the judge found no measurement for is named."""
        basic(run).summary(projects_missing=["webkit-desktop"])
        assert "No measurement from WebKit" in doc_of(run.build()).words()

    def test_differences_are_listed_largest_first_and_numbered(self, run):
        """Differences are listed largest first and numbered."""
        findings = [layout(region="card", label="Usage card", delta=-16.0), layout(delta=-66.0)]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        text = doc_of(run.build()).words()
        assert text.index("Top bar is 66 px") < text.index("Usage card is 16 px")

    def test_the_known_overview_differences_read_in_plain_words(self, run):
        """The known Overview differences read in plain words."""
        findings = [
            layout(region="topbar", label="Top bar", axis="h", delta=-10.0),
            layout(region="card", label="Usage card", axis="w", delta=159.84),
            layout(region="card", label="Usage card", axis="h", delta=-66.0),
        ]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        text = doc_of(run.build()).words()
        for sentence in (
            "Top bar is 10 px shorter than in the design",
            "Usage card is 160 px wider than in the design",
            "Usage card is 66 px shorter than in the design",
        ):
            assert sentence in text

    def test_too_many_differences_are_cut_with_a_note(self, run, monkeypatch):
        """Too many differences are cut with a note."""
        monkeypatch.setattr(rb, "MAX_DIFFERENCES", 1)
        findings = [layout(delta=-66.0), layout(region="card", label="Usage card", delta=-16.0)]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        text = doc_of(run.build()).words()
        assert "and 1 more not shown" in text
        assert "Top bar is 66 px" in text and "Usage card is 16 px" not in text


class TestPictures:
    """Scale, outlines and the overlay."""

    def test_each_picture_is_embedded_once(self, run):
        """Each picture is embedded once, so the overlay costs no second copy."""
        doc = doc_of(basic(run).build())
        assert len(doc.find("img")) == 4

    def test_pictures_are_data_uris_only(self, run):
        """Pictures are data URIs of PNGs only."""
        doc = doc_of(basic(run).build())
        assert all((a["src"] or "").startswith("data:image/png;base64,") for a in doc.find("img"))

    def test_both_pictures_of_a_browser_share_one_scale(self, run):
        """Both pictures of a browser share one scale: widths in proportion to their CSS widths."""
        run.add(CHROMIUM, screen(), design_png=png(1360, 1000), app_png=png(1280, 720)).summary()
        doc = doc_of(run.build())
        widths = [a["style"] for a in doc.find("figure", "pic")]
        assert "--w:1360" in widths[0] and "--w:1280" in widths[1]
        assert "--max:1360" in doc.find("div", "pair")[0]["style"]

    def test_an_outline_is_placed_in_percent_of_its_picture(self, run):
        """An outline is placed in percent of its own picture's CSS size."""
        run.add(CHROMIUM, screen()).summary()
        boxes = doc_of(run.build()).find("div", "box")
        assert len(boxes) == 2
        style = boxes[0]["style"]
        assert "left:10.000%" in style and "top:0.000%" in style
        assert "width:20.000%" in style and "height:8.889%" in style

    def test_both_pictures_get_the_outline_and_its_number(self, run):
        """Both pictures get the outline and its number."""
        doc = doc_of(basic(run).build())
        numbers = [d for tags, d in doc.text if "span" in tags and d.strip() == "1"]
        assert len(numbers) >= 4

    def test_a_region_with_several_differences_has_one_outline_numbered_with_all_of_them(self, run):
        """A region with several differences has one outline numbered with all of them."""
        findings = [layout(axis="h", delta=-66.0), layout(axis="w", delta=-30.0), layout(axis="x", delta=20.0)]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        doc = doc_of(run.build())
        assert len(doc.find("div", "box")) == 2
        assert any(d.strip() == "1, 2, 3" for _, d in doc.text)

    def test_the_tooltip_holds_every_sentence_of_the_region(self, run):
        """The tooltip holds every sentence of the region."""
        findings = [layout(axis="h", delta=-66.0), layout(axis="w", delta=-30.0)]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        title = doc_of(run.build()).find("div", "box")[0]["title"] or ""
        assert "66 px shorter" in title and "30 px narrower" in title

    def test_numbers_are_fixed_per_screen_and_a_browser_shows_only_its_own(self, run):
        """Numbers are fixed per screen; a browser's view shows only the differences it has."""
        both = [layout(delta=-66.0), layout(region="card", label="Usage card", delta=-16.0)]
        only_chromium = [both[0]]
        run.add(CHROMIUM, screen(findings=both)).add(FIREFOX, screen(findings=only_chromium)).summary()
        doc = doc_of(run.build())
        assert [v["data-project"] for v in doc.find("div", "view")] == [CHROMIUM, FIREFOX]
        # Chromium shows two regions (two outlines each side), Firefox one; numbers are the screen's.
        numbers = [d.strip() for tags, d in doc.text if tags[-1] == "span" and d.strip() in {"1", "2"}]
        assert numbers == ["1", "2", "1", "2", "1", "1"]

    def test_a_difference_that_is_not_listed_gets_no_outline(self, run, monkeypatch):
        """L2: outline numbers always point at an item of the list."""
        monkeypatch.setattr(rb, "MAX_DIFFERENCES", 1)
        findings = [layout(delta=-66.0), layout(region="card", label="Usage card", delta=-16.0)]
        run.add(CHROMIUM, screen(findings=findings)).summary()
        doc = doc_of(run.build())
        assert len(doc.find("div", "box")) == 2

    def test_a_region_missing_on_one_side_is_outlined_only_where_it_exists(self, run):
        """A region missing on one side is outlined only where it exists."""
        missing = {"kind": "missing", "region": "card", "label": "Usage card", "side": "app", "text": "x"}
        run.add(CHROMIUM, screen(findings=[missing]), app_boxes={**BOXES, "card": None}).summary()
        assert len(doc_of(run.build()).find("div", "box")) == 1

    def test_a_box_that_reaches_past_its_picture_gets_a_note(self, run):
        """A box that reaches more than 2 px past its picture gets a visible note."""
        far = {**BOXES, "topbar": {"x": 0, "y": 0, "w": 3000, "h": 64}}
        run.add(CHROMIUM, screen(), boxes=far).summary()
        assert "do not line up with the measured boxes" in doc_of(run.build()).words()

    def test_the_overlay_is_the_same_two_pictures_with_a_slider(self, run):
        """The overlay is the same two pictures with a slider and mode buttons."""
        doc = doc_of(basic(run).build())
        assert len(doc.find("input", "mix")) == 2
        assert {a["data-mode"] for a in doc.find("button") if a.get("data-mode")} == {"side", "overlay", "difference"}

    def test_the_difference_mode_is_a_third_button_in_every_view_in_a_fixed_order(self, run):
        """KAN-281: each browser view offers Side by side, Overlay and Difference, in that order."""
        doc = doc_of(basic(run).build())
        modes = [a["data-mode"] for a in doc.find("button") if a.get("data-mode")]
        assert modes == ["side", "overlay", "difference"] * 2
        assert "Difference" in {d.strip() for tags, d in doc.text if "button" in tags}

    def test_the_difference_mode_adds_no_picture_and_no_new_markup_kind(self, run):
        """KAN-281: the mode reuses the two pictures of each view, so the picture count stays at two a view."""
        result = basic(run).build()
        doc = doc_of(result)
        assert len(doc.find("img")) == 2 * len(doc.find("div", "view"))
        assert {t for t, _ in doc.tags} <= rb.ALLOWED_TAGS

    def test_every_pair_starts_in_side_by_side_so_a_page_without_scripts_shows_it(self, run):
        """KAN-281: the default mode is still side by side; the mode buttons are script-only."""
        doc = doc_of(basic(run).build())
        assert [a["data-mode"] for a in doc.find("div", "pair")] == ["side", "side"]
        assert len(doc.find("div", "controls")) == 2
        assert all("js-only" in (a["class"] or "").split() for a in doc.find("div", "controls"))

    def test_a_reading_line_follows_every_pair(self, run):
        """KAN-281: one line under each pair says how to read the difference view."""
        result = basic(run).build()
        assert result.html.count('</figure></div><p class="how">') == 2
        words = doc_of(result).words()
        assert "Dark means the same, bright means different." in words
        assert "Doubled text" in words and "font smoothing" in words

    def test_the_css_blends_the_page_picture_onto_the_design_picture_in_the_difference_mode_only(self):
        """KAN-281: the blend sits on the second picture under the difference mode and nowhere else."""
        css = " ".join(rb._CSS.split())
        assert re.findall(r"mix-blend-mode: ?(\w+)", css) == ["difference"]
        rule = re.search(r'\.pair\[data-mode="difference"\] \.pic:nth-child\(2\) \{([^}]*)\}', css)
        assert rule is not None and "mix-blend-mode: difference" in rule.group(1)
        # The two pictures share one grid cell, as in the overlay, or there is nothing to subtract.
        assert re.search(r'\.pair\[data-mode="difference"\][^{]*\{[^}]*display: grid', css)
        assert re.search(r'\.pair\[data-mode="difference"\] \.pic[^{]*\{[^}]*grid-area: 1 / 1', css)

    def test_the_css_isolates_the_pair_so_the_blend_meets_only_the_design_picture(self):
        """KAN-281: without isolation the page's own background would be subtracted too."""
        css = " ".join(rb._CSS.split())
        assert re.search(r'\.pair\[data-mode="difference"\] \{[^}]*isolation: isolate', css)

    def test_the_css_brightens_the_blend_so_a_dark_console_shows_its_differences(self):
        """KAN-281: two dark pictures subtract to near black, so the difference view is brightened."""
        css = " ".join(rb._CSS.split())
        assert re.search(r'\.pair\[data-mode="difference"\] \{[^}]*filter: brightness\(3\)', css)
        assert css.count("filter:") == 1, "no other mode is filtered"

    def test_the_css_hides_the_outlines_and_captions_in_the_difference_mode(self):
        """KAN-281: the blend would invert the red outlines, so they are hidden in that mode."""
        css = " ".join(rb._CSS.split())
        assert re.search(r'\.pair\[data-mode="difference"\] \.box \{[^}]*display: none', css)
        assert re.search(r'\.pair\[data-mode="difference"\] figcaption \{[^}]*display: none', css)

    def test_the_reading_line_is_hidden_unless_the_pair_is_in_the_difference_mode(self):
        """KAN-281: the line shows only in the difference mode."""
        css = " ".join(rb._CSS.split())
        assert re.search(r"\.how \{[^}]*display: none", css)
        assert re.search(r'\.pair\[data-mode="difference"\] \+ \.how \{[^}]*display: block', css)

    def test_without_scripts_every_browser_view_is_shown(self, run):
        """Without scripts every browser view is shown, stacked: no view is hidden in the markup."""
        doc = doc_of(basic(run).build())
        assert len(doc.find("div", "view")) == 2
        assert all("hidden" not in a for a in doc.find("div", "view"))


class TestSafety:
    """The page is built from files pull-request code wrote."""

    def test_the_csp_is_the_first_element_of_the_head_and_complete(self, run):
        """The CSP is the first element of the head and complete."""
        doc = doc_of(basic(run).build())
        assert doc.head_first is not None and doc.head_first[0] == "meta"
        assert (doc.head_first[1]["http-equiv"] or "").lower() == "content-security-policy"
        policy = doc.head_first[1]["content"] or ""
        for part in (
            "default-src 'none'",
            "img-src data:",
            "style-src 'unsafe-inline'",
            "base-uri 'none'",
            "form-action 'none'",
        ):
            assert part in policy

    def test_escaping_covers_quotes_so_text_can_sit_in_an_attribute(self):
        """Text with quotes and angle brackets is safe inside a double-quoted attribute."""
        out = rb._esc("a\"b'c<d>&")
        assert '"' not in out and "'" not in out and "<" not in out and ">" not in out

    def test_the_script_is_named_by_its_hash(self, run):
        """There is one script and the policy names it by the SHA-256 of its exact text."""
        doc = doc_of(basic(run).build())
        assert len(doc.find("script")) == 1 and doc.find("script")[0] == {}
        digest = base64.b64encode(hashlib.sha256(doc.script.encode("utf-8")).digest()).decode("ascii")
        assert f"script-src 'sha256-{digest}'" in (doc.head_first[1]["content"] or "")

    def test_the_script_uses_listeners_never_inline_handlers(self, run):
        """The script adds listeners; no tag carries an inline handler."""
        doc = doc_of(basic(run).build())
        assert "addEventListener" in doc.script
        assert not [a for _, attrs in doc.tags for a in attrs if a.startswith("on")]

    def test_only_allow_listed_tags_and_attributes_appear(self, run):
        """Only allow-listed tags and attributes appear."""
        doc = doc_of(basic(run).build())
        tags = {t for t, _ in doc.tags}
        assert tags <= rb.ALLOWED_TAGS
        attrs = {a for _, d in doc.tags for a in d}
        assert attrs <= rb.ALLOWED_ATTRIBUTES

    def test_no_attribute_holds_a_url_and_there_is_no_outside_resource(self, run):
        """No attribute holds a URL and there is no link, outside script or form."""
        doc = doc_of(basic(run).build())
        for tag, attrs in doc.tags:
            for name, value in attrs.items():
                if name != "src":
                    assert "://" not in (value or ""), (tag, name)
        assert not doc.find("link") and not doc.find("a") and not doc.find("form") and not doc.find("iframe")

    HOSTILE = "<script>alert(1)</script>\"'&"

    def test_a_hostile_reason_is_escaped_text(self, run):
        """A hostile reason from the judge is shown as text only."""
        run.add(CHROMIUM, screen(verdict="error", reason=self.HOSTILE)).summary()
        result = run.build()
        assert "<script>alert(1)</script>" not in result.html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in result.html
        assert len(Doc(result.html).find("script")) == 1

    @pytest.mark.parametrize("where", ["title", "label", "region_label", "checked", "project"])
    def test_hostile_display_text_is_refused_and_shown_only_as_a_fault(self, run, where):
        """Hostile titles, labels and project names are refused: an error block, exit 2, never markup."""
        hostile = self.HOSTILE
        item = screen()
        if where == "title":
            item["title"] = hostile
        elif where == "label":
            item["findings"][0]["label"] = hostile
        elif where == "region_label":
            item["regions"] = [{**item["regions"][0], "label": hostile}]
        elif where == "checked":
            item["regions"] = [{**item["regions"][0], "checked": [hostile]}]
        project = hostile if where == "project" else CHROMIUM
        if where == "project":
            run.projects.append(project)
            run.summary()
        else:
            run.add(project, item).summary()
        result = run.build()
        assert result.faults
        assert result.html is not None and hostile not in result.html
        assert len(Doc(result.html).find("script")) == 1

    def test_the_judges_own_text_field_is_never_shown(self, run):
        """The judge's own text field is never shown."""
        assert "judge text" not in basic(run).build().html


class TestFaultsAndLimits:
    """Bad data is an error block; a bad picture is only left out."""

    def test_a_malformed_fidelity_file_is_an_error_block_and_the_rest_still_shows(self, run):
        """A malformed fidelity file is an error block and the other browsers still show."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen()).summary()
        (run.report / f"{FIREFOX}.fidelity.json").write_text("{nope", encoding="utf-8")
        result = run.build()
        text = Doc(result.html).words()
        assert result.faults and "Could not read the Firefox result" in text
        assert "Top bar is 10 px shorter" in text

    def test_a_project_the_summary_lists_but_has_no_file_is_a_fault(self, run):
        """A project the summary lists but with no report file is a fault."""
        basic(run).summary(projects=[CHROMIUM, FIREFOX, WEBKIT])
        result = run.build()
        assert result.faults and "webkit-desktop" in " ".join(result.faults)

    @pytest.mark.parametrize("tolerance", [0, -1, "8"])
    def test_a_bad_tolerance_is_a_fault_in_that_screen_only(self, run, tolerance):
        """A tolerance that is not above zero is a fault."""
        run.add(CHROMIUM, screen(findings=[layout(tolerance=tolerance)])).summary()
        result = run.build()
        assert result.faults and "Could not read the Chromium result" in Doc(result.html).words()

    def test_a_screen_one_browser_could_not_read_is_headed_as_not_compared_there(self, run):
        """A screen that is readable in one browser and not in another is headed as an error."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(findings=[layout(tolerance=0)])).summary()
        text = Doc(run.build().html).words()
        assert "Could not be compared in Firefox" in text and "1 difference in" not in text

    @pytest.mark.parametrize("bad", [float("nan"), 1e9, "12", None, True])
    def test_a_bad_measured_box_is_a_fault(self, run, bad):
        """A box with a non-finite, huge or non-numeric value is a fault."""
        boxes = {**BOXES, "topbar": {"x": bad, "y": 0, "w": 256, "h": 64}}
        run.add(CHROMIUM, screen(), boxes=boxes).summary()
        result = run.build()
        assert result.faults

    @pytest.mark.parametrize("bad", [["x"], {}, {"a": 1}, 1, None, True])
    def test_a_measured_screen_id_that_is_not_text_is_a_missing_measurement_not_a_crash(self, run, bad):
        """M1: an unhashable or non-text id in the measurement file cannot crash the builder."""
        run.add(CHROMIUM, screen()).summary()
        path = run.measure / f"{CHROMIUM}.measure.json"
        body = json.loads(path.read_text(encoding="utf-8"))
        body["screens"][0]["id"] = bad
        path.write_text(json.dumps(body), encoding="utf-8")
        result = run.build()
        assert result.html is not None and any("no measurement" in f for f in result.faults)

    @pytest.mark.parametrize("name", ["summary.json", f"{CHROMIUM}.fidelity.json", f"{CHROMIUM}.measure.json"])
    def test_a_json_file_over_the_cap_is_a_fault_not_a_giant_read(self, run, monkeypatch, name):
        """M2: a JSON file is size-checked before it is read."""
        basic(run).summary()
        monkeypatch.setattr(rb, "MAX_JSON_BYTES", 10)
        result = run.build()
        assert any("too large" in f for f in result.faults)

    def test_text_alone_over_the_cap_is_said(self, run):
        """L3: the size cap is checked at the end, and a page that cannot meet it says so."""
        result = basic(run).build(max_bytes=100)
        assert any("over its size cap" in f for f in result.faults)

    def test_a_picture_path_that_is_not_a_file_is_never_opened(self, run, monkeypatch):
        """L4: a directory (or a named pipe) in a picture's place is left out without opening it."""
        basic(run)
        for picture in run.measure.glob("*.png"):
            picture.unlink()
            picture.mkdir()
        real = pathlib.Path.open

        def spy(self, *args, **kwargs):
            """Fail if a picture path is opened."""
            assert self.suffix != ".png", "a picture path that is not a file was opened"
            return real(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, "open", spy)
        result = run.build()
        assert result.faults == () and "Picture left out" in Doc(result.html).words()

    def test_a_difference_alone_is_never_a_fault(self, run):
        """A report full of differences has no fault."""
        assert basic(run).build().faults == ()

    def test_a_non_png_picture_is_left_out_with_a_note_and_is_no_fault(self, run):
        """A picture that is not a PNG is left out with a note and is no fault."""
        run.add(CHROMIUM, screen(), design_png=png(signature=b"GIF89a..")).summary()
        result = run.build()
        assert result.faults == ()
        assert "not a PNG" in Doc(result.html).words()
        assert len(Doc(result.html).find("img")) == 0

    def test_a_missing_picture_file_is_left_out_with_a_note(self, run):
        """A picture file that is gone is left out with a note."""
        basic(run)
        (run.measure / f"{CHROMIUM}.overview.design.png").unlink()
        result = run.build()
        assert result.faults == () and "Picture left out" in Doc(result.html).words()

    def test_an_oversized_file_is_left_out(self, run, monkeypatch):
        """A picture over the byte cap is left out."""
        monkeypatch.setattr(rb, "MAX_PICTURE_BYTES", 300)
        run.add(CHROMIUM, screen(), design_png=png(pad=50_000)).summary()
        result = run.build()
        assert result.faults == () and "too large" in Doc(result.html).words()

    @pytest.mark.parametrize("size", [(100_000, 10), (10, 100_000), (8001, 10), (4000, 4000)])
    def test_a_picture_that_declares_a_huge_size_is_left_out(self, run, size):
        """A small file that declares a huge size is left out: the reader's browser would decode it."""
        run.add(CHROMIUM, screen(), design_png=png(*size)).summary()
        result = run.build()
        assert result.faults == () and "too large" in Doc(result.html).words()

    def test_a_picture_that_will_not_fit_is_never_encoded(self, run, monkeypatch):
        """The size estimate keeps the builder from encoding pictures it already knows it must leave out."""
        big = png(pad=60_000)
        run.add(CHROMIUM, screen(), design_png=big, app_png=big).add(FIREFOX, screen(), design_png=big, app_png=big)
        run.summary()
        full = len(run.build().html)
        calls = []
        real = rb._data_uri
        monkeypatch.setattr(rb, "_data_uri", lambda picture: calls.append(picture) or real(picture))
        run.build(max_bytes=full - 20_000)
        assert len(calls) == 2

    def test_the_file_cap_leaves_out_the_later_browsers_pictures_and_says_so(self, run):
        """The file cap leaves out the later browsers' pictures, says so, and keeps every difference."""
        big = png(pad=60_000)
        run.add(CHROMIUM, screen(), design_png=big, app_png=big).add(FIREFOX, screen(), design_png=big, app_png=big)
        run.summary()
        full = len(run.build().html)
        result = run.build(max_bytes=full - 20_000)
        text = Doc(result.html).words()
        assert len(result.html.encode("utf-8")) <= full - 20_000
        assert "Pictures for Firefox left out" in text
        assert "Top bar is 10 px shorter" in text and "Firefox" in text
        assert {a["data-project"] for a in Doc(result.html).find("div", "view")} == {CHROMIUM}

    def test_too_many_screens_are_cut_with_a_note(self, run, monkeypatch):
        """Too many screens are cut with a note."""
        monkeypatch.setattr(rb, "MAX_SCREENS", 1)
        run.add(CHROMIUM, screen(), screen(sid="signin", title="Sign-in")).summary()
        assert "1 more screen not shown" in Doc(run.build().html).words()


class TestCommandLine:
    """Files and exit codes."""

    def _args(self, run, out):
        """Build the command line.

        Args:
            run: The fixture run.
            out: The output file.

        Returns:
            The argument list.
        """
        return ["--report-dir", str(run.report), "--measure-dir", str(run.measure), "--out", str(out)]

    def test_it_writes_the_report_and_exits_zero_for_differences(self, run, tmp_path):
        """It writes the report and exits zero when there are differences."""
        out = tmp_path / "design-report.html"
        assert rb.main(self._args(basic(run), out)) == 0
        assert out.read_text(encoding="utf-8").startswith("<!doctype html>")

    def test_it_exits_two_but_still_writes_the_report_for_bad_data(self, run, tmp_path):
        """It exits two but still writes the report for bad data."""
        run.add(CHROMIUM, screen()).summary()
        (run.report / f"{CHROMIUM}.fidelity.json").write_text("[]", encoding="utf-8")
        out = tmp_path / "design-report.html"
        assert rb.main(self._args(run, out)) == 2
        assert out.is_file()

    def test_no_input_means_no_file_and_exit_zero(self, run, tmp_path):
        """No input means no file and exit zero."""
        out = tmp_path / "design-report.html"
        assert rb.main(self._args(run, out)) == 0
        assert not out.exists()

    def test_by_default_the_report_goes_beside_the_reports(self, run):
        """By default the report goes into the report folder as design-report.html."""
        basic(run)
        assert rb.main(["--report-dir", str(run.report), "--measure-dir", str(run.measure)]) == 0
        assert (run.report / "design-report.html").is_file()

    def test_an_old_report_is_removed_when_there_is_no_input(self, run):
        """A report left by an earlier run never stands in for this run's result."""
        (run.report / "design-report.html").write_text("old", encoding="utf-8")
        assert rb.main(["--report-dir", str(run.report), "--measure-dir", str(run.measure)]) == 0
        assert not (run.report / "design-report.html").exists()


def blocks_record(
    unlisted_app=2, unlisted_design=1, truncated=0, heights=None, app_coverage=41.2
) -> dict[str, Any]:
    """Build a blocks record as the judge writes it.

    Args:
        unlisted_app: How many unlisted boxes the page side carries.
        unlisted_design: How many unlisted boxes the design side carries.
        truncated: The truncation count on both sides.
        heights: The design's and the page's document height; omitted from the record (an older producer) when ``None``.
        app_coverage: The page side's coverage.

    Returns:
        The record.
    """

    def side(count: int, coverage: float, height: float | None) -> dict[str, Any]:
        """Build one side of the record.

        Args:
            count: How many unlisted boxes the side carries.
            coverage: The side's coverage.
            height: The side's document height, or ``None`` to leave the key out.

        Returns:
            The side as the judge writes it.
        """
        body = {
            "coverage": coverage,
            "unlisted": [{"x": 200, "y": 100, "w": 60, "h": 60} for _ in range(count)],
            "truncated": truncated,
        }
        if height is not None:
            body["page_height"] = height
        return body

    design_height, app_height = heights if heights else (None, None)
    return {
        "design": side(unlisted_design, 38.6, design_height),
        "app": side(unlisted_app, app_coverage, app_height),
    }


def dashed(run: Run) -> Run:
    """A two-browser run with a top-bar gap and one unlisted block per side.

    Args:
        run: The empty run.

    Returns:
        The run.
    """
    record = blocks_record(unlisted_app=1, unlisted_design=1)
    return run.add(CHROMIUM, screen(blocks=record)).add(FIREFOX, screen(blocks=record)).summary()


class TestBlocks:
    """The unlisted blocks and the coverage line (KAN-282)."""

    def test_a_view_names_the_coverage_and_the_not_compared_counts(self, run):
        """Each browser view says how much the listed regions cover and what they do not."""
        record = blocks_record(unlisted_app=2, unlisted_design=1)
        run.add(CHROMIUM, screen(blocks=record)).add(FIREFOX, screen(blocks=record)).summary()
        text = doc_of(run.build()).words()
        assert (
            "The listed regions cover 38.6% of the design and 41.2% of the page; "
            "2 blocks on the page and 1 in the design are not compared." in text
        )

    def test_a_screen_states_how_much_of_it_was_measured_once(self, run):
        """One sentence per screen, under its heading, folded over the browsers (KAN-332)."""
        record = blocks_record(unlisted_app=2, unlisted_design=1, heights=(810, 1023))
        run.add(CHROMIUM, screen(blocks=record)).add(FIREFOX, screen(blocks=record)).summary()
        text = doc_of(run.build()).words()
        assert text.count("% of the page and 38.6% of the design; 2 blocks on the page and 1 in the design") == 1
        assert "; the page is 213 px taller than the design." in text

    def test_the_cautious_browser_sets_the_coverage_in_the_sentence(self, run):
        """The lowest page coverage of the compared browsers is the one stated."""
        run.add(CHROMIUM, screen(blocks=blocks_record(app_coverage=41.2))).add(
            FIREFOX, screen(blocks=blocks_record(app_coverage=30.5))
        ).summary()
        text = doc_of(run.build()).words()
        assert "Measured: the listed regions cover 30.5% of the page and 38.6% of the design" in text

    def test_a_screen_without_a_blocks_record_has_no_measured_sentence(self, run):
        """An older producer wrote no record: the page says nothing about coverage, never a made-up number."""
        run.add(CHROMIUM, screen()).summary()
        assert "% of the page and" not in doc_of(run.build()).words()

    def test_a_clean_screen_is_worded_as_no_differences_in_the_measured_part(self, run):
        """The words do not claim the whole page matches (KAN-332); the region list keeps its own heading."""
        run.add(CHROMIUM, screen(verdict="match", blocks=blocks_record())).summary()
        doc = doc_of(run.build())
        headings = [data for tags, data in doc.text if tags[-2:] == ("h2", "span")]
        assert headings == ["No differences in the measured part in Chromium"]
        assert "Matches the design in" not in doc.words()
        assert "Matches the design" in [data for tags, data in doc.text if tags[-1] == "h3"]

    def test_the_lead_says_a_clean_screen_is_only_as_good_as_the_part_measured(self, run):
        """The lead tells the reader how to take 'no differences'."""
        run.add(CHROMIUM, screen(verdict="match")).summary()
        assert "only as good as the part that is measured" in doc_of(run.build()).words()

    def test_the_blocks_line_comes_after_the_how_to_read_line(self, run):
        """The line sits after the reading line: that line's Difference-view visibility is a sibling selector."""
        doc = doc_of(dashed(run).build())
        pieces = [d.strip() for _, d in doc.text]
        how = [i for i, d in enumerate(pieces) if d.startswith("Dark means the same")]
        line = [i for i, d in enumerate(pieces) if d.startswith("The listed regions cover")]
        assert len(how) == len(line) == 2  # one of each per browser view
        assert all(h < b for h, b in zip(how, line, strict=False))

    def test_the_unlisted_blocks_are_dashed_outlines_on_both_pictures(self, run):
        """Each side's unlisted blocks are dashed outlines, positioned like the red ones."""
        doc = doc_of(dashed(run).build())
        dashes = doc.find("div", "dash")
        assert len(dashes) == 4  # two views, one unlisted block per side
        assert all(a.get("style") and "%" in a["style"] for a in dashes)
        assert len(doc.find("p", "blocks")) == 2

    def test_a_project_without_blocks_data_gets_no_line_and_no_dashes(self, run):
        """A browser whose screen result carries no blocks record says nothing."""
        run.add(CHROMIUM, screen(blocks=blocks_record(unlisted_app=2, unlisted_design=1))).add(FIREFOX, screen())
        run.summary()
        doc = doc_of(run.build())
        assert len(doc.find("p", "blocks")) == 1
        assert len(doc.find("div", "dash")) == 3

    def test_the_dashed_markup_stays_inside_the_allow_lists(self, run):
        """Dashes are plain divs with a style: no new tag, no new attribute kind."""
        doc = doc_of(dashed(run).build())
        assert {t for t, _ in doc.tags} <= rb.ALLOWED_TAGS
        assert {a for _, attrs in doc.tags for a in attrs} <= rb.ALLOWED_ATTRIBUTES

    def test_the_css_hides_the_dashes_beside_the_boxes_in_the_difference_mode(self):
        """The blend would invert the dashes too, so they hide in that mode with the red outlines."""
        css = " ".join(rb._CSS.split())
        assert re.search(r'\.pair\[data-mode="difference"\] \.dash \{[^}]*display: none', css)
        rule = re.search(r"\.dash \{([^}]*)\}", css)
        assert rule is not None
        assert "dashed" in rule.group(1) and "var(--muted)" in rule.group(1)
        assert "var(--red)" not in rule.group(1), "the dashes must not look like the difference outlines"

    def test_hostile_blocks_are_that_screens_fault_and_other_screens_still_show(self, run):
        """A malformed blocks record is a fault naming blocks; a clean screen still renders fully."""
        run.add(CHROMIUM, screen(blocks="not a record"), screen("usage", verdict="match", title="Usage")).summary()
        result = run.build()
        assert any("blocks" in fault for fault in result.faults)
        text = doc_of(result).words()
        assert "Could not be compared" in text and "No differences in the measured part in Chromium" in text

    def test_a_record_without_blocks_builds_the_page_it_always_did(self, run):
        """A screen result without a blocks field (an older producer) renders with no line and no dash."""
        doc = doc_of(basic(run).build())
        assert not doc.find("p", "blocks") and not doc.find("div", "dash")

    def test_hundreds_of_dashes_stay_under_the_size_cap(self, run):
        """The picture budget counts the dashed markup, so outlines cannot squeeze pictures out unnoticed."""
        many = blocks_record(unlisted_app=150, unlisted_design=150)
        run.add(CHROMIUM, screen(blocks=many)).add(FIREFOX, screen(blocks=many)).summary()
        result = run.build(max_bytes=200_000)
        assert len(result.html.encode("utf-8")) <= 200_000
        assert not any("size cap" in fault for fault in result.faults)


def count_finding(design=3, app=2, region="topbar", label="Top bar") -> dict[str, Any]:
    """Build a raw count finding as the judge writes it (KAN-283).

    Args:
        design: How many items the design holds.
        app: How many items the page holds.
        region: The region id.
        label: The region's display label.

    Returns:
        The finding.
    """
    return {
        "kind": "count",
        "region": region,
        "label": label,
        "design": design,
        "app": app,
        "text": "judge text that must never be shown",
    }


class TestCounts:
    """A different item count reads like any other difference (KAN-283): no builder code is specific to it."""

    def test_the_page_says_the_counts_in_plain_words(self, run):
        """The sentence names the page's count first and the design's second, and never the judge's text."""
        run.add(CHROMIUM, screen(findings=[count_finding()])).summary()
        text = doc_of(run.build()).words()
        assert "Top bar: 2 items on the page, 3 in the design" in text
        assert "judge text" not in text

    def test_the_container_is_outlined_on_both_pictures(self, run):
        """The red outline sits on the container's box in the design picture and in the page picture."""
        run.add(CHROMIUM, screen(findings=[count_finding()])).summary()
        boxes = doc_of(run.build()).find("div", "box")
        assert len(boxes) == 2 and all("left:10.000%" in (box.get("style") or "") for box in boxes)

    def test_the_same_counts_in_two_browsers_are_one_difference(self, run):
        """Folded across browsers: one numbered difference naming both, one heading count."""
        run.add(CHROMIUM, screen(findings=[count_finding()])).add(FIREFOX, screen(findings=[count_finding()])).summary()
        assert "1 difference in Chromium and Firefox" in doc_of(run.build()).words()

    def test_other_browsers_are_told_in_counting_words_not_tolerance_words(self, run):
        """A count has no tolerance: a browser that counts alike "has the same number", never "is within the limit"."""
        run.add(CHROMIUM, screen(findings=[count_finding(design=3)])).add(
            WEBKIT, screen(findings=[count_finding(design=4)])
        )
        run.add(FIREFOX, screen(verdict="match")).summary()
        text = doc_of(run.build()).words()
        assert "Same number of items in Firefox." in text
        assert "allowed difference" not in text and "different size" not in text
        # Difference 1 is Chromium's (3 against 2), difference 2 is WebKit's (4 against 2); each names the other.
        assert "WebKit shows another number of items (see 2)" in text
        assert "Chromium shows another number of items (see 1)" in text

    def test_a_layout_gap_next_to_a_count_keeps_the_tolerance_words(self, run):
        """The count wording is only for a count: a layout difference keeps "within the allowed difference"."""
        run.add(CHROMIUM, screen(findings=[count_finding(), layout()])).add(FIREFOX, screen(verdict="match")).summary()
        text = doc_of(run.build()).words()
        assert "Within the allowed difference in Firefox." in text and "Same number of items in Firefox." in text

    def test_a_counted_container_that_matches_lists_the_item_count_as_checked(self, run):
        """A match says the count was checked, and never lists it as "not checked" on a region without one."""
        regions = [
            {"name": "topbar", "label": "Top bar", "checked": ["width", "item count"]},
            {"name": "card", "label": "Usage card", "checked": ["width"]},
        ]
        run.add(CHROMIUM, screen(verdict="match", regions=regions)).summary()
        text = doc_of(run.build()).words()
        assert "Top bar: checked: width and item count; not checked: left edge, top edge, height and colour" in text
        assert "Usage card: checked: width; not checked: left edge, top edge, height and colour" in text
        assert "not checked: item count" not in text

    @pytest.mark.parametrize("bad", [True, 2.5, "3", -1, 1001, None])
    def test_a_hostile_count_is_that_screens_fault_and_other_screens_still_show(self, run, bad):
        """A malformed count is a fault in that screen only, shown as an error block."""
        finding = count_finding(design=bad)
        run.add(CHROMIUM, screen(findings=[finding]), screen("usage", verdict="match", title="Usage")).summary()
        result = run.build()
        assert result.faults
        text = doc_of(result).words()
        assert "Could not be compared" in text and "No differences in the measured part in Chromium" in text

    def test_a_count_difference_adds_no_markup_kind(self, run):
        """The page keeps inside its tag and attribute allow-lists."""
        run.add(CHROMIUM, screen(findings=[count_finding()])).summary()
        doc = doc_of(run.build())
        assert {t for t, _ in doc.tags} <= rb.ALLOWED_TAGS
        assert {a for _, attrs in doc.tags for a in attrs} <= rb.ALLOWED_ATTRIBUTES


def texts_record(**over: Any) -> dict[str, Any]:
    """Build a texts record as the judge writes it (KAN-284).

    Args:
        **over: Fields to override on the record.

    Returns:
        The record.
    """
    body: dict[str, Any] = {
        "design": [{"text": "connect", "region": "topbar"}, {"text": "usage", "region": None}],
        "app": [{"text": "overview", "region": None}],
        "design_hidden": 0,
        "app_hidden": 0,
        "design_truncated": 0,
        "app_truncated": 0,
    }
    body.update(over)
    return body


def missing(region="topbar", label="Top bar", side="app") -> dict[str, Any]:
    """Build a raw missing finding as the judge writes it.

    Args:
        region: The region id.
        label: The region's display label.
        side: ``design``, ``app`` or ``both``.

    Returns:
        The finding.
    """
    return {"kind": "missing", "region": region, "label": label, "side": side, "text": "judge text"}


class TestTexts:
    """The one-sided texts in the report (KAN-284): listed per screen, never a verdict of their own."""

    def test_the_texts_are_listed_per_screen_with_their_region_labels(self, run):
        """Shown texts are grouped per side, prefixed with their region's label when they have one."""
        run.add(CHROMIUM, screen(texts=texts_record())).summary()
        text = doc_of(run.build()).words()
        assert "Texts on one side only" in text
        assert 'Only in the design: Top bar: "connect" and "usage"' in text
        assert 'Only on the page: "overview"' in text

    def test_a_text_difference_alone_never_flips_the_verdict(self, run):
        """A screen whose only record is texts still reads as a match: advisory, like the blocks."""
        run.add(CHROMIUM, screen(verdict="match", texts=texts_record())).summary()
        doc = doc_of(run.build())
        headings = [data for tags, data in doc.text if tags[-2:] == ("h2", "span")]
        assert headings == ["No differences in the measured part in Chromium"]
        assert '"connect"' in doc.words()

    def test_a_screen_without_a_texts_record_renders_exactly_as_before(self, run):
        """No record, no section: an older producer changes nothing."""
        assert "Texts on one side" not in doc_of(basic(run).build()).words()

    def test_a_record_with_nothing_to_say_renders_nothing(self, run):
        """An all-zero record is not rendered, on either side of the deal."""
        empty = texts_record(design=[], app=[])
        run.add(CHROMIUM, screen(texts=empty)).summary()
        assert "Texts on one side" not in doc_of(run.build()).words()

    def test_hostile_strings_are_withheld_and_counted_never_printed(self, run):
        """A shown entry the display gate refuses joins the hidden count, unprinted."""
        record = texts_record(design_hidden=1, design=[{"text": "<script>alert(1)</script>", "region": None}], app=[])
        run.add(CHROMIUM, screen(texts=record)).summary()
        text = doc_of(run.build()).words()
        assert "alert" not in text and "script" not in text
        assert "2 texts that are not shown" in text

    def test_the_hidden_count_is_stated_once_as_an_addition(self, run):
        """With shown texts, the hidden count reads as "and N more", with a period in the report."""
        run.add(CHROMIUM, screen(texts=texts_record(design_hidden=2))).summary()
        assert "and 2 more texts that are not shown." in doc_of(run.build()).words()

    def test_both_notes_read_as_one_whole_sentence(self, run):
        """The hidden count and the truncation note together keep every word whole (a cut-off "show" was a bug)."""
        record = texts_record(design_hidden=2, app_truncated=1)
        run.add(CHROMIUM, screen(texts=record)).summary()
        text = doc_of(run.build()).words()
        assert "and 2 more texts that are not shown (1 more on the page were not collected)." in text

    def test_truncation_is_named_per_side(self, run):
        """Dropped collections are visible where the list is, as the blocks line names its own."""
        record = texts_record(design_truncated=3, app_truncated=1, design=[], app=[])
        run.add(CHROMIUM, screen(texts=record)).summary()
        text = doc_of(run.build()).words()
        assert "(1 more on the page and 3 more in the design were not collected)." in text

    def test_the_record_is_the_first_compared_browsers(self, run):
        """Other browsers' texts are not rendered; the first compared browser stands for the screen."""
        run.add(CHROMIUM, screen(texts=texts_record())).add(
            FIREFOX, screen(texts=texts_record(design=[{"text": "elsewhere", "region": None}]))
        ).summary()
        text = doc_of(run.build()).words()
        assert '"connect"' in text and '"elsewhere"' not in text

    def test_the_texts_markup_stays_inside_the_allow_lists(self, run):
        """The page keeps inside its tag and attribute allow-lists."""
        run.add(CHROMIUM, screen(texts=texts_record(design_hidden=1, design_truncated=2))).summary()
        doc = doc_of(run.build())
        assert {t for t, _ in doc.tags} <= rb.ALLOWED_TAGS
        assert {a for _, attrs in doc.tags for a in attrs} <= rb.ALLOWED_ATTRIBUTES

    def test_a_malformed_texts_record_is_that_screens_fault(self, run):
        """A malformed record is that screen's error block, the rest still shows."""
        record = texts_record(app="nope")
        run.add(CHROMIUM, screen(texts=record), screen("usage", verdict="match", title="Usage")).summary()
        result = run.build()
        assert result.faults
        text = doc_of(result).words()
        assert "Could not be compared" in text
        assert "No differences in the measured part in Chromium" in text


def navigation_record(*entries: dict[str, Any], **over: Any) -> dict[str, Any]:
    """Build a navigation record as the judge writes it (KAN-279).

    Args:
        *entries: The entries; one difference and one match when none are given.
        **over: Fields to override on the record.

    Returns:
        The record.
    """
    if not entries:
        entries = (
            {
                "label": "tokens",
                "result": "differs",
                "design": {"to": "screen", "name": "Tokens", "route": "/console/tokens"},
                "page": {"to": "route", "name": None, "route": "/console/usage"},
            },
            {
                "label": "usage & quota",
                "result": "same",
                "design": {"to": "screen", "name": "Usage and quota", "route": "/console/usage"},
                "page": {"to": "route", "name": "Usage and quota", "route": "/console/usage"},
            },
        )
    body: dict[str, Any] = {"items": list(entries), "more": 0, "design_truncated": 0, "app_truncated": 0}
    body.update(over)
    return body


class TestNavigation:
    """Where clicks lead in the report (KAN-279): listed per screen, never a verdict of their own."""

    def test_the_differences_are_sentences_and_the_matches_one_line(self, run):
        """Each difference is one plain sentence; the matching labels share one line."""
        run.add(CHROMIUM, screen(navigation=navigation_record())).summary()
        text = doc_of(run.build()).words()
        assert "Where clicks lead" in text
        assert '"tokens": in the design it opens Tokens; on the page it goes to /console/usage.' in text
        assert "Same destination in both: usage & quota." in text

    def test_the_label_is_escaped_in_the_markup(self, run):
        """The ampersand of a label is escaped, never raw."""
        run.add(CHROMIUM, screen(navigation=navigation_record())).summary()
        html = run.build().html
        assert html is not None and "usage &amp; quota" in html and "usage & quota" not in html

    def test_a_navigation_difference_alone_never_flips_the_verdict(self, run):
        """A screen whose only record is navigation still reads as a match: advisory, like the texts."""
        run.add(CHROMIUM, screen(verdict="match", navigation=navigation_record())).summary()
        doc = doc_of(run.build())
        headings = [data for tags, data in doc.text if tags[-2:] == ("h2", "span")]
        assert headings == ["No differences in the measured part in Chromium"]

    def test_a_screen_without_a_record_renders_exactly_as_before(self, run):
        """No record, no section: an older producer changes nothing."""
        assert "Where clicks lead" not in doc_of(basic(run).build()).words()

    def test_a_record_with_nothing_to_say_renders_nothing(self, run):
        """No entries and no counts is not rendered."""
        run.add(CHROMIUM, screen(navigation=navigation_record(items=[]))).summary()
        assert "Where clicks lead" not in doc_of(run.build()).words()

    def test_hostile_labels_are_withheld_and_counted_never_printed(self, run):
        """A label the gate refuses joins the hidden count, unprinted."""
        record = navigation_record(
            {"label": "<script>alert(1)</script>", "result": "only_page", "design": None,
             "page": {"to": "external", "name": "evil.example", "route": None}},
        )
        run.add(CHROMIUM, screen(navigation=record)).summary()
        text = doc_of(run.build()).words()
        assert "alert" not in text and "script" not in text and "evil.example" not in text
        assert "1 click that is not shown" in text

    def test_the_cap_and_the_hidden_count_are_stated_once_as_an_addition(self, run):
        """With shown entries, the judge's cap reads as "and N more", with a period."""
        run.add(CHROMIUM, screen(navigation=navigation_record(more=2))).summary()
        assert "and 2 more clicks that are not shown." in doc_of(run.build()).words()

    def test_both_notes_read_as_one_whole_sentence(self, run):
        """The hidden count and the truncation note together keep every word whole (a cut-off "show" was a bug)."""
        record = navigation_record(more=3, app_truncated=2)
        run.add(CHROMIUM, screen(navigation=record)).summary()
        text = doc_of(run.build()).words()
        assert "and 3 more clicks that are not shown (2 more on the page were not collected)." in text

    def test_truncation_is_named_per_side(self, run):
        """What the collection cap dropped is visible where the list is."""
        record = navigation_record(items=[], design_truncated=3, app_truncated=1)
        run.add(CHROMIUM, screen(navigation=record)).summary()
        assert "(1 more on the page and 3 more in the design were not collected)." in doc_of(run.build()).words()

    def test_the_record_is_the_first_compared_browsers(self, run):
        """Other browsers' records are not rendered; the first compared browser stands for the screen."""
        other = navigation_record(
            {"label": "elsewhere", "result": "only_design",
             "design": {"to": "unmapped", "name": None, "route": None}, "page": None},
        )
        run.add(CHROMIUM, screen(navigation=navigation_record())).add(FIREFOX, screen(navigation=other)).summary()
        text = doc_of(run.build()).words()
        assert '"tokens"' in text and "elsewhere" not in text

    def test_the_markup_stays_inside_the_allow_lists(self, run):
        """The page keeps inside its tag and attribute allow-lists."""
        run.add(CHROMIUM, screen(navigation=navigation_record(more=1, design_truncated=2))).summary()
        doc = doc_of(run.build())
        assert {t for t, _ in doc.tags} <= rb.ALLOWED_TAGS
        assert {a for _, attrs in doc.tags for a in attrs} <= rb.ALLOWED_ATTRIBUTES

    def test_a_malformed_record_is_that_screens_fault(self, run):
        """A malformed record is that screen's error block, the rest still shows."""
        bad = screen(navigation=navigation_record(items="nope"))
        run.add(CHROMIUM, bad, screen("usage", verdict="match", title="Usage")).summary()
        result = run.build()
        assert result.faults
        text = doc_of(result).words()
        assert "Could not be compared" in text and "No differences in the measured part in Chromium" in text

    def test_the_list_follows_the_texts_list(self, run):
        """Where clicks lead comes after the texts list."""
        run.add(CHROMIUM, screen(verdict="match", texts=texts_record(), navigation=navigation_record())).summary()
        text = doc_of(run.build()).words()
        assert text.index("Texts on one side only") < text.index("Where clicks lead")


class TestOtherBrowsersCompared:
    """The "other browsers" sentences name only browsers that compared the region (KAN-284)."""

    def test_a_browser_where_the_region_is_missing_is_never_called_within_the_limit(self, run):
        """A missing region means nothing was compared there: it is named for its own difference only."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(findings=[missing("topbar")])).summary()
        text = doc_of(run.build()).words()
        assert "Within the allowed difference in Firefox." not in text
        assert "Top bar is 10 px shorter than in the design" in text
        assert "Top bar is missing from the page" in text

    def test_the_count_wording_respects_it_too(self, run):
        """A browser that counted nothing is never said to hold "the same number of items"."""
        run.add(CHROMIUM, screen(findings=[count_finding()])).add(FIREFOX, screen(findings=[missing("topbar")]))
        run.summary()
        assert "Same number of items in Firefox." not in doc_of(run.build()).words()

    def test_a_missing_anchor_stops_the_within_claim_for_the_relative_position(self, run):
        """With the anchor missing on a side, the position was skipped there and no browser may vouch for it."""
        position = layout(region="card", label="Usage card", axis="y", delta=-5.0, relative_to="table")
        run.add(CHROMIUM, screen(findings=[position])).add(
            FIREFOX, screen(findings=[missing("table", label="Repositories table", side="design")])
        ).summary()
        text = doc_of(run.build()).words()
        assert "Within the allowed difference in Firefox." not in text
        assert "measured inside Repositories table" in text

    def test_a_browser_missing_another_region_is_still_named_for_this_one(self, run):
        """A missing region elsewhere does not stop the browser being within the limit here."""
        run.add(CHROMIUM, screen()).add(FIREFOX, screen(findings=[missing("card", label="Usage card")])).summary()
        assert "Within the allowed difference in Firefox." in doc_of(run.build()).words()
