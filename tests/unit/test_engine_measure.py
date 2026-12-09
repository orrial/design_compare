"""Unit tests for the engine's measuring stage (DC-13, M3b).

Each test proves one behaviour of ``engine/measure.py`` on a synthetic
project built in a temporary directory: the plan build (per-browser
plans, render manifests, storage states, resolved viewports, title
uniqueness across canvases) and its loud pre-app failures, the old-file
clearing, the child spawn (missing Node, missing ``node_modules``,
non-zero exit, budget overrun, output tail) against a fake child, and
the one-file-per-browser verification. Traces to the ACs in
``.requirements/20261129T215540Z_m3b_measuring_spec/REQUIREMENTS.md``
(AC-5..AC-7).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"

#: The smallest screen map the judge accepts, with the marked screen the
#: generator's bundle actually carries (its pages are "Alpha screen" and
#: "Beta screen").
_MAP = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [
        {
            "title": "Alpha screen",
            "marked": True,
            "route": "/alpha",
            "origin": "seeded",
            "persona": "active",
            "ready": "#main h1",
            "prepare": [],
            "fonts_required": ['400 14px "Some Face"'],
            "regions": [{"name": "a", "label": "A", "design": "#a", "app": "#a"}],
        },
        {"title": "Beta screen", "marked": False},
    ],
}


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
    """Load the engine modules whose bare imports need the engine folder on the path.

    Returns:
        The ``(measure, run)`` module pair.
    """
    sys.path.insert(0, str(_ENGINE))
    try:
        measure = _load("measure_under_test", _ENGINE / "measure.py")
        run = _load("run_for_measure", _ENGINE / "run.py")
    finally:
        sys.path.pop(0)
    return measure, run


MEASURE, RUN = _load_measure()
CFG = RUN.config
BG = _load("bundle_generator_measure", _ROOT / "tests" / "bundle_generator.py")
MUTATE = _load("mutate_bundle_measure", _ROOT / "tests" / "mutate_bundle.py")


def _make_project(folder: Path, *, map_body: dict | None = None, canvases: tuple[str, ...] = ("canvas-a",)) -> Path:
    """Build a valid project tree whose map marks one generator screen.

    Args:
        folder: The directory to build the project in (it becomes the project root).
        map_body: The map content; ``_MAP`` when omitted.
        canvases: The canvas folders to create, each holding a generator-built bundle.

    Returns:
        The project root.
    """
    for canvas in canvases:
        export = folder / "export" / canvas
        export.mkdir(parents=True)
        (export / "canvas.html").write_text(BG.build_bundle(), encoding="utf-8")
    (folder / "login-states").mkdir()
    (folder / "login-states" / "active.json").write_text("{}", encoding="utf-8")
    (folder / "map.json").write_text(json.dumps(_MAP if map_body is None else map_body), encoding="utf-8")
    (folder / "routes.json").write_text('["/alpha"]', encoding="utf-8")
    (folder / "personas.json").write_text('["active"]', encoding="utf-8")
    (folder / "fonts").mkdir()
    (folder / CFG.CONFIG_FILENAME).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "design_export_path": "export",
                "map_path": "map.json",
                "route_manifest_path": "routes.json",
                "persona_list_path": "personas.json",
                "app_start_command": "app",
                "app_origin": "http://127.0.0.1:8000",
                "login_storage_state_paths": {"active": "login-states/active.json"},
                "font_source": "fonts",
                "browser_projects": ["chromium"],
            }
        ),
        encoding="utf-8",
    )
    return folder


def _prepared(project: Path) -> ModuleType:
    """Build a project and run the stage's prepare half on it.

    Args:
        project: The project root.

    Returns:
        The prepared plans (the caller cleans them up).
    """
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    return MEASURE.prepare(cfg)


def _planted_engine(folder: Path) -> Path:
    """Plant an engine folder whose installed browser dependencies exist.

    Args:
        folder: The directory to build the engine folder in.

    Returns:
        The fake engine folder, with a stand-in cli.js where the stage looks
        for it (the real install is absent in CI's Python-only job).
    """
    cli = folder / "node_modules" / "@playwright" / "test" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// stand-in", encoding="utf-8")
    return folder


@pytest.fixture
def with_node(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put a Node stand-in on the toolchain probe, so child-logic tests need no real Node.

    Args:
        monkeypatch: The patching fixture.
    """
    monkeypatch.setattr(MEASURE.shutil, "which", lambda name: "node-exe")


def test_prepare_builds_one_plan_per_browser_with_the_screen_resolved(tmp_path: Path) -> None:
    """The plans carry the browser's name, the app origin, and the screen with its manifest and login state."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        assert sorted(prepared.plans) == ["chromium"]
        plan = prepared.plans["chromium"]
        assert plan["schema_version"] == 1
        assert plan["browser"] == "chromium"
        assert plan["app_origin"] == "http://127.0.0.1:8000"
        assert plan["viewport"] == {"width": 1280, "height": 720}
        assert plan["font_source"] != str(project / "fonts") and Path(plan["font_source"]).is_dir()
        [screen] = plan["screens"]
        assert screen["title"] == "Alpha screen"
        assert screen["origin"] == "seeded"
        assert screen["storage_state"] != str(project / "login-states" / "active.json")
        manifest = json.loads(Path(screen["manifest"]).read_text(encoding="utf-8"))
        assert manifest["title"] == "Alpha screen"
    finally:
        prepared.cleanup()


def test_the_plan_reads_staged_copies_of_the_login_state_and_fonts(tmp_path: Path) -> None:
    """Prepare stages the persona's login state and the fonts into the plan folder, away from the project's originals."""
    project = _make_project(tmp_path / "project")
    prepared = _prepared(project)
    try:
        plan = prepared.plans["chromium"]
        plan_root = Path(plan["font_source"]).parent
        fonts = Path(plan["font_source"])
        state = Path(plan["screens"][0]["storage_state"])
        # Neither input names the project anymore: the measuring child reads
        # copies that survive whatever the app does to the originals mid-run.
        assert fonts != project / "fonts" and fonts.is_dir()
        assert state != project / "login-states" / "active.json"
        assert {p.name for p in fonts.iterdir()} == {p.name for p in (project / "fonts").iterdir()}
        assert state.read_text(encoding="utf-8") == (project / "login-states" / "active.json").read_text(encoding="utf-8")
        # Everything staged lives inside the plan's own folder.
        assert fonts.is_relative_to(plan_root) and state.is_relative_to(plan_root)
    finally:
        prepared.cleanup()


def test_refresh_login_states_copies_current_project_state_files_into_staged_copies(tmp_path: Path) -> None:
    """refresh_login_states() re-copies the source files so an app that mints them at startup is handled (DC-41)."""
    project = _make_project(tmp_path / "project")
    prepared = _prepared(project)
    try:
        # Simulate the app rewriting the login state file after startup.
        (project / "login-states" / "active.json").write_text('{"minted": true}', encoding="utf-8")
        prepared.refresh_login_states()
        staged = Path(prepared.plans["chromium"]["screens"][0]["storage_state"])
        assert staged.read_text(encoding="utf-8") == '{"minted": true}'
    finally:
        prepared.cleanup()


def test_the_plan_carries_the_canvas_token_block(tmp_path: Path) -> None:
    """Each screen's plan entry holds its own canvas's ds-vars text, the token check's source (DC-19)."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        [screen] = prepared.plans["chromium"]["screens"]
        assert screen["tokens_css"] == ":root { --surface: #f4f4f4; }"
    finally:
        prepared.cleanup()


def test_the_plan_carries_the_declared_design_file(tmp_path: Path) -> None:
    """A declared design_file rides in the screen entry untouched (DC-35); the judge consumes it, not the browser."""
    body = copy.deepcopy(_MAP)
    body["screens"][0]["design_file"] = "Alpha.dc.html"
    project = _make_project(tmp_path, map_body=body)
    prepared = _prepared(project)
    try:
        [screen] = prepared.plans["chromium"]["screens"]
        assert screen["design_file"] == "Alpha.dc.html"
    finally:
        prepared.cleanup()


def test_each_screen_gets_its_own_canvas_token_block(tmp_path: Path) -> None:
    """With two canvases a screen is checked against the block of the canvas that holds it (E-4)."""
    gamma = {**_MAP["screens"][0], "title": "Gamma screen"}
    map_body = {**_MAP, "screens": [*_MAP["screens"], gamma, {"title": "Delta screen", "marked": False}]}
    project = _make_project(tmp_path, map_body=map_body, canvases=("canvas-a", "canvas-b"))
    html = BG.build_bundle()
    for index, (old, new) in enumerate((("Alpha screen", "Gamma screen"), ("Beta screen", "Delta screen"))):
        html = MUTATE._encode_page(html, index, MUTATE._decode_page(html, index).replace(old, new))
        html = MUTATE._mutate_markup(html, index, lambda markup: markup.replace("#f4f4f4", "#010203"))
    (project / "export" / "canvas-b" / "canvas.html").write_text(html, encoding="utf-8")
    prepared = _prepared(project)
    try:
        blocks = {screen["title"]: screen["tokens_css"] for screen in prepared.plans["chromium"]["screens"]}
        assert blocks == {
            "Alpha screen": ":root { --surface: #f4f4f4; }",
            "Gamma screen": ":root { --surface: #010203; }",
        }
    finally:
        prepared.cleanup()


def test_a_canvas_without_a_token_block_adds_no_tokens_key(tmp_path: Path) -> None:
    """No block is data, not a failure: the plan simply carries no token source (R-E1)."""
    project = _make_project(tmp_path)
    bundle = project / "export" / "canvas-a" / "canvas.html"
    bundle.write_text(MUTATE.remove_ds_vars_all(bundle.read_text(encoding="utf-8")), encoding="utf-8")
    prepared = _prepared(project)
    try:
        [screen] = prepared.plans["chromium"]["screens"]
        assert "tokens_css" not in screen
    finally:
        prepared.cleanup()


def test_a_screen_viewport_overrides_the_project_default(tmp_path: Path) -> None:
    """A screen with its own viewport is measured at it."""
    map_body = {**_MAP, "screens": [{**_MAP["screens"][0], "viewport": {"width": 390, "height": 844}}, _MAP["screens"][1]]}
    project = _make_project(tmp_path, map_body=map_body)
    prepared = _prepared(project)
    try:
        assert prepared.plans["chromium"]["screens"][0]["viewport"] == {"width": 390, "height": 844}
    finally:
        prepared.cleanup()


def test_a_persona_without_a_login_state_fails_before_any_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """A seeded screen whose persona has no storage-state file fails naming both."""
    project = _make_project(tmp_path)
    config = json.loads((project / CFG.CONFIG_FILENAME).read_text(encoding="utf-8"))
    config["login_storage_state_paths"] = {}
    (project / CFG.CONFIG_FILENAME).write_text(json.dumps(config), encoding="utf-8")

    def fail(message: str) -> None:
        """Guard against a child ever being spawned by the broken prepare.

        Args:
            message: The failure reason, unused.
        """
        raise AssertionError(f"a child was spawned: {message}")

    monkeypatch.setattr(MEASURE, "_run_child", fail)
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    with pytest.raises(MEASURE.MeasureError, match="active"):
        MEASURE.prepare(cfg)


def test_a_marked_title_on_two_canvases_fails_naming_both(tmp_path: Path) -> None:
    """Two canvases carrying one title cannot both be the screen's design."""
    project = _make_project(tmp_path, canvases=("canvas-a", "canvas-b"))
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    with pytest.raises(MEASURE.MeasureError, match="Alpha screen.*canvas-a.*canvas-b"):
        MEASURE.prepare(cfg)


def test_a_marked_title_on_no_canvas_fails_naming_it(tmp_path: Path) -> None:
    """A marked screen whose title no bundle carries fails naming the title."""
    map_body = {**_MAP, "screens": [{**_MAP["screens"][0], "title": "Ghost screen"}, _MAP["screens"][1]]}
    project = _make_project(tmp_path, map_body=map_body)
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    with pytest.raises(MEASURE.MeasureError, match="Ghost screen"):
        MEASURE.prepare(cfg)


def test_a_malformed_screen_viewport_fails_the_plan(tmp_path: Path) -> None:
    """The plan build refuses a screen viewport the map contract would refuse (the run-time guard)."""
    map_body = {**_MAP, "screens": [{**_MAP["screens"][0], "viewport": {"width": 100}}, _MAP["screens"][1]]}
    project = _make_project(tmp_path, map_body=map_body)
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    with pytest.raises(MEASURE.MeasureError, match="viewport"):
        MEASURE.prepare(cfg)


def test_prepare_clears_nothing_and_measure_clears_old_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """Old ``*.measure.json`` files are removed before the child runs; a judge report is never touched."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        measure_dir = tmp_path / "run" / "measure"
        measure_dir.mkdir(parents=True)
        # A stale measurement from an earlier run, a stale picture its
        # report once showed, and a judge report that belongs to the
        # output folder, never this one.
        (measure_dir / "chromium.measure.json").write_text("STALE", encoding="utf-8")
        (measure_dir / "chromium-gone-picture.png").write_bytes(b"STALE PNG")
        # A stale token record would report another run's drift (DC-19).
        (measure_dir / "chromium.tokens.json").write_text("STALE", encoding="utf-8")
        (measure_dir / "chromium.fidelity.json").write_text("{}", encoding="utf-8")
        seen: dict[str, str] = {}

        def fake_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Record the environment and write the measurement, like a green child.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                An exit code of 0 and no output.
            """
            seen["plan"] = env["DC_MEASURE_PLAN"]
            (measure_dir / "chromium.measure.json").write_text("{}", encoding="utf-8")
            return 0, ""

        monkeypatch.setattr(MEASURE, "_run_child", fake_child)
        MEASURE.measure(prepared, measure_dir, engine_dir=_planted_engine(tmp_path / "engine"))
        # The stale content is gone, replaced by the child's file; the stale
        # picture is gone with it; the judge report is untouched.
        assert (measure_dir / "chromium.measure.json").read_text(encoding="utf-8") == "{}"
        assert not (measure_dir / "chromium-gone-picture.png").exists()
        # The child here writes none, and the stage does not require one: tokens are advisory.
        assert not (measure_dir / "chromium.tokens.json").exists()
        assert (measure_dir / "chromium.fidelity.json").read_text(encoding="utf-8") == "{}"
        plan = json.loads(Path(seen["plan"]).read_text(encoding="utf-8"))
        assert plan["out_dir"] == str(measure_dir)
    finally:
        prepared.cleanup()


def test_a_missing_node_fails_naming_the_fix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without Node on PATH the stage fails naming the install."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        monkeypatch.setattr(MEASURE.shutil, "which", lambda name: None)
        with pytest.raises(MEASURE.MeasureError, match="Node"):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
    finally:
        prepared.cleanup()


def test_missing_node_modules_fail_naming_the_fix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """Without the engine's installed browser dependencies the stage fails naming ``npm ci``."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        planted = tmp_path / "engine"
        planted.mkdir()
        monkeypatch.setattr(MEASURE.shutil, "which", lambda name: "node-exe")
        with pytest.raises(MEASURE.MeasureError, match="npm ci"):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=planted)
    finally:
        prepared.cleanup()


def test_a_failing_child_fails_with_its_output_tail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """A child that exits non-zero fails the run quoting its last output."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:

        def failing_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Stand in for a child that measured nothing and said why.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                Exit code 3 and a two-line output.
            """
            return 3, "stale selector\nsecond line"

        monkeypatch.setattr(MEASURE, "_run_child", failing_child)
        with pytest.raises(MEASURE.MeasureError, match="stale selector") as excinfo:
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
        assert "second line" in str(excinfo.value)
    finally:
        prepared.cleanup()


def test_a_child_without_its_budget_is_killed_and_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """A child that overruns its budget is reported killed and fails the run."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:

        def hung_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int | None, str]:
            """Stand in for a hung child the runner killed.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                No exit code (killed) and no output.
            """
            return None, ""

        monkeypatch.setattr(MEASURE, "_run_child", hung_child)
        with pytest.raises(MEASURE.MeasureError, match="budget"):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
    finally:
        prepared.cleanup()


def test_the_child_budget_scales_with_the_screen_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """The budget handed to the child is the per-screen constant times the screens, plus the startup allowance."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        seen: dict[str, float] = {}

        def spying_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Record the budget and stop the run with the usual failure, for the assertion.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                Exit code 1, so the run fails after the budget was seen.
            """
            seen["timeout"] = timeout
            return 1, ""

        monkeypatch.setattr(MEASURE, "_run_child", spying_child)
        with pytest.raises(MEASURE.MeasureError):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
        assert seen["timeout"] == MEASURE.SCREEN_BUDGET_SECONDS * 1 + MEASURE.STARTUP_BUDGET_SECONDS
    finally:
        prepared.cleanup()


def test_a_browser_without_its_file_after_a_green_child_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """A configured browser with no measurement file fails the run even when the child exited 0."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:

        def green_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Stand in for a child that wrote nothing and exited 0.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                Exit code 0 and no output.
            """
            return 0, ""

        monkeypatch.setattr(MEASURE, "_run_child", green_child)
        with pytest.raises(MEASURE.MeasureError, match="chromium"):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
    finally:
        prepared.cleanup()


def test_a_green_run_leaves_one_file_per_browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """The verification passes when every configured browser has its file."""
    public_screen = {**_MAP["screens"][0], "origin": "public"}
    public_screen.pop("persona", None)
    map_body = {
        "schema": 2,
        "defaults": {"layout_px": 8, "delta_e": 3.0},
        "never_compared": [],
        "screens": [public_screen, _MAP["screens"][1]],
    }
    project = _make_project(tmp_path, map_body=map_body)
    config = json.loads((project / CFG.CONFIG_FILENAME).read_text(encoding="utf-8"))
    config["browser_projects"] = ["chromium"]
    (project / CFG.CONFIG_FILENAME).write_text(json.dumps(config), encoding="utf-8")
    prepared = _prepared(project)
    try:
        measure_dir = tmp_path / "measure"
        measure_dir.mkdir()

        def writing_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Stand in for a child that wrote its browser's measurement file.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                Exit code 0 and no output.
            """
            plan = json.loads(Path(env["DC_MEASURE_PLAN"]).read_text(encoding="utf-8"))
            (measure_dir / f"{plan['browser']}.measure.json").write_text("{}", encoding="utf-8")
            return 0, ""

        monkeypatch.setattr(MEASURE, "_run_child", writing_child)
        MEASURE.measure(prepared, measure_dir, engine_dir=_planted_engine(tmp_path / "engine"))
        assert (measure_dir / "chromium.measure.json").is_file()
    finally:
        prepared.cleanup()


def test_the_real_child_kills_a_hung_process(tmp_path: Path) -> None:
    """``_run_child`` kills a process that outlives its budget and reports it as killed."""
    command = [sys.executable, "-c", "import time; time.sleep(60)"]
    code, tail = MEASURE._run_child(command, tmp_path, {}, timeout=1.0)
    assert code is None
    assert "killed" in tail


def test_the_real_child_quotes_a_failing_process_output(tmp_path: Path) -> None:
    """``_run_child`` returns a non-zero code with the child's output."""
    command = [sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"]
    code, tail = MEASURE._run_child(command, tmp_path, {}, timeout=60.0)
    assert code == 3
    assert "boom" in tail


def test_the_child_command_runs_the_playwright_spec_for_the_browser(with_node: None) -> None:
    """The command line is Node, the pinned CLI, the measuring spec, and the browser's project."""
    command = MEASURE._child_command(_ENGINE, "chromium")
    assert command == [
        "node-exe",
        str(_ENGINE / "node_modules" / "@playwright" / "test" / "cli.js"),
        "test",
        "measure.spec.ts",
        "--project=chromium",
    ]


def test_the_plan_reaches_the_child_through_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_node: None) -> None:
    """The plan file travels by ``DC_MEASURE_PLAN``, and its JSON carries the origin."""
    project = _make_project(tmp_path)
    prepared = _prepared(project)
    try:
        seen: dict[str, str] = {}

        def spying_child(command: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
            """Record the environment and fail the run, for the assertion.

            Args:
                command: The child command line.
                cwd: The child's working directory.
                env: The child's environment.
                timeout: The child's budget.

            Returns:
                Exit code 1, so the run fails after the environment was seen.
            """
            seen.update(env)
            return 1, ""

        monkeypatch.setattr(MEASURE, "_run_child", spying_child)
        with pytest.raises(MEASURE.MeasureError):
            MEASURE.measure(prepared, tmp_path / "measure", engine_dir=_planted_engine(tmp_path / "engine"))
        plan = json.loads(Path(seen["DC_MEASURE_PLAN"]).read_text(encoding="utf-8"))
        assert plan["app_origin"] == "http://127.0.0.1:8000"
        assert plan["screens"][0]["manifest"]
    finally:
        prepared.cleanup()
