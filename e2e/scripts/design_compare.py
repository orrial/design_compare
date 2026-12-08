"""Design-comparison judge for pages that have a Claude Design export (KAN-227, epic KAN-198 A15).

The measuring spec (``e2e/tests/design_compare.spec.ts``) renders a design page and
the real page side by side and writes, per browser project, the box and the
effective background and border colours of every named region
(``<project>.measure.json``). This script reads those files and the screen map
(``e2e/design_compare/screens.json``) and decides, per region, whether the real page
differs from the design: layout (a box edge or size further apart than a tolerance)
and colour (a CIEDE2000 distance above a tolerance). It writes one
``<project>.fidelity.json`` per project and a ``summary.json``; the pull-request
comment poster (``pr_feedback.py``) turns those into the "Design fidelity" section.
See ``SYSTEM_DESIGN.md``, "Design comparison for exported pages (KAN-227, A15)".

The result is advisory, so every verdict exits 0. Exit 2 means the script's own
input is unusable (missing or malformed map, an unreadable measurement file or one
with the wrong schema). A missing measurement folder is not an error: it means the
spec did not run, which the summary states. Standard library only::

    python3 e2e/scripts/design_compare.py

It logs on standard error.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = 1
AXES = ("x", "y", "w", "h")
# KAN-283: the largest child count the judge accepts; design_plain.MAX_CHILDREN is pinned equal by a contract test.
MAX_CHILDREN = 1000
# KAN-284: the measured texts accepted per side, their longest normalised length and the shown entries per side.
# The render contract pins MAX_TEXTS to design_measure.MAX_TEXTS, MAX_SHOWN_TEXTS to design_plain.MAX_TEXTS_SHOWN,
# and MAX_TEXT_LEN to both the collector and the plain layer's DISPLAY cap.
MAX_TEXTS = 200
MAX_TEXT_LEN = 40
MAX_SHOWN_TEXTS = 40
# The show rule (KAN-284): a text is worth showing only when it is made of letters and single spaces, so
# fixture data (repository names, amounts, dates) is counted as hidden instead of listed.
_SHOWN_TEXT = re.compile(r"[a-z]+( [a-z]+)*\Z")
# KAN-279: the clickable items accepted per side, and the entries the record shows. The render contract pins
# MAX_NAV_ITEMS to design_measure.MAX_NAV_ITEMS and MAX_SHOWN_NAV to design_plain.MAX_NAV_SHOWN; a label has the
# texts' length limit (MAX_TEXT_LEN), so one rule covers both.
MAX_NAV_ITEMS = 60
MAX_SHOWN_NAV = 60
# A fingerprint is the first 16 hex digits of a hash of a design screen's visible text.
_FINGERPRINT = re.compile(r"[0-9a-f]{16}\Z")
# A route is an in-portal path and query ("//host/..." would be another site); a host is what an outside link names.
_ROUTE = re.compile(r"/(?!/)[^\s\x00-\x1f]{0,199}\Z")
_HOST = re.compile(r"[a-z0-9.:-]{1,100}\Z")
# KAN-336: the hosts the design names for the public site. The prototype's addresses are illustrative (SYSTEM_DESIGN
# D15: the site and the console share the portal's one origin, the console under /console), so a design link to one
# of these hosts names the portal's route of the same path; a link to any other host is another site.
DESIGN_SITE_HOSTS = frozenset({"orrial.dev", "www.orrial.dev"})
# KAN-299: the sides an `expected_clicks` entry may name, the longest reason, and the side each kind of navigation line
# has. A `same` line has no side: it is never a difference, so nothing can hide it.
EXPECTED_SIDES = ("design", "page", "both")
MAX_REASON_LEN = 200
_RESULT_SIDE = {"only_design": "design", "only_page": "page", "differs": "both", "unmapped": "both"}
DEFAULT_MAP = Path("e2e/design_compare/screens.json")
DEFAULT_MEASURE_DIR = Path("e2e/design-compare/measure")
DEFAULT_OUT_DIR = Path("e2e/design-compare/report")
# The browser projects of e2e/playwright.config.ts (a contract test keeps the two lists equal). A project with no
# measurement file means its run never produced one, which the summary names instead of passing for clean.
EXPECTED_PROJECTS = ("chromium-desktop", "firefox-desktop", "webkit-desktop", "iphone", "pixel")

# White point of the D65 illuminant, the one sRGB is defined against.
_WHITE = (0.95047, 1.0, 1.08883)
_RGB = re.compile(
    r"^rgba?\(\s*([0-9]{1,3})\s*[, ]\s*([0-9]{1,3})\s*[, ]\s*([0-9]{1,3})\s*(?:[,/]\s*([0-9.]+%?)\s*)?\)\Z"
)
_PROJECT = re.compile(r"[A-Za-z0-9_-]{1,64}")


class InputError(Exception):
    """Raised when the script's own input (map or measurement) is unusable."""


# ---------------------------------------------------------------------------
# Colour
# ---------------------------------------------------------------------------


def parse_css_colour(text: str) -> tuple[int, int, int] | None:
    """Read an ``rgb()`` or ``rgba()`` colour string.

    Args:
        text: A computed-style colour such as ``rgb(18, 20, 23)``.

    Returns:
        The red, green and blue channels, or ``None`` for a fully transparent
        colour (``transparent`` or an alpha of zero).

    Raises:
        ValueError: When the text is not a colour this script reads, or a channel
            is outside 0 to 255.
    """
    stripped = text.strip().lower() if isinstance(text, str) else ""
    if stripped == "transparent":
        return None
    match = _RGB.match(stripped)
    if match is None:
        raise ValueError(f"unreadable colour {text!r}")
    channels = tuple(int(match.group(i)) for i in (1, 2, 3))
    if any(channel > 255 for channel in channels):
        raise ValueError(f"unreadable colour {text!r}: channel above 255")
    alpha = match.group(4)
    # An alpha of zero means "no colour here", whatever the channels say.
    if alpha is not None and float(alpha.rstrip("%")) == 0:
        return None
    return channels  # type: ignore[return-value]


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert an sRGB colour to CIE L*a*b* under D65.

    Args:
        rgb: Red, green and blue channels, 0 to 255.

    Returns:
        The lightness L* and the a* and b* axes.
    """
    # Undo the sRGB transfer curve to get linear light.
    linear = []
    for channel in rgb:
        c = channel / 255.0
        linear.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = linear
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b

    def f(t: float) -> float:
        """Apply the Lab companding function to one scaled tristimulus value.

        Args:
            t: A tristimulus value divided by the white point.

        Returns:
            The companded value.
        """
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = f(x / _WHITE[0]), f(y / _WHITE[1]), f(z / _WHITE[2])
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e_2000(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    """Compute the CIEDE2000 colour difference of two L*a*b* colours.

    Follows Sharma, Wu and Dalal, "The CIEDE2000 Color-Difference Formula:
    Implementation Notes, Supplementary Test Data, and Mathematical Observations"
    (2005); the unit tests check it against their published pairs.

    Args:
        lab1: The first colour as lightness, a* and b*.
        lab2: The second colour.

    Returns:
        The difference, zero for equal colours and never negative.
    """
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(c_bar**7 / (c_bar**7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360

    d_l = l2 - l1
    d_c = c2p - c1p
    # The hue difference is undefined when either colour is grey; it then contributes nothing.
    if c1p * c2p == 0:
        d_h = 0.0
    else:
        d_h = h2p - h1p
        if d_h > 180:
            d_h -= 360
        elif d_h < -180:
            d_h += 360
    d_big_h = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(d_h / 2))

    l_bar = (l1 + l2) / 2
    c_bar_p = (c1p + c2p) / 2
    if c1p * c2p == 0:
        h_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        h_bar = (h1p + h2p) / 2
    else:
        h_bar = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2

    t = (
        1
        - 0.17 * math.cos(math.radians(h_bar - 30))
        + 0.24 * math.cos(math.radians(2 * h_bar))
        + 0.32 * math.cos(math.radians(3 * h_bar + 6))
        - 0.20 * math.cos(math.radians(4 * h_bar - 63))
    )
    d_theta = 30 * math.exp(-(((h_bar - 275) / 25) ** 2))
    r_c = 2 * math.sqrt(c_bar_p**7 / (c_bar_p**7 + 25**7))
    s_l = 1 + 0.015 * (l_bar - 50) ** 2 / math.sqrt(20 + (l_bar - 50) ** 2)
    s_c = 1 + 0.045 * c_bar_p
    s_h = 1 + 0.015 * c_bar_p * t
    r_t = -math.sin(math.radians(2 * d_theta)) * r_c
    return math.sqrt((d_l / s_l) ** 2 + (d_c / s_c) ** 2 + (d_big_h / s_h) ** 2 + r_t * (d_c / s_c) * (d_big_h / s_h))


def colour_distance(first: str, second: str) -> float:
    """Measure how far apart two CSS colours look.

    Args:
        first: A computed-style colour, for example ``rgb(18, 20, 23)``.
        second: Another one.

    Returns:
        The CIEDE2000 distance between them.

    Raises:
        ValueError: When either colour is unreadable or fully transparent.
    """
    rgb_a, rgb_b = parse_css_colour(first), parse_css_colour(second)
    if rgb_a is None or rgb_b is None:
        raise ValueError("cannot measure the distance to a transparent colour")
    return delta_e_2000(rgb_to_lab(rgb_a), rgb_to_lab(rgb_b))


# ---------------------------------------------------------------------------
# Regions and screens
# ---------------------------------------------------------------------------


def _axis_tolerance(spec: dict[str, Any], axis: str, defaults: dict[str, Any]) -> float | None:
    """Find the layout tolerance for one axis of one region.

    Args:
        spec: The region's entry in the screen map.
        axis: ``x``, ``y``, ``w`` or ``h``.
        defaults: The map's default tolerances.

    Returns:
        The tolerance in CSS pixels, or ``None`` when the axis is switched off.
    """
    setting = spec.get("layout_px", defaults["layout_px"])
    if isinstance(setting, dict):
        # A per-axis table: an axis it does not name falls back to the map default.
        return setting[axis] if axis in setting else defaults["layout_px"]
    return setting


def _label(spec: dict[str, Any]) -> str:
    """Find the words a person reads for a region.

    Args:
        spec: The region's entry in the screen map.

    Returns:
        The entry's display ``label``; when the map has none (a contract test keeps that from
        happening for marked screens) the region id written as words, for example ``meter first``.
    """
    label = spec.get("label")
    return label if isinstance(label, str) and label.strip() else str(spec["name"]).replace("_", " ")


def _checked(spec: dict[str, Any], defaults: dict[str, Any]) -> list[str]:
    """List what the judge actually compares on one region.

    Args:
        spec: The region's entry in the screen map.
        defaults: The map's default tolerances.

    Returns:
        Any of ``left edge``, ``top edge``, ``width``, ``height`` and ``colour``, in that order, left
        out when the map switches that axis or the colours off, then ``item count`` when the region is a
        counted container (KAN-283), so a report can say what a match covers.
    """
    words = {"x": "left edge", "y": "top edge", "w": "width", "h": "height"}
    checked = [words[axis] for axis in AXES if _axis_tolerance(spec, axis, defaults) is not None]
    checked += [] if spec.get("colours") is False else ["colour"]
    return checked + (["item count"] if _is_counted(spec) else [])


class CountError(ValueError):
    """A container's ``children`` measurement is unusable; the message names the side."""


def _compares_box(spec: dict[str, Any], defaults: dict[str, Any]) -> bool:
    """Tell whether anything is compared on a region's own box (KAN-283).

    A region whose every axis and whose colours are switched off is there only for its child count. Nothing
    about its box was compared, so it must not count as covering the blocks inside it (KAN-282): "covered"
    means "a listed region compared this area", the same reason a region that matched nothing covers nothing.

    Args:
        spec: The region's entry in the screen map.
        defaults: The map's default tolerances.

    Returns:
        ``True`` when any axis is compared or the colours are.
    """
    return any(_axis_tolerance(spec, axis, defaults) is not None for axis in AXES) or spec.get("colours") is not False


def _is_counted(spec: dict[str, Any]) -> bool:
    """Tell whether the judge counts the children of a region (KAN-283).

    Args:
        spec: The region's entry in the screen map.

    Returns:
        ``True`` for a region marked ``container: true`` whose ``counts`` is not ``false``.
    """
    return spec.get("container") is True and spec.get("counts") is not False


def _children(region: dict[str, Any], side: str) -> int:
    """Read one side's child count of a container region.

    Args:
        region: The region as measured on that side.
        side: ``design`` or ``page``, for the message.

    Returns:
        The count.

    Raises:
        CountError: When ``children`` is absent, not an integer (a bool is not one), negative, or above
            :data:`MAX_CHILDREN`. The spec always writes it for a container, so an absence is a producer bug
            (or output of an older spec) and must not read as "the counts match".
    """
    value = region.get("children")
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_CHILDREN:
        raise CountError(f"{side} children is not a count from 0 to {MAX_CHILDREN}")
    return value


def _count_findings(spec: dict[str, Any], design: dict[str, Any], app: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare how many items a container holds in the design and on the page.

    Args:
        spec: The region's entry in the screen map.
        design: The region as measured in the design.
        app: The region as measured on the real page.

    Returns:
        One ``count`` finding when the numbers differ, otherwise an empty list (also for a region that
        is not counted).

    Raises:
        CountError: When a counted container's ``children`` is unusable on either side.
    """
    if not _is_counted(spec):
        return []
    count_d, count_a = _children(design, "design"), _children(app, "page")
    if count_d == count_a:
        return []
    return [
        {
            "kind": "count",
            "region": spec["name"],
            "label": _label(spec),
            "design": count_d,
            "app": count_a,
            "text": f"{count_d} items in the design and {count_a} on the page",
        }
    ]


def _missing(spec: dict[str, Any], side: str) -> dict[str, Any]:
    """Build the finding for a region that was not found.

    Args:
        spec: The region's entry in the screen map.
        side: ``design``, ``app`` or ``both``.

    Returns:
        The finding.
    """
    where = {"design": "in the design", "app": "on the real page", "both": "on either side"}[side]
    return {
        "kind": "missing",
        "region": spec["name"],
        "label": _label(spec),
        "side": side,
        "text": f"not found {where}",
    }


def _colour_findings(
    spec: dict[str, Any], design: dict[str, Any], app: dict[str, Any], defaults: dict[str, Any]
) -> list[dict[str, Any]]:
    """Compare the background and border colours of one region.

    Args:
        spec: The region's entry in the screen map.
        design: The region as measured in the design.
        app: The region as measured on the real page.
        defaults: The map's default tolerances.

    Returns:
        The colour findings, possibly empty.

    Raises:
        ValueError: When a colour string cannot be read.
    """
    tolerance = spec.get("delta_e", defaults["delta_e"])
    findings: list[dict[str, Any]] = []
    for prop, label in (("bg", "background"), ("border", "border")):
        raw_d, raw_a = design.get(prop), app.get(prop)
        col_d = parse_css_colour(raw_d) if raw_d is not None else None
        col_a = parse_css_colour(raw_a) if raw_a is not None else None
        if col_d is None and col_a is None:
            continue
        if col_d is None or col_a is None:
            side = "design" if col_d is None else "app"
            findings.append(
                {
                    "kind": "colour_missing",
                    "region": spec["name"],
                    "label": _label(spec),
                    "property": prop,
                    "side": side,
                    "design": raw_d,
                    "app": raw_a,
                    "text": f"{label} colour only on the {'real page' if side == 'design' else 'design'}",
                }
            )
            continue
        distance = delta_e_2000(rgb_to_lab(col_d), rgb_to_lab(col_a))
        # Compare the exact value; only the reported one is rounded.
        if distance > tolerance:
            findings.append(
                {
                    "kind": "colour",
                    "region": spec["name"],
                    "label": _label(spec),
                    "property": prop,
                    "design": raw_d,
                    "app": raw_a,
                    "delta_e": round(distance, 2),
                    "tolerance": tolerance,
                    "text": f"{label} colour differs by ΔE {distance:.1f} (tolerance {tolerance})",
                }
            )
    return findings


def compare_region(
    spec: dict[str, Any],
    design: dict[str, Any],
    app: dict[str, Any],
    defaults: dict[str, Any],
    *,
    design_anchor: dict[str, float] | None = None,
    app_anchor: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Compare one region of the design with the same region of the real page.

    Args:
        spec: The region's entry in the screen map (``name`` and optional
            ``layout_px``, ``delta_e``, ``relative_to``, ``colours``, ``container`` and ``counts``; a
            ``colours`` of ``False`` skips the colour check, and a ``container`` has its children counted
            unless ``counts`` is ``False``).
        design: The region as measured in the design: ``box``, ``bg``, ``border`` and, for a container,
            ``children``.
        app: The region as measured on the real page.
        defaults: The map's default tolerances (``layout_px`` and ``delta_e``).
        design_anchor: The box of the region named by ``relative_to``, design side.
        app_anchor: The same on the real page. When either anchor is missing the
            x and y axes are skipped and only the size is compared.

    Returns:
        The findings; an empty list when the region matches.

    Raises:
        ValueError: When a colour string cannot be read.
    """
    box_d, box_a = design.get("box"), app.get("box")

    # A region that is absent says so once and nothing else: there is nothing to compare.
    if box_d is None and box_a is None:
        return [_missing(spec, "both")]
    if box_d is None or box_a is None:
        return [_missing(spec, "design" if box_d is None else "app")]

    findings: list[dict[str, Any]] = []
    relative = bool(spec.get("relative_to"))
    for axis in AXES:
        tolerance = _axis_tolerance(spec, axis, defaults)
        if tolerance is None:
            continue
        value_d, value_a = box_d[axis], box_a[axis]
        # A position relative to an anchor is the distance from the anchor's corner on each side.
        if relative and axis in ("x", "y"):
            if design_anchor is None or app_anchor is None:
                continue
            value_d, value_a = value_d - design_anchor[axis], value_a - app_anchor[axis]
        delta = round(value_a - value_d, 2)
        if abs(delta) > tolerance:
            names = {"x": "left edge", "y": "top edge", "w": "width", "h": "height"}
            finding = {
                "kind": "layout",
                "region": spec["name"],
                "label": _label(spec),
                "axis": axis,
                "design": value_d,
                "app": value_a,
                "delta": delta,
                "tolerance": tolerance,
                "text": f"{names[axis]} is {value_d} in the design and {value_a} on the page ({delta:+} px)",
            }
            # A position taken from an anchor is only meaningful with the anchor's name next to it.
            if relative and axis in ("x", "y"):
                finding["relative_to"] = spec["relative_to"]
            findings.append(finding)
    # How many items a container holds (KAN-283); before the colour early return so `colours: false` cannot skip it.
    findings += _count_findings(spec, design, app)
    # A wrapper that paints nothing in one version has no colour worth comparing: the map can switch it off.
    if spec.get("colours") is False:
        return findings
    return findings + _colour_findings(spec, design, app, defaults)


# ---------------------------------------------------------------------------
# Blocks (KAN-282)
# ---------------------------------------------------------------------------

# The cap on the blocks collected per side (the measuring helper caps the same way; a contract test keeps the two
# equal), and the bound on every box number (the report builder's BOX_LIMIT; the contract test pins the equality).
MAX_BLOCKS = 200
BLOCK_LIMIT = 100_000


def _contains_box(outer: dict[str, float], inner: dict[str, float]) -> bool:
    """Whether one box contains or equals another.

    Args:
        outer: The candidate container.
        inner: The candidate contained box.

    Returns:
        True when every edge of ``inner`` lies inside or on ``outer``.
    """
    return (
        outer["x"] <= inner["x"]
        and outer["y"] <= inner["y"]
        and outer["x"] + outer["w"] >= inner["x"] + inner["w"]
        and outer["y"] + outer["h"] >= inner["y"] + inner["h"]
    )


def classify_blocks(
    blocks: list[dict[str, float]], region_boxes: list[dict[str, float] | None]
) -> list[dict[str, float]]:
    """Classify measured blocks into the unlisted ones, outermost first.

    Args:
        blocks: The side's blocks in document order, as collected by the spec.
        region_boxes: The listed regions' boxes on the same side, ``None`` for a region
            that was not found.

    Returns:
        The blocks no listed region covers and no earlier unlisted block contains, in
        document order: each uncompared area is named once. A block is covered when a
        region contains it or it contains a region; a region with no box covers
        nothing, since there was nothing there that was compared.
    """
    unlisted: list[dict[str, float]] = []
    for block in blocks:
        if any(
            other is not None and (_contains_box(other, block) or _contains_box(block, other))
            for other in region_boxes
        ):
            continue
        # Equal boxes contain each other, so the earlier block in document order wins.
        if any(_contains_box(kept, block) for kept in unlisted):
            continue
        unlisted.append(block)
    return unlisted


def union_area(boxes: list[dict[str, float]]) -> float:
    """The area of a set of boxes, overlapping parts counted once.

    Args:
        boxes: The boxes; degenerate ones (zero width or height) contribute nothing.

    Returns:
        The union area in square CSS pixels.
    """
    usable = [b for b in boxes if b["w"] > 0 and b["h"] > 0]
    if not usable:
        return 0.0
    # Sweep a vertical line across the x edges; inside each slab, add the covered y runs once.
    edges = sorted({b["x"] for b in usable} | {b["x"] + b["w"] for b in usable})
    total = 0.0
    for left, right in zip(edges, edges[1:], strict=False):
        spans = sorted((b["y"], b["y"] + b["h"]) for b in usable if b["x"] <= left and b["x"] + b["w"] >= right)
        area, run_start, run_end = 0.0, None, None
        for start, end in spans:
            if run_start is None or start > run_end:
                if run_start is not None:
                    area += run_end - run_start
                run_start, run_end = start, end
            elif end > run_end:
                run_end = end
        if run_start is not None:
            area += run_end - run_start
        total += area * (right - left)
    return total


def coverage_percent(region_boxes: list[dict[str, float] | None], page_box: dict[str, float]) -> float:
    """How much of a side's page area the listed regions cover.

    Args:
        region_boxes: The listed regions' boxes on the side, ``None`` for a region that
            was not found.
        page_box: The document scroll box, with ``w`` and ``h`` above zero.

    Returns:
        The percentage, rounded to one decimal. A region reaching past the page counts
        only where it is inside it.

    Raises:
        ValueError: When the page box is not a positive size.
    """
    area = page_box["w"] * page_box["h"]
    if area <= 0:
        raise ValueError("page box is not a positive size")
    # A region is clipped to the page, so a stale box cannot push the share above 100.
    clipped = []
    for box_ in region_boxes:
        if box_ is None:
            continue
        x = max(box_["x"], 0.0)
        y = max(box_["y"], 0.0)
        w = min(box_["x"] + box_["w"], page_box["w"]) - x
        h = min(box_["y"] + box_["h"], page_box["h"]) - y
        if w > 0 and h > 0:
            clipped.append({"x": x, "y": y, "w": w, "h": h})
    return round(union_area(clipped) / area * 100, 1)


def _page_box(raw: Any, what: str) -> dict[str, float]:
    """Validate one side's page box.

    Args:
        raw: The parsed ``page_box`` value.
        what: Which side, for the message.

    Returns:
        The width and height, both above zero.

    Raises:
        ValueError: When it is not an object of two finite positive numbers within
            :data:`BLOCK_LIMIT`.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"{what}: page box is not an object")
    out: dict[str, float] = {}
    for key in ("w", "h"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{what}: page box {key} is not a number")
        number = float(value)
        if not math.isfinite(number) or number <= 0 or number > BLOCK_LIMIT:
            raise ValueError(f"{what}: page box {key} out of range")
        out[key] = number
    return out


def _block_box(raw: Any, what: str, index: int) -> dict[str, float]:
    """Validate one collected block box.

    Args:
        raw: The parsed block.
        what: Which side, for the message.
        index: The block's position, for the message.

    Returns:
        The box with float values.

    Raises:
        ValueError: When it is not an object of four finite numbers within
            :data:`BLOCK_LIMIT`, or a size is negative.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"{what}: block {index} is not an object")
    out: dict[str, float] = {}
    for key in ("x", "y", "w", "h"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{what}: block {index} {key} is not a number")
        number = float(value)
        if not math.isfinite(number) or abs(number) > BLOCK_LIMIT or (key in ("w", "h") and number < 0):
            raise ValueError(f"{what}: block {index} {key} out of range")
        out[key] = number
    return out


def _side_blocks(
    side: dict[str, Any], what: str, region_boxes: list[dict[str, float] | None]
) -> dict[str, Any] | None:
    """Validate one side's blocks and judge them against that side's listed regions.

    Args:
        side: The measured ``design`` or ``app`` object.
        what: Which side, for the messages.
        region_boxes: The listed regions' boxes on the same side.

    Returns:
        The record (``coverage``, ``unlisted``, ``truncated``, ``page_height``), or ``None`` when the
        side carries no block data at all (an older producer).

    Raises:
        ValueError: When any part of the block data is malformed.
    """
    if not any(key in side for key in ("blocks", "page_box", "truncated")):
        return None
    raw_blocks = side.get("blocks")
    if not isinstance(raw_blocks, list) or len(raw_blocks) > MAX_BLOCKS:
        raise ValueError(f"{what}: blocks must be a list of at most {MAX_BLOCKS}")
    boxes = [_block_box(raw, what, index) for index, raw in enumerate(raw_blocks)]
    truncated = side.get("truncated", 0)
    if isinstance(truncated, bool) or not isinstance(truncated, int) or not 0 <= truncated <= BLOCK_LIMIT:
        raise ValueError(f"{what}: truncated is not a count")
    page = _page_box(side.get("page_box"), what)
    return {
        "coverage": coverage_percent(region_boxes, page),
        "unlisted": classify_blocks(boxes, region_boxes),
        "truncated": truncated,
        # The side's document height (KAN-332), so the readers can state how much taller or shorter the page is.
        "page_height": page["h"],
    }


def _blocks_record(
    screen: dict[str, Any],
    sides: list[dict[str, Any]],
    region_boxes: list[list[dict[str, float] | None]],
) -> dict[str, Any] | None:
    """Judge both sides' blocks into the fidelity record.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        sides: The measured ``design`` and ``app`` objects.
        region_boxes: The listed regions' boxes, design side then page side.

    Returns:
        The record for the fidelity result, or ``None`` when neither side carries
        block data.

    Raises:
        ValueError: When only one side carries block data, or any of it is malformed.
    """
    design = _side_blocks(sides[0], "design blocks", region_boxes[0])
    app = _side_blocks(sides[1], "page blocks", region_boxes[1])
    if design is None and app is None:
        return None
    if design is None or app is None:
        raise ValueError("blocks on one side only")
    # A design drawn in its own window (KAN-332): the document height never falls below the window, so the two
    # heights would differ by the window setting, not by the page.
    if "viewport" in screen.get("design", {}):
        del design["page_height"], app["page_height"]
    return {"design": design, "app": app}


# ---------------------------------------------------------------------------
# Texts (KAN-284)
# ---------------------------------------------------------------------------


def _side_texts(side: dict[str, Any], what: str, region_names: set[str]) -> dict[str, Any] | None:
    """Validate one side's measured texts.

    Args:
        side: The measured ``design`` or ``app`` object.
        what: Which side, for the messages.
        region_names: The names of the regions the screen compares.

    Returns:
        The validated entries as ``(text, region)`` pairs and the truncation count, or ``None`` when the
        side carries no texts key at all (an older producer).

    Raises:
        ValueError: When the texts are present but malformed: not an object, over the caps, a text that is
            not a short string, a region that names no region of the screen, or a truncation that is not a
            count.
    """
    if "texts" not in side:
        return None
    raw = side["texts"]
    if not isinstance(raw, dict):
        raise ValueError(f"{what}: texts is not an object")
    entries_raw = raw.get("screen")
    if not isinstance(entries_raw, list) or len(entries_raw) > MAX_TEXTS:
        raise ValueError(f"{what}: texts screen must be a list of at most {MAX_TEXTS}")
    entries: list[tuple[str, str | None]] = []
    for index, entry in enumerate(entries_raw):
        if not isinstance(entry, dict):
            raise ValueError(f"{what}: text {index} is not an object")
        value = entry.get("text")
        if not isinstance(value, str) or not value or len(value) > MAX_TEXT_LEN:
            raise ValueError(f"{what}: text {index} is not a string of 1 to {MAX_TEXT_LEN} characters")
        region = entry.get("region")
        if region is not None and (not isinstance(region, str) or region not in region_names):
            raise ValueError(f"{what}: text {index} names a region the screen does not compare")
        entries.append((value, region))
    truncated = raw.get("truncated", 0)
    if isinstance(truncated, bool) or not isinstance(truncated, int) or not 0 <= truncated <= BLOCK_LIMIT:
        raise ValueError(f"{what}: truncated is not a count")
    return {"entries": entries, "truncated": truncated}


def _texts_record(screen: dict[str, Any], sides: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Judge both sides' texts into the one-sided record.

    Strings are compared as sets, deduplicated with the first occurrence's region; strings attributed to a
    region with ``texts: false`` are dropped entirely (off is off, they are not hidden), and the rest are
    split by the show rule into the shown entries (capped) and a hidden count. The record is written only
    when it has something to state.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        sides: The measured ``design`` and ``app`` objects.

    Returns:
        The record for the fidelity result, or ``None`` when neither side carried texts, or when nothing is
        one-sided and nothing was dropped.

    Raises:
        ValueError: When only one side carries texts, or any of it is malformed.
    """
    names = {spec["name"] for spec in screen.get("regions", [])}
    design = _side_texts(sides[0], "design texts", names)
    app = _side_texts(sides[1], "page texts", names)
    if design is None and app is None:
        return None
    if design is None or app is None:
        raise ValueError("texts on one side only")
    switched = {spec["name"] for spec in screen.get("regions", []) if spec.get("texts") is False}

    def one_sided(
        entries: list[tuple[str, str | None]], other: list[tuple[str, str | None]]
    ) -> list[tuple[str, str | None]]:
        """List one side's unique strings the other side lacks, minus the switched-off regions' strings."""
        elsewhere = {value for value, _ in other}
        seen: set[str] = set()
        kept: list[tuple[str, str | None]] = []
        for value, region in entries:
            if value in elsewhere or value in seen:
                continue
            seen.add(value)
            if region is not None and region in switched:
                continue
            kept.append((value, region))
        return kept

    def split(entries: list[tuple[str, str | None]]) -> tuple[list[tuple[str, str | None]], int]:
        """Split the one-sided entries into the shown ones (the show rule, capped) and a hidden count."""
        shown = [entry for entry in entries if _SHOWN_TEXT.fullmatch(entry[0])][:MAX_SHOWN_TEXTS]
        return shown, len(entries) - len(shown)

    design_shown, design_hidden = split(one_sided(design["entries"], app["entries"]))
    app_shown, app_hidden = split(one_sided(app["entries"], design["entries"]))
    record = {
        "design": [{"text": value, "region": region} for value, region in design_shown],
        "app": [{"text": value, "region": region} for value, region in app_shown],
        "design_hidden": design_hidden,
        "app_hidden": app_hidden,
        "design_truncated": design["truncated"],
        "app_truncated": app["truncated"],
    }
    if not any(
        (
            record["design"],
            record["app"],
            record["design_hidden"],
            record["app_hidden"],
            record["design_truncated"],
            record["app_truncated"],
        )
    ):
        return None
    return record


def _nav_count(value: Any, what: str) -> int:
    """Validate a count carried by the navigation measurement.

    Args:
        value: The value read from the measurement.
        what: Where it was read, for the message.

    Returns:
        The count.

    Raises:
        ValueError: When it is not an integer from 0 to :data:`BLOCK_LIMIT` (a boolean is not a count).
    """
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= BLOCK_LIMIT:
        raise ValueError(f"{what} is not a count")
    return value


def _side_navigation(raw: Any, what: str, *, page: bool) -> dict[str, Any]:
    """Validate one side's measured navigation.

    Args:
        raw: The ``design`` or ``app`` object of the screen's ``navigation`` value.
        what: Which side, for the messages.
        page: ``True`` for the real page (items carry a route or a host), ``False`` for the design
            (a clicked item carries the fingerprint of the screen the click landed on, a read link its ``host`` and
            ``path`` (KAN-336), and the side its own ``here``).

    Returns:
        ``items`` (validated entries, in measurement order), ``truncated`` and, for the design, ``here``.

    Raises:
        ValueError: When the side is not an object, an item is malformed, there are more than
            :data:`MAX_NAV_ITEMS` of them, or a count or fingerprint is not what the spec writes.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"{what}: navigation is not an object")
    items_raw = raw.get("items")
    if not isinstance(items_raw, list) or len(items_raw) > MAX_NAV_ITEMS:
        raise ValueError(f"{what}: items must be a list of at most {MAX_NAV_ITEMS}")
    items: list[dict[str, Any]] = []
    for index, entry in enumerate(items_raw):
        where = f"{what} item {index}"
        if not isinstance(entry, dict):
            raise ValueError(f"{where} is not an object")
        label = entry.get("label")
        if not isinstance(label, str) or not label or len(label) > MAX_TEXT_LEN:
            raise ValueError(f"{where}: label is not a string of 1 to {MAX_TEXT_LEN} characters")
        kind = entry.get("kind")
        if kind not in ("button", "link"):
            raise ValueError(f"{where}: kind is neither button nor link")
        if not page:
            if "host" in entry or "path" in entry:
                # A design link to another address is read, never clicked (KAN-336): it names a host and a path.
                host, path = entry.get("host"), entry.get("path")
                if kind != "link" or "landing" in entry:
                    raise ValueError(f"{where}: a read design item is a link without a landing")
                if not (isinstance(host, str) and _HOST.fullmatch(host)):
                    raise ValueError(f"{where}: host is not a plain host")
                if not (isinstance(path, str) and _ROUTE.fullmatch(path)):
                    raise ValueError(f"{where}: path is not a path")
                items.append({"label": label, "kind": kind, "landing": None, "host": host, "path": path})
                continue
            landing = entry.get("landing")
            if not isinstance(landing, str) or not _FINGERPRINT.fullmatch(landing):
                raise ValueError(f"{where}: landing is not a fingerprint")
            items.append({"label": label, "kind": kind, "landing": landing, "host": None, "path": None})
            continue
        route, external = entry.get("route"), entry.get("external")
        # A link names exactly one destination, a button none: anything else is a producer fault.
        if kind == "button" and (route is not None or external is not None):
            raise ValueError(f"{where}: a button has no destination")
        if kind == "link" and (route is None) == (external is None):
            raise ValueError(f"{where}: a link names exactly one of a route and a host")
        if route is not None and not (isinstance(route, str) and _ROUTE.fullmatch(route)):
            raise ValueError(f"{where}: route is not a path of the portal")
        if external is not None and not (isinstance(external, str) and _HOST.fullmatch(external)):
            raise ValueError(f"{where}: host is not a plain host")
        items.append({"label": label, "kind": kind, "route": route, "external": external})
    side: dict[str, Any] = {"items": items, "truncated": _nav_count(raw.get("truncated", 0), f"{what}: truncated")}
    if not page:
        here = raw.get("here")
        if not isinstance(here, str) or not _FINGERPRINT.fullmatch(here):
            raise ValueError(f"{what}: here is not a fingerprint")
        side["here"] = here
    return side


def navigation_context(screens: list[dict[str, Any]], measured_by_id: dict[Any, Any]) -> dict[str, Any]:
    """Build the table that turns a design landing into a route, from the screens measured in one run.

    Each marked screen's own measurement already reaches its design state and records its fingerprint
    (``here``), so a click that lands on the same text lands on that screen, without visiting it again. Two
    screens with one fingerprint but different routes make the fingerprint ambiguous and it names nothing.

    Args:
        screens: The marked screens of the map.
        measured_by_id: The project's measured screens by id.

    Returns:
        ``landings`` (fingerprint to ``(route, title)``, or ``None`` when ambiguous) and ``routes`` (every
        route a measured screen is paired with, to its title, or ``None`` when screens of that route differ
        in title).
    """
    landings: dict[str, tuple[str, str] | None] = {}
    routes: dict[str, str | None] = {}
    for screen in screens:
        measured = measured_by_id.get(screen["id"])
        app = screen.get("app")
        if not isinstance(measured, dict) or measured.get("status") != "measured" or not isinstance(app, dict):
            continue
        # A switched-off screen is not recorded, so no click can be said to land on it.
        if screen.get("navigation") is False:
            continue
        route = app.get("route")
        raw_nav = measured.get("navigation")
        design = raw_nav.get("design") if isinstance(raw_nav, dict) else None
        here = design.get("here") if isinstance(design, dict) else None
        if not isinstance(route, str) or not isinstance(here, str) or not _FINGERPRINT.fullmatch(here):
            continue
        title = screen.get("title")
        title = title if isinstance(title, str) and title.strip() else str(screen["id"]).replace("_", " ")
        known = landings.get(here, (route, title))
        landings[here] = known if known is not None and known[0] == route else None
        routes[route] = title if routes.get(route, title) == title else None
    return {"landings": landings, "routes": routes}


def _design_destination(item: dict[str, Any], here: str, context: dict[str, Any]) -> dict[str, Any]:
    """Say where a design click went.

    Args:
        item: A validated design item.
        here: The screen's own fingerprint.
        context: The table from :func:`navigation_context`.

    Returns:
        ``stays`` when the text did not change (an action), ``screen`` with the landing screen's title and
        route when the text is a measured screen's, otherwise ``unmapped`` (a screen the map does not list).
        A read link (KAN-336) is ``route`` when its host is the public site's (:data:`DESIGN_SITE_HOSTS`: the
        path is the portal route, with the screen's title when the map names it), else ``external`` (the host).
    """
    if item["host"] is not None:
        if item["host"] in DESIGN_SITE_HOSTS:
            return {"to": "route", "name": context["routes"].get(item["path"]), "route": item["path"]}
        return {"to": "external", "name": item["host"], "route": None}
    if item["landing"] == here:
        return {"to": "stays", "name": None, "route": None}
    landed = context["landings"].get(item["landing"])
    if landed is None:
        return {"to": "unmapped", "name": None, "route": None}
    return {"to": "screen", "name": landed[1], "route": landed[0]}


def _page_destination(item: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Say where a page item goes without clicking it.

    Args:
        item: A validated page item.
        context: The table from :func:`navigation_context`.

    Returns:
        ``route`` (with the screen's title when the map names that route), ``external`` (the host), or
        ``action`` for a button.
    """
    if item["route"] is not None:
        return {"to": "route", "name": context["routes"].get(item["route"]), "route": item["route"]}
    if item["external"] is not None:
        return {"to": "external", "name": item["external"], "route": None}
    return {"to": "action", "name": None, "route": None}


def _navigation_result(
    design: dict[str, Any] | None, page: dict[str, Any] | None, own_route: str | None
) -> str | None:
    """Classify one label from its two destinations.

    Only an item that goes somewhere counts as navigation: a link on the page, a click that moved the design.
    A destination the map cannot name is never turned into a difference: the design carries its state across
    clicks (a quota banner stays), so a landing no screen owns says nothing about the page.

    Args:
        design: The design side's destination, or ``None`` when the design has no clickable item of the label.
        page: The page side's destination, or ``None`` when the page has none.
        own_route: The route of the screen being judged: the design's current menu item stays on its screen
            and the page's links to itself.

    Returns:
        ``same``, ``differs``, ``only_design``, ``only_page``, ``unmapped``, or ``None`` when neither side
        goes anywhere (two actions, or an action on one side only).
    """
    design_goes = design is not None and design["to"] in ("screen", "unmapped", "route", "external")
    page_goes = page is not None and page["to"] in ("route", "external")
    if not design_goes and not page_goes:
        return None
    if design is None:
        return "only_page"
    if page is None:
        return "only_design"
    if design["to"] in ("route", "external"):
        # A read design link (KAN-336) names an address, compared like two page links: the same route exactly, or
        # the same host; anything else, a page button included, is a difference.
        if page["to"] != design["to"]:
            return "differs"
        key = "route" if design["to"] == "route" else "name"
        return "same" if page[key] == design[key] else "differs"
    if design_goes and page_goes:
        if design["to"] == "screen":
            return "same" if page["to"] == "route" and page["route"] == design["route"] else "differs"
        return "unmapped"
    if design_goes:
        # The page item is a button: a design move to a listed screen is a difference, an unlisted one is not guessed.
        return "differs" if design["to"] == "screen" else "unmapped"
    # The page link goes somewhere and the design click does not, unless the link is the screen's own.
    return "same" if page["to"] == "route" and own_route is not None and page["route"] == own_route else "differs"


def _navigation_record(
    screen: dict[str, Any], measured: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any] | None:
    """Judge a screen's measured navigation into the record.

    Items are matched by exact label (the collector normalised them). Per label the design's first item and the
    page's first link (else its first button) stand for it; a label whose items on one side name different
    destinations is not guessed (``unmapped``). Differences are listed before matches, the entries are capped
    at :data:`MAX_SHOWN_NAV` and the rest counted.

    Args:
        screen: The screen's entry in the map; ``navigation: false`` switches the record off, its route is
            what the page's links to itself are compared with, and its ``expected_clicks`` (KAN-299) name the
            lines left out of the record (same label, and the line's side agrees: only in the design, only on
            the page, or on both sides with another or an unlisted destination).
        measured: The measured screen.
        context: The table from :func:`navigation_context`.

    Returns:
        The record for the fidelity result, or ``None`` when the screen is switched off or carries no
        navigation, or when there is nothing to state (no item goes anywhere and nothing was dropped by the
        collection cap).

    Raises:
        ValueError: When the navigation is malformed, or only one side carries it.
    """
    raw = measured.get("navigation")
    if raw is None or screen.get("navigation") is False:
        return None
    if not isinstance(raw, dict) or "design" not in raw or "app" not in raw:
        raise ValueError("navigation on one side only")
    design = _side_navigation(raw["design"], "design", page=False)
    page = _side_navigation(raw["app"], "page", page=True)
    app = screen.get("app")
    own_route = app.get("route") if isinstance(app, dict) else None

    design_by_label: dict[str, dict[str, Any]] = {}
    design_ambiguous: set[str] = set()
    for item in design["items"]:
        held = design_by_label.setdefault(item["label"], item)
        if (held["landing"], held["host"], held["path"]) != (item["landing"], item["host"], item["path"]):
            design_ambiguous.add(item["label"])
    page_by_label: dict[str, dict[str, Any]] = {}
    page_ambiguous: set[str] = set()
    for item in page["items"]:
        held = page_by_label.get(item["label"])
        # A link stands for its label over a button of the same label; otherwise the first item stands.
        if held is None or (held["kind"] == "button" and item["kind"] == "link"):
            page_by_label[item["label"]] = item
        elif item["kind"] == "link" and (held["route"], held["external"]) != (item["route"], item["external"]):
            page_ambiguous.add(item["label"])

    entries: list[dict[str, Any]] = []
    for label in [*design_by_label, *(label for label in page_by_label if label not in design_by_label)]:
        design_dest = (
            _design_destination(design_by_label[label], design["here"], context) if label in design_by_label else None
        )
        page_dest = _page_destination(page_by_label[label], context) if label in page_by_label else None
        result = _navigation_result(design_dest, page_dest, own_route)
        if result is not None:
            if label in design_ambiguous or label in page_ambiguous:
                result = "unmapped"
            entries.append({"label": label, "result": result, "design": design_dest, "page": page_dest})
    # Lines the owner recorded as expected (KAN-299) leave the record, so a report shows only what is new.
    recorded = {(entry["label"], entry["side"]) for entry in screen.get("expected_clicks", [])}
    entries = [entry for entry in entries if (entry["label"], _RESULT_SIDE.get(entry["result"])) not in recorded]
    # Differences first, so the cap drops matches before it drops anything a person has to act on.
    entries.sort(key=lambda entry: entry["result"] == "same")
    record = {
        "items": entries[:MAX_SHOWN_NAV],
        "more": max(0, len(entries) - MAX_SHOWN_NAV),
        "design_truncated": design["truncated"],
        "app_truncated": page["truncated"],
    }
    if not (record["items"] or record["design_truncated"] or record["app_truncated"]):
        return None
    return record


def _error(sid: str, reason: str) -> dict[str, Any]:
    """Build an ``error`` verdict.

    Args:
        sid: The screen id.
        reason: Why the screen could not be judged.

    Returns:
        The screen result.
    """
    return {"id": sid, "verdict": "error", "reason": reason, "findings": []}


def judge_screen(
    screen: dict[str, Any],
    measured: dict[str, Any] | None,
    defaults: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decide the verdict of one marked screen in one project.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        measured: The screen as the spec measured it, or ``None`` when the
            measurement file has no entry for it.
        defaults: The map's default tolerances.
        context: The run's navigation table (:func:`navigation_context`), so a click can be resolved against
            the other screens' own states; the screen's own alone when omitted.

    Returns:
        A result with ``id``, ``title`` (the screen's display name), ``verdict`` (``match``,
        ``differs``, ``not_compared`` or ``error``), ``findings``, ``regions`` (every region the
        screen compares, as ``name``, display ``label`` and what is ``checked``, so a reader can list
        the ones that match), and a ``reason`` when the verdict is not a plain match or difference.
    """
    result = _judge_measured(screen, measured, defaults, context)
    title = screen.get("title")
    result["title"] = title if isinstance(title, str) and title.strip() else str(screen["id"]).replace("_", " ")
    result["regions"] = [
        {"name": spec["name"], "label": _label(spec), "checked": _checked(spec, defaults)}
        for spec in screen.get("regions", [])
    ]
    return result


def _judge_measured(
    screen: dict[str, Any],
    measured: dict[str, Any] | None,
    defaults: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decide the verdict of one marked screen, without the display names.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        measured: The screen as the spec measured it, or ``None`` when absent.
        defaults: The map's default tolerances.
        context: The run's navigation table (:func:`navigation_context`); the screen's own when omitted.

    Returns:
        ``id``, ``verdict``, ``findings`` and, for a verdict that is not a plain match or difference,
        a ``reason``; :func:`judge_screen` adds the display names.
    """
    sid = screen["id"]
    if measured is None:
        return _error(sid, "no measurement for this screen")
    status = measured.get("status")
    if status == "skipped":
        return {"id": sid, "verdict": "not_compared", "reason": str(measured.get("reason", "skipped")), "findings": []}
    if status != "measured":
        return _error(sid, f"unknown measurement status {status!r}")
    sides = [measured.get("design"), measured.get("app")]
    if not all(isinstance(s, dict) and isinstance(s.get("regions"), dict) for s in sides):
        return _error(sid, "measurement lacks the design or the app side")
    regions_d, regions_a = sides[0]["regions"], sides[1]["regions"]

    findings: list[dict[str, Any]] = []
    for spec in screen.get("regions", []):
        name = spec["name"]
        if name not in regions_d or name not in regions_a:
            return _error(sid, f"region {name} is missing from the measurement")
        anchor = spec.get("relative_to")
        try:
            findings += compare_region(
                spec,
                regions_d[name],
                regions_a[name],
                defaults,
                design_anchor=regions_d.get(anchor, {}).get("box") if anchor else None,
                app_anchor=regions_a.get(anchor, {}).get("box") if anchor else None,
            )
        except CountError as exc:
            # The count's own message names the side and the rule, so the owner can tell a producer bug from a bad box.
            return _error(sid, f"region {name}: {exc}")
        except (ValueError, KeyError, TypeError) as exc:
            # A malformed box or colour in one screen is that screen's error, not a crash of the whole judge.
            return _error(sid, f"region {name}: malformed measurement ({type(exc).__name__})")

    # The blocks no listed region covers (KAN-282): measured alongside the regions, judged only geometrically.
    try:
        blocks = _blocks_record(
            screen,
            sides,
            [
                # A region compared only by its count (every axis and the colours off) covers nothing (KAN-283).
                [
                    regions_d[spec["name"]].get("box") if _compares_box(spec, defaults) else None
                    for spec in screen.get("regions", [])
                ],
                [
                    regions_a[spec["name"]].get("box") if _compares_box(spec, defaults) else None
                    for spec in screen.get("regions", [])
                ],
            ],
        )
    except (ValueError, KeyError, TypeError) as exc:
        return _error(sid, f"blocks: {exc}")
    # The texts found on one side only (KAN-284): judged like the blocks, a record beside the findings,
    # never a verdict of its own.
    try:
        texts = _texts_record(screen, sides)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(sid, f"texts: {exc}")
    # Where the clicks lead (KAN-279): a third advisory record, resolved against the whole run's screens.
    try:
        navigation = _navigation_record(
            screen, measured, context if context is not None else navigation_context([screen], {sid: measured})
        )
    except (ValueError, KeyError, TypeError) as exc:
        return _error(sid, f"navigation: {exc}")
    result = {"id": sid, "verdict": "differs" if findings else "match", "findings": findings}
    if blocks is not None:
        result["blocks"] = blocks
    if texts is not None:
        result["texts"] = texts
    if navigation is not None:
        result["navigation"] = navigation
    return result


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def _read_json(path: Path, label: str) -> Any:
    """Read a JSON file.

    Args:
        path: The file.
        label: What the file is, for the error message.

    Returns:
        The parsed value.

    Raises:
        InputError: When the file is missing or is not JSON.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"unreadable {label} {path}: {exc}") from exc


def _check_count_keys(region: dict[str, Any], path: Path) -> None:
    """Check a region's child-count keys (KAN-283).

    ``container`` must be a boolean. ``counts`` may only be ``false`` and only on a container: spelling
    the default (``true``) is noise, and a switch on a region that is never counted would read as if it did
    something.

    Args:
        region: One region entry of a screen.
        path: The map file, for the message.

    Raises:
        InputError: When either key is misspelled or ``counts`` sits on a region that is not a container.
    """
    container = region.get("container", False)
    if not isinstance(container, bool):
        raise InputError(f"screen map {path}: container must be true or false")
    # `counts` must be present-and-False or absent; `None`, 0 and True are all refused.
    if "counts" in region and (region["counts"] is not False or not container):
        raise InputError(f"screen map {path}: counts may only be false, and only on a container region")


def _check_texts_key(region: dict[str, Any], path: Path) -> None:
    """Check a region's ``texts`` switch (KAN-284).

    Like ``counts``, it may only be ``false``: spelling the default would be noise, and any other value is a
    typo that would read as if it did something.

    Args:
        region: One region entry of a screen.
        path: The map file, for the message.

    Raises:
        InputError: When ``texts`` is present with any value other than ``false``.
    """
    # `texts` must be present-and-False or absent; None, 0 and True are all refused.
    if "texts" in region and region["texts"] is not False:
        raise InputError(f"screen map {path}: texts may only be false")


def _normalised(label: str) -> str:
    """Write a label the way the page and design readers do.

    Args:
        label: Any text.

    Returns:
        The text in lower case, without digits, with single spaces and no outer space.
    """
    return " ".join(re.sub(r"[0-9]", "", label.lower()).split())


def _check_expected_clicks(screen: dict[str, Any], path: Path) -> None:
    """Check a screen's ``expected_clicks`` list (KAN-299).

    Each entry says why one line of the "where clicks lead" check is not a fault. A wrong entry would hide the
    wrong thing, so the shape is strict: exactly ``label``, ``side`` and ``reason``, a label in the readers'
    normalised form, no label twice, and only on a marked screen that has a real page and keeps its navigation on.

    Args:
        screen: One screen entry of the map.
        path: The map file, for the message.

    Raises:
        InputError: When the list or an entry breaks one of those rules.
    """
    if "expected_clicks" not in screen:
        return
    where = f"screen map {path}: expected_clicks"
    entries = screen["expected_clicks"]
    if not isinstance(entries, list) or not entries:
        raise InputError(f"{where} must be a non-empty list")
    # Nothing could match an entry on a screen that is not compared or has no clicks check, so it is a map error.
    if screen.get("marked") is not True or not isinstance(screen.get("app"), dict) or screen.get("navigation") is False:
        raise InputError(f"{where} is only for a marked screen with a real page and navigation on")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"label", "side", "reason"}:
            raise InputError(f"{where} entries must be objects with exactly label, side and reason")
        label, side, reason = entry["label"], entry["side"], entry["reason"]
        if not isinstance(label, str) or not label or len(label) > MAX_TEXT_LEN or label != _normalised(label):
            raise InputError(f"{where}: a label must be 1 to {MAX_TEXT_LEN} characters in the readers' normalised form")
        if side not in EXPECTED_SIDES:
            raise InputError(f"{where}: side must be one of {', '.join(EXPECTED_SIDES)}")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_REASON_LEN:
            raise InputError(f"{where}: a reason must be 1 to {MAX_REASON_LEN} characters of text")
        if label in seen:
            raise InputError(f"{where}: the label {label!r} is listed twice")
        seen.add(label)


def _check_never_compared(body: dict[str, Any], path: Path) -> None:
    """Check the map's ``never_compared`` list (KAN-332).

    Each entry names something the comparison deliberately does not look at, with the reason, so the omission is
    visible and a contract test can keep it equal to the design document. The key is not called ``not_compared``
    because that word already means a verdict and a total about screen checks that were skipped.

    Args:
        body: The whole map.
        path: The map file, for the message.

    Raises:
        InputError: When the list or an entry breaks one of the shape rules.
    """
    if "never_compared" not in body:
        return
    where = f"screen map {path}: never_compared"
    entries = body["never_compared"]
    if not isinstance(entries, list) or not entries:
        raise InputError(f"{where} must be a non-empty list")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "label", "reason"}:
            raise InputError(f"{where} entries must be objects with exactly name, label and reason")
        name, label, reason = entry["name"], entry["label"], entry["reason"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
            raise InputError(f"{where}: a name must be lower case letters, digits and underscores, 1 to 40 characters")
        # The label is shown to people, so it keeps to the display-title alphabet (KAN-278).
        if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9 -]{1,%d}" % MAX_TEXT_LEN, label):
            raise InputError(f"{where}: a label must be 1 to {MAX_TEXT_LEN} letters, digits, spaces or hyphens")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_REASON_LEN:
            raise InputError(f"{where}: a reason must be 1 to {MAX_REASON_LEN} characters of text")
        if name in seen:
            raise InputError(f"{where}: the name {name!r} is listed twice")
        seen.add(name)


def load_map(path: Path) -> dict[str, Any]:
    """Load and check the screen map.

    Args:
        path: The map file.

    Returns:
        The map.

    Raises:
        InputError: When it is unreadable, has another schema, or lacks the
            default tolerances or the screen list.
    """
    body = _read_json(path, "screen map")
    if not isinstance(body, dict) or body.get("schema") != SCHEMA:
        raise InputError(f"screen map {path} has an unsupported schema")
    defaults = body.get("defaults")
    numbers = isinstance(defaults, dict) and all(
        isinstance(defaults.get(key), (int, float)) and not isinstance(defaults.get(key), bool)
        for key in ("layout_px", "delta_e")
    )
    if not numbers or not isinstance(body.get("screens"), list):
        raise InputError(f"screen map {path} lacks numeric defaults or a screen list")
    # What is deliberately never compared (KAN-332) is checked before any screen, so a bad list cannot hide behind one.
    _check_never_compared(body, path)
    # A zero tolerance would make the readers divide by zero and turn an advisory job red later.
    tolerances = [defaults["layout_px"], defaults["delta_e"]]
    for screen in body["screens"]:
        # The screen-level switch (KAN-279) may only be false: spelling the default is noise.
        if isinstance(screen, dict) and "navigation" in screen and screen["navigation"] is not False:
            raise InputError(f"screen map {path}: navigation may only be false")
        if isinstance(screen, dict):
            _check_expected_clicks(screen, path)
        # The design's product area (KAN-279): one non-empty selector, or the key is absent.
        design = screen.get("design") if isinstance(screen, dict) else None
        if isinstance(design, dict) and "nav_scope" in design:
            scope = design["nav_scope"]
            if not isinstance(scope, str) or not scope.strip():
                raise InputError(f"screen map {path}: nav_scope must be a non-empty selector string")
        regions = screen.get("regions", []) if isinstance(screen, dict) else []
        if not isinstance(regions, list) or not all(isinstance(region, dict) for region in regions):
            raise InputError(f"screen map {path} has regions that are not a list of objects")
        names = [region.get("name") for region in regions]
        for region in regions:
            layout = region.get("layout_px")
            tolerances += [region.get("delta_e"), *(layout.values() if isinstance(layout, dict) else [layout])]
            _check_count_keys(region, path)
            _check_texts_key(region, path)
            # A relative position is taken from another region of the same screen (KAN-284: at the judge too,
            # so the readers' anchor assumption holds for any map, not only the committed one).
            anchor = region.get("relative_to")
            if anchor is not None and (
                not isinstance(anchor, str) or anchor == region.get("name") or anchor not in names
            ):
                raise InputError(f"screen map {path}: relative_to must name another region of the same screen")
    # "not n > 0" also catches NaN, which Python's JSON reader accepts.
    if any(isinstance(n, (int, float)) and not isinstance(n, bool) and not n > 0 for n in tolerances):
        raise InputError(f"screen map {path} has a tolerance of zero or below")
    return body


def load_measurements(folder: Path) -> tuple[bool, dict[str, dict[str, Any]]]:
    """Load every project's measurement file.

    Args:
        folder: The folder the spec wrote ``<project>.measure.json`` files into.

    Returns:
        Whether the folder exists, and the measurements keyed by project name.

    Raises:
        InputError: When a file is unreadable, has another schema, or names a
            project twice or with an unsafe name.
    """
    if not folder.is_dir():
        return False, {}
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.glob("*.measure.json")):
        body = _read_json(path, "measurement")
        if not isinstance(body, dict) or body.get("schema") != SCHEMA or not isinstance(body.get("screens"), list):
            raise InputError(f"measurement {path} has an unsupported schema")
        project = body.get("project")
        # The name becomes a file name in the report folder, so it must be plain.
        if not isinstance(project, str) or not _PROJECT.fullmatch(project):
            raise InputError(f"measurement {path} has an unusable project name")
        if project in found:
            raise InputError(f"two measurement files name the project {project}")
        found[project] = body
    return True, found


def _status_counts(screens: list[dict[str, Any]]) -> dict[str, int]:
    """Count the map's screens by status.

    Args:
        screens: The map's screen entries.

    Returns:
        Counts for ``marked``, ``not_marked`` and ``no_counterpart``.
    """
    counts = {"marked": 0, "not_marked": 0, "no_counterpart": 0}
    for screen in screens:
        # A screen with no real page cannot be compared, marked or not.
        if screen.get("app") is None:
            counts["no_counterpart"] += 1
        elif screen.get("marked") is True:
            counts["marked"] += 1
        else:
            counts["not_marked"] += 1
    return counts


def run(map_path: Path, measure_dir: Path, out_dir: Path) -> int:
    """Judge every project's measurements and write the reports.

    Args:
        map_path: The screen map.
        measure_dir: The folder of measurement files.
        out_dir: Where to write ``summary.json`` and the per-project reports; created
            on every run so an absent folder means the step never ran.

    Returns:
        0 when done, 2 when the input is unusable.
    """
    try:
        screen_map = load_map(map_path)
        found, measurements = load_measurements(measure_dir)
    except InputError as exc:
        print(f"design_compare: {exc}", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    defaults = screen_map["defaults"]
    marked = [s for s in screen_map["screens"] if s.get("marked") is True]
    totals = {"compared": 0, "not_compared": 0, "errors": 0, "findings": 0}
    # Per screen, the lowest coverage over the browsers of the lower of the two sides (KAN-332), so the summary says how
    # much "0 findings" covered and Sign-in's whole page cannot flatter its 71 percent of the design.
    lowest_by_screen: dict[str, float] = {}
    for project, body in sorted(measurements.items()):
        by_id = {s.get("id"): s for s in body["screens"] if isinstance(s, dict)}
        # One table per project: a click on one screen lands on the state another screen measured (KAN-279).
        context = navigation_context(marked, by_id)
        results = [judge_screen(screen, by_id.get(screen["id"]), defaults, context) for screen in marked]
        for result in results:
            if result["verdict"] in ("match", "differs"):
                totals["compared"] += 1
                if "blocks" in result:
                    lower = min(result["blocks"]["app"]["coverage"], result["blocks"]["design"]["coverage"])
                    lowest_by_screen[result["id"]] = min(lower, lowest_by_screen.get(result["id"], lower))
            elif result["verdict"] == "not_compared":
                totals["not_compared"] += 1
            else:
                totals["errors"] += 1
            totals["findings"] += len(result["findings"])
        report = {"schema": SCHEMA, "project": project, "screens": results}
        (out_dir / f"{project}.fidelity.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    summary = {
        "schema": SCHEMA,
        "measure_dir_found": found,
        "projects": sorted(measurements),
        "projects_missing": [name for name in EXPECTED_PROJECTS if name not in measurements],
        "status_counts": _status_counts(screen_map["screens"]),
        **totals,
        "coverage": {"lowest": min(lowest_by_screen.values()), "highest": max(lowest_by_screen.values())}
        if lowest_by_screen
        else None,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    covered = (
        f"; regions cover {min(lowest_by_screen.values()):g}% to {max(lowest_by_screen.values()):g}% of each screen"
        if lowest_by_screen
        else ""
    )
    print(
        f"design_compare: {len(measurements)} projects, {totals['compared']} screens compared, "
        f"{totals['findings']} findings, {totals['errors']} errors{covered}",
        file=sys.stderr,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the judge from the command line.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.

    Returns:
        0 when done, 2 when the input is unusable.
    """
    parser = argparse.ArgumentParser(description="Judge the design-comparison measurements.")
    parser.add_argument("--map", type=Path, default=DEFAULT_MAP, help="the screen map")
    parser.add_argument("--measure-dir", type=Path, default=DEFAULT_MEASURE_DIR, help="the measurement files' folder")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="where to write the reports")
    args = parser.parse_args(argv)
    return run(args.map, args.measure_dir, args.out_dir)


if __name__ == "__main__":
    sys.exit(main())
