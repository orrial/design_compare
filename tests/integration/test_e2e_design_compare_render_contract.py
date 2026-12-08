"""L2 contract suite: the offline renderer's pins (KAN-227, epic KAN-198 A15).

The design pages' runtime, ``design/console/support.js``, loads React, ReactDOM and
Babel from ``unpkg.com`` at fixed versions and checks each file against an integrity
hash. The comparison renders those pages offline by answering the three URLs from npm
packages in ``e2e/node_modules`` (``e2e/helpers/design_render.ts``). The browser's own
integrity check proves the installed bytes are the right ones; this suite proves the
*versions* line up in every place that names them, so a design refresh that moves the
runtime fails here, in the unit job, with a message that says what to change.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SUPPORT_JS = (ROOT / "design" / "console" / "support.js").read_text(encoding="utf-8")
PACKAGE_JSON = json.loads((ROOT / "e2e" / "package.json").read_text(encoding="utf-8"))
LOCK_JSON = json.loads((ROOT / "e2e" / "package-lock.json").read_text(encoding="utf-8"))
RENDER_TS = (ROOT / "e2e" / "helpers" / "design_render.ts").read_text(encoding="utf-8")

_UNPKG = re.compile(r'"(https://unpkg\.com/((?:@[a-z0-9-]+/)?[a-z0-9-]+)@(\d+\.\d+\.\d+)/[^"]+)"')
_EXACT = re.compile(r"^\d+\.\d+\.\d+$")


def runtime_urls(support_text: str) -> dict[str, tuple[str, str]]:
    """Read the outside script URLs a design runtime asks for.

    Args:
        support_text: The text of ``support.js``.

    Returns:
        Package name to ``(version, url)`` for every ``unpkg.com`` URL it names.
    """
    return {name: (version, url) for url, name, version in _UNPKG.findall(support_text)}


def check_pins(support_text: str, package: dict, lock: dict, render_ts: str) -> list[str]:
    """Check that every place naming the runtime versions agrees.

    Args:
        support_text: The text of ``support.js``.
        package: The parsed ``e2e/package.json``.
        lock: The parsed ``e2e/package-lock.json``.
        render_ts: The text of ``e2e/helpers/design_render.ts``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems: list[str] = []
    wanted = runtime_urls(support_text)
    if set(wanted) != {"react", "react-dom", "@babel/standalone"}:
        problems.append(
            f"support.js names these runtime packages: {sorted(wanted)}; "
            "the renderer knows react, react-dom and @babel/standalone"
        )
    dev = package.get("devDependencies", {})
    for name, (version, url) in wanted.items():
        pinned = dev.get(name)
        if pinned is None or not _EXACT.match(pinned):
            problems.append(f"e2e/package.json must pin {name} to an exact version, found {pinned!r}")
        elif pinned != version:
            problems.append(f"{name}: support.js asks for {version}, e2e/package.json pins {pinned}")
        locked = lock.get("packages", {}).get(f"node_modules/{name}", {}).get("version")
        if locked != version:
            problems.append(f"{name}: support.js asks for {version}, e2e/package-lock.json holds {locked}")
        if url not in render_ts:
            problems.append(f"{name}: design_render.ts does not answer {url}")
    return problems


def test_the_runtime_pins_line_up_everywhere():
    """The runtime pins line up everywhere."""
    assert check_pins(SUPPORT_JS, PACKAGE_JSON, LOCK_JSON, RENDER_TS) == []


def test_support_js_names_exactly_three_outside_scripts():
    """Support js names exactly three outside scripts."""
    assert set(runtime_urls(SUPPORT_JS)) == {"react", "react-dom", "@babel/standalone"}


def test_the_renderer_answers_no_other_unpkg_url():
    """The renderer answers no other unpkg url."""
    answered = set(re.findall(r'"(https://unpkg\.com/[^"]+)"', RENDER_TS))
    assert answered == {url for _, url in runtime_urls(SUPPORT_JS).values()}


@pytest.mark.parametrize(
    ("label", "support", "package", "expected"),
    [
        (
            "support.js moves react",
            SUPPORT_JS.replace("react@18.3.1", "react@18.4.0"),
            PACKAGE_JSON,
            "support.js asks for 18.4.0",
        ),
        (
            "package.json moves babel",
            SUPPORT_JS,
            {"devDependencies": {**PACKAGE_JSON["devDependencies"], "@babel/standalone": "7.30.0"}},
            "pins 7.30.0",
        ),
        (
            "package.json uses a range",
            SUPPORT_JS,
            {"devDependencies": {**PACKAGE_JSON["devDependencies"], "react-dom": "^18.3.1"}},
            "exact version",
        ),
        (
            "package.json drops react",
            SUPPORT_JS,
            {"devDependencies": {k: v for k, v in PACKAGE_JSON["devDependencies"].items() if k != "react"}},
            "exact version",
        ),
        (
            "support.js adds a fourth script",
            SUPPORT_JS + '\nvar X = "https://unpkg.com/lodash@4.17.21/lodash.min.js";',
            PACKAGE_JSON,
            "names these runtime packages",
        ),
    ],
)
def test_each_disagreement_is_reported(label, support, package, expected):
    """Each disagreement is reported."""
    problems = check_pins(support, package, LOCK_JSON, RENDER_TS)
    assert any(expected in p for p in problems), f"{label}: {problems}"


def test_a_lock_file_that_holds_another_version_is_reported():
    """A lock file that holds another version is reported."""
    lock = json.loads(json.dumps(LOCK_JSON))
    lock["packages"]["node_modules/react"]["version"] = "18.2.0"
    problems = check_pins(SUPPORT_JS, PACKAGE_JSON, lock, RENDER_TS)
    assert any("package-lock.json holds 18.2.0" in p for p in problems)


def test_a_renderer_that_answers_a_different_url_is_reported():
    """A renderer that answers a different url is reported."""
    problems = check_pins(SUPPORT_JS, PACKAGE_JSON, LOCK_JSON, RENDER_TS.replace("react@18.3.1", "react@18.2.0"))
    assert any("design_render.ts does not answer" in p for p in problems)


_FONT_URL = re.compile(r"https://fonts\.googleapis\.com/css2\?[^\"'<> )]+")


def font_urls(texts: list[str]) -> set[str]:
    """Collect the Google Fonts stylesheet URLs named in some design files.

    Args:
        texts: The text of each design file.

    Returns:
        The distinct URLs.
    """
    return {url for text in texts for url in _FONT_URL.findall(text)}


def test_the_renderer_answers_exactly_the_font_url_the_designs_ask_for():
    """The font URL is matched in full, so it must be the very one in the design files, and the only one."""
    designs = [p.read_text(encoding="utf-8") for p in sorted((ROOT / "design" / "console").glob("*.dc.html"))]
    assert len(designs) == 2, "the console and sign-in design files"
    asked = font_urls(designs)
    answered = re.search(r'FONT_STYLESHEET_URL =\s*"([^"]+)"', RENDER_TS)
    assert answered is not None
    assert asked == {answered[1]}


def test_a_design_that_asks_for_another_font_url_is_reported():
    """A design that asks for another font url is reported."""
    assert font_urls(['<link href="https://fonts.googleapis.com/css2?family=Other">']) == {
        "https://fonts.googleapis.com/css2?family=Other"
    }


def capture_problems(ts: str) -> list[str]:
    """Check how the design picture is taken (KAN-278).

    The report places red outlines in percent of each picture's CSS size, so the design picture must be
    taken at CSS scale (otherwise WebKit's comes out at twice the size) and the helper must fail the run when
    the picture is not the page's CSS width.

    Args:
        ts: The text of ``design_render.ts``.

    Returns:
        The problems found; empty when the capture is sound.
    """
    found = re.search(r"export async function captureDesign\b.*?\n}\n", ts, re.S)
    if found is None:
        return ["captureDesign is missing"]
    body = found[0]
    problems = []
    if 'scale: "css"' not in body:
        problems.append("captureDesign must take the picture with scale: \"css\"")
    if "throw new Error" not in body or "scrollWidth" not in body:
        problems.append("captureDesign must fail when the picture is not the page's CSS width")
    return problems


def test_the_design_picture_is_taken_at_css_scale_and_checked():
    """The design picture is taken at CSS scale and checked."""
    assert capture_problems(RENDER_TS) == []


@pytest.mark.parametrize(
    ("label", "change", "expected"),
    [
        ("no css scale", lambda t: t.replace('scale: "css"', 'scale: "device"'), "scale"),
        ("no width check", lambda t: t.replace("throw new Error", "console.warn"), "CSS width"),
        ("no function", lambda t: t.replace("captureDesign", "capture"), "missing"),
    ],
)
def test_a_capture_that_breaks_a_rule_is_reported(label, change, expected):
    """A capture that breaks a rule is reported."""
    assert any(expected in p for p in capture_problems(change(RENDER_TS))), label


SPEC_TS = (ROOT / "e2e" / "tests" / "design_compare.spec.ts").read_text(encoding="utf-8")


def spec_problems(ts: str) -> list[str]:
    """Check how the measuring spec reaches each screen (KAN-280).

    A screen other than Overview is reached by the steps in the screen map, and they must run before the
    spec waits for the screen's ready selector. The real page must be proven to be the mapped one: an error
    page or a redirect would otherwise be measured as the screen.

    Args:
        ts: The text of ``design_compare.spec.ts``.

    Returns:
        The problems found; empty when the spec is sound.
    """
    problems = []
    # The call is pinned whole: the guard on the map's steps, and the three arguments (steps, then the ready selector).
    run = re.search(
        r"if \(screen\.design\.steps\?\.length\) await runDesignSteps\("
        r"designTab, screen\.design\.steps, screen\.design\.ready, \{ blocked \}\);",
        ts,
    )
    ready = re.search(r"await waitForDesign\(designTab, ", ts)
    if run is None or ready is None or run.start() > ready.start():
        problems.append("the spec must call runDesignSteps before waitForDesign")
    if re.search(r"expect\(response\?\.status\(\)[^;]*\)\.toBeLessThan\(400\);", ts) is None:
        problems.append("the spec must check the real page answered below 400 (status)")
    for part in ("pathname", "search"):
        if re.search(rf"expect\(new URL\(page\.url\(\)\)\.{part}[^;]*\)\.toBe\(", ts) is None:
            problems.append(f"the spec must check the real page's final {part} equals the mapped route's")
    return problems


def test_the_spec_runs_the_steps_and_checks_the_real_page():
    """The spec runs the steps before it waits for ready, and checks the real page's status and path."""
    assert spec_problems(SPEC_TS) == []


@pytest.mark.parametrize(
    ("label", "change", "expected"),
    [
        ("steps never run", lambda t: t.replace("runDesignSteps(", "skipDesignSteps("), "runDesignSteps"),
        (
            "steps run after the wait",
            lambda t: re.sub(
                r"(        if \(screen\.design\.steps\?\.length\) await runDesignSteps[^\n]*\n)"
                r"(        await waitForDesign\([^\n]*\n)",
                r"\2\1",
                t,
            ),
            "runDesignSteps before waitForDesign",
        ),
        ("steps without the blocked list", lambda t: t.replace("ready, { blocked });", "ready);"), "runDesignSteps"),
        ("no status check", lambda t: t.replace(".toBeLessThan(400)", ".toBeGreaterThan(0)"), "status"),
        ("no path check", lambda t: t.replace(".pathname", ".hostname"), "final pathname"),
        (
            "no query check",
            lambda t: t.replace("new URL(page.url()).search", "new URL(page.url()).hash"),
            "final search",
        ),
    ],
)
def test_a_spec_that_breaks_a_rule_is_reported(label, change, expected):
    """A spec that breaks a rule is reported."""
    assert any(expected in p for p in spec_problems(change(SPEC_TS))), label


MEASURE_TS = (ROOT / "e2e" / "helpers" / "design_measure.ts").read_text(encoding="utf-8")
JUDGE_PY = (ROOT / "e2e" / "scripts" / "design_compare.py").read_text(encoding="utf-8")
PLAIN_PY = (ROOT / "e2e" / "scripts" / "design_plain.py").read_text(encoding="utf-8")
BUILDER_PY = (ROOT / "e2e" / "scripts" / "design_compare_report.py").read_text(encoding="utf-8")
POSTER_PY = (ROOT / "e2e" / "scripts" / "pr_feedback.py").read_text(encoding="utf-8")


def blocks_problems(measure_ts: str, spec_ts: str, judge_py: str, plain_py: str, builder_py: str) -> list[str]:
    """Check the KAN-282 block fields and caps line up across the TypeScript and Python sources.

    TypeScript writes ``blocks``, ``page_box`` and ``truncated`` per side; the judge reads exactly those
    names and writes the fidelity record the builder and the poster parse through the plain-language
    layer. The caps are named constants in three modules and must hold the same numbers, or a producer
    could drop blocks a reader still expects (or the other way round).

    Args:
        measure_ts: The text of ``design_measure.ts``.
        spec_ts: The text of ``design_compare.spec.ts``.
        judge_py: The text of ``design_compare.py``.
        plain_py: The text of ``design_plain.py``.
        builder_py: The text of ``design_compare_report.py``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems = []
    caps = {
        "design_measure.ts MAX_BLOCKS": re.search(r"export const MAX_BLOCKS = (\d+);", measure_ts),
        "design_compare.py MAX_BLOCKS": re.search(r"^MAX_BLOCKS = (\d+)$", judge_py, re.M),
        "design_plain.py MAX_BLOCK_BOXES": re.search(r"^MAX_BLOCK_BOXES = (\d+)$", plain_py, re.M),
    }
    bounds = {
        "design_compare.py BLOCK_LIMIT": re.search(r"^BLOCK_LIMIT = ([\d_]+)$", judge_py, re.M),
        "design_plain.py BOX_LIMIT": re.search(r"^BOX_LIMIT = ([\d_]+)$", plain_py, re.M),
        "design_compare_report.py BOX_LIMIT": re.search(r"^BOX_LIMIT = ([\d_]+)$", builder_py, re.M),
    }
    for what, found in {**caps, **bounds}.items():
        if found is None:
            problems.append(f"{what} is missing")
    found_caps = {name: int(match[1]) for name, match in caps.items() if match}
    if len(set(found_caps.values())) > 1:
        detail = ", ".join(f"{name} holds {value}" for name, value in sorted(found_caps.items()))
        problems.append(f"the block caps must be equal everywhere: {detail}")
    found_bounds = {name: int(match[1].replace("_", "")) for name, match in bounds.items() if match}
    if len(set(found_bounds.values())) > 1:
        detail = ", ".join(f"{name} holds {value}" for name, value in sorted(found_bounds.items()))
        problems.append(f"the box bounds must be equal everywhere: {detail}")
    if re.search(r"export const MIN_BLOCK_PX = \d+;", measure_ts) is None:
        problems.append("design_measure.ts must define MIN_BLOCK_PX")
    if "min: MIN_BLOCK_PX" not in measure_ts or "cap: MAX_BLOCKS" not in measure_ts:
        problems.append("the collector must pass the named constants into the page, not inline literals")
    for key in ("blocks", "page_box", "truncated"):
        if f"{key}:" not in measure_ts:
            problems.append(f"design_measure.ts's SideBlocks must name {key}")
        if f'side.get("{key}"' not in judge_py:
            problems.append(f"the judge must read {key} from the side")
    if 'collectBlocks(page, screen.regions, "app")' not in spec_ts:
        problems.append("the spec must collect the page's blocks")
    if 'collectBlocks(designTab, screen.regions, "design")' not in spec_ts:
        problems.append("the spec must collect the design's blocks")
    if "def classify_blocks" not in judge_py:
        problems.append("the judge must classify the blocks")
    if "def parse_blocks" not in plain_py:
        problems.append("the plain-language layer must parse the blocks record")
    if 'dp.parse_blocks(raw.get("blocks"))' not in builder_py:
        problems.append("the builder must parse the fidelity record's blocks")
    return problems


def test_the_block_fields_and_caps_line_up_everywhere():
    """The block fields and caps line up everywhere."""
    assert blocks_problems(MEASURE_TS, SPEC_TS, JUDGE_PY, PLAIN_PY, BUILDER_PY) == []


@pytest.mark.parametrize(
    ("label", "which", "old", "new", "expected"),
    [
        ("the judge cap moves", "judge", "MAX_BLOCKS = 200", "MAX_BLOCKS = 100", "caps must be equal"),
        ("the plain cap moves", "plain", "MAX_BLOCK_BOXES = 200", "MAX_BLOCK_BOXES = 99", "caps must be equal"),
        ("the judge cap is gone", "judge", "MAX_BLOCKS = 200\n", "", "MAX_BLOCKS is missing"),
        ("the plain box bound moves", "plain", "BOX_LIMIT = 100_000", "BOX_LIMIT = 200_000", "bounds must be equal"),
        ("the builder box bound moves", "builder", "BOX_LIMIT = 100_000", "BOX_LIMIT = 10_000", "bounds must be equal"),
        ("the threshold is inlined", "measure", "min: MIN_BLOCK_PX", "min: 50", "named constants"),
        (
            "the design side stops collecting",
            "spec",
            'collectBlocks(designTab, screen.regions, "design")',
            "collectBlocks(designTab, screen.regions, 'other')",
            "the design's blocks",
        ),
        (
            "the judge stops reading truncated",
            "judge",
            'side.get("truncated", 0)',
            'side.get("truncation", 0)',
            "truncated",
        ),
        (
            "the builder stops parsing blocks",
            "builder",
            'dp.parse_blocks(raw.get("blocks"))',
            "dp.parse_blocks(None)",
            "must parse",
        ),
    ],
)
def test_a_blocks_disagreement_is_reported(label, which, old, new, expected):
    """A blocks disagreement is reported."""
    sources = {"measure": MEASURE_TS, "spec": SPEC_TS, "judge": JUDGE_PY, "plain": PLAIN_PY, "builder": BUILDER_PY}
    assert old in sources[which], label
    sources[which] = sources[which].replace(old, new)
    problems = blocks_problems(
        sources["measure"], sources["spec"], sources["judge"], sources["plain"], sources["builder"]
    )
    assert any(expected in p for p in problems), label


def counts_problems(measure_ts: str, judge_py: str, plain_py: str) -> list[str]:
    """Check the KAN-283 child-count names and numbers line up across the TypeScript and Python sources.

    TypeScript writes ``children`` on a container region's measurement; the judge reads exactly that name,
    writes a ``count`` finding the plain-language layer validates, and both Python modules cap the number
    and name the checked word alike. A drift in any of them would turn a count into a screen error, a
    refused finding or a missing word without a test noticing.

    Args:
        measure_ts: The text of ``design_measure.ts``.
        judge_py: The text of ``design_compare.py``.
        plain_py: The text of ``design_plain.py``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems = []
    caps = {
        "design_compare.py MAX_CHILDREN": re.search(r"^MAX_CHILDREN = (\d+)$", judge_py, re.M),
        "design_plain.py MAX_CHILDREN": re.search(r"^MAX_CHILDREN = (\d+)$", plain_py, re.M),
    }
    for what, found in caps.items():
        if found is None:
            problems.append(f"{what} is missing")
    values = {name: int(match[1]) for name, match in caps.items() if match}
    if len(set(values.values())) > 1:
        detail = ", ".join(f"{name} holds {value}" for name, value in sorted(values.items()))
        problems.append(f"the child-count caps must be equal everywhere: {detail}")
    word = re.search(r'^COUNT_WORD = "([^"]+)"$', plain_py, re.M)
    if word is None:
        problems.append("design_plain.py COUNT_WORD is missing")
    elif f'["{word[1]}"]' not in judge_py:
        problems.append(f"the judge must list {word[1]!r} as a checked word")
    kinds = re.search(r"^KINDS = \(([^)]*)\)", plain_py, re.M)
    if kinds is None or '"count"' not in kinds.group(1):
        problems.append("design_plain.py KINDS must name count")
    if '"kind": "count"' not in judge_py:
        problems.append("the judge must write a count finding")
    if 'region.get("children")' not in judge_py:
        problems.append("the judge must read children from the region")
    if re.search(r"^export const MIN_CHILD_PX = \d+;$", measure_ts, re.M) is None:
        problems.append("design_measure.ts must define MIN_CHILD_PX")
    if "countChildren, MIN_CHILD_PX" not in measure_ts:
        problems.append("the counter must take its threshold from the named constant, not an inline literal")
    if not re.search(r"^\s+children\?: number;", measure_ts, re.M):
        problems.append("design_measure.ts's MeasuredRegion must name children")
    if "container?: boolean;" not in measure_ts:
        problems.append("design_measure.ts's RegionSpec must name container")
    return problems


def test_the_child_count_names_and_caps_line_up_everywhere():
    """The child-count names, caps and the checked word line up across the TypeScript and Python sources."""
    assert counts_problems(MEASURE_TS, JUDGE_PY, PLAIN_PY) == []


@pytest.mark.parametrize(
    ("label", "which", "old", "new", "expected"),
    [
        ("the judge cap moves", "judge", "MAX_CHILDREN = 1000", "MAX_CHILDREN = 999", "caps must be equal"),
        ("the plain cap moves", "plain", "MAX_CHILDREN = 1000", "MAX_CHILDREN = 2000", "caps must be equal"),
        ("the plain cap is gone", "plain", "MAX_CHILDREN = 1000\n", "", "design_plain.py MAX_CHILDREN is missing"),
        (
            "the checked word moves in the plain layer",
            "plain",
            'COUNT_WORD = "item count"',
            'COUNT_WORD = "child count"',
            "checked word",
        ),
        ("the judge says another word", "judge", '["item count"]', '["items"]', "checked word"),
        (
            "the kind is dropped from the allow-list",
            "plain",
            '"missing", "count")',
            '"missing")',
            "KINDS must name count",
        ),
        ("the judge stops writing the kind", "judge", '"kind": "count"', '"kind": "counts"', "write a count finding"),
        ("the judge stops reading children", "judge", 'region.get("children")', 'region.get("kids")', "read children"),
        ("the threshold is inlined", "measure", "countChildren, MIN_CHILD_PX", "countChildren, 8", "named constant"),
        ("the threshold constant is gone", "measure", "export const MIN_CHILD_PX = 8;", "", "must define MIN_CHILD_PX"),
        ("the measurement field is renamed", "measure", "children?: number;", "kids?: number;", "must name children"),
        ("the spec key is dropped", "measure", "container?: boolean;", "", "must name container"),
    ],
)
def test_a_child_count_disagreement_is_reported(label, which, old, new, expected):
    """Each drift in a name, a cap or the checked word is reported (the TypeScript pins fail until it is written)."""
    sources = {"measure": MEASURE_TS, "judge": JUDGE_PY, "plain": PLAIN_PY}
    assert old in sources[which], label
    sources[which] = sources[which].replace(old, new)
    problems = counts_problems(sources["measure"], sources["judge"], sources["plain"])
    assert any(expected in p for p in problems), label


def texts_problems(
    measure_ts: str, spec_ts: str, judge_py: str, plain_py: str, builder_py: str, poster_py: str
) -> list[str]:
    """Check the KAN-284 texts names and caps line up across the TypeScript and Python sources.

    TypeScript collects at most ``MAX_TEXTS`` strings of at most ``MAX_TEXT_LEN`` normalised characters per
    side; the judge accepts exactly those caps, shows at most ``MAX_SHOWN_TEXTS`` per side, and writes the
    record the builder and the poster parse through the plain-language layer, whose own shown cap is the
    judge's. (The display gate's 40-character cap lives in ``DISPLAY`` itself and is pinned semantically by
    the plain-layer unit suite.) A drift in any of them would hide or split texts, or turn a good record
    into a screen error, without a test noticing.

    Args:
        measure_ts: The text of ``design_measure.ts``.
        spec_ts: The text of ``design_compare.spec.ts``.
        judge_py: The text of ``design_compare.py``.
        plain_py: The text of ``design_plain.py``.
        builder_py: The text of ``design_compare_report.py``.
        poster_py: The text of ``pr_feedback.py``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems = []
    caps = {
        "design_measure.ts MAX_TEXTS": re.search(r"export const MAX_TEXTS = (\d+);", measure_ts),
        "design_compare.py MAX_TEXTS": re.search(r"^MAX_TEXTS = (\d+)$", judge_py, re.M),
    }
    lengths = {
        "design_measure.ts MAX_TEXT_LEN": re.search(r"export const MAX_TEXT_LEN = (\d+);", measure_ts),
        "design_compare.py MAX_TEXT_LEN": re.search(r"^MAX_TEXT_LEN = (\d+)$", judge_py, re.M),
    }
    shown = {
        "design_compare.py MAX_SHOWN_TEXTS": re.search(r"^MAX_SHOWN_TEXTS = (\d+)$", judge_py, re.M),
        "design_plain.py MAX_TEXTS_SHOWN": re.search(r"^MAX_TEXTS_SHOWN = (\d+)$", plain_py, re.M),
    }
    for group in (caps, lengths, shown):
        for what, found in group.items():
            if found is None:
                problems.append(f"{what} is missing")
        values = {name: int(match[1]) for name, match in group.items() if match}
        if len(set(values.values())) > 1:
            detail = ", ".join(f"{name} holds {value}" for name, value in sorted(values.items()))
            problems.append(f"the texts caps must be equal everywhere: {detail}")
    if re.search(r"export async function collectTexts\(", measure_ts) is None:
        problems.append("design_measure.ts must define collectTexts")
    if "cap: MAX_TEXTS" not in measure_ts or "maxLen: MAX_TEXT_LEN" not in measure_ts:
        problems.append("the collector must pass the named constants into the page, not inline literals")
    # KAN-300: the design side reads inside the product area (the sign-in design's prototype controls sit outside it).
    for side, page, tail in (
        ("app", "page", ""),
        ("design", "designTab", ", screen.design.nav_scope"),
    ):
        if f"collectTexts({page}, screen.regions, \"{side}\"{tail})" not in spec_ts:
            problems.append(f"the spec must collect the {side} side's texts")
        if f"texts: {'appTexts' if side == 'app' else 'designTexts'}" not in spec_ts:
            problems.append(f"the spec must write the {side} side's texts into the part file")
    if 'if "texts" not in side' not in judge_py:
        problems.append("the judge must treat an absent texts key as no data")
    if "def _texts_record" not in judge_py:
        problems.append("the judge must build the texts record")
    if '"design_truncated"' not in judge_py:
        problems.append("the judge must carry the truncation counts into the record")
    if "def parse_texts" not in plain_py:
        problems.append("the plain-language layer must parse the texts record")
    wording = ("def text_shown", "def texts_sentence", "def texts_hidden_words")
    if any(word not in plain_py for word in wording):
        problems.append("the plain-language layer must own the display gate and the wording")
    if 'dp.parse_texts(raw.get("texts"), regions)' not in builder_py:
        problems.append("the builder must parse the fidelity record's texts")
    if "dp.text_shown(" not in builder_py or "dp.texts_hidden_words(" not in builder_py:
        problems.append("the builder must gate and word the texts through the plain-language layer")
    if 'dp.parse_texts(screen.get("texts")' not in poster_py:
        problems.append("the poster must parse the fidelity record's texts")
    if "dp.texts_sentence(" not in poster_py:
        problems.append("the poster must word the texts line through the plain-language layer")
    return problems


def test_the_texts_names_and_caps_line_up_everywhere():
    """The texts names and caps line up across the TypeScript, the judge, the plain layer and the readers."""
    assert texts_problems(MEASURE_TS, SPEC_TS, JUDGE_PY, PLAIN_PY, BUILDER_PY, POSTER_PY) == []


@pytest.mark.parametrize(
    ("label", "which", "old", "new", "expected"),
    [
        (
            "the measure cap moves",
            "measure",
            "export const MAX_TEXTS = 200;",
            "export const MAX_TEXTS = 100;",
            "MAX_TEXTS holds",
        ),
        ("the judge cap moves", "judge", "MAX_TEXTS = 200", "MAX_TEXTS = 90", "MAX_TEXTS holds"),
        ("the judge cap is gone", "judge", "MAX_TEXTS = 200\n", "", "design_compare.py MAX_TEXTS is missing"),
        (
            "the length cap moves",
            "measure",
            "export const MAX_TEXT_LEN = 40;",
            "export const MAX_TEXT_LEN = 41;",
            "MAX_TEXT_LEN holds",
        ),
        ("the judge length moves", "judge", "MAX_TEXT_LEN = 40", "MAX_TEXT_LEN = 39", "MAX_TEXT_LEN holds"),
        (
            "the shown cap moves in the judge",
            "judge",
            "MAX_SHOWN_TEXTS = 40",
            "MAX_SHOWN_TEXTS = 30",
            "MAX_SHOWN_TEXTS holds",
        ),
        (
            "the shown cap moves in the plain layer",
            "plain",
            "MAX_TEXTS_SHOWN = 40",
            "MAX_TEXTS_SHOWN = 50",
            "MAX_TEXTS_SHOWN holds",
        ),
        ("the shown cap is gone", "plain", "MAX_TEXTS_SHOWN = 40\n", "", "design_plain.py MAX_TEXTS_SHOWN is missing"),
        ("the collector constant is inlined", "measure", "cap: MAX_TEXTS", "cap: 200", "named constants"),
        (
            "the spec stops collecting the page side",
            "spec",
            'collectTexts(page, screen.regions, "app")',
            'collectTexts(page, [], "app")',
            "app side's texts",
        ),
        ("the spec stops writing the design texts", "spec", "texts: designTexts", "texts: {}", "design side's texts"),
        (
            "the spec stops scoping the design texts",
            "spec",
            'collectTexts(designTab, screen.regions, "design", screen.design.nav_scope)',
            'collectTexts(designTab, screen.regions, "design")',
            "design side's texts",
        ),
        ("the judge reads another key", "judge", 'if "texts" not in side', 'if "texts2" not in side', "no data"),
        ("the judge stops carrying truncation", "judge", '"design_truncated"', '"design_trunc"', "truncation counts"),
        ("the plain parser is renamed", "plain", "def parse_texts", "def parse_textz", "must parse the texts record"),
        (
            "the builder stops parsing texts",
            "builder",
            'dp.parse_texts(raw.get("texts"), regions)',
            "dp.parse_texts(None), regions)",
            "must parse",
        ),
        ("the builder ungates the strings", "builder", "dp.text_shown(", "bool(", "gate and word"),
        (
            "the poster stops parsing texts",
            "poster",
            'dp.parse_texts(screen.get("texts")',
            'dp.parse_texts(None',
            "must parse",
        ),
        ("the poster words the line itself", "poster", "dp.texts_sentence(", 'f"{n} texts" + (', "word the texts line"),
    ],
)
def test_a_texts_disagreement_is_reported(label, which, old, new, expected):
    """Each drift in a name or a cap is reported (the pins fail until the code is written)."""
    sources = {
        "measure": MEASURE_TS,
        "spec": SPEC_TS,
        "judge": JUDGE_PY,
        "plain": PLAIN_PY,
        "builder": BUILDER_PY,
        "poster": POSTER_PY,
    }
    assert old in sources[which], label
    sources[which] = sources[which].replace(old, new)
    problems = texts_problems(
        sources["measure"], sources["spec"], sources["judge"], sources["plain"], sources["builder"], sources["poster"]
    )
    assert any(expected in p for p in problems), label


def navigation_problems(
    measure_ts: str, spec_ts: str, judge_py: str, plain_py: str, builder_py: str, poster_py: str
) -> list[str]:
    """Check the KAN-279 navigation caps and wiring line up across the TypeScript and Python sources.

    TypeScript collects at most ``MAX_NAV_ITEMS`` items per side and the judge accepts exactly that many; the
    judge shows at most ``MAX_SHOWN_NAV`` entries and the plain layer's ``MAX_NAV_SHOWN`` accepts exactly that
    many. The spec must run the click-through as its own test, with its own file, clear the design's saved state
    before each restore, and treat an unavailable design as no data rather than a failure.

    Args:
        measure_ts: The text of ``design_measure.ts``.
        spec_ts: The text of ``design_compare.spec.ts``.
        judge_py: The text of ``design_compare.py``.
        plain_py: The text of ``design_plain.py``.
        builder_py: The text of ``design_compare_report.py``.
        poster_py: The text of ``pr_feedback.py``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems = []
    caps = {
        "design_measure.ts MAX_NAV_ITEMS": re.search(r"export const MAX_NAV_ITEMS = (\d+);", measure_ts),
        "design_compare.py MAX_NAV_ITEMS": re.search(r"^MAX_NAV_ITEMS = (\d+)$", judge_py, re.M),
    }
    shown = {
        "design_compare.py MAX_SHOWN_NAV": re.search(r"^MAX_SHOWN_NAV = (\d+)$", judge_py, re.M),
        "design_plain.py MAX_NAV_SHOWN": re.search(r"^MAX_NAV_SHOWN = (\d+)$", plain_py, re.M),
    }
    for group in (caps, shown):
        for what, found in group.items():
            if found is None:
                problems.append(f"{what} is missing")
        values = {name: int(match[1]) for name, match in group.items() if match}
        if len(set(values.values())) > 1:
            detail = ", ".join(f"{name} holds {value}" for name, value in sorted(values.items()))
            problems.append(f"the navigation caps must be equal everywhere: {detail}")
    if "cap: MAX_NAV_ITEMS" not in measure_ts or "maxLen: MAX_TEXT_LEN" not in measure_ts:
        problems.append("the page collector must pass the named constants into the page, not inline literals")
    if "export async function collectDesignNavigation(" not in measure_ts:
        problems.append("design_measure.ts must define collectDesignNavigation")
    if "where the clicks lead`" not in spec_ts:
        problems.append("the spec must run the click-through as its own test")
    if "collectPageNavigation(page)" not in spec_ts or "collectDesignNavigation(designTab" not in spec_ts:
        problems.append("the spec must collect both sides' navigation")
    if "window.localStorage.clear()" not in spec_ts:
        problems.append("the spec must clear the design's saved state before each restore")
    if "NavigationUnavailable" not in spec_ts or "navigation-unavailable" not in spec_ts:
        problems.append("the spec must record an unavailable design as no data")
    if 'const NAV_PROJECT = "chromium-desktop";' not in spec_ts or "project !== NAV_PROJECT" not in spec_ts:
        problems.append("the click-through must run on Chromium only, to keep the job inside its time limit")
    if 'request.method() !== "GET"' not in spec_ts:
        problems.append("the spec must watch the real page for requests that are not reads")
    if "part.navigation = " not in spec_ts or ".nav.json" not in spec_ts:
        problems.append("the merge must attach the navigation file to the screen's measurement")
    if "def _navigation_record" not in judge_py or "def navigation_context" not in judge_py:
        problems.append("the judge must build the navigation record and its landing table")
    if "def parse_navigation" not in plain_py:
        problems.append("the plain-language layer must parse the navigation record")
    if 'dp.parse_navigation(raw.get("navigation"))' not in builder_py or "_navigation_html(" not in builder_py:
        problems.append("the builder must parse and show the navigation record")
    if 'dp.parse_navigation(screen.get("navigation"))' not in poster_py or "dp.nav_sentence_line(" not in poster_py:
        problems.append("the poster must parse the navigation record and word its count line through the plain layer")
    return problems


def test_the_navigation_names_and_caps_line_up_everywhere():
    """The navigation caps and wiring line up across the TypeScript, the spec, the judge and the readers."""
    assert navigation_problems(MEASURE_TS, SPEC_TS, JUDGE_PY, PLAIN_PY, BUILDER_PY, POSTER_PY) == []


@pytest.mark.parametrize(
    ("label", "which", "old", "new", "expected"),
    [
        (
            "the measure cap moves",
            "measure",
            "export const MAX_NAV_ITEMS = 60;",
            "export const MAX_NAV_ITEMS = 50;",
            "MAX_NAV_ITEMS holds",
        ),
        ("the judge cap moves", "judge", "MAX_NAV_ITEMS = 60", "MAX_NAV_ITEMS = 70", "MAX_NAV_ITEMS holds"),
        ("the judge cap is gone", "judge", "MAX_NAV_ITEMS = 60\n", "", "design_compare.py MAX_NAV_ITEMS is missing"),
        ("the shown cap moves in judge", "judge", "MAX_SHOWN_NAV = 60", "MAX_SHOWN_NAV = 30", "MAX_SHOWN_NAV holds"),
        ("the shown cap moves in plain", "plain", "MAX_NAV_SHOWN = 60", "MAX_NAV_SHOWN = 50", "MAX_NAV_SHOWN holds"),
        ("the shown cap is gone", "plain", "MAX_NAV_SHOWN = 60\n", "", "design_plain.py MAX_NAV_SHOWN is missing"),
        ("the page collector constant is inlined", "measure", "cap: MAX_NAV_ITEMS", "cap: 60", "named constants"),
        (
            "the design collector is renamed",
            "measure",
            "export async function collectDesignNavigation(",
            "export async function collectDesignNav(",
            "must define collectDesignNavigation",
        ),
        ("the spec drops the click-through test", "spec", "where the clicks lead`", "x`", "its own test"),
        ("the spec stops reading the page", "spec", "collectPageNavigation(page)", "null", "both sides"),
        ("the spec stops clearing saved state", "spec", "window.localStorage.clear()", "0", "saved state"),
        ("the spec stops tolerating an unavailable design", "spec", "navigation-unavailable", "x", "no data"),
        ("the spec stops watching requests", "spec", 'request.method() !== "GET"', "false", "not reads"),
        ("the click-through runs on every engine", "spec", "project !== NAV_PROJECT", "false", "Chromium only"),
        (
            "the click-through moves engine",
            "spec",
            'NAV_PROJECT = "chromium-desktop"',
            'NAV_PROJECT = "x"',
            "Chromium only",
        ),
        ("the merge stops attaching the file", "spec", "part.navigation = ", "part.nav = ", "attach the navigation"),
        ("the judge record is renamed", "judge", "def _navigation_record", "def _nav_record", "build the navigation"),
        ("the plain parser is renamed", "plain", "def parse_navigation", "def parse_navigatio", "must parse the nav"),
        (
            "the builder stops parsing navigation",
            "builder",
            'dp.parse_navigation(raw.get("navigation"))',
            "dp.parse_navigation(None)",
            "parse and show",
        ),
        ("the poster words the line itself", "poster", "dp.nav_sentence_line(", "str(", "through the plain layer"),
    ],
)
def test_a_navigation_disagreement_is_reported(label, which, old, new, expected):
    """Each drift in a name, a cap or a wiring step is reported."""
    sources = {
        "measure": MEASURE_TS,
        "spec": SPEC_TS,
        "judge": JUDGE_PY,
        "plain": PLAIN_PY,
        "builder": BUILDER_PY,
        "poster": POSTER_PY,
    }
    assert old in sources[which], label
    sources[which] = sources[which].replace(old, new)
    problems = navigation_problems(
        sources["measure"], sources["spec"], sources["judge"], sources["plain"], sources["builder"], sources["poster"]
    )
    assert any(expected in p for p in problems), label
