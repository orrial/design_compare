"""L1 unit suite: the "Design fidelity" section of the pull-request comment (KAN-227 A15, KAN-278 A15c).

``e2e/scripts/design_compare.py`` writes one ``<project>.fidelity.json`` per browser
project and a ``summary.json``. ``e2e/scripts/pr_feedback.py --fidelity-dir`` turns
them into a short, plain-language, advisory section of the one feedback comment. The
reports are produced by code in the pull request and the comment job holds a write
token, so what is pinned here is mostly the trust boundary: a malformed or hostile
record (including a screen title, a region label or the report link) stops the run or
is refused, and the comment text is rebuilt from validated fields and never copied
from a ``text`` field. Also pinned: the same finding in three browsers is one line, up
to four lines per screen, the section's size cap, and the rules for when the comment is
created, updated or left alone. The GitHub API is a fake, so nothing here touches the
network.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "e2e" / "scripts"


def _load(name: str) -> ModuleType:
    """Load one e2e script as a module by file path.

    Args:
        name: The script's file name without ``.py``.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(f"{name}_fid_l1", _SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# pr_feedback.py imports its sibling script, which a script finds on sys.path[0]; the path change is undone at once.
sys.path.insert(0, str(_SCRIPTS))
try:
    pf = _load("pr_feedback")
    vr = importlib.import_module("vision_review")
finally:
    sys.path.remove(str(_SCRIPTS))

RUN_URL = "https://github.com/acme/repo/actions/runs/42"
BOT = "github-actions[bot]"
PROJECTS = ["chromium-desktop", "firefox-desktop", "webkit-desktop"]
LABELS = {
    "topbar": "Top bar",
    "nav_active": "Active menu item",
    "meter_first": "First meter",
    "card": "Usage card",
    "logo": "Logo",
    "top_cards": "Top row",
}
CHECKED = ["left edge", "top edge", "width", "height", "colour"]


def _label(region: str) -> str:
    """Give a region its display label, as the screen map does.

    Args:
        region: The region id.

    Returns:
        The label; an id without one gets its id with a capital.
    """
    return LABELS.get(region, region.capitalize())


# --- builders ------------------------------------------------------------------


def _layout(region: str = "topbar", axis: str = "h", design: float = 64, app: float = 54) -> dict[str, Any]:
    """Build a layout finding as the judge writes it.

    Args:
        region: The region name.
        axis: ``x``, ``y``, ``w`` or ``h``.
        design: The design's value.
        app: The page's value.

    Returns:
        The finding.
    """
    return {
        "kind": "layout",
        "region": region,
        "label": _label(region),
        "axis": axis,
        "design": design,
        "app": app,
        "delta": app - design,
        "tolerance": 8,
        "text": "judge wording that the comment must not copy",
    }


def _colour(region: str = "nav_active", prop: str = "bg") -> dict[str, Any]:
    """Build a colour finding as the judge writes it.

    Args:
        region: The region name.
        prop: ``bg`` or ``border``.

    Returns:
        The finding.
    """
    return {
        "kind": "colour",
        "region": region,
        "label": _label(region),
        "property": prop,
        "design": "rgb(30, 34, 38)",
        "app": "rgb(21, 24, 27)",
        "delta_e": 3.17,
        "tolerance": 3.0,
        "text": "judge wording that the comment must not copy",
    }


def _one_sided(region: str = "meter_first", side: str = "design") -> dict[str, Any]:
    """Build a colour-on-one-side finding.

    Args:
        region: The region name.
        side: The side that lacks the colour.

    Returns:
        The finding.
    """
    return {
        "kind": "colour_missing",
        "region": region,
        "label": _label(region),
        "property": "border",
        "side": side,
        "design": None if side == "design" else "rgb(1, 2, 3)",
        "app": None if side == "app" else "rgb(1, 2, 3)",
        "text": "x",
    }


def _absent(region: str = "logo", side: str = "app") -> dict[str, Any]:
    """Build a region-not-found finding.

    Args:
        region: The region name.
        side: ``design``, ``app`` or ``both``.

    Returns:
        The finding.
    """
    return {"kind": "missing", "region": region, "label": _label(region), "side": side, "text": "x"}


def _screen(sid: str = "overview", findings: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    """Build one screen result.

    Args:
        sid: The screen id.
        findings: Its findings; the verdict follows.
        **extra: Further keys, such as ``verdict`` or ``reason``.

    Returns:
        The screen result.
    """
    found = findings or []
    names = list(dict.fromkeys(["topbar", *(f["region"] for f in found)]))
    regions = [{"name": name, "label": _label(name), "checked": CHECKED} for name in names]
    return {
        "id": sid,
        "title": sid.replace("_", " ").capitalize(),
        "verdict": "differs" if found else "match",
        "findings": found,
        "regions": regions,
        **extra,
    }


def _write(
    folder: Path,
    screens_by_project: dict[str, list[dict[str, Any]]] | None = None,
    **summary_over: Any,
) -> Path:
    """Write a summary and one report per project into a folder.

    Args:
        folder: The fidelity folder; created.
        screens_by_project: Project name to its screen results; the three desktop
            projects with a clean ``overview`` when omitted.
        **summary_over: Summary keys to replace.

    Returns:
        The folder.
    """
    folder.mkdir(parents=True, exist_ok=True)
    screens_by_project = screens_by_project or {name: [_screen()] for name in PROJECTS}
    summary: dict[str, Any] = {
        "schema": 1,
        "measure_dir_found": True,
        "projects": sorted(screens_by_project),
        "status_counts": {"marked": 2, "not_marked": 10, "no_counterpart": 4},
        "compared": 6,
        "not_compared": 4,
        "errors": 0,
        "findings": 0,
        **summary_over,
    }
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    for name, screens in screens_by_project.items():
        report = {"schema": 1, "project": name, "screens": screens}
        (folder / f"{name}.fidelity.json").write_text(json.dumps(report), encoding="utf-8")
    return folder


def _body(fidelity: Any, items: list[Any] | None = None, **over: Any) -> str:
    """Build a comment body with a fidelity result.

    Args:
        fidelity: The loaded fidelity result.
        items: The flagged pages.
        **over: ``build_body`` keyword arguments to replace.

    Returns:
        The body.
    """
    args: dict[str, Any] = {"sha": "abcdef1234567890", "run_url": RUN_URL, "images_url": "", "review_result": ""}
    args.update(over)
    return pf.build_body(items or [], fidelity=fidelity, **args)


def _flag_items(tmp_path: Path) -> list[Any]:
    """Load one screenshot-change flag as the poster would.

    Args:
        tmp_path: The scratch root.

    Returns:
        The items.
    """
    folder = "chromium-desktop-screenshots/checkpoint_console_usage"
    for name in ("after.png", "before.png", "diff.png"):
        shot = tmp_path / "changes" / folder / name
        shot.parent.mkdir(parents=True, exist_ok=True)
        shot.write_bytes(b"\x89PNG\r\n\x1a\nx")
    flag = {
        "route": "checkpoint:console/usage#usage",
        "project": "chromium-desktop",
        "screenshot": f"{folder}/after.png",
        "reasons": ["screenshot checkpoint usage.png differs from its committed baseline"],
    }
    body = {"schema": 1, "flags": [flag]}
    (tmp_path / "changes" / "chromium-desktop.flags.json").write_text(json.dumps(body), encoding="utf-8")
    return pf.load_items(tmp_path / "changes", tmp_path / "tokens", tmp_path / "notes")


# --- the loader -----------------------------------------------------------------


def test_a_missing_folder_is_unavailable_not_clean(tmp_path: Path) -> None:
    """A lost artifact must never read as "no differences"."""
    result = pf.load_fidelity(tmp_path / "nope")
    assert (result.available, result.screens) == (False, [])


def test_a_folder_without_a_summary_is_unavailable(tmp_path: Path) -> None:
    """The judge always writes the summary last, so its absence means the step did not finish."""
    (tmp_path / "report").mkdir()
    assert pf.load_fidelity(tmp_path / "report").available is False


def test_a_clean_result_is_available_with_no_differences(tmp_path: Path) -> None:
    """Three clean projects: available, nothing differs, and the summary's counts are carried."""
    result = pf.load_fidelity(_write(tmp_path / "report"))
    assert (result.available, result.has_differences) == (True, False)
    assert [(s.title, s.verdict, s.compared) for s in result.screens] == [("Overview", "match", tuple(PROJECTS))]
    assert (result.compared, result.not_compared, result.errors) == (6, 4, 0)
    assert result.status_counts == {"marked": 2, "not_marked": 10, "no_counterpart": 4}


def test_a_summary_of_a_run_that_measured_nothing_is_unavailable_not_clean(tmp_path: Path) -> None:
    """The spec never ran (a skipped file, a renamed folder): the judge says so, and so must the comment."""
    folder = _write(tmp_path / "a", {"chromium-desktop": [_screen()]}, measure_dir_found=False)
    assert pf.load_fidelity(folder).available is False
    folder = _write(tmp_path / "b", {"chromium-desktop": [_screen()]}, projects=[])
    assert pf.load_fidelity(folder).available is False


def test_expected_projects_with_no_measurement_are_carried(tmp_path: Path) -> None:
    """A browser that left no file is named, so a partial result is not read as the whole picture."""
    folder = _write(tmp_path / "report", projects_missing=["iphone", "pixel"])
    assert pf.load_fidelity(folder).missing_projects == ("iphone", "pixel")
    assert pf.load_fidelity(_write(tmp_path / "other")).missing_projects == ()


@pytest.mark.parametrize("bad", ["iphone", ["../x"], ["a"] * 21, [1]])
def test_a_malformed_projects_missing_stops_the_run(tmp_path: Path, bad: Any) -> None:
    """The list is written into the comment, so it is held to the same rules as every other name."""
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", projects_missing=bad))


def test_a_summary_with_no_screens_at_all_is_unavailable(tmp_path: Path) -> None:
    """Nothing compared, skipped or in error means the spec produced nothing: not a clean result."""
    folder = _write(tmp_path / "report", compared=0, not_compared=0, errors=0)
    assert pf.load_fidelity(folder).available is False


def _differences(tmp_path: Path, screens: dict[str, list[dict[str, Any]]]) -> list[Any]:
    """Load a run and return the differences of its first screen.

    Args:
        tmp_path: The scratch root.
        screens: Project name to its screen results.

    Returns:
        The first screen's differences.
    """
    return pf.load_fidelity(_write(tmp_path / "report", screens)).screens[0].differences


def test_a_repeated_finding_does_not_repeat_the_browser(tmp_path: Path) -> None:
    """The same finding twice in one report is still one difference seen in one browser."""
    found = _differences(tmp_path, {"chromium-desktop": [_screen("overview", [_layout(), _layout()])]})
    assert [d.projects for d in found] == [("chromium-desktop",)]


def test_the_same_finding_in_three_browsers_is_one_difference(tmp_path: Path) -> None:
    """Layout is deterministic across engines, so one difference must not become three."""
    found = _differences(tmp_path, {name: [_screen("overview", [_layout()])] for name in PROJECTS})
    assert [(d.text, d.projects) for d in found] == [("Top bar is 10 px shorter than in the design", tuple(PROJECTS))]


def test_a_hundredth_of_a_pixel_between_browsers_does_not_split_a_difference(tmp_path: Path) -> None:
    """Browsers measure 159.84 and 159.85; the comment reports whole pixels, so it is one difference."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout("card", "w", 331.66, 491.5)])],
        "firefox-desktop": [_screen("overview", [_layout("card", "w", 331.65, 491.5)])],
    }
    found = _differences(tmp_path, screens)
    assert [(d.text, d.projects) for d in found] == [
        ("Usage card is 160 px wider than in the design", ("chromium-desktop", "firefox-desktop"))
    ]


def test_findings_more_than_a_pixel_apart_are_separate_differences(tmp_path: Path) -> None:
    """A browser that measures a clearly different gap shows on its own line."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout(app=54)])],
        "firefox-desktop": [_screen("overview", [_layout(app=52)])],
    }
    assert [d.projects for d in _differences(tmp_path, screens)] == [("firefox-desktop",), ("chromium-desktop",)]


def test_every_kind_is_written_in_plain_words(tmp_path: Path) -> None:
    """Golden wording for the five things a line can say, largest first."""
    findings = [
        _layout("topbar", "h", 64, 54),
        _colour("nav_active", "bg"),
        _one_sided("meter_first", "design"),
        _one_sided("card", "app"),
        _absent("logo", "app"),
    ]
    found = _differences(tmp_path, {"chromium-desktop": [_screen("overview", findings)]})
    assert [d.text for d in found] == [
        "Logo is missing from the page",
        "First meter has a border colour on the page that the design does not",
        "Usage card has a border colour in the design that the page lacks",
        "Top bar is 10 px shorter than in the design",
        "Active menu item background colour is slightly different from the design",
    ]


def _count(region: str = "top_cards", design: Any = 3, app: Any = 2) -> dict[str, Any]:
    """Build an item-count finding as the judge writes it (KAN-283).

    Args:
        region: The region name.
        design: How many items the design holds.
        app: How many items the page holds.

    Returns:
        The finding.
    """
    return {
        "kind": "count",
        "region": region,
        "label": _label(region),
        "design": design,
        "app": app,
        "text": "judge wording that the comment must not copy",
    }


def test_a_count_difference_is_one_plain_line_naming_every_browser(tmp_path: Path) -> None:
    """The ticket's example, in the comment: the numbers, who shows it, no judge wording."""
    screens = {name: [_screen("overview", [_count()])] for name in PROJECTS}
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    section = _section(_body(result))
    assert "- **Overview**: 1 difference in Chromium, Firefox and WebKit." in section
    assert "  - Top row: 2 items on the page, 3 in the design (Chromium, Firefox and WebKit)" in section
    assert "judge wording" not in section
    # The heading says what is compared, and names the counts, the one-sided texts and where clicks lead.
    assert (
        "(layout boxes, region colours, how many items a row or list holds, "
        "headings and labels that exist on only one side, and where clicks lead)" in section
    )


def test_a_count_difference_comes_before_the_largest_layout_gap(tmp_path: Path) -> None:
    """A whole item missing on one side is as large as a missing region, so it leads the screen's lines."""
    findings = [_layout("topbar", "h", 64, 54), _layout("card", "w", 100, 900), _count()]
    found = _differences(tmp_path, {"chromium-desktop": [_screen("overview", findings)]})
    assert found[0].text == "Top row: 2 items on the page, 3 in the design"


def test_browsers_with_other_counts_are_other_lines(tmp_path: Path) -> None:
    """3 against 2 in one browser and 4 against 2 in the other are never folded under one number."""
    screens = {
        "chromium-desktop": [_screen("overview", [_count(design=3)])],
        "webkit-desktop": [_screen("overview", [_count(design=4)])],
    }
    found = _differences(tmp_path, screens)
    assert sorted((d.text, d.projects) for d in found) == [
        ("Top row: 2 items on the page, 3 in the design", ("chromium-desktop",)),
        ("Top row: 2 items on the page, 4 in the design", ("webkit-desktop",)),
    ]


@pytest.mark.parametrize("bad", [True, 2.5, "3", -1, 1001, None])
def test_a_malformed_count_stops_the_run(tmp_path: Path, bad: Any) -> None:
    """A count that is not a sane integer is a producer fault: exit 2, never a quiet half-comment."""
    screens = {"chromium-desktop": [_screen("overview", [_count(design=bad)])]}
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", screens))


def test_a_count_finding_with_equal_numbers_stops_the_run(tmp_path: Path) -> None:
    """A "difference" of 2 against 2 contradicts itself, so it is refused like a match that carries findings."""
    screens = {"chromium-desktop": [_screen("overview", [_count(design=2, app=2)])]}
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", screens))


def test_an_error_verdict_names_the_browser_that_failed(tmp_path: Path) -> None:
    """A screen the judge could not read is shown, not dropped."""
    screens = {"chromium-desktop": [_screen("signin", verdict="error", reason="region card is missing")]}
    (screen,) = pf.load_fidelity(_write(tmp_path / "report", screens, errors=1)).screens
    assert (screen.verdict, screen.failed, screen.compared) == ("error", ("chromium-desktop",), ())
    assert screen.differences == []


def test_a_screen_one_browser_failed_still_lists_what_the_others_found(tmp_path: Path) -> None:
    """The worst verdict heads the screen, and the differences of the browsers that compared it stay."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()])],
        "firefox-desktop": [_screen("overview", verdict="error", reason="no measurement")],
    }
    (screen,) = pf.load_fidelity(_write(tmp_path / "report", screens, errors=1)).screens
    assert (screen.verdict, screen.compared, screen.failed) == ("error", ("chromium-desktop",), ("firefox-desktop",))
    assert [d.projects for d in screen.differences] == [("chromium-desktop",)]


def test_findings_of_a_browser_that_failed_are_not_counted(tmp_path: Path) -> None:
    """A browser whose comparison failed has no say in the differences, whatever its report carries."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()])],
        "firefox-desktop": [_screen("overview", [_layout(app=40)], verdict="error", reason="boom")],
    }
    (screen,) = pf.load_fidelity(_write(tmp_path / "report", screens, errors=1)).screens
    assert [d.projects for d in screen.differences] == [("chromium-desktop",)]


def test_the_first_browsers_title_names_the_screen(tmp_path: Path) -> None:
    """Browsers are read in name order and the first title is kept, so the heading never flips between runs."""
    screens = {
        "firefox-desktop": [_screen("overview", [_layout()], title="Second")],
        "chromium-desktop": [_screen("overview", [_layout()], title="First")],
    }
    (screen,) = pf.load_fidelity(_write(tmp_path / "report", screens)).screens
    assert screen.title == "First"


def test_a_not_compared_screen_is_no_screen(tmp_path: Path) -> None:
    """Phones are skipped with a reason; that is a count, not a finding."""
    screens = {"iphone": [_screen("overview", verdict="not_compared", reason="design has no phone layout")]}
    assert pf.load_fidelity(_write(tmp_path / "report", screens)).screens == []


def test_the_comment_text_is_never_copied_from_a_text_field(tmp_path: Path) -> None:
    """The model of trust: a hostile ``text`` is ignored because the words are rebuilt from the numbers."""
    hostile = _layout()
    hostile["text"] = "@octocat ![x](https://evil.example/a.png) [click](https://evil.example)"
    screens = {"chromium-desktop": [_screen("overview", [hostile])]}
    body = _body(pf.load_fidelity(_write(tmp_path / "report", screens)))
    assert "evil.example" not in body
    assert "@octocat" not in body


def test_the_judges_reason_is_never_shown(tmp_path: Path) -> None:
    """The one free-text field of an error result stays in the report; the comment names the browser only."""
    reason = "@octocat ![x](https://evil.example/a.png) | <b>x</b> `y`"
    screens = {"chromium-desktop": [_screen("signin", verdict="error", reason=reason)]}
    body = _body(pf.load_fidelity(_write(tmp_path / "report", screens, errors=1)))
    assert "could not be compared in Chromium" in body
    for hostile in ("evil.example", "@octocat", "<b>", "octocat"):
        assert hostile not in body


def _mutations() -> list[tuple[str, Any]]:
    """List the ways a report can be broken, each as an id and a function that breaks a copy.

    Returns:
        ``(id, mutate)`` pairs; ``mutate`` takes the folder and breaks it in place.
    """

    def report_of(folder: Path, name: str = "chromium-desktop") -> tuple[Path, dict[str, Any]]:
        """Read one report back for editing."""
        path = folder / f"{name}.fidelity.json"
        return path, json.loads(path.read_text(encoding="utf-8"))

    def finding_edit(change: Any) -> Any:
        """Build a mutation that edits the first finding of the first screen."""

        def apply(folder: Path) -> None:
            """Apply the edit and save."""
            path, report = report_of(folder)
            change(report["screens"][0]["findings"][0])
            path.write_text(json.dumps(report), encoding="utf-8")

        return apply

    def screen_edit(change: Any) -> Any:
        """Build a mutation that edits the first screen."""

        def apply(folder: Path) -> None:
            """Apply the edit and save."""
            path, report = report_of(folder)
            change(report["screens"][0])
            path.write_text(json.dumps(report), encoding="utf-8")

        return apply

    def summary_edit(change: Any) -> Any:
        """Build a mutation that edits the summary."""

        def apply(folder: Path) -> None:
            """Apply the edit and save."""
            path = folder / "summary.json"
            body = json.loads(path.read_text(encoding="utf-8"))
            change(body)
            path.write_text(json.dumps(body), encoding="utf-8")

        return apply

    def report_text(text: str) -> Any:
        """Build a mutation that replaces the first report's raw text."""

        def apply(folder: Path) -> None:
            """Write the text."""
            (folder / "chromium-desktop.fidelity.json").write_text(text, encoding="utf-8")

        return apply

    def duplicate_screen(folder: Path) -> None:
        """List the first screen twice in one report."""
        path, report = report_of(folder)
        report["screens"].append(report["screens"][0])
        path.write_text(json.dumps(report), encoding="utf-8")

    def drop_report(folder: Path) -> None:
        """Delete a report the summary lists."""
        (folder / "firefox-desktop.fidelity.json").unlink()

    def summary_text(folder: Path) -> None:
        """Make the summary unreadable."""
        (folder / "summary.json").write_text("{", encoding="utf-8")

    hostile = "x\n@octocat"
    return [
        ("summary-not-json", summary_text),
        ("summary-schema", summary_edit(lambda b: b.update(schema=2))),
        ("summary-count-negative", summary_edit(lambda b: b.update(compared=-1))),
        ("summary-count-bool", summary_edit(lambda b: b.update(compared=True))),
        ("summary-count-string", summary_edit(lambda b: b.update(errors="0"))),
        ("summary-count-huge", summary_edit(lambda b: b.update(compared=10**4000))),
        ("summary-status-count-huge", summary_edit(lambda b: b["status_counts"].update(marked=10**7))),
        ("summary-status-key", summary_edit(lambda b: b["status_counts"].pop("marked"))),
        ("summary-projects-not-list", summary_edit(lambda b: b.update(projects="chromium-desktop"))),
        ("summary-project-traversal", summary_edit(lambda b: b.update(projects=["../x"]))),
        ("summary-project-long", summary_edit(lambda b: b.update(projects=["a" * 65]))),
        ("report-missing", drop_report),
        ("report-not-json", report_text("not json")),
        ("report-nested-too-deep", report_text("[" * 200_000)),
        ("report-not-object", report_text("[]")),
        ("report-schema", report_text(json.dumps({"schema": 9, "project": "chromium-desktop", "screens": []}))),
        ("report-project-mismatch", report_text(json.dumps({"schema": 1, "project": "other", "screens": []}))),
        ("screen-id-markdown", screen_edit(lambda s: s.update(id="[x](http://e)"))),
        ("screen-verdict", screen_edit(lambda s: s.update(verdict="fine"))),
        ("screen-findings-not-list", screen_edit(lambda s: s.update(findings="x"))),
        ("screen-too-many-findings", screen_edit(lambda s: s.update(findings=[_absent()] * 201))),
        ("screen-match-with-findings", screen_edit(lambda s: s.update(verdict="match"))),
        ("screen-differs-without-findings", screen_edit(lambda s: s.update(findings=[]))),
        ("screen-repeated", duplicate_screen),
        ("screen-title-missing", screen_edit(lambda s: s.pop("title"))),
        ("screen-title-markdown", screen_edit(lambda s: s.update(title="[x](http://e)"))),
        ("screen-title-newline", screen_edit(lambda s: s.update(title=hostile))),
        ("screen-title-long", screen_edit(lambda s: s.update(title="a" * 41))),
        ("screen-title-trailing-newline", screen_edit(lambda s: s.update(title="Overview\n"))),
        ("screen-regions-missing", screen_edit(lambda s: s.pop("regions"))),
        ("screen-region-label", screen_edit(lambda s: s["regions"][0].update(label=hostile))),
        ("screen-region-checked-word", screen_edit(lambda s: s["regions"][0].update(checked=["@octocat"]))),
        ("finding-kind", finding_edit(lambda f: f.update(kind="shout"))),
        ("finding-region-markdown", finding_edit(lambda f: f.update(region="![x](http://e)"))),
        ("finding-region-long", finding_edit(lambda f: f.update(region="a" * 65))),
        ("finding-label-missing", finding_edit(lambda f: f.pop("label"))),
        ("finding-label-hostile", finding_edit(lambda f: f.update(label=hostile))),
        ("finding-label-link", finding_edit(lambda f: f.update(label="[x](http://e)"))),
        ("finding-axis", finding_edit(lambda f: f.update(axis="z"))),
        ("finding-delta-string", finding_edit(lambda f: f.update(delta="-10"))),
        ("finding-delta-bool", finding_edit(lambda f: f.update(delta=True))),
        ("finding-delta-nan", finding_edit(lambda f: f.update(delta=float("nan")))),
        ("finding-delta-inf", finding_edit(lambda f: f.update(delta=float("inf")))),
        ("finding-delta-huge", finding_edit(lambda f: f.update(delta=1e12))),
        ("finding-tolerance-zero", finding_edit(lambda f: f.update(tolerance=0))),
        ("finding-tolerance-negative", finding_edit(lambda f: f.update(tolerance=-8))),
        ("finding-tolerance-string", finding_edit(lambda f: f.update(tolerance="8"))),
        ("finding-relative-unknown", finding_edit(lambda f: f.update(axis="x", relative_to="nowhere"))),
        ("finding-relative-markdown", finding_edit(lambda f: f.update(axis="x", relative_to="[x](http://e)"))),
    ]


@pytest.mark.parametrize(("name", "mutate"), _mutations(), ids=[m[0] for m in _mutations()])
def test_a_malformed_record_stops_the_run(tmp_path: Path, name: str, mutate: Any) -> None:
    """Any breach of the record format is a fault in the producer: exit 2, never a quiet half-comment."""
    projects = {n: [_screen("overview", [_layout()])] for n in PROJECTS}
    folder = _write(tmp_path / "report", projects, findings=3)
    mutate(folder)
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(folder)


def _colour_mutations() -> list[tuple[str, Any]]:
    """List the colour-finding breaches.

    Returns:
        ``(id, edit)`` pairs; ``edit`` breaks a colour finding in place.
    """
    return [
        ("colour-property", lambda f: f.update(property="outline")),
        ("colour-delta-string", lambda f: f.update(delta_e="3")),
        ("colour-delta-negative", lambda f: f.update(delta_e=-1)),
        ("colour-tolerance-zero", lambda f: f.update(tolerance=0)),
    ]


@pytest.mark.parametrize(("name", "edit"), _colour_mutations(), ids=[m[0] for m in _colour_mutations()])
def test_a_malformed_colour_finding_stops_the_run(tmp_path: Path, name: str, edit: Any) -> None:
    """The colour's size and strength come from these numbers, so only sane ones are accepted."""
    finding = _colour()
    edit(finding)
    folder = _write(tmp_path / "report", {"chromium-desktop": [_screen("overview", [finding])]})
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(folder)


def test_a_one_sided_colour_finding_needs_a_known_side(tmp_path: Path) -> None:
    """``colour_missing`` names the side that has the colour; anything else is refused."""
    folder = _write(tmp_path / "ok", {"chromium-desktop": [_screen("overview", [_one_sided()])]})
    assert len(pf.load_fidelity(folder).screens[0].differences) == 1
    bad = _one_sided()
    bad["side"] = "both"
    folder = _write(tmp_path / "bad", {"chromium-desktop": [_screen("overview", [bad])]})
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(folder)


# --- the section in the comment -----------------------------------------------------


def _section(body: str) -> str:
    """Cut the design-fidelity section out of a comment.

    Args:
        body: The comment.

    Returns:
        The text from the section heading to the end.
    """
    return body[body.index("### Design fidelity (advisory)") :]


def test_without_fidelity_the_body_is_what_it_was(tmp_path: Path) -> None:
    """The option is additive: leaving it out changes nothing, down to the byte."""
    items = _flag_items(tmp_path)
    plain = pf.build_body(items, sha="abcdef1234567890", run_url=RUN_URL, images_url="", review_result="")
    assert plain == _body(None, items)
    assert "fidelity" not in plain.lower()


def test_findings_get_an_advisory_section_before_the_run_link(tmp_path: Path) -> None:
    """The section names the screen, says the difference in words, lists the browsers, and blocks nothing."""
    shared = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
    result = pf.load_fidelity(_write(tmp_path / "report", shared))
    body = _body(result, _flag_items(tmp_path))
    section = _section(body)
    assert "- **Overview**: 1 difference in Chromium, Firefox and WebKit." in section
    assert "  - Top bar is 10 px shorter than in the design (Chromium, Firefox and WebKit)" in section
    assert "6 screen checks compared, 4 not compared" in section
    assert "2 marked, 10 not marked, 4 with no real page yet" in section
    assert "blocks nothing" in section
    assert section.rstrip().endswith(f"[Run]({RUN_URL})")
    assert body.startswith(pf.MARKER)


def test_the_section_has_no_table_and_no_raw_numbers(tmp_path: Path) -> None:
    """The raw table of KAN-227 is gone: no pipe row, no "(+160 px)", no ΔE, no judge wording."""
    findings = [_layout(), _layout("card", "w", 331.66, 491.5), _colour()]
    result = pf.load_fidelity(_write(tmp_path / "report", {"chromium-desktop": [_screen("overview", findings)]}))
    section = _section(_body(result))
    for raw in ("|", "px)", "ΔE", "rgb(", "judge wording", "tolerance 3"):
        assert raw not in section


def test_six_differences_show_four_lines_and_count_the_rest(tmp_path: Path) -> None:
    """Up to four plain lines per screen, then how many more the report holds."""
    findings = [_layout(f"r{n}", "w", 100, 100 + 10 * (n + 1)) for n in range(6)]
    result = pf.load_fidelity(_write(tmp_path / "report", {"chromium-desktop": [_screen("overview", findings)]}))
    section = _section(_body(result))
    assert "6 differences in Chromium." in section
    assert section.count("\n  - R") == 4
    assert "  - and 2 more in the report" in section
    assert "R5 is 60 px wider" in section and "R1 is 10 px wider" not in section


def test_each_screen_gets_its_own_verdict(tmp_path: Path) -> None:
    """A differing screen, a matching one and one that could not be compared each say so."""
    screens = {
        "chromium-desktop": [
            _screen("overview", [_layout()]),
            _screen("signin"),
            _screen("usage", verdict="error", reason="boom"),
        ],
        "firefox-desktop": [_screen("overview", [_layout()]), _screen("signin"), _screen("usage")],
    }
    section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens, errors=1))))
    assert "- **Overview**: 1 difference in Chromium and Firefox." in section
    assert "- **Signin**: no differences in the measured regions in Chromium and Firefox." in section
    assert "- **Usage**: could not be compared in Chromium." in section


def test_the_heading_names_only_the_browsers_that_differ(tmp_path: Path) -> None:
    """One browser differs, two match: the heading and the line name Chromium alone."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()])],
        "firefox-desktop": [_screen("overview")],
        "webkit-desktop": [_screen("overview")],
    }
    section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
    assert "- **Overview**: 1 difference in Chromium." in section
    assert "(Chromium)" in section and "Firefox" not in section and "WebKit" not in section


def test_a_phone_only_screen_is_not_in_the_section(tmp_path: Path) -> None:
    """A screen no browser compared is counted in the footer, never listed as a pass."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()])],
        "iphone": [_screen("overview", verdict="not_compared", reason="no phone layout")],
    }
    section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
    assert "iphone" not in section and "1 difference in Chromium." in section


def test_only_fidelity_findings_say_so_and_have_no_flag_table() -> None:
    """With nothing flagged the opening says that, and the empty flagged-pages table is not printed."""
    screen = pf.FidelityScreen("Overview", "differs", [], ("chromium-desktop",), ())
    result = pf.Fidelity(True, [screen], 6, 4, 0, {"marked": 2, "not_marked": 10, "no_counterpart": 4})
    body = _body(result)
    assert "no screenshot changes or design-token violations" in body
    assert "| Kind | Project |" not in body
    assert "### Design fidelity (advisory)" in body


def test_a_clean_fidelity_result_is_stated_in_the_clean_comment() -> None:
    """A clean run rewrites an old comment as resolved, and says the design check was clean too."""
    screen = pf.FidelityScreen("Overview", "match", [], ("chromium-desktop",), ())
    result = pf.Fidelity(True, [screen], 6, 4, 0, {"marked": 2, "not_marked": 10, "no_counterpart": 4})
    body = _body(result)
    assert "No screenshot changes or design-token violations" in body
    assert "no differences in the measured regions of 6 compared screen checks." in body
    assert "no differences from the design" not in body  # said more than was measured (KAN-332)


def test_a_clean_result_says_how_much_of_each_screen_the_regions_cover() -> None:
    """The clean-run sentence carries the judge's range, so "no differences" is never read as "the page matches"."""
    screen = pf.FidelityScreen("Overview", "match", [], ("chromium-desktop",), ())
    counts = {"marked": 2, "not_marked": 10, "no_counterpart": 4}
    result = pf.Fidelity(True, [screen], 6, 4, 0, counts, coverage=(3.4, 71.2))
    assert (
        "no differences in the measured regions of 6 compared screen checks; "
        "the regions cover 3.4% to 71.2% of each screen." in _body(result)
    )


def test_an_unavailable_fidelity_result_is_called_incomplete(tmp_path: Path) -> None:
    """Flags exist but the fidelity artifact is lost: the comment says it may be incomplete."""
    body = _body(pf.load_fidelity(tmp_path / "nope"), _flag_items(tmp_path), missing=("design-fidelity results",))
    assert "Incomplete: the design-fidelity results of this run were not available" in body
    assert "### Design fidelity" not in body


GOOD_URL = "https://github.com/acme/repo/actions/runs/42/artifacts/7"


@pytest.mark.parametrize("char", list("*[]()|`@#<>:./\\!&_~"))
def test_a_title_with_a_markdown_character_stops_the_run(tmp_path: Path, char: str) -> None:
    """The comment prints titles and labels as they are, so the charset that admits them stays narrow."""
    screens = {"chromium-desktop": [_screen("overview", [_layout()], title=f"A{char}B")]}
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", screens))


def _differing_result(tmp_path: Path) -> Any:
    """Load a run with one difference.

    Args:
        tmp_path: The scratch root.

    Returns:
        The loaded result.
    """
    return pf.load_fidelity(_write(tmp_path / "report", {"chromium-desktop": [_screen("overview", [_layout()])]}))


def test_a_good_report_url_becomes_the_one_link_sentence(tmp_path: Path) -> None:
    """The sentence links the artifact and tells a person to download, unzip and open the file."""
    section = _section(_body(_differing_result(tmp_path), report_url=GOOD_URL))
    assert f"[design comparison report]({GOOD_URL})" in section
    assert "download it, unzip it and open `report/design-report.html`" in section
    assert section.count(GOOD_URL) == 1 and "(kept for 14 days)" in section


def test_without_a_report_url_the_sentence_names_the_artifact_and_links_the_run(tmp_path: Path) -> None:
    """When CI gave no usable link the comment still says where the pictures are."""
    section = _section(_body(_differing_result(tmp_path)))
    assert f"`{pf.FIDELITY_ARTIFACT}` artifact of the [run]({RUN_URL})" in section
    assert "download it, unzip it and open `report/design-report.html`" in section


def test_the_accepted_url_is_returned_unchanged() -> None:
    """A URL for this repository's artifacts passes as it is."""
    assert pf.accepted_report_url(GOOD_URL, "acme/repo") == GOOD_URL


# --- the blocks line (KAN-282) ---------------------------------------------------


def _blocks(
    unlisted_app: int = 1,
    unlisted_design: int = 0,
    coverage: float = 38.6,
    heights: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Build a blocks record as the judge writes it.

    Args:
        unlisted_app: How many unlisted boxes the page side carries.
        unlisted_design: How many unlisted boxes the design side carries.
        coverage: The coverage on both sides.
        heights: The design's and the page's document height; omitted (an older producer) when ``None``.

    Returns:
        The record.
    """

    def side(count: int, height: float | None) -> dict[str, Any]:
        """Build one side of the record.

        Args:
            count: How many unlisted boxes the side carries.
            height: The side's document height, or ``None`` to leave the key out.

        Returns:
            The side as the judge writes it.
        """
        body: dict[str, Any] = {
            "coverage": coverage,
            "unlisted": [{"x": 0, "y": 0, "w": 60, "h": 60} for _ in range(count)],
            "truncated": 0,
        }
        if height is not None:
            body["page_height"] = height
        return body

    design_height, app_height = heights if heights else (None, None)
    return {"design": side(unlisted_design, design_height), "app": side(unlisted_app, app_height)}


def test_a_screen_with_unlisted_blocks_gets_one_not_compared_line(tmp_path: Path) -> None:
    """One short line per screen that has unlisted blocks, as the ticket's example reads."""
    screens = {name: [_screen("overview", [_layout()], blocks=_blocks(5, 3))] for name in PROJECTS}
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    section = _section(_body(result))
    assert "  - 5 blocks on the page and 3 in the design are not compared (see the report)" in section


def test_a_matching_screen_with_blocks_gets_the_line_too(tmp_path: Path) -> None:
    """A screen whose regions match still names the blocks that were never compared."""
    screens = {
        "chromium-desktop": [_screen("overview", [], blocks=_blocks(4, 0)), _screen("usage", [_layout()])],
    }
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    section = _section(_body(result))
    assert "- **Overview**: no differences in the measured regions in Chromium." in section
    assert "  - 4 blocks on the page are not compared (see the report)" in section


def test_the_block_counts_fold_to_the_largest_over_the_compared_browsers(tmp_path: Path) -> None:
    """Engines collect slightly different blocks; the line names the largest count, per side."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()], blocks=_blocks(5, 1))],
        "firefox-desktop": [_screen("overview", [_layout()], blocks=_blocks(6, 1))],
        "webkit-desktop": [_screen("overview", [_layout()], blocks=_blocks(5, 2))],
    }
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    section = _section(_body(result))
    assert "  - 6 blocks on the page and 2 in the design are not compared (see the report)" in section


def test_an_errored_browser_does_not_join_the_block_fold(tmp_path: Path) -> None:
    """A browser that could not compare the screen says nothing about its blocks."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()], blocks=_blocks(2, 0))],
        "firefox-desktop": [_screen("overview", [], verdict="error", reason="no measurement", blocks=_blocks(99, 0))],
    }
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    (screen,) = result.screens
    assert screen.blocks == (2, 0)


def test_screens_without_blocks_are_rendered_exactly_as_before(tmp_path: Path) -> None:
    """A record without blocks changes no line that existed before."""
    shared = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
    with_blocks = {name: [_screen("overview", [_layout()], blocks=_blocks(0, 0))] for name in PROJECTS}
    without = _section(_body(pf.load_fidelity(_write(tmp_path / "a", shared))))
    # Zero unlisted blocks on both sides read as no blocks line, exactly like an absent record; the one new line is
    # the measured one (KAN-332), which a record always earns because its coverage is always worth stating.
    plain = _section(_body(pf.load_fidelity(_write(tmp_path / "b", with_blocks))))
    measured = "  - Measured: the listed regions cover 38.6% of the page and 38.6% of the design (see the report)"
    assert measured in plain
    assert plain.replace(measured + "\n", "") == without


def test_a_screen_gets_one_measured_line_with_the_coverage_and_the_height_difference(tmp_path: Path) -> None:
    """The line says how much was measured; the blocks and texts clauses stay in their own lines (KAN-332)."""
    blocks = _blocks(5, 3, heights=(810, 1023))
    screens = {name: [_screen("overview", [_layout()], blocks=blocks)] for name in PROJECTS}
    result = pf.load_fidelity(_write(tmp_path / "report", screens))
    section = _section(_body(result))
    assert section.count("  - Measured: ") == 1
    assert (
        "  - Measured: the listed regions cover 38.6% of the page and 38.6% of the design; "
        "the page is 213 px taller than the design (see the report)" in section
    )
    assert "  - 5 blocks on the page and 3 in the design are not compared (see the report)" in section
    assert result.screens[0].measured is not None


def test_the_measured_line_folds_to_the_lowest_coverage_and_the_largest_height_gap(tmp_path: Path) -> None:
    """The cautious figure wins: the lowest coverage over the compared browsers, the biggest height difference."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()], blocks=_blocks(1, 0, 41.2, (810, 1023)))],
        "firefox-desktop": [_screen("overview", [_layout()], blocks=_blocks(1, 0, 30.5, (900, 700)))],
    }
    section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
    assert "the listed regions cover 30.5% of the page and 30.5% of the design" in section
    assert "the page is 213 px taller than the design" in section


def test_an_errored_browser_does_not_join_the_measured_fold(tmp_path: Path) -> None:
    """A browser that could not compare the screen says nothing about what was measured."""
    screens = {
        "chromium-desktop": [_screen("overview", [_layout()], blocks=_blocks(1, 0, 41.2))],
        "firefox-desktop": [
            _screen("overview", [], verdict="error", reason="no measurement", blocks=_blocks(1, 0, 2.0))
        ],
    }
    (screen,) = pf.load_fidelity(_write(tmp_path / "report", screens)).screens
    assert screen.measured is not None and screen.measured.app_coverage == 41.2


def test_a_screen_without_a_blocks_record_has_no_measured_line(tmp_path: Path) -> None:
    """An older producer wrote no record: nothing is said, nothing is invented."""
    result = pf.load_fidelity(_write(tmp_path / "report", {"chromium-desktop": [_screen("overview", [_layout()])]}))
    assert result.screens[0].measured is None
    assert "Measured:" not in _section(_body(result))


def test_the_summary_range_is_carried_and_shown_in_the_footer(tmp_path: Path) -> None:
    """The judge's coverage range is read from summary.json and stated beside the counts (KAN-332)."""
    screens = {"chromium-desktop": [_screen("overview", [_layout()])]}
    result = pf.load_fidelity(_write(tmp_path / "report", screens, coverage={"lowest": 3.4, "highest": 71.2}))
    assert result.coverage == (3.4, 71.2)
    assert "The regions cover 3.4% to 71.2% of each screen." in _body(result)


def test_a_summary_without_a_range_loads_and_says_nothing_about_it(tmp_path: Path) -> None:
    """An older judge, or a run with no blocks records: the key is absent or null, no clause, no fault."""
    screens = {"chromium-desktop": [_screen("overview", [_layout()])]}
    for extra in ({}, {"coverage": None}):
        result = pf.load_fidelity(_write(tmp_path / f"r{len(extra)}", screens, **extra))
        assert result.coverage is None
        assert "of each screen" not in _body(result)


@pytest.mark.parametrize(
    "bad",
    [
        "wide",
        [],
        {"lowest": 3.4},
        {"lowest": 3.4, "highest": 71.2, "more": 1},
        {"lowest": "3", "highest": 71.2},
        {"lowest": True, "highest": 71.2},
        {"lowest": -1, "highest": 71.2},
        {"lowest": 3.4, "highest": 100.5},
        {"lowest": 50, "highest": 10},
        {"lowest": float("nan"), "highest": 10},
        {"lowest": 1, "highest": float("inf")},
        {"lowest": 10**400, "highest": 10**400},
    ],
)
def test_a_malformed_summary_range_stops_the_run(tmp_path: Path, bad: Any) -> None:
    """The range is printed in the comment, so a hostile one is a producer fault like any other count."""
    screens = {"chromium-desktop": [_screen("overview", [_layout()])]}
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", screens, coverage=bad))


def test_a_malformed_blocks_record_stops_the_run(tmp_path: Path) -> None:
    """A hostile blocks record is a producer fault, like a malformed finding."""
    screens = {"chromium-desktop": [_screen("overview", [_layout()], blocks={"design": "nope"})]}
    with pytest.raises(pf.FidelityError):
        pf.load_fidelity(_write(tmp_path / "report", screens))


def test_a_record_without_blocks_still_loads(tmp_path: Path) -> None:
    """Older producer output without a blocks field loads as no data, not a fault."""
    result = pf.load_fidelity(_write(tmp_path / "report", {"chromium-desktop": [_screen("overview", [_layout()])]}))
    assert result.screens[0].blocks is None


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://github.com/other/repo/actions/runs/42/artifacts/7",
        "https://github.com/acme/repository/actions/runs/42/artifacts/7",
        "http://github.com/acme/repo/actions/runs/42/artifacts/7",
        "https://github.example.com/acme/repo/actions/runs/42/artifacts/7",
        "https://evil.example/https://github.com/acme/repo/actions/runs/42/artifacts/7",
        GOOD_URL + "?x=1",
        GOOD_URL + "#frag",
        GOOD_URL + "\n",
        GOOD_URL + ")[x](https://evil.example",
        GOOD_URL + "/",
        "https://github.com/acme/repo/actions/runs/4a/artifacts/7",
        "https://github.com/acme/repo/actions/runs//artifacts/7",
        "https://github.com/acme/repo/actions/runs/42/artifacts/",
        "https://githubXcom/acme/repo/actions/runs/42/artifacts/7",
        "https://github.com/acme/repo/actions/runs/42/artifacts/٧",
        "https://github.com/acme/repo/actions/runs/42/artifacts/7 ",
        "https://github.com/acme/repo/actions/runs/42/artifacts/7\r\nx",
    ],
)
def test_any_other_report_url_is_refused(url: str) -> None:
    """A link the job did not get from this repository's own upload never reaches the comment."""
    assert pf.accepted_report_url(url, "acme/repo") == ""


def test_a_repository_name_is_matched_literally() -> None:
    """The dot in a repository name is not a wildcard."""
    other = "https://github.com/acme/rexpo/actions/runs/42/artifacts/7"
    assert pf.accepted_report_url(other, "acme/re.po") == ""


def _many_screens() -> dict[str, list[dict[str, Any]]]:
    """Build six projects of fifty differing screens each.

    Returns:
        Project name to its screen results; three hundred distinct screens in all.
    """
    return {f"p{p}": [_screen(f"s{p}x{n}", [_layout(f"r{n}", "w", n, n + 20)]) for n in range(50)] for p in range(6)}


def test_three_hundred_screens_stay_within_the_section_cap(tmp_path: Path) -> None:
    """The section has its own share, says how many screens it left out, and the comment stays under GitHub's limit."""
    result = pf.load_fidelity(_write(tmp_path / "report", _many_screens()))
    assert len(result.screens) == 300
    body = _body(result, _flag_items(tmp_path))
    section = _section(body)
    assert len(section) <= pf.FIDELITY_LIMIT
    assert len(body) <= pf.COMMENT_LIMIT
    assert re.search(r"- and \d+ more screens in the report", section)


def test_the_cap_drops_matching_screens_before_differing_ones(tmp_path: Path) -> None:
    """A differing screen listed last still shows when the section is full of matching ones."""
    screens = {f"p{p}": [_screen(f"s{p}x{n}") for n in range(49)] for p in range(6)}
    screens["p5"].append(_screen("zlast", [_layout()]))
    section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
    assert "- **Zlast**: 1 difference in p5." in section
    assert re.search(r"- and \d+ more screens in the report", section)


def test_the_eleven_marked_screens_all_fit_and_are_all_named(tmp_path: Path) -> None:
    """KAN-280: with every marked screen differing a lot, the section names each screen and drops none."""
    screen_map = Path(__file__).resolve().parents[2] / "e2e" / "design_compare" / "screens.json"
    ids = [s["id"] for s in json.loads(screen_map.read_text(encoding="utf-8"))["screens"] if s["marked"]]
    # A floor, not a pin (marking is the owner's, KAN-227): the first eleven are enough to show the section copes.
    assert len(ids) >= 11
    ids = ids[:11]
    # Forty distinct differences on each screen in each browser: far more than the real run shows (about ten).
    many = {
        name: [_screen(sid, [_layout(f"r{n}", "w", n, n + 20) for n in range(40)]) for sid in ids]
        for name in PROJECTS
    }
    result = pf.load_fidelity(_write(tmp_path / "report", many))
    body = _body(result, _flag_items(tmp_path))
    section = _section(body)
    assert len(section) <= pf.FIDELITY_LIMIT
    assert len(body) <= pf.COMMENT_LIMIT
    for sid in ids:
        assert f"**{sid.replace('_', ' ').capitalize()}**" in section
    assert "more screens in the report" not in section


def test_a_full_flag_table_and_a_full_section_still_fit(tmp_path: Path) -> None:
    """The flagged-page rows keep their room when the section is as big as it can be."""
    result = pf.load_fidelity(_write(tmp_path / "report", _many_screens()))
    items = _flag_items(tmp_path) * 100
    assert len(_body(result, items)) <= pf.COMMENT_LIMIT


# --- R14: the command line ------------------------------------------------------


class _FakeApi:
    """A scripted GitHub client that records every call."""

    def __init__(self, comments: list[dict[str, Any]] | None = None, head_sha: str = "abcdef1234567890") -> None:
        """Store the existing comments to list.

        Args:
            comments: The comments already on the pull request.
            head_sha: The commit the pull request's head is at now.
        """
        self.comments = list(comments or [])
        self.head_sha = head_sha
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, path: str, payload: Any = None) -> tuple[int, Any]:
        """Answer one request.

        Args:
            method: The HTTP method.
            path: The request path.
            payload: The JSON body, if any.

        Returns:
            ``(status, body)``.
        """
        self.calls.append((method, path, payload))
        if method == "GET" and "/pulls/" in path:
            return 200, {"head": {"sha": self.head_sha}}
        if method == "GET":
            return 200, self.comments
        return (201, {"id": 99}) if method == "POST" else (200, {})


def _existing(body: str = f"{pf.MARKER}\nold") -> dict[str, Any]:
    """Build an existing comment by the bot.

    Args:
        body: The comment text.

    Returns:
        The comment as the API lists it.
    """
    return {"id": 2, "body": body, "user": {"login": BOT}}


def _argv(tmp_path: Path, fidelity: Path | None, result: str) -> list[str]:
    """Build the argument vector for ``main``.

    Args:
        tmp_path: The scratch root.
        fidelity: The fidelity folder, or ``None`` to leave the option out.
        result: The e2e job's result.

    Returns:
        The argument vector.
    """
    argv = [
        "--changes-dir", str(tmp_path / "changes"),
        "--tokens-dir", str(tmp_path / "tokens"),
        "--notes-dir", str(tmp_path / "notes"),
        "--repo", "acme/repo",
        "--pr", "5",
        "--sha", "abcdef1234567890",
        "--run-url", RUN_URL,
        "--e2e-result", result,
    ]  # fmt: skip
    return [*argv, "--fidelity-dir", str(fidelity)] if fidelity is not None else argv


def _empty_producers(tmp_path: Path) -> None:
    """Create both producer folders, empty, so only fidelity decides the outcome.

    Args:
        tmp_path: The scratch root.
    """
    (tmp_path / "changes").mkdir()
    (tmp_path / "tokens").mkdir()


def _differing(tmp_path: Path) -> Path:
    """Write a fidelity folder with one finding.

    Args:
        tmp_path: The scratch root.

    Returns:
        The folder.
    """
    return _write(tmp_path / "fid", {"chromium-desktop": [_screen("overview", [_layout()])]}, findings=1)


def _post(tmp_path: Path, fidelity: Path | None, result: str, api: _FakeApi) -> int:
    """Run ``main`` with a fake API and token.

    Args:
        tmp_path: The scratch root.
        fidelity: The fidelity folder, or ``None``.
        result: The e2e job's result.
        api: The fake client.

    Returns:
        The exit code.
    """
    return pf.main(_argv(tmp_path, fidelity, result), api=api, environ={"GH_TOKEN": "t"})


def test_main_creates_the_comment_for_fidelity_findings_alone_even_on_a_red_run(tmp_path: Path) -> None:
    """A page with an export gets its fidelity result on the pull request, whatever else failed."""
    _empty_producers(tmp_path)
    api = _FakeApi()
    assert _post(tmp_path, _differing(tmp_path), "failure", api) == 0
    method, _path, payload = api.calls[-1]
    assert method == "POST"
    assert "### Design fidelity (advisory)" in payload["body"]


def test_main_clean_fidelity_alone_resolves_an_old_comment_but_creates_none(tmp_path: Path) -> None:
    """After the fix the old comment is rewritten as clean; a pull request that never had one stays silent."""
    _empty_producers(tmp_path)
    clean = _write(tmp_path / "fid")
    api = _FakeApi([_existing()])
    assert _post(tmp_path, clean, "success", api) == 0
    assert api.calls[-1][0] == "PATCH"
    assert "no differences in the measured regions" in api.calls[-1][2]["body"]
    api = _FakeApi()
    assert _post(tmp_path, clean, "success", api) == 0
    assert all(call[0] == "GET" for call in api.calls)


def test_poor_numbers_alone_never_create_a_comment(tmp_path: Path) -> None:
    """A screen with 3% coverage and a 500 px height gap, but no difference, creates no comment (KAN-332, R7)."""
    _empty_producers(tmp_path)
    blocks = _blocks(50, 50, coverage=3.0, heights=(500, 1000))
    screens = {"chromium-desktop": [_screen("overview", [], blocks=blocks)]}
    poor = _write(tmp_path / "fid", screens, coverage={"lowest": 3, "highest": 3})
    api = _FakeApi()
    assert _post(tmp_path, poor, "success", api) == 0
    assert all(call[0] == "GET" for call in api.calls)
    # An existing comment is still rewritten, and says what little was measured.
    api = _FakeApi([_existing()])
    assert _post(tmp_path, poor, "success", api) == 0
    assert api.calls[-1][0] == "PATCH"
    assert "the regions cover 3% to 3% of each screen" in api.calls[-1][2]["body"]


def test_main_leaves_the_comment_alone_when_the_fidelity_folder_is_lost(tmp_path: Path) -> None:
    """No flags and an absent fidelity folder is "unknown", never "clean"."""
    _empty_producers(tmp_path)
    api = _FakeApi([_existing()])
    assert _post(tmp_path, tmp_path / "gone", "success", api) == 0
    assert api.calls == []


def test_main_says_incomplete_when_flags_exist_and_fidelity_is_lost(tmp_path: Path) -> None:
    """Flags are still worth a comment, which says what it could not see."""
    _flag_items(tmp_path)
    (tmp_path / "tokens").mkdir()
    api = _FakeApi()
    assert _post(tmp_path, tmp_path / "gone", "failure", api) == 0
    assert "design-fidelity results" in api.calls[-1][2]["body"]


def test_main_says_which_browsers_are_missing_and_still_posts_the_findings(tmp_path: Path) -> None:
    """Differences from three browsers are worth a comment that says two browsers left nothing."""
    _empty_producers(tmp_path)
    folder = _write(
        tmp_path / "fid",
        {"chromium-desktop": [_screen("overview", [_layout()])]},
        findings=1,
        projects_missing=["iphone", "pixel"],
    )
    api = _FakeApi()
    assert _post(tmp_path, folder, "success", api) == 0
    assert "design-fidelity results for iphone, pixel" in api.calls[-1][2]["body"]


def test_main_leaves_the_comment_alone_when_browsers_are_missing_and_nothing_differs(tmp_path: Path) -> None:
    """A partial clean is unknown, never clean."""
    _empty_producers(tmp_path)
    folder = _write(tmp_path / "fid", projects_missing=["iphone"])
    api = _FakeApi([_existing()])
    assert _post(tmp_path, folder, "success", api) == 0
    assert api.calls == []


def test_a_malformed_fidelity_record_does_not_silence_the_other_feedback(tmp_path: Path) -> None:
    """The flags are still posted, with an incomplete note, and the job still ends red so the fault is seen."""
    _flag_items(tmp_path)
    (tmp_path / "tokens").mkdir()
    folder = _differing(tmp_path)
    (folder / "summary.json").write_text("{", encoding="utf-8")
    api = _FakeApi()
    assert _post(tmp_path, folder, "failure", api) == 2
    method, _path, payload = api.calls[-1]
    assert method == "POST"
    assert "design-fidelity results" in payload["body"]


def test_only_design_differences_on_a_red_run_say_the_job_failed(tmp_path: Path) -> None:
    """The red job may be the comparison's own spec, so a reader is told to look at the run."""
    _empty_producers(tmp_path)
    api = _FakeApi()
    assert _post(tmp_path, _differing(tmp_path), "failure", api) == 0
    assert "The e2e job did not pass in this run" in api.calls[-1][2]["body"]
    api = _FakeApi()
    assert _post(tmp_path, _differing(tmp_path), "success", api) == 0
    assert "did not pass" not in api.calls[-1][2]["body"]


def test_dry_run_prints_the_section_even_on_a_legacy_console_encoding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The delta sign must not crash the preview: ``--dry-run`` is how a person reads the comment locally."""
    _empty_producers(tmp_path)
    argv = [*_argv(tmp_path, _differing(tmp_path), "failure"), "--dry-run"]
    assert pf.main(argv, api=None, environ={}) == 0
    assert "### Design fidelity (advisory)" in capsys.readouterr().out


def test_main_exits_two_on_a_malformed_fidelity_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The run stops with a readable line and posts nothing."""
    _empty_producers(tmp_path)
    folder = _differing(tmp_path)
    (folder / "summary.json").write_text("{", encoding="utf-8")
    api = _FakeApi()
    assert _post(tmp_path, folder, "failure", api) == 2
    assert "summary.json" in capsys.readouterr().err
    assert api.calls == []


def test_main_without_the_option_ignores_fidelity_entirely(tmp_path: Path) -> None:
    """The old behaviour stands when the option is absent: a red run with no flags says nothing."""
    _empty_producers(tmp_path)
    api = _FakeApi([_existing()])
    assert _post(tmp_path, None, "failure", api) == 0
    assert api.calls == []


def test_the_creation_switch_decides_whether_fidelity_alone_creates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one constant the owner can flip: off means update an existing comment only."""
    _empty_producers(tmp_path)
    folder = _differing(tmp_path)
    monkeypatch.setattr(pf, "FIDELITY_CREATES_COMMENT", False)
    api = _FakeApi()
    assert _post(tmp_path, folder, "failure", api) == 0
    assert all(call[0] == "GET" for call in api.calls)
    api = _FakeApi([_existing()])
    assert _post(tmp_path, folder, "failure", api) == 0
    assert api.calls[-1][0] == "PATCH"


def test_the_artifact_name_is_the_one_ci_uploads() -> None:
    """The comment links to this artifact; the CI contract test pins the same name in ``ci.yml``."""
    assert pf.FIDELITY_ARTIFACT == "design-compare-report"


def test_main_puts_only_an_accepted_report_url_into_the_comment(tmp_path: Path) -> None:
    """The link is this repository's artifact or nothing: a steered value never reaches the comment."""
    _empty_producers(tmp_path)
    folder = _differing(tmp_path)
    for url, accepted in ((GOOD_URL, True), ("https://evil.example/x", False), ("", False)):
        api = _FakeApi()
        argv = [*_argv(tmp_path, folder, "success"), "--report-url", url]
        assert pf.main(argv, api=api, environ={"GH_TOKEN": "t"}) == 0
        body = api.calls[-1][2]["body"]
        assert (GOOD_URL in body) is accepted
        assert "evil.example" not in body
        assert RUN_URL in body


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


class TestTextsComment:
    """The one-sided texts in the comment: a count per screen, folded per side (KAN-284)."""

    def test_a_screen_with_one_sided_texts_gets_one_count_line(self, tmp_path: Path) -> None:
        """The comment counts, the report lists: no string is ever copied into the comment."""
        screens = {"chromium-desktop": [_screen("overview", [_layout()], texts=texts_record())]}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 3 texts are on one side only (see the report)" in section
        assert '"connect"' not in section

    def test_the_counts_fold_as_per_side_maxima_then_added(self, tmp_path: Path) -> None:
        """Five design-only texts in one browser and five page-only in another state ten together;
        another browser's two design-only texts must not add to the design side's maximum."""
        chromium = texts_record(design=[{"text": "a", "region": None}] * 5, app=[])
        firefox = texts_record(design=[{"text": "c", "region": None}] * 2, app=[{"text": "b", "region": None}] * 5)
        screens = {
            "chromium-desktop": [_screen("overview", [_layout()], texts=chromium)],
            "firefox-desktop": [_screen("overview", [_layout()], texts=firefox)],
        }
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 10 texts are on one side only (see the report)" in section

    def test_an_errored_browser_does_not_join_the_texts_fold(self, tmp_path: Path) -> None:
        """A browser whose comparison failed says nothing about the texts."""
        screens = {
            "chromium-desktop": [_screen("overview", [_layout()], texts=texts_record())],
            "firefox-desktop": [_screen("overview", verdict="error", reason="boom")],
        }
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 3 texts are on one side only (see the report)" in section

    def test_a_screen_without_a_texts_record_renders_exactly_as_before(self, tmp_path: Path) -> None:
        """An older producer changes no line that existed before."""
        shared = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
        empty = texts_record(design=[], app=[])
        with_texts = {name: [_screen("overview", [_layout()], texts=empty)] for name in PROJECTS}
        without = _section(_body(pf.load_fidelity(_write(tmp_path / "a", shared))))
        plain = _section(_body(pf.load_fidelity(_write(tmp_path / "b", with_texts))))
        assert without == plain

    def test_a_record_with_nothing_shown_writes_no_line(self, tmp_path: Path) -> None:
        """A record whose shown lists are empty is no line: hidden counts live in the report."""
        screens = {"chromium-desktop": [_screen("overview", [_layout()], texts=texts_record(design=[], app=[]))]}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "texts are on one side" not in section

    def test_a_malformed_texts_record_stops_the_run(self, tmp_path: Path) -> None:
        """A record of the wrong shape is a producer fault: exit 2, never a quiet half-comment."""
        screens = {"chromium-desktop": [_screen("overview", texts="nope")]}
        with pytest.raises(pf.FidelityError):
            pf.load_fidelity(_write(tmp_path / "report", screens))

    def test_the_heading_does_not_claim_text_is_not_compared(self, tmp_path: Path) -> None:
        """The heading no longer claims text is not compared; it names the one-sided texts as a check (KAN-284)."""
        screens = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "headings and labels that exist on only one side" in section
        assert "text is not compared" not in section


def navigation_record(*results: str, **over: Any) -> dict[str, Any]:
    """Build a navigation record as the judge writes it (KAN-279).

    Args:
        *results: One entry per result word; two differences when none are given.
        **over: Fields to override on the record.

    Returns:
        The record.
    """
    words = results or ("differs", "only_page")
    body: dict[str, Any] = {
        "items": [
            {
                "label": f"item {index}",
                "result": word,
                "design": {"to": "screen", "name": "Tokens", "route": "/console/tokens"},
                "page": {"to": "route", "name": None, "route": "/console/usage"},
            }
            for index, word in enumerate(words)
        ],
        "more": 0,
        "design_truncated": 0,
        "app_truncated": 0,
    }
    body.update(over)
    return body


class TestNavigationComment:
    """Where clicks lead in the comment: a count per screen, the largest across browsers (KAN-279)."""

    def test_a_screen_with_navigation_differences_gets_one_count_line(self, tmp_path: Path) -> None:
        """The comment counts, the report lists: no label or route is ever copied into the comment."""
        screens = {"chromium-desktop": [_screen("overview", [_layout()], navigation=navigation_record())]}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 2 clicks lead to a different place or exist on one side only (see the report)" in section
        assert "item 0" not in section and "/console" not in section

    def test_the_count_is_the_largest_among_the_compared_browsers(self, tmp_path: Path) -> None:
        """Destinations do not depend on the engine, so the browsers are not added together."""
        many = navigation_record("differs", "only_design", "only_page")
        screens = {
            "chromium-desktop": [_screen("overview", [_layout()], navigation=navigation_record("differs"))],
            "firefox-desktop": [_screen("overview", [_layout()], navigation=many)],
        }
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 3 clicks lead to a different place or exist on one side only (see the report)" in section

    def test_an_errored_browser_does_not_join_the_fold(self, tmp_path: Path) -> None:
        """A browser whose comparison failed says nothing about the navigation."""
        three = navigation_record("differs", "differs", "differs")
        screens = {
            "chromium-desktop": [_screen("overview", [_layout()], navigation=navigation_record())],
            "firefox-desktop": [_screen("overview", verdict="error", reason="boom", navigation=three)],
        }
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "  - 2 clicks lead" in section

    def test_matches_and_unmapped_entries_write_no_line(self, tmp_path: Path) -> None:
        """Only differences count: a record of matches and entries that could not be compared is no line."""
        quiet = navigation_record("same", "unmapped")
        screens = {"chromium-desktop": [_screen("overview", [_layout()], navigation=quiet)]}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert "to a different place" not in section

    def test_a_screen_without_a_difference_renders_exactly_as_before(self, tmp_path: Path) -> None:
        """A record of matches changes no line that existed before."""
        shared = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
        quiet = {name: [_screen("overview", [_layout()], navigation=navigation_record("same"))] for name in PROJECTS}
        without = _section(_body(pf.load_fidelity(_write(tmp_path / "a", shared))))
        plain = _section(_body(pf.load_fidelity(_write(tmp_path / "b", quiet))))
        assert without == plain

    def test_a_malformed_record_stops_the_run(self, tmp_path: Path) -> None:
        """A record of the wrong shape is a producer fault: exit 2, never a quiet half-comment."""
        screens = {"chromium-desktop": [_screen("overview", navigation="nope")]}
        with pytest.raises(pf.FidelityError):
            pf.load_fidelity(_write(tmp_path / "report", screens))

    def test_the_heading_names_the_five_checks(self, tmp_path: Path) -> None:
        """The heading names where clicks lead as the fifth check."""
        screens = {name: [_screen("overview", [_layout()])] for name in PROJECTS}
        section = _section(_body(pf.load_fidelity(_write(tmp_path / "report", screens))))
        assert (
            "(layout boxes, region colours, how many items a row or list holds, "
            "headings and labels that exist on only one side, and where clicks lead)" in section
        )
