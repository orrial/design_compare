"""Self-contained HTML report of the design comparison (KAN-278, epic KAN-198 A15c).

The judge (``design_compare.py``) writes, per browser project, ``<project>.fidelity.json`` and a
``summary.json``; the measuring spec writes, per project, ``<project>.measure.json`` (the box of every
region) and a PNG of the design and of the real page for each marked screen. This script turns them
into one page, ``design-report.html``, that a person opens and *sees* what differs:

* the design and the real page side by side at one scale, an overlay with a slider, and a difference view
  (KAN-281: the same two pictures blended so only what differs is bright, no list needed);
* every region that differs outlined in red and numbered on both pictures;
* the blocks no listed region covers dashed on both pictures, with the share of each side the listed regions
  cover (KAN-282);
* a numbered list of plain sentences, largest first, each naming the browsers that show it;
* the regions that match, with what was actually checked on them.

The page is built from files that pull-request code wrote and is opened by people, so every string is
escaped, ids in the markup are generated, the page makes no outside request (a Content-Security-Policy
names its one inline script by hash), pictures are checked and capped, and the file is capped. Bad *data*
makes an error block in the page and exit 2; a bad *picture* is only left out, with a note. No input at
all (the spec never ran) means no report and exit 0. See ``SYSTEM_DESIGN.md``, "A report a person can
read (KAN-278, A15c)". Standard library only::

    python3 e2e/scripts/design_compare_report.py

It logs on standard error.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import math
import re
import struct
import sys
from pathlib import Path
from typing import Any, NamedTuple

import design_plain as dp

DEFAULT_REPORT_DIR = Path("e2e/design-compare/report")
DEFAULT_MEASURE_DIR = Path("e2e/design-compare/measure")
REPORT_NAME = "design-report.html"

MAX_REPORT_BYTES = 12 * 1024 * 1024
MAX_PICTURE_BYTES = 2 * 1024 * 1024
MAX_PICTURE_SIDE = 8_000
MAX_PICTURE_PIXELS = 12_000_000
MAX_SCREENS = 50
MAX_PROJECTS = 20
MAX_DIFFERENCES = 200
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_FINDINGS = 200
BOX_LIMIT = 100_000
REASON_LIMIT = 200
OVERRUN_PX = 2

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PICTURE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png")
_DATA_PREFIX = "data:image/png;base64,"

# What the page may contain; a test parses the output and checks it against these lists.
ALLOWED_TAGS = frozenset(
    "html head meta title style script body header main section footer h1 h2 h3 p div figure figcaption img span"
    " ol ul li button input details summary strong".split()
)
ALLOWED_ATTRIBUTES = frozenset(
    "lang charset http-equiv content name class style id src alt title data-project data-mode data-in type min max"
    " value aria-label aria-pressed".split()
)

_SCRIPT = """(function () {
  document.documentElement.classList.add('js');
  document.querySelectorAll('section.screen').forEach(function (section) {
    var views = section.querySelectorAll('.view');
    var tabs = section.querySelectorAll('.tabs button');
    var items = section.querySelectorAll('.diffs li');
    function show(project) {
      views.forEach(function (view) { view.hidden = view.dataset.project !== project; });
      tabs.forEach(function (tab) { tab.setAttribute('aria-pressed', String(tab.dataset.project === project)); });
      items.forEach(function (item) {
        item.classList.toggle('dim', (item.dataset.in || '').split(' ').indexOf(project) < 0);
      });
    }
    tabs.forEach(function (tab) {
      tab.addEventListener('click', function () { show(tab.dataset.project); });
    });
    if (tabs.length) { show(tabs[0].dataset.project); }
    views.forEach(function (view) {
      var pair = view.querySelector('.pair');
      var buttons = view.querySelectorAll('.modes button');
      buttons.forEach(function (button) {
        button.addEventListener('click', function () {
          pair.dataset.mode = button.dataset.mode;
          buttons.forEach(function (other) { other.setAttribute('aria-pressed', String(other === button)); });
        });
      });
      var slider = view.querySelector('input.mix');
      slider.addEventListener('input', function () { pair.style.setProperty('--mix', slider.value / 100); });
    });
  });
})();
"""

# KAN-281: the line under each pair that explains the difference view; the stylesheet shows it only in that view.
_HOW_TO_READ = (
    '<p class="how">Dark means the same, bright means different. Doubled text or an extra edge means something sits '
    "in another place, or on one side only; font smoothing alone shows as thin edges. "
    "Where one picture is taller, the extra part is shown as it is.</p>"
)

_CSS = """
:root { color-scheme: light dark; --bg: #fff; --fg: #1b1f23; --muted: #57606a; --line: #d0d7de;
  --red: #d1242f; --card: #f6f8fa; }
@media (prefers-color-scheme: dark) { :root { --bg: #0d1117; --fg: #e6edf3; --muted: #8b949e;
  --line: #30363d; --card: #161b22; } }
body { margin: 0; background: var(--bg); color: var(--fg); font: 16px/1.5 system-ui, sans-serif; }
header, main, footer { max-width: 1200px; margin: 0 auto; padding: 0 16px; }
h1 { font-size: 1.5rem; margin: 24px 0 8px; } h2 { font-size: 1.25rem; margin: 0 0 8px;
  } h3 { font-size: 1rem; margin: 16px 0 4px; }
.lead, .note, .seen, .measured, footer { color: var(--muted); }
.screen { border: 1px solid var(--line); border-radius: 8px; padding: 16px; margin: 16px 0;
  background: var(--card); }
.verdict { font-weight: 600; margin-left: 8px; } .verdict.differs, .verdict.error { color: var(--red); }
.fault { border: 2px solid var(--red); border-radius: 8px; padding: 8px 12px; margin: 8px 0; }
.tabs, .controls { gap: 8px; margin: 8px 0; align-items: center; flex-wrap: wrap; }
.js-only { display: none; } .js .js-only { display: flex; }
button { font: inherit; padding: 2px 10px; border: 1px solid var(--line); border-radius: 6px;
  background: var(--bg); color: var(--fg); }
button[aria-pressed="true"] { border-color: var(--fg); font-weight: 600; }
.pair { display: flex; gap: 16px; align-items: flex-start; }
.pic { flex: var(--w) 1 0; min-width: 0; margin: 0; }
.frame { position: relative; width: 100%; overflow: hidden; border: 1px solid var(--line); background: #fff; }
.frame img { display: block; width: 100%; height: 100%; }
.box { position: absolute; box-sizing: border-box; border: 2px solid var(--red); pointer-events: auto; }
.box span { position: absolute; top: -1px; left: -1px; background: var(--red); color: #fff;
  font-size: 12px; padding: 0 5px; line-height: 18px; }
.pair[data-mode="overlay"], .pair[data-mode="difference"] { display: grid; }
.pair[data-mode="overlay"] .pic, .pair[data-mode="difference"] .pic {
  grid-area: 1 / 1; width: calc(var(--w) / var(--max) * 100%); }
.pair[data-mode="overlay"] .pic:nth-child(2) { opacity: var(--mix, 0.5); }
.pair[data-mode="overlay"] figcaption, .pair[data-mode="difference"] figcaption { display: none; }
.pair[data-mode="difference"] { isolation: isolate; filter: brightness(3); }
.pair[data-mode="difference"] .pic:nth-child(2) { mix-blend-mode: difference; }
.pair[data-mode="difference"] .box { display: none; }
/* KAN-282: the unlisted blocks. Dashed and muted, so they never read as the red difference outlines;
   hidden in the difference view like the boxes, for the same reason (the blend would invert them). */
.dash { position: absolute; box-sizing: border-box; border: 2px dashed var(--muted); }
.pair[data-mode="difference"] .dash { display: none; }
.blocks { margin: 8px 0; color: var(--muted); }
.how { display: none; margin: 8px 0; color: var(--muted); }
.pair[data-mode="difference"] + .how { display: block; }
.diffs li.dim { opacity: 0.45; }
.diffs li { margin: 4px 0; }
"""


class ReportFault(Exception):
    """A file the report needs is unreadable or malformed; the producer is at fault."""


class Result(NamedTuple):
    """What :func:`build` produced.

    Attributes:
        html: The page, or ``None`` when there was no input at all.
        faults: One message per piece of bad data; empty when all data was readable.
    """

    html: str | None
    faults: tuple[str, ...]


class ScreenResult(NamedTuple):
    """One screen in one project, as the judge wrote it and :mod:`design_plain` validated it.

    Attributes:
        sid: The screen id.
        title: The display title.
        verdict: ``match``, ``differs``, ``not_compared`` or ``error``.
        reason: The judge's reason for ``error`` and ``not_compared``, cut to :data:`REASON_LIMIT`.
        findings: The validated findings.
        regions: The validated regions the screen compares.
        blocks: The validated blocks record (KAN-282), or ``None`` when the screen
            carries none.
        texts: The validated one-sided texts record (KAN-284), or ``None`` when the
            screen carries none.
        navigation: The validated record of where the clicks lead (KAN-279), or ``None`` when
            the screen carries none.
    """

    sid: str
    title: str
    verdict: str
    reason: str
    findings: list[dp.Finding]
    regions: dict[str, dp.Region]
    blocks: dict[str, dp.Blocks] | None
    texts: dp.Texts | None
    navigation: dp.Navigation | None


class Picture(NamedTuple):
    """A checked picture.

    Attributes:
        path: Where it is.
        width: Its width in CSS pixels (the header's width; the capture is at CSS scale).
        height: Its height in CSS pixels.
        size: Its size in bytes.
    """

    path: Path
    width: int
    height: int
    size: int


class Pair(NamedTuple):
    """The two pictures and the region boxes of one screen in one project.

    Attributes:
        design: The design picture.
        app: The page picture.
        boxes_design: Region id to box (``x``, ``y``, ``w``, ``h``) or ``None``, design side.
        boxes_app: The same on the page.
    """

    design: Picture
    app: Picture
    boxes_design: dict[str, dict[str, float] | None]
    boxes_app: dict[str, dict[str, float] | None]


def _esc(text: object) -> str:
    """Escape a value for HTML text or a double-quoted attribute.

    Args:
        text: Any value; it is converted with ``str``.

    Returns:
        The escaped text.
    """
    return html.escape(str(text), quote=True)


def _read_json(path: Path, what: str) -> Any:
    """Read a JSON file.

    Args:
        path: The file.
        what: What it is, for the message.

    Returns:
        The parsed value.

    Raises:
        ReportFault: When it is missing, unreadable or not JSON.
    """
    try:
        if path.stat().st_size > MAX_JSON_BYTES:
            raise ReportFault(f"{what} {path.name} is too large")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise ReportFault(f"unreadable {what} {path.name}: {type(exc).__name__}") from exc


def _reason(raw: Any) -> str:
    """Shorten the judge's free-text reason.

    Args:
        raw: The parsed ``reason`` value.

    Returns:
        The reason cut to :data:`REASON_LIMIT` characters; an empty string when it is not text.
    """
    return raw[:REASON_LIMIT] if isinstance(raw, str) else ""


def _parse_screen(raw: Any) -> ScreenResult:
    """Validate one screen result of a fidelity file.

    Args:
        raw: The parsed screen result.

    Returns:
        The validated screen.

    Raises:
        dp.PlainError: When anything in it is malformed or not plain text.
    """
    if not isinstance(raw, dict):
        raise dp.PlainError("screen is not an object")
    sid = dp.plain_text(raw.get("id"), dp.NAME, "screen id")
    title = dp.parse_title(raw.get("title"))
    verdict = dp.one_of(raw.get("verdict"), ("match", "differs", "not_compared", "error"), f"screen {sid} verdict")
    regions = dp.parse_regions(raw.get("regions"))
    findings = raw.get("findings")
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        raise dp.PlainError(f"screen {sid}: findings must be a list of at most {MAX_FINDINGS}")
    parsed = [dp.parse_finding(item, regions) for item in findings]
    blocks = dp.parse_blocks(raw.get("blocks"))
    texts = dp.parse_texts(raw.get("texts"), regions)
    navigation = dp.parse_navigation(raw.get("navigation"))
    return ScreenResult(sid, title, verdict, _reason(raw.get("reason")), parsed, regions, blocks, texts, navigation)


def _load_project(report_dir: Path, project: str) -> dict[str, ScreenResult | str]:
    """Read one project's fidelity file.

    Args:
        report_dir: The judge's report folder.
        project: The validated project name.

    Returns:
        Screen id to its validated result, or to the message saying why that screen could not be read.

    Raises:
        ReportFault: When the file is missing or is not a report of this project.
    """
    body = _read_json(report_dir / f"{project}.fidelity.json", "report")
    screens = body.get("screens") if isinstance(body, dict) else None
    if not isinstance(body, dict) or body.get("project") != project or not isinstance(screens, list):
        raise ReportFault(f"{project}.fidelity.json is not a report of this project")
    out: dict[str, ScreenResult | str] = {}
    for raw in screens[: MAX_SCREENS * 2]:
        sid = raw.get("id") if isinstance(raw, dict) else None
        if not isinstance(sid, str) or not dp.NAME.fullmatch(sid):
            raise ReportFault(f"{project}.fidelity.json has a screen without a plain id")
        try:
            out[sid] = _parse_screen(raw)
        except dp.PlainError as exc:
            out[sid] = str(exc)
    return out


def _box(raw: Any, what: str) -> dict[str, float] | None:
    """Validate one measured box.

    Args:
        raw: The parsed ``box`` value (an object, or ``None`` for a region not found).
        what: Where it is, for the message.

    Returns:
        The box with float values, or ``None``.

    Raises:
        ReportFault: When a value is not a finite number within :data:`BOX_LIMIT`, or a size is negative.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ReportFault(f"{what}: box is not an object")
    box: dict[str, float] = {}
    for key in ("x", "y", "w", "h"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ReportFault(f"{what}: box {key} is not a number")
        if isinstance(value, int) and abs(value) > BOX_LIMIT:
            raise ReportFault(f"{what}: box {key} out of range")
        number = float(value)
        if not math.isfinite(number) or abs(number) > BOX_LIMIT or (key in ("w", "h") and number < 0):
            raise ReportFault(f"{what}: box {key} out of range")
        box[key] = number
    return box


def _boxes(side: Any, what: str) -> dict[str, dict[str, float] | None]:
    """Validate the region boxes of one side.

    Args:
        side: The parsed ``design`` or ``app`` object of a measured screen.
        what: Where it is, for the message.

    Returns:
        Region id to box or ``None``.

    Raises:
        ReportFault: When the side or any box is malformed.
    """
    regions = side.get("regions") if isinstance(side, dict) else None
    if not isinstance(regions, dict):
        raise ReportFault(f"{what}: no regions")
    out: dict[str, dict[str, float] | None] = {}
    for name, region in regions.items():
        if not isinstance(name, str) or not dp.NAME.fullmatch(name) or not isinstance(region, dict):
            raise ReportFault(f"{what}: a region is malformed")
        out[name] = _box(region.get("box"), f"{what} {name}")
    return out


def _check_picture(measure_dir: Path, name: Any) -> tuple[Picture | None, str]:
    """Check one picture file without reading the whole file.

    Args:
        measure_dir: The measurement folder.
        name: The file name the measurement names.

    Returns:
        The picture and an empty string, or ``None`` and the reason it is left out.
    """
    if not isinstance(name, str) or not _PICTURE_NAME.fullmatch(name):
        return None, "unusable file name"
    path = measure_dir / name
    # Opening a named pipe would block, so only a regular file is opened.
    if not path.is_file():
        return None, "file not found"
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            head = handle.read(24)
    except OSError:
        return None, "file not found"
    if size > MAX_PICTURE_BYTES:
        return None, f"too large ({size // 1024} KiB)"
    if len(head) < 24 or not head.startswith(_PNG_SIGNATURE) or head[12:16] != b"IHDR":
        return None, "not a PNG"
    width, height = struct.unpack(">II", head[16:24])
    # A small file can declare an enormous size, and the reader's browser would decode it.
    if not (0 < width <= MAX_PICTURE_SIDE and 0 < height <= MAX_PICTURE_SIDE) or width * height > MAX_PICTURE_PIXELS:
        return None, f"too large ({width} by {height} px)"
    return Picture(path, width, height, size), ""


def _pair(measure_dir: Path, entry: Any, project: str, sid: str) -> tuple[Pair | None, list[str]]:
    """Read the boxes and check the pictures of one screen in one project.

    Args:
        measure_dir: The measurement folder.
        entry: The screen's entry in the project's measurement file.
        project: The project name.
        sid: The screen id.

    Returns:
        The pair, or ``None``, and the notes about pictures that were left out.

    Raises:
        ReportFault: When the boxes are malformed.
    """
    where = f"{project} {sid}"
    if not isinstance(entry, dict):
        raise ReportFault(f"{where}: no measurement for this screen")
    boxes_design = _boxes(entry.get("design"), f"{where} design")
    boxes_app = _boxes(entry.get("app"), f"{where} page")
    images = entry.get("images") if isinstance(entry.get("images"), dict) else {}
    design, why_design = _check_picture(measure_dir, images.get("design"))
    app, why_app = _check_picture(measure_dir, images.get("app"))
    notes = [
        f"Picture left out for {dp.browser_name(project)} ({side}): {why}"
        for side, pic, why in (("design", design, why_design), ("page", app, why_app))
        if pic is None
    ]
    if design is None or app is None:
        return None, notes
    return Pair(design, app, boxes_design, boxes_app), notes


def _data_uri(picture: Picture) -> str:
    """Read a checked picture and encode it.

    Args:
        picture: The checked picture.

    Returns:
        A ``data:image/png;base64,`` URI.
    """
    return _DATA_PREFIX + base64.b64encode(picture.path.read_bytes()).decode("ascii")


def _percent(value: float, whole: float) -> str:
    """Format a share of a picture.

    Args:
        value: The part, in CSS pixels.
        whole: The picture's size, in CSS pixels.

    Returns:
        The percentage with three decimals, for example ``10.000%``.
    """
    return f"{value / whole * 100:.3f}%"


def _plural(count: int, word: str) -> str:
    """Write a count with its noun.

    Args:
        count: The number.
        word: The singular noun.

    Returns:
        ``1 word`` or ``N words``.
    """
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _names(projects: list[str]) -> str:
    """Write browser names for a sentence.

    Args:
        projects: Project names.

    Returns:
        Display names joined as a sentence.
    """
    return dp.join_words([dp.browser_name(p) for p in projects])


class Screen:
    """Everything the page says about one screen, gathered across the browsers."""

    def __init__(self, sid: str, results: dict[str, ScreenResult | str]) -> None:
        """Gather a screen.

        Args:
            sid: The screen id.
            results: Project name to its validated result, or to the message saying why it could not be read.
        """
        self.sid = sid
        ok = {p: r for p, r in results.items() if isinstance(r, ScreenResult)}
        first = next(iter(ok.values()), None)
        self.title = first.title if first else sid.replace("_", " ")
        self.compared = [p for p, r in ok.items() if r.verdict in ("match", "differs")]
        self.differing = [p for p, r in ok.items() if r.verdict == "differs"]
        self.errors = {p: r.reason or "no reason given" for p, r in ok.items() if r.verdict == "error"}
        self.not_compared = {p: r.reason or "no reason given" for p, r in ok.items() if r.verdict == "not_compared"}
        self.unreadable = {p: m for p, m in results.items() if isinstance(m, str)}
        self.verdict = dp.worst_verdict([r.verdict for r in ok.values()])
        if self.unreadable:
            self.verdict = "error"
        self.differences = dp.fold({p: ok[p].findings for p in self.compared})
        # Only a browser that was compared can say a region matches; an error or a phone says nothing.
        measured = [ok[p] for p in self.compared]
        shown = {f.region for r in measured for f in r.findings}
        regions = measured[0].regions if measured else {}
        self.regions = regions
        self.matches = [(r.label, r.checked) for name, r in regions.items() if name not in shown]
        # The blocks no listed region covers (KAN-282), per browser that carried a record.
        self.blocks = {p: r.blocks for p, r in ok.items() if r.blocks is not None}
        # How much of the screen was measured (KAN-332), folded over the compared browsers that carried a record.
        self.measured = dp.fold_measured(
            [ok[p].blocks for p in self.compared if ok[p].blocks is not None],
            [ok[p].texts for p in self.compared if ok[p].texts is not None],
        )
        # Each compared browser's own findings (KAN-284): the "other browsers" sentences must know whether a
        # browser compared a region, which a missing finding answers and their absence cannot.
        self.findings = {p: ok[p].findings for p in self.compared}
        # The first compared browser's texts record (KAN-284) stands for the screen.
        self.texts = next((ok[p].texts for p in self.compared if ok[p].texts is not None), None)
        # Where clicks lead (KAN-279) does not depend on the engine, so the first compared browser's record stands too.
        self.navigation = next((ok[p].navigation for p in self.compared if ok[p].navigation is not None), None)
        self.pairs: dict[str, Pair] = {}
        self.notes: list[str] = []


def _outline(box: dict[str, float], picture: Picture, numbers: list[int], tooltip: str) -> tuple[str, bool]:
    """Build one red outline on a picture.

    Args:
        box: The region's box in CSS pixels.
        picture: The picture it sits on.
        numbers: The numbers of the differences on this region.
        tooltip: The region's sentences.

    Returns:
        The markup and whether the box reaches more than :data:`OVERRUN_PX` past the picture.
    """
    style = (
        f"left:{_percent(box['x'], picture.width)};top:{_percent(box['y'], picture.height)};"
        f"width:{_percent(box['w'], picture.width)};height:{_percent(box['h'], picture.height)}"
    )
    over = box["x"] + box["w"] > picture.width + OVERRUN_PX or box["y"] + box["h"] > picture.height + OVERRUN_PX
    label = ", ".join(str(n) for n in numbers)
    return f'<div class="box" style="{style}" title="{_esc(tooltip)}"><span>{_esc(label)}</span></div>', over


def _dash(box: dict[str, float], picture: Picture) -> tuple[str, bool]:
    """Build one dashed outline for an unlisted block.

    The look is deliberately different from a red difference outline: a muted dashed
    border, no number and no tooltip — the line under the pictures says what it means.

    Args:
        box: The block's box in CSS pixels.
        picture: The picture it sits on.

    Returns:
        The markup and whether the box reaches more than :data:`OVERRUN_PX` past the picture.
    """
    style = (
        f"left:{_percent(box['x'], picture.width)};top:{_percent(box['y'], picture.height)};"
        f"width:{_percent(box['w'], picture.width)};height:{_percent(box['h'], picture.height)}"
    )
    over = box["x"] + box["w"] > picture.width + OVERRUN_PX or box["y"] + box["h"] > picture.height + OVERRUN_PX
    return f'<div class="dash" style="{style}"></div>', over


def _figure(
    caption: str,
    alt: str,
    picture: Picture,
    uri: str,
    boxes: dict[str, dict[str, float] | None],
    regions: dict[str, list[int]],
    sentences: dict[str, str],
    dashes: list[dict[str, float]],
) -> tuple[str, bool]:
    """Build one picture with its outlines.

    Args:
        caption: ``Design`` or ``Real page``.
        alt: The picture's text alternative.
        picture: The checked picture.
        uri: Its data URI.
        boxes: Region id to box on this side.
        regions: Region id to the numbers of the differences this browser shows on it.
        sentences: Region id to its sentences joined for the tooltip.
        dashes: This side's unlisted blocks (KAN-282).

    Returns:
        The markup and whether any outline overruns the picture.
    """
    outlines, over = [], False
    for name, numbers in regions.items():
        box = boxes.get(name)
        if box is None:
            continue
        markup, past = _outline(box, picture, numbers, sentences[name])
        outlines.append(markup)
        over = over or past
    for box in dashes:
        markup, past = _dash(box, picture)
        outlines.append(markup)
        over = over or past
    markup = (
        f'<figure class="pic" style="--w:{picture.width}"><figcaption>{_esc(caption)}</figcaption>'
        f'<div class="frame" style="aspect-ratio:{picture.width}/{picture.height}">'
        f'<img src="{uri}" alt="{_esc(alt)}">{"".join(outlines)}</div></figure>'
    )
    return markup, over


def _view(screen: Screen, project: str, pair: Pair, uris: tuple[str, str]) -> str:
    """Build one browser's view of a screen: controls, both pictures, outlines.

    Args:
        screen: The screen.
        project: The browser project.
        pair: Its checked pictures and boxes.
        uris: The data URIs of the design and the page picture.

    Returns:
        The markup.
    """
    regions: dict[str, list[int]] = {}
    sentences: dict[str, list[str]] = {}
    for number, difference in enumerate(screen.differences[:MAX_DIFFERENCES], start=1):
        if project in difference.projects:
            regions.setdefault(difference.region, []).append(number)
            sentences.setdefault(difference.region, []).append(difference.text)
    joined = {name: "; ".join(items) for name, items in sentences.items()}
    # This browser's unlisted blocks (KAN-282); a project without a record says nothing.
    record = screen.blocks.get(project)
    dashes_d = [] if record is None else record["design"].unlisted
    dashes_a = [] if record is None else record["app"].unlisted
    design, over_d = _figure(
        "Design", "The Claude Design export", pair.design, uris[0], pair.boxes_design, regions, joined, dashes_d
    )
    page, over_a = _figure("Real page", "The real page", pair.app, uris[1], pair.boxes_app, regions, joined, dashes_a)
    wide = max(pair.design.width, pair.app.width)
    note = ""
    if over_d or over_a:
        note = '<p class="note">The pictures do not line up with the measured boxes; outlines may be off.</p>'
    controls = (
        '<div class="controls js-only"><span class="modes">'
        '<button type="button" data-mode="side" aria-pressed="true">Side by side</button>'
        '<button type="button" data-mode="overlay" aria-pressed="false">Overlay</button>'
        '<button type="button" data-mode="difference" aria-pressed="false">Difference</button></span>'
        '<input type="range" class="mix" min="0" max="100" value="50"'
        ' aria-label="Show more of the design or of the page">'
        "</div>"
    )
    # The line sits after the reading line: that line's Difference-view visibility is a sibling selector.
    line = "" if record is None else f'<p class="blocks">{_esc(dp.blocks_report_line(record))}</p>'
    return (
        f'<div class="view" data-project="{_esc(project)}">{controls}{note}'
        f'<div class="pair" data-mode="side" style="--max:{wide}">{design}{page}</div>{_HOW_TO_READ}{line}</div>'
    )


def _compared_here(screen: Screen, project: str, difference: dp.Difference) -> bool:
    """Tell whether this browser actually compared the difference's region (KAN-284).

    A browser whose findings hold a ``missing`` finding for the region compared nothing about it — the
    judge writes exactly one ``missing`` finding for an absent region and nothing else for it. And a
    browser whose findings hold one for the anchor of a relative position had that position skipped (the
    x and y axes are only measured from the anchor's corner). The readers do not re-enforce the judge's
    shape, so a malformed producer writing a ``missing`` finding beside real findings only under-names
    browsers here, which is the safe direction.

    Args:
        screen: The screen.
        project: The browser project.
        difference: The difference being listed.

    Returns:
        ``True`` when the browser compared the region.
    """
    findings = screen.findings.get(project, ())
    missing = {finding.region for finding in findings if finding.kind == "missing"}
    if difference.region in missing:
        return False
    return difference.anchor is None or difference.anchor not in missing


def _others(screen: Screen, difference: dp.Difference) -> list[str]:
    """Say what the browsers that do not show a difference do show.

    A browser may be within the allowed difference, or may show the same kind of gap at another size
    (a sibling difference with the same key); only the first is "within", so the second must not be
    called that. A browser that never compared the region (KAN-284) is named for its own difference —
    the missing region's — and not for this one: "within" would vouch for a comparison that never happened.

    Args:
        screen: The screen.
        difference: The difference being listed.

    Returns:
        Zero, one or two sentences.
    """
    siblings = [
        (number, other)
        for number, other in enumerate(screen.differences[:MAX_DIFFERENCES], start=1)
        if other is not difference and other.key == difference.key
    ]
    within, different, numbers = [], [], set()
    for project in screen.compared:
        if project in difference.projects or not _compared_here(screen, project, difference):
            continue
        shown = [number for number, other in siblings if project in other.projects]
        if shown:
            different.append(project)
            numbers.update(shown)
        else:
            within.append(project)
    # A count has no tolerance, so it is told in counting words (KAN-283), never as "within the allowed difference".
    counting = difference.kind == "count"
    facts = []
    if within:
        said = "Same number of items in" if counting else "Within the allowed difference in"
        facts.append(f"{said} {_names(within)}.")
    if different:
        verb = "shows" if len(different) == 1 else "show"
        see = ", ".join(str(n) for n in sorted(numbers))
        what = "another number of items" if counting else "it at a different size"
        facts.append(f"{_names(different)} {verb} {what} (see {see}).")
    return facts


def _texts_html(screen: Screen) -> str:
    """Build the per-screen list of the texts found on one side only (KAN-284).

    The record is the first compared browser's. A shown entry the display gate refuses is moved into the
    hidden count — counted, never printed. The list stays per-screen markup on purpose: it is part of the
    pictureless base render the size budget already counts, which a per-view element would not be.

    Args:
        screen: The screen.

    Returns:
        The markup, or an empty string when the record has nothing to state.
    """
    texts = screen.texts
    if texts is None:
        return ""
    shown_d = [entry for entry in texts.design if dp.text_shown(entry.text)]
    shown_a = [entry for entry in texts.app if dp.text_shown(entry.text)]
    hidden_d = texts.design_hidden + (len(texts.design) - len(shown_d))
    hidden_a = texts.app_hidden + (len(texts.app) - len(shown_a))

    # Each entry is the region's display label looked up from the validated regions, then the quoted text.
    def items(entries: list[dp.TextEntry]) -> str:
        """Write the shown entries of one side, escaped."""
        said = []
        for entry in entries:
            label = f"{_esc(screen.regions[entry.region].label)}: " if entry.region else ""
            said.append(f'{label}&quot;{_esc(entry.text)}&quot;')
        return dp.join_words(said)

    lines = []
    if shown_d:
        lines.append(f"<li>Only in the design: {items(shown_d)}</li>")
    if shown_a:
        lines.append(f"<li>Only on the page: {items(shown_a)}</li>")
    note = dp.texts_hidden_words(len(shown_d) + len(shown_a), hidden_d + hidden_a)
    more = []
    if texts.app_truncated:
        more.append(f"{texts.app_truncated} more on the page")
    if texts.design_truncated:
        more.append(f"{texts.design_truncated} more in the design")
    if note and more:
        note = f"{note} ({join_more(more)})."
    elif note:
        note = f"{note}."
    elif more:
        note = f"({join_more(more)})."
    if not lines and not note:
        return ""
    markup = "<h3>Texts on one side only</h3>"
    if lines:
        markup += f'<ul class="texts">{"".join(lines)}</ul>'
    if note:
        markup += f'<p class="note">{_esc(note)}</p>'
    return markup


def _navigation_html(screen: Screen) -> str:
    """Build the per-screen list of where the clicks lead (KAN-279).

    The record is the first compared browser's. An entry whose label the display gate refuses is moved
    into the hidden count — counted, never printed — together with what the judge's cap dropped. The list is
    per-screen markup, like the texts list, so the size budget already counts it.

    Args:
        screen: The screen.

    Returns:
        The markup, or an empty string when the record has nothing to state.
    """
    record = screen.navigation
    if record is None:
        return ""
    shown = [entry for entry in record.items if dp.nav_shown(entry)]
    hidden = record.more + len(record.items) - len(shown)
    differences = [entry for entry in shown if entry.result != "same"]
    matches = dp.nav_matches_line([entry.label for entry in shown if entry.result == "same"])
    note = dp.nav_hidden_words(len(shown), hidden)
    more = []
    if record.app_truncated:
        more.append(f"{record.app_truncated} more on the page")
    if record.design_truncated:
        more.append(f"{record.design_truncated} more in the design")
    if note and more:
        note = f"{note} ({join_more(more)})."
    elif note:
        note = f"{note}."
    elif more:
        note = f"({join_more(more)})."
    if not (differences or matches or note):
        return ""
    markup = "<h3>Where clicks lead</h3>"
    if differences:
        lines = "".join(f"<li>{_esc(dp.nav_sentence(entry))}</li>" for entry in differences)
        markup += f'<ul class="clicks">{lines}</ul>'
    for sentence in (matches, note):
        if sentence:
            markup += f'<p class="note">{_esc(sentence)}</p>'
    return markup


def join_more(parts: list[str]) -> str:
    """Join the truncation parts the way a sentence does, with the shared verb.

    Args:
        parts: The per-side parts, at least one, for example ``3 more in the design``.

    Returns:
        ``3 more in the design were not collected`` for one part, joined with and for several.
    """
    return f"{dp.join_words(parts)} were not collected"


def _render_screen(screen: Screen, index: int, uris: dict[tuple[str, str], tuple[str, str]], dropped: list[str]) -> str:
    """Build the section for one screen.

    Args:
        screen: The screen.
        index: Its position, used for the generated element id.
        uris: ``(project, screen id)`` to the data URIs of the pictures that are included.
        dropped: Project names whose pictures were left out for size, to be named in a note.

    Returns:
        The markup.
    """
    count = len(screen.differences)
    if screen.verdict == "error":
        heading = (
            "error",
            "Could not be compared"
            + (
                f" in {_names(list(screen.errors) + list(screen.unreadable))}"
                if screen.errors or screen.unreadable
                else ""
            ),
        )
    elif screen.verdict == "differs":
        heading = ("differs", f"{_plural(count, 'difference')} in {_names(screen.differing)}")
    elif screen.verdict == "match":
        # Only the listed regions were compared, so a match is never worded as the whole page matching (KAN-332).
        heading = ("match", f"No differences in the measured part in {_names(screen.compared)}")
    else:
        heading = ("", "Not compared")
    notes: list[str] = []
    for reasons, label in ((screen.errors, "Could not be compared in"), (screen.not_compared, "Not compared in")):
        for reason in dict.fromkeys(reasons.values()):
            who = [p for p, r in reasons.items() if r == reason]
            notes.append(f"{label} {_names(who)}: {reason}")
    notes += [
        f"Could not read the {dp.browser_name(p)} result for this screen: {m}" for p, m in screen.unreadable.items()
    ]
    notes += screen.notes
    if dropped:
        notes.append(f"Pictures for {_names(dropped)} left out to keep the report small.")
    parts = [
        f'<section class="screen" id="screen-{index}">',
        f'<h2>{_esc(screen.title)} <span class="verdict {heading[0]}">{_esc(heading[1])}</span></h2>',
    ]
    parts += [f'<p class="note{" fault" if n.startswith("Could not read") else ""}">{_esc(n)}</p>' for n in notes]
    if screen.measured is not None:
        parts.append(f'<p class="measured">{_esc(dp.measured_sentence(screen.measured))}</p>')

    included = [p for p in sorted(screen.pairs) if (p, screen.sid) in uris]
    if len(included) > 1:
        buttons = "".join(
            f'<button type="button" data-project="{_esc(p)}" aria-pressed="false">{_esc(dp.browser_name(p))}</button>'
            for p in included
        )
        parts.append(f'<div class="tabs js-only">{buttons}</div>')
    parts += [_view(screen, p, screen.pairs[p], uris[(p, screen.sid)]) for p in included]

    if screen.differences:
        items = []
        for difference in screen.differences[:MAX_DIFFERENCES]:
            facts = [f"Seen in {_names(list(difference.projects))}."]
            facts += _others(screen, difference)
            if screen.errors:
                facts.append(f"Could not be compared in {_names(list(screen.errors))}.")
            items.append(
                f'<li data-in="{_esc(" ".join(difference.projects))}"><span>{_esc(difference.text)}</span> '
                f'<span class="seen">{_esc(" ".join(facts))}</span></li>'
            )
        parts.append(f'<h3>What differs, largest first</h3><ol class="diffs">{"".join(items)}</ol>')
        if count > MAX_DIFFERENCES:
            parts.append(f'<p class="note">and {count - MAX_DIFFERENCES} more not shown</p>')
    texts_html = _texts_html(screen)
    if texts_html:
        parts.append(texts_html)
    navigation_html = _navigation_html(screen)
    if navigation_html:
        parts.append(navigation_html)
    if screen.matches:
        rows = []
        for label, checked in screen.matches:
            unchecked = [w for w in dp.CHECKED_WORDS if w not in checked]
            said = f"checked: {dp.join_words(list(checked))}" if checked else "nothing is checked"
            if unchecked and checked:
                said += f"; not checked: {dp.join_words(unchecked)}"
            rows.append(f"<li>{_esc(label)}: <span>{_esc(said)}</span></li>")
        parts.append(f'<h3>Matches the design</h3><ul class="matches">{"".join(rows)}</ul>')
    parts.append("</section>")
    return "".join(parts)


class Model:
    """The parsed input of a run, before any picture is embedded."""

    def __init__(self) -> None:
        """Start empty."""
        self.faults: list[str] = []
        self.project_faults: dict[str, str] = {}
        self.projects: list[str] = []
        self.missing: list[str] = []
        self.screens: list[Screen] = []
        self.hidden_screens = 0
        self.candidates: list[tuple[str, str]] = []


def _parse_summary(report_dir: Path, model: Model) -> bool:
    """Read ``summary.json`` and fill the project lists.

    Args:
        report_dir: The judge's report folder.
        model: The model to fill.

    Returns:
        ``False`` when there is no input at all (no summary, or the run measured nothing).
    """
    path = report_dir / "summary.json"
    if not path.is_file():
        return False
    try:
        summary = _read_json(path, "summary")
    except ReportFault as exc:
        model.faults.append(str(exc))
        return True
    if not isinstance(summary, dict):
        model.faults.append("summary.json is not an object")
        return True
    if summary.get("measure_dir_found") is False or summary.get("projects") == []:
        return False
    names = summary.get("projects")
    if not isinstance(names, list) or len(names) > MAX_PROJECTS:
        model.faults.append(f"summary.json: projects must be a list of at most {MAX_PROJECTS}")
        return True
    for name in names:
        if isinstance(name, str) and dp.NAME.fullmatch(name):
            model.projects.append(name)
        else:
            model.faults.append("summary.json names a project that is not a plain name")
    absent = summary.get("projects_missing")
    if isinstance(absent, list):
        model.missing = [n for n in absent[:MAX_PROJECTS] if isinstance(n, str) and dp.NAME.fullmatch(n)]
    return True


def _parse_run(report_dir: Path, measure_dir: Path) -> Model | None:
    """Read the judge's reports and the measurements, without embedding any picture yet.

    Args:
        report_dir: The judge's report folder.
        measure_dir: The measurement folder.

    Returns:
        The model, or ``None`` when there is no input at all.
    """
    model = Model()
    if not _parse_summary(report_dir, model):
        return None

    loaded: dict[str, dict[str, ScreenResult | str]] = {}
    for project in model.projects:
        try:
            loaded[project] = _load_project(report_dir, project)
        except ReportFault as exc:
            model.faults.append(str(exc))
            loaded[project] = {}
            model.project_faults[project] = f"Could not read the {dp.browser_name(project)} result: {exc}"
    order: list[str] = []
    for project in model.projects:
        for sid in loaded[project]:
            if sid not in order:
                order.append(sid)
    model.hidden_screens = max(0, len(order) - MAX_SCREENS)

    measures: dict[str, dict[str, Any]] = {}
    for project in model.projects:
        try:
            body = _read_json(measure_dir / f"{project}.measure.json", "measurement")
            screens = body.get("screens") if isinstance(body, dict) else None
            if not isinstance(screens, list):
                raise ReportFault(f"{project}.measure.json has no screens")
            measures[project] = {s["id"]: s for s in screens if isinstance(s, dict) and isinstance(s.get("id"), str)}
        except ReportFault:
            measures[project] = {}

    for sid in order[:MAX_SCREENS]:
        results = {p: loaded[p][sid] for p in model.projects if sid in loaded[p]}
        for project, result in results.items():
            if isinstance(result, str):
                model.faults.append(f"{project} {sid}: {result}")
        screen = Screen(sid, results)
        for project in screen.compared:
            try:
                pair, notes = _pair(measure_dir, measures[project].get(sid), project, sid)
            except ReportFault as exc:
                model.faults.append(str(exc))
                screen.unreadable[project] = str(exc)
                screen.verdict = "error"
                continue
            screen.notes += notes
            if pair is not None:
                screen.pairs[project] = pair
                model.candidates.append((project, sid))
        model.screens.append(screen)
    return model


def _render(model: Model, uris: dict[tuple[str, str], tuple[str, str]], dropped: dict[str, list[str]]) -> str:
    """Build the whole page.

    Args:
        model: The parsed run.
        uris: ``(project, screen id)`` to the data URIs of the included pictures.
        dropped: Screen id to the projects whose pictures were left out for size.

    Returns:
        The page, starting with the doctype.
    """
    policy = (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{base64.b64encode(hashlib.sha256(_SCRIPT.encode('utf-8')).digest()).decode('ascii')}'; "
        "base-uri 'none'; form-action 'none'"
    )
    differing = sum(1 for s in model.screens if s.verdict == "differs")
    lead = (
        f"{_plural(sum(1 for s in model.screens if s.compared), 'screen')} compared with the Claude Design exports; "
        f"{differing} with differences. Red outlines mark where the real page differs; the numbers match the list "
        "under the pictures. A screen with no differences is only as good as the part that is measured; each screen "
        "says how much that is. This report is advisory: nothing here blocks a pull request."
    )
    top = []
    if model.missing:
        top.append(f"No measurement from {_names(model.missing)}.")
    top += list(model.project_faults.values())
    top += [f for f in model.faults if f.startswith(("summary.json", "unreadable"))]
    sections = [_render_screen(s, i, uris, dropped.get(s.sid, [])) for i, s in enumerate(model.screens, start=1)]
    more = (
        f'<p class="note">and {_plural(model.hidden_screens, "more screen")} not shown</p>'
        if model.hidden_screens
        else ""
    )
    note_html = "".join(f'<p class="note fault">{_esc(t)}</p>' for t in top)
    return (
        "<!doctype html>\n"
        f'<html lang="en"><head><meta http-equiv="Content-Security-Policy" content="{_esc(policy)}">'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Design comparison report</title><style>{_CSS}</style></head><body>"
        "<header><h1>How the real pages compare with the Claude Design exports</h1>"
        f'<p class="lead">{_esc(lead)}</p>{note_html}</header>'
        f"<main>{''.join(sections)}{more}</main>"
        "<footer><p>Built from the design comparison's own measurements.</p></footer>"
        f"<script>{_SCRIPT}</script></body></html>\n"
    )


def build(report_dir: Path, measure_dir: Path, *, max_bytes: int = MAX_REPORT_BYTES) -> Result:
    """Build the report from the judge's reports and the measurements.

    Args:
        report_dir: The judge's report folder (``summary.json`` and ``<project>.fidelity.json``).
        measure_dir: The measurement folder (``<project>.measure.json`` and the PNGs).
        max_bytes: The size cap for the page. Pictures are added project by project, in the order the
            summary lists them, until the cap; the rest are left out and named in a note.

    Returns:
        The page and the faults found; the page is ``None`` when there was no input at all.
    """
    model = _parse_run(report_dir, measure_dir)
    if model is None:
        return Result(None, ())

    # Reserve the room the page needs without pictures, then add pictures while they fit.
    base = len(_render(model, {}, {}).encode("utf-8"))
    budget = max_bytes - base - 1_000
    chosen: list[tuple[str, str]] = []
    dropped: dict[str, list[str]] = {}
    ordered = sorted(model.candidates, key=lambda c: (model.projects.index(c[0]), c[1]))
    by_sid = {s.sid: s for s in model.screens}
    for project, sid in ordered:
        pair = by_sid[sid].pairs[project]
        # The dashed outlines and the line are part of a view's cost: without them the estimate runs low and
        # views get dropped for a size the page never reached.
        record = by_sid[sid].blocks.get(project)
        dashes = 0 if record is None else len(record["app"].unlisted) + len(record["design"].unlisted)
        cost = sum(4 * ((p.size + 2) // 3) + len(_DATA_PREFIX) for p in (pair.design, pair.app))
        cost += 600 + 160 * dashes + 200
        if cost <= budget:
            budget -= cost
            chosen.append((project, sid))
        else:
            dropped.setdefault(sid, []).append(project)

    cache: dict[tuple[str, str], tuple[str, str]] = {}
    page = ""
    while True:
        for key in chosen:
            if key not in cache:
                pair = by_sid[key[1]].pairs[key[0]]
                cache[key] = (_data_uri(pair.design), _data_uri(pair.app))
        page = _render(model, {k: cache[k] for k in chosen}, dropped)
        if len(page.encode("utf-8")) <= max_bytes or not chosen:
            break
        # The estimate was a little low: drop the last picture pair and try again.
        lost = chosen.pop()
        dropped.setdefault(lost[1], []).append(lost[0])
    faults = list(model.faults)
    if len(page.encode("utf-8")) > max_bytes:
        faults.append("the report is over its size cap even without pictures")
    return Result(page, tuple(faults))


def run(report_dir: Path, measure_dir: Path, out: Path, max_bytes: int = MAX_REPORT_BYTES) -> int:
    """Build the report and write it.

    Args:
        report_dir: The judge's report folder.
        measure_dir: The measurement folder.
        out: Where to write the page.
        max_bytes: The size cap for the page.

    Returns:
        0 when done (including "no input, nothing written"), 2 when bad data was found; the page is
        still written in that case, with the bad parts shown as error blocks.
    """
    result = build(report_dir, measure_dir, max_bytes=max_bytes)
    # A report left by an earlier run must never stand in for this run's result.
    if result.html is None:
        out.unlink(missing_ok=True)
        print("design_compare_report: no design-comparison input, no report written", file=sys.stderr)
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result.html, encoding="utf-8", newline="\n")
    for fault in result.faults:
        print(f"design_compare_report: {fault}", file=sys.stderr)
    print(f"design_compare_report: wrote {out} ({len(result.html.encode('utf-8')) // 1024} KiB)", file=sys.stderr)
    return 2 if result.faults else 0


def main(argv: list[str] | None = None) -> int:
    """Run the builder from the command line.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.

    Returns:
        0 when done, 2 when bad data was found.
    """
    parser = argparse.ArgumentParser(description="Build the readable design-comparison report.")
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR, help="the judge's report folder")
    parser.add_argument("--measure-dir", type=Path, default=DEFAULT_MEASURE_DIR, help="the measurement folder")
    parser.add_argument("--out", type=Path, help=f"the page to write (default: {REPORT_NAME} in the report folder)")
    parser.add_argument("--max-bytes", type=int, default=MAX_REPORT_BYTES, help="size cap for the page")
    args = parser.parse_args(argv)
    return run(args.report_dir, args.measure_dir, args.out or args.report_dir / REPORT_NAME, args.max_bytes)


if __name__ == "__main__":
    sys.exit(main())
