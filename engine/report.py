"""The engine's report and comment builders (DC-16, R-D3, R-D4).

Turns the run's records into the two things a person reads:
``design-report.html`` — the predecessor's report shape (per screen
and browser: side-by-side, slider and difference views over the two
pictures, red numbered outlines, plain sentences, the ``Measured:``
coverage sentence) — and ``comment.md``, rendered by the same plain
layer from the same parsed model so the two cannot disagree, capped
under GitHub's comment body limit, and opening with the machine
marker by which the receiver finds and updates its comment in place.

Inputs: the measure files (``<browser>.measure.json``, parsed through
:mod:`plain`) and the judge's single ``fidelity.json`` contract
(screen results per browser, convergence, staleness; see
``docs/fidelity-schema.md``). The module is
stdlib-only and talks to nothing: every string it renders is escaped
untrusted text (screen titles, and staleness page titles explicitly —
a removed page's title comes from the recorded manifest and never
passed the title rule).

This file is the predecessor's ``design_compare_report.py`` adapted,
not rewritten: the record addressing changed (a screen is addressed by
title and state, no id), the sentences come from :mod:`plain`, the
convergence status and the staleness joined, and the clean-screen
wording is R-D1's. Design record: ``docs/SYSTEM_DESIGN-design-compare.md``,
section "M4b"; requirements
``.requirements/20261130T211834Z_m4b_report_comment/REQUIREMENTS.md``.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import math
import re
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import judge
import plain as dp
import tokens

REPORT_NAME = "design-report.html"

#: The comment file's name (DC-16, F5); the receiver reads this exact
#: member from the ``design-compare-comment`` artifact.
COMMENT_NAME = "comment.md"

MAX_REPORT_BYTES = 12 * 1024 * 1024
MAX_PICTURE_BYTES = 2 * 1024 * 1024
MAX_PICTURE_SIDE = 8_000
MAX_PICTURE_PIXELS = 12_000_000
MAX_SCREENS = 50
MAX_PROJECTS = 20
MAX_DIFFERENCES = 200
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_FINDINGS = 200
MAX_STALENESS = 50
BOX_LIMIT = 100_000
REASON_LIMIT = 200
OVERRUN_PX = 2

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: The safe name a capture file may carry; the producer was held to the
#: same pattern at capture time (the measuring stage's contract), and a
#: name outside it is refused here rather than trusted.
PICTURE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png")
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

# The line under each pair that explains the difference view; the stylesheet shows it only in that view.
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
.screen, .tokens { border: 1px solid var(--line); border-radius: 8px; padding: 16px; margin: 16px 0;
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
/* The unlisted blocks. Dashed and muted, so they never read as the red difference outlines;
   hidden in the difference view like the boxes, for the same reason (the blend would invert them). */
.dash { position: absolute; box-sizing: border-box; border: 2px dashed var(--muted); }
.pair[data-mode="difference"] .dash { display: none; }
.blocks { margin: 8px 0; color: var(--muted); }
.how { display: none; margin: 8px 0; color: var(--muted); }
.pair[data-mode="difference"] + .how { display: block; }
.diffs li.dim { opacity: 0.45; }
.diffs li { margin: 4px 0; }
"""

#: The machine marker (R-D4): the hidden HTML comment naming the
#: installation, repository and pull request the comment belongs to.
#: Kept byte-equal to ``app/receiver/contract.py``'s template by the
#: L2 contract test (``tests/unit/test_engine_report.py``) — the two
#: services cannot import each other, so the pin is the seam.
_MARKER_TEMPLATE = (
    "<!-- design-compare verdict: installation={installation_id}"
    " repository={repository}"
    " pull_request={pull_request_number} -->"
)

#: GitHub's pull-request comment body limit, in characters. The
#: receiver refuses a longer body and posts its fallback line instead,
#: so the comment builder must always stay under it. Kept byte-equal
#: to the receiver's ``COMMENT_BODY_LIMIT`` by contract test (the
#: ``CONFIG_FILENAME`` precedent: re-declared, pinned, not imported).
COMMENT_BODY_LIMIT = 65536


def marker(installation_id: str, repository: str, pull_request_number: str) -> str:
    """Build the machine marker for one pull request.

    Args:
        installation_id: The app installation's id, as the workflow's
            ``installation_id`` input spells it.
        repository: The repository as ``owner/repo``.
        pull_request_number: The pull request's number.

    Returns:
        The exact marker string; an HTML comment invisible in the
        rendered comment, one line, single spaces, no trailing text.
    """
    return _MARKER_TEMPLATE.format(
        installation_id=installation_id,
        repository=repository,
        pull_request_number=pull_request_number,
    )


class ReportFault(Exception):
    """A file the report needs is unreadable or malformed; the producer is at fault."""


class Result(NamedTuple):
    """What :func:`build_outputs` produced.

    Attributes:
        html: The page, or ``None`` when there was no input at all (no
            ``fidelity.json`` — the judge failed, and the run must say so).
        faults: One message per piece of bad data; empty when all data
            was readable.
        comment: The ``comment.md`` body; empty only when there was no input.
    """

    html: str | None
    faults: tuple[str, ...]
    comment: str = ""


def _encodable(text: str) -> str:
    """Replace what UTF-8 cannot carry (a lone surrogate from a JSON escape), so writing never fails.

    Args:
        text: The text.

    Returns:
        The text, safe to encode.
    """
    return text.encode("utf-8", "replace").decode("utf-8")


#: The place inside each text GitHub links by itself where a break stops it:
#: after the colon of ``scheme://``, after ``www``, after ``#`` or ``GH-``
#: before a number, and before the hyphen of an advisory id. Letters in any case.
_AUTOLINK = re.compile(r":(?=//)|www(?=\.)|#(?=\d)|gh-(?=\d)|cve(?=-\d)|ghsa(?=-)", re.IGNORECASE)


def _md(text: object) -> str:
    """Escape a value for Markdown text (F3, DC-14's obligation).

    The comment is posted verbatim by the receiver, so a planted title must
    not carry raw HTML, a link or a mention. ``<``, ``>`` and ``&`` become
    entities, and backslashes, backticks and square brackets are
    backslash-escaped. A zero-width space follows every ``@``: GitHub looks
    for mentions after Markdown has removed backslashes, so escaping ``@``
    would still notify. GitHub also links some text with no Markdown at all
    (web addresses, issue references, advisory ids), so a zero-width space
    goes inside each such trigger (DC-32). All of these render as the same
    characters. Composed lines never let a title lead the line, so no heading
    or list marker can be injected; a title's own ``*`` or ``_`` may bend the
    emphasis of its one line, and a commit id still links, both stated limits.

    Args:
        text: Any value; it is converted with ``str``.

    Returns:
        The escaped text.
    """
    escaped = re.sub(r"([\\`\[\]])", r"\\\1", html.escape(judge._shown_title(str(text)), quote=False))
    return _AUTOLINK.sub("\\g<0>\u200b", escaped.replace("@", "@\u200b"))


def _quote(line: str) -> str:
    """Wrap a run's printed line in a code span, byte for byte.

    The comment must carry the line exactly as the run printed it (F7), yet
    it holds raw page titles from the export. Inside a code span GitHub
    neither mentions, links nor renders markup.

    Args:
        line: The printed line.

    Returns:
        The line inside a backtick fence longer than any run of backticks in it.
    """
    # A line break would end the span; the judge cleans its lines, a tampered record is cleaned here.
    # Nothing between two fences is no span at all, and its backticks would pair with later ones.
    line = judge._shown_title(line) or " "
    fence = "`" * (max((len(run) for run in re.findall("`+", line)), default=0) + 1)
    # CommonMark strips one space of padding, which keeps an edge backtick out of the fence.
    pad = " " if line.startswith("`") or line.endswith("`") else ""
    return f"{fence}{pad}{line}{pad}{fence}"


def _size(lines: list[str]) -> int:
    """Count the characters some comment lines take, newlines included.

    Args:
        lines: The lines.

    Returns:
        The total.
    """
    return sum(len(line) + 1 for line in lines)


class ScreenResult(NamedTuple):
    """One screen in one browser, as the judge wrote it and :mod:`plain` validated it.

    Attributes:
        title: The display title.
        state: The screen's state steps, when the map screen has them.
        verdict: ``match``, ``differs``, ``not_compared`` or ``error``.
        reason: The judge's reason for ``error`` and ``not_compared``, cut to
            :data:`REASON_LIMIT`.
        findings: The validated findings.
        regions: The validated regions the screen compares.
        blocks: The validated blocks record, or ``None`` when the screen
            carries none.
        texts: The validated one-sided texts record, or ``None`` when the
            screen carries none.
        navigation: The validated record of where the clicks lead, or ``None``
            when the screen carries none.
    """

    title: str
    state: Any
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
        width: Its width in CSS pixels (the header's width; the capture is
            at CSS scale).
        height: Its height in CSS pixels.
        size: Its size in bytes.
    """

    path: Path
    width: int
    height: int
    size: int


class Pair(NamedTuple):
    """The two pictures and the region boxes of one screen in one browser.

    Attributes:
        design: The design picture.
        app: The page picture.
        boxes_design: Region name to box (``x``, ``y``, ``w``, ``h``) or
            ``None``, design side.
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


def _read_json(path: Path, what: str, extra: int = 0) -> Any:
    """Read a JSON file.

    Args:
        path: The file.
        what: What it is, for the message.
        extra: Bytes allowed beyond :data:`MAX_JSON_BYTES`.

    Returns:
        The parsed value.

    Raises:
        ReportFault: When it is missing, unreadable or not JSON.
    """
    try:
        if path.stat().st_size > MAX_JSON_BYTES + extra:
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
    title = dp.parse_title(raw.get("title"))
    state = raw.get("state")
    verdict = dp.one_of(raw.get("verdict"), ("match", "differs", "not_compared", "error"), f"screen {title} verdict")
    regions = dp.parse_regions(raw.get("regions"))
    findings = raw.get("findings")
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        raise dp.PlainError(f"screen {title}: findings must be a list of at most {MAX_FINDINGS}")
    parsed = [dp.parse_finding(item, regions) for item in findings]
    blocks = dp.parse_blocks(raw.get("blocks"))
    texts = dp.parse_texts(raw.get("texts"), regions)
    navigation = dp.parse_navigation(raw.get("navigation"))
    return ScreenResult(title, state, verdict, _reason(raw.get("reason")), parsed, regions, blocks, texts, navigation)


def _load_project(results: dict[str, Any], project: str) -> dict[str, ScreenResult | str]:
    """Read one browser's screen results out of the contract file's ``screens``.

    Args:
        results: The ``screens`` object, keyed by browser.
        project: The validated browser name.

    Returns:
        Screen address to its validated result, or to the message saying why
        that screen could not be read.

    Raises:
        ReportFault: When the browser has no list of results.
    """
    screens = results.get(project)
    if not isinstance(screens, list):
        raise ReportFault(f"fidelity.json has no screen results for {project}")
    out: dict[str, ScreenResult | str] = {}
    for raw in screens:
        address = judge.screen_address(raw) if isinstance(raw, dict) else json.dumps([None, None])
        try:
            out[address] = _parse_screen(raw)
        except dp.PlainError as exc:
            out[address] = str(exc)
    return out


def _box(raw: Any, what: str) -> dict[str, float] | None:
    """Validate one measured box.

    Args:
        raw: The parsed ``box`` value (an object, or ``None`` for a region not found).
        what: Where it is, for the message.

    Returns:
        The box with float values, or ``None``.

    Raises:
        ReportFault: When a value is not a finite number within :data:`BOX_LIMIT`,
            or a size is negative.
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
        Region name to box or ``None``.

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


def _page_box(side: Any) -> tuple[int, int] | None:
    """Read one measured side's page box, the geometry the capture must match.

    Args:
        side: The parsed ``design`` or ``app`` object of a measured screen.

    Returns:
        The ``(width, height)`` when the side carries a well-formed page box,
        else ``None`` — a side without one cannot contradict its picture.
    """
    raw = side.get("page_box") if isinstance(side, dict) else None
    if not isinstance(raw, dict):
        return None
    width, height = raw.get("w"), raw.get("h")
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
    ):
        return None
    return width, height


def _check_picture(measure_dir: Path, name: Any, page_box: tuple[int, int] | None) -> tuple[Picture | None, str]:
    """Check one picture file without reading the whole file.

    Args:
        measure_dir: The measurement folder.
        name: The file name the measurement names.
        page_box: The side's measured ``(width, height)``, when recorded.

    Returns:
        The picture and an empty string, or ``None`` and the reason it is
        left out.
    """
    if not isinstance(name, str) or not PICTURE_NAME.fullmatch(name):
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
    # The capture was pinned to the measured geometry at capture time (the
    # measuring stage's contract); a picture of another size or scale would
    # sit every outline wrong, so it is vetted out like an unreadable one.
    if page_box is not None and (width, height) != page_box:
        return None, f"geometry {width} by {height} px does not match the measured page box"
    return Picture(path, width, height, size), ""


def _pair(measure_dir: Path, entry: Any, project: str, title: str) -> tuple[Pair | None, list[str]]:
    """Read the boxes and check the pictures of one screen in one browser.

    Args:
        measure_dir: The measurement folder.
        entry: The screen's entry in the browser's measurement file.
        project: The browser name.
        title: The screen's title, for the messages.

    Returns:
        The pair, or ``None``, and the notes about pictures that were left out.

    Raises:
        ReportFault: When the boxes are malformed.
    """
    where = f"{project} {title}"
    if not isinstance(entry, dict):
        raise ReportFault(f"{where}: no measurement for this screen")
    boxes_design = _boxes(entry.get("design"), f"{where} design")
    boxes_app = _boxes(entry.get("app"), f"{where} page")
    images = entry.get("images") if isinstance(entry.get("images"), dict) else {}
    design, why_design = _check_picture(measure_dir, images.get("design"), _page_box(entry.get("design")))
    app, why_app = _check_picture(measure_dir, images.get("app"), _page_box(entry.get("app")))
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
        projects: Browser names.

    Returns:
        Display names joined as a sentence.
    """
    return dp.join_words([dp.browser_name(p) for p in projects])


def _label(title: str, state: Any) -> str:
    """Name a screen the way a person tells it apart: by title and, when it has one, state.

    A map screen's state is a list of steps, each ``{"click": text}`` or
    ``{"select": label}``; screens have no id, so the steps are worded.

    Args:
        title: The screen's title.
        state: The state steps, or ``None``.

    Returns:
        ``Title`` or ``Title (select "Empty")``; a state of another shape reads ``(another state)``.
    """
    if state is None:
        return title
    steps = [
        f'{verb} "{judge._shown_title(value)}"'
        for step in (state if isinstance(state, list) else [])
        if isinstance(step, dict)
        for verb, value in step.items()
        if verb in ("click", "select") and isinstance(value, str)
    ]
    words = ", then ".join(steps) or "another state"
    # A very long step label must not push every screen out of the comment.
    if len(words) > 120:
        words = words[:119] + "…"
    return f"{title} ({words})"


class Screen:
    """Everything the page says about one screen, gathered across the browsers."""

    def __init__(self, key: str, results: dict[str, ScreenResult | str]) -> None:
        """Gather a screen.

        Args:
            key: The screen's address key.
            results: Browser name to its validated result, or to the message
                saying why it could not be read.
        """
        self.key = key
        ok = {p: r for p, r in results.items() if isinstance(r, ScreenResult)}
        first = next(iter(ok.values()), None)
        self.title = first.title if first else key
        self.state = first.state if first else None
        # Screens are told apart by title and state (they have no id).
        self.label = _label(self.title, self.state)
        self.compared = [p for p, r in ok.items() if r.verdict in ("match", "differs")]
        self.differing = [p for p, r in ok.items() if r.verdict == "differs"]
        self.errors = {p: r.reason or "no reason given" for p, r in ok.items() if r.verdict == "error"}
        self.not_compared = {p: r.reason or "no reason given" for p, r in ok.items() if r.verdict == "not_compared"}
        self.unreadable = {p: m for p, m in results.items() if isinstance(m, str)}
        # The convergence status is R-D1's fold (M4a): a difference in any
        # browser outranks a clean comparison in another, and a clean
        # comparison outranks having no verdict at all — an error never
        # hides another browser's match. The summary's recorded entries are
        # the map screens' own (they override this fold in _parse_run); a
        # screen absent from them folds by the same rule here.
        self.status = _fold_status([r.verdict for r in ok.values()])
        self.differences = dp.fold({p: ok[p].findings for p in self.compared})
        # Only a browser that was compared can say a region matches; an error or a skip says nothing.
        measured = [ok[p] for p in self.compared]
        shown = {f.region for r in measured for f in r.findings}
        regions = measured[0].regions if measured else {}
        self.regions = regions
        self.matches = [(r.label, r.checked) for name, r in regions.items() if name not in shown]
        # The blocks no listed region covers, per browser that carried a record.
        self.blocks = {p: r.blocks for p, r in ok.items() if r.blocks is not None}
        # How much of the screen was measured, folded over the compared browsers that carried a record.
        self.measured = dp.fold_measured(
            [ok[p].blocks for p in self.compared if ok[p].blocks is not None],
            [ok[p].texts for p in self.compared if ok[p].texts is not None],
        )
        # Each compared browser's own findings: the "other browsers" sentences must know whether a
        # browser compared a region, which a missing finding answers and their absence cannot.
        self.findings = {p: ok[p].findings for p in self.compared}
        # The first compared browser's texts record stands for the screen.
        self.texts = next((ok[p].texts for p in self.compared if ok[p].texts is not None), None)
        # The comment states the largest figure any compared browser saw, so it keeps them all.
        self.all_texts = [ok[p].texts for p in self.compared if ok[p].texts is not None]
        self.all_navigation = [ok[p].navigation for p in self.compared if ok[p].navigation is not None]
        # Where clicks lead does not depend on the engine, so the first compared browser's record stands too.
        self.navigation = next((ok[p].navigation for p in self.compared if ok[p].navigation is not None), None)
        self.pairs: dict[str, Pair] = {}
        self.notes: list[str] = []
        # The screen's own staleness facts (DC-16, F7): the canvas records'
        # changed, added and removed pages, attached to the screen whose
        # title matches. Titles are read from the records (raw) and escaped
        # at render; a printed line is never parsed back.
        self.staleness: list[tuple[str, str, str]] = []

    def set_identity(self, title: str, state: Any) -> None:
        """Name a screen after its map entry, for one no browser has a result for.

        Args:
            title: The map screen's title.
            state: Its state steps, when it has them.
        """
        self.title, self.state = title, state
        self.label = _label(title, state)

    def attach_staleness(self, records: list[dict[str, Any]]) -> None:
        """Attach the canvas records' pages that name this screen's title.

        Args:
            records: The summary's staleness records, in canvas order.
        """
        for record in records:
            for word in ("changed", "added", "removed"):
                for page in record.get(word, []) if isinstance(record.get(word), list) else []:
                    if page == self.title:
                        self.staleness.append((record.get("canvas", ""), word, page))


def _fold_status(verdicts: list[str]) -> str:
    """Fold per-browser verdicts into a convergence status, the judge's rule (R-D1).

    Args:
        verdicts: The screen's verdicts, one per browser that produced a record.

    Returns:
        ``differs``, ``no differences in the measured part`` or ``not measured``.
    """
    if "differs" in verdicts:
        return "differs"
    if "match" in verdicts:
        return "no differences in the measured part"
    return "not measured"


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

    The look is deliberately different from a red difference outline: a
    muted dashed border, no number and no tooltip — the line under the
    pictures says what it means.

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
        boxes: Region name to box on this side.
        regions: Region name to the numbers of the differences this browser shows on it.
        sentences: Region name to its sentences joined for the tooltip.
        dashes: This side's unlisted blocks.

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
    # This browser's unlisted blocks; a browser without a record says nothing.
    record = screen.blocks.get(project)
    dashes_d = [] if record is None else record["design"].unlisted
    dashes_a = [] if record is None else record["app"].unlisted
    design, over_d = _figure("Design", "The design export", pair.design, uris[0], pair.boxes_design, regions, joined, dashes_d)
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
    """Tell whether this browser actually compared the difference's region.

    A browser whose findings hold a ``missing`` finding for the region compared
    nothing about it — the judge writes exactly one ``missing`` finding for an
    absent region and nothing else for it. And a browser whose findings hold
    one for the anchor of a relative position had that position skipped (the x
    and y axes are only measured from the anchor's corner). The readers do not
    re-enforce the judge's shape, so a malformed producer writing a ``missing``
    finding beside real findings only under-names browsers here, which is the
    safe direction.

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

    A browser may be within the allowed difference, or may show the same kind
    of gap at another size (a sibling difference with the same key); only the
    first is "within", so the second must not be called that. A browser that
    never compared the region is named for its own difference — the missing
    region's — and not for this one: "within" would vouch for a comparison
    that never happened.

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
    # A count has no tolerance, so it is told in counting words, never as "within the allowed difference".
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
    """Build the per-screen list of the texts found on one side only.

    The record is the first compared browser's. A shown entry the display gate
    refuses is moved into the hidden count — counted, never printed. The list
    stays per-screen markup on purpose: it is part of the pictureless base
    render the size budget already counts, which a per-view element would not be.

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
        """Write the shown entries of one side, escaped.

        Args:
            entries: The side's shown entries.

        Returns:
            The quoted texts joined into one phrase.
        """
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
    """Build the per-screen list of where the clicks lead.

    The record is the first compared browser's. An entry whose label the
    display gate refuses is moved into the hidden count — counted, never
    printed — together with what the judge's cap dropped. The list is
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


def _status_detail(screen: Screen) -> str:
    """Say which browsers stand behind a screen's status word, the same in both outputs.

    Args:
        screen: The screen.

    Returns:
        The detail, or an empty string when no browser has a result for the screen.
    """
    if screen.status == "differs" and screen.differing:
        return f"{_plural(len(screen.differences), 'difference')} in {_names(screen.differing)}"
    if screen.status == "no differences in the measured part" and screen.compared:
        return f"in {_names(screen.compared)}"
    if screen.errors or screen.unreadable:
        return "could not be compared in " + _names(list(screen.errors) + list(screen.unreadable))
    if screen.not_compared:
        return f"in {_names(list(screen.not_compared))}"
    return ""

def _render_screen(screen: Screen, index: int, uris: dict[tuple[str, str], tuple[str, str]], dropped: list[str]) -> str:
    """Build the section for one screen.

    Args:
        screen: The screen.
        index: Its position, used for the generated element id.
        uris: ``(project, screen address)`` to the data URIs of the pictures that are included.
        dropped: Browser names whose pictures were left out for size, to be named in a note.

    Returns:
        The markup.
    """
    count = len(screen.differences)
    # The status span carries R-D1's three words only (AC-8); the detail line
    # beside it says which browsers and how many. An error or an unreadable
    # result is a screen without a verdict (M4a): the word is "not measured"
    # and the notes name what failed, so the fault is visible, never hidden.
    detail = _status_detail(screen)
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
    # The canvas's own staleness facts, attached by title (DC-16, F7): the
    # raw page titles are escaped here, at render, like every other
    # untrusted string.
    for canvas, word, page in screen.staleness:
        if word == "changed":
            notes.append(f"{canvas}: design refreshed — review the findings; changed pages: {page}")
        else:
            notes.append(f"{canvas}: {word} pages: {page}")
    status_class = " differs" if screen.status == "differs" else ""
    parts = [
        f'<section class="screen" id="screen-{index}">',
        f'<h2>{_esc(screen.label)} <span class="verdict{status_class}">{_esc(screen.status)}</span>'
        f'<span class="verdict">{_esc(detail)}</span></h2>',
    ]
    parts += [f'<p class="note{" fault" if n.startswith("Could not read") else ""}">{_esc(n)}</p>' for n in notes]
    if screen.measured is not None:
        parts.append(f'<p class="measured">{_esc(dp.measured_sentence(screen.measured))}</p>')

    included = [p for p in sorted(screen.pairs) if (p, screen.key) in uris]
    if len(included) > 1:
        buttons = "".join(
            f'<button type="button" data-project="{_esc(p)}" aria-pressed="false">{_esc(dp.browser_name(p))}</button>'
            for p in included
        )
        parts.append(f'<div class="tabs js-only">{buttons}</div>')
    parts += [_view(screen, p, screen.pairs[p], uris[(p, screen.key)]) for p in included]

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
        # R-D3: a clean screen never reads "Matches the design"; the list of
        # regions with no findings is worded for what it is.
        parts.append(f'<h3>Regions with no findings</h3><ul class="matches">{"".join(rows)}</ul>')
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
        # The screens the page has room for; the comment folds over all of them.
        self.shown: list[Screen] = []
        self.hidden_screens = 0
        self.candidates: list[tuple[str, str]] = []
        self.staleness: list[dict[str, Any]] = []
        self.convergence: dict[str, str] = {}
        # The map's screens in map order, by address: title and state steps.
        self.map_screens: dict[str, tuple[str, Any]] = {}
        self.nothing_measured = False
        # Token conformance (DC-19): the validated object, or the sentence that stands in for it.
        self.tokens: dp.Tokens | None = None
        self.tokens_note = _TOKENS_UNREADABLE


def _parse_fidelity(report_dir: Path, model: Model) -> dict[str, Any] | None:
    """Read ``fidelity.json`` and fill the project, convergence and staleness lists.

    Args:
        report_dir: The judge's report folder.
        model: The model to fill.

    Returns:
        The ``screens`` object, keyed by browser (empty when the file cannot be
        used, with the fault recorded), or ``None`` when there is no input at
        all (no file — the judge failed, and the run must say so rather than
        render an empty page).
    """
    path = report_dir / "fidelity.json"
    if not path.is_file():
        return None
    try:
        # The judge holds the token object to this much, so a run readable without it stays readable.
        body = _read_json(path, "report", extra=tokens.MAX_TOKENS_BYTES)
    except ReportFault as exc:
        model.faults.append(str(exc))
        return {}
    if not isinstance(body, dict):
        model.faults.append("fidelity.json is not an object")
        return {}
    # The schema document asks a consumer to refuse a version it does not know.
    if body.get("schema_version") != judge.FIDELITY_SCHEMA_VERSION:
        model.faults.append(f"fidelity.json: schema_version is not {judge.FIDELITY_SCHEMA_VERSION}")
        return {}
    # Token data is advisory: a missing or malformed object is said in its section, never a fault.
    if "tokens" not in body:
        model.tokens_note = _NO_TOKEN_DATA
    else:
        try:
            model.tokens = dp.parse_tokens(body["tokens"])
        except dp.PlainError:
            model.tokens_note = _TOKENS_UNREADABLE
    if body.get("measure_dir_found") is False or body.get("projects") == []:
        model.nothing_measured = True
    names = body.get("projects")
    results = body.get("screens")
    if not isinstance(names, list) or len(names) > MAX_PROJECTS:
        model.faults.append(f"fidelity.json: projects must be a list of at most {MAX_PROJECTS}")
        return {}
    if not isinstance(results, dict):
        model.faults.append("fidelity.json: screens must be an object")
        return {}
    for name in names:
        if isinstance(name, str) and dp.NAME.fullmatch(name):
            model.projects.append(name)
        else:
            model.faults.append("fidelity.json names a project that is not a plain name")
    absent = body.get("projects_missing")
    if isinstance(absent, list):
        model.missing = [n for n in absent[:MAX_PROJECTS] if isinstance(n, str) and dp.NAME.fullmatch(n)]
    # The map screens' recorded statuses (M4a) and the staleness records are
    # quoted, not recomposed: one line per canvas rides the record verbatim
    # (F7), and a status entry is worded only here and in the comment, from
    # the judge's own three strings.
    entries = body.get("convergence")
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and entry.get("status") in (
                "differs",
                "no differences in the measured part",
                "not measured",
            ):
                address = judge.screen_address(entry)
                model.convergence[address] = entry["status"]
                title, state = entry.get("title"), entry.get("state")
                if dp.is_title(title):
                    model.map_screens[address] = (title, state)
    records = body.get("staleness")
    if isinstance(records, list):
        for record in records[:MAX_STALENESS]:
            if isinstance(record, dict) and isinstance(record.get("line"), str):
                model.staleness.append(record)
    return results


def _parse_run(report_dir: Path, measure_dir: Path) -> Model | None:
    """Read the judge's reports and the measurements, without embedding any picture yet.

    Args:
        report_dir: The judge's report folder.
        measure_dir: The measurement folder.

    Returns:
        The model, or ``None`` when there is no input at all.
    """
    model = Model()
    results = _parse_fidelity(report_dir, model)
    if results is None:
        return None

    loaded: dict[str, dict[str, ScreenResult | str]] = {}
    for project in model.projects:
        try:
            loaded[project] = _load_project(results, project)
        except ReportFault as exc:
            model.faults.append(str(exc))
            loaded[project] = {}
            model.project_faults[project] = f"Could not read the {dp.browser_name(project)} result: {exc}"
    # Every map screen is shown, in map order (F3); a result for a screen the list lacks follows them.
    order: list[str] = list(model.map_screens)
    order = list(dict.fromkeys(order + [key for project in model.projects for key in loaded[project]]))

    measures: dict[str, dict[str, Any]] = {}
    for project in model.projects:
        try:
            body = _read_json(measure_dir / f"{project}.measure.json", "measurement")
            screens = body.get("screens") if isinstance(body, dict) else None
            if not isinstance(screens, list):
                raise ReportFault(f"{project}.measure.json has no screens")
            measures[project] = {
                judge.screen_address(s): s for s in screens if isinstance(s, dict) and isinstance(s.get("title"), str)
            }
        except ReportFault:
            measures[project] = {}

    for key in order:
        results = {p: loaded[p][key] for p in model.projects if key in loaded[p]}
        for project, result in results.items():
            if isinstance(result, str):
                model.faults.append(f"{project} {key}: {result}")
        screen = Screen(key, results)
        if not any(isinstance(r, ScreenResult) for r in results.values()) and key in model.map_screens:
            screen.set_identity(*model.map_screens[key])
        # A map screen's recorded status is the judge's own fold; this local
        # fold must agree, and the record wins where both exist.
        if key in model.convergence:
            screen.status = model.convergence[key]
        screen.attach_staleness(model.staleness)
        model.screens.append(screen)

    # The cap takes differing screens first, so a late difference is never the one left out; the page
    # keeps map order. Pictures are only read for the screens it shows.
    ranked = sorted(range(len(model.screens)), key=lambda i: (model.screens[i].status != "differs", i))
    model.shown = [model.screens[i] for i in sorted(ranked[:MAX_SCREENS])]
    model.hidden_screens = len(model.screens) - len(model.shown)
    for screen in model.shown:
        key = screen.key
        for project in screen.compared:
            try:
                pair, notes = _pair(measure_dir, measures[project].get(key), project, screen.title)
            except ReportFault as exc:
                model.faults.append(str(exc))
                screen.unreadable[project] = str(exc)
                continue
            screen.notes += notes
            if pair is not None:
                screen.pairs[project] = pair
                model.candidates.append((project, key))
    return model


def _token_lines(
    model: Model, mark: Callable[[str], str], shown: int | None = None
) -> tuple[list[str], list[str], list[str]]:
    """Word the token section, the same for the report and the comment (DC-19).

    Args:
        model: The parsed run.
        mark: Makes an untrusted string safe where it is printed.
        shown: The most values outside the tokens to name, taken from each kind
            in turn; every one when ``None``.

    Returns:
        The opening sentences, one sentence per named value, and the closing
        sentences that count what is not shown.
    """
    if model.tokens is None:
        return [model.tokens_note, dp.TOKENS_FRESHNESS], [], []
    entries = [{"kind": entry.kind, "entry": entry} for entry in model.tokens.drift]
    kept = entries if shown is None else tokens.share(entries, shown)
    drift = [dp.token_drift_sentence(item["entry"], mark, _label) for item in kept]
    more = [f"and {len(entries) - len(kept)} more in the report"] if len(kept) < len(entries) else []
    return dp.token_status_lines(model.tokens), drift, more + dp.token_left_out_lines(model.tokens)


def _tokens_html(model: Model) -> str:
    """Render the report's token section.

    Args:
        model: The parsed run.

    Returns:
        The section, encodable as UTF-8.
    """
    opening, drift, closing = _token_lines(model, judge._shown_title)
    items = "".join(f"<li>{_esc(line)}</li>" for line in drift)
    return _encodable(
        '<section class="tokens"><h2>Token conformance</h2>'
        + "".join(f"<p>{_esc(line)}</p>" for line in opening)
        + (f"<ul>{items}</ul>" if items else "")
        + "".join(f"<p>{_esc(line)}</p>" for line in closing)
        + "</section>"
    )


def _render(model: Model, uris: dict[tuple[str, str], tuple[str, str]], dropped: dict[str, list[str]]) -> str:
    """Build the whole page.

    Args:
        model: The parsed run.
        uris: ``(project, screen address)`` to the data URIs of the included pictures.
        dropped: Screen address to the browsers whose pictures were left out for size.

    Returns:
        The page, starting with the doctype.
    """
    policy = (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{base64.b64encode(hashlib.sha256(_SCRIPT.encode('utf-8')).digest()).decode('ascii')}'; "
        "base-uri 'none'; form-action 'none'"
    )
    differing = sum(1 for s in model.screens if s.status == "differs")
    lead = (
        f"{_plural(sum(1 for s in model.screens if s.compared), 'screen')} compared with the design exports; "
        f"{differing} with differences. Red outlines mark where the real page differs; the numbers match the list "
        "under the pictures. A screen with no differences is only as good as the part that is measured; each screen "
        "says how much that is. This report is advisory: nothing here blocks a pull request."
    )
    top: list[str] = []
    if model.nothing_measured:
        top.append("Nothing was measured: the design was not checked.")
    if model.missing:
        top.append(f"No measurement from {_names(model.missing)}.")
    # The staleness lines the run printed, quoted verbatim from the records
    # (F7) — never recomposed here.
    top += [record["line"] for record in model.staleness]
    top += list(model.project_faults.values())
    top += [f for f in model.faults if f.startswith(("fidelity.json", "unreadable"))]
    sections = [_render_screen(s, i, uris, dropped.get(s.key, [])) for i, s in enumerate(model.shown, start=1)]
    more = (
        f'<p class="note">and {_plural(model.hidden_screens, "more screen")} not shown</p>'
        if model.hidden_screens
        else ""
    )
    note_html = "".join(f'<p class="note fault">{_esc(t)}</p>' for t in top)
    return _encodable(
        "<!doctype html>\n"
        f'<html lang="en"><head><meta http-equiv="Content-Security-Policy" content="{_esc(policy)}">'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Design comparison report</title><style>{_CSS}</style></head><body>"
        "<header><h1>How the real pages compare with the design exports</h1>"
        f'<p class="lead">{_esc(lead)}</p>{note_html}</header>'
        f"<main>{''.join(sections)}{more}{_tokens_html(model)}</main>"
        "<footer><p>Built from the design comparison's own measurements.</p></footer>"
        f"<script>{_SCRIPT}</script></body></html>\n"
    )


#: The most difference lines one screen's comment section carries before
#: the "and N more in the report" line (the predecessor's FIDELITY_LINES).
COMMENT_LINES = 4

#: What follows a staleness line that was cut to fit the comment.
_CUT_NOTE = " … (cut for length; the report has the whole line)"

#: The most values outside the tokens the comment names (DC-19); the report names every one in the file.
COMMENT_TOKEN_LINES = 10
#: The token section's one sentence when there is nothing to word.
_NO_TOKEN_DATA = "Colours and fonts were not checked: the results carry no token data."
_TOKENS_UNREADABLE = "The token results could not be read, so colours and fonts are not reported here."


def _comment_status_line(screen: Screen) -> str:
    """Write the comment's verdict line for one screen, byte-equal to the report's words.

    Args:
        screen: The screen.

    Returns:
        The line.
    """
    detail = _status_detail(screen)
    return f"- **{_md(screen.label)}** — {screen.status}" + (f" ({detail})" if detail else "")


def _comment_screen(screen: Screen) -> list[str]:
    """Write one screen's part of the comment.

    The block is the predecessor's: the verdict line, then up to
    :data:`COMMENT_LINES` plain sentences (largest first, each naming its
    browsers), then "and N more in the report", then the coverage sentence,
    the blocks, texts and navigation sentences — every sentence byte-equal
    to the report's, because both render the same parsed model (R-D4) — and
    then the screen's own staleness facts, attached by title, escaped for
    Markdown.

    Args:
        screen: The screen.

    Returns:
        The lines of one section.
    """
    lines = [_comment_status_line(screen)]
    for difference in screen.differences[:COMMENT_LINES]:
        lines.append(f"  - {difference.text} ({_names(list(difference.projects))})")
    if len(screen.differences) > COMMENT_LINES:
        lines.append(f"  - and {len(screen.differences) - COMMENT_LINES} more in the report")
    if screen.measured is not None:
        # The blocks and texts have their own lines below, so this one keeps to the coverage and the height.
        sentence = dp.measured_sentence(screen.measured, with_counts=False).rstrip(".")
        lines.append(f"  - {sentence} (see the report)")
    # One line per fact: the largest count a compared browser saw, per side (the report lists each browser's own).
    records = [screen.blocks[p] for p in screen.compared if p in screen.blocks]
    if records:
        sentence = dp.blocks_sentence(
            max(len(r["app"].unlisted) for r in records), max(len(r["design"].unlisted) for r in records)
        )
        if sentence:
            lines.append(f"  - {sentence}")
    if screen.all_texts:
        sentence = dp.texts_sentence(
            max(len(t.app) for t in screen.all_texts) + max(len(t.design) for t in screen.all_texts)
        )
        if sentence:
            lines.append(f"  - {sentence}")
    if screen.all_navigation:
        sentence = dp.nav_sentence_line(max(dp.nav_count(n) for n in screen.all_navigation))
        if sentence:
            lines.append(f"  - {sentence}")
    # A difference in one browser must not hide that another gave no verdict.
    if screen.compared:
        failed = list(screen.errors) + list(screen.unreadable)
        if failed:
            lines.append(f"  - could not be compared in {_names(failed)} (see the report)")
    # The status line names the skipped browsers only when none failed.
    if screen.not_compared and (screen.compared or screen.errors or screen.unreadable):
        lines.append(f"  - not compared in {_names(list(screen.not_compared))} (see the report)")
    # The canvas's own staleness facts (F7): titles from the records, escaped
    # for Markdown here. The quoted staleness lines below are the run's own
    # wording, byte for byte.
    for canvas, word, page in screen.staleness:
        if word == "changed":
            lines.append(f"  - {_md(canvas)}: design refreshed — review the findings; changed pages: {_md(page)}")
        else:
            lines.append(f"  - {_md(canvas)}: {_md(word)} pages: {_md(page)}")
    return lines


def _closing_sentence(run_url: str) -> str:
    """Write the comment's closing sentence, which says where the report is.

    Args:
        run_url: The run's URL, when the workflow passed one; empty on a
            local run, where the report sits beside the comment.

    Returns:
        The sentence.
    """
    if run_url:
        return (
            "The full report (side-by-side, slider and difference views) is in this run's artifacts: "
            f"{run_url} — download `design-compare-report`, unzip, open `{REPORT_NAME}`."
        )
    return f"The full report (side-by-side, slider and difference views) is `{REPORT_NAME}`, beside this comment."


def _comment(
    model: Model,
    marker_line: str,
    run_url: str,
) -> str:
    """Render ``comment.md`` from the parsed run (R-D4, F3).

    Every map screen is listed, differing screens first (the predecessor's
    set). When the body would not fit under GitHub's comment limit, whole
    sections are dropped from the ordered end — so matching screens go first
    — and counted before the footer. The footer carries the counts, the
    staleness lines quoted from the records (F7) and the closing sentence.
    Staleness lines may use the room the sections leave, and always up to
    half; a line that still does not fit is cut with a visible note. The
    marker opens the comment when it was given.

    Args:
        model: The parsed run.
        marker_line: The machine marker line, or an empty string.
        run_url: The run's URL, or an empty string on a local run.

    Returns:
        The comment body.
    """
    head: list[str] = [marker_line, ""] if marker_line else []
    if model.faults and not model.screens:
        head.append("The results could not be read: the design was not checked.")
    elif model.nothing_measured:
        head.append("Nothing was measured: the design was not checked.")
    else:
        differing = sum(1 for s in model.screens if s.status == "differs")
        head.append(
            f"{_plural(sum(1 for s in model.screens if s.compared), 'screen')} compared with the design exports; "
            f"{differing} with differences. Red outlines and the full sentences are in the report."
        )
    if model.missing:
        head.append(f"No measurement from {_names(model.missing)}.")
    if model.faults and model.screens:
        head.append("Some results could not be read, so this summary is incomplete.")
    compared = sum(1 for s in model.screens if s.compared)
    findings = sum(len(s.differences) for s in model.screens)
    footer = [
        "",
        f"{_plural(compared, 'screen')} compared, {_plural(findings, 'finding')} in all. "
        "This is advisory: nothing here blocks a pull request.",
    ]
    closing = _closing_sentence(run_url)

    # Differing screens first, then the rest in map order.
    ordered = sorted(
        enumerate(model.screens),
        key=lambda pair: (0 if pair[1].status == "differs" else 1, pair[0]),
    )
    sections = [_comment_screen(screen) for _, screen in ordered]
    # The token section's room is reserved before the screens', so screens fold and it stays whole.
    opening, drift, more = _token_lines(model, _quote, COMMENT_TOKEN_LINES)
    token_block = ["", "**Token conformance**", ""] + [f"- {line}" for line in opening + drift + more]
    quoted = [_quote(record["line"]) for record in model.staleness]

    # What is left for sections and staleness lines, keeping room for the two "left out" notes.
    available = COMMENT_BODY_LIMIT - _size(head + token_block + footer + [closing]) - 100
    room = max(available - sum(_size(s) for s in sections), min(_size(quoted), available // 2))
    staleness: list[str] = []
    left_out = 0
    for record, line in zip(model.staleness, quoted):
        if len(line) + 1 > room:
            # Cut the printed line itself, then quote the piece, so the span stays closed.
            keep = room - 1 - len(_CUT_NOTE) - (len(line) - len(record["line"]))
            if keep < 80:
                left_out += 1
                continue
            line = _quote(record["line"][:keep]) + _CUT_NOTE
        staleness.append(line)
        room -= len(line) + 1

    section_room = available - _size(staleness)
    kept: list[str] = []
    dropped = 0
    for index, section in enumerate(sections):
        if _size(kept + section) > section_room:
            dropped = len(sections) - index
            break
        kept += section

    body = head + kept
    if dropped:
        body.append(f"and {dropped} more screen{'' if dropped == 1 else 's'} in the report")
    body += token_block + footer + staleness
    if left_out:
        body.append(f"and {left_out} staleness line{'' if left_out == 1 else 's'} left out for length")
    body.append(closing)
    return _encodable("\n".join(body) + "\n")


def build_outputs(
    report_dir: Path,
    measure_dir: Path,
    *,
    installation_id: str = "",
    repository: str = "",
    pull_request_number: str = "",
    run_url: str = "",
    max_bytes: int = MAX_REPORT_BYTES,
) -> Result:
    """Build the report and the comment from one parse of the run's records.

    Args:
        report_dir: The judge's report folder (``fidelity.json``).
        measure_dir: The measurement folder (``<browser>.measure.json`` and
            the PNGs).
        installation_id: The workflow's installation id; empty on a local run.
        repository: The workflow's repository; empty on a local run.
        pull_request_number: The workflow's pull request number; empty on a
            local run.
        run_url: The run's URL; empty on a local run.
        max_bytes: The size cap for the page. Pictures are added browser by
            browser, in the order the file lists them, until the cap; the
            rest are left out and named in a note.

    Returns:
        The page, the comment and the faults; the page is ``None`` when there
        was no input at all.
    """
    triple = (installation_id, repository, pull_request_number)
    marker_line = marker(*triple) if all(triple) else ""
    url = run_url.strip()
    model = _parse_run(report_dir, measure_dir)
    if model is None:
        # No contract file, no outputs: the judge failed, and the run says so
        # before anything is written.
        return Result(None, ())

    # The token section comes on top of the cap, so token data never costs a picture (DC-19).
    cap = max_bytes + len(_tokens_html(model).encode("utf-8"))
    # Reserve the room the page needs without pictures, then add pictures while they fit.
    base = len(_render(model, {}, {}).encode("utf-8"))
    budget = cap - base - 1_000
    chosen: list[tuple[str, str]] = []
    dropped: dict[str, list[str]] = {}
    ordered = sorted(model.candidates, key=lambda c: (model.projects.index(c[0]), c[1]))
    by_key = {s.key: s for s in model.screens}
    for project, key in ordered:
        pair = by_key[key].pairs[project]
        # The dashed outlines and the line are part of a view's cost: without them the estimate runs low and
        # views get dropped for a size the page never reached.
        record = by_key[key].blocks.get(project)
        dashes = 0 if record is None else len(record["app"].unlisted) + len(record["design"].unlisted)
        cost = sum(4 * ((p.size + 2) // 3) + len(_DATA_PREFIX) for p in (pair.design, pair.app))
        cost += 600 + 160 * dashes + 200
        if cost <= budget:
            budget -= cost
            chosen.append((project, key))
        else:
            dropped.setdefault(key, []).append(project)

    cache: dict[tuple[str, str], tuple[str, str]] = {}
    page = ""
    while True:
        for project, key in chosen:
            if (project, key) not in cache:
                pair = by_key[key].pairs[project]
                cache[(project, key)] = (_data_uri(pair.design), _data_uri(pair.app))
        page = _render(model, {k: cache[k] for k in chosen}, dropped)
        if len(page.encode("utf-8")) <= cap or not chosen:
            break
        # The estimate was a little low: drop the last picture pair and try again.
        lost_project, lost_key = chosen.pop()
        dropped.setdefault(lost_key, []).append(lost_project)
    faults = list(model.faults)
    if len(page.encode("utf-8")) > cap:
        faults.append("the report is over its size cap even without pictures")
    return Result(page, tuple(faults), comment=_comment(model, marker_line, url))
