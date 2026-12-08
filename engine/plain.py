"""Plain-language layer of the design comparison (R-C3, DC-14; carried from KAN-278).

The judge (:mod:`judge`) writes raw findings such as "height 54 against 64". People cannot read
those at a glance, so the readers (the report and the comment, milestone M4) turn them into words.
This module is the one place they share, so they can never describe the same difference in two
ways. It:

* validates a finding and the display text that came with it (the files were written by
  pull-request code, so they are untrusted);
* writes the sentence a person reads, from the validated fields only, never from the judge's
  own ``text``;
* folds the same difference seen in several browsers into one, within one pixel (or one ΔE)
  of the cluster's smallest value, compared in whole hundredths and without chaining;
* orders differences by how large they are, as a multiple of the allowed tolerance.

Screen titles come from the design export and are shown as written: a reader must escape them
for the place it prints them.

The module is pure: no file, no network, no clock. See ``docs/SYSTEM_DESIGN-design-compare.md``,
section "M3c".
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
DISPLAY = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}")
# The longest screen title shown; the rest of the title rule is in is_title, pinned equal to the judge's.
MAX_TITLE_LEN = 200
KINDS = ("layout", "colour", "colour_missing", "missing", "count")
AXES = ("x", "y", "w", "h")
PROPERTIES = ("bg", "border")
CHECKED_WORDS = ("left edge", "top edge", "width", "height", "colour")
# KAN-283: said of a counted container only. It is not in CHECKED_WORDS because the report lists every word of that
# tuple a region lacks as "not checked", and a region that is not a container has no count to be unchecked.
COUNT_WORD = "item count"
MAX_REGIONS = 200
# KAN-283: the largest child count a count finding may state; the judge's MAX_CHILDREN is pinned equal by a
# contract test.
MAX_CHILDREN = 1000
# KAN-284: the most one-sided texts a screen's record may show per side; the judge's MAX_SHOWN_TEXTS is pinned
# equal by a contract test.
MAX_TEXTS_SHOWN = 40
NUMBER_LIMIT = 1_000_000
# KAN-279: the most entries a navigation record may show; the judge's MAX_SHOWN_NAV is pinned equal by a contract test.
MAX_NAV_SHOWN = 60
NAV_RESULTS = ("same", "differs", "only_design", "only_page", "unmapped")
# The results the comment counts: an unmapped entry could not be compared, so it is no difference to count.
_NAV_COUNTED = ("differs", "only_design", "only_page")
# KAN-336: a design link to another address is read, so the design side may also name a route or a host.
_NAV_DESIGN_TO = ("screen", "stays", "unmapped", "route", "external")
_NAV_PAGE_TO = ("route", "external", "action")
# What the report may print of a click's label: letters, digits, spaces and a little punctuation. The report is HTML and
# escapes every string, and the comment prints no label at all, so "usage & quota" can be shown where DISPLAY cannot.
NAV_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &'.,-]{0,39}")
# A route is printed as a bare path (never its query, which may carry an id) and a host as a plain host.
_NAV_PATH = re.compile(r"/([a-z0-9_-]+(/[a-z0-9_-]+){0,5})?")
_NAV_HOST = re.compile(r"[a-z0-9.-]{1,60}")
# The blocks record (KAN-282): a contract test keeps the box bound equal to the judge's BLOCK_LIMIT and the box
# cap equal to its MAX_BLOCKS.
BOX_LIMIT = 100_000
COVERAGE_LIMIT = 100.0
MAX_BLOCK_BOXES = 200
SIZE_CAP = 99.0
ONE_SIDED_COLOUR_SIZE = 2.0
MISSING_SIZE = 100.0
CLEARLY_FROM = 2.0
FOLD_WINDOW = 100  # one pixel (or one ΔE) in hundredths

_BROWSERS = {"chromium": "Chromium"}
_VERDICT_RANK = {"match": 1, "differs": 2, "error": 3}
_COLOUR_WORDS = {"bg": "background colour", "border": "border colour"}
_AXIS_WORDS = {
    "h": ("shorter", "taller"),
    "w": ("narrower", "wider"),
    "y": ("higher", "lower"),
    "x": ("further left", "further right"),
}


class PlainError(ValueError):
    """A record is malformed or carries text that is not plain; the producer is at fault."""


class Region(NamedTuple):
    """One region a screen compares, as the judge lists it.

    Attributes:
        label: The display label.
        checked: The words naming what is judged on the region, a subset of :data:`CHECKED_WORDS` plus
            :data:`COUNT_WORD`.
    """

    label: str
    checked: tuple[str, ...]


class Finding(NamedTuple):
    """One validated raw finding.

    Attributes:
        kind: One of :data:`KINDS`.
        region: The region id.
        label: The region's display label.
        axis: ``x``, ``y``, ``w`` or ``h`` for a layout finding, else ``None``.
        prop: ``bg`` or ``border`` for a colour finding, else ``None``.
        side: ``design``, ``app`` or ``both`` where the kind has one, else ``None``.
        delta: Page value minus design value, for a layout finding.
        delta_e: The colour distance, for a colour finding.
        tolerance: The tolerance that was exceeded; always above zero when present.
        anchor_label: The label of the region a position was measured inside, if any.
        design_count: How many items the design holds, for a count finding, else ``None``.
        app_count: How many items the page holds, for a count finding, else ``None``.
        anchor: The region id of the anchor of a relative position (KAN-284), else ``None``; the shown
            name is :attr:`anchor_label`.
    """

    kind: str
    region: str
    label: str
    axis: str | None
    prop: str | None
    side: str | None
    delta: float | None
    delta_e: float | None
    tolerance: float | None
    anchor_label: str | None
    design_count: int | None = None
    app_count: int | None = None
    anchor: str | None = None


class Blocks(NamedTuple):
    """One side's blocks record as the judge wrote it and a reader validated it.

    Attributes:
        coverage: How much of the side's page area the listed regions cover, 0 to 100.
        unlisted: The boxes of the blocks no listed region covers, outermost only.
        truncated: How many collected blocks the cap dropped before judging.
        page_height: The side's document height in pixels (KAN-332); ``None`` when an older producer wrote the record.
    """

    coverage: float
    unlisted: list[dict[str, float]]
    truncated: int
    page_height: float | None = None


class Difference(NamedTuple):
    """One difference a person reads: findings folded across browsers.

    Attributes:
        text: The plain sentence.
        region: The region id.
        label: The region's display label.
        kind: The finding kind.
        size: The multiple of the tolerance, the sort key (largest first).
        projects: The browser projects that show it, sorted.
        values: The size of each folded finding (pixels for layout, ΔE for colour, else 0).
        key: What the folded findings share (region, kind, axis and direction, ...). Two differences with
            the same key are the same kind of gap at different sizes, so a reader must not call a browser
            "within the allowed difference" for one when it shows the other.
        anchor: The region id of the anchor of a relative position (KAN-284), else ``None``.
    """

    text: str
    region: str
    label: str
    kind: str
    size: float
    projects: tuple[str, ...]
    values: tuple[float, ...]
    key: tuple[Any, ...]
    anchor: str | None = None


def plain_text(value: Any, pattern: re.Pattern[str], what: str) -> str:
    """Check a string against a pattern.

    Args:
        value: The parsed JSON value.
        pattern: The allowed shape; the whole string must match.
        what: What the value is, for the error message.

    Returns:
        The string.

    Raises:
        PlainError: When it is not a string of that shape.
    """
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise PlainError(f"{what}: not plain text of the allowed shape")
    return value


def one_of(value: Any, allowed: Sequence[str], what: str) -> str:
    """Check a value is one of a fixed set of words.

    Args:
        value: The parsed JSON value.
        allowed: The permitted words.
        what: What the value is, for the error message.

    Returns:
        The word.

    Raises:
        PlainError: When it is not one of them.
    """
    if not isinstance(value, str) or value not in allowed:
        raise PlainError(f"{what}: expected one of {list(allowed)}")
    return value


def _number(
    value: Any, what: str, *, above_zero: bool = False, not_negative: bool = False, limit: float = NUMBER_LIMIT
) -> float:
    """Check a value is a finite number of sane size (a boolean is not one).

    Args:
        value: The parsed JSON value.
        what: What the value is, for the error message.
        above_zero: Require a value above zero.
        not_negative: Require a value of zero or more.
        limit: The largest absolute value allowed; the default covers every kind of
            finding, the blocks record uses the tighter box bound.

    Returns:
        The number as a float.

    Raises:
        PlainError: When it is not a number, is not finite, is too large, or breaks a bound.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlainError(f"{what}: expected a number")
    # A JSON integer can be arbitrarily long, and float() of one raises OverflowError.
    if isinstance(value, int) and abs(value) > limit:
        raise PlainError(f"{what}: number out of range")
    number = float(value)
    if not math.isfinite(number) or abs(number) > limit:
        raise PlainError(f"{what}: number out of range")
    if (above_zero and number <= 0) or (not_negative and number < 0):
        raise PlainError(f"{what}: number out of range")
    return number


def _count(value: Any, what: str) -> int:
    """Check a value is a child count (KAN-283).

    Args:
        value: The parsed JSON value.
        what: What the value is, for the error message.

    Returns:
        The count.

    Raises:
        PlainError: When it is not an integer (a boolean is not one) from 0 to :data:`MAX_CHILDREN`.
    """
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_CHILDREN:
        raise PlainError(f"{what}: expected a whole number from 0 to {MAX_CHILDREN}")
    return value


def is_title(value: Any) -> bool:
    """Tell whether a value may be shown as a screen title.

    A title comes from the design export, so any alphabet passes. What is refused is what could
    break out of the place it is printed: control, format and line-separator characters (a newline,
    a direction override) and the angle brackets of markup.

    Args:
        value: The parsed JSON value.

    Returns:
        ``True`` for a non-blank string of at most :data:`MAX_TITLE_LEN` such characters.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TITLE_LEN or {"<", ">"} & set(value):
        return False
    return not any(unicodedata.category(c).startswith("C") or unicodedata.category(c) in ("Zl", "Zp") for c in value)


def parse_title(raw: Any) -> str:
    """Validate a screen's display title.

    Args:
        raw: The parsed JSON value.

    Returns:
        The title, as written.

    Raises:
        PlainError: When it breaks the title rule of :func:`is_title`.
    """
    if not is_title(raw):
        raise PlainError("screen title: not a showable title")
    return raw


def parse_regions(raw: Any) -> dict[str, Region]:
    """Validate the list of regions a screen compares.

    Args:
        raw: The parsed ``regions`` value of a screen result.

    Returns:
        The regions by id, each with its display label and the words for what is checked.

    Raises:
        PlainError: When the list is malformed, too long, repeats an id, or any text is not plain.
    """
    if not isinstance(raw, list) or len(raw) > MAX_REGIONS:
        raise PlainError(f"regions: expected a list of at most {MAX_REGIONS}")
    regions: dict[str, Region] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise PlainError("regions: an entry is not an object")
        name = plain_text(entry.get("name"), NAME, "region name")
        checked = entry.get("checked")
        if not isinstance(checked, list) or name in regions:
            raise PlainError(f"regions {name}: checked must be a list and a region may appear once")
        words = tuple(one_of(word, (*CHECKED_WORDS, COUNT_WORD), f"region {name} checked") for word in checked)
        regions[name] = Region(plain_text(entry.get("label"), DISPLAY, f"region {name} label"), words)
    return regions


def parse_finding(raw: Any, regions: Mapping[str, Region]) -> Finding:
    """Validate one raw finding.

    Args:
        raw: The parsed finding.
        regions: The screen's validated regions as :func:`parse_regions` returns them; used to look
            up the label of the anchor of a relative position.

    Returns:
        The finding, with no field taken from the judge's own ``text``.

    Raises:
        PlainError: When the finding is malformed, any text is not plain, a number is not sane, a
            tolerance is not above zero, or ``relative_to`` names no region of the screen.
    """
    if not isinstance(raw, dict):
        raise PlainError("finding is not an object")
    kind = one_of(raw.get("kind"), KINDS, "finding kind")
    region = plain_text(raw.get("region"), NAME, "finding region")
    label = plain_text(raw.get("label"), DISPLAY, f"finding {region} label")
    axis = prop = side = delta = delta_e = tolerance = anchor = design_count = app_count = None
    anchor_id = None
    if kind == "layout":
        axis = one_of(raw.get("axis"), AXES, f"finding {region} axis")
        delta = _number(raw.get("delta"), f"finding {region} delta")
        tolerance = _number(raw.get("tolerance"), f"finding {region} tolerance", above_zero=True)
        relative = raw.get("relative_to")
        if relative is not None:
            name = plain_text(relative, NAME, f"finding {region} relative_to")
            if name not in regions:
                raise PlainError(f"finding {region}: relative_to names no region of the screen")
            # Only a position is measured inside another region; a size has no anchor to name. KAN-284: the
            # readers also need the anchor's region id, to tell "compared here" from "never compared".
            anchor_id = name if axis in ("x", "y") else None
            anchor = regions[name].label if axis in ("x", "y") else None
    elif kind == "colour":
        prop = one_of(raw.get("property"), PROPERTIES, f"finding {region} property")
        delta_e = _number(raw.get("delta_e"), f"finding {region} delta_e", not_negative=True)
        tolerance = _number(raw.get("tolerance"), f"finding {region} tolerance", above_zero=True)
    elif kind == "colour_missing":
        prop = one_of(raw.get("property"), PROPERTIES, f"finding {region} property")
        side = one_of(raw.get("side"), ("design", "app"), f"finding {region} side")
    elif kind == "count":
        design_count = _count(raw.get("design"), f"finding {region} design count")
        app_count = _count(raw.get("app"), f"finding {region} page count")
        # Equal numbers are no difference: a record that says so contradicts itself, so the producer is at fault.
        if design_count == app_count:
            raise PlainError(f"finding {region}: a count finding with equal counts")
    elif kind == "missing":
        side = one_of(raw.get("side"), ("design", "app", "both"), f"finding {region} side")
    else:
        # A kind added to KINDS without a branch here must fail loudly, not parse as a missing region.
        raise PlainError(f"finding {region}: no parser for kind {kind}")
    return Finding(
        kind, region, label, axis, prop, side, delta, delta_e, tolerance, anchor, design_count, app_count, anchor_id
    )


def _parse_block_box(raw: Any, what: str) -> dict[str, float]:
    """Validate one unlisted block's box.

    Args:
        raw: The parsed box.
        what: Where it sits, for the error message.

    Returns:
        The box with float values.

    Raises:
        PlainError: When it is not an object of four finite numbers within
            :data:`BOX_LIMIT`, or a size is negative.
    """
    if not isinstance(raw, dict):
        raise PlainError(f"{what}: not an object")
    out: dict[str, float] = {}
    for key in ("x", "y", "w", "h"):
        out[key] = _number(raw.get(key), f"{what} {key}", not_negative=key in ("w", "h"), limit=BOX_LIMIT)
    return out


def _parse_blocks_side(raw: Any, what: str) -> Blocks:
    """Validate one side of a blocks record.

    Args:
        raw: The parsed side.
        what: Which side, for the error messages.

    Returns:
        The validated side.

    Raises:
        PlainError: When any part is malformed, out of range, or over its cap.
    """
    if not isinstance(raw, dict):
        raise PlainError(f"{what}: not an object")
    coverage = _number(raw.get("coverage"), f"{what} coverage", not_negative=True, limit=COVERAGE_LIMIT)
    boxes_raw = raw.get("unlisted")
    if not isinstance(boxes_raw, list) or len(boxes_raw) > MAX_BLOCK_BOXES:
        raise PlainError(f"{what}: unlisted must be a list of at most {MAX_BLOCK_BOXES}")
    boxes = [_parse_block_box(box, f"{what} unlisted {index}") for index, box in enumerate(boxes_raw)]
    truncated = raw.get("truncated", 0)
    if isinstance(truncated, bool) or not isinstance(truncated, int) or not 0 <= truncated <= NUMBER_LIMIT:
        raise PlainError(f"{what}: truncated is not a count")
    # An absent height is an older producer (no data); a present one must be well-formed, even a null.
    page_height = (
        _number(raw["page_height"], f"{what} page_height", above_zero=True, limit=BOX_LIMIT)
        if "page_height" in raw
        else None
    )
    return Blocks(coverage, boxes, truncated, page_height)


def parse_blocks(raw: Any) -> dict[str, Blocks] | None:
    """Validate a screen's blocks record.

    Args:
        raw: The parsed ``blocks`` value of a screen result, or ``None`` when it is
            absent (an older producer wrote the file; that is no data, not a fault).

    Returns:
        The record per side, or ``None`` when it is absent.

    Raises:
        PlainError: When it is present but not an object holding exactly the design
            and the page side, or any part is malformed.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"design", "app"}:
        raise PlainError("blocks: expected the design and the page side")
    return {side: _parse_blocks_side(raw[side], f"blocks {side}") for side in ("design", "app")}


class TextEntry(NamedTuple):
    """One shown one-sided text (KAN-284).

    Attributes:
        text: The normalised string.
        region: The id of the region the string sits in, or ``None`` when it is outside every listed region.
    """

    text: str
    region: str | None


class Texts(NamedTuple):
    """One screen's one-sided texts, as the judge wrote it and a reader validated it (KAN-284).

    Attributes:
        design: The shown entries that exist in the design only.
        app: The shown entries that exist on the page only.
        design_hidden: How many one-sided design strings are not shown.
        app_hidden: How many one-sided page strings are not shown.
        design_truncated: How many design strings the collection cap dropped before judging.
        app_truncated: How many page strings the collection cap dropped before judging.
    """

    design: list[TextEntry]
    app: list[TextEntry]
    design_hidden: int
    app_hidden: int
    design_truncated: int
    app_truncated: int


def parse_texts(raw: Any, regions: Mapping[str, Region]) -> Texts | None:
    """Validate a screen's texts record.

    The record's *shape* is checked here; its string content is not — hostile strings are shape-legal and
    the display gate (:func:`text_shown`) withholds them at render time, counted but never printed.

    Args:
        raw: The parsed ``texts`` value of a screen result, or ``None`` when it is absent (an older
            producer wrote the file; that is no data, not a fault).
        regions: The screen's validated regions, as :func:`parse_regions` returns them; an entry's region
            must name one of them.

    Returns:
        The validated record, or ``None`` when it is absent.

    Raises:
        PlainError: When it is present but not the exact six-key shape, or any entry or count is malformed.
    """
    if raw is None:
        return None
    keys = {"design", "app", "design_hidden", "app_hidden", "design_truncated", "app_truncated"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise PlainError("texts: expected the design, app, hidden and truncated keys")

    def side(key: str) -> list[TextEntry]:
        """Validate one side's shown entries against the screen's regions."""
        entries_raw = raw[key]
        if not isinstance(entries_raw, list) or len(entries_raw) > MAX_TEXTS_SHOWN:
            raise PlainError(f"texts {key}: expected a list of at most {MAX_TEXTS_SHOWN}")
        entries: list[TextEntry] = []
        for index, entry in enumerate(entries_raw):
            if not isinstance(entry, dict) or set(entry) != {"text", "region"}:
                raise PlainError(f"texts {key} {index}: expected an object with a text and a region")
            value = entry.get("text")
            if not isinstance(value, str):
                raise PlainError(f"texts {key} {index}: text must be a string")
            region = entry.get("region")
            if region is not None:
                region = plain_text(region, NAME, f"texts {key} {index} region")
                if region not in regions:
                    raise PlainError(f"texts {key} {index}: region names no region of the screen")
            entries.append(TextEntry(value, region))
        return entries

    def total(key: str) -> int:
        """Validate one of the record's counts."""
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= NUMBER_LIMIT:
            raise PlainError(f"texts {key} is not a count")
        return value

    return Texts(
        side("design"),
        side("app"),
        total("design_hidden"),
        total("app_hidden"),
        total("design_truncated"),
        total("app_truncated"),
    )


def text_shown(value: Any) -> bool:
    """Tell whether a one-sided text may be printed (KAN-284).

    The readers' gate: the pattern region labels also use (:data:`DISPLAY`). A string that fails
    it is counted but never printed, and is never a fault — withholding is what the gate is for.

    Args:
        value: The string, or anything a hostile producer put in its place.

    Returns:
        ``True`` when it may be shown.
    """
    return isinstance(value, str) and DISPLAY.fullmatch(value) is not None


def texts_sentence(total: int) -> str:
    """Write the comment's short line for a screen's one-sided texts (KAN-284).

    Args:
        total: The shown texts on both sides together.

    Returns:
        For example ``3 texts are on one side only (see the report)``; empty for zero.
    """
    if total <= 0:
        return ""
    verb = "is" if total == 1 else "are"
    return f"{_plural(total, 'text')} {verb} on one side only (see the report)"


def texts_hidden_words(shown: int, hidden: int) -> str:
    """Write the report's phrase for the one-sided texts that are not shown (KAN-284).

    Args:
        shown: How many texts the record shows; the phrase reads as an addition when there are any.
        hidden: How many one-sided strings are not shown (withheld by the gate or beyond the cap).

    Returns:
        For example ``and 4 more texts that are not shown``; a standalone phrase when nothing was shown;
        empty for zero.
    """
    if hidden <= 0:
        return ""
    verb = "is" if hidden == 1 else "are"
    if shown:
        return f"and {hidden} more {'text' if hidden == 1 else 'texts'} that {verb} not shown"
    return f"{_plural(hidden, 'text')} that {verb} not shown"


class NavDest(NamedTuple):
    """Where one side's click goes, as the judge wrote it and a reader validated it (KAN-279).

    Attributes:
        to: ``screen``, ``stays`` or ``unmapped`` for the design; ``route``, ``external`` or ``action`` for the page.
        name: A screen title or a host, or ``None``.
        route: The route (path and query), or ``None``.
    """

    to: str
    name: str | None
    route: str | None


class NavEntry(NamedTuple):
    """One clickable item with its destinations, as a reader validated it (KAN-279).

    Attributes:
        label: The normalised label.
        result: ``same``, ``differs``, ``only_design``, ``only_page`` or ``unmapped``.
        design: Where the design's click goes, or ``None`` when the design has no such item.
        page: Where the page's item goes, or ``None`` when the page has no such item.
    """

    label: str
    result: str
    design: NavDest | None
    page: NavDest | None


class Navigation(NamedTuple):
    """One screen's navigation record, as the judge wrote it and a reader validated it (KAN-279).

    Attributes:
        items: The listed entries, differences first.
        more: How many entries the judge's cap dropped.
        design_truncated: How many design items the collection cap dropped.
        app_truncated: How many page items the collection cap dropped.
    """

    items: list[NavEntry]
    more: int
    design_truncated: int
    app_truncated: int


def _nav_dest(raw: Any, kinds: Sequence[str], what: str) -> NavDest | None:
    """Validate one destination of a navigation entry.

    Args:
        raw: The parsed value: ``None`` or an object with exactly ``to``, ``name`` and ``route``.
        kinds: The kinds this side may carry.
        what: Where it is, for the error message.

    Returns:
        The destination, or ``None`` when the entry has no item on this side.

    Raises:
        PlainError: When it is not that shape, or the kind is not one of ``kinds``. The strings are not
            checked: hostile ones are withheld at render time, never a fault.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"to", "name", "route"}:
        raise PlainError(f"{what}: expected a destination with to, name and route")
    if raw["to"] not in kinds:
        raise PlainError(f"{what}: unknown destination kind")
    for key in ("name", "route"):
        if raw[key] is not None and not isinstance(raw[key], str):
            raise PlainError(f"{what}: {key} must be a string or null")
    return NavDest(raw["to"], raw["name"], raw["route"])


def parse_navigation(raw: Any) -> Navigation | None:
    """Validate a screen's navigation record.

    The record's *shape* is checked here; its strings are not — hostile ones are shape-legal and the display
    gates (:func:`nav_shown` and the destination phrases) withhold them at render time.

    Args:
        raw: The parsed ``navigation`` value of a screen result, or ``None`` when it is absent (an older
            producer; that is no data, not a fault).

    Returns:
        The validated record, or ``None`` when it is absent.

    Raises:
        PlainError: When it is present but not the exact four-key shape, or any entry or count is malformed.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"items", "more", "design_truncated", "app_truncated"}:
        raise PlainError("navigation: expected the items, more and truncated keys")
    items_raw = raw["items"]
    if not isinstance(items_raw, list) or len(items_raw) > MAX_NAV_SHOWN:
        raise PlainError(f"navigation items: expected a list of at most {MAX_NAV_SHOWN}")
    items: list[NavEntry] = []
    for index, entry in enumerate(items_raw):
        if not isinstance(entry, dict) or set(entry) != {"label", "result", "design", "page"}:
            raise PlainError(f"navigation item {index}: expected a label, result, design and page")
        if not isinstance(entry["label"], str):
            raise PlainError(f"navigation item {index}: label must be a string")
        result = one_of(entry["result"], NAV_RESULTS, f"navigation item {index} result")
        design = _nav_dest(entry["design"], _NAV_DESIGN_TO, f"navigation item {index} design")
        page = _nav_dest(entry["page"], _NAV_PAGE_TO, f"navigation item {index} page")
        items.append(NavEntry(entry["label"], result, design, page))

    def total(key: str) -> int:
        """Validate one of the record's counts."""
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= NUMBER_LIMIT:
            raise PlainError(f"navigation {key} is not a count")
        return value

    return Navigation(items, total("more"), total("design_truncated"), total("app_truncated"))


def nav_shown(entry: NavEntry) -> bool:
    """Tell whether a navigation entry may be printed (KAN-279).

    The readers' gate on the label. An entry that fails it is counted but never printed, and is never a fault.
    A destination's own strings are gated where they are worded, by falling back to generic words.

    Args:
        entry: The validated entry.

    Returns:
        ``True`` when its label may be shown.
    """
    return NAV_LABEL.fullmatch(entry.label) is not None


def nav_count(record: Navigation) -> int:
    """Count the entries the comment calls a difference (KAN-279).

    Args:
        record: The validated record.

    Returns:
        The entries whose result is ``differs``, ``only_design`` or ``only_page``.
    """
    return sum(1 for entry in record.items if entry.result in _NAV_COUNTED)


def _nav_words(dest: NavDest) -> str:
    """Say what one click does, from validated fields, falling back to generic words for anything not plain.

    Args:
        dest: The destination.

    Returns:
        For example ``opens Tokens`` or ``goes to /console/usage``.
    """
    if dest.to == "screen":
        return f"opens {dest.name}" if is_title(dest.name) else "opens another screen"
    if dest.to == "stays":
        return "does nothing"
    if dest.to == "unmapped":
        return "opens a screen the map does not list"
    if dest.to == "action":
        return "is a button, not a link"
    if dest.to == "external":
        host = dest.name if dest.name is not None and _NAV_HOST.fullmatch(dest.name) else None
        return f"goes to {host}" if host else "goes to another site"
    # A route: the screen's title when the map names it, else the bare path, else generic words.
    if is_title(dest.name):
        return f"goes to {dest.name}"
    path = (dest.route or "").split("?", 1)[0]
    return f"goes to {path}" if _NAV_PATH.fullmatch(path) else "goes to another page of the site"


def nav_sentence(entry: NavEntry) -> str:
    """Write the one sentence a person reads for a navigation entry that is not a plain match (KAN-279).

    Args:
        entry: The validated entry; its label must have passed :func:`nav_shown`.

    Returns:
        The sentence, from the validated fields only. It is not escaped for any output format (a screen
        title may carry Markdown or a mention), so the reader that prints it must escape it.
    """
    label = f'"{entry.label}"'
    design = _nav_words(entry.design) if entry.design else ""
    page = _nav_words(entry.page) if entry.page else ""
    if entry.result == "only_design":
        return f"{label} is clickable in the design only (it {design})."
    if entry.result == "only_page":
        return f"{label} is a link on the page only (it {page})."
    head = "the destinations cannot be compared. In" if entry.result == "unmapped" else "in"
    return f"{label}: {head} the design it {design}; on the page it {page}."


def nav_matches_line(labels: Sequence[str]) -> str:
    """Write the line that lists the items whose destination is the same on both sides (KAN-279).

    Args:
        labels: The labels, already gated.

    Returns:
        For example ``Same destination in both: tokens, billing.``; empty for none.
    """
    return f"Same destination in both: {', '.join(labels)}." if labels else ""


def nav_hidden_words(shown: int, hidden: int) -> str:
    """Write the report's phrase for the navigation entries that are not shown (KAN-279).

    Args:
        shown: How many entries the report shows; the phrase reads as an addition when there are any.
        hidden: How many entries are not shown (withheld by the gate or beyond the judge's cap).

    Returns:
        For example ``and 3 more clicks that are not shown``; a standalone phrase when nothing was shown;
        empty for zero.
    """
    if hidden <= 0:
        return ""
    verb = "is" if hidden == 1 else "are"
    if shown:
        return f"and {hidden} more {'click' if hidden == 1 else 'clicks'} that {verb} not shown"
    return f"{_plural(hidden, 'click')} that {verb} not shown"


def nav_sentence_line(total: int) -> str:
    """Write the comment's short line for a screen's navigation differences (KAN-279).

    Args:
        total: The count from :func:`nav_count`.

    Returns:
        For example ``3 clicks lead to a different place or exist on one side only (see the report)``; empty
        for zero. It names no label and no route.
    """
    if total <= 0:
        return ""
    if total == 1:
        return "1 click leads to a different place or exists on one side only (see the report)"
    return f"{total} clicks lead to a different place or exist on one side only (see the report)"

def _plural(count: int, word: str) -> str:
    """Write a count with its noun.

    Args:
        count: The number.
        word: The singular noun.

    Returns:
        ``1 word`` or ``N words``.
    """
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def blocks_words(app_count: int, design_count: int) -> str:
    """Write the not-compared phrase both readers share.

    Args:
        app_count: The unlisted blocks on the page.
        design_count: The unlisted blocks in the design.

    Returns:
        For example ``5 blocks on the page and 3 in the design are not compared``;
        the verb agrees with a lone singular; empty when both counts are zero.
    """
    parts = []
    if app_count:
        parts.append(f"{_plural(app_count, 'block')} on the page")
    if design_count:
        # Only the first side carries the noun: "5 blocks on the page and 3 in the design".
        noun = f"{_plural(design_count, 'block')} in the design" if not parts else f"{design_count} in the design"
        parts.append(noun)
    if not parts:
        return ""
    verb = "is" if len(parts) == 1 and max(app_count, design_count) == 1 else "are"
    return f"{join_words(parts)} {verb} not compared"


def blocks_sentence(app_count: int, design_count: int) -> str:
    """Write the comment's short line for a screen's unlisted blocks.

    Args:
        app_count: The unlisted blocks on the page.
        design_count: The unlisted blocks in the design.

    Returns:
        For example ``5 blocks on the page and 3 in the design are not compared
        (see the report)``; empty when both counts are zero.
    """
    words = blocks_words(app_count, design_count)
    return f"{words} (see the report)" if words else ""


def blocks_report_line(blocks: Mapping[str, Blocks]) -> str:
    """Write the report's per-view line for a screen's blocks.

    Args:
        blocks: The validated record, as :func:`parse_blocks` returns it.

    Returns:
        The coverages, the not-compared phrase, and the truncation named per side
        when there was any.
    """
    design, app = blocks["design"], blocks["app"]
    line = (
        f"The listed regions cover {design.coverage:g}% of the design and {app.coverage:g}% of the page; "
        f"{blocks_words(len(app.unlisted), len(design.unlisted))}."
    )
    more = []
    if app.truncated:
        more.append(f"{app.truncated} more on the page")
    if design.truncated:
        more.append(f"{design.truncated} more in the design")
    if more:
        line = f"{line[:-1]} ({join_words(more)} were not counted)."
    return line


class Measured(NamedTuple):
    """How much of one screen was measured, folded across the compared browsers (KAN-332).

    Attributes:
        design_coverage: The lowest share of the design's page the listed regions cover, 0 to 100.
        app_coverage: The lowest share of the real page the listed regions cover, 0 to 100.
        design_unlisted: The most blocks in the design that no listed region covers, in any browser.
        app_unlisted: The most blocks on the page that no listed region covers, in any browser.
        design_texts: The most shown texts that exist in the design only, in any browser.
        app_texts: The most shown texts that exist on the page only, in any browser.
        height_difference: The page's height minus the design's, of the browser where it is largest in size;
            ``None`` when no browser recorded both heights.
    """

    design_coverage: float
    app_coverage: float
    design_unlisted: int
    app_unlisted: int
    design_texts: int
    app_texts: int
    height_difference: float | None


def fold_measured(blocks: Sequence[Mapping[str, Blocks]], texts: Sequence[Texts]) -> Measured | None:
    """Put one screen's measured facts together across the compared browsers.

    The coverage is the lowest any browser saw, because the number says how much is *not* looked at and the
    cautious figure cannot flatter a screen; the counts keep the "largest" rule the blocks and texts folds use.

    Args:
        blocks: The validated blocks record of each compared browser that has one.
        texts: The validated texts record of each compared browser that has one.

    Returns:
        The folded facts, or ``None`` when no browser has a blocks record (nothing is known about the coverage).
    """
    if not blocks:
        return None
    # A difference needs both heights; an older producer without them says nothing rather than zero.
    differences = [
        record["app"].page_height - record["design"].page_height
        for record in blocks
        if record["app"].page_height is not None and record["design"].page_height is not None
    ]
    return Measured(
        min(record["design"].coverage for record in blocks),
        min(record["app"].coverage for record in blocks),
        max(len(record["design"].unlisted) for record in blocks),
        max(len(record["app"].unlisted) for record in blocks),
        max((len(record.design) for record in texts), default=0),
        max((len(record.app) for record in texts), default=0),
        max(differences, key=abs) if differences else None,
    )


def _texts_clause(app_count: int, design_count: int) -> str:
    """Write the one-sided texts clause of the measured sentence.

    Args:
        app_count: The shown texts on the page only.
        design_count: The shown texts in the design only.

    Returns:
        For example ``3 texts on the page only and 1 in the design only``; empty when both are zero.
    """
    parts = []
    if app_count:
        parts.append(f"{_plural(app_count, 'text')} on the page only")
    if design_count:
        # Only the first side carries the noun, as in the blocks clause.
        count = f"{design_count}" if parts else _plural(design_count, "text")
        parts.append(f"{count} in the design only")
    return join_words(parts)


def _height_clause(difference: float) -> str:
    """Write the page-height clause of the measured sentence.

    Args:
        difference: The page's height minus the design's, in pixels.

    Returns:
        ``the page is 213 px taller than the design``, ``... shorter ...``, or ``the page and the design are the
        same height`` within half a pixel.
    """
    if abs(difference) < 0.5:
        return "the page and the design are the same height"
    return f"the page is {_pixels(abs(difference))} px {'taller' if difference > 0 else 'shorter'} than the design"


def measured_sentence(measured: Measured, *, with_counts: bool = True) -> str:
    """Write the sentence the report and the comment share for how much of a screen was measured.

    Args:
        measured: The folded facts, as :func:`fold_measured` returns them.
        with_counts: Whether to state the not-compared blocks and the one-sided texts. The comment passes ``False``
            because it already has a line for each.

    Returns:
        The coverage of both sides, then the blocks, the one-sided texts and the height difference when there is
        anything to say about them, as one sentence ending in a full stop.
    """
    covers = f"{measured.app_coverage:g}% of the page and {measured.design_coverage:g}% of the design"
    clauses = [f"Measured: the listed regions cover {covers}"]
    if with_counts:
        blocks = blocks_words(measured.app_unlisted, measured.design_unlisted)
        if blocks:
            clauses.append(blocks)
        texts = _texts_clause(measured.app_texts, measured.design_texts)
        if texts:
            clauses.append(texts)
    if measured.height_difference is not None:
        clauses.append(_height_clause(measured.height_difference))
    return "; ".join(clauses) + "."


def _pixels(value: float) -> int:
    """Round a pixel amount to whole pixels, never below one.

    Args:
        value: The size in pixels, zero or more.

    Returns:
        The rounded amount (halves round up).
    """
    return max(1, int(value + 0.5))


def describe(finding: Finding, amount: float | None = None) -> str:
    """Write the plain sentence for a finding, from its validated fields only.

    Args:
        finding: The validated finding.
        amount: For a layout finding, the pixel amount to state instead of the finding's own; used
            when several browsers are folded and the largest value is shown.

    Returns:
        The sentence, for example ``Top bar is 10 px shorter than in the design``.
    """
    label = finding.label
    if finding.kind == "layout":
        assert finding.axis is not None and finding.delta is not None
        pixels = _pixels(abs(finding.delta) if amount is None else amount)
        word = _AXIS_WORDS[finding.axis][1 if finding.delta > 0 else 0]
        verb = "is" if finding.axis in ("h", "w") else "sits"
        anchor = f" (measured inside {finding.anchor_label})" if finding.anchor_label else ""
        return f"{label} {verb} {pixels} px {word} than in the design{anchor}"
    if finding.kind == "colour":
        assert finding.prop is not None and finding.delta_e is not None and finding.tolerance is not None
        strength = "clearly" if finding.delta_e >= CLEARLY_FROM * finding.tolerance else "slightly"
        return f"{label} {_COLOUR_WORDS[finding.prop]} is {strength} different from the design"
    if finding.kind == "colour_missing":
        assert finding.prop is not None
        noun = _COLOUR_WORDS[finding.prop]
        if finding.side == "design":
            return f"{label} has a {noun} on the page that the design does not"
        return f"{label} has a {noun} in the design that the page lacks"
    if finding.kind == "count":
        assert finding.design_count is not None and finding.app_count is not None
        # The noun is written once, after the first number, as the blocks sentence does.
        return f"{label}: {_plural(finding.app_count, 'item')} on the page, {finding.design_count} in the design"
    # The last kind: a kind added without a sentence must fail here, not read as a missing region.
    assert finding.kind == "missing", f"no sentence for kind {finding.kind}"
    where = {"app": "the page", "design": "the design", "both": "both the page and the design"}[finding.side or "both"]
    return f"{label} is missing from {where}"


def size(finding: Finding) -> float:
    """Measure how large a finding is, as a multiple of its allowed tolerance.

    Layout and colour share no unit, so each is divided by its own tolerance and capped at 99. A
    colour present on one side only counts 2.0; a missing region and a different item count each count 100,
    the largest thing there is (a whole item present on one side only).

    Args:
        finding: The validated finding.

    Returns:
        The multiple; larger means more visible.
    """
    if finding.kind == "layout":
        assert finding.delta is not None and finding.tolerance is not None
        return min(abs(finding.delta) / finding.tolerance, SIZE_CAP)
    if finding.kind == "colour":
        assert finding.delta_e is not None and finding.tolerance is not None
        return min(finding.delta_e / finding.tolerance, SIZE_CAP)
    if finding.kind == "colour_missing":
        return ONE_SIDED_COLOUR_SIZE
    assert finding.kind in ("missing", "count"), f"no size for kind {finding.kind}"
    return MISSING_SIZE


def _value(finding: Finding) -> float:
    """Take the number two findings are compared on when folding.

    Args:
        finding: The validated finding.

    Returns:
        The pixel gap for layout, the ΔE for colour, zero for kinds with no amount.
    """
    if finding.kind == "layout":
        assert finding.delta is not None
        return abs(finding.delta)
    if finding.kind == "colour":
        assert finding.delta_e is not None
        return finding.delta_e
    return 0.0


def _key(finding: Finding) -> tuple[Any, ...]:
    """Build the key findings must share to be folded.

    Args:
        finding: The validated finding.

    Returns:
        Region, kind and the kind's own facts: axis and direction for layout, property for colour,
        property and side for a one-sided colour, side for a missing region.
    """
    base = (finding.region, finding.kind)
    # A count is one kind of gap whatever the numbers, so every count of a region shares a key.
    if finding.kind == "count":
        return base
    if finding.kind == "layout":
        assert finding.delta is not None
        return (*base, finding.axis, finding.delta > 0)
    if finding.kind == "colour":
        return (*base, finding.prop)
    if finding.kind == "colour_missing":
        return (*base, finding.prop, finding.side)
    return (*base, finding.side)


def fold(by_project: Mapping[str, Sequence[Finding]]) -> list[Difference]:
    """Fold one screen's findings across browsers into the differences a person reads.

    Findings that share a key are sorted by size and clustered: a finding joins the open cluster
    when it is within one pixel (or one ΔE) of the cluster's smallest value, measured in whole
    hundredths so floating-point noise cannot split a pair; otherwise it opens a new cluster.
    There is no chaining, so a run of one-pixel steps cannot melt into one blur.

    Args:
        by_project: The validated findings of one screen, by browser project name.

    Returns:
        The differences, largest first, then by label, then by sentence. Every finding lands in
        exactly one difference.
    """
    groups: dict[tuple[Any, ...], list[tuple[int, str, Finding]]] = {}
    for project, findings in by_project.items():
        for finding in findings:
            # Counts fold only on identical numbers (they have no pixel window): the numbers join the group key,
            # while the difference's own key stays the shared (region, kind).
            group = (*_key(finding), finding.design_count, finding.app_count)
            groups.setdefault(group, []).append((round(_value(finding) * 100), project, finding))

    out: list[Difference] = []
    for members in groups.values():
        members.sort(key=lambda m: (m[0], m[1]))
        clusters: list[list[tuple[int, str, Finding]]] = []
        for member in members:
            # The window opens at the smallest value, so a long run of small steps cannot chain.
            if clusters and member[0] - clusters[-1][0][0] <= FOLD_WINDOW:
                clusters[-1].append(member)
            else:
                clusters.append([member])
        for cluster in clusters:
            largest = cluster[-1][2]
            amount = _value(largest) if largest.kind == "layout" else None
            out.append(
                Difference(
                    describe(largest, amount),
                    largest.region,
                    largest.label,
                    largest.kind,
                    size(largest),
                    tuple(sorted({m[1] for m in cluster})),
                    tuple(_value(m[2]) for m in cluster),
                    _key(largest),
                    largest.anchor,
                )
            )
    out.sort(key=lambda d: (-d.size, d.label, d.text, d.projects))
    return out


def browser_name(project: str) -> str:
    """Name a browser project the way a person says it.

    Args:
        project: The browser name from the config, for example ``chromium``.

    Returns:
        ``Chromium`` for the engine's supported browser; any other name is returned
        as it is (it was validated as a plain name where it was read).
    """
    return _BROWSERS.get(project, project)


def worst_verdict(verdicts: Sequence[str]) -> str | None:
    """Pick the verdict a screen gets across the browsers that measured it.

    Args:
        verdicts: The screen's verdict in each browser: ``match``, ``differs``, ``error`` or
            ``not_compared``.

    Returns:
        ``error``, then ``differs``, then ``match``; ``None`` when no browser compared it.

    Raises:
        PlainError: When a verdict is none of the four known words, so a bad record cannot read
            as a match.
    """
    for verdict in verdicts:
        one_of(verdict, (*_VERDICT_RANK, "not_compared"), "screen verdict")
    ranked = [v for v in verdicts if v in _VERDICT_RANK]
    return max(ranked, key=_VERDICT_RANK.__getitem__) if ranked else None


def join_words(names: Sequence[str]) -> str:
    """Join names the way a sentence does.

    Args:
        names: The names, at least one.

    Returns:
        ``A``, ``A and B`` or ``A, B and C``.
    """
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


# --- Token conformance (DC-19, M5) -------------------------------------------------------------
# One wording for the report and the comment. The two differ only in how each marks an untrusted
# string, so each caller passes its own ``mark``.

#: What opens the token section.
TOKENS_INTRO = (
    "Colours and fonts on the live pages, checked against the design system's tokens. "
    "This list is separate from the findings and blocks nothing."
)
#: The three things the check compares, with their words.
_TOKEN_KINDS = {"colours": "colours", "font_families": "font families", "text_styles": "text styles"}
_TOKEN_DRIFT_WORDS = {
    "text_colour": "Text colour",
    "background_colour": "Background colour",
    "border_colour": "Border colour",
    "font_family": "Font family",
    "text_style": "Text style",
}
_TOKEN_STYLE = ("family", "size", "weight", "line_height")
#: The judge's bounds on the object, held again here; a contract test pins them to the judge's own.
TOKEN_MAX_DRIFT = 200
TOKEN_MAX_SCREENS = 10
TOKEN_MAX_TEXT = 80
TOKEN_MAX_EXAMPLE = 60
#: The most characters of a screen's name a sentence carries.
_TOKEN_NAME_LIMIT = 80
#: The reasons are printed unmarked and the comment's room assumes they are few and short, so only
#: the judge's own sentences are let through; a contract test pins the set to what it writes.
TOKEN_REASONS = frozenset(
    {
        "the screen was not measured",
        "the design export carries no design system tokens",
        "the token block gave no values",
        "the token record is unreadable",
        "the page's styles could not be read",
        "the design export's token block is too large to read",
        *(f"the design system lists no {words}" for words in _TOKEN_KINDS.values()),
        *(f"the design system lists too many {words} to check" for words in _TOKEN_KINDS.values()),
    }
)
#: What the tokens' age against the design system is: the export carries nothing that would tell.
TOKENS_FRESHNESS = "Whether the tokens are up to date with the design system is unknown."
_TOKEN_LEFT_OUT = ("drift_left_out", "not_compared_left_out", "values_left_out", "elements_left_out")


class TokenDrift(NamedTuple):
    """One value outside the tokens.

    Attributes:
        kind: The drift kind.
        value: The colour or family, or the whole text style in words.
        count: How many elements use it.
        screens: ``(title, state)`` of the named screens.
        screens_left_out: Further screens using it.
        example: One element on the first named screen.
    """

    kind: str
    value: str
    count: int
    screens: tuple[tuple[str, Any], ...]
    screens_left_out: int
    example: str


class Tokens(NamedTuple):
    """The validated ``tokens`` object of ``fidelity.json``.

    Attributes:
        compared: Screens checked, per kind.
        not_compared: ``(kinds, reason)`` of each screen's gap, in the file's order.
        drift: The values outside the tokens.
        left_out: The four "left out" counts by their field name.
    """

    compared: dict[str, int]
    not_compared: tuple[tuple[tuple[str, ...], str], ...]
    drift: tuple[TokenDrift, ...]
    left_out: dict[str, int]


def _token_count(value: Any, what: str) -> int:
    """Check a value is a plausible token count.

    Args:
        value: The parsed JSON value.
        what: What it is, for the error message.

    Returns:
        The count.

    Raises:
        PlainError: When it is not a whole number from 0 to a thousand million.
    """
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise PlainError(f"tokens {what}: expected a count")
    return value


def _token_shown(value: Any, limit: int, what: str) -> str:
    """Check a value is a string within a length, and give an empty one a word.

    A page can report an empty font family. Shown as nothing it would leave a
    sentence with a hole, and an empty code span is no span at all.

    Args:
        value: The parsed JSON value.
        limit: The longest allowed.
        what: What it is, for the error message.

    Returns:
        The string, or ``(empty)``.

    Raises:
        PlainError: When it is not a string of at most ``limit`` characters.
    """
    if not isinstance(value, str) or len(value) > limit:
        raise PlainError(f"tokens {what}: expected a short string")
    return value or "(empty)"


def _token_list(value: Any, limit: int | None, what: str) -> list[Any]:
    """Check a value is a list, bounded when a limit is given.

    Args:
        value: The parsed JSON value.
        limit: The most items, or ``None``.
        what: What it is, for the error message.

    Returns:
        The list.

    Raises:
        PlainError: When it is not such a list.
    """
    if not isinstance(value, list) or (limit is not None and len(value) > limit):
        raise PlainError(f"tokens {what}: expected a bounded list")
    return value


def _token_drift(raw: Any) -> TokenDrift:
    """Validate one drift entry.

    Args:
        raw: The parsed entry.

    Returns:
        The entry.

    Raises:
        PlainError: When any part is off its shape or bound.
    """
    if not isinstance(raw, dict):
        raise PlainError("tokens drift: expected an object")
    kind = one_of(raw.get("kind"), tuple(_TOKEN_DRIFT_WORDS), "tokens drift kind")
    if kind == "text_style":
        family, size, weight, line_height = (_token_shown(raw.get(part), TOKEN_MAX_TEXT, part) for part in _TOKEN_STYLE)
        value = f"{family} {size}, weight {weight}, line height {line_height}"
    else:
        value = _token_shown(raw.get("value"), TOKEN_MAX_TEXT, "value")
    screens = _token_list(raw.get("screens"), TOKEN_MAX_SCREENS, "screens")
    if not screens or not all(isinstance(s, dict) and is_title(s.get("title")) for s in screens):
        raise PlainError("tokens drift screens: expected named screens")
    return TokenDrift(
        kind,
        value,
        _token_count(raw.get("count"), "count"),
        tuple((s["title"], s.get("state")) for s in screens),
        _token_count(raw.get("screens_left_out"), "screens_left_out"),
        _token_shown(screens[0].get("example"), TOKEN_MAX_EXAMPLE, "example"),
    )


def parse_tokens(raw: Any) -> Tokens:
    """Validate the ``tokens`` object; it is refused whole when any part is off.

    Args:
        raw: The parsed ``tokens`` value.

    Returns:
        The object.

    Raises:
        PlainError: When it is not the shape the judge writes.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("compared"), dict):
        raise PlainError("tokens: expected an object with compared counts")
    not_compared = []
    for record in _token_list(raw.get("not_compared"), None, "not_compared"):
        kinds = record.get("kinds") if isinstance(record, dict) else None
        # Each kind at most once, in the judge's order: that bounds how many lines the gaps can make.
        if not kinds or not isinstance(kinds, list) or kinds != [kind for kind in _TOKEN_KINDS if kind in kinds]:
            raise PlainError("tokens not_compared: expected the kinds")
        reason = one_of(record.get("reason"), tuple(TOKEN_REASONS), "tokens reason")
        not_compared.append((tuple(kinds), reason))
    return Tokens(
        {kind: _token_count(raw["compared"].get(kind), "compared") for kind in _TOKEN_KINDS},
        tuple(not_compared),
        tuple(_token_drift(entry) for entry in _token_list(raw.get("drift"), TOKEN_MAX_DRIFT, "drift")),
        {name: _token_count(raw.get(name), name) for name in _TOKEN_LEFT_OUT},
    )


def token_status_lines(tokens: Tokens) -> list[str]:
    """Say what was checked, what was not and why, and what is unknown.

    Args:
        tokens: The validated object.

    Returns:
        The section's opening sentences; the last says nothing was found only
        when something was checked and there is no drift.
    """
    checked = [f"{words} on {_plural(tokens.compared[kind], 'screen')}" for kind, words in _TOKEN_KINDS.items() if tokens.compared[kind]]
    lines = [TOKENS_INTRO, f"Checked: {join_words(checked)}." if checked else "Nothing was checked."]
    gaps: dict[tuple[tuple[str, ...], str], int] = {}
    for gap in tokens.not_compared:
        gaps[gap] = gaps.get(gap, 0) + 1
    for (kinds, reason), screens in gaps.items():
        words = join_words([_TOKEN_KINDS[kind] for kind in kinds])
        lines.append(f"Not checked on {_plural(screens, 'screen')}: {words} — {reason}.")
    lines.append(TOKENS_FRESHNESS)
    if checked and not tokens.drift and not tokens.left_out["drift_left_out"]:
        lines.append("No colour or font outside the tokens was found in what was checked.")
    return lines


def token_drift_sentence(entry: TokenDrift, mark: Callable[[str], str], name: Callable[[str, Any], str]) -> str:
    """Word one value outside the tokens.

    Args:
        entry: The drift entry.
        mark: Makes an untrusted string safe where the sentence is printed.
        name: Names a screen from its title and state.

    Returns:
        The sentence.
    """
    screens = []
    for title, state in entry.screens:
        label = name(title, state)
        screens.append(mark(label if len(label) <= _TOKEN_NAME_LIMIT else label[:_TOKEN_NAME_LIMIT] + "…"))
    if entry.screens_left_out:
        screens.append(_plural(entry.screens_left_out, "more screen"))
    return (
        f"{_TOKEN_DRIFT_WORDS[entry.kind]} {mark(entry.value)} is not in the tokens: "
        f"{_plural(entry.count, 'element')} on {join_words(screens)}, for example {mark(entry.example)}."
    )


def token_left_out_lines(tokens: Tokens) -> list[str]:
    """Count everything the bounds dropped.

    Args:
        tokens: The validated object.

    Returns:
        One sentence per non-zero count.
    """
    left = tokens.left_out
    lines = []
    if left["drift_left_out"]:
        verb = "is" if left["drift_left_out"] == 1 else "are"
        lines.append(f"{_plural(left['drift_left_out'], 'more value')} outside the tokens {verb} not listed: the list is capped.")
    if left["values_left_out"]:
        verb = "was" if left["values_left_out"] == 1 else "were"
        lines.append(f"{_plural(left['values_left_out'], 'distinct page value')} past the per-screen limit {verb} not checked.")
    if left["elements_left_out"]:
        verb = "was" if left["elements_left_out"] == 1 else "were"
        lines.append(f"{_plural(left['elements_left_out'], 'page element')} past the limit {verb} not read.")
    if left["not_compared_left_out"]:
        verb = "is" if left["not_compared_left_out"] == 1 else "are"
        lines.append(f"{_plural(left['not_compared_left_out'], 'more not-checked record')} {verb} not listed.")
    return lines
