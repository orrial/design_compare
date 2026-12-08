"""L1/L2 suite: the engine's report and comment builders (DC-16, R-D3, R-D4).

``engine/report.py`` turns the run's records into the two things a
person reads: ``design-report.html`` (the predecessor's report shape,
fed by schema-2 records through ``engine/plain.py``) and
``comment.md`` (the same plain layer, capped under GitHub's body
limit, opening with the machine marker the receiver updates in
place). This suite starts with the L2 contracts that keep the engine
and the receiver agreeing byte for byte, then pins the report's
behaviour: the R-D1 wording, the trust model (escaping, CSP, caps,
picture vetting), the staleness quoting and attachment, and the
budget. Traces to
``.requirements/20261130T211834Z_m4b_report_comment/REQUIREMENTS.md``
(F2, F4, F7) and the design doc section "M4b".
"""

from __future__ import annotations

import html
import importlib.util
import json
import re
import struct
import sys
import zlib
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"
_RECEIVER = _ROOT / "app" / "receiver"

_INSTALLATION = "12"
_REPOSITORY = "orrial/project"
_PULL_REQUEST = "7"


def _load(name: str, path: Path) -> ModuleType:
    """Load a module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The file to load.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(_ENGINE))
try:
    REPORT = _load("engine_report_l1", _ENGINE / "report.py")
finally:
    sys.path.remove(str(_ENGINE))
CONTRACT = _load("receiver_contract_under_test", _RECEIVER / "contract.py")

CHROMIUM = "chromium"
#: What GitHub turns into a link with no Markdown around it (checked with its renderer, 2026-12-03).
AUTOLINK_TRIGGERS = re.compile(r"://|www\.|#\d|gh-\d|cve-\d|ghsa-|@\w", re.IGNORECASE)
#: A map screen's state is a list of steps, never a word.
EMPTY = [{"select": "Empty"}]
BUSY = [{"click": "Menu"}, {"select": "Busy"}]
REGIONS = [
    {"name": "topbar", "label": "Top bar", "checked": ["left edge", "top edge", "width", "height", "colour"]},
    {"name": "card", "label": "Usage card", "checked": ["left edge", "top edge", "width", "height", "colour"]},
]
BOXES = {
    "topbar": {"x": 128, "y": 0, "w": 256, "h": 64},
    "card": {"x": 640, "y": 100, "w": 320, "h": 150},
}
PAGE_BOX = {"w": 1280, "h": 720}


def png(width: int = 1280, height: int = 720, *, noise: int = 0) -> bytes:
    """Build a PNG with a valid header and a tiny, not necessarily decodable, body.

    Args:
        width: The header width.
        height: The header height.
        noise: Extra bytes of incompressible payload for the body, so the file
            is heavy for the size budget without ever being decoded.

    Returns:
        The PNG bytes.
    """

    def chunk(kind: bytes, data: bytes) -> bytes:
        """One PNG chunk: length, type, data, CRC."""
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    body = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(min(height, 4)))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(body) + bytes(range(noise % 256)) * (noise // 256))
        + chunk(b"IEND", b"")
    )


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


def blocks_record(unlisted_app=0, unlisted_design=0, design_coverage=38.6, app_coverage=41.2) -> dict[str, Any]:
    """Build a blocks record with the coverage facts, as the judge writes it.

    Args:
        unlisted_app: How many unlisted boxes the page side carries.
        unlisted_design: How many unlisted boxes the design side carries.
        design_coverage: The design side's covered share.
        app_coverage: The page side's covered share.

    Returns:
        The record.
    """

    def side(count: int, coverage: float) -> dict[str, Any]:
        """One side's blocks facts."""
        return {
            "coverage": coverage,
            "unlisted": [{"x": 200, "y": 100, "w": 60, "h": 60} for _ in range(count)],
            "blocks": 12,
            "page_height": 720,
        }

    return {"design": side(unlisted_design, design_coverage), "app": side(unlisted_app, app_coverage)}


def screen(title="Overview", state=None, verdict="differs", findings=None, blocks=None, **extra) -> dict[str, Any]:
    """Build one screen result as the judge writes it (schema 2).

    Args:
        title: The screen's title.
        state: The screen's state, when it has one.
        verdict: ``match``, ``differs``, ``not_compared`` or ``error``.
        findings: The raw findings; one top-bar gap when the verdict is ``differs`` and none are given.
        blocks: The blocks record, added when given.
        **extra: Fields to add or override, for example ``reason``.

    Returns:
        The screen result.
    """
    if findings is None:
        findings = [layout()] if verdict == "differs" else []
    body = {"title": title, "verdict": verdict, "findings": findings, "regions": REGIONS, **extra}
    if state is not None:
        body["state"] = state
    if blocks is not None:
        body["blocks"] = blocks
    return body


class Run:
    """A fixture folder pair (reports and measurements) written the way the judge and the stage do."""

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
        self.screens: dict[str, list[dict[str, Any]]] = {}
        self.convergence: list[dict[str, Any]] = []
        self.staleness: list[dict[str, Any]] = []

    def add(
        self,
        project: str,
        *screens: dict[str, Any],
        design_png: bytes | None = None,
        app_png: bytes | None = None,
        boxes: dict[str, dict[str, Any] | None] | None = None,
    ) -> "Run":
        """Hold one browser's screen results and write its measurement file.

        Args:
            project: The browser project name.
            *screens: Its screen results.
            design_png: The design picture's bytes (a 1280 by 720 PNG when omitted).
            app_png: The page picture's bytes (a 1280 by 720 PNG when omitted).
            boxes: Region boxes on the design side (the usual ones when omitted).

        Returns:
            This run, for chaining.
        """
        self.projects.append(project)
        self.screens[project] = list(screens)
        measured = []
        for item in screens:
            if item["verdict"] not in ("match", "differs"):
                continue
            # The fixture names files the way the stage's own slugging does:
            # a title's punctuation never reaches a file name here.
            safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", item["title"])[:40]
            names = {"design": f"{project}-{safe}-design.png", "app": f"{project}-{safe}-app.png"}
            (self.measure / names["design"]).write_bytes(design_png if design_png is not None else png())
            (self.measure / names["app"]).write_bytes(app_png if app_png is not None else png())
            side = boxes if boxes is not None else BOXES
            measured.append(
                {
                    **{"title": item["title"], **({"state": item["state"]} if "state" in item else {})},
                    "status": "measured",
                    "design": {
                        "regions": {k: {"box": v, "bg": None, "border": None} for k, v in side.items()},
                        "page_box": dict(PAGE_BOX),
                    },
                    "app": {
                        "regions": {k: {"box": v, "bg": None, "border": None} for k, v in side.items()},
                        "page_box": dict(PAGE_BOX),
                    },
                    "images": names,
                }
            )
        (self.measure / f"{project}.measure.json").write_text(
            json.dumps({"schema": 2, "project": project, "screens": measured}), encoding="utf-8"
        )
        return self

    def fidelity(self, **extra: Any) -> "Run":
        """Write ``fidelity.json`` for the projects added so far.

        Args:
            **extra: Fields to override, for example ``convergence`` or ``staleness``.

        Returns:
            This run.
        """
        body: dict[str, Any] = {
            "schema_version": 3,
            "as_of": "2026-11-29",
            "measure_dir_found": True,
            "projects": sorted(self.projects),
            "projects_missing": [],
            "status_counts": {},
            "convergence": list(self.convergence),
            "staleness": list(self.staleness),
            "compared": 0,
            "not_compared": 0,
            "errors": 0,
            "findings": 0,
            "coverage": None,
            "screens": dict(self.screens),
        }
        body.update(extra)
        (self.report / "fidelity.json").write_text(json.dumps(body), encoding="utf-8")
        return self


def build(run: Run, **kwargs: Any) -> tuple[str, tuple[str, ...]]:
    """Build a fixture run's page.

    Args:
        run: The fixture run.
        **kwargs: Passed to :func:`engine.report.build_outputs`.

    Returns:
        The page and the faults.
    """
    result = REPORT.build_outputs(run.report, run.measure, **kwargs)
    assert result.html is not None, result.faults
    return result.html, result.faults


def statuses(page: str) -> list[str]:
    """Read each screen's status word off the page's headings.

    Args:
        page: The report.

    Returns:
        The words, in page order.
    """
    return re.findall(r"<h2>.*? <span class=\"verdict[^\"]*\">(.*?)</span>", page)


class TestMarkerContract:
    """The engine's machine marker is the receiver's, byte for byte (F4)."""

    def test_marker_matches_the_receiver_for_the_same_triple(self) -> None:
        """Both modules spell the marker identically for one triple."""
        engine = REPORT.marker(_INSTALLATION, _REPOSITORY, _PULL_REQUEST)
        receiver = CONTRACT.marker(_INSTALLATION, _REPOSITORY, _PULL_REQUEST)
        assert engine == receiver

    def test_marker_is_one_line_with_single_spaces_and_no_trailing_text(self) -> None:
        """The rendered marker is the pinned one-line format, nothing more."""
        assert REPORT.marker(_INSTALLATION, _REPOSITORY, _PULL_REQUEST) == (
            f"<!-- design-compare verdict: installation={_INSTALLATION}"
            f" repository={_REPOSITORY}"
            f" pull_request={_PULL_REQUEST} -->"
        )


class TestBodyLimitContract:
    """The engine's comment cap is the receiver's, byte for byte (F3)."""

    def test_body_limit_equals_the_receiver_comment_body_limit(self) -> None:
        """Both modules hold GitHub's 65,536-character comment limit."""
        assert REPORT.COMMENT_BODY_LIMIT == CONTRACT.COMMENT_BODY_LIMIT
        assert REPORT.COMMENT_BODY_LIMIT == 65536


class TestCleanWording:
    """The R-D3 wording: a clean screen never reads as the whole design matching (AC-2)."""

    def test_a_match_screen_reads_the_rd1_word_and_the_measured_sentence(self, tmp_path: Path) -> None:
        """A recorded match screen shows the status word, the coverage sentence and no match wording."""
        run = Run(tmp_path).add(
            CHROMIUM, screen(title="Overview", verdict="match", blocks=blocks_record())
        ).fidelity(
            convergence=[{"title": "Overview", "status": "no differences in the measured part"}]
        )
        page, faults = build(run)
        assert faults == ()
        assert "no differences in the measured part" in page
        assert "Measured:" in page
        assert "Matches the design" not in page
        assert "matches the design" not in page
        assert "Regions with no findings" in page

    def test_a_differs_screen_shows_the_three_views_and_numbered_outlines(self, tmp_path: Path) -> None:
        """A differing screen carries side/overlay/difference modes and one numbered outline for the region."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs")).fidelity(
            convergence=[{"title": "Overview", "status": "differs"}]
        )
        page, faults = build(run)
        assert faults == ()
        assert statuses(page) == ["differs"]
        assert 'data-mode="overlay"' in page and 'data-mode="difference"' in page
        assert 'class="box"' in page and "<span>1</span>" in page
        assert "Top bar is 10 px shorter than in the design" in page

    def test_a_screen_no_browser_compared_lists_no_matches(self, tmp_path: Path) -> None:
        """An unmeasured screen says so and never implies a clean comparison."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="error", reason="the map broke")).fidelity(
            convergence=[{"title": "Overview", "status": "not measured"}]
        )
        page, _ = build(run)
        assert "not measured" in page
        assert "the map broke" in page
        assert "Regions with no findings" not in page

    def test_the_three_status_words_are_the_only_ones(self, tmp_path: Path) -> None:
        """The three recorded statuses are worded as recorded, and no fourth string appears."""
        run = Run(tmp_path)
        run.add(CHROMIUM, screen(title="Overview", verdict="differs"))
        run.add("firefox", screen(title="Overview", verdict="match"))
        run.fidelity(
            convergence=[
                {"title": "Overview", "status": "differs"},
            ]
        )
        page, _ = build(run)
        assert statuses(page) == ["differs"]


class TestTrust:
    """The trust model: escape everything, sanitize nothing after the fact (AC-8, AC-11)."""

    def test_titles_and_page_titles_are_escaped(self, tmp_path: Path) -> None:
        """A hostile screen title and a hostile changed-page title render escaped."""
        hostile = "@cards <script>alert(1)</script>"
        record = {
            "canvas": "canvas-a",
            "refresh_manifest_path": "refresh-manifests/canvas-a.json",
            "refresh_manifest": "recorded",
            "export_date": "2026-11-25",
            "age_days": 4,
            "design_refreshed": True,
            "changed": [hostile],
            "added": [],
            "removed": [],
            "line": f"canvas-a: design refreshed — review the findings; changed pages: {hostile}",
        }
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity(staleness=[record])
        page, faults = build(run)
        assert faults == ()
        assert "<script>alert(1)</script>" not in page
        assert "&lt;script&gt;" in page
        assert "@cards" in page  # the @ mention survives as text, escaped for HTML
        # The canvas staleness lines are quoted verbatim from the records (F7),
        # and escaped like every other untrusted string when rendered.
        assert "changed pages: @cards &lt;script&gt;alert(1)&lt;/script&gt;" in page

    def test_screen_titles_and_their_notes_are_escaped_in_the_page(self, tmp_path: Path) -> None:
        """A title or a canvas name never becomes markup in a heading or a note."""
        title = 'Tom & "Jerry" &lt;b'
        record = {
            "canvas": "<i>canvas</i>",
            "refresh_manifest": "recorded",
            "changed": [title],
            "added": [],
            "removed": [],
            "line": "canvas: refreshed",
        }
        run = Run(tmp_path).add(CHROMIUM, screen(title=title, verdict="match")).fidelity(staleness=[record])
        page, faults = build(run)
        assert faults == ()
        escaped = "Tom &amp; &quot;Jerry&quot; &amp;lt;b"
        assert f"<h2>{escaped} <span" in page
        assert f"changed pages: {escaped}</p>" in page
        assert "<i>canvas</i>" not in page

    def test_the_page_is_project_agnostic(self, tmp_path: Path) -> None:
        """No predecessor's project-specific prose returns (AC-11)."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        page, _ = build(run)
        assert "Claude" not in page
        assert "the console" not in page

    def test_the_csp_is_the_first_head_element_and_the_script_is_hashed(self, tmp_path: Path) -> None:
        """The policy rides first in <head>, naming the one inline script's hash (AC-2 carried)."""
        import hashlib
        import base64

        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        page, _ = build(run)
        head = page.split("<head>", 1)[1]
        assert head.startswith('<meta http-equiv="Content-Security-Policy"')
        digest = base64.b64encode(hashlib.sha256(REPORT._SCRIPT.encode("utf-8")).digest()).decode("ascii")
        # The policy sits in a quoted attribute, so its own quotes are escaped.
        assert f"script-src &#x27;sha256-{digest}&#x27;" in page
        # Every tag and attribute is on the allowlists.
        from html.parser import HTMLParser

        seen: set[str] = set()

        class Audit(HTMLParser):
            """Collect the tags and attributes the page uses."""

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                """Record one tag and its attributes."""
                seen.add(tag)
                for name, _ in attrs:
                    seen.add(f"@{name}")

        Audit().feed(page)
        allowed = {f"@{a}" for a in REPORT.ALLOWED_ATTRIBUTES} | set(REPORT.ALLOWED_TAGS)
        assert seen - allowed == set()


class TestVetting:
    """The pictures and the data: bad pictures are notes, bad data is a fault (AC-3)."""

    def test_a_bad_picture_is_left_out_with_a_note_and_no_fault(self, tmp_path: Path) -> None:
        """A picture that is not a PNG, or whose geometry contradicts the page box, is only a note."""
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(title="Overview", verdict="differs"),
            design_png=b"not a png",
            app_png=png(width=640, height=360),  # the record says 1280 by 720
        ).fidelity(convergence=[{"title": "Overview", "status": "differs"}])
        page, faults = build(run)
        assert faults == ()
        assert "Picture left out for Chromium (design): not a PNG" in page
        assert "does not match the measured page box" in page

    def test_bad_data_is_a_fault(self, tmp_path: Path) -> None:
        """A browser whose results are not a list is a fault; the run takes the failure."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        body = json.loads((run.report / "fidelity.json").read_text(encoding="utf-8"))
        body["screens"]["chromium"] = "not a list"
        (run.report / "fidelity.json").write_text(json.dumps(body), encoding="utf-8")
        page, faults = build(run)
        assert faults
        assert "Could not read the Chromium result" in page

    def test_an_unknown_contract_version_is_refused_not_read(self, tmp_path: Path) -> None:
        """A version this reader does not know is a fault, and none of its screens are shown."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs")).fidelity(schema_version=4)
        page, faults = build(run)
        assert any("schema_version" in fault for fault in faults)
        assert "schema_version" in page
        assert "Top bar is 10 px shorter than in the design" not in page

    def test_a_file_that_is_not_json_is_a_fault(self, tmp_path: Path) -> None:
        """A truncated contract file is named, never rendered as a clean run."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        (run.report / "fidelity.json").write_text("not json {", encoding="utf-8")
        page, faults = build(run)
        assert any("fidelity.json" in fault for fault in faults)
        assert "fidelity.json" in page

    def test_a_non_finite_box_is_a_fault(self, tmp_path: Path) -> None:
        """A measured box that is not finite is that screen's fault, never a silent outline."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs")).fidelity()
        body = json.loads((run.measure / "chromium.measure.json").read_text(encoding="utf-8"))
        body["screens"][0]["design"]["regions"]["topbar"]["box"] = {"x": float("inf"), "y": 0, "w": 10, "h": 10}
        (run.measure / "chromium.measure.json").write_text(json.dumps(body), encoding="utf-8")
        _, faults = build(run)
        assert any("out of range" in fault or "not a number" in fault for fault in faults)


class TestStalenessAndStatus:
    """The M4a records worded and quoted (F7, AC-8)."""

    def test_the_changed_page_attaches_to_its_screen(self, tmp_path: Path) -> None:
        """A screen whose page changed reads the refreshed wording with the page named."""
        record = {
            "canvas": "canvas-a",
            "refresh_manifest_path": "refresh-manifests/canvas-a.json",
            "refresh_manifest": "recorded",
            "export_date": "2026-11-20",
            "age_days": 9,
            "design_refreshed": True,
            "changed": ["Overview"],
            "added": ["Gamma screen"],
            "removed": [],
            "line": "canvas-a: design refreshed — review the findings; changed pages: Overview",
        }
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity(staleness=[record])
        page, _ = build(run)
        section = page.split("<section", 1)[1]
        assert "canvas-a: design refreshed — review the findings; changed pages: Overview</p>" in section
        assert "added pages: Gamma screen" not in section  # no screen carries that title
        assert "  - canvas-a: design refreshed — review the findings; changed pages: Overview\n" in comment_of(run)

    def test_a_recorded_status_wins_over_the_local_fold(self, tmp_path: Path) -> None:
        """The file's convergence entry words the map screen; the readers never re-fold it."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", state=EMPTY, verdict="differs")).fidelity(
            convergence=[{"title": "Overview", "state": EMPTY, "status": "not measured"}]
        )
        page, _ = build(run)
        assert statuses(page) == ["not measured"]

    def test_an_empty_run_says_nothing_was_measured(self, tmp_path: Path) -> None:
        """A run with no projects renders the notice, not an empty shell."""
        run = Run(tmp_path).fidelity()
        page, faults = build(run)
        assert faults == ()
        assert "Nothing was measured" in page

    def test_no_contract_file_is_no_input(self, tmp_path: Path) -> None:
        """Without the judge's file there is no page at all (the run must fail upstream)."""
        run = Run(tmp_path)
        result = REPORT.build_outputs(run.report, run.measure)
        assert result.html is None


class TestBudget:
    """The size budget: pictures join while they fit, the rest are named (AC-3)."""

    def test_pictures_over_the_cap_are_dropped_with_a_note(self, tmp_path: Path) -> None:
        """A tiny cap drops every picture pair, names them, and keeps the lists complete."""
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(title="Overview", verdict="differs"),
            design_png=png(noise=400_000),
            app_png=png(noise=400_000),
        ).fidelity(convergence=[{"title": "Overview", "status": "differs"}])
        page, faults = build(run, max_bytes=30_000)
        assert faults == ()
        assert "data:image/png" not in page
        assert "Pictures for Chromium left out to keep the report small." in page
        assert "Top bar is 10 px shorter than in the design" in page  # the list stays complete

    def test_an_undroppable_page_is_a_fault(self, tmp_path: Path) -> None:
        """A cap the base page alone cannot meet is named as the fault it is."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        _, faults = build(run, max_bytes=500)
        assert any("size cap" in fault for fault in faults)


def comment_of(run: Run, **kwargs: Any) -> str:
    """Build a fixture run's comment.

    Args:
        run: The fixture run.
        **kwargs: Passed to :func:`engine.report.build_outputs`.

    Returns:
        The comment body.
    """
    result = REPORT.build_outputs(run.report, run.measure, **kwargs)
    assert result.html is not None, result.faults
    return result.comment


class TestComment:
    """The comment: marker, shared sentences, cap, fold, closing sentence (F3, F4, R-D4)."""

    def test_the_marker_opens_the_comment_only_when_the_triple_is_complete(self, tmp_path: Path) -> None:
        """All three values, non-empty: the marker is the first line; any one missing or empty: no marker."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        full = comment_of(
            run, installation_id="12", repository="o/r", pull_request_number="7", run_url="https://run.url"
        )
        assert full.startswith(f"{REPORT.marker('12', 'o/r', '7')}\n")
        for partial in (
            {"repository": "o/r", "pull_request_number": "7"},
            {"installation_id": "", "repository": "o/r", "pull_request_number": "7"},
            {"installation_id": "12"},
        ):
            body = comment_of(run, **partial)
            assert "design-compare verdict" not in body
            assert "installation=" not in body

    def test_the_comment_and_the_report_share_their_sentences_byte_for_byte(self, tmp_path: Path) -> None:
        """The difference, coverage and staleness sentences are the same strings in both outputs."""
        record = {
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
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(
                title="Overview",
                verdict="differs",
                blocks=blocks_record(unlisted_app=2, unlisted_design=1),
                texts={
                    "design": [{"text": "Alpha", "region": "topbar"}],
                    "app": [{"text": "Beta", "region": None}],
                    "design_hidden": 0,
                    "app_hidden": 0,
                    "design_truncated": 0,
                    "app_truncated": 0,
                },
            ),
        ).fidelity(staleness=[record], convergence=[{"title": "Overview", "status": "differs"}])
        page, _ = build(run)
        body = comment_of(run)
        assert "Top bar is 10 px shorter than in the design" in page
        assert "Top bar is 10 px shorter than in the design" in body
        assert record["line"] in body and record["line"] in page
        assert "**Overview** — differs (1 difference in Chromium)" in body
        # The coverage, blocks and texts sentences are the report's own words.
        assert "Measured: the listed regions cover" in body and "Measured: the listed regions cover" in page
        assert "blocks on the page" in body
        assert "2 texts are on one side only" in body

    def test_a_twenty_finding_fixture_stays_under_the_limit_and_folds(self, tmp_path: Path) -> None:
        """Twenty findings: four lines shown, the rest counted, the body well under GitHub's limit."""
        findings = [layout(region="topbar", axis=axis, delta=-amount) for amount, axis in
                    [(n, "hwxy"[n % 4]) for n in range(1, 21)]]
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs", findings=findings)).fidelity(
            convergence=[{"title": "Overview", "status": "differs"}]
        )
        body = comment_of(run)
        assert len(body) < REPORT.COMMENT_BODY_LIMIT
        assert "and 16 more in the report" in body

    def test_the_fold_drops_matching_screens_first_and_counts_them(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Sections drop from the ordered end; the remainder is counted before the footer."""
        screens = [screen(title=f"Screen {n}", verdict="differs" if n == 0 else "match") for n in range(10)]
        run = Run(tmp_path).add(CHROMIUM, *screens).fidelity(
            convergence=[{"title": "Screen 0", "status": "differs"}]
        )
        monkeypatch.setattr(REPORT, "COMMENT_BODY_LIMIT", 800)
        body = comment_of(run)
        assert len(body) < REPORT.COMMENT_BODY_LIMIT + 1
        assert "**Screen 0** — differs" in body  # the differing screen survives
        assert "more screens in the report" in body
        assert body.index("more screens in the report") < body.index("in all. This is advisory")  # before the footer

    def test_the_closing_sentence_follows_the_run_url(self, tmp_path: Path) -> None:
        """With a run URL the sentence links the artifacts; without, it names the file only."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity()
        linked = comment_of(run, run_url="https://github.com/o/r/actions/runs/9")
        assert "https://github.com/o/r/actions/runs/9" in linked
        assert "`design-compare-report`" in linked and f"`{REPORT.REPORT_NAME}`" in linked
        local = comment_of(run)
        assert "http" not in local
        assert f"`{REPORT.REPORT_NAME}`" in local

    def test_attached_facts_are_escaped_and_quoted_lines_stay_verbatim(self, tmp_path: Path) -> None:
        """A planted @ in a legal title cannot mention; a hostile page title rides only in the quoted line."""
        mention = "@TeamLead dash"
        hostile = "a <b> @you"  # angle brackets are refused for screen titles, so this title exists only in the staleness record
        record = {
            "canvas": "canvas-a",
            "refresh_manifest_path": "refresh-manifests/canvas-a.json",
            "refresh_manifest": "recorded",
            "export_date": "2026-11-25",
            "age_days": 4,
            "design_refreshed": True,
            "changed": [mention, hostile],
            "added": [],
            "removed": [],
            "line": f"canvas-a: design refreshed — review the findings; changed pages: {mention}, {hostile}",
        }
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(title=mention, verdict="differs"),
            screen(title="Overview", verdict="match"),
        ).fidelity(staleness=[record], convergence=[{"title": mention, "status": "differs"}])
        body = comment_of(run)
        assert f"`{record['line']}`" in body  # byte-equal to the printed line (the L2 pin), inside a code span
        # The composed lines break the planted mention; it renders as @, mentions nobody.
        assert "**@\u200bTeamLead dash**" in body

    def test_an_empty_run_comments_the_notice(self, tmp_path: Path) -> None:
        """A run that measured nothing still comments, saying so."""
        run = Run(tmp_path).fidelity()
        body = comment_of(run)
        assert "Nothing was measured" in body
        assert REPORT.marker("1", "o/r", "2") not in body  # no triple given

    def test_no_contract_file_leaves_no_comment(self, tmp_path: Path) -> None:
        """Without the judge's file there is neither page nor comment."""
        run = Run(tmp_path)
        result = REPORT.build_outputs(run.report, run.measure, installation_id="1")
        assert result.html is None and result.comment == ""


NAVIGATION = {
    "items": [
        {
            "label": "Tokens",
            "result": "differs",
            "design": {"to": "screen", "name": "Tokens", "route": None},
            "page": {"to": "route", "name": None, "route": "/tokens"},
        }
    ],
    "more": 0,
    "design_truncated": 0,
    "app_truncated": 0,
}


def staleness_record(line: str, **extra: Any) -> dict[str, Any]:
    """Build one recorded canvas's staleness record as the judge writes it.

    Args:
        line: The printed line.
        **extra: Fields to override, for example ``changed``.

    Returns:
        The record.
    """
    return {
        "canvas": "canvas-a",
        "refresh_manifest_path": "refresh-manifests/canvas-a.json",
        "refresh_manifest": "recorded",
        "export_date": "2026-11-25",
        "age_days": 4,
        "design_refreshed": True,
        "changed": [],
        "added": [],
        "removed": [],
        "line": line,
        **extra,
    }


class TestCommentSafety:
    """Nothing a pull request can plant may notify a person or add a link (AC-8)."""

    def test_a_planted_mention_in_a_title_cannot_notify(self, tmp_path: Path) -> None:
        """A zero-width space follows every ``@``; a backslash would still mention on GitHub."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="@TeamLead dash", verdict="differs")).fidelity()
        body = comment_of(run)
        assert "**@\u200bTeamLead dash**" in body
        assert re.search(r"@\w", body) is None

    def test_a_title_cannot_plant_a_link(self, tmp_path: Path) -> None:
        """Square brackets are escaped, so a title never becomes a link or an image."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="[log in](https://evil.example)")).fidelity()
        assert "\\[log in\\](https:\u200b//evil.example)" in comment_of(run)

    @pytest.mark.parametrize(
        "title",
        [
            "see http://evil.example/x",
            "see HTTPS://evil.example",
            "files at ftp://evil.example",
            "go to www.evil.example",
            "docs (WWW.evil.example)",
            "fix #12 now",
            "see GH-12",
            "see gh-12",
            "see owner/repo#12",
            "about CVE-2021-44228",
            "about cve-2021-44228",
            "about GHSA-jfh8-c2jp-5v3q",
            "about ghsa-jfh8-c2jp-5v3q",
            "mail someone@evil.example",
        ],
    )
    def test_a_title_cannot_become_a_link_by_itself(self, tmp_path: Path, title: str) -> None:
        """GitHub links these without any Markdown; a zero-width space breaks each and reads the same (DC-32)."""
        run = Run(tmp_path).add(CHROMIUM, screen(title=title, verdict="match")).fidelity()
        line = next(item for item in comment_of(run).splitlines() if item.startswith("- **"))
        assert AUTOLINK_TRIGGERS.search(line) is None, line
        assert f"**{title}**" in line.replace("\u200b", "")

    def test_state_labels_canvas_names_and_page_titles_cannot_link(self, tmp_path: Path) -> None:
        """Every other piece of project text the comment composes passes the same rule (DC-32)."""
        title = "Overview #7"
        record = staleness_record(
            "canvas lines are quoted: www.evil.example", canvas="www.canvas", changed=[title]
        )
        run = (
            Run(tmp_path)
            .add(CHROMIUM, screen(title=title, state=[{"click": "www.evil.example"}], verdict="match"))
            .fidelity(staleness=[record])
        )
        composed = [item for item in comment_of(run).splitlines() if item.startswith(("- **", "  - www"))]
        assert len(composed) == 2, composed
        assert all(AUTOLINK_TRIGGERS.search(item) is None for item in composed), composed
        # The run's quoted line stays byte for byte: its code span already stops every link.
        assert "\n`canvas lines are quoted: www.evil.example`\n" in comment_of(run)

    def test_the_run_link_marker_and_page_are_left_alone(self, tmp_path: Path) -> None:
        """Only the project's text is broken: the trusted link works and the page shows the title as written."""
        title = "see https://evil.example #1"
        run = Run(tmp_path).add(CHROMIUM, screen(title=title, verdict="match")).fidelity()
        url = "https://github.com/o/r/actions/runs/9"
        kwargs = {"installation_id": "12", "repository": "o/r", "pull_request_number": "7", "run_url": url}
        body = comment_of(run, **kwargs)
        assert body.splitlines()[0] == REPORT.marker("12", "o/r", "7")
        assert f" {url} " in body
        page, _ = build(run, **kwargs)
        assert f"<h2>{html.escape(title, quote=True)} <span" in page

    @settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        fragments=st.lists(
            st.sampled_from(
                ["http://", "://", "www.", "Www.", "#", "1", "gh-", "GH-", "cve-", "GHSA-", "a", " ", ".", "/",
                 "@", "[", "]", "(", ")", "`", "\\", "&", ";", "_", "*"]
            ),
            min_size=1,
            max_size=8,
        )
    )
    def test_no_mix_of_link_triggers_survives_or_changes_the_words(
        self, tmp_path_factory: pytest.TempPathFactory, fragments: list[str]
    ) -> None:
        """Any run of trigger fragments leaves no live trigger and reads back as the title."""
        title = "".join(fragments)
        assume(title.strip())
        run = Run(tmp_path_factory.mktemp("t")).add(CHROMIUM, screen(title=title, verdict="match")).fidelity()
        line = next(item for item in comment_of(run).splitlines() if item.startswith("- **"))
        assert AUTOLINK_TRIGGERS.search(line) is None, line
        shown = line.removeprefix("- **").rsplit("** — ", 1)[0].replace("\u200b", "")
        assert html.unescape(re.sub(r"\\([\\`\[\]])", r"\1", shown)) == title

    def test_a_quoted_staleness_line_is_verbatim_inside_a_code_span(self, tmp_path: Path) -> None:
        """The run's line stays byte-equal; the code span stops its mentions and markup."""
        line = "canvas-a: design refreshed; changed pages: @org/team <img src=x>"
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match")).fidelity(staleness=[staleness_record(line)])
        assert f"\n`{line}`\n" in comment_of(run)

    def test_backticks_in_a_quoted_line_cannot_close_its_code_span(self, tmp_path: Path) -> None:
        """The span's fence is longer than any run of backticks inside it."""
        line = "canvas-a: changed pages: a `` b ` @org/team"
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match")).fidelity(staleness=[staleness_record(line)])
        assert f"\n```{line}```\n" in comment_of(run)

    def test_a_line_too_long_to_quote_is_cut_with_a_note(self, tmp_path: Path) -> None:
        """A page list that cannot fit is truncated visibly and the body stays under the limit (AC-4)."""
        line = "canvas-a: changed pages: " + "page, " * 14_000
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match")).fidelity(staleness=[staleness_record(line)])
        body = comment_of(run)
        assert len(body) <= REPORT.COMMENT_BODY_LIMIT
        assert "`canvas-a: changed pages: page, " in body
        assert "cut for length" in body
        assert "**Overview**" in body  # one huge line never pushes every screen out


class TestEveryMapScreen:
    """Both outputs carry one section per map screen, with R-D1's three words (F3, AC-8)."""

    def run_of_three(self, tmp_path: Path) -> Run:
        """Write a run where the middle map screen has no result at all.

        Args:
            tmp_path: The test's folder.

        Returns:
            The run.
        """
        return (
            Run(tmp_path)
            .add(CHROMIUM, screen(title="Alpha", verdict="match"), screen(title="Gamma", verdict="differs"))
            .fidelity(
                convergence=[
                    {"title": "Alpha", "status": "no differences in the measured part"},
                    {"title": "Beta", "state": BUSY, "status": "not measured"},
                    {"title": "Gamma", "status": "differs"},
                ]
            )
        )

    def test_a_screen_without_a_result_is_listed_in_map_order(self, tmp_path: Path) -> None:
        """An unmarked screen is shown as not measured, never silently missing."""
        page, faults = build(self.run_of_three(tmp_path))
        assert faults == ()
        headings = re.findall(r"<h2>(.*?) <span class=\"verdict[^\"]*\">(.*?)</span>", page)
        assert headings == [
            ("Alpha", "no differences in the measured part"),
            ("Beta (click &quot;Menu&quot;, then select &quot;Busy&quot;)", "not measured"),
            ("Gamma", "differs"),
        ]

    def test_the_comment_lists_all_three_differing_first(self, tmp_path: Path) -> None:
        """The comment words the same three statuses, the differing screen first."""
        body = comment_of(self.run_of_three(tmp_path))
        lines = [line for line in body.splitlines() if line.startswith("- **")]
        busy = 'Beta (click "Menu", then select "Busy")'
        assert [line.split("**")[1] for line in lines] == ["Gamma", "Alpha", busy]
        assert lines[2] == f"- **{busy}** — not measured"

    def test_two_states_of_one_title_are_told_apart(self, tmp_path: Path) -> None:
        """Screens are labelled by title and state (12716)."""
        run = Run(tmp_path).add(
            CHROMIUM, screen(title="Billing", verdict="match"), screen(title="Billing", state=EMPTY, verdict="match")
        ).fidelity()
        page, _ = build(run)
        body = comment_of(run)
        for heading in ("Billing", "Billing (select &quot;Empty&quot;)"):
            assert f"<h2>{heading} <span" in page
        for label in ("Billing", 'Billing (select "Empty")'):
            assert f"- **{label}** —" in body


def test_a_very_long_state_step_is_cut(tmp_path: Path) -> None:
    """One huge step label never pushes the screen's section out of the comment."""
    run = Run(tmp_path).add(CHROMIUM, screen(state=[{"select": "x" * 70_000}], verdict="match")).fidelity()
    body = comment_of(run)
    assert "- **Overview (select " in body and "…)**" in body and len(body) < 2_000


class TestCommentDetails:
    """The comment's lines agree with the report's (R-D4)."""

    def test_navigation_differences_get_their_line(self, tmp_path: Path) -> None:
        """A screen with a navigation record words the count instead of crashing."""
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match", navigation=NAVIGATION)).fidelity()
        assert "1 click leads to a different place or exists on one side only (see the report)" in comment_of(run)

    def test_the_differs_line_names_only_the_browsers_that_differ(self, tmp_path: Path) -> None:
        """A browser that matched is not named as differing, as in the report."""
        run = Run(tmp_path)
        run.add(CHROMIUM, screen(verdict="differs"))
        run.add("firefox", screen(verdict="match"))
        run.fidelity()
        assert "- **Overview** — differs (1 difference in Chromium)\n" in comment_of(run)

    def test_the_fold_never_skips_over_a_dropped_section(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Sections drop from the ordered end: a later one is never kept after an earlier one fell off."""
        four = [layout(axis=axis, delta=-20 - n) for n, axis in enumerate("hwxy")]
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(title="Screen A"),
            screen(title="Screen B", findings=four, blocks=blocks_record(unlisted_app=2)),
            screen(title="Screen C", verdict="match"),
        ).fidelity()
        seen: set[tuple[bool, bool]] = set()
        for limit in range(600, 2_600, 20):
            monkeypatch.setattr(REPORT, "COMMENT_BODY_LIMIT", limit)
            body = comment_of(run)
            assert len(body) <= limit
            shown = ("**Screen B**" in body, "**Screen C**" in body)
            assert shown != (False, True), limit
            seen.add(shown)
        assert (False, False) in seen and (True, True) in seen  # the range really crosses the fold


class TestOutlinesAndVetting:
    """The report's dashed outlines and the picture size limits (AC-2, AC-3)."""

    def test_unlisted_blocks_get_dashed_outlines(self, tmp_path: Path) -> None:
        """One dashed outline per unlisted block per side."""
        run = Run(tmp_path).add(
            CHROMIUM, screen(verdict="differs", blocks=blocks_record(unlisted_app=2, unlisted_design=1))
        ).fidelity()
        page, faults = build(run)
        assert faults == ()
        assert page.count('<div class="dash"') == 3

    @pytest.mark.parametrize(("width", "height"), [(8_001, 10), (10, 8_001), (4_000, 3_001)])
    def test_an_enormous_picture_is_left_out(self, tmp_path: Path, width: int, height: int) -> None:
        """Over 8,000 px a side or 12 MP: noted, not embedded, no fault."""
        run = Run(tmp_path).add(CHROMIUM, screen(), design_png=png(width=width, height=height)).fidelity()
        page, faults = build(run)
        assert faults == ()
        assert f"too large ({width} by {height} px)" in page
        assert "data:image/png" not in page


class TestManyScreens:
    """The screen cap never hides a difference (F3)."""

    @pytest.mark.parametrize("total", [51, 150])
    def test_a_late_differing_screen_survives_the_cap(self, tmp_path: Path, total: int) -> None:
        """Differing screens are chosen first; the page keeps map order and counts the rest."""
        screens = [screen(title=f"Screen {n}", verdict="match") for n in range(total - 1)]
        screens.append(screen(title="Late screen", verdict="differs"))
        run = Run(tmp_path).add(CHROMIUM, *screens).fidelity()
        page, faults = build(run)
        body = comment_of(run)
        assert faults == ()
        assert statuses(page).count("differs") == 1 and len(statuses(page)) == REPORT.MAX_SCREENS
        assert page.index("<h2>Screen 0 ") < page.index("<h2>Late screen ")
        assert f"and {total - REPORT.MAX_SCREENS} more screen" in page
        assert f"{total} screens compared" in body and "1 with differences" in body
        assert "- **Late screen** — differs" in body


class TestAcrossBrowsers:
    """The comment states the largest figure any compared browser saw, per side (R-D4)."""

    def test_blocks_texts_and_clicks_take_the_largest_per_side(self, tmp_path: Path) -> None:
        """A browser that saw more is never hidden behind the first one."""

        def texts(count: int) -> dict[str, Any]:
            """Build a texts record with ``count`` page-only strings."""
            return {
                "design": [],
                "app": [{"text": f"Text {n}", "region": None} for n in range(count)],
                "design_hidden": 0,
                "app_hidden": 0,
                "design_truncated": 0,
                "app_truncated": 0,
            }

        two_clicks = {**NAVIGATION, "items": [NAVIGATION["items"][0], {**NAVIGATION["items"][0], "label": "Billing"}]}
        run = Run(tmp_path)
        run.add(CHROMIUM, screen(verdict="match", blocks=blocks_record(unlisted_app=1), texts=texts(1), navigation=NAVIGATION))
        run.add("firefox", screen(verdict="match", blocks=blocks_record(unlisted_app=7), texts=texts(3), navigation=two_clicks))
        body = comment_of(run.fidelity())
        assert "7 blocks on the page" in body
        assert "3 texts are on one side only" in body
        assert "2 clicks lead to a different place" in body

    @pytest.mark.parametrize(("verdict", "words"), [("error", "could not be compared in"), ("not_compared", "not compared in")])
    def test_a_browser_without_a_verdict_is_named(self, tmp_path: Path, verdict: str, words: str) -> None:
        """A difference in one browser never hides that another gave none."""
        run = Run(tmp_path)
        run.add(CHROMIUM, screen(verdict="differs"))
        run.add("firefox", screen(verdict=verdict, reason="it broke"))
        assert f"  - {words} firefox (see the report)\n" in comment_of(run.fidelity())


def test_a_skipped_browser_is_named_when_no_browser_compared(tmp_path: Path) -> None:
    """One browser failed and another skipped: the comment names both."""
    run = Run(tmp_path)
    run.add(CHROMIUM, screen(verdict="error", reason="it broke"))
    run.add("firefox", screen(verdict="not_compared", reason="a phone"))
    body = comment_of(run.fidelity())
    assert "could not be compared in Chromium" in body
    assert "  - not compared in firefox (see the report)\n" in body


class TestBadInput:
    """Bad data is said out loud and never crashes the stage (F2, F3)."""

    def test_an_unusable_result_file_is_not_a_clean_comment(self, tmp_path: Path) -> None:
        """The comment says the design was not checked instead of counting zero differences."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity(schema_version=4)
        body = comment_of(run)
        assert "The results could not be read: the design was not checked." in body
        assert "0 with differences" not in body

    def test_a_partly_unreadable_run_says_so(self, tmp_path: Path) -> None:
        """One broken screen marks the summary as incomplete."""
        run = Run(tmp_path).add(CHROMIUM, screen(), {"title": "Broken", "verdict": "nonsense"}).fidelity()
        assert "Some results could not be read, so this summary is incomplete." in comment_of(run)

    def test_a_lone_surrogate_never_crashes_the_build(self, tmp_path: Path) -> None:
        """Text that cannot be encoded is replaced."""
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="error", reason="bad \ud800 text")).fidelity(
            staleness=[staleness_record("canvas-a: \ud800", changed=["Overview"])]
        )
        result = REPORT.build_outputs(run.report, run.measure)
        assert result.html is not None
        result.html.encode("utf-8")
        result.comment.encode("utf-8")

    def test_a_line_break_in_a_recorded_line_cannot_leave_the_code_span(self, tmp_path: Path) -> None:
        """A tampered or hostile line stays one line inside its span."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity(
            staleness=[staleness_record("canvas-a\n\n@org/team <img src=x>: export age unknown")]
        )
        assert "\n`canvas-a  @org/team <img src=x>: export age unknown`\n" in comment_of(run)

    def test_a_picture_name_outside_the_folder_is_refused(self, tmp_path: Path) -> None:
        """A record cannot make the report read a file elsewhere."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity()
        (tmp_path / "outside.png").write_bytes(png())
        record = json.loads((run.measure / "chromium.measure.json").read_text(encoding="utf-8"))
        record["screens"][0]["images"] = {"design": "../outside.png", "app": "../outside.png"}
        (run.measure / "chromium.measure.json").write_text(json.dumps(record), encoding="utf-8")
        page, _ = build(run)
        assert "unusable file name" in page and "data:image/png" not in page

    def test_a_picture_over_two_megabytes_is_left_out(self, tmp_path: Path) -> None:
        """The size limit per picture holds."""
        run = Run(tmp_path).add(CHROMIUM, screen(), design_png=png() + b"0" * REPORT.MAX_PICTURE_BYTES).fidelity()
        page, faults = build(run)
        assert faults == () and "Picture left out for Chromium (design): too large (" in page

    def test_an_oversized_result_file_is_refused(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The JSON size limit holds."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity()
        monkeypatch.setattr(REPORT, "MAX_JSON_BYTES", 10)
        # The result file also gets the token object's allowance (DC-19).
        monkeypatch.setattr(REPORT.tokens, "MAX_TOKENS_BYTES", 0)
        _, faults = build(run)
        assert any("too large" in fault for fault in faults)

    def test_a_browser_name_that_is_a_path_is_refused(self, tmp_path: Path) -> None:
        """A project name never becomes part of a file path."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity(projects=["../chromium"])
        _, faults = build(run)
        assert any("not a plain name" in fault for fault in faults)


def missing(region="topbar", label="Top bar", side="app", **extra) -> dict[str, Any]:
    """Build a raw missing finding as the judge writes it.

    Args:
        region: The region id.
        label: The region's display label.
        side: ``design``, ``app`` or ``both``.
        **extra: Fields to add or override.

    Returns:
        The finding.
    """
    return {"kind": "missing", "region": region, "label": label, "side": side, "text": "judge text", **extra}


def count_finding(design=3, app=2, region="topbar", label="Top bar") -> dict[str, Any]:
    """Build a raw count finding as the judge writes it.

    Args:
        design: How many items the design holds.
        app: How many items the page holds.
        region: The region id.
        label: The region's display label.

    Returns:
        The finding.
    """
    return {"kind": "count", "region": region, "label": label, "design": design, "app": app, "text": "judge text"}


def texts_record(**over: Any) -> dict[str, Any]:
    """Build a texts record (the words found on one side only) as the judge writes it.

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


def navigation_record(*entries: dict[str, Any], **over: Any) -> dict[str, Any]:
    """Build a navigation record (where clicks lead) as the judge writes it.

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


def words(page: str) -> str:
    """Read a page as a person would: tags dropped, entities turned back into characters, spaces collapsed.

    Args:
        page: The report's HTML.

    Returns:
        The visible text (script and style bodies included; the tests never ask about them).
    """
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


class _Tags(HTMLParser):
    """Collects every start tag of a page with its attributes."""

    def __init__(self) -> None:
        """Start with no tags."""
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record one start tag.

        Args:
            tag: The tag's name.
            attrs: Its attributes as the parser read them.
        """
        self.tags.append((tag, dict(attrs)))


def tags_of(page: str) -> list[tuple[str, dict[str, str | None]]]:
    """Parse a page into its start tags.

    Args:
        page: The report's HTML.

    Returns:
        Each start tag with its attributes, in page order.
    """
    parser = _Tags()
    parser.feed(page)
    return parser.tags


class TestPageSafetyAndSections:
    """The page's own safety rules and its optional sections (ported from the predecessor suite, DC-22 Q4).

    The predecessor tested these against its own copy of the builder; the engine's builder has the same
    allow-lists and sections, so the same claims are pinned here.
    """

    def rich_page(self, tmp_path: Path) -> str:
        """Build a page that exercises every section and two browsers, and say so if any of it is missing.

        Args:
            tmp_path: The test's folder.

        Returns:
            The page.
        """
        findings = [layout(), count_finding(region="card", label="Usage card"), missing("topbar", side="design")]
        rich = screen(
            findings=findings,
            blocks=blocks_record(unlisted_app=2, unlisted_design=1),
            texts=texts_record(design_hidden=1),
            navigation=navigation_record(more=1),
        )
        run = Run(tmp_path).add(CHROMIUM, rich).add("firefox", screen(verdict="match"))
        page, faults = build(run.fidelity())
        # A refused record would leave the page without its pictures and sections, and every check below vacuous.
        assert faults == ()
        assert {"img", "input", "button", "figure", "ol", "li", "div"} <= {tag for tag, _ in tags_of(page)}
        return page

    def test_only_allow_listed_tags_and_attributes_appear(self, tmp_path: Path) -> None:
        """Every tag and attribute of a page with every section is on the builder's allow-lists."""
        found = tags_of(self.rich_page(tmp_path))
        assert {tag for tag, _ in found} <= REPORT.ALLOWED_TAGS
        assert {name for _, attrs in found for name in attrs} <= REPORT.ALLOWED_ATTRIBUTES

    def test_no_attribute_holds_a_url_and_there_is_no_outside_resource(self, tmp_path: Path) -> None:
        """No attribute but a picture's carries an address, and the page has no link, form, frame or outside script."""
        found = tags_of(self.rich_page(tmp_path))
        for tag, attrs in found:
            for name, value in attrs.items():
                if name != "src":
                    assert "://" not in (value or ""), (tag, name)
        assert not {"link", "a", "form", "iframe"} & {tag for tag, _ in found}
        assert [attrs.get("src") for tag, attrs in found if tag == "script"] == [None]

    def test_no_tag_carries_an_inline_handler(self, tmp_path: Path) -> None:
        """The script adds its own listeners; no tag carries an on-handler the page's script policy would refuse."""
        found = tags_of(self.rich_page(tmp_path))
        assert [name for _, attrs in found for name in attrs if name.startswith("on")] == []

    def test_a_reading_line_follows_every_picture_pair(self, tmp_path: Path) -> None:
        """One line under each pair tells the reader how to take the difference view; two browsers give two pairs."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen()).fidelity()
        page, _ = build(run)
        assert page.count('</figure></div><p class="how">') == 2
        assert "Dark means the same, bright means different." in words(page)
        assert "Doubled text" in words(page) and "font smoothing" in words(page)

    def test_the_lead_says_a_clean_screen_is_only_as_good_as_the_part_measured(self, tmp_path: Path) -> None:
        """The page's lead tells the reader that 'no differences' covers only what was measured."""
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen(verdict="match")).fidelity())
        assert "only as good as the part that is measured" in words(page)

    def test_the_texts_are_listed_per_screen_and_never_change_the_verdict(self, tmp_path: Path) -> None:
        """Words on one side only are listed with their region's label; a match screen stays a match."""
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match", texts=texts_record())).fidelity()
        page, _ = build(run)
        text = words(page)
        assert "Texts on one side only" in text
        assert 'Only in the design: Top bar: "connect" and "usage"' in text
        assert 'Only on the page: "overview"' in text
        assert statuses(page) == ["no differences in the measured part"]

    def test_a_hostile_text_is_withheld_and_counted_never_printed(self, tmp_path: Path) -> None:
        """A text the display gate refuses joins the hidden count and is not printed."""
        record = texts_record(design_hidden=1, design=[{"text": "<script>alert(1)</script>", "region": None}], app=[])
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen(verdict="match", texts=record)).fidelity())
        assert "alert" not in words(page)
        assert "2 texts that are not shown" in words(page)

    def test_the_hidden_and_truncated_counts_read_as_whole_sentences(self, tmp_path: Path) -> None:
        """The hidden count reads 'and N more', and the not-collected note names each side that lost some."""
        both = texts_record(design_hidden=2, app_truncated=1)
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen(verdict="match", texts=both)).fidelity())
        assert "and 2 more texts that are not shown (1 more on the page were not collected)." in words(page)
        (tmp_path / "sides").mkdir()
        sides = texts_record(design_truncated=3, app_truncated=1, design=[], app=[])
        page, _ = build(Run(tmp_path / "sides").add(CHROMIUM, screen(verdict="match", texts=sides)).fidelity())
        assert "(1 more on the page and 3 more in the design were not collected)." in words(page)

    def test_a_record_with_nothing_to_say_or_no_record_renders_no_section(self, tmp_path: Path) -> None:
        """An empty texts record and a screen without one both leave the page without the section."""
        empty = texts_record(design=[], app=[])
        with_empty, _ = build(Run(tmp_path).add(CHROMIUM, screen(verdict="match", texts=empty)).fidelity())
        (tmp_path / "none").mkdir()
        without, _ = build(Run(tmp_path / "none").add(CHROMIUM, screen(verdict="match")).fidelity())
        assert "Texts on one side" not in words(with_empty) + words(without)

    def test_the_first_compared_browsers_texts_stand_for_the_screen(self, tmp_path: Path) -> None:
        """Another browser's texts are not rendered beside the first browser's."""
        other = texts_record(design=[{"text": "elsewhere", "region": None}])
        run = Run(tmp_path).add(CHROMIUM, screen(texts=texts_record())).add("firefox", screen(texts=other))
        text = words(build(run.fidelity())[0])
        assert '"connect"' in text and '"elsewhere"' not in text

    def test_a_malformed_texts_record_is_that_screens_fault_and_the_rest_still_shows(self, tmp_path: Path) -> None:
        """One bad record is that screen's error block; the next screen is still drawn."""
        run = Run(tmp_path).add(CHROMIUM, screen(texts=texts_record(app="nope")), screen(title="Usage", verdict="match"))
        page, faults = build(run.fidelity())
        assert faults
        assert "Could not read the Chromium result for this screen" in page
        assert statuses(page) == ["not measured", "no differences in the measured part"]

    def test_where_clicks_lead_is_one_sentence_per_difference_and_one_line_of_matches(self, tmp_path: Path) -> None:
        """A difference is its own sentence; the matching labels share one line, escaped in the markup."""
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match", navigation=navigation_record())).fidelity()
        page, _ = build(run)
        text = words(page)
        assert '"tokens": in the design it opens Tokens; on the page it goes to /console/usage.' in text
        assert "Same destination in both: usage & quota." in text
        assert "usage &amp; quota" in page and "usage & quota" not in page
        assert statuses(page) == ["no differences in the measured part"]

    def test_a_hostile_click_label_is_withheld_and_counted_never_printed(self, tmp_path: Path) -> None:
        """A label the display gate refuses joins the hidden count, and its destination is not printed either."""
        record = navigation_record(
            {
                "label": "<script>alert(1)</script>",
                "result": "only_page",
                "design": None,
                "page": {"to": "external", "name": "evil.example", "route": None},
            }
        )
        text = words(build(Run(tmp_path).add(CHROMIUM, screen(verdict="match", navigation=record)).fidelity())[0])
        assert "alert" not in text and "evil.example" not in text
        assert "1 click that is not shown" in text

    def test_the_click_counts_read_as_whole_sentences_and_a_malformed_record_is_that_screens_fault(
        self, tmp_path: Path
    ) -> None:
        """The cap and the not-collected note read as one sentence; a malformed record is a fault, the rest shows."""
        both = navigation_record(more=3, app_truncated=2)
        text = words(build(Run(tmp_path).add(CHROMIUM, screen(verdict="match", navigation=both)).fidelity())[0])
        assert "and 3 more clicks that are not shown (2 more on the page were not collected)." in text
        (tmp_path / "bad").mkdir()
        bad = screen(navigation=navigation_record(items="nope"))
        run = Run(tmp_path / "bad").add(CHROMIUM, bad, screen(title="Usage", verdict="match"))
        page, faults = build(run.fidelity())
        assert faults and "Could not read the Chromium result for this screen" in page


def resize_side(run: Run, project: str, side: str, width: int, height: int) -> None:
    """Make one side's measured page box (and so the picture it must match) a different size.

    Args:
        run: The fixture run.
        project: The browser whose measurement file is changed.
        side: ``design`` or ``app``.
        width: The new page box width.
        height: The new page box height.
    """
    path = run.measure / f"{project}.measure.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    for item in record["screens"]:
        item[side]["page_box"] = {"w": width, "h": height}
    path.write_text(json.dumps(record), encoding="utf-8")


def drop_region_box(run: Run, project: str, side: str, region: str) -> None:
    """Make one side's measurement say a region was not found there.

    Args:
        run: The fixture run.
        project: The browser whose measurement file is changed.
        side: ``design`` or ``app``.
        region: The region id.
    """
    path = run.measure / f"{project}.measure.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    for item in record["screens"]:
        item[side]["regions"][region]["box"] = None
    path.write_text(json.dumps(record), encoding="utf-8")


class TestPicturesAndOutlines:
    """Outlines, scale and the verdict words on the page (ported from the predecessor suite, DC-22 Q4).

    An outline that sits in the wrong place, or a number that points at the wrong sentence, misleads the
    reader without any error, so the geometry is pinned here against fixed boxes.
    """

    def test_both_pictures_of_a_browser_share_one_scale(self, tmp_path: Path) -> None:
        """The two pictures are drawn in proportion to their measured widths, inside the wider one's frame."""
        run = Run(tmp_path).add(CHROMIUM, screen(), design_png=png(1360, 1000), app_png=png(1280, 720))
        resize_side(run, CHROMIUM, "design", 1360, 1000)
        page, faults = build(run.fidelity())
        assert faults == ()
        assert re.findall(r'<figure class="pic" style="--w:(\d+)">', page) == ["1360", "1280"]
        assert '<div class="pair" data-mode="side" style="--max:1360">' in page

    def test_an_outline_is_placed_in_percent_of_its_own_picture(self, tmp_path: Path) -> None:
        """The top bar's box (128, 0, 256 by 64 on a 1280 by 720 page) is drawn at 10%, 0%, 20% and 8.889%."""
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen()).fidelity())
        boxes = re.findall(r'<div class="box" style="([^"]*)"', page)
        assert boxes == ["left:10.000%;top:0.000%;width:20.000%;height:8.889%"] * 2

    def test_a_region_with_several_differences_has_one_outline_numbered_with_all_of_them(self, tmp_path: Path) -> None:
        """Three differences in the top bar make one outline per picture, numbered '1, 2, 3', and a tooltip of all three."""
        findings = [layout(axis="h", delta=-66.0), layout(axis="w", delta=-30.0), layout(axis="x", delta=20.0)]
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen(findings=findings)).fidelity())
        assert page.count('<div class="box"') == 2
        assert page.count("<span>1, 2, 3</span>") == 2
        title = re.search(r'<div class="box"[^>]*title="([^"]*)"', page)
        assert title is not None
        assert "66 px shorter" in title.group(1) and "30 px narrower" in title.group(1)
        assert "20 px further right" in title.group(1)

    def test_numbers_are_fixed_per_screen_and_a_browser_shows_only_its_own(self, tmp_path: Path) -> None:
        """Chromium has two differences and Firefox one: Firefox's outline keeps the number 1, not a renumbered one."""
        both = [layout(delta=-66.0), layout(region="card", label="Usage card", delta=-16.0)]
        run = Run(tmp_path).add(CHROMIUM, screen(findings=both)).add("firefox", screen(findings=[both[0]]))
        page, _ = build(run.fidelity())
        views = re.split(r'<div class="view" data-project="', page)[1:]
        assert [re.findall(r"<span>([\d, ]+)</span>", view) for view in views] == [["1", "2", "1", "2"], ["1", "1"]]

    def test_a_difference_that_is_not_listed_gets_no_outline(self, tmp_path: Path, monkeypatch) -> None:
        """When the list is cut to one difference, the cut one has no outline pointing at nothing."""
        monkeypatch.setattr(REPORT, "MAX_DIFFERENCES", 1)
        findings = [layout(delta=-66.0), layout(region="card", label="Usage card", delta=-16.0)]
        page, _ = build(Run(tmp_path).add(CHROMIUM, screen(findings=findings)).fidelity())
        assert page.count('<div class="box"') == 2
        assert "Usage card is 16 px" not in words(page)

    def test_a_region_missing_on_one_side_is_outlined_only_where_it_exists(self, tmp_path: Path) -> None:
        """The card is missing from the page: it is outlined on the design picture only."""
        run = Run(tmp_path).add(CHROMIUM, screen(findings=[missing("card", label="Usage card", side="app")]))
        drop_region_box(run, CHROMIUM, "app", "card")
        page, _ = build(run.fidelity())
        assert page.count('<div class="box"') == 1

    def test_differences_are_listed_largest_first(self, tmp_path: Path) -> None:
        """A 66 px gap is listed before a 16 px one, whatever order the judge wrote them in."""
        findings = [layout(region="card", label="Usage card", delta=-16.0), layout(delta=-66.0)]
        text = words(build(Run(tmp_path).add(CHROMIUM, screen(findings=findings)).fidelity())[0])
        assert text.index("Top bar is 66 px") < text.index("Usage card is 16 px")

    def test_a_difference_and_the_heading_name_every_browser_that_shows_it(self, tmp_path: Path) -> None:
        """Three browsers show one gap: the difference says 'Seen in' all three and the heading counts it once."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen()).add("webkit", screen())
        page, _ = build(run.fidelity())
        assert "Seen in Chromium, firefox and webkit." in page
        assert "1 difference in Chromium, firefox and webkit" in page

    def test_the_heading_names_only_the_browsers_that_differ(self, tmp_path: Path) -> None:
        """One browser differs and one matches: the heading names the first only."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen(verdict="match"))
        assert "1 difference in Chromium</span>" in build(run.fidelity())[0]

    def test_a_browser_that_was_not_compared_is_named_once_and_never_read_as_a_pass(self, tmp_path: Path) -> None:
        """A phone with no design layout is named with its reason; the screen's heading comes from Chromium alone."""
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match"))
        run.add("iphone", screen(verdict="not_compared", reason="design has no phone layout"))
        page, _ = build(run.fidelity())
        assert words(page).count("Not compared in iphone: design has no phone layout") == 1
        assert statuses(page) == ["no differences in the measured part"]

    def test_a_browser_that_could_not_be_compared_is_named_beside_a_difference_elsewhere(self, tmp_path: Path) -> None:
        """Chromium differs and Firefox errors: both facts are on the page, and the screen is not called clean."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen(verdict="error", reason="boom"))
        page, _ = build(run.fidelity())
        assert statuses(page) == ["differs"]
        assert "Could not be compared in firefox: boom" in words(page)


class TestOtherBrowsersCompared:
    """What a difference says about the browsers that do not show it (ported from the predecessor suite, DC-22 Q4).

    A browser is "within the allowed difference" only if it compared the region and found no gap of
    that kind; a browser that never compared the region is never vouched for.
    """

    def test_a_difference_in_one_browser_says_the_others_are_within_the_limit(self, tmp_path: Path) -> None:
        """Chromium differs and firefox matches: the difference says firefox is within the allowed difference."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen(verdict="match")).fidelity()
        assert "Within the allowed difference in firefox." in build(run)[0]

    def test_a_browser_with_the_same_gap_at_another_size_is_not_called_within_the_limit(self, tmp_path: Path) -> None:
        """Chromium and WebKit show the gap at two sizes: each says the other shows it differently; firefox is within."""
        run = Run(tmp_path)
        run.add(CHROMIUM, screen(findings=[layout(delta=-10.0)])).add("webkit", screen(findings=[layout(delta=-18.0)]))
        run.add("firefox", screen(verdict="match")).fidelity()
        page, _ = build(run)
        assert "Within the allowed difference in firefox." in page
        assert "Within the allowed difference in Chromium" not in page
        assert "Chromium shows it at a different size (see 2)." in page
        assert "webkit shows it at a different size (see 1)." in page

    def test_a_browser_without_this_difference_is_not_blamed_for_a_different_one(self, tmp_path: Path) -> None:
        """Another region's gap in Chromium does not stop Firefox being within the limit for the top bar."""
        card = layout(region="card", label="Usage card", delta=-16.0)
        run = Run(tmp_path).add(CHROMIUM, screen(findings=[layout(delta=-10.0), card]))
        run.add("firefox", screen(findings=[layout()])).fidelity()
        page, _ = build(run)
        assert "Within the allowed difference in firefox." in page
        assert "different size" not in page

    def test_a_browser_where_the_region_is_missing_is_never_called_within_the_limit(self, tmp_path: Path) -> None:
        """A missing region means nothing was compared there: firefox is named for its own difference only."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen(findings=[missing("topbar")])).fidelity()
        page, _ = build(run)
        assert "Within the allowed difference in firefox." not in page
        assert "Top bar is 10 px shorter than in the design" in page

    def test_a_browser_missing_another_region_is_still_named_for_this_one(self, tmp_path: Path) -> None:
        """A missing card in Firefox does not stop Firefox being within the limit for the top bar."""
        run = Run(tmp_path).add(CHROMIUM, screen()).add("firefox", screen(findings=[missing("card", label="Usage card")]))
        assert "Within the allowed difference in firefox." in build(run.fidelity())[0]

    def test_the_count_wording_is_told_in_counting_words_and_respects_a_missing_region(self, tmp_path: Path) -> None:
        """A count has no tolerance, so it is never 'within the allowed difference'; a browser that counted nothing is not vouched for."""
        (tmp_path / "counted").mkdir()
        counted = Run(tmp_path / "counted")
        counted.add(CHROMIUM, screen(findings=[count_finding()])).add("firefox", screen(verdict="match")).fidelity()
        page, _ = build(counted)
        assert "Same number of items in firefox." in page
        assert "Within the allowed difference" not in page
        (tmp_path / "nothing").mkdir()
        nothing = Run(tmp_path / "nothing").add(CHROMIUM, screen(findings=[count_finding()]))
        nothing.add("firefox", screen(findings=[missing("topbar")])).fidelity()
        assert "Same number of items in firefox." not in build(nothing)[0]

    def test_a_difference_says_where_a_browser_could_not_be_compared(self, tmp_path: Path) -> None:
        """firefox errored: the difference says the comparison failed there."""
        run = Run(tmp_path).add(CHROMIUM, screen())
        run.add("firefox", screen(verdict="error", reason="no measurement for this screen")).fidelity()
        assert "Could not be compared in firefox." in build(run)[0]


class TestNotesAndLimits:
    """The notes the outputs add when something is cut, off or broken (DC-22, Q3)."""

    def test_outlines_past_the_picture_add_the_pictures_do_not_line_up_note(self, tmp_path: Path) -> None:
        """A measured box far outside its picture warns the reader; boxes inside say nothing."""
        (tmp_path / "off").mkdir()
        (tmp_path / "fit").mkdir()
        tall = {**BOXES, "topbar": {"x": 128, "y": 0, "w": 256, "h": 5000}}
        off = Run(tmp_path / "off").add(CHROMIUM, screen(), boxes=tall).fidelity()
        fit = Run(tmp_path / "fit").add(CHROMIUM, screen()).fidelity()
        note = "The pictures do not line up with the measured boxes; outlines may be off."
        assert note in build(off)[0]
        assert note not in build(fit)[0]

    def test_staleness_lines_that_do_not_fit_are_counted_in_a_closing_line(self, tmp_path: Path) -> None:
        """Thirty long lines cannot all be quoted: the comment stays under its limit and says how many it left out."""
        records = [
            staleness_record(f"canvas-{n:02d}: changed pages: " + "page, " * 500, canvas=f"canvas-{n:02d}")
            for n in range(30)
        ]
        run = Run(tmp_path).add(CHROMIUM, screen(verdict="match")).fidelity(staleness=records)
        body = comment_of(run)
        left_out = int(re.search(r"and (\d+) staleness lines? left out for length", body)[1])
        shown = len(re.findall(r"^`+ ?canvas-\d\d", body, re.MULTILINE))
        assert len(body) <= REPORT.COMMENT_BODY_LIMIT
        assert left_out >= 1
        assert shown + left_out == 30

    def test_differences_past_the_cap_are_counted_on_the_page(self, tmp_path: Path) -> None:
        """Beyond MAX_DIFFERENCES the page lists the cap and says how many more there are.

        One browser may carry 200 findings at most; the cap is reached by two browsers whose findings
        differ. Findings within a pixel of each other fold into one difference, so the sizes are three
        pixels apart, and the second browser's start well past the first's.
        """
        each = 150
        chromium = [layout(axis="h", delta=-(3 * n + 1)) for n in range(each)]
        firefox = [layout(axis="h", delta=-(3 * n + 1 + 1000)) for n in range(each)]
        run = Run(tmp_path).add(CHROMIUM, screen(findings=chromium)).add("firefox", screen(findings=firefox)).fidelity()
        page, faults = build(run)
        assert faults == ()
        assert f"and {2 * each - REPORT.MAX_DIFFERENCES} more not shown" in page

    def test_a_measure_file_that_is_not_json_leaves_the_screen_unmeasured_and_is_a_fault(self, tmp_path: Path) -> None:
        """A truncated measurement is never drawn as a clean screen: the fault names the screen, no picture appears.

        The file's own read error is not carried into the message today (the screen reads as having no
        measurement); this pins what the reader does, not what it could say.
        """
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs")).fidelity()
        (run.measure / "chromium.measure.json").write_text("not json {", encoding="utf-8")
        page, faults = build(run)
        assert faults == ("chromium Overview: no measurement for this screen",)
        assert "Could not read the Chromium result for this screen: chromium Overview: no measurement for this screen" in page
        assert "data:image/png" not in page

    def test_a_canvas_name_with_line_breaks_stays_one_escaped_line_in_the_comment(self, tmp_path: Path) -> None:
        """A hostile screen-export folder name cannot start a second line, a mention or markup in an attached line."""
        canvas = "canvas\n\n@org/team <img src=x>"
        record = staleness_record("canvas: export age unknown", canvas=canvas, changed=["Overview"])
        run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="match")).fidelity(staleness=[record])
        expected = "  - canvas  @​org/team &lt;img src=x&gt;: design refreshed — review the findings; changed pages: Overview\n"
        assert expected in comment_of(run)


class TestWhatTheOutputsSay:
    """Each fact the requirements name is on the page or in the comment."""

    def test_attached_facts_are_escaped_in_the_comment(self, tmp_path: Path) -> None:
        """A canvas name and a changed page title cannot mention or link from a section line."""
        title = "@Lead [x](y)"
        record = staleness_record("canvas: refreshed", canvas="@canvas", changed=[title])
        run = Run(tmp_path).add(CHROMIUM, screen(title=title, verdict="match")).fidelity(staleness=[record])
        assert (
            "  - @\u200bcanvas: design refreshed — review the findings; changed pages: @\u200bLead \\[x\\](y)\n"
            in comment_of(run)
        )

    def test_the_page_lists_blocks_texts_clicks_and_missing_browsers(self, tmp_path: Path) -> None:
        """The share sentence, the one-sided texts, the clicks and the absent browser all appear."""
        run = Run(tmp_path).add(
            CHROMIUM,
            screen(
                blocks=blocks_record(unlisted_app=2),
                texts={
                    "design": [{"text": "Alpha", "region": "topbar"}],
                    "app": [],
                    "design_hidden": 0,
                    "app_hidden": 0,
                    "design_truncated": 0,
                    "app_truncated": 0,
                },
                navigation=NAVIGATION,
            ),
        )
        run.add("firefox", screen(verdict="match"))
        run.fidelity(projects_missing=["webkit"])
        page, _ = build(run)
        assert "The listed regions cover 38.6% of the design and 41.2% of the page" in page
        assert "Only in the design: Top bar: &quot;Alpha&quot;" in page
        assert "&quot;Tokens&quot;: in the design it opens Tokens" in page
        assert "Seen in Chromium." in page and "Within the allowed difference in firefox." in page
        assert "No measurement from webkit." in page
        assert "No measurement from webkit." in comment_of(run)

    def test_a_pair_that_fits_is_kept_when_a_later_one_does_not(self, tmp_path: Path) -> None:
        """Pictures are added until the cap; only the rest are dropped (AC-3)."""
        run = Run(tmp_path).add(CHROMIUM, screen(title="First"))
        run.add("firefox", screen(title="First"))
        run.fidelity()
        heavy = png(noise=400_000)
        record = json.loads((run.measure / "firefox.measure.json").read_text(encoding="utf-8"))
        (run.measure / record["screens"][0]["images"]["design"]).write_bytes(heavy)
        page, faults = build(run, max_bytes=100_000)
        assert faults == ()
        assert page.count('<div class="view" data-project="chromium">') == 1
        assert 'data-project="firefox"><div class="controls' not in page
        assert "Pictures for firefox left out to keep the report small." in page

    def test_the_footer_counts_all_findings_not_the_ones_shown(self, tmp_path: Path) -> None:
        """Six findings with four lines shown read as six in all."""
        findings = [layout(axis=axis, delta=-20 * (n + 1)) for n, axis in enumerate("hwxyhw")]
        run = Run(tmp_path).add(CHROMIUM, screen(findings=findings)).fidelity()
        assert "1 screen compared, 6 findings in all." in comment_of(run)

    def test_the_run_url_is_trimmed_and_the_comment_is_project_agnostic(self, tmp_path: Path) -> None:
        """A padded URL links cleanly, and no predecessor wording returns (AC-11)."""
        run = Run(tmp_path).add(CHROMIUM, screen()).fidelity()
        body = comment_of(run, run_url="  https://github.com/o/r/actions/runs/9 \n")
        assert "(https://github.com/o/r/actions/runs/9)" in body or " https://github.com/o/r/actions/runs/9" in body
        assert "9 \n" not in body
        assert "Claude" not in body and "the console" not in body


class TestHostileTitles:
    """Any title the title rule accepts stays inert in both outputs (AC-8)."""

    @settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(title=st.text(alphabet=st.sampled_from("ab @`[]()\\*_#&;\"'!:/."), min_size=1, max_size=40))
    def test_no_title_mentions_links_or_becomes_markup(self, tmp_path_factory: pytest.TempPathFactory, title: str) -> None:
        """No ``@word`` survives, no unescaped bracket survives, and the heading stays escaped."""
        assume(title.strip())
        run = Run(tmp_path_factory.mktemp("t")).add(CHROMIUM, screen(title=title, verdict="match")).fidelity()
        body = comment_of(run)
        line = next(item for item in body.splitlines() if item.startswith("- **"))
        assert re.search(r"@\w", line) is None
        assert re.search(r"(?<!\\)(\\\\)*[\[\]`]", line) is None
        page, _ = build(run)
        assert f"<h2>{html.escape(title, quote=True)} <span" in page


def token_entry(kind: str = "text_colour", value: str = "rgb(250, 0, 0)", **changes: Any) -> dict[str, Any]:
    """Build one drift entry as the judge writes it.

    Args:
        kind: The entry's kind (not ``text_style``).
        value: The off-list value.
        **changes: Keys to override.

    Returns:
        The entry.
    """
    return {
        "kind": kind,
        "value": value,
        "count": 3,
        "screens": [{"title": "Overview", "count": 3, "example": "p"}],
        "screens_left_out": 0,
        **changes,
    }


def tokens_of(*drift: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Build a ``tokens`` object.

    Args:
        *drift: The drift entries.
        **changes: Keys to override.

    Returns:
        The object.
    """
    return {
        "freshness": "unknown",
        "compared": {"colours": 1, "font_families": 1, "text_styles": 1},
        "not_compared": [],
        "drift": list(drift),
        "drift_left_out": 0,
        "not_compared_left_out": 0,
        "values_left_out": 0,
        "elements_left_out": 0,
        **changes,
    }


def token_run(tmp_path: Path, tokens: Any = None, **kwargs: Any) -> Run:
    """Write a one-screen run, with or without a ``tokens`` object.

    Args:
        tmp_path: The test's folder.
        tokens: The object; left out of the file when ``None``.
        **kwargs: Passed to :meth:`Run.add`.

    Returns:
        The run.
    """
    tmp_path.mkdir(parents=True, exist_ok=True)
    run = Run(tmp_path).add(CHROMIUM, screen(title="Overview", verdict="differs"), **kwargs)
    extra = {} if tokens is None else {"tokens": tokens}
    return run.fidelity(convergence=[{"title": "Overview", "status": "differs"}], **extra)


def report_token_lines(page: str) -> list[str]:
    """Read the token section's sentences off the page, as a reader sees them.

    Args:
        page: The report.

    Returns:
        The sentences in order.
    """
    section = re.search(r'<section class="tokens"><h2>Token conformance</h2>(.*?)</section>', page, re.DOTALL)
    assert section, "the report has no token section"
    return [html.unescape(text) for text in re.findall(r"<(?:p|li)>(.*?)</(?:p|li)>", section.group(1))]


def comment_token_lines(comment: str) -> list[str]:
    """Read the token section's sentences off the comment, code-span marks removed.

    Args:
        comment: The comment body.

    Returns:
        The sentences in order.
    """
    block = comment.split("**Token conformance**\n\n", 1)[1].split("\n\n", 1)[0]
    return [line.removeprefix("- ").replace("`", "") for line in block.splitlines()]


class TestTokenSection:
    """The "Token conformance" section of the report and the comment (DC-19, F6-F9)."""

    def test_a_drifting_colour_is_in_the_report_and_the_comment_in_the_same_words(self, tmp_path: Path) -> None:
        """R-E1's acceptance: the report holds the heading and a drift sentence; the comment says the same."""
        run = token_run(tmp_path, tokens_of(token_entry(), token_entry("font_family", "Other")))
        page, faults = build(run)
        assert faults == ()
        lines = report_token_lines(page)
        assert "Text colour rgb(250, 0, 0) is not in the tokens: 3 elements on Overview, for example p." in lines
        assert comment_token_lines(comment_of(run)) == lines
        assert "- Text colour `rgb(250, 0, 0)` is not in the tokens: 3 elements on `Overview`, for example `p`." in comment_of(run)
        assert "Matches the design" not in page + comment_of(run)

    def test_the_section_is_there_when_nothing_could_be_checked(self, tmp_path: Path) -> None:
        """Without token sources the section says why; without token data, or with a bad object, it says that."""
        gap = {"title": "Overview", "kinds": ["colours"], "reason": "the design export carries no design system tokens"}
        nothing = dict.fromkeys(("colours", "font_families", "text_styles"), 0)
        page, faults = build(token_run(tmp_path / "a", tokens_of(compared=nothing, not_compared=[gap])))
        assert "Not checked on 1 screen: colours — the design export carries no design system tokens." in report_token_lines(page)
        for name, tokens, sentence in (
            ("b", None, "Colours and fonts were not checked: the results carry no token data."),
            ("c", {"compared": 3}, "The token results could not be read, so colours and fonts are not reported here."),
        ):
            run = token_run(tmp_path / name, tokens)
            page, faults = build(run)
            # Advisory: a bad token object is said, never a fault that turns the run red.
            assert faults == ()
            both = [sentence, "Whether the tokens are up to date with the design system is unknown."]
            assert report_token_lines(page) == both
            assert comment_token_lines(comment_of(run)) == both

    def test_hostile_strings_are_inert_in_both_outputs(self, tmp_path: Path) -> None:
        """A family built to mention, link and inject stays text (F8)."""
        hostile = "@team http://x.test #1 <img>"
        run = token_run(tmp_path, tokens_of(token_entry("font_family", hostile, screens=[{"title": "@all", "count": 1, "example": "<b>"}])))
        page, _ = build(run)
        assert "<img>" not in page and "<b>" not in page
        assert "&lt;img&gt;" in page
        line = next(line for line in comment_of(run).splitlines() if line.startswith("- Font family"))
        assert f"`{hostile}`" in line and "`@all`" in line and "`<b>`" in line
        assert "@" not in re.sub(r"`[^`]*`", "", line)

    def test_the_comment_shows_ten_from_each_kind_in_turn_and_counts_the_rest(self, tmp_path: Path) -> None:
        """Many colours cannot push the font line out; the report keeps every line (F7, F9)."""
        entries = [token_entry(value=f"rgb({i}, 0, 0)") for i in range(24)] + [token_entry("font_family", "Other")]
        run = token_run(tmp_path, tokens_of(*entries, drift_left_out=5))
        lines = comment_token_lines(comment_of(run))
        drift = [line for line in lines if "is not in the tokens" in line]
        assert len(drift) == 10 and any(line.startswith("Font family Other") for line in drift)
        assert "and 15 more in the report" in lines
        assert "5 more values outside the tokens are not listed: the list is capped." in lines
        reported = report_token_lines(build(run)[0])
        assert len([line for line in reported if "is not in the tokens" in line]) == 25
        assert "5 more values outside the tokens are not listed: the list is capped." in reported

    def test_the_section_survives_a_comment_too_long_for_the_screens(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Screen sections fold first; the token section is whole and the body stays under the limit (F7)."""
        run = Run(tmp_path).add(CHROMIUM, *[screen(title=f"Screen {i}") for i in range(40)])
        run.fidelity(tokens=tokens_of(*[token_entry(value=f"rgb({i}, 0, 0)") for i in range(12)]))
        monkeypatch.setattr(REPORT, "COMMENT_BODY_LIMIT", 3_000)
        comment = comment_of(run)
        assert len(comment) <= 3_000
        assert "more screens in the report" in comment
        assert "and 2 more in the report" in comment
        assert len([line for line in comment.splitlines() if line.startswith("- Text colour")]) == 10

    def test_token_data_costs_no_pictures(self, tmp_path: Path) -> None:
        """At the page cap the same pictures are kept with and without token drift (F9)."""
        entries = [token_entry(value=f"rgb({i}, 0, 0)") for i in range(200)]
        pictures = {}
        cap = None
        for name, tokens in (("without", tokens_of()), ("with", tokens_of(*entries))):
            folder = tmp_path / name
            folder.mkdir()
            run = Run(folder)
            for browser in (CHROMIUM, "firefox"):
                run.add(browser, screen(title="Overview"), design_png=png(noise=65_279), app_png=png(noise=65_279))
            run.fidelity(tokens=tokens, convergence=[{"title": "Overview", "status": "differs"}])
            if cap is None:
                # One browser's pictures take about 175 kB: room for them with about 8 kB to spare,
                # which is far less than 200 token lines take.
                bare = REPORT.build_outputs(run.report, run.measure, max_bytes=1).html
                cap = len(bare.encode("utf-8")) + 183_000
            page, faults = build(run, max_bytes=cap)
            assert faults == ()
            pictures[name] = page.count('src="data:image/png')
        assert pictures == {"without": 2, "with": 2}

    def test_a_fidelity_file_grown_by_its_token_data_is_still_read(self, tmp_path: Path) -> None:
        """The read limit rises by exactly the room the judge may give the token object (F9)."""
        run = token_run(tmp_path, tokens_of(token_entry()))
        path = run.report / "fidelity.json"
        limit = REPORT.MAX_JSON_BYTES + REPORT.tokens.MAX_TOKENS_BYTES
        body = path.read_text(encoding="utf-8")
        path.write_text(body + " " * (limit - len(body.encode("utf-8"))), encoding="utf-8")
        assert build(run)[1] == ()
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        assert any("too large" in fault for fault in build(run)[1])

    def test_an_empty_value_cannot_open_the_next_code_span(self, tmp_path: Path) -> None:
        """A page can report an empty font family; two bare backticks would pair with a later run and ping (F8).

        The element's own id supplies that later run, so both strings come from the live page.
        """
        entry = token_entry("font_family", "", screens=[{"title": "Overview", "count": 1, "example": "p#a``@octocat"}])
        empty_example = token_entry("font_family", "Other", screens=[{"title": "Overview", "count": 1, "example": ""}])
        comment = comment_of(token_run(tmp_path, tokens_of(entry, empty_example)))
        lines = [line for line in comment.splitlines() if line.startswith("- Font family")]
        assert len(lines) == 2
        for line in lines:
            assert "@" not in outside_code_spans(line), line
        assert "Font family `(empty)` is not in the tokens" in lines[0]

    def test_the_largest_honest_looking_section_still_fits_the_comment(self, tmp_path: Path) -> None:
        """Every reason on every kind combination plus ten maximal lines stays far under GitHub's limit (F7)."""
        kinds = ("colours", "font_families", "text_styles")
        combos = [[k for bit, k in enumerate(kinds) if mask >> bit & 1] for mask in range(1, 8)]
        gaps = [{"title": "A", "kinds": c, "reason": r} for c in combos for r in sorted(REPORT.dp.TOKEN_REASONS)]
        screens = [{"title": "`" * 79 + "x", "count": 1, "example": "`" * 59 + "x"} for _ in range(10)]
        drift = [token_entry(value="`" * 79 + "x", screens=screens, screens_left_out=999) for _ in range(200)]
        comment = comment_of(token_run(tmp_path, tokens_of(*drift, not_compared=gaps)))
        assert len(comment) <= REPORT.COMMENT_BODY_LIMIT
        assert "and 190 more in the report" in comment


def outside_code_spans(line: str) -> str:
    """Keep what GitHub would read as markup: everything outside code spans.

    A run of backticks opens a span only when a later run has exactly the same length.

    Args:
        line: One line of Markdown.

    Returns:
        The text outside the spans.
    """
    runs = list(re.finditer("`+", line))
    outside, position, index = [], 0, 0
    while index < len(runs):
        opener = runs[index]
        closer = next((j for j in range(index + 1, len(runs)) if len(runs[j].group()) == len(opener.group())), None)
        if closer is None:
            index += 1
            continue
        outside.append(line[position : opener.start()])
        position, index = runs[closer].end(), closer + 1
    return "".join(outside) + line[position:]
