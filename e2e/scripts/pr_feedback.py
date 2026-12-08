"""Pull-request feedback comment for the e2e design checks (KAN-220, epic KAN-198 A14).

When the e2e run finds pages a person should look at, either because a
screenshot changed against its baseline (``collect_pr_feedback.py``) or because
the design token check found an off-token value, this script posts ONE comment
on the pull request: a table of the flagged pages, where their images are, and
the advisory vision reviewer's note for each page it reviewed. The comment is
created the first time and updated in place afterwards (found by a hidden
marker, and only when the bot wrote it). When a later run is clean, the comment
is rewritten as resolved so it cannot keep describing a change that was fixed.
See ``SYSTEM_DESIGN.md`` section 14, "PR feedback (KAN-220, A14)", for the
reasoning.

What is trusted: the reviewer's note is posted exactly as ``vision_review.py``
wrote it (its header comes from our own records and the model's text sits under
a fixed "untrusted" heading, already defused). Every other string taken from a
flag record is defused with the same function. Every link in the comment is
built from this script's own arguments. Standard library only::

    GH_TOKEN=... python3 e2e/scripts/pr_feedback.py --changes-dir ... --tokens-dir ... \\
        --notes-dir ... --repo owner/name --pr 5 --sha <sha> --run-url <url> --e2e-result failure

``--fidelity-dir`` (KAN-227, A15) adds an advisory "Design fidelity" section from the design
comparison's reports (``e2e/scripts/design_compare.py``). Those reports are written by code in the
pull request and this job holds a write token, so every record is validated and the section is
rebuilt from the validated fields, never copied from a text field of the report. Since KAN-278 the
section is short and in plain words, written by ``design_plain.py`` (the same words as the HTML
report); ``--report-url`` links to the report and is accepted only for this repository's artifact URLs.

``--dry-run`` prints the comment instead of posting it and needs no token.
Exit codes: 0 done (including "nothing to post"), 2 a flag file is malformed,
the token is missing or GitHub refused the request, or a design-comparison report was
malformed (the rest of the feedback is still posted first).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Callable, NamedTuple

import design_plain as dp
import vision_review as vr

MARKER = "<!-- e2e-pr-feedback -->"
# The comment author the GitHub Actions token posts as; a person's comment with the marker is never edited.
BOT_LOGIN = "github-actions[bot]"
# GitHub rejects comment bodies over 65,536 characters; stay clear of the edge.
COMMENT_LIMIT = 60_000
TABLE_LIMIT = 100
REASON_LIMIT = 160
# Room for a seven-digit count and five tool names of the longest length the reviewer prints (never cut).
DENIALS_LIMIT = 240
ROUTE_LIMIT = 200
PROJECT_LIMIT = 80
# The artifact each producer's images are uploaded as, and how long CI keeps them (pinned equal to ci.yml's
# retention-days by tests/integration/test_e2e_pr_feedback_contract.py).
ARTIFACTS = {"changes": "pr-feedback-flags", "tokens": "design-token-reports"}
RETENTION_DAYS = 14
# KAN-227 (A15): the design comparison's report artifact, pinned equal to ci.yml's upload by the contract test.
FIDELITY_ARTIFACT = "design-compare-report"
# Whether design-comparison findings alone may CREATE the comment. False updates an existing comment only.
# True is the default because "a page with an export gets a fidelity result on its pull request" is the
# ticket's point, and the owner chose it on 2026-11-07 (SYSTEM_DESIGN, KAN-227); flip to False if it proves noisy.
FIDELITY_CREATES_COMMENT = True
# The section's own share of the comment, so it is cut before the screenshot and token rows are.
FIDELITY_LIMIT = 12_000
# Plain lines shown per screen; the rest are "and N more in the report" (KAN-278).
FIDELITY_LINES = 4
# Where the report is inside the downloaded artifact (the builder writes it beside the judge's reports).
FIDELITY_REPORT_FILE = "report/design-report.html"
# Bounds on what a report may hold; a report beyond them is a fault in its producer.
FIDELITY_PROJECT_LIMIT = 20
FIDELITY_SCREEN_LIMIT = 50
FIDELITY_FINDING_LIMIT = 200
FIDELITY_COUNT_LIMIT = 1_000_000
_FIDELITY_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_FIDELITY_VERDICTS = ("match", "differs", "not_compared", "error")
_FIDELITY_STATUSES = ("marked", "not_marked", "no_counterpart")
DEFAULT_API_URL = "https://api.github.com"

Api = Callable[[str, str, Any], "tuple[int, Any]"]


class PostError(Exception):
    """GitHub refused a request, or its answer could not be used."""


class Item(NamedTuple):
    """One flagged page with everything the comment shows about it.

    Attributes:
        kind: ``changes`` (screenshot-change producer) or ``tokens`` (token check).
        flag: The flag record.
        note: The reviewer's note text, or ``None`` when no note file exists.
        images: Where the images are, as ``<artifact>/<path>``: a folder for a
            screenshot change, the file for a token violation.
        has_baseline: Whether a before image exists (false for a new checkpoint).
    """

    kind: str
    flag: vr.Flag
    note: str | None
    images: str
    has_baseline: bool


def missing_producers(changes_dir: Path, tokens_dir: Path) -> list[str]:
    """Name the producers whose folder is absent.

    An absent folder means the step that writes it never ran or its artifact
    could not be downloaded, which is different from "ran and found nothing".

    Args:
        changes_dir: The screenshot-change producer's folder.
        tokens_dir: The token check's folder.

    Returns:
        Readable names of the producers whose folder does not exist.
    """
    producers = (("screenshot-change flags", changes_dir), ("design-token flags", tokens_dir))
    return [name for name, folder in producers if not folder.is_dir()]


def load_items(changes_dir: Path, tokens_dir: Path, notes_dir: Path) -> list[Item]:
    """Read the flags of both producers and the reviewer's notes for them.

    A producer folder that does not exist (its job crashed before writing it)
    contributes nothing here, so the other producer's flags are still worth a
    comment; :func:`missing_producers` names the absent ones so the comment can
    say it may be incomplete.

    Args:
        changes_dir: The screenshot-change producer's folder.
        tokens_dir: The token check's folder.
        notes_dir: The reviewer's output folder.

    Returns:
        Screenshot changes first, then token violations; each by project and route.

    Raises:
        vr.FlagFileError: When a flag file is malformed.
    """
    items: list[Item] = []
    for kind, root in (("changes", changes_dir), ("tokens", tokens_dir)):
        if not root.is_dir():
            print(f"pr_feedback: {kind} folder not found, skipped: {root}", file=sys.stderr)
            continue
        for flag in vr.load_flags([root]):
            note_path = notes_dir / vr.slug(flag.project) / f"{vr.slug(flag.route)}.md"
            note = note_path.read_text(encoding="utf-8") if note_path.is_file() else None
            # load_flags only accepts screenshots inside the folder, so this is always a plain relative path.
            relative = flag.screenshot.relative_to(root)
            inside = f"{relative.parent.as_posix()}/" if kind == "changes" else relative.as_posix()
            images = f"{ARTIFACTS[kind]}/{inside}"
            has_baseline = kind == "changes" and (flag.screenshot.parent / "before.png").is_file()
            items.append(Item(kind, flag, note, images, has_baseline))
    return items


class FidelityError(Exception):
    """A design-comparison report is malformed; the producer is at fault."""


class FidelityScreen(NamedTuple):
    """One screen as the comment tells it.

    Attributes:
        title: The screen's display title.
        verdict: The worst verdict across the browsers that measured it: ``match``, ``differs`` or ``error``.
        differences: The differences, folded across browsers and ordered largest first.
        compared: The browser projects that were compared (verdict ``match`` or ``differs``), sorted.
        failed: The browser projects whose comparison of this screen failed, sorted.
        differing: The browser projects whose verdict is ``differs``, sorted; the heading names these.
    """

    title: str
    verdict: str
    differences: list[dp.Difference]
    compared: tuple[str, ...]
    failed: tuple[str, ...]
    differing: tuple[str, ...] = ()
    # The unlisted-block counts (KAN-282), folded over the compared browsers to the largest, page first then
    # design; ``None`` when no compared browser carried a blocks record.
    blocks: tuple[int, int] | None = None
    # The one-sided texts (KAN-284): the shown counts folded as per-side maxima and added; ``None`` when no
    # compared browser carried a record with something to state.
    texts: int | None = None
    # The navigation differences (KAN-279): the largest count among the compared browsers (a click's destination does
    # not depend on the engine); ``None`` when no compared browser carried a record.
    navigation: int | None = None
    # How much of the screen was measured (KAN-332), folded over the compared browsers; ``None`` when none had a
    # blocks record.
    measured: dp.Measured | None = None


class Fidelity(NamedTuple):
    """The design comparison's result as the comment needs it.

    Attributes:
        available: Whether the judge's summary was found; ``False`` means the step
            did not finish or its artifact was lost, which is never "clean".
        screens: The screens that were measured, in the order the browsers listed them.
        compared: Screen checks compared (screens times projects).
        not_compared: Screen checks skipped, for example on phones.
        errors: Screen checks the judge could not read.
        status_counts: The map's counts: ``marked``, ``not_marked``, ``no_counterpart``.
        missing_projects: Browser projects the judge expected and found no measurement for.
        coverage: The lowest and the highest share of a screen the listed regions cover (KAN-332), as the judge
            states them in its summary; ``None`` when it stated none.
    """

    available: bool
    screens: list[FidelityScreen]
    compared: int
    not_compared: int
    errors: int
    status_counts: dict[str, int]
    missing_projects: tuple[str, ...] = ()
    coverage: tuple[float, float] | None = None

    @property
    def has_differences(self) -> bool:
        """Whether any screen differs from its design or could not be compared.

        Returns:
            ``True`` when the comment has something to tell, which is what lets it be created.
        """
        return any(screen.verdict in ("differs", "error") for screen in self.screens)


def _fid_json(path: Path) -> dict[str, Any]:
    """Read one report file as a JSON object.

    Args:
        path: The file.

    Returns:
        The parsed object.

    Raises:
        FidelityError: When the file is unreadable, not JSON or not an object.
    """
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise FidelityError(f"unreadable design-comparison file {path.name}: {exc}") from exc
    if not isinstance(body, dict) or body.get("schema") != 1:
        raise FidelityError(f"{path.name}: not a schema 1 object")
    return body


def _fid_count(value: Any, label: str) -> int:
    """Check a count.

    Args:
        value: The parsed value.
        label: What it is, for the error message.

    Returns:
        The count.

    Raises:
        FidelityError: When it is not an integer from 0 to :data:`FIDELITY_COUNT_LIMIT` (a boolean is not one).
    """
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= FIDELITY_COUNT_LIMIT:
        raise FidelityError(f"{label}: expected an integer from 0 to {FIDELITY_COUNT_LIMIT}")
    return value


def _fid_name(value: Any, label: str) -> str:
    """Check an identifier such as a project, screen or region name.

    Args:
        value: The parsed value.
        label: What it is, for the error message.

    Returns:
        The name.

    Raises:
        FidelityError: When it is not 1 to 64 letters, digits, ``_`` or ``-``.
    """
    if not isinstance(value, str) or not _FIDELITY_NAME.fullmatch(value):
        raise FidelityError(f"{label}: not a plain name")
    return value


def _fid_screen(
    screen: Any, label: str
) -> tuple[str, str, str, list[dp.Finding], dict[str, dp.Blocks] | None, dp.Texts | None, dp.Navigation | None]:
    """Validate one screen result.

    Args:
        screen: The parsed screen result.
        label: Where it is, for the error message.

    Returns:
        ``(screen id, title, verdict, findings, blocks, texts, navigation)``; every text in it passed the
        plain-text checks, the blocks record the plain-language checks.

    Raises:
        FidelityError: When the screen result is malformed or carries text that is not plain.
    """
    if not isinstance(screen, dict):
        raise FidelityError(f"{label}: screen is not an object")
    findings = screen.get("findings")
    if not isinstance(findings, list) or len(findings) > FIDELITY_FINDING_LIMIT:
        raise FidelityError(f"{label}: findings must be a list of at most {FIDELITY_FINDING_LIMIT}")
    try:
        sid = dp.plain_text(screen.get("id"), dp.NAME, f"{label} id")
        title = dp.parse_title(screen.get("title"))
        verdict = dp.one_of(screen.get("verdict"), _FIDELITY_VERDICTS, f"{label} {sid} verdict")
        regions = dp.parse_regions(screen.get("regions"))
        parsed = [dp.parse_finding(finding, regions) for finding in findings]
        blocks = dp.parse_blocks(screen.get("blocks"))
        texts = dp.parse_texts(screen.get("texts"), regions)
        navigation = dp.parse_navigation(screen.get("navigation"))
    except dp.PlainError as exc:
        raise FidelityError(f"{label}: {exc}") from exc
    # "match" with findings would hide them, and "differs" with none would invent a comment.
    if (verdict == "match" and parsed) or (verdict == "differs" and not parsed):
        raise FidelityError(f"{label} {sid}: the verdict and the findings disagree")
    return sid, title, verdict, parsed, blocks, texts, navigation


def _fid_join(
    title: str,
    verdicts: Mapping[str, str],
    findings: Mapping[str, Sequence[dp.Finding]],
    blocks: Mapping[str, dict[str, dp.Blocks] | None] | None = None,
    texts: Mapping[str, dp.Texts | None] | None = None,
    navigation: Mapping[str, dp.Navigation | None] | None = None,
) -> FidelityScreen | None:
    """Put one screen's results from the browsers together.

    Args:
        title: The screen's display title.
        verdicts: Browser project to its verdict for the screen.
        findings: Browser project to its validated findings for the screen.
        blocks: Browser project to its validated blocks record; a browser without one
            (an older producer, or a project that was not compared) says nothing.
        texts: Browser project to its validated texts record; a browser without one says nothing.
        navigation: Browser project to its validated navigation record; a browser without one says nothing.

    Returns:
        The screen, or ``None`` when no browser compared it and none failed (a phone, for example).
    """
    verdict = dp.worst_verdict(list(verdicts.values()))
    if verdict is None:
        return None
    compared = tuple(project for project, word in verdicts.items() if word in ("match", "differs"))
    failed = tuple(project for project, word in verdicts.items() if word == "error")
    differing = tuple(project for project, word in verdicts.items() if word == "differs")
    differences = dp.fold({p: findings[p] for p in compared})
    records = [blocks[p] for p in compared if blocks is not None and blocks.get(p) is not None]
    counts: tuple[int, int] | None = None
    if records:
        # The largest count a compared browser saw, per side: the report lists every browser's own.
        counts = (
            max(len(record["app"].unlisted) for record in records),
            max(len(record["design"].unlisted) for record in records),
        )
    text_records = [texts[p] for p in compared if texts is not None and texts.get(p) is not None]
    shown: int | None = None
    if text_records:
        # Per-side maxima across the compared browsers, then added (the blocks fold's shape, KAN-284).
        shown = max(len(record.app) for record in text_records) + max(len(record.design) for record in text_records)
    nav_records = [navigation[p] for p in compared if navigation is not None and navigation.get(p) is not None]
    clicks = max(dp.nav_count(record) for record in nav_records) if nav_records else None
    # How much was measured: the cautious figure of each fact over the same compared browsers (KAN-332).
    measured = dp.fold_measured(records, text_records)
    return FidelityScreen(title, verdict, differences, compared, failed, differing, counts, shown, clicks, measured)


def load_fidelity(directory: Path) -> Fidelity:
    """Read the design comparison's reports and fold them into the screens the comment tells.

    Args:
        directory: The folder holding ``summary.json`` and one ``<project>.fidelity.json``
            per project.

    Returns:
        The result; ``available`` is ``False`` when the folder or its summary is absent, or when the
        summary says nothing was measured (the spec never ran), which must not read as "no differences".

    Raises:
        FidelityError: When any record is malformed.
    """
    summary_path = directory / "summary.json"
    if not summary_path.is_file():
        return Fidelity(False, [], 0, 0, 0, {})
    summary = _fid_json(summary_path)
    # A summary of a run that measured nothing is a lost result, not a clean one.
    if summary.get("measure_dir_found") is False or summary.get("projects") == []:
        return Fidelity(False, [], 0, 0, 0, {})
    counts = summary.get("status_counts")
    if not isinstance(counts, dict) or set(counts) != set(_FIDELITY_STATUSES):
        raise FidelityError("summary.json: status_counts must hold marked, not_marked and no_counterpart")
    status_counts = {key: _fid_count(counts[key], f"summary.json {key}") for key in _FIDELITY_STATUSES}
    projects = summary.get("projects")
    if not isinstance(projects, list) or len(projects) > FIDELITY_PROJECT_LIMIT:
        raise FidelityError(f"summary.json: projects must be a list of at most {FIDELITY_PROJECT_LIMIT}")

    # A project name becomes a file name, so it is checked before it is used.
    titles: dict[str, str] = {}
    verdicts: dict[str, dict[str, str]] = {}
    findings: dict[str, dict[str, list[dp.Finding]]] = {}
    blocks: dict[str, dict[str, dict[str, dp.Blocks] | None]] = {}
    texts: dict[str, dict[str, dp.Texts | None]] = {}
    navigation: dict[str, dict[str, dp.Navigation | None]] = {}
    for project in sorted(_fid_name(name, "summary.json project") for name in projects):
        report_path = directory / f"{project}.fidelity.json"
        if not report_path.is_file():
            raise FidelityError(f"{report_path.name}: listed in summary.json but not found")
        report = _fid_json(report_path)
        screens = report.get("screens")
        if report.get("project") != project or not isinstance(screens, list) or len(screens) > FIDELITY_SCREEN_LIMIT:
            raise FidelityError(f"{report_path.name}: project name or screens list is wrong")
        for screen in screens:
            sid, title, verdict, found, record, found_texts, found_nav = _fid_screen(screen, report_path.name)
            if project in verdicts.get(sid, {}):
                raise FidelityError(f"{report_path.name}: screen {sid} appears twice")
            titles.setdefault(sid, title)
            verdicts.setdefault(sid, {})[project] = verdict
            findings.setdefault(sid, {})[project] = found
            blocks.setdefault(sid, {})[project] = record
            texts.setdefault(sid, {})[project] = found_texts
            navigation.setdefault(sid, {})[project] = found_nav
    joined = (
        _fid_join(titles[sid], verdicts[sid], findings[sid], blocks[sid], texts[sid], navigation[sid]) for sid in titles
    )
    shown = [screen for screen in joined if screen is not None]
    absent = summary.get("projects_missing", [])
    if not isinstance(absent, list) or len(absent) > FIDELITY_PROJECT_LIMIT:
        raise FidelityError("summary.json: projects_missing must be a short list")
    missing_projects = tuple(_fid_name(name, "summary.json projects_missing") for name in absent)
    compared = _fid_count(summary.get("compared"), "summary.json compared")
    not_compared = _fid_count(summary.get("not_compared"), "summary.json not_compared")
    errors = _fid_count(summary.get("errors"), "summary.json errors")
    coverage = _fid_coverage(summary.get("coverage"))
    # Nothing compared, skipped or in error: the spec produced no screens, so there is no result to call clean.
    result = Fidelity(True, shown, compared, not_compared, errors, status_counts, missing_projects, coverage)
    if compared + not_compared + errors == 0 and not result.has_differences:
        return Fidelity(False, [], 0, 0, 0, {})
    return result


def _fid_coverage(value: Any) -> tuple[float, float] | None:
    """Check the coverage range the judge states in its summary.

    Args:
        value: The parsed ``coverage`` value; absent or ``null`` when the judge had no blocks records.

    Returns:
        ``(lowest, highest)``, or ``None`` when there is no range.

    Raises:
        FidelityError: When it is not an object with exactly ``lowest`` and ``highest``, each a real number from
            0 to 100, the first not above the second (the range is printed in the comment).
    """
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"lowest", "highest"}:
        raise FidelityError("summary.json coverage: expected null or an object with lowest and highest")
    numbers = []
    for key in ("lowest", "highest"):
        number = value[key]
        # A boolean is an int in Python and would print as "1%", so it is refused by name.
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise FidelityError(f"summary.json coverage {key}: expected a number")
        # Compared as written: NaN, infinity and a 400-digit integer all fail this without being turned into a float.
        if not 0 <= number <= 100:
            raise FidelityError(f"summary.json coverage {key}: expected a number from 0 to 100")
        numbers.append(float(number))
    if numbers[0] > numbers[1]:
        raise FidelityError("summary.json coverage: lowest is above highest")
    return numbers[0], numbers[1]


def _clean(text: str, limit: int | None = None) -> str:
    """Defuse a string taken from a record so it is safe inside a Markdown table cell.

    Args:
        text: The raw text.
        limit: The longest result to keep, if any.

    Returns:
        One line with images, links, HTML and mentions removed, and ``|`` escaped.
    """
    cleaned = vr.neutralise(" ".join(text.split())).replace("|", "\\|").replace("`", "'")
    return cleaned[:limit] if limit is not None else cleaned


def _label(item: Item) -> str:
    """Name the kind of a flagged page for the table.

    Args:
        item: The flagged page.

    Returns:
        The label.
    """
    if item.kind == "tokens":
        return "Token violation"
    return "Screenshot changed" if item.has_baseline else "New checkpoint (no baseline)"


def _review_cell(item: Item) -> str:
    """Say what happened to the page's review, in one table cell.

    Args:
        item: The flagged page.

    Returns:
        ``Reviewed`` (with ``(unchanged since the last push)`` when the reply is an
        earlier run's), ``Not reviewed: <reason>`` or a statement that no note
        exists, followed by ``; denied N tool call(s): ...`` when the CLI refused any.
    """
    if _is_reviewed(item.note):
        outcome = f"Reviewed ({vr.REUSED_PHRASE})" if _is_reused(item.note) else "Reviewed"
    else:
        reason = _not_reviewed_reason(item.note)
        outcome = "no note was produced" if reason is None else f"Not reviewed: {_clean(reason, REASON_LIMIT)}"
    marker = _denials_marker(item.note)
    return outcome if marker is None else f"{outcome}; {marker}"


def _header_lines(note: str | None) -> list[str]:
    """Read the lines of a note's header, and nothing else.

    Only the header is trusted: the lines before the first line that is exactly
    ``---``. Everything after it is the model's text, which must never be able
    to make a page look steered or reused, and a note with no such line has no
    safe place to look. Whole lines are compared, so dashes inside a route do not
    end the header early.

    Args:
        note: The note text, or ``None`` when there is no note file.

    Returns:
        The header lines; empty when there is no note or no separator line.
    """
    if note is None:
        return []
    lines = note.splitlines()
    return lines[: lines.index("---")] if "---" in lines else []


def _denials_marker(note: str | None) -> str | None:
    """Read the reviewer's refusal line from a note's header.

    Args:
        note: The note text, or ``None`` when there is no note file.

    Returns:
        The defused, length-limited line text after the prefix, or ``None`` when
        the header has no such line.
    """
    found: str | None = None
    for line in _header_lines(note):
        if found is None and line.startswith(vr.DENIALS_PREFIX):
            found = _clean(line[len(vr.DENIALS_PREFIX) :], DENIALS_LIMIT) or None
    return found


def _is_reused(note: str | None) -> bool:
    """Tell whether the reviewer marked a note's reply as an earlier run's.

    Args:
        note: The note text, or ``None`` when there is no note file.

    Returns:
        Whether a line of the header is exactly the reviewer's reused line.
    """
    return vr.REUSED_LINE in _header_lines(note)


def _is_reviewed(note: str | None) -> bool:
    """Tell a reviewed note from any other by a whole line, never by a substring.

    Args:
        note: The note text, or ``None`` when there is no note file.

    Returns:
        Whether a line of the note is exactly the model-output heading.
    """
    return note is not None and any(line == vr.MODEL_OUTPUT_HEADING for line in note.splitlines())


def _not_reviewed_reason(note: str | None) -> str | None:
    """Read the reason from a note that says the page was not reviewed.

    Args:
        note: The note text, or ``None`` when there is no note file.

    Returns:
        The reason text, or ``None`` when the note is absent, reviewed, or has no such line.
    """
    if note is None or _is_reviewed(note):
        return None
    for line in note.splitlines():
        if line.startswith(vr.NOT_REVIEWED_PREFIX):
            return line[len(vr.NOT_REVIEWED_PREFIX) :]
    return None


def _deferred(item: Item) -> bool:
    """Tell a screenshot change left out only because its project was not selected for review.

    A token finding is never folded: it is a computed-style measurement made by
    that engine, so it is not the same fact in every browser.

    Args:
        item: The flagged page.

    Returns:
        Whether the page is a screenshot change whose note gives the project filter as its reason.
    """
    return item.kind == "changes" and _not_reviewed_reason(item.note) == vr.DEFERRED_PROJECT_REASON


def _plural(count: int, singular: str) -> str:
    """Write a count with its noun.

    Args:
        count: The number.
        singular: The noun in the singular.

    Returns:
        For example ``1 screenshot change`` or ``3 screenshot changes``.
    """
    return f"{count} {singular}{'' if count == 1 else 's'}"


def _row(item: Item) -> str:
    """Render one flagged page as a table row.

    Args:
        item: The flagged page.

    Returns:
        The Markdown row.
    """
    flag = item.flag
    reasons = _clean("; ".join(flag.reasons), REASON_LIMIT)
    return (
        f"| {_label(item)} | {_clean(flag.project, PROJECT_LIMIT)} | `{_clean(flag.route, ROUTE_LIMIT)}` | {reasons} "
        f"| {_review_cell(item)} | `{_clean(item.images, ROUTE_LIMIT)}` |"
    )


def _details(item: Item) -> str | None:
    """Render a reviewed page's note as a collapsible block, text as written.

    Args:
        item: The flagged page.

    Returns:
        The block, or ``None`` when the page has no reviewed note.
    """
    if item.note is None or not _is_reviewed(item.note):
        return None
    summary = f"{_clean(item.flag.route)} — {_clean(item.flag.project)}: reviewer's note"
    return f"<details>\n<summary>{summary}</summary>\n\n{item.note.strip()}\n\n</details>"


def _fid_names(projects: Sequence[str]) -> str:
    """Name browsers the way a person says it.

    Args:
        projects: Browser project names (validated plain names).

    Returns:
        For example ``Chromium and Firefox``.
    """
    return dp.join_words([dp.browser_name(project) for project in projects])


def _fid_screen_lines(screen: FidelityScreen) -> list[str]:
    """Write one screen's part of the section.

    Args:
        screen: The screen.

    Returns:
        A bullet naming the screen and its verdict, then up to :data:`FIDELITY_LINES` plain lines,
        each with the browsers that show it, then "and N more in the report" when some were cut,
        then one line naming the blocks no listed region covers (KAN-282) when there are any.
    """
    # Every text here passed the plain-text checks when it was read, so it needs no further cleaning.
    title = f"**{screen.title}**"
    if screen.verdict == "match":
        # "Matches the design" claimed more than the listed regions measured (KAN-332).
        lines = [f"- {title}: no differences in the measured regions in {_fid_names(screen.compared)}."]
    elif screen.verdict == "error":
        lines = [f"- {title}: could not be compared in {_fid_names(screen.failed)}."]
    else:
        count = _plural(len(screen.differences), "difference")
        lines = [f"- {title}: {count} in {_fid_names(screen.differing)}."]
    for difference in screen.differences[:FIDELITY_LINES]:
        lines.append(f"  - {difference.text} ({_fid_names(difference.projects)})")
    if len(screen.differences) > FIDELITY_LINES:
        lines.append(f"  - and {len(screen.differences) - FIDELITY_LINES} more in the report")
    if screen.measured is not None:
        # The blocks and texts have their own lines below, so this one keeps to the coverage and the height.
        sentence = dp.measured_sentence(screen.measured, with_counts=False).rstrip(".")
        lines.append(f"  - {sentence} (see the report)")
    if screen.blocks:
        sentence = dp.blocks_sentence(*screen.blocks)
        if sentence:
            lines.append(f"  - {sentence}")
    if screen.texts:
        lines.append(f"  - {dp.texts_sentence(screen.texts)}")
    if screen.navigation:
        lines.append(f"  - {dp.nav_sentence_line(screen.navigation)}")
    return lines


def accepted_report_url(url: str, repo: str) -> str:
    """Accept the report link only when it is one of this repository's artifact URLs.

    Args:
        url: The ``--report-url`` value (CI's ``artifact-url`` output).
        repo: The ``owner/name`` the comment is for.

    Returns:
        The URL when the whole of it is ``https://github.com/<repo>/actions/runs/<digits>/artifacts/<digits>``
        with ASCII digits; otherwise an empty string, so a steered value cannot put a link into the comment.
    """
    pattern = rf"https://github\.com/{re.escape(repo)}/actions/runs/[0-9]+/artifacts/[0-9]+"
    return url if re.fullmatch(pattern, url, re.ASCII) else ""


def _fid_link(report_url: str, run_url: str) -> str:
    """Write the one sentence that says where the report is.

    Args:
        report_url: The accepted artifact URL, or an empty string.
        run_url: The URL of the workflow run, used when there is no accepted artifact URL.

    Returns:
        The sentence.
    """
    kept = f"(kept for {RETENTION_DAYS} days)"
    how = f"download it, unzip it and open `{FIDELITY_REPORT_FILE}` in a browser"
    if report_url:
        where = f"[design comparison report]({report_url})"
    else:
        where = f"`{FIDELITY_ARTIFACT}` artifact of the [run]({run_url})"
    return f"Pictures of both versions, red outlines and a slider are in the {where} {kept}: {how}."


def _coverage_range(coverage: tuple[float, float]) -> str:
    """Write the judge's coverage range for the comment.

    Args:
        coverage: The lowest and the highest share of a screen the listed regions cover, from 0 to 100.

    Returns:
        For example ``3.4% to 71.2%``.
    """
    return f"{coverage[0]:g}% to {coverage[1]:g}%"


def _fidelity_lines(fidelity: Fidelity | None, report_url: str = "", run_url: str = "") -> list[str]:
    """Render the design-fidelity part of the comment.

    Args:
        fidelity: The loaded result, or ``None`` when the option was not used.
        report_url: The accepted link to the report artifact, or an empty string.
        run_url: The workflow run's URL, linked when there is no accepted ``report_url``.

    Returns:
        Lines to put before the run link: the advisory section when there are
        differences, one sentence when there are none, nothing when the result is
        unavailable or was not asked for. Never longer than :data:`FIDELITY_LIMIT`.
    """
    if fidelity is None or not fidelity.available:
        return []
    if not fidelity.has_differences:
        checks = _plural(fidelity.compared, "compared screen check")
        # Say what "no differences" covers: the listed regions only, and how much of a screen that is (KAN-332).
        reach = f"; the regions cover {_coverage_range(fidelity.coverage)} of each screen" if fidelity.coverage else ""
        return ["", f"Design fidelity (advisory): no differences in the measured regions of {checks}{reach}."]
    counts = fidelity.status_counts
    footer = [
        "",
        _fid_link(report_url, run_url),
        "",
        f"{_plural(fidelity.compared, 'screen check')} compared, {fidelity.not_compared} not compared"
        + (f", {fidelity.errors} could not be judged" if fidelity.errors else "")
        + f". The screen map has {counts['marked']} marked, {counts['not_marked']} not marked, "
        f"{counts['no_counterpart']} with no real page yet."
        + (f" The regions cover {_coverage_range(fidelity.coverage)} of each screen." if fidelity.coverage else ""),
        "",
        "_This part blocks nothing. The design predates much of the console, so some differences are expected; "
        "the owner marks which screens are compared._",
    ]
    head = [
        "",
        "### Design fidelity (advisory)",
        "",
        "The real page differs from the Claude Design export in these places "
        "(layout boxes, region colours, how many items a row or list holds, "
        "headings and labels that exist on only one side, and where clicks lead).",
        "",
    ]
    # Screens with something to say come first, so the cap drops matching screens before differing ones.
    ordered = sorted(fidelity.screens, key=lambda screen: screen.verdict == "match")
    blocks = [_fid_screen_lines(screen) for screen in ordered]
    omitted = 0

    def render() -> list[str]:
        """Join the parts, with the line for the screens that were left out."""
        extra = [f"- and {_plural(omitted, 'more screen')} in the report"] if omitted else []
        return [*head, *(line for block in blocks for line in block), *extra, *footer]

    # Leave room for the run link that follows the section.
    while blocks and len("\n".join(render())) > FIDELITY_LIMIT - 200:
        blocks.pop()
        omitted += 1
    return render()


def _incomplete_lines(missing: Sequence[str]) -> list[str]:
    """Say which producers' results were not available.

    Args:
        missing: Names of the producers whose results were lost.

    Returns:
        The note, or nothing when none is missing.
    """
    if not missing:
        return []
    return [
        "",
        f"> Incomplete: the {' and '.join(missing)} of this run were not available (artifact missing), "
        "so this comment may not list every flagged page.",
    ]


def build_body(
    items: list[Item],
    *,
    sha: str,
    run_url: str,
    images_url: str,
    review_result: str,
    missing: Sequence[str] = (),
    fidelity: Fidelity | None = None,
    run_failed: bool = False,
    report_url: str = "",
) -> str:
    """Build the comment text.

    Args:
        items: The flagged pages; empty for a clean run.
        sha: The commit the run was for; shown shortened.
        run_url: The URL of the workflow run.
        images_url: The URL of the artifact holding the screenshot-change
            images; empty when there is none (the run URL is used instead).
        review_result: The reviewer job's result (``success``, ``failure``,
            ``skipped``...); anything but success or skipped is stated.
        missing: Producers whose flags were not available; the comment then
            says it may be incomplete instead of passing for the whole picture.
        fidelity: The design comparison's result (KAN-227); ``None`` leaves the
            comment exactly as it was without the option.
        run_failed: Whether the e2e job failed; with only design differences to show, the
            comment then says so, because the red job may be the comparison's own spec.
        report_url: The link to the design comparison report artifact, already accepted by
            :func:`accepted_report_url`; empty means "name the artifact and link the run".

    Returns:
        The Markdown body, at most :data:`COMMENT_LIMIT` characters.
    """
    short = sha[:7]
    head = [MARKER, "## Design check feedback", ""]
    fid_lines = _fidelity_lines(fidelity, report_url, run_url)
    if not items:
        # With only design differences the opening says nothing else was found, and no empty table is printed.
        if fidelity is not None and fidelity.has_differences:
            head.append(
                f"The e2e run for commit `{short}` found no screenshot changes or design-token violations. "
                "A person decides: nothing here approves or blocks."
            )
            if run_failed:
                head += ["", "> The e2e job did not pass in this run; see the run for the cause."]
            return "\n".join([*head, *_incomplete_lines(missing), *fid_lines, "", f"[Run]({run_url})"])
        head.append(
            f"No screenshot changes or design-token violations in the latest run (commit `{short}`). "
            "Notes posted here earlier are out of date."
        )
        return "\n".join([*head, *fid_lines, "", f"[Run]({run_url})"])

    changes = sum(item.kind == "changes" for item in items)
    tokens = len(items) - changes
    found = " and ".join(
        part
        for part in (
            _plural(changes, "screenshot change") if changes else "",
            _plural(tokens, "design-token violation") if tokens else "",
        )
        if part
    )
    head.append(f"The e2e run for commit `{short}` found {found}. A person decides: nothing here approves or blocks.")
    kept = f"(kept for {RETENTION_DAYS} days)"
    if changes:
        link = f"[pr-feedback-flags artifact]({images_url or run_url})"
        head += ["", f"Before, after and difference images are in the run's {link} {kept}."]
    if tokens:
        head += ["", f"Token-check screenshots are in the run's `design-token-reports` artifact {kept}."]
    head += _incomplete_lines(missing)
    if review_result not in ("success", "skipped", ""):
        head += ["", f"> The advisory reviewer did not complete (`{review_result}`), so notes may be missing."]
    head += [
        "",
        "| Kind | Project | Page | Flagged because | Review | Images |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    tail = [*fid_lines, "", f"[Run]({run_url})"]

    # A change that shows in every browser would be five rows; pages left out only by the project filter fold into one.
    listed = [item for item in items if not _deferred(item)]
    folded = len(items) - len(listed)
    rows = [_row(item) for item in listed[:TABLE_LIMIT]]
    omitted = len(listed) - len(rows)

    def table() -> list[str]:
        """Render the table rows with their summary rows."""
        extra: list[str] = []
        if omitted:
            extra.append(f"| | | and {omitted} more flagged pages are not listed | | | |")
        if folded:
            extra.append(
                f"| | | {folded} more flagged pages in other browser projects were not reviewed (project not selected) "
                "| | | |"
            )
        return [*rows, *extra]

    # A hundred long rows can pass GitHub's limit on their own: drop rows from the end until the table fits.
    while rows and len("\n".join([*head, *table(), *tail])) > COMMENT_LIMIT - 200:
        rows.pop()
        omitted += 1

    # Notes are what gets cut next when the comment would be too long; the table keeps every listed page.
    used = len("\n".join([*head, *table(), *tail]))
    blocks: list[str] = []
    left_out = 0
    for item in items:
        block = _details(item)
        if block is None:
            continue
        if used + len(block) + 2 > COMMENT_LIMIT - 200:
            left_out += 1
            continue
        blocks.append(block)
        used += len(block) + 2
    middle: list[str] = []
    if blocks:
        middle = ["", *("\n\n".join(blocks).split("\n"))]
    if left_out:
        middle += [
            "",
            f"_{_plural(left_out, 'note')} left out to fit GitHub's comment size limit; see the run's artifacts._",
        ]
    return "\n".join([*head, *table(), *middle, *tail])


def make_api(token: str, api_url: str = DEFAULT_API_URL) -> Api:
    """Build a minimal GitHub REST client.

    Args:
        token: The token to authenticate with.
        api_url: The API base URL.

    Returns:
        A callable ``(method, path, payload) -> (status, decoded body)``.
    """

    def call(method: str, path: str, payload: Any = None) -> tuple[int, Any]:
        """Send one REST request.

        Args:
            method: The HTTP method.
            path: The path starting with ``/``.
            payload: The JSON body, if any.

        Returns:
            ``(status, decoded body)``; the body is ``{}`` when it is not JSON.
        """
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(api_url + path, data=data, method=method)
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https API host
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        try:
            return status, json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return status, {}

    return call


def _find_comment(api: Api, repo: str, pr: int) -> dict[str, Any] | None:
    """Find the bot's feedback comment on a pull request.

    Args:
        api: The GitHub client.
        repo: ``owner/name``.
        pr: The pull request number.

    Returns:
        The comment, or ``None`` when there is none.

    Raises:
        PostError: When the listing is refused.
    """
    # Ten pages of 100 is far more than a pull request's comments; a missing comment after that is not worth a hang.
    for page in range(1, 11):
        status, body = api("GET", f"/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}", None)
        if status != 200 or not isinstance(body, list):
            raise PostError(f"listing comments failed with HTTP {status}: {body}")
        for comment in body:
            # Only the bot's own comment is ever edited: a person can copy the marker, but not the author.
            author = comment.get("user") or {}
            if author.get("login") == BOT_LOGIN and str(comment.get("body", "")).startswith(MARKER):
                return comment
        if len(body) < 100:
            break
    return None


def current_head_sha(api: Api, repo: str, pr: int) -> str:
    """Ask GitHub which commit a pull request's head is at now.

    Args:
        api: The GitHub client.
        repo: ``owner/name``.
        pr: The pull request number.

    Returns:
        The head commit's SHA.

    Raises:
        PostError: When the lookup is refused or the answer has no head SHA.
    """
    status, body = api("GET", f"/repos/{repo}/pulls/{pr}", None)
    head = body.get("head") if isinstance(body, dict) else None
    if status != 200 or not isinstance(head, dict) or not isinstance(head.get("sha"), str):
        raise PostError(f"looking up pull request {pr} failed with HTTP {status}: {body}")
    return head["sha"]


def post_comment(api: Api, repo: str, pr: int, body: str, *, create: bool = True) -> str:
    """Create or update the one feedback comment.

    Args:
        api: The GitHub client.
        repo: ``owner/name``.
        pr: The pull request number.
        body: The comment text, starting with :data:`MARKER`.
        create: Whether to create the comment when none exists; ``False`` only
            updates an existing one (used to mark a comment resolved).

    Returns:
        ``created``, ``updated``, ``unchanged`` or ``none``.

    Raises:
        PostError: When GitHub refuses a request.
    """
    existing = _find_comment(api, repo, pr)
    if existing is None:
        if not create:
            return "none"
        status, answer = api("POST", f"/repos/{repo}/issues/{pr}/comments", {"body": body})
        if status != 201:
            raise PostError(f"creating the comment failed with HTTP {status}: {answer}")
        return "created"

    # An identical body is left alone, so the comment does not show a new "edited" mark on every push.
    if existing.get("body") == body:
        return "unchanged"
    status, answer = api("PATCH", f"/repos/{repo}/issues/comments/{existing['id']}", {"body": body})
    if status != 200:
        raise PostError(f"updating the comment failed with HTTP {status}: {answer}")
    return "updated"


def main(
    argv: list[str] | None = None,
    *,
    api: Api | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Run the comment poster from the command line.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.
        api: A GitHub client; tests inject a fake. Built from ``GH_TOKEN`` otherwise.
        environ: The environment to read ``GH_TOKEN`` and ``GITHUB_API_URL`` from;
            defaults to the process environment.

    Returns:
        0 when done, 2 when the run could not complete.
    """
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Post the design-check feedback comment on a pull request.")
    parser.add_argument("--changes-dir", required=True, type=Path, help="the screenshot-change producer's folder")
    parser.add_argument("--tokens-dir", required=True, type=Path, help="the token check's folder")
    parser.add_argument("--notes-dir", required=True, type=Path, help="the reviewer's output folder")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--pr", required=True, type=int, help="the pull request number")
    parser.add_argument("--sha", required=True, help="the commit the run was for")
    parser.add_argument("--run-url", required=True, help="the URL of the workflow run")
    parser.add_argument("--images-url", default="", help="the URL of the screenshot-change artifact")
    parser.add_argument("--e2e-result", required=True, choices=("success", "failure"), help="the e2e job's result")
    parser.add_argument("--review-result", default="", help="the reviewer job's result")
    parser.add_argument("--fidelity-dir", type=Path, help="the design comparison's report folder (KAN-227)")
    parser.add_argument("--report-url", default="", help="the URL of the design comparison report artifact (KAN-278)")
    parser.add_argument("--dry-run", action="store_true", help="print the comment instead of posting it")
    args = parser.parse_args(argv)

    try:
        items = load_items(args.changes_dir, args.tokens_dir, args.notes_dir)
    except vr.FlagFileError as exc:
        print(f"pr_feedback: {exc}", file=sys.stderr)
        return 2

    # The design comparison is optional. A malformed report is a producer fault: it is reported as an
    # unavailable result (so the other feedback is still posted) and the run ends with exit 2 afterwards.
    fidelity: Fidelity | None = None
    fault = False
    if args.fidelity_dir is not None:
        try:
            fidelity = load_fidelity(args.fidelity_dir)
        except FidelityError as exc:
            print(f"pr_feedback: {exc}", file=sys.stderr)
            fidelity, fault = Fidelity(False, [], 0, 0, 0, {}), True
    ok = 2 if fault else 0
    has_differences = fidelity is not None and fidelity.has_differences

    # A failed run with no flags failed for another reason: say nothing, and do not call an old comment resolved.
    if not items and not has_differences and args.e2e_result != "success":
        print("pr_feedback: nothing flagged and the run failed for another reason; no comment", file=sys.stderr)
        return ok

    # No flags because a folder is absent is "unknown", never "clean": leave the comment as it is.
    missing = missing_producers(args.changes_dir, args.tokens_dir)
    if fidelity is not None and not fidelity.available:
        missing.append("design-fidelity results")
    elif fidelity is not None and fidelity.missing_projects:
        missing.append(f"design-fidelity results for {', '.join(fidelity.missing_projects)}")
    if not items and not has_differences and missing:
        print(
            f"pr_feedback: {' and '.join(missing)} missing, so a clean run cannot be told from a lost artifact; "
            "the comment is left alone",
            file=sys.stderr,
        )
        return ok
    body = build_body(
        items,
        sha=args.sha,
        run_url=args.run_url,
        images_url=args.images_url,
        review_result=args.review_result,
        missing=missing,
        fidelity=fidelity,
        run_failed=args.e2e_result == "failure",
        report_url=accepted_report_url(args.report_url, args.repo),
    )
    if args.dry_run:
        # The comment holds non-ASCII text (the delta sign), which a legacy console encoding cannot print.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(body)
        return ok

    token = environ.get("GH_TOKEN", "")
    if api is None:
        if not token:
            print("pr_feedback: GH_TOKEN is required to post the comment", file=sys.stderr)
            return 2
        api = make_api(token, environ.get("GITHUB_API_URL", DEFAULT_API_URL))
    try:
        # A re-run of an older run joins the same queue and must not overwrite the comment of a newer push.
        if current_head_sha(api, args.repo, args.pr) != args.sha:
            print(
                "pr_feedback: this run is for a commit that is no longer the head of the pull request "
                "(superseded); no comment",
                file=sys.stderr,
            )
            return ok
        create = bool(items) or (has_differences and FIDELITY_CREATES_COMMENT)
        outcome = post_comment(api, args.repo, args.pr, body, create=create)
    except PostError as exc:
        print(f"pr_feedback: {exc}", file=sys.stderr)
        return 2
    print(f"pr_feedback: comment {outcome}", file=sys.stderr)
    return ok


if __name__ == "__main__":
    sys.exit(main())
