"""L2 contract suite: the measuring collector agrees with the judge and the engine (DC-13, M3b).

The collector is TypeScript and the judge is Python; the measurement
file is the seam between them, so this suite pins the two sides
together the way the render contract pins the renderer: the collector's
caps are the judge's own limits (a cap that drifts would silently drop
or fabricate data at the seam), the record is the judge's schema, the
plan travels by one named environment variable, and the app page is
measured under the same frozen clock and fixed display settings as the
design. The selector set is pinned project-agnostic: the predecessor's
project-specific selectors must never return. Every pin is carried by a
source-text rule with a mutation that breaks it, so a rule nothing can
break is not a rule.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"

#: The collector's, the driver specs' and the stage's committed sources.
TS_CODE = (_ENGINE / "measure.ts").read_text(encoding="utf-8")
DRIVER_CODE = (_ENGINE / "measure.spec.ts").read_text(encoding="utf-8")
DRIVER_TESTS = (_ENGINE / "driver.spec.ts").read_text(encoding="utf-8")
PY_CODE = (_ENGINE / "measure.py").read_text(encoding="utf-8")


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by path, the way every suite in this repo does.

    Args:
        name: The module name to register in ``sys.modules``.
        path: The file to load.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_measure() -> ModuleType:
    """Load ``engine/measure.py``, whose bare imports need the engine folder on the path.

    Returns:
        The loaded module.
    """
    sys.path.insert(0, str(_ENGINE))
    try:
        return _load("measure_for_contract", _ENGINE / "measure.py")
    finally:
        sys.path.pop(0)


MEASURE = _load_measure()
JUDGE = _load("judge_for_measure_contract", _ENGINE / "judge.py")
#: The report's source: it re-checks the capture names the collector writes.
REPORT_CODE = (_ENGINE / "report.py").read_text(encoding="utf-8")


def _ts_constant(name: str, code: str) -> str | None:
    """Read one exported numeric constant's value from the collector's source.

    Args:
        name: The constant's name.
        code: The source text to read.

    Returns:
        The value as text, or ``None`` when the constant is absent.
    """
    found = re.search(rf"export const {name} = (\d+);", code)
    return found.group(1) if found else None


def check_contracts(code: str = TS_CODE, driver: str = DRIVER_CODE, stage: str = PY_CODE, tests: str = DRIVER_TESTS) -> list[str]:
    """Find every way the collector, the driver and the stage disagree.

    Args:
        code: The collector's source text.
        driver: The engine-command spec's source text.
        stage: The Python stage's source text.
        tests: The driver spec's (behavioral) source text.

    Returns:
        One message per broken pin; empty when the contract holds.
    """
    problems: list[str] = []
    # The caps: the collector stops collecting where the judge stops accepting.
    for name, judge_value in (
        ("MAX_BLOCKS", JUDGE.MAX_BLOCKS),
        ("MAX_TEXTS", JUDGE.MAX_TEXTS),
        ("MAX_NAV_ITEMS", JUDGE.MAX_NAV_ITEMS),
    ):
        value = _ts_constant(name, code)
        if value is None or int(value) != judge_value:
            problems.append(f"the collector's {name} must equal the judge's ({judge_value}), found {value}")
    value = _ts_constant("MAX_TEXT_LEN", code)
    if value is None or int(value) != JUDGE.MAX_TEXT_LEN:
        problems.append(f"the collector's MAX_TEXT_LEN must equal the judge's ({JUDGE.MAX_TEXT_LEN}), found {value}")
    value = _ts_constant("MIN_BLOCK_PX", code)
    if value is None or int(value) != 40:
        problems.append(f"the collector's MIN_BLOCK_PX must stay 40, found {value}")
    # The fingerprint: the judge accepts exactly 16 hex digits.
    length = re.search(r"const FINGERPRINT_LENGTH = (\d+);", code)
    if length is None or int(length.group(1)) != 16 or "{16}" not in JUDGE._FINGERPRINT.pattern:
        problems.append("the collector's fingerprint must be the judge's 16 hex digits")
    # The record: the file the judge reads declares the judge's own schema.
    if "JSON.stringify({ schema: 2, project: plan.browser, screens }, null, 2)" not in code:
        problems.append("the driver must write {schema: 2, project, screens} — the judge's record shape")
    if MEASURE.PLAN_SCHEMA_VERSION != 1:
        problems.append("the plan's schema version must stay 1")
    # The plan travels by one environment variable, named the same on both
    # sides (a word boundary, so a renamed variable cannot pass as a prefix).
    if MEASURE.PLAN_ENV != "DC_MEASURE_PLAN" or re.search(rf"process\.env\.{MEASURE.PLAN_ENV}\b", driver) is None:
        problems.append("the plan must travel by the DC_MEASURE_PLAN environment variable on both sides")
    # The file is named for the browser, on both sides.
    if "`${plan.browser}.measure.json`" not in code or 'f"{browser}.measure.json"' not in PY_CODE:
        problems.append("the measurement file must be <browser>.measure.json on both sides")
    # The app side runs under the design's frozen clock and the fixed display settings.
    if "await appPage.clock.setFixedTime(FROZEN_CLOCK);" not in code:
        problems.append("the app page must run under the frozen clock")
    for setting in ('deviceScaleFactor: 1', 'locale: "en-US"', 'timezoneId: "UTC"', 'colorScheme: "light"'):
        if setting not in code:
            problems.append(f"the engine must fix {setting} on both sides")
    # The texts come from headings, buttons and labels only: no project's selector tail returns.
    if '"h1, h2, h3, h4, h5, h6, button, label"' not in code:
        problems.append("the text selector set must be exactly headings, buttons and labels")
    # The folder redirect is the one accepted divergence from the mapped route.
    if 'ended.pathname === wanted.pathname + "/"' not in code:
        problems.append("the folder redirect must be the only accepted route divergence")
    # The pictures: the capture recipe is the predecessor's (full page, CSS pixels,
    # still, caret-free) and the record names both files, so the report can sit its
    # outlines on the same geometry the regions were measured on.
    for token in ('fullPage: true', 'animations: "disabled"', 'caret: "hide"', 'scale: "css"'):
        if token not in code:
            problems.append(f"the capture recipe must keep {token}")
    if "images: { design:" not in code or "-${side}.png`" not in code:
        problems.append("the record must name both pictures (images: { design, app })")
    if "PICTURE_NAME" not in code:
        problems.append("capture file names must pass the report's safe-name pattern")
    # One safe-name pattern on both sides: a name the collector writes, the report accepts.
    written = re.search(r"const PICTURE_NAME = /\^(.+)\$/;", code)
    accepted = re.search(r'PICTURE_NAME = re\.compile\(r"(.+)"\)', REPORT_CODE)
    if written is None or accepted is None or written.group(1) != accepted.group(1):
        problems.append("the collector's and the report's picture name patterns must be the same")
    # A state is a list of steps: it names a file only through its JSON.
    if "JSON.stringify(screen.state ?? null)" not in code:
        problems.append("the capture digest must cover the state's steps")
    # The stage clears stale pictures alongside stale measurements, so a failed
    # run never leaves an old picture to be read as this run's.
    if 'folder.glob("*.png")' not in stage:
        problems.append("the stage must clear stale picture files alongside stale measurements")
    # The driver spec keeps proving the pictures are real PNGs at the recorded
    # page box: a deleted check would let the geometry pin rot silently.
    if "readUInt32BE(16)" not in tests:
        problems.append("the driver spec must check capture geometry against the record's page box")
    return problems


def test_the_contract_holds() -> None:
    """The committed collector, driver and stage satisfy every pin."""
    assert check_contracts() == []


# Every way the contract can erode: the text replaced, its replacement, and the pin the suite must name.
_EROSIONS = [
    ("a block cap drifts", "export const MAX_BLOCKS = 200;", "export const MAX_BLOCKS = 100;", "MAX_BLOCKS"),
    ("a text cap drifts", "export const MAX_TEXTS = 200;", "export const MAX_TEXTS = 20;", "MAX_TEXTS"),
    ("a text length drifts", "export const MAX_TEXT_LEN = 40;", "export const MAX_TEXT_LEN = 30;", "MAX_TEXT_LEN"),
    ("a fingerprint shortens", "const FINGERPRINT_LENGTH = 16;", "const FINGERPRINT_LENGTH = 12;", "fingerprint"),
    (
        "the record schema drifts",
        "JSON.stringify({ schema: 2, project: plan.browser, screens }, null, 2)",
        "JSON.stringify({ schema: 3, project: plan.browser, screens }, null, 2)",
        "record shape",
    ),
    ("the plan variable is renamed", "process.env.DC_MEASURE_PLAN", "process.env.DC_MEASURE_PLAN_X", "DC_MEASURE_PLAN"),
    ("the file is named otherwise", "`${plan.browser}.measure.json`", "`${plan.browser}.data.json`", "<browser>.measure.json"),
    ("the app page clock drifts", "await appPage.clock.setFixedTime(FROZEN_CLOCK);", "", "frozen clock"),
    ("the locale is unfixed", 'locale: "en-US", ', "", "locale"),
    (
        "a project selector returns",
        '"h1, h2, h3, h4, h5, h6, button, label"',
        '"h1, h2, h3, h4, h5, h6, button, label, a.x-btn"',
        "text selector set",
    ),
    ("another redirect is accepted", 'ended.pathname === wanted.pathname + "/"', 'ended.pathname.startsWith(wanted.pathname)', "route divergence"),
    ("the capture recipe loosens", 'animations: "disabled"', 'animations: "allow"', "capture recipe"),
    ("the capture leaves the caret visible", 'caret: "hide"', 'caret: "initial"', "capture recipe"),
    ("the record stops naming the pictures", "images: { design:", "imagery: { design:", "name both pictures"),
    ("the capture name ignores the safe pattern", "PICTURE_NAME", "CAPTURE_FILE", "safe-name pattern"),
    ("the geometry check is deleted", "readUInt32BE(16)", "readUInt32BE(8)", "capture geometry"),
    ("the name pattern drifts", "[A-Za-z0-9_.-]{0,127}", "[A-Za-z0-9_.-]{0,200}", "picture name patterns"),
    ("the digest loses the state", "JSON.stringify(screen.state ?? null)", "screen.state ?? null", "state's steps"),
]


@pytest.mark.parametrize(("label", "old", "new", "expected"), _EROSIONS, ids=[e[0] for e in _EROSIONS])
def test_each_pin_fails_when_it_erodes(label: str, old: str, new: str, expected: str) -> None:
    """Each way the two sides can drift is reported, naming the pin.

    Args:
        label: The erosion's name.
        old: The text the committed code carries.
        new: The drifted text.
        expected: A fragment of the message the broken pin must carry.
    """
    # The anchor lives in whichever text carries the pin; the drift is applied there.
    assert old in TS_CODE or old in DRIVER_CODE or old in DRIVER_TESTS, f"the erosion's anchor is gone: {label}"
    drifted_problems = check_contracts(
        TS_CODE.replace(old, new) if old in TS_CODE else TS_CODE,
        DRIVER_CODE.replace(old, new) if old not in TS_CODE else DRIVER_CODE,
        tests=DRIVER_TESTS.replace(old, new) if old not in TS_CODE and old not in DRIVER_CODE else DRIVER_TESTS,
    )
    assert any(expected in problem for problem in drifted_problems), (label, drifted_problems)


def test_the_picture_cleanup_pin_fails_when_it_erodes() -> None:
    """Removing the stage's picture cleanup is reported, naming the pin.

    The stage's source is not one of the erosion harness's patchable
    texts, so its one pin carries its own erosion: the cleanup loop is
    replaced by a no-op and the pin must name the loss.
    """
    drifted = PY_CODE.replace('folder.glob("*.png")', 'folder.glob("*.measure.json")')
    problems = check_contracts(stage=drifted)
    assert any("stale picture" in problem for problem in problems), problems


def test_the_token_limits_two_modules_share_are_equal() -> None:
    """Each token bound held in two places is one number (DC-19, F9).

    The reader cuts where the judge stops accepting, and the report's gates admit exactly what the
    judge writes; a drift would turn real records "unreadable" or the whole section away.
    """
    rules = _load("tokens_for_measure_contract", _ENGINE / "tokens.py")
    plain = _load("plain_for_measure_contract", _ENGINE / "plain.py")
    reader = (_ENGINE / "tokens.ts").read_text(encoding="utf-8")
    for name in ("MAX_TOKEN_SOURCE", "MAX_TOKEN_ENTRIES", "MAX_TOKEN_TEXT", "MAX_TOKEN_EXAMPLE"):
        found = re.search(rf"export const {name} = ([\d_]+);", reader)
        assert found and int(found.group(1)) == getattr(rules, name), name
    assert (plain.TOKEN_MAX_DRIFT, plain.TOKEN_MAX_SCREENS) == (rules.MAX_DRIFT, rules.MAX_ENTRY_SCREENS)
    assert (plain.TOKEN_MAX_TEXT, plain.TOKEN_MAX_EXAMPLE) == (rules.MAX_TOKEN_TEXT, rules.MAX_TOKEN_EXAMPLE)


def test_the_screen_budget_covers_the_token_read_on_both_sides() -> None:
    """The stage and the driver grant one screen the same time, token read included (DC-19)."""
    driver = re.search(r"const SCREEN_BUDGET_MS = ([\d_]+);", DRIVER_CODE)
    reader = re.search(r"export const TOKEN_TIME_BUDGET_MS = ([\d_]+);", (_ENGINE / "tokens.ts").read_text(encoding="utf-8"))
    assert driver and reader
    assert int(driver.group(1)) == MEASURE.SCREEN_BUDGET_SECONDS * 1000
    # 90 s is what a screen had before tokens were read.
    assert int(driver.group(1)) >= 90_000 + int(reader.group(1))
