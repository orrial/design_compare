"""The token-conformance rules (DC-19, M5): which colours and fonts are not the design system's.

The measuring stage writes ``<browser>.tokens.json``: per screen, what
the canvas's token block declares and what the live page uses, both as
the browser computed them (``engine/tokens.ts``). This module reads those
records, decides what is drift and builds the ``tokens`` object of
``fidelity.json``. Drift is membership: a value the screen's own source
does not list.

Two rules shape everything here. The records come from the pull request's
own run, so each one is validated and a bad one becomes that screen's
stated reason. And the check is advisory, so nothing here raises, changes
a verdict or grows ``fidelity.json`` past the room its reader allows.

The module is standalone (standard library only) so the judge can load it
by path.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

#: The three things the check compares.
KINDS = ("colours", "font_families", "text_styles")
#: The drift entry kinds, in the order the outputs list them.
DRIFT_KINDS = ("text_colour", "background_colour", "border_colour", "font_family", "text_style")
#: The record's colour properties and the drift kind each one raises.
_PROPERTIES = {"text": "text_colour", "background": "background_colour", "border": "border_colour"}
#: A text style's four parts, in the order they are keyed and sorted.
STYLE_PARTS = ("family", "size", "weight", "line_height")

#: The record bounds ``engine/tokens.ts`` writes within; a contract test pins the pairs.
MAX_TOKEN_ENTRIES = 200
MAX_TOKEN_SOURCE = 500
MAX_TOKEN_TEXT = 80
MAX_TOKEN_EXAMPLE = 60
#: The longest count a record may state: far above any page, far below a number built to break a sum.
_MAX_COUNT = 1_000_000
#: The most one token file may weigh and still be read.
MAX_FILE_BYTES = 16 * 1024 * 1024
#: The most drift entries ``fidelity.json`` carries, and the most screens one entry names.
MAX_DRIFT = 200
MAX_ENTRY_SCREENS = 10
#: The most the ``tokens`` object may add to ``fidelity.json``; its reader allows exactly this much more.
MAX_TOKENS_BYTES = 1024 * 1024

#: The stated reasons (F4).
NOT_MEASURED = "the screen was not measured"
NO_EXPORT_TOKENS = "the design export carries no design system tokens"
NO_VALUES = "the token block gave no values"
UNREADABLE = "the token record is unreadable"
_UNAVAILABLE = {
    "reader_failed": "the page's styles could not be read",
    "block_too_large": "the design export's token block is too large to read",
}
_PLURALS = {"colours": "colours", "font_families": "font families", "text_styles": "text styles"}


def _string(value: Any, limit: int) -> bool:
    """Tell whether a value is a string within a length.

    Args:
        value: Anything.
        limit: The longest allowed.

    Returns:
        Whether it fits.
    """
    return isinstance(value, str) and len(value) <= limit


def _count(value: Any, low: int = 0) -> bool:
    """Tell whether a value is a plausible count.

    Args:
        value: Anything.
        low: The smallest allowed.

    Returns:
        Whether it is an integer, not a boolean, within range.
    """
    return type(value) is int and low <= value <= _MAX_COUNT


def _list(value: Any, limit: int, check: Callable[[Any], bool]) -> bool:
    """Tell whether a value is a bounded list whose every item passes.

    Args:
        value: Anything.
        limit: The most items.
        check: The item test.

    Returns:
        Whether it is.
    """
    return isinstance(value, list) and len(value) <= limit and all(check(item) for item in value)


def _style(value: Any) -> bool:
    """Tell whether a value carries the four text-style strings.

    Args:
        value: Anything.

    Returns:
        Whether it does.
    """
    return isinstance(value, dict) and all(_string(value.get(part), MAX_TOKEN_TEXT) for part in STYLE_PARTS)


def _use(value: Any) -> bool:
    """Tell whether a used entry carries a positive count and an example.

    Args:
        value: Anything.

    Returns:
        Whether it does.
    """
    return isinstance(value, dict) and _count(value.get("count"), 1) and _string(value.get("example"), MAX_TOKEN_EXAMPLE)


def _valid_read(record: Mapping[str, Any]) -> bool:
    """Tell whether a ``read`` record has the shape the rules rely on.

    Args:
        record: The record.

    Returns:
        Whether every part is well formed and within its bound.
    """
    found = record.get("source")
    if not isinstance(found, dict):
        return False

    def text(value: Any) -> bool:
        return _string(value, MAX_TOKEN_TEXT)

    return (
        _list(found.get("colours"), MAX_TOKEN_SOURCE, text)
        and _list(found.get("families"), MAX_TOKEN_SOURCE, text)
        and _list(found.get("text_styles"), MAX_TOKEN_SOURCE, _style)
        and _list(found.get("over_limit"), len(KINDS), lambda kind: kind in KINDS)
        and _list(
            record.get("colours"),
            MAX_TOKEN_ENTRIES,
            lambda use: _use(use) and use.get("property") in tuple(_PROPERTIES) and text(use.get("value")),
        )
        and _list(record.get("texts"), MAX_TOKEN_ENTRIES, lambda use: _use(use) and _style(use))
        and _count(record.get("values_left_out"))
        and _count(record.get("elements_left_out"))
    )


def _source_reasons(record: Any) -> dict[str, str]:
    """Say, per kind, why a screen's record cannot be compared.

    Args:
        record: The screen's record, or ``None`` when there is none.

    Returns:
        Kind to reason; a kind that can be compared is absent.
    """
    status = record.get("status") if isinstance(record, dict) else None
    if status == "no_source":
        return dict.fromkeys(KINDS, NO_EXPORT_TOKENS)
    if status == "unavailable":
        code = record.get("reason")
        return dict.fromkeys(KINDS, _UNAVAILABLE.get(code, UNREADABLE) if isinstance(code, str) else UNREADABLE)
    if status != "read" or not _valid_read(record):
        return dict.fromkeys(KINDS, UNREADABLE)
    found = record["source"]
    lists = {"colours": found["colours"], "font_families": found["families"], "text_styles": found["text_styles"]}
    over = found["over_limit"]
    # A cut list is checked first: judging against part of one would report listed values as drift.
    empty = not over and not any(lists.values())
    reasons: dict[str, str] = {}
    for kind in KINDS:
        if kind in over:
            reasons[kind] = f"the design system lists too many {_PLURALS[kind]} to check"
        elif empty:
            reasons[kind] = NO_VALUES
        elif not lists[kind]:
            reasons[kind] = f"the design system lists no {_PLURALS[kind]}"
    return reasons


def _drift(record: Mapping[str, Any], reasons: Mapping[str, str]) -> dict[tuple[str, ...], list[Any]]:
    """Apply the membership rules to one valid record.

    Args:
        record: A ``read`` record.
        reasons: The kinds that cannot be compared.

    Returns:
        ``(kind, value parts...)`` to ``[count, example]``, in page order.
    """
    found = record["source"]
    out: dict[tuple[str, ...], list[Any]] = {}

    def add(key: tuple[str, ...], use: Mapping[str, Any]) -> None:
        entry = out.setdefault(key, [0, use["example"]])
        entry[0] += use["count"]

    if "colours" not in reasons:
        listed = set(found["colours"])
        for use in record["colours"]:
            if use["value"] not in listed:
                add((_PROPERTIES[use["property"]], use["value"]), use)
    families = {name.casefold() for name in found["families"]}
    styles = {(s["family"].casefold(), s["size"], s["weight"], s["line_height"]) for s in found["text_styles"]}
    for use in record["texts"]:
        if "font_families" not in reasons and use["family"].casefold() not in families:
            # A wrong family is the finding; its size and weight are not reported a second time.
            add(("font_family", use["family"]), use)
        elif (
            "text_styles" not in reasons
            and (use["family"].casefold(), use["size"], use["weight"], use["line_height"]) not in styles
        ):
            add(("text_style", *(use[part] for part in STYLE_PARTS)), use)
    return out


def share(entries: Sequence[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Cut a list of entries to a limit, taking from each kind in turn.

    A plain cut from the end would drop every font behind the many colour
    entries unstyled browser defaults produce.

    Args:
        entries: Entries with a ``kind``, in output order.
        limit: The most to keep.

    Returns:
        The kept entries, still in output order.
    """
    queues: dict[str, list[int]] = {}
    for index, entry in enumerate(entries):
        queues.setdefault(entry["kind"], []).append(index)
    picked: list[int] = []
    depth = 0
    while len(picked) < min(limit, len(entries)):
        picked += [queue[depth] for queue in queues.values() if depth < len(queue)]
        depth += 1
    return [entries[index] for index in sorted(picked[: max(limit, 0)])]


def judge_tokens(
    marked: Sequence[Mapping[str, Any]],
    measured: Mapping[str, set[str]],
    records: Mapping[str, Mapping[str, Any]],
    address_of: Callable[[Mapping[str, Any]], str],
) -> dict[str, Any]:
    """Build the ``tokens`` object from the screens' records.

    Args:
        marked: The marked map screens, in map order.
        measured: Per browser, the addresses of the screens it measured.
        records: Per browser, the token record by screen address.
        address_of: The judge's screen address function.

    Returns:
        The ``tokens`` object: what was compared, what was not and why, and
        the drift entries, bounded in number.
    """
    compared = dict.fromkeys(KINDS, 0)
    not_compared: list[dict[str, Any]] = []
    entries: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    left_out = {"values_left_out": 0, "elements_left_out": 0}
    for screen in marked:
        address = address_of(screen)
        identity = {key: screen[key] for key in ("title", "state") if key in screen}
        browsers = [name for name in sorted(measured) if address in measured[name]]
        reasons: dict[str, str] = dict.fromkeys(KINDS, NOT_MEASURED)
        found: dict[tuple[str, ...], list[Any]] = {}
        dropped = dict.fromkeys(left_out, 0)
        for position, name in enumerate(browsers):
            record = records.get(name, {}).get(address)
            gaps = _source_reasons(record)
            # A kind is compared when any browser could compare it; otherwise the first browser's reason stands.
            reasons = gaps if position == 0 else {kind: reason for kind, reason in reasons.items() if kind in gaps}
            if len(gaps) == len(KINDS):
                continue
            for key, (count, example) in _drift(record, gaps).items():
                if key not in found or count > found[key][0]:
                    found[key] = [count, example]
            for key in dropped:
                dropped[key] = max(dropped[key], record[key])
        for key in left_out:
            left_out[key] += dropped[key]
        grouped: dict[str, list[str]] = {}
        for kind in KINDS:
            if kind in reasons:
                grouped.setdefault(reasons[kind], []).append(kind)
            else:
                compared[kind] += 1
        not_compared += [{**identity, "kinds": kinds, "reason": reason} for reason, kinds in grouped.items()]
        for key, (count, example) in found.items():
            entries.setdefault(key, []).append({**identity, "count": count, "example": example})

    ordered = sorted(
        entries.items(),
        key=lambda item: (DRIFT_KINDS.index(item[0][0]), -sum(s["count"] for s in item[1]), item[0][1:]),
    )
    drift = []
    for (kind, *parts), screens in ordered:
        value = dict(zip(STYLE_PARTS, parts)) if kind == "text_style" else {"value": parts[0]}
        drift.append(
            {
                "kind": kind,
                **value,
                "count": sum(s["count"] for s in screens),
                "screens": screens[:MAX_ENTRY_SCREENS],
                "screens_left_out": max(0, len(screens) - MAX_ENTRY_SCREENS),
            }
        )
    kept = share(drift, MAX_DRIFT)
    return {
        "freshness": "unknown",
        "compared": compared,
        "not_compared": not_compared,
        "drift": kept,
        "drift_left_out": len(drift) - len(kept),
        "not_compared_left_out": 0,
        **left_out,
    }


def written_size(tokens: Mapping[str, Any]) -> int:
    """Measure what the object adds to ``fidelity.json``, never under.

    The file is indented JSON with non-ASCII escaped, so the object is
    measured as a member of an object (the same indentation), plus one byte
    per line for a two-byte line end.

    Args:
        tokens: The ``tokens`` object.

    Returns:
        The size in bytes.
    """
    text = json.dumps({"tokens": tokens}, indent=2)
    return len(text) + text.count("\n")


def fit(tokens: dict[str, Any]) -> dict[str, Any]:
    """Cut the object until it fits its byte bound, counting what was cut.

    Drift entries go first (taken from each kind in turn), then the
    not-compared records.

    Args:
        tokens: The ``tokens`` object.

    Returns:
        The object unchanged when it fits, else a cut copy.
    """
    if written_size(tokens) <= MAX_TOKENS_BYTES:
        return tokens

    def cut(entries: int, screens: int) -> dict[str, Any]:
        kept = share(tokens["drift"], entries)
        return {
            **tokens,
            "drift": kept,
            "drift_left_out": tokens["drift_left_out"] + len(tokens["drift"]) - len(kept),
            "not_compared": tokens["not_compared"][:screens],
            "not_compared_left_out": len(tokens["not_compared"]) - screens,
        }

    def largest(top: int, build: Callable[[int], dict[str, Any]]) -> dict[str, Any]:
        low, high = 0, top
        while low < high:
            middle = (low + high + 1) // 2
            if written_size(build(middle)) <= MAX_TOKENS_BYTES:
                low = middle
            else:
                high = middle - 1
        return build(low)

    screens = len(tokens["not_compared"])
    fitted = largest(len(tokens["drift"]), lambda count: cut(count, screens))
    if written_size(fitted) <= MAX_TOKENS_BYTES:
        return fitted
    return largest(screens, lambda count: cut(0, count))


def load_records(
    measure_dir: Path,
    projects: Sequence[str],
    address_of: Callable[[Mapping[str, Any]], str],
) -> dict[str, dict[str, Any]]:
    """Read each measured browser's token file; never raises.

    Args:
        measure_dir: The measurement folder.
        projects: The measured browsers (plain names, validated by the judge).
        address_of: The judge's screen address function.

    Returns:
        Per browser, the records by screen address; empty for a browser whose
        file is missing, too large or not a token file, so its screens read as
        unreadable.
    """
    out: dict[str, dict[str, Any]] = {}
    for project in projects:
        out[project] = {}
        path = Path(measure_dir) / f"{project}.tokens.json"
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            body = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(body, dict) or body.get("schema") != 1 or not isinstance(body.get("screens"), list):
                continue
            # Addressing serialises the record's own title, which can be nested too deeply as well.
            out[project] = {address_of(record): record for record in body["screens"] if isinstance(record, dict)}
        except (OSError, ValueError, RecursionError):
            continue
    return out
