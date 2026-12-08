"""L2 contract suite: the offline renderer's pins (DC-11, M2).

The offline renderer has two halves that meet in three places, and this
suite holds each of them. ``engine/render.py`` (Python) writes a page's
render manifest that ``engine/render.ts`` (TypeScript, Playwright) serves
the page from, so the manifest's keys must be exactly the fields the
renderer reads, at the version it understands. The renderer answers
exactly the embedded-resource UUIDs the pages' own markup references and
the Google-Fonts URLs the font source pins, and refuses everything else
naming the URL (R-B1..B3): its contract text carries every load-bearing
branch — the jsdelivr tripwire, the CORS header the cross-origin font
fetches need, the same-origin 404, the ``data:``/``blob:`` passthrough,
the ``document.fonts.load()`` discipline, the frozen clock — and every
pin has a mutation case, so contract erosion fails here with a message
that says what to change. The engine's TypeScript dependency pin must
agree with its lockfile. Last, the M2 stages join the committed sample
project's config-driven run (DC-20, M6a): from its one config file, every
page of its export gets a render manifest and its font source — the
folder the Chromium L3 spec serves too — answers the faces those pages
reference. This Python suite is the only one CI runs until M6c (DC-22).
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
TESTS = ROOT / "tests"
PACKAGE_JSON = json.loads((ENGINE / "package.json").read_text(encoding="utf-8"))
LOCK_JSON = json.loads((ENGINE / "package-lock.json").read_text(encoding="utf-8"))
FONT_URL = "https://fonts.gstatic.com/s/schibstedgrotesk/v1/example-Regular.woff2"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo script module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The script's file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RENDER = _load("render_under_contract", ENGINE / "render.py")
INGEST = _load("ingest_under_contract", ENGINE / "ingest.py")
CONFIG = _load("config_under_render_contract", ENGINE / "config.py")

# The committed sample project, loaded the way a real project is: from
# its one config file alone.
SAMPLE = CONFIG.load_config(ENGINE / "samples" / CONFIG.CONFIG_FILENAME)


# --- The renderer's contract text ------------------------------------------


def strip_ts_comments(source: str) -> str:
    """Drop a TypeScript file's comments, keeping its code and strings intact.

    A contract branch that survives only in a comment is not a contract,
    so the pins are checked against code alone. Only comments that occupy
    whole lines are dropped — a block comment opening at the start of its
    line, or a ``//`` line — because an opener inside a line can be a
    string: the renderer's route glob is literally ``"**/*"``.

    Args:
        source: The TypeScript source text.

    Returns:
        The source without its block comments and whole-line comments.
    """
    without_blocks = re.sub(r"(?m)^[ \t]*/\*[\s\S]*?\*/", "", source)
    return "\n".join(line for line in without_blocks.split("\n") if not line.lstrip().startswith("//"))


RENDER_TS_CODE = strip_ts_comments((ENGINE / "render.ts").read_text(encoding="utf-8"))


def test_the_comment_stripper_keeps_strings_and_drops_comments() -> None:
    """A ``/*`` inside a string is code; comments that occupy whole lines are not."""
    source = 'const GLOB = "**/*";\n// a comment naming document.fonts.ready\n/* block\n comment */\nanswer();\n'
    assert strip_ts_comments(source) == 'const GLOB = "**/*";\n\nanswer();\n'

# What the renderer must keep doing, as text its code has to carry.
RENDER_TS_PINS = {
    "the fake origin": r'export const DESIGN_ORIGIN = "https://design\.test";',
    "the origin guard": r"if \(parsed\.origin !== DESIGN_ORIGIN\) \{",
    "the frozen clock": r"export const FROZEN_CLOCK = Date\.UTC\(2026, 0, 1\);",
    "the frozen clock applied": r"page\.clock\.setFixedTime\(FROZEN_CLOCK\)",
    "the jsdelivr refusal branch": r'manifest\.cdn_urls\.includes\(url\)\) \{\s*return \{\s*kind: "refused",',
    "the embedded-blob-broke message": r"a live CDN fallback means embedded-blob serving broke",
    "the unpinned Google-Fonts refusal": r"no font pin answers this Google-Fonts URL",
    "the general outside refusal": r"an outside URL the renderer does not answer",
    "the shell served at the origin root": (
        r'parsed\.pathname === "/"\) \{\s*return \{\s*kind: "fulfilled",\s*'
        r'response: \{ body: manifest\.shell_html, contentType: "text/html; charset=utf-8" \}'
    ),
    "the resource-by-uuid lookup": r"candidate\.uuid === parsed\.pathname\.slice\(1\)",
    "the entry mime": (
        r'const contentType = resource\.mime === "text/javascript" \? "text/javascript; charset=utf-8" : resource\.mime;'
    ),
    "the same-origin 404 branch": r'body: "not found", contentType: "text/plain", status: 404',
    "the data:/blob: passthrough": (
        r'if \(url\.startsWith\("data:"\) \|\| url\.startsWith\("blob:"\)\) return route\.continue\(\);'
    ),
    "the refusal recording": r"blocked\.push\(answer\.refusal\);\s*return route\.abort\(\);",
    "the context-wide interception": r'await context\.route\("\*\*/\*", async \(route\) => \{',
    "the renderer's own context": r"const context = await browser\.newContext\(\{",
    "the network sink as the context's proxy": (
        r'\.\.\.options,\s*proxy: \{ server: sink\.url, bypass: "<-loopback>" \},'
    ),
    "the sink recording what reaches it": r"blocked\.push\(\{ url: target, reason: SINK_REASON \}\);",
    "the refused browser APIs": (
        r'for \(const api of \["RTCPeerConnection", "webkitRTCPeerConnection", "WebTransport"\]\) \{'
    ),
    "the API refusal applied": r"await refuseUninterceptable\(context, blocked\);",
    "the refused API throwing": r"throw new Error\(`The design renderer refuses \$\{api\}\.`\);",
    "the favicon watch switched on": r'await session\.send\("Network\.enable"\);',
    "the refused API recording": r"blocked\.push\(\{ url: target, reason: API_REASON \}\);",
    "the favicon recording": r"blocked\.push\(\{ url: request\.url, reason: FAVICON_REASON \}\);",
    "the sink closing with the context": r'context\.once\("close", \(\) => sink\.server\.close\(\)\);',
    "the WebSocket refusal": (
        r'await context\.routeWebSocket\(/\.\*/, async \(socket\) => \{\s*blocked\.push\(\{ url: socket\.url\(\), reason: "the renderer answers no WebSocket" \}\);'
    ),
    "the CORS header": r'"access-control-allow-origin": "\*"',
    "the CORS header on every fulfilled answer": r"contentType: answer\.response\.contentType,\s*headers: CORS,",
    "the fonts.load discipline": r"document\.fonts\.load\(face\)",
    "the manifest version refusal": r"if \(manifest\.schema_version !== 1\) \{\s*throw new Error\([\s\S]{0,200}?this renderer understands 1",
}

# What the renderer's code must never name: @babel/standalone gets no pin
# and no special case (R7), and no CDN URL is ever answered (R-B1).
RENDER_TS_FORBIDDEN = {
    "document.fonts.ready": r"document\.fonts\.ready",
    "document.fonts.check(": r"document\.fonts\.check\(",
    "https://unpkg.com": r"https://unpkg\.com",
    "@babel/standalone": r"@babel/standalone",
    "a jsdelivr URL literal": r'"https://cdn\.jsdelivr\.net/[^"]*"',
}

# Every way the contract text can erode: the text replaced, its
# replacement, and the pin the suite must name. One per pin, plus each
# forbidden name.
_LAST_LINE = 'throw new Error("The design layout kept changing across animation frames and never settled.");'
_404_RETURN = 'return { kind: "fulfilled", response: { body: "not found", contentType: "text/plain", status: 404 } };'
RENDER_TS_EROSIONS = [
    ("the origin loses its https", 'DESIGN_ORIGIN = "https://design.test"', 'DESIGN_ORIGIN = "http://design.test"', "render.ts lost the fake origin"),
    ("every origin is answered", "if (parsed.origin !== DESIGN_ORIGIN) {", "if (false) {", "render.ts lost the origin guard"),
    ("the clock drifts", "Date.UTC(2026, 0, 1)", "Date.now()", "render.ts lost the frozen clock"),
    ("the clock is never applied", "await page.clock.setFixedTime(FROZEN_CLOCK);", "", "render.ts lost the frozen clock applied"),
    ("the jsdelivr refusal branch is dead", "if (manifest.cdn_urls.includes(url)) {", "if (manifest.cdn_urls.includes(url) && false) {", "render.ts lost the jsdelivr refusal branch"),
    ("the embedded-blob-broke message is softened", "a live CDN fallback means embedded-blob serving broke", "an outside URL", "render.ts lost the embedded-blob-broke message"),
    ("the unpinned Google-Fonts refusal is softened", "no font pin answers this Google-Fonts URL", "an unpinned URL", "render.ts lost the unpinned Google-Fonts refusal"),
    ("the general outside refusal is softened", "an outside URL the renderer does not answer", "a URL", "render.ts lost the general outside refusal"),
    ("the shell is replaced by a synthetic document", "body: manifest.shell_html,", 'body: "<html></html>",', "render.ts lost the shell served at the origin root"),
    ("resources are matched without their uuid", "candidate.uuid === parsed.pathname.slice(1)", "candidate.uuid === parsed.pathname", "render.ts lost the resource-by-uuid lookup"),
    ("resource bytes are served without the entry mime", ": resource.mime;", ': "application/octet-stream";', "render.ts lost the entry mime"),
    ("the same-origin 404 branch is removed", _404_RETURN, 'throw new Error("unreachable");', "render.ts lost the same-origin 404 branch"),
    ("the same-origin 404 branch is commented out", _404_RETURN, "// " + _404_RETURN, "render.ts lost the same-origin 404 branch"),
    ("the data:/blob: passthrough is removed", 'if (url.startsWith("data:") || url.startsWith("blob:")) return route.continue();', "", "render.ts lost the data:/blob: passthrough"),
    ("a refusal is let through to the network", "return route.abort();", "return route.continue();", "render.ts lost the refusal recording"),
    ("interception shrinks to one tab", 'await context.route("**/*", async (route) => {', 'await page.route("**/*", async (route) => {', "render.ts lost the context-wide interception"),
    ("a WebSocket is connected through", 'blocked.push({ url: socket.url(), reason: "the renderer answers no WebSocket" });', "socket.connectToServer();", "render.ts lost the WebSocket refusal"),
    ("the caller's context is reused", "const context = await browser.newContext({", "const context = given({", "render.ts lost the renderer's own context"),
    ("loopback skips the sink", 'bypass: "<-loopback>" },', 'bypass: "localhost" },', "render.ts lost the network sink as the context's proxy"),
    ("the context loses its proxy", 'proxy: { server: sink.url, bypass: "<-loopback>" },', "", "render.ts lost the network sink as the context's proxy"),
    ("a caller can override the proxy", "...options,", "", "render.ts lost the network sink as the context's proxy"),
    ("the sink swallows what reaches it", "blocked.push({ url: target, reason: SINK_REASON });", "", "render.ts lost the sink recording what reaches it"),
    ("WebTransport stays in the page", '"webkitRTCPeerConnection", "WebTransport"]', '"webkitRTCPeerConnection"]', "render.ts lost the refused browser APIs"),
    ("the API refusal is never applied", "await refuseUninterceptable(context, blocked);", "", "render.ts lost the API refusal applied"),
    ("a refused API carries on", "throw new Error(`The design renderer refuses ${api}.`);", "", "render.ts lost the refused API throwing"),
    ("the favicon watch stays off", 'await session.send("Network.enable");', "", "render.ts lost the favicon watch switched on"),
    ("a refused API goes unrecorded", "blocked.push({ url: target, reason: API_REASON });", "", "render.ts lost the refused API recording"),
    ("an outside favicon goes unrecorded", "blocked.push({ url: request.url, reason: FAVICON_REASON });", "", "render.ts lost the favicon recording"),
    ("the sink outlives its context", 'context.once("close", () => sink.server.close());', "", "render.ts lost the sink closing with the context"),
    ("the CORS header is narrowed", '"access-control-allow-origin": "*"', '"access-control-allow-origin": "https://design.test"', "render.ts lost the CORS header"),
    ("the CORS header is dropped from the answers", "headers: CORS,", "", "render.ts lost the CORS header on every fulfilled answer"),
    ("fonts.load is replaced by document.fonts.ready", "document.fonts.load(face)", "document.fonts.ready", "render.ts lost the fonts.load discipline"),
    ("the manifest version refusal is removed", "if (manifest.schema_version !== 1) {", "if (false) {", "render.ts lost the manifest version refusal"),
    ("a babel pin is added", _LAST_LINE, _LAST_LINE + '\nconst BABEL = "https://unpkg.com/@babel/standalone@7.29.0/babel.min.js";', "render.ts names @babel/standalone"),
    ("an unpkg URL is named", _LAST_LINE, _LAST_LINE + '\nconst REACT = "https://unpkg.com/react@18.3.1/umd/react.production.min.js";', "render.ts names https://unpkg.com"),
    ("a jsdelivr URL is named", _LAST_LINE, _LAST_LINE + '\nconst REACT = "https://cdn.jsdelivr.net/npm/react@18.3.1/umd/react.production.min.js";', "render.ts names a jsdelivr URL literal"),
    ("fonts.check replaces the face verdict", _LAST_LINE, _LAST_LINE + '\nvoid document.fonts.check("16px X");', "render.ts names document.fonts.check("),
]


def check_render_ts(code: str) -> list[str]:
    """Check that the renderer's code carries every pinned branch and no forbidden name.

    Args:
        code: ``engine/render.ts`` with its comments stripped.

    Returns:
        One message per lost pin and per forbidden name; empty when the
        contract text holds.
    """
    problems = [
        f"render.ts lost {name}" for name, pattern in RENDER_TS_PINS.items() if re.search(pattern, code) is None
    ]
    problems += [
        f"render.ts names {name} — the renderer must never answer or pin it"
        for name, pattern in RENDER_TS_FORBIDDEN.items()
        if re.search(pattern, code) is not None
    ]
    return problems


def test_the_renderer_contract_text_carries_every_pin() -> None:
    """The renderer's code carries every pin and names nothing forbidden."""
    assert check_render_ts(RENDER_TS_CODE) == []


@pytest.mark.parametrize(
    ("label", "old", "new", "expected"),
    RENDER_TS_EROSIONS,
    ids=[case[0] for case in RENDER_TS_EROSIONS],
)
def test_each_render_ts_erosion_is_reported(label: str, old: str, new: str, expected: str) -> None:
    """Every way the contract text can erode is reported, naming the lost pin."""
    assert old in RENDER_TS_CODE, f"{label}: the mutation no longer applies — render.ts drifted"
    mutated = strip_ts_comments(RENDER_TS_CODE.replace(old, new))
    assert mutated != RENDER_TS_CODE, f"{label}: the mutation changed nothing"
    problems = check_render_ts(mutated)
    # A lost pin is an exact message; a forbidden name continues with its reason.
    assert expected in problems or any(problem.startswith(f"{expected} —") for problem in problems), f"{label}: {problems}"


# --- The render manifest: what the CLI writes and the renderer reads --------


SCHEMA_VERSION = 1


def renderer_fields(code: str, interface: str) -> list[str]:
    """Read the fields a TypeScript interface of the renderer declares.

    Args:
        code: The renderer's code with its comments stripped.
        interface: The interface name.

    Returns:
        The declared field names, in declaration order.
    """
    body = re.search(rf"export interface {interface} \{{([^}}]*)\}}", code)
    assert body is not None, f"render.ts no longer declares {interface}"
    return re.findall(r"^\s*(\w+):", body[1], re.MULTILINE)


def check_manifest_schema(manifest: dict, manifest_fields: list[str], resource_fields: list[str]) -> list[str]:
    """Check that a render manifest carries exactly the fields the renderer reads.

    Args:
        manifest: The manifest ``engine/render.py`` wrote.
        manifest_fields: The fields the renderer's manifest interface declares.
        resource_fields: The fields the renderer's resource interface declares.

    Returns:
        One message per key the two halves disagree on; empty when they
        line up.
    """
    problems = []
    if sorted(manifest) != sorted(manifest_fields):
        problems.append(f"the render manifest carries keys {sorted(manifest)}; the renderer reads {sorted(manifest_fields)}")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"the render manifest carries schema_version {manifest.get('schema_version')!r}; the renderer understands {SCHEMA_VERSION}")
    for resource in manifest.get("resources", []):
        if sorted(resource) != sorted(resource_fields):
            problems.append(f"a render-manifest resource carries keys {sorted(resource)}; the renderer reads {sorted(resource_fields)}")
            break
    return problems


@pytest.fixture(scope="module")
def cli_manifest(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Build the render fixture once and read the CLI-written manifest of page one.

    Args:
        tmp_path_factory: pytest's temp-directory factory.

    Returns:
        The parsed ``page-1.json``.
    """
    out = tmp_path_factory.mktemp("render-manifest")
    subprocess.run(
        [sys.executable, str(TESTS / "build_render_fixture.py"), str(out / "bundle.html"), str(out / "manifests")],
        check=True,
        capture_output=True,
        cwd=ROOT,
    )
    return json.loads((out / "manifests" / "page-1.json").read_text(encoding="utf-8"))


def test_the_cli_manifest_is_exactly_what_the_renderer_reads(cli_manifest: dict[str, Any]) -> None:
    """The manifest the CLI writes carries exactly the fields the renderer's interfaces declare (R1)."""
    assert check_manifest_schema(
        cli_manifest, renderer_fields(RENDER_TS_CODE, "RenderManifest"), renderer_fields(RENDER_TS_CODE, "ManifestResource")
    ) == []


def _renamed(mapping: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """Copy a mapping with one key renamed, keeping the key order.

    Args:
        mapping: The mapping to copy.
        old: The key to rename.
        new: Its new name.

    Returns:
        The renamed copy.
    """
    return {new if key == old else key: value for key, value in mapping.items()}


MANIFEST_DRIFTS = [
    ("the CLI renames a manifest key", lambda m, c: (_renamed(m, "shell_html", "shellHtml"), c), "the render manifest carries keys"),
    ("the CLI adds a manifest key", lambda m, c: ({**m, "extra": 1}, c), "the render manifest carries keys"),
    (
        "a resource drops its mime",
        lambda m, c: ({**m, "resources": [{k: v for k, v in r.items() if k != "mime"} for r in m["resources"]]}, c),
        "a render-manifest resource carries keys",
    ),
    ("the CLI writes another schema version", lambda m, c: ({**m, "schema_version": 2}, c), "carries schema_version 2; the renderer understands 1"),
    ("the renderer renames a field it reads", lambda m, c: (m, c.replace("cdn_urls: string[];", "cdnUrls: string[];")), "the render manifest carries keys"),
]


@pytest.mark.parametrize(("label", "drift", "expected"), MANIFEST_DRIFTS, ids=[case[0] for case in MANIFEST_DRIFTS])
def test_each_manifest_schema_drift_is_reported(
    cli_manifest: dict[str, Any], label: str, drift: Any, expected: str
) -> None:
    """A key either half renames, adds or drops, or a version bump, is reported."""
    manifest, code = drift(json.loads(json.dumps(cli_manifest)), RENDER_TS_CODE)
    assert (manifest, code) != (cli_manifest, RENDER_TS_CODE), f"{label}: the mutation changed nothing"
    problems = check_manifest_schema(
        manifest, renderer_fields(code, "RenderManifest"), renderer_fields(code, "ManifestResource")
    )
    assert any(expected in problem for problem in problems), f"{label}: {problems}"


# --- The TypeScript dependency pin -----------------------------------------


def check_dependency_pins(package: dict, lock: dict) -> list[str]:
    """Check that the engine's Playwright pin agrees with its lockfile.

    Args:
        package: The parsed ``engine/package.json``.
        lock: The parsed ``engine/package-lock.json``.

    Returns:
        One message per disagreement; empty when everything lines up.
    """
    problems = []
    pinned = package.get("devDependencies", {}).get("@playwright/test")
    if pinned is None or re.fullmatch(r"\d+\.\d+\.\d+", pinned) is None:
        problems.append(f"engine/package.json must pin @playwright/test to an exact version, found {pinned!r}")
    locked = lock.get("packages", {}).get("node_modules/@playwright/test", {}).get("version")
    if locked != pinned:
        problems.append(f"@playwright/test: engine/package.json pins {pinned}, engine/package-lock.json holds {locked}")
    return problems


def test_the_dependency_pins_line_up() -> None:
    """The engine's Playwright pin agrees with its lockfile."""
    assert check_dependency_pins(PACKAGE_JSON, LOCK_JSON) == []


@pytest.mark.parametrize(
    ("label", "package", "expected"),
    [
        ("package.json uses a range", {"devDependencies": {"@playwright/test": "^1.64.0"}}, "must pin @playwright/test to an exact version, found '^1.64.0'"),
        ("package.json moves the pin", {"devDependencies": {"@playwright/test": "1.63.0"}}, "package.json pins 1.63.0, engine/package-lock.json holds 1.64.0"),
        ("package.json drops the dependency", {"devDependencies": {}}, "must pin @playwright/test to an exact version, found None"),
    ],
)
def test_each_package_pin_disagreement_is_reported(label: str, package: dict, expected: str) -> None:
    """A package.json pin the lockfile does not hold is reported naming both."""
    problems = check_dependency_pins(package, LOCK_JSON)
    assert any(expected in problem for problem in problems), f"{label}: {problems}"


def test_a_lock_file_that_drifts_from_the_pin_is_reported() -> None:
    """A lock file that drifts from the pin is reported."""
    lock = json.loads(json.dumps(LOCK_JSON))
    lock["packages"]["node_modules/@playwright/test"]["version"] = "1.63.0"
    problems = check_dependency_pins(PACKAGE_JSON, lock)
    assert any("engine/package-lock.json holds 1.63.0" in problem for problem in problems)


# --- The sample project: render manifests and the URL↔family contract -------


def sample_pages() -> list[tuple[Any, Any]]:
    """Unpack every canvas of the sample project the config names.

    Returns:
        One ``(unpack, page)`` pair per page, canvas by canvas.
    """
    pairs = []
    for canvas in SAMPLE.canvases:
        unpacked = INGEST.ingest(canvas.bundle.read_text(encoding="utf-8"), source=canvas.name)
        pairs += [(unpacked, page) for page in unpacked.pages]
    return pairs


def sample_font_css() -> str:
    """Read the sample project's committed ``fonts.css``.

    Returns:
        The stylesheet text.
    """
    return (SAMPLE.font_source_dir / "fonts.css").read_text(encoding="utf-8")


def font_source_problems(css: str) -> list[str]:
    """Judge a font source against the faces the sample project's pages reference.

    Args:
        css: The font source's ``fonts.css`` text — the committed file,
            or an edited copy.

    Returns:
        The contract's problem list (empty when the contract holds).
    """
    page_pins = [pin for _, page in sample_pages() for pin in RENDER.page_font_pins(page.markup)]
    # With no face to answer the contract would hold vacuously.
    assert page_pins, "the sample project's pages reference no Google-Fonts face"
    return RENDER.font_source_problems(RENDER.font_pins(css), SAMPLE.font_source_dir / "files", page_pins)


def test_the_sample_project_renders_every_page_from_its_config() -> None:
    """Every sample page gets a render manifest the renderer can read (R1)."""
    pairs = sample_pages()
    assert [page.title for _, page in pairs] == ["Alpha screen", "Beta screen"]
    for unpacked, page in pairs:
        manifest = RENDER.render_manifest(unpacked, page.title)
        assert check_manifest_schema(
            manifest, renderer_fields(RENDER_TS_CODE, "RenderManifest"), renderer_fields(RENDER_TS_CODE, "ManifestResource")
        ) == []


def test_the_sample_font_source_answers_every_sample_page() -> None:
    """The committed font source pins every face the sample pages reference, file present (R6).

    CI never renders a page before M6c, so this is what turns a renamed
    woff2 or an edited pin in the committed source into a red check.
    """
    assert font_source_problems(sample_font_css()) == []


FONT_SOURCE_EDITS = [
    ("a pin's URL is edited", "/v1/example-Regular", "/v2/example-Regular", (FONT_URL, "no font pin answers it")),
    (
        "a pin's family is edited",
        "Schibsted Grotesk",
        "Some Other Sans",
        ("says family 'Some Other Sans'", "the pages' face says 'Schibsted Grotesk'"),
    ),
]


@pytest.mark.parametrize(("label", "old", "new", "expected"), FONT_SOURCE_EDITS, ids=[case[0] for case in FONT_SOURCE_EDITS])
def test_each_sample_font_pin_edit_fails_the_contract(label: str, old: str, new: str, expected: tuple[str, ...]) -> None:
    """An edited pin URL or family in the font source fails naming the breakage (R-B3)."""
    committed = sample_font_css()
    css = committed.replace(old, new)
    assert css != committed, f"{label}: the edit no longer applies — fonts.css drifted"
    problems = font_source_problems(css)
    assert any(all(part in problem for part in expected) for problem in problems), f"{label}: {problems}"
