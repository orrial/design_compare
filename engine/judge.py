"""The judge: decide what differs between a design and the real page (R-C2, R-C3; carried from KAN-227).

The measuring spec renders each design page and the real page and writes, per configured browser,
the box and the effective background and border colours of every named region
(``<browser>.measure.json``). This module reads those files, the schema-2 screen map and the
project's one config file, and decides per region whether the real page differs from the design:
layout (a box edge or size further apart than a tolerance) and colour (a CIEDE2000 distance above
a tolerance). It writes the single versioned ``fidelity.json`` contract (``schema_version`` 3,
documented in ``docs/fidelity-schema.md``): the rollup and, under ``screens``, one list of screen
results per measured browser, for the readers. See ``docs/SYSTEM_DESIGN-design-compare.md``,
sections "M3c" and "M4c".

Findings are advisory, so every verdict exits 0. Exit 2 means the pipeline itself is broken: an
unusable config, map or measurement file, a tolerance the config states against the map, or a
stale design selector. A missing measurement folder is not an error: it means the measuring did
not run, which the contract states. The file also carries a convergence status per screen
(R-D1) and, per design canvas, the recorded export's age and changed pages (R-D2), printed as
one line per canvas. Standard library only::

    python engine/judge.py --config design-compare.json --measure-dir <dir> --out-dir <dir>

It logs on standard error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import sys
import unicodedata
from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

# The one schema number of the map and the measurement files; their shapes are unchanged since
# schema 2, so they version alone (M4c).
SCHEMA = 2
# The versioned agent contract's own lineage (R-D5, M4c): v2 was the per-browser files plus a
# summary.json rollup; v3 is the single fidelity.json. A breaking change bumps this and is
# recorded in docs/fidelity-schema.md; a new field does not.
FIDELITY_SCHEMA_VERSION = 3
# R-D1's three convergence statuses (M4a): a screen's status folds its per-browser verdicts
# and never changes the exit code; the plain layer (DC-16) words them for a reader.
STATUS_DIFFERS = "differs"
STATUS_MATCH = "no differences in the measured part"
STATUS_NOT_MEASURED = "not measured"
AXES = ("x", "y", "w", "h")
# KAN-283: the largest child count the judge accepts; plain.MAX_CHILDREN is pinned equal by a contract test.
MAX_CHILDREN = 1000
# KAN-284: the measured texts accepted per side, their longest normalised length and the shown entries per side.
# A contract test pins MAX_SHOWN_TEXTS to plain.MAX_TEXTS_SHOWN and MAX_TEXT_LEN to the plain layer's DISPLAY cap.
MAX_TEXTS = 200
MAX_TEXT_LEN = 40
MAX_SHOWN_TEXTS = 40
# The show rule (KAN-284): a text is worth showing only when it is made of letters and single spaces, so
# fixture data (repository names, amounts, dates) is counted as hidden instead of listed.
_SHOWN_TEXT = re.compile(r"[a-z]+( [a-z]+)*\Z")
# KAN-279: the clickable items accepted per side, and the entries the record shows. A contract test pins
# MAX_SHOWN_NAV to plain.MAX_NAV_SHOWN; a label has the texts' length limit (MAX_TEXT_LEN), so one rule covers both.
MAX_NAV_ITEMS = 60
MAX_SHOWN_NAV = 60
# A fingerprint is the first 16 hex digits of a hash of a design screen's visible text.
_FINGERPRINT = re.compile(r"[0-9a-f]{16}\Z")
# A route is an app path and query ("//host/..." would be another site); a host is what an outside link names. The
# host pattern is pinned to the config's site_hosts pattern by a contract test.
_ROUTE = re.compile(r"/(?!/)[^\s\x00-\x1f]{0,199}\Z")
_HOST = re.compile(r"[a-z0-9.:-]{1,100}\Z")
# A design file (DC-35) is a flat file name of one canvas folder: the collector records the resolved path's
# final segment, so a declared file can never carry a slash, and the map contract shapes it the same way.
# The control range is the full Unicode Cc class (\x00-\x1f plus \x7f-\x9f) so the contract's wording is
# literally true; the pre-existing _ROUTE keeps its narrower class (not DC-35's scope).
_FILE = re.compile(r"[^\s\x00-\x1f\x7f-\x9f/]{1,200}\Z")
# KAN-299: the sides an `expected_clicks` entry may name, the longest reason, and the side each kind of navigation line
# has. A `same` line has no side: it is never a difference, so nothing can hide it.
EXPECTED_SIDES = ("design", "page", "both")
MAX_REASON_LEN = 200
_RESULT_SIDE = {"only_design": "design", "only_page": "page", "differs": "both", "unmapped": "both"}
# The title rule's length; the rest is in is_title, pinned equal to the plain layer's by a contract test.
MAX_TITLE_LEN = 200
# A region's name and display label, and the keys the loader knows. A contract test keeps them equal to the map
# contract (the screen keys also name viewport and nav_scope, which the measuring spec's ticket adds there).
_REGION_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_REGION_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}\Z")
SCREEN_KEYS = frozenset(
    {
        "title",
        "state",
        "marked",
        "route",
        "origin",
        "persona",
        "no_counterpart",
        "ready",
        "prepare",
        "fonts_required",
        "regions",
        "navigation",
        "reasons",
        "expected_clicks",
        "viewport",
        "nav_scope",
        "design_file",
    }
)
REGION_KEYS = frozenset(
    {
        "name",
        "label",
        "design",
        "app",
        "layout_px",
        "delta_e",
        "relative_to",
        "container",
        "counts",
        "colours",
        "texts",
        "reasons",
    }
)

# White point of the D65 illuminant, the one sRGB is defined against.
_WHITE = (0.95047, 1.0, 1.08883)
_RGB = re.compile(
    r"^rgba?\(\s*([0-9]{1,3})\s*[, ]\s*([0-9]{1,3})\s*[, ]\s*([0-9]{1,3})\s*(?:[,/]\s*([0-9.]+%?)\s*)?\)\Z"
)
_PROJECT = re.compile(r"[A-Za-z0-9_-]{1,64}")
# The strict shape of a recorded export date (M4a). M1's writer accepts any ``date.fromisoformat``
# form; the judge reads only ``YYYY-MM-DD`` — a manifest is written once by hand, read on every run.
_EXPORT_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


class InputError(Exception):
    """Raised when the script's own input (map or measurement) is unusable."""


# ---------------------------------------------------------------------------
# Colour
# ---------------------------------------------------------------------------


class StaleMapError(InputError):
    """A design selector of the map matched nothing: the design moved on and the map must follow (R-C3)."""


def screen_address(screen: dict[str, Any]) -> str:
    """Write a screen's identity, the same for a map entry, a measurement and a result.

    Args:
        screen: Any object carrying ``title`` and, optionally, ``state``.

    Returns:
        The JSON of ``[title, state]`` with sorted keys; an absent state equals ``null``. Any JSON
        value is accepted, so a malformed record gets an address that matches nothing and never crashes.
    """
    return json.dumps([screen.get("title"), screen.get("state")], sort_keys=True)


def _identity(screen: dict[str, Any]) -> dict[str, Any]:
    """Copy the keys that name a screen into a new result.

    Args:
        screen: The screen's entry in the map.

    Returns:
        ``title`` and, when the entry has one, ``state``.
    """
    return {key: screen[key] for key in ("title", "state") if key in screen}


def is_title(value: Any) -> bool:
    """Tell whether a value may name a screen.

    A title comes from the design export, so any alphabet passes. What is refused is what could break
    out of the place a reader prints it: control, format and line-separator characters and the angle
    brackets of markup.

    Args:
        value: The parsed JSON value.

    Returns:
        ``True`` for a non-blank string of at most :data:`MAX_TITLE_LEN` such characters.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TITLE_LEN or {"<", ">"} & set(value):
        return False
    return not any(unicodedata.category(c).startswith("C") or unicodedata.category(c) in ("Zl", "Zp") for c in value)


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
        ValueError: When a colour string cannot be read, or a box value is not a finite number.
    """
    box_d, box_a = design.get("box"), app.get("box")
    # A NaN compares false with every tolerance and a boolean counts as 0 or 1: both could read as a match. Checked
    # before an absence is reported, so a broken record never becomes a finding.
    for value in [box[axis] for box in (box_d, box_a) if box is not None for axis in AXES]:
        if isinstance(value, bool) or not math.isfinite(value):
            raise ValueError("a box value is not a finite number")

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

# The cap on the blocks collected per side and the bound on every box number. A contract test keeps them equal to
# plain.MAX_BLOCK_BOXES and plain.BOX_LIMIT.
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
    if "viewport" in screen:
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
            ``path`` (KAN-336) or the export file it opens (DC-35), and the side its own ``here``).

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
            if "host" in entry or "path" in entry or "file" in entry:
                # A design link to another address (KAN-336) or to another file of the export (DC-35) is read,
                # never clicked: it names a host and a path, or a plain file name.
                host, path, file = entry.get("host"), entry.get("path"), entry.get("file")
                if kind != "link" or "landing" in entry:
                    raise ValueError(f"{where}: a read design item is a link without a landing")
                if file is not None:
                    if host is not None or path is not None:
                        raise ValueError(f"{where}: a file item names a file, not a host or a path")
                    if not (isinstance(file, str) and _FILE.fullmatch(file)):
                        raise ValueError(f"{where}: file is not a plain file name")
                    items.append({"label": label, "kind": kind, "landing": None, "host": None, "path": None, "file": file})
                    continue
                if not (isinstance(host, str) and _HOST.fullmatch(host)):
                    raise ValueError(f"{where}: host is not a plain host")
                if not (isinstance(path, str) and _ROUTE.fullmatch(path)):
                    raise ValueError(f"{where}: path is not a path")
                items.append({"label": label, "kind": kind, "landing": None, "host": host, "path": path, "file": None})
                continue
            landing = entry.get("landing")
            if not isinstance(landing, str) or not _FINGERPRINT.fullmatch(landing):
                raise ValueError(f"{where}: landing is not a fingerprint")
            items.append({"label": label, "kind": kind, "landing": landing, "host": None, "path": None, "file": None})
            continue
        if "file" in entry:
            # A page item names routes and hosts only (DC-35): a file key would be a producer fault.
            raise ValueError(f"{where}: a page item carries no file")
        route, external = entry.get("route"), entry.get("external")
        # A link names exactly one destination, a button none: anything else is a producer fault.
        if kind == "button" and (route is not None or external is not None):
            raise ValueError(f"{where}: a button has no destination")
        if kind == "link" and (route is None) == (external is None):
            raise ValueError(f"{where}: a link names exactly one of a route and a host")
        if route is not None and not (isinstance(route, str) and _ROUTE.fullmatch(route)):
            raise ValueError(f"{where}: route is not a path of the site")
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


def navigation_context(
    screens: list[dict[str, Any]], measured_by_address: dict[str, Any], site_hosts: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """Build the tables that turn a design landing or a design file link into a route, from the map's screens.

    Each marked screen's own measurement already reaches its design state and records its fingerprint
    (``here``), so a click that lands on the same text lands on that screen, without visiting it again. Two
    screens with one fingerprint but different routes make the fingerprint ambiguous and it names nothing. The
    declared design files (DC-35) join the table from the map alone, whatever this run measured.

    Args:
        screens: The marked screens of the map.
        measured_by_address: The browser's measured screens by :func:`screen_address`.
        site_hosts: The hosts the config lists as the compared site's own (KAN-336): a design link to one
            of them names the app route of the same path.

    Returns:
        ``landings`` (fingerprint to ``(route, title)``, or ``None`` when ambiguous), ``routes`` (every
        route a measured screen is paired with, to its title, or ``None`` when screens of that route differ
        in title), ``site_hosts`` and ``design_files`` (every declared design file (DC-35) to ``(route, title)``,
        or ``None`` when the declaring screens' routes differ or their titles differ on one route).
    """
    landings: dict[str, tuple[str, str] | None] = {}
    routes: dict[str, str | None] = {}
    design_files: dict[str, tuple[str, str] | None] = {}
    for screen in screens:
        # The declared design file (DC-35) is map knowledge: it joins the table whatever this run
        # measured or switched off, so a switched-off screen's declaration still names its route.
        file = screen.get("design_file")
        route = screen.get("route")
        if isinstance(file, str) and _FILE.fullmatch(file) and isinstance(route, str):
            title = screen["title"]
            known = design_files.get(file, (route, title))
            design_files[file] = (
                (route, title if known[1] == title else None) if known is not None and known[0] == route else None
            )
        measured = measured_by_address.get(screen_address(screen))
        if not isinstance(measured, dict) or measured.get("status") != "measured":
            continue
        # A switched-off screen is not recorded, so no click can be said to land on it.
        if screen.get("navigation") is False:
            continue
        route = screen.get("route")
        raw_nav = measured.get("navigation")
        design = raw_nav.get("design") if isinstance(raw_nav, dict) else None
        here = design.get("here") if isinstance(design, dict) else None
        if not isinstance(route, str) or not isinstance(here, str) or not _FINGERPRINT.fullmatch(here):
            continue
        title = screen["title"]
        known = landings.get(here, (route, title))
        landings[here] = known if known is not None and known[0] == route else None
        routes[route] = title if routes.get(route, title) == title else None
    return {"landings": landings, "routes": routes, "site_hosts": site_hosts, "design_files": design_files}


def _design_destination(item: dict[str, Any], here: str, context: dict[str, Any]) -> dict[str, Any]:
    """Say where a design click went.

    Args:
        item: A validated design item.
        here: The screen's own fingerprint.
        context: The table from :func:`navigation_context`.

    Returns:
        ``stays`` when the text did not change (an action), ``screen`` with the landing screen's title and
        route when the text is a measured screen's, otherwise ``unmapped`` (a screen the map does not list).
        A read link (KAN-336) is ``route`` when the config lists its host as the site's own (the path is the
        app route, with the screen's title when the map names it), else ``external`` (the host). A file link
        (DC-35) is ``screen`` when the map declares the file for a screen, else ``unmapped``.
    """
    if item["host"] is not None:
        if item["host"] in context["site_hosts"]:
            return {"to": "route", "name": context["routes"].get(item["path"]), "route": item["path"]}
        return {"to": "external", "name": item["host"], "route": None}
    if item["file"] is not None:
        declared = context["design_files"].get(item["file"])
        if declared is None:
            return {"to": "unmapped", "name": None, "route": None}
        return {"to": "screen", "name": declared[1], "route": declared[0]}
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
    own_route = screen.get("route")

    design_by_label: dict[str, dict[str, Any]] = {}
    design_ambiguous: set[str] = set()
    for item in design["items"]:
        held = design_by_label.setdefault(item["label"], item)
        if (held["landing"], held["host"], held["path"], held["file"]) != (
            item["landing"],
            item["host"],
            item["path"],
            item["file"],
        ):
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


# What reading a broken measurement record can raise (a number too large for a float is an ArithmeticError). Each
# becomes that screen's error, so one record never stops the run and leaves half the reports behind.
_MALFORMED = (ValueError, KeyError, TypeError, AttributeError, ArithmeticError)


def _error(screen: dict[str, Any], reason: str) -> dict[str, Any]:
    """Build an ``error`` verdict.

    Args:
        screen: The screen's entry in the map.
        reason: Why the screen could not be judged.

    Returns:
        The screen result.
    """
    return {**_identity(screen), "verdict": "error", "reason": reason, "findings": []}


def judge_screen(
    screen: dict[str, Any],
    measured: dict[str, Any] | None,
    defaults: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decide the verdict of one marked screen in one browser.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        measured: The screen as the spec measured it, or ``None`` when the
            measurement file has no entry for it.
        defaults: The map's default tolerances.
        context: The run's navigation table (:func:`navigation_context`), so a click can be resolved against
            the other screens' own states; the screen's own alone when omitted.

    Returns:
        A result with ``title`` (and ``state`` when the map has one), ``verdict`` (``match``,
        ``differs``, ``not_compared`` or ``error``), ``findings``, ``regions`` (every region the
        screen compares, as ``name``, display ``label`` and what is ``checked``, so a reader can list
        the ones that match), and a ``reason`` when the verdict is not a plain match or difference.
    """
    result = _judge_measured(screen, measured, defaults, context)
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
    """Decide the verdict of one marked screen, without the region list.

    Args:
        screen: The screen's entry in the map, with its ``regions``.
        measured: The screen as the spec measured it, or ``None`` when absent.
        defaults: The map's default tolerances.
        context: The run's navigation table (:func:`navigation_context`); the screen's own when omitted.

    Returns:
        The screen's identity, ``verdict``, ``findings`` and, for a verdict that is not a plain match or
        difference, a ``reason``; :func:`judge_screen` adds the region list.
    """
    if measured is None:
        return _error(screen, "no measurement for this screen")
    status = measured.get("status")
    if status == "skipped":
        reason = str(measured.get("reason", "skipped"))
        return {**_identity(screen), "verdict": "not_compared", "reason": reason, "findings": []}
    if status != "measured":
        return _error(screen, f"unknown measurement status {status!r}")
    sides = [measured.get("design"), measured.get("app")]
    if not all(isinstance(s, dict) and isinstance(s.get("regions"), dict) for s in sides):
        return _error(screen, "measurement lacks the design or the app side")
    regions_d, regions_a = sides[0]["regions"], sides[1]["regions"]

    findings: list[dict[str, Any]] = []
    for spec in screen.get("regions", []):
        name = spec["name"]
        if name not in regions_d or name not in regions_a:
            return _error(screen, f"region {name} is missing from the measurement")
        anchor = spec.get("relative_to")
        try:
            # A region without a box key is a broken record, not an absent region: it must never become a finding.
            regions_d[name]["box"], regions_a[name]["box"]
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
            return _error(screen, f"region {name}: {exc}")
        except _MALFORMED as exc:
            # A malformed box or colour in one screen is that screen's error, not a crash of the whole judge.
            return _error(screen, f"region {name}: malformed measurement ({type(exc).__name__})")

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
    except _MALFORMED as exc:
        return _error(screen, f"blocks: {exc}")
    # The texts found on one side only (KAN-284): judged like the blocks, a record beside the findings,
    # never a verdict of its own.
    try:
        texts = _texts_record(screen, sides)
    except _MALFORMED as exc:
        return _error(screen, f"texts: {exc}")
    # Where the clicks lead (KAN-279): a third advisory record, resolved against the whole run's screens.
    try:
        if context is None:
            context = navigation_context([screen], {screen_address(screen): measured})
        navigation = _navigation_record(screen, measured, context)
    except _MALFORMED as exc:
        return _error(screen, f"navigation: {exc}")
    result = {**_identity(screen), "verdict": "differs" if findings else "match", "findings": findings}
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
    except (OSError, ValueError, RecursionError) as exc:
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


def check_expected_clicks(screen: dict[str, Any], path: Path) -> None:
    """Check a screen's ``expected_clicks`` list (KAN-299).

    Each entry says why one line of the "where clicks lead" check is not a fault. A wrong entry would hide the
    wrong thing, so the shape is strict: exactly ``label``, ``side`` and ``reason``, a label in the readers'
    normalised form, no label twice, and only on a marked screen that has a real page and keeps its navigation on.
    The map contract test calls this too, so the rule exists once.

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
    if screen.get("marked") is not True or "no_counterpart" in screen or screen.get("navigation") is False:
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
    if not isinstance(entries, list):
        raise InputError(f"{where} must be a list")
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


def _is_tolerance(value: Any) -> bool:
    """Tell whether a value can serve as a tolerance.

    Args:
        value: The parsed JSON value.

    Returns:
        ``True`` for a finite number above zero. A boolean is not a number; ``NaN`` and infinity,
        which Python's JSON reader accepts, fail the comparison.
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < math.inf


def _check_region(region: dict[str, Any], names: list[Any], path: Path) -> None:
    """Check one region of a screen.

    Args:
        region: The region entry.
        names: Every region name of the screen, for the anchor rule and uniqueness.
        path: The map file, for the message.

    Raises:
        InputError: When a key is unknown, the name or label is not what the readers accept, a name repeats,
            a tolerance or switch is illegal, or ``relative_to`` names no other region.
    """
    where = f"screen map {path}:"
    unknown = set(region) - REGION_KEYS
    if unknown:
        raise InputError(f"{where} unknown region key(s) {sorted(unknown)}")
    name, label = region.get("name"), region.get("label")
    if not isinstance(name, str) or not _REGION_NAME.fullmatch(name):
        raise InputError(f"{where} a region needs a snake_case name of at most 64 characters")
    if names.count(name) > 1:
        raise InputError(f"{where} the region name {name!r} is listed twice")
    if not isinstance(label, str) or not _REGION_LABEL.fullmatch(label):
        raise InputError(f"{where} region {name} needs a label of 1 to 40 letters, digits, spaces or hyphens")
    # Only an axis inside the per-axis table may be null: a null anywhere else would switch checks off unseen.
    if "layout_px" in region:
        layout = region["layout_px"]
        values = [v for v in layout.values() if v is not None] if isinstance(layout, dict) else [layout]
        if (isinstance(layout, dict) and set(layout) - set(AXES)) or not all(map(_is_tolerance, values)):
            raise InputError(f"{where} region {name}: layout_px is not a tolerance above zero or an x/y/w/h table")
    if "delta_e" in region and not _is_tolerance(region["delta_e"]):
        raise InputError(f"{where} region {name}: delta_e is not a tolerance above zero")
    if "colours" in region and region["colours"] is not False:
        raise InputError(f"{where} colours may only be false")
    _check_count_keys(region, path)
    _check_texts_key(region, path)
    # A relative position is taken from another region of the same screen (KAN-284: at the judge too,
    # so the readers' anchor assumption holds for any map, not only the committed one).
    anchor = region.get("relative_to")
    if anchor is not None and (not isinstance(anchor, str) or anchor == name or anchor not in names):
        raise InputError(f"{where} relative_to must name another region of the same screen")


def _check_screen(screen: Any, path: Path) -> None:
    """Check one screen entry of the map.

    Args:
        screen: The parsed entry.
        path: The map file, for the message.

    Raises:
        InputError: When the entry or one of its regions breaks a rule that guards a verdict.
    """
    where = f"screen map {path}:"
    if not isinstance(screen, dict):
        raise InputError(f"{where} a screen is not an object")
    unknown = set(screen) - SCREEN_KEYS
    if unknown:
        raise InputError(f"{where} unknown screen key(s) {sorted(unknown)}")
    if not is_title(screen.get("title")):
        raise InputError(f"{where} a screen needs a title of 1 to {MAX_TITLE_LEN} printable characters")
    # A screen that silently stopped being marked would stop being compared.
    if not isinstance(screen.get("marked"), bool):
        raise InputError(f"{where} marked must be true or false")
    # The screen-level switch (KAN-279) may only be false: spelling the default is noise.
    if "navigation" in screen and screen["navigation"] is not False:
        raise InputError(f"{where} navigation may only be false")
    check_expected_clicks(screen, path)
    # The design's product area (KAN-279): one non-empty selector, or the key is absent.
    if "nav_scope" in screen:
        scope = screen["nav_scope"]
        if not isinstance(scope, str) or not scope.strip():
            raise InputError(f"{where} nav_scope must be a non-empty selector string")
    regions = screen.get("regions", [])
    if not isinstance(regions, list) or not all(isinstance(region, dict) for region in regions):
        raise InputError(f"screen map {path} has regions that are not a list of objects")
    # Without a region the screen would be judged a match with nothing compared.
    if screen["marked"] and not regions:
        raise InputError(f"{where} a marked screen needs regions")
    names = [region.get("name") for region in regions]
    for region in regions:
        _check_region(region, names, path)


def load_map(path: Path) -> dict[str, Any]:
    """Load the screen map and refuse what would change a verdict silently.

    The full contract of the map (closed keys everywhere, switch-off reasons, routes, personas, digest
    titles) is the contract test's; this is the run-time guard listed in the design doc, section "M3c".

    Args:
        path: The map file.

    Returns:
        The map.

    Raises:
        InputError: When it is unreadable, has another schema, lacks usable default tolerances or screens,
            addresses a screen twice, or a screen or region breaks a rule.
    """
    body = _read_json(path, "screen map")
    if not isinstance(body, dict) or body.get("schema") != SCHEMA:
        raise InputError(f"screen map {path} has an unsupported schema")
    defaults = body.get("defaults")
    if not isinstance(defaults, dict) or not all(_is_tolerance(defaults.get(key)) for key in ("layout_px", "delta_e")):
        raise InputError(f"screen map {path} lacks default tolerances above zero")
    screens = body.get("screens")
    if not isinstance(screens, list) or not screens:
        raise InputError(f"screen map {path} lacks a screen list")
    # What is deliberately never compared (KAN-332) is checked before any screen, so a bad list cannot hide behind one.
    _check_never_compared(body, path)
    for screen in screens:
        _check_screen(screen, path)
    # Measurements are matched by address, so two entries with one address would share one measurement.
    addresses = [screen_address(screen) for screen in screens]
    if len(set(addresses)) != len(addresses):
        raise InputError(f"screen map {path} addresses the same title and state twice")
    return body


# The map's top-level keys; the contract (DC-30) refuses any other, so a typo cannot loosen a check.
_CONTRACT_TOP_KEYS = frozenset({"schema", "defaults", "never_compared", "screens", "_comment"})
# How many problems one failure message names before it counts the rest.
MAX_CONTRACT_PROBLEMS = 20
# How much of a screen's title heads one of its problems.
_CONTRACT_TITLE_LEN = 60


def _is_number(value: Any) -> bool:
    """Tell whether a parsed JSON value is a number.

    Args:
        value: The parsed JSON value.

    Returns:
        ``True`` for an int or a float; a boolean is not a number.
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _contract_viewport(viewport: Any, problems: list[str]) -> None:
    """Check a screen-level viewport: exactly ``width`` and ``height``, positive integers.

    Args:
        viewport: The raw ``viewport`` value.
        problems: The list to append messages to.
    """
    if not isinstance(viewport, dict) or set(viewport) != {"width", "height"}:
        problems.append("viewport must be an object with exactly width and height")
        return
    for key in ("width", "height"):
        value = viewport[key]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            problems.append(f"viewport {key} must be a positive integer")


def _contract_reason(entry: Any, where: str, problems: list[str]) -> None:
    """Check one switch-off reason entry: measured value, date and text (R-C1).

    Args:
        entry: The reason entry.
        where: The reason's location, for the message.
        problems: The list to append messages to.
    """
    if not isinstance(entry, dict) or set(entry) != {"measured", "date", "text"}:
        problems.append(f"{where} must have exactly measured, date and text")
        return
    if not _is_number(entry["measured"]):
        problems.append(f"{where}: measured must be a number")
    try:
        date.fromisoformat(entry["date"])
    except (TypeError, ValueError):
        problems.append(f"{where}: date must be an ISO date (YYYY-MM-DD)")
    text = entry["text"]
    if not (isinstance(text, str) and text.strip() and len(text) <= MAX_REASON_LEN):
        problems.append(f"{where}: text must be 1 to {MAX_REASON_LEN} characters")


def _contract_tolerance(region: dict[str, Any], name: Any, names: set[str], problems: list[str]) -> None:
    """Check one region's tolerance shapes and its ``relative_to`` anchor.

    Args:
        region: The region entry.
        name: The region's name, for the messages.
        names: Every region name of the screen, for ``relative_to``.
        problems: The list to append messages to.
    """
    if "layout_px" in region:
        layout = region["layout_px"]
        if _is_number(layout):
            if not _is_tolerance(layout):
                problems.append(f"region {name!r}: layout_px must be above zero")
        elif isinstance(layout, dict):
            if set(layout) - set(AXES) or not layout:
                problems.append(f"region {name!r}: layout_px entries must be x/y/w/h axes, got {sorted(layout)}")
            for axis, value in layout.items():
                if value is not None and not _is_tolerance(value):
                    problems.append(f"region {name!r}: layout_px.{axis} must be above zero or null")
        else:
            problems.append(f"region {name!r}: layout_px must be a positive number or an x/y/w/h object")
    # A null here would switch the colour check off without a reason; ``colours: false`` is the switch.
    if "delta_e" in region and not _is_tolerance(region["delta_e"]):
        problems.append(f"region {name!r}: delta_e must be above zero")
    anchor = region.get("relative_to")
    if anchor is not None and (not isinstance(anchor, str) or anchor == name or anchor not in names):
        problems.append(f"region {name!r}: relative_to must name another region of the screen")


def _contract_switches(region: dict[str, Any], name: Any, problems: list[str]) -> None:
    """Check one region's switch-off markers against their structured reasons.

    The match is exact: every off marker has one reason, and no reason names a marker that is not off.

    Args:
        region: The region entry.
        name: The region's name, for the messages.
        problems: The list to append messages to.
    """
    # Container is the opt-in for the item-count check; the switch-offs may only be spelled false.
    if "container" in region and region["container"] is not True:
        problems.append(f"region {name!r}: container is the opt-in and may only be true")
    for flag in ("colours", "texts", "counts"):
        if flag in region and region[flag] is not False:
            problems.append(f"region {name!r}: {flag} may only be false")
    if region.get("counts") is False and region.get("container") is not True:
        problems.append(f"region {name!r}: counts: false needs container: true")

    # Collect the off markers first, then hold the reasons to the exact match.
    off = {flag for flag in ("colours", "texts", "counts") if region.get(flag) is False}
    layout = region.get("layout_px")
    if isinstance(layout, dict):
        off.update(f"layout_px.{axis}" for axis, value in layout.items() if value is None)
    reasons = region.get("reasons")
    if "reasons" in region and not isinstance(reasons, dict):
        problems.append(f"region {name!r}: reasons must be an object")
        reasons = {}
    reasons = reasons or {}
    for key in sorted(set(reasons) - off):
        problems.append(f"region {name!r}: reason {key!r} names no off marker")
    for key in sorted(off - set(reasons)):
        problems.append(f"region {name!r}: off marker {key!r} carries no reason")
    for key, entry in reasons.items():
        if key in off:
            _contract_reason(entry, f"region {name!r}, reason {key!r}", problems)


def _contract_regions(regions: list[Any]) -> list[str]:
    """Check a screen's regions: names, labels, selectors, tolerances and switch-offs.

    Args:
        regions: The region entries of one screen.

    Returns:
        One message per problem found across the regions.
    """
    problems: list[str] = []
    if not all(isinstance(region, dict) for region in regions):
        problems.append("a region must be a JSON object")
    names = {
        region["name"] for region in regions if isinstance(region, dict) and isinstance(region.get("name"), str)
    }
    seen: set[str] = set()
    for region in regions:
        if not isinstance(region, dict):
            continue
        unknown = set(region) - REGION_KEYS
        if unknown:
            problems.append(f"unknown key(s) on a region: {sorted(unknown)}")
        name = region.get("name")
        if not isinstance(name, str) or not _REGION_NAME.fullmatch(name):
            problems.append("a region needs a snake_case name")
        elif name in seen:
            problems.append(f"region {name!r} is listed twice; region names are unique")
        if isinstance(name, str):
            seen.add(name)
        label = region.get("label")
        if not isinstance(label, str) or not label.strip() or label == name or not _REGION_LABEL.fullmatch(label):
            problems.append(f"region {name!r} needs a display label: 1 to 40 plain characters, not the name")
        for side in ("design", "app"):
            if not (isinstance(region.get(side), str) and region[side].strip()):
                problems.append(f"region {name!r} needs a non-empty {side} selector")
        _contract_tolerance(region, name, names, problems)
        _contract_switches(region, name, problems)
    return problems


def _contract_counterpart(
    screen: dict[str, Any], routes: frozenset[str], personas: frozenset[str], problems: list[str]
) -> None:
    """Check a screen's route, origin and persona against the config-named lists.

    Args:
        screen: The screen entry; it carries a counterpart.
        routes: The served route paths.
        personas: The persona names.
        problems: The list to append messages to.
    """
    route = screen.get("route")
    if not (
        isinstance(route, str) and route.startswith("/") and not route.startswith("//") and "://" not in route
    ):
        problems.append("the route must be an app path: it starts with / and names no scheme or host")
    else:
        served = route.partition("?")[0]
        if served not in routes:
            if "?" in route:
                problems.append(f"{route}: a query is allowed only when its path is served")
            else:
                problems.append(f"{served}: not in the route manifest")
    origin = screen.get("origin")
    if origin not in ("public", "seeded"):
        problems.append("origin must be public or seeded")
    persona = screen.get("persona")
    if origin == "seeded":
        if not (isinstance(persona, str) and persona.strip()):
            problems.append("a seeded screen needs a persona in the persona list")
        elif persona not in personas:
            problems.append(f"{persona!r}: not in the persona list")
    elif origin == "public" and persona is not None:
        problems.append("a public screen carries no persona")


def _contract_state(state: Any, title: Any, page_markup: dict[str, str], problems: list[str]) -> None:
    """Check a screen's state steps against the markup of the page they act on.

    Args:
        state: The raw ``state`` value.
        title: The screen's title, or ``None`` when it is not usable.
        page_markup: Each digest page's normalized markup, by title.
        problems: The list to append messages to.
    """
    if not isinstance(state, list) or not state:
        problems.append("state must be a non-empty list of steps")
        return
    for step in state:
        if not isinstance(step, dict) or len(step) != 1 or not set(step) <= {"click", "select"}:
            problems.append("a step carries exactly one of click or select")
            continue
        label = next(iter(step.values()))
        if not isinstance(label, str) or not label.strip():
            problems.append("a step needs a non-empty label")
        elif title in page_markup and label not in page_markup[title]:
            problems.append(f"step label {label!r} does not occur in page {title!r}")


def _contract_marked(screen: dict[str, Any], problems: list[str]) -> None:
    """Check what a marked screen must carry for the measuring stage.

    Args:
        screen: The marked screen entry.
        problems: The list to append messages to.
    """
    regions = screen.get("regions")
    if not isinstance(regions, list) or not regions:
        problems.append("a marked screen needs regions")
    if not (isinstance(screen.get("ready"), str) and screen["ready"].strip()):
        problems.append("a marked screen needs a ready selector")
    if not isinstance(screen.get("prepare"), list):
        problems.append("a marked screen needs prepare")
    if not (isinstance(screen.get("fonts_required"), list) and screen["fonts_required"]):
        problems.append("a marked screen needs fonts_required")
    # The measuring child types both lists as string[]: a number would fail inside the browser run.
    for field in ("prepare", "fonts_required"):
        entries = screen.get(field)
        if isinstance(entries, list) and not all(isinstance(entry, str) and entry.strip() for entry in entries):
            problems.append(f"every {field} entry must be a non-empty string")
    if isinstance(regions, list):
        problems += _contract_regions(regions)
    # The size a screen is measured at and the design's product area (DC-13); marked screens only.
    if "viewport" in screen:
        _contract_viewport(screen["viewport"], problems)
    if "nav_scope" in screen:
        scope = screen["nav_scope"]
        if not isinstance(scope, str) or not scope.strip():
            problems.append("nav_scope must be a non-empty selector string")


def _contract_screen(
    screen: Any,
    digest_titles: frozenset[str],
    page_markup: dict[str, str],
    routes: frozenset[str],
    personas: frozenset[str],
    seen_pairs: set[tuple[Any, Any]],
    path: Path,
) -> list[str]:
    """Check one screen entry: address, counterpart, owner switch and switch-off reasons.

    Args:
        screen: The screen entry.
        digest_titles: The bundle page titles the design digest carries.
        page_markup: Each digest page's normalized markup, by title.
        routes: The served route paths.
        personas: The persona names.
        seen_pairs: The ``(title, state)`` pairs already addressed; updated.
        path: The map file, for the click-list messages.

    Returns:
        One message per problem found on this screen.
    """
    problems: list[str] = []
    if not isinstance(screen, dict):
        return ["a screen must be a JSON object"]
    unknown = set(screen) - SCREEN_KEYS
    if unknown:
        problems.append(f"unknown key(s) on a screen: {sorted(unknown)}")

    # The bundle page title is the digest key; a state is a short list of steps whose labels occur in that page.
    title = screen.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append("a screen needs a non-empty title")
        title = None
    elif not is_title(title):
        problems.append(f"{title!r}: not a showable title")
    elif title not in digest_titles:
        problems.append(f"{title!r}: the title is not in the design digest")
    if "state" in screen:
        _contract_state(screen["state"], title, page_markup, problems)
    state = screen.get("state")
    # A state nested past the stack's limit is already refused above; it only has no address to repeat.
    try:
        address = json.dumps(state, sort_keys=True) if isinstance(state, list) else None
    except RecursionError:
        address = None
    pair = (title, address)
    if pair in seen_pairs:
        problems.append(f"{title!r}: this title and state pair is already addressed")
    seen_pairs.add(pair)

    # The owner switch is a bool that gates the measuring inputs.
    marked = screen.get("marked")
    if not isinstance(marked, bool):
        problems.append("marked must be true or false")

    # A screen has a counterpart (route, origin, persona) or says why it has none.
    if "no_counterpart" in screen:
        reason = screen["no_counterpart"]
        if not (isinstance(reason, str) and reason.strip() and len(reason) <= MAX_REASON_LEN):
            problems.append(f"the no_counterpart reason must be 1 to {MAX_REASON_LEN} characters")
        if marked is True:
            problems.append("a screen with no counterpart cannot be marked")
        for field in ("route", "origin", "persona"):
            if field in screen:
                problems.append(f"a no_counterpart screen carries no {field}")
    else:
        _contract_counterpart(screen, routes, personas, problems)

    if marked is True:
        _contract_marked(screen, problems)
    else:
        for field in ("regions", "ready", "prepare", "fonts_required", "viewport", "nav_scope"):
            if field in screen:
                problems.append(f"an unmarked screen carries no {field}")

    # The declared design file (DC-35) is a flat file name of one canvas folder, and a marked screen
    # always has a route (the counterpart rule above), so the shape and the owner switch cover it.
    if "design_file" in screen:
        if not (isinstance(screen["design_file"], str) and _FILE.fullmatch(screen["design_file"])):
            problems.append(
                "design_file must be a plain file name (1 to 200 characters, no whitespace, control character or slash)"
            )
        if marked is not True:
            problems.append("design_file is only for a marked screen")

    # The click expectations are the loader's own check, so that rule exists once.
    try:
        check_expected_clicks(screen, path)
    except InputError as error:
        problems.append(str(error))

    # The screen-level switch-off is navigation, with its screen-level reason.
    if "navigation" in screen and screen["navigation"] is not False:
        problems.append("navigation may only be false")
    nav_off = screen.get("navigation") is False
    screen_reasons = screen.get("reasons")
    if "reasons" in screen and not isinstance(screen_reasons, dict):
        problems.append("a screen's reasons must be an object")
    else:
        reasons = screen_reasons or {}
        # With navigation on there is nothing to explain, so only the off marker may carry a reason.
        unknown_reasons = set(reasons) - ({"navigation"} if nav_off else set())
        if unknown_reasons:
            problems.append(f"a screen-level reason names no off marker: {sorted(unknown_reasons)}")
        if nav_off and "navigation" not in reasons:
            problems.append("navigation is switched off without a reason")
        if "navigation" in reasons:
            _contract_reason(reasons["navigation"], "the screen-level navigation reason", problems)
    return problems


def _contract_never_compared(never: Any) -> list[str]:
    """Check the map's list of what is deliberately never compared.

    Args:
        never: The raw ``never_compared`` value.

    Returns:
        One message per problem found.
    """
    if not isinstance(never, list):
        return ["never_compared must be a list"]
    problems: list[str] = []
    listed: list[str] = []
    for entry in never:
        if not isinstance(entry, dict) or set(entry) != {"name", "label", "reason"}:
            problems.append("a never_compared entry has exactly name, label and reason")
            continue
        if not all(isinstance(entry[key], str) and entry[key].strip() for key in ("name", "label")):
            problems.append("a never_compared entry needs a name and a label")
        elif not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", entry["name"]):
            problems.append("a never_compared name must be snake_case of at most 40 characters")
        elif not re.fullmatch(r"[A-Za-z0-9 -]{1,40}", entry["label"]):
            problems.append("a never_compared label must be 1 to 40 plain characters")
        elif entry["name"] in listed:
            problems.append("a never_compared name is listed twice")
        elif not (
            isinstance(entry["reason"], str) and entry["reason"].strip() and len(entry["reason"]) <= MAX_REASON_LEN
        ):
            problems.append(f"a never_compared entry needs a reason of 1 to {MAX_REASON_LEN} characters")
        if isinstance(entry["name"], str):
            listed.append(entry["name"])
    return problems


def check_map_contract(
    body: Any,
    digest_titles: frozenset[str],
    page_markup: dict[str, str],
    routes: frozenset[str],
    personas: frozenset[str],
    path: Path = Path("map.json"),
) -> list[str]:
    """Check a schema-2 screen map against everything it points at (DC-30).

    This is the whole map contract: document shape, addressing against the design digest, counterparts
    against the route manifest and persona list, the owner's ``marked`` switch with the measuring inputs,
    and every switch-off with its structured reason. :func:`load_map` guards a smaller set on every load;
    the contract test and a real run (:func:`validate_project`) both call this one function.

    Args:
        body: The parsed map document; any JSON value, so a broken file reports instead of raising.
        digest_titles: The bundle page titles the design digest carries.
        page_markup: Each digest page's normalized markup, by title.
        routes: The served route paths from the config's route manifest.
        personas: The persona names from the config's persona list.
        path: The map file, for the click-list messages.

    Returns:
        One message per problem, empty when the map is sound. A problem found on a screen starts with
        ``screen N (title):``, counting from 1.
    """
    if not isinstance(body, dict):
        return ["the map must be a JSON object"]
    problems: list[str] = []

    # Document shape: schema, closed keys, default tolerances and the never-compared list.
    schema = body.get("schema")
    if isinstance(schema, bool) or not isinstance(schema, int) or schema != SCHEMA:
        problems.append(f"schema must be {SCHEMA}")
    unknown = set(body) - _CONTRACT_TOP_KEYS
    if unknown:
        problems.append(f"unknown key(s) at the top level: {sorted(unknown)}")
    defaults = body.get("defaults")
    if (
        not isinstance(defaults, dict)
        or not _is_number(defaults.get("layout_px"))
        or not _is_number(defaults.get("delta_e"))
    ):
        problems.append("defaults need numeric layout_px and delta_e")
    elif not (_is_tolerance(defaults["layout_px"]) and _is_tolerance(defaults["delta_e"])):
        problems.append("defaults must be above zero")
    if isinstance(defaults, dict):
        unknown = set(defaults) - {"layout_px", "delta_e"}
        if unknown:
            problems.append(f"unknown key(s) in defaults: {sorted(unknown)}")
    problems += _contract_never_compared(body.get("never_compared"))
    screens = body.get("screens")
    if not isinstance(screens, list) or not screens:
        problems.append("at least one screen must be listed")
        screens = []

    # Per-screen rules; each screen's messages are headed by the screen so a long map stays findable.
    seen_pairs: set[tuple[Any, Any]] = set()
    for number, screen in enumerate(screens, start=1):
        shown = screen.get("title") if isinstance(screen, dict) else None
        heading = (
            f"screen {number} ({_shown_title(shown)[:_CONTRACT_TITLE_LEN]}):"
            if isinstance(shown, str) and shown.strip()
            else f"screen {number}:"
        )
        for problem in _contract_screen(screen, digest_titles, page_markup, routes, personas, seen_pairs, path):
            problems.append(f"{heading} {problem}")
    return problems


# One problem is cut to this many characters before it is joined into the message.
_MAX_PROBLEM_LEN = 300


def _one_line(text: str) -> str:
    """Make a problem safe for one printed line, whatever text from the project it quotes.

    Titles, routes and names come from files a pull request can change, and the message is printed as it
    stands: control and line-separator characters become spaces, whitespace is collapsed and a long
    problem is cut.

    Args:
        text: One problem.

    Returns:
        The same problem on one line, at most :data:`_MAX_PROBLEM_LEN` characters.
    """
    line = " ".join(_shown_title(text[: 2 * _MAX_PROBLEM_LEN]).split())
    return line if len(line) <= _MAX_PROBLEM_LEN else line[: _MAX_PROBLEM_LEN - 1] + "…"


def _contract_message(path: Path, problems: Sequence[str]) -> str:
    """Word the one failure a broken map ends a run with.

    Args:
        path: The map file.
        problems: Every problem the contract found; at least one.

    Returns:
        The map file, the count of all the problems and the first :data:`MAX_CONTRACT_PROBLEMS` of them, each on
        one line, then how many more there are.
    """
    shown = [_one_line(problem) for problem in problems[:MAX_CONTRACT_PROBLEMS]]
    rest = len(problems) - len(shown)
    count = "1 problem" if len(problems) == 1 else f"{len(problems)} problems"
    return f"screen map {path} breaks the contract ({count}): " + "; ".join(shown) + (f"; and {rest} more" if rest else "")


def _read_name_list(path: Path, label: str) -> frozenset[str]:
    """Read a config-named list of names: the route manifest or the persona list.

    Args:
        path: The file.
        label: What the file is, for the message.

    Returns:
        The names.

    Raises:
        InputError: When the file is unreadable, is not JSON or is not a list of strings.
    """
    body = _read_json(path, label)
    if not isinstance(body, list) or not all(isinstance(item, str) for item in body):
        raise InputError(f"the {label} {path} must be a JSON list of strings")
    return frozenset(body)


def _design_pages(canvases: Sequence[Any]) -> tuple[frozenset[str], dict[str, str]]:
    """Read the page titles and markup of every canvas's design bundle.

    A title on two canvases keeps both pages' markup, joined with a newline so that a label can never match
    across the seam between them.

    Args:
        canvases: The config's canvases, each with a ``name`` and a ``bundle`` path.

    Returns:
        The page titles of all canvases and each title's normalized markup.

    Raises:
        InputError: When a bundle cannot be read or unpacked; the canvas is named.
    """
    ingest = _ingest_module()
    markup: dict[str, str] = {}
    for canvas in canvases:
        try:
            unpacked = ingest.ingest(canvas.bundle.read_text(encoding="utf-8"), source=canvas.name)
        except (ingest.IngestError, OSError, ValueError, TypeError, RecursionError) as exc:
            raise InputError(_one_line(f"{canvas.name}: {exc}")) from exc
        for page in unpacked.pages:
            markup[page.title] = (
                f"{markup[page.title]}\n{page.normalized_markup}" if page.title in markup else page.normalized_markup
            )
    return frozenset(markup), markup


def validate_project(config: Any) -> None:
    """Hold a project's own map to the whole contract before anything is measured or judged (DC-30).

    Reads the map, the route manifest and persona list the config names, and the design bundles of every
    canvas, then runs :func:`check_map_contract`. A real run calls this twice on purpose: the run command
    before it starts the app, and :func:`main` before it reads a measurement, because the app is the pull
    request's own code and can rewrite these files while it runs.

    Args:
        config: The loaded project config (:class:`config.Config`).

    Raises:
        InputError: When a file cannot be read or is not what its role needs, or the map breaks the
            contract. The message names the map file, counts every problem and lists the first
            :data:`MAX_CONTRACT_PROBLEMS`.
    """
    path = config.map_file
    body = _read_json(path, "screen map")
    routes = _read_name_list(config.route_manifest_file, "route manifest")
    personas = _read_name_list(config.persona_list_file, "persona list")
    titles, markup = _design_pages(config.canvases)
    problems = check_map_contract(body, titles, markup, routes, personas, path)
    if problems:
        raise InputError(_contract_message(path, problems))


def load_measurements(folder: Path) -> tuple[bool, dict[str, dict[str, Any]]]:
    """Load every project's measurement file.

    Args:
        folder: The folder the spec wrote ``<project>.measure.json`` files into.

    Returns:
        Whether any measurement file was found, and the measurements keyed
        by project name. (The engine creates the folder itself since DC-34,
        so folder existence no longer means the stage ran.)

    Raises:
        InputError: When a file is unreadable, has another schema, names a
            browser twice or with an unsafe name, or lists a screen twice.
    """
    found: dict[str, dict[str, Any]] = {}
    if folder.is_dir():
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
            addresses = [screen_address(screen) for screen in body["screens"] if isinstance(screen, dict)]
            if len(set(addresses)) != len(addresses):
                raise InputError(f"measurement {path} lists the same screen twice")
            found[project] = body
    return bool(found), found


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
        if "no_counterpart" in screen:
            counts["no_counterpart"] += 1
        elif screen.get("marked") is True:
            counts["marked"] += 1
        else:
            counts["not_marked"] += 1
    return counts


def _convergence_status(verdicts: Sequence[str]) -> str:
    """Fold one screen's per-browser verdicts into its convergence status (R-D1).

    A difference in any browser outranks a clean comparison in another,
    and a clean comparison outranks having no verdict at all: an error
    or a skip in one browser must not hide another browser's match.

    Args:
        verdicts: The screen's verdicts, one per browser that produced a record.

    Returns:
        One of :data:`STATUS_DIFFERS`, :data:`STATUS_MATCH` and
        :data:`STATUS_NOT_MEASURED`.
    """
    if STATUS_DIFFERS in verdicts:
        return STATUS_DIFFERS
    if "match" in verdicts:
        return STATUS_MATCH
    return STATUS_NOT_MEASURED


def _unusable_record(canvas: str, manifest_path: str, problem: str) -> dict[str, Any]:
    """Build a staleness entry for a record the judge cannot use.

    Args:
        canvas: The canvas's name.
        manifest_path: The record's project-relative path.
        problem: What is wrong with it, in the judge's own words — never
            ingest's message, which embeds the path it was given.

    Returns:
        The ``unusable`` staleness entry.
    """
    return {
        "canvas": canvas,
        "refresh_manifest_path": manifest_path,
        "refresh_manifest": "unusable",
        "problem": problem,
    }


def _manifest_problem(manifest: Any, manifest_schema_version: int) -> str | None:
    """Say what is wrong with a record's shape, or ``None`` when the judge can use it.

    Args:
        manifest: The parsed record.
        manifest_schema_version: The manifest schema version this engine records.

    Returns:
        The problem's words, without any file path.
    """
    if not isinstance(manifest, dict):
        return "it is not a JSON object"
    version = manifest.get("schema_version")
    if version != manifest_schema_version:
        return f"its schema_version is {version!r}, this engine records {manifest_schema_version}"
    if not isinstance(manifest.get("pages"), dict):
        return "its pages are not a mapping"
    export_date = manifest.get("export_date")
    if export_date is None:
        return "its export_date is missing"
    if not isinstance(export_date, str) or not _EXPORT_DATE.fullmatch(export_date):
        return f"its export_date {export_date!r} is not a YYYY-MM-DD date"
    try:
        date.fromisoformat(export_date)
    except ValueError:
        return f"its export_date {export_date!r} is not a calendar date"
    return None


def _staleness_records(
    canvases: Sequence[tuple[str, Path, str, Path]], as_of: date, ingest: ModuleType
) -> list[dict[str, Any]]:
    """Read every canvas's recorded refresh manifest against its bundle (R-D2).

    A record is paired with its canvas by convention (M4a); a missing or
    unusable record is data, never a failure, and a bundle that cannot
    be unpacked at all is a broken pipeline (exit 2 through the caller).

    Args:
        canvases: ``(name, bundle path, manifest path string, manifest file
            path)`` per canvas, in canvas order.
        as_of: The run's date.
        ingest: The engine's ingest module.

    Returns:
        One staleness entry per canvas, in canvas order.

    Raises:
        InputError: When a canvas with a record cannot be unpacked; the
            canvas is named.
    """
    records: list[dict[str, Any]] = []
    for name, bundle, manifest_path, manifest_file in canvases:
        # No record, no bundle read: a project without one runs exactly as before (AC3.2).
        if not manifest_file.exists():
            records.append({"canvas": name, "refresh_manifest_path": manifest_path, "refresh_manifest": "missing"})
            continue
        # The judge words the problem itself: ingest's messages embed the path they were given.
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except OSError:
            records.append(_unusable_record(name, manifest_path, "it cannot be read"))
            continue
        except UnicodeDecodeError:
            records.append(_unusable_record(name, manifest_path, "it is not UTF-8 text"))
            continue
        except json.JSONDecodeError:
            records.append(_unusable_record(name, manifest_path, "it is not valid JSON"))
            continue
        problem = _manifest_problem(manifest, ingest.MANIFEST_SCHEMA_VERSION)
        if problem is not None:
            records.append(_unusable_record(name, manifest_path, problem))
            continue
        # A bundle that cannot be unpacked breaks every stage after it, so this is exit 2, not a flag.
        try:
            unpacked = ingest.ingest(bundle.read_text(encoding="utf-8"), source=name)
            report = ingest.compare(manifest, ingest.digest_of(unpacked))
        except (ingest.IngestError, OSError, UnicodeDecodeError) as exc:
            raise InputError(f"canvas {name}: {exc}") from exc
        export_date = manifest["export_date"]
        records.append(
            {
                "canvas": name,
                "refresh_manifest_path": manifest_path,
                "refresh_manifest": "recorded",
                "export_date": export_date,
                "age_days": (as_of - date.fromisoformat(export_date)).days,
                "design_refreshed": report.flagged,
                "changed": report.changed,
                "added": report.added,
                "removed": report.removed,
            }
        )
    # One composer per sentence (DC-16, F7): the printed line rides the
    # record verbatim, and the readers quote it, never their own wording.
    for record in records:
        record["line"] = _staleness_line(record)
    return records


def _shown_title(title: str) -> str:
    """Make a page title safe for one line of output (M4a).

    Ingest refuses such characters in the titles it reads, but a removed
    page's title comes from the recorded manifest, a file a pull request can
    change. So any control or line-separator character — the alphabet the map
    title rule refuses — becomes one space: one canvas stays one printed
    line. The staleness record keeps the title as it was.

    Args:
        title: The page title.

    Returns:
        The printable title.
    """
    return "".join(
        " " if unicodedata.category(char).startswith("C") or unicodedata.category(char) in ("Zl", "Zp") else char
        for char in title
    )


def _staleness_line(record: dict[str, Any]) -> str:
    """Render one staleness record as the line a run prints (R-D2, DC-16 F7).

    The words are M1's ("design unchanged"; "design refreshed — review
    the findings" with the changed, added and removed pages in that
    order), prefixed with the canvas's name and, for a recorded
    manifest, its export date and age. The line is recorded verbatim on
    the record itself, so the readers quote it instead of recomposing
    it — one composer per sentence.

    Args:
        record: One staleness record, in canvas order.

    Returns:
        The line, exactly as the run prints it.
    """
    name = record["canvas"]
    if record["refresh_manifest"] == "missing":
        return _shown_title(f"{name}: export age unknown: no refresh manifest at {record['refresh_manifest_path']}")
    if record["refresh_manifest"] == "unusable":
        return _shown_title(
            f"{name}: export age unknown: the refresh manifest at {record['refresh_manifest_path']}"
            f" is unusable: {record['problem']}; record it again"
        )
    head = (
        f"{name}: design export dated {record['export_date']}, {record['age_days']} days old; "
        + ("design refreshed — review the findings" if record["design_refreshed"] else "design unchanged")
    )
    # The page lists join one line, in M1's order, each only when it has entries.
    parts = [
        f"{word} pages: " + ", ".join(_shown_title(title) for title in record[key])
        for word, key in (("changed", "changed"), ("added", "added"), ("removed", "removed"))
        if record[key]
    ]
    # The canvas name is a folder name from the pull request, so the whole line is cleaned, not only the titles.
    return _shown_title(head + ("; " + "; ".join(parts) if parts else ""))


def _clear_outputs(out_dir: Path) -> None:
    """Remove the judge's own earlier output, so a failed run leaves nothing old to read.

    Args:
        out_dir: The output folder; nothing but ``fidelity.json``, a legacy ``summary.json`` and
            legacy per-browser ``*fidelity.json`` files an older engine wrote is touched.
    """
    # ``*fidelity.json`` (no dot before the stem) matches the single contract and the per-browser
    # files; the old ``*.fidelity.json`` pattern matched neither ``fidelity.json`` nor ``summary.json``.
    for path in [out_dir / "summary.json", *out_dir.glob("*fidelity.json")]:
        path.unlink(missing_ok=True)


def _check_stated_tolerances(defaults: dict[str, Any], stated: dict[str, Any], map_path: Path) -> None:
    """Refuse a config tolerance that disagrees with the map.

    The map's defaults are the only fallback. A config value that silently won would move verdicts, and one
    that was silently ignored would mislead its author, so a disagreement stops the run.

    Args:
        defaults: The map's default tolerances.
        stated: The ``default_tolerances`` keys the config file itself states.
        map_path: The map file, for the message.

    Raises:
        InputError: When a stated value differs from the map's.
    """
    for key, value in stated.items():
        if value != defaults[key]:
            raise InputError(
                f"the config states default_tolerances.{key} = {json.dumps(value)} but the screen map {map_path} "
                f"says {json.dumps(defaults[key])}; the map's defaults are the only fallback, so make them agree "
                "or remove the key from the config"
            )


def _stale_regions(marked: list[dict[str, Any]], measured: dict[str, dict[str, Any]]) -> list[str]:
    """Find every region whose design selector matched nothing, before anything is judged.

    Judging stops at a screen's first malformed region, so staleness is looked for on its own: nothing
    can hide it. Only an explicit ``"box": null`` on the design side counts; a record without the key is
    broken, which the screen's own verdict reports.

    Args:
        marked: The marked screens of the map.
        measured: Per browser, the measured screens by :func:`screen_address`.

    Returns:
        One description per stale region, naming browser, screen and region.
    """
    hits: list[str] = []
    for project, by_address in sorted(measured.items()):
        for screen in marked:
            record = by_address.get(screen_address(screen))
            if record is None or record.get("status") != "measured":
                continue
            design = record.get("design")
            regions = design.get("regions") if isinstance(design, dict) else None
            if not isinstance(regions, dict):
                continue
            state = f" {json.dumps(screen['state'])}" if "state" in screen else ""
            for spec in screen["regions"]:
                region = regions.get(spec["name"])
                if isinstance(region, dict) and "box" in region and region["box"] is None:
                    hits.append(f"{project}: screen {screen['title']!r}{state}, region {spec['name']}")
    return hits


def run(
    map_path: Path,
    measure_dir: Path,
    out_dir: Path,
    *,
    projects: Sequence[str],
    site_hosts: frozenset[str] = frozenset(),
    stated_tolerances: dict[str, Any] | None = None,
    today: date | None = None,
    canvases: Sequence[tuple[str, Path, str, Path]] = (),
) -> int:
    """Judge every browser's measurements and write the reports.

    Args:
        map_path: The screen map.
        measure_dir: The folder of measurement files.
        out_dir: Where to write ``fidelity.json``, the single contract; created on every
            successful run so an absent folder means the step never ran.
        projects: The configured browsers; one without a measurement file is named as missing.
        site_hosts: The hosts the config lists as the compared site's own.
        stated_tolerances: The default tolerances the config file states, checked against the map.
        today: The run's date, injectable so tests never depend on the clock; the UTC clock
            when omitted.
        canvases: ``(name, bundle path, manifest path string, manifest file path)`` per
            design canvas, in canvas order; empty when the caller has none (M4a staleness).

    Returns:
        0 when done, 2 when the pipeline is broken: unusable input, a tolerance disagreement or a stale map.
    """
    as_of = today or datetime.now(timezone.utc).date()
    _clear_outputs(out_dir)
    try:
        screen_map = load_map(map_path)
        _check_stated_tolerances(screen_map["defaults"], stated_tolerances or {}, map_path)
        found, measurements = load_measurements(measure_dir)
        marked = [s for s in screen_map["screens"] if s["marked"]]
        measured = {
            project: {screen_address(s): s for s in body["screens"] if isinstance(s, dict)}
            for project, body in measurements.items()
        }
        stale = _stale_regions(marked, measured)
        if stale:
            raise StaleMapError(
                "stale map: the design selector matched nothing (the design may have been refreshed; update the "
                "screen map): " + "; ".join(stale)
            )
        # Staleness is computed before anything is written or printed, so a bundle that cannot
        # be unpacked exits 2 having written no summary and printed no staleness line (M4a).
        staleness = _staleness_records(canvases, as_of, _ingest_module())
    except InputError as exc:
        print(f"judge: {exc}", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    defaults = screen_map["defaults"]
    totals = {"compared": 0, "not_compared": 0, "errors": 0, "findings": 0}
    # One screens list per measured browser, keyed by its name (M4c): the per-browser files are gone.
    screens: dict[str, list[dict[str, Any]]] = {}
    # Per screen, the lowest coverage over the browsers of the lower of the two sides (KAN-332), so the summary says how
    # much "0 findings" covered and a well-covered design cannot flatter a poorly covered page.
    lowest_by_screen: dict[str, float] = {}
    # Each screen's verdicts, one per browser, for the convergence fold (R-D1).
    verdicts_by_address: dict[str, list[str]] = {}
    for project, by_address in sorted(measured.items()):
        # One table per browser: a click on one screen lands on the state another screen measured (KAN-279).
        context = navigation_context(marked, by_address, site_hosts)
        results = [
            judge_screen(screen, by_address.get(screen_address(screen)), defaults, context) for screen in marked
        ]
        for result in results:
            if result["verdict"] in ("match", "differs"):
                totals["compared"] += 1
                if "blocks" in result:
                    lower = min(result["blocks"]["app"]["coverage"], result["blocks"]["design"]["coverage"])
                    key = screen_address(result)
                    lowest_by_screen[key] = min(lower, lowest_by_screen.get(key, lower))
            elif result["verdict"] == "not_compared":
                totals["not_compared"] += 1
            else:
                totals["errors"] += 1
            totals["findings"] += len(result["findings"])
            verdicts_by_address.setdefault(screen_address(result), []).append(result["verdict"])
        screens[project] = results

    # Token conformance (DC-19) is judged beside the screens, never inside them: it is advisory,
    # so it reads its own files and adds to no verdict, count or printed line.
    tokens_module = _tokens_module()
    tokens = tokens_module.fit(
        tokens_module.judge_tokens(
            marked,
            {
                project: {address for address, record in by_address.items() if record.get("status") == "measured"}
                for project, by_address in measured.items()
            },
            tokens_module.load_records(measure_dir, sorted(measurements), screen_address),
            screen_address,
        )
    )

    # One status per map screen, in map order, marked or not (R-D1); the fold never gates.
    convergence = [
        {
            **_identity(screen),
            "status": _convergence_status(verdicts_by_address.get(screen_address(screen), [])),
        }
        for screen in screen_map["screens"]
    ]
    # The single versioned contract (M4c, R-D5): the rollup first, the per-browser screens last,
    # keys in the byte-parity-checked order of docs/fidelity-schema.md.
    report = {
        "schema_version": FIDELITY_SCHEMA_VERSION,
        "as_of": as_of.isoformat(),
        "measure_dir_found": found,
        "projects": sorted(measurements),
        "projects_missing": [name for name in projects if name not in measurements],
        "status_counts": _status_counts(screen_map["screens"]),
        "convergence": convergence,
        "staleness": staleness,
        **totals,
        "coverage": {"lowest": min(lowest_by_screen.values()), "highest": max(lowest_by_screen.values())}
        if lowest_by_screen
        else None,
        "tokens": tokens,
        "screens": screens,
    }
    # newline="\n": the file is compared byte for byte across machines (R-G3), and Windows' default would write CRLF.
    (out_dir / "fidelity.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    covered = (
        f"; regions cover {min(lowest_by_screen.values()):g}% to {max(lowest_by_screen.values()):g}% of each screen"
        if lowest_by_screen
        else ""
    )
    print(
        f"judge: {len(measurements)} projects, {totals['compared']} screens compared, "
        f"{totals['findings']} findings, {totals['errors']} errors{covered}",
        file=sys.stderr,
    )
    # One staleness line per canvas, after the judge line (M4a): J1's trigger is a run
    # reminding the owner the export is old.
    for record in staleness:
        print(record["line"], file=sys.stderr)
    return 0


def _config_module() -> ModuleType:
    """Load the engine's config module from beside this file.

    The engine's modules are plain files, run as scripts or loaded by path, so the sibling is loaded by
    path too and the judge works from any directory.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("design_compare_config", Path(__file__).with_name("config.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _ingest_module() -> ModuleType:
    """Load the engine's ingest module from beside this file.

    The judge is run as a script or loaded by path without the engine folder on the path, so the
    sibling is loaded by path too, exactly as :func:`_config_module` does.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("design_compare_ingest", Path(__file__).with_name("ingest.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _tokens_module() -> ModuleType:
    """Load the token rules from beside this file, as :func:`_ingest_module` loads ingest.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("design_compare_tokens", Path(__file__).with_name("tokens.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None, *, today: date | None = None) -> int:
    """Run the judge from the command line.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.
        today: The run's date, injectable so tests never depend on the clock; the UTC
            clock when omitted.

    Returns:
        0 when done, 2 when the config or the input is unusable, the map breaks the contract
        (:func:`validate_project`) or the map is stale.
    """
    config_module = _config_module()
    parser = argparse.ArgumentParser(description="Judge the design-comparison measurements.")
    parser.add_argument("--config", type=Path, default=Path(config_module.CONFIG_FILENAME), help="the config file")
    parser.add_argument("--measure-dir", type=Path, required=True, help="the measurement files' folder")
    parser.add_argument("--out-dir", type=Path, required=True, help="where to write the reports")
    args = parser.parse_args(argv)
    # Cleared before the config is read, so an unusable config leaves no old report either.
    _clear_outputs(args.out_dir)
    try:
        config = config_module.load_config(args.config)
    except config_module.ConfigError as exc:
        print(f"judge: {exc}", file=sys.stderr)
        return 2
    # The whole map contract, before any measurement is read: a broken map is a broken pipeline (DC-30).
    try:
        validate_project(config)
    except InputError as exc:
        print(f"judge: {exc}", file=sys.stderr)
        return 2
    return run(
        config.map_file,
        args.measure_dir,
        args.out_dir,
        projects=config.browser_projects,
        site_hosts=frozenset(config.site_hosts),
        stated_tolerances=config.stated_tolerances,
        today=today,
        canvases=[
            (canvas.name, canvas.bundle, canvas.refresh_manifest_path, canvas.refresh_manifest_file)
            for canvas in config.canvases
        ],
    )


if __name__ == "__main__":
    sys.exit(main())
