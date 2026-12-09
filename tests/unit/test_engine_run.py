"""Unit tests for the engine's config-driven run command (DC-21, DC-13).

Each test proves one behaviour of ``engine/run.py`` on a synthetic
project built in a temporary directory: the readiness gate (an app that
exits instead of answering is named together with its exit code and
output; an app that answers at the config's address passes, and no test
depends on timing or ports — the probe is injectable), the
process-tree stop, the measuring plan built before the app starts, and
the run sequence — config, plan, app, stages, measure, stop — in its
success case and its loud failure cases (absent config, missing map,
missing export, app that does not start, app that does not stay up,
failing stage or measuring stage, app that cannot be stopped), followed
by the judge stage on the stopped run. The measuring stage's own
behaviour is proven in ``test_engine_measure.py``; these tests stand in
for it. Traces to G4 in
``.requirements/20261127T194324Z_m6b_reusable_workflow/REQUIREMENTS.md``
and AC-2/AC-5/AC-7 in
``.requirements/20261129T215540Z_m3b_measuring_spec/REQUIREMENTS.md``.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"

#: A stand-in app: records its process id, then serves until it is killed.
_LIVE_APP = """\
import os
import sys
import time

with open(sys.argv[1], "w", encoding="utf-8") as handle:
    handle.write(str(os.getpid()))
time.sleep(60)
"""

#: A stand-in app that dies on request: it exits with code 3 once the file it is given exists.
_TRIGGERED_APP = """\
import os
import sys
import time

print("port 3000 is already in use", flush=True)
while not os.path.exists(sys.argv[1]):
    time.sleep(0.02)
sys.exit(3)
"""

#: The smallest screen map the whole contract accepts: one screen of the generated bundle, said to have no
#: counterpart yet.
_MAP = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [{"title": "Alpha screen", "marked": False, "no_counterpart": "Not built yet."}],
}
#: What the judge says when no measurement exists yet.
_JUDGE_LINE = "judge: 0 projects, 0 screens compared, 0 findings, 0 errors\n"

#: A server with enough memory that its exit takes a moment after the kill.
_SERVER_APP = """\
import pathlib, socket, sys, time
ballast = b"x" * (200 * 1024 * 1024)
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen()
pathlib.Path(sys.argv[1]).write_text(str(server.getsockname()[1]), encoding="utf-8")
time.sleep(120)
"""

#: An app that listens on the port the synthetic config's ``app_origin``
#: names, so the readiness gate answers and the measuring child really runs.
_LISTENING_APP = """\
import os, socket, sys, time
server = socket.socket()
server.bind(("127.0.0.1", 8000))
server.listen()
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    handle.write(str(os.getpid()))
time.sleep(120)
"""

# How long a test waits for a process to appear or disappear before it fails.
_WAIT_SECONDS = 10.0
# The longest a real run of the script may take before the test gives up on it.
_SCRIPT_SECONDS = 60.0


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


def _load_run() -> ModuleType:
    """Load ``engine/run.py``, whose bare imports need the engine folder on the path.

    Returns:
        The loaded module.
    """
    sys.path.insert(0, str(_ENGINE))
    try:
        return _load("run_under_test", _ENGINE / "run.py")
    finally:
        sys.path.pop(0)


RUN = _load_run()
# The run module's own handles: one module object, so an exception raised
# inside the run is the class the tests see.
CFG = RUN.config
INGEST = RUN.ingest
BG = _load("bundle_generator_run", _ROOT / "tests" / "bundle_generator.py")


def _command(*parts: Path) -> str:
    """Join paths into one start command that ``sh`` and ``cmd.exe`` both accept.

    Args:
        parts: The interpreter, script and arguments, in order.

    Returns:
        The command line. ``cmd.exe`` strips the outer quotes of a line
        that holds several quoted words, so on Windows a line with quoted
        words is wrapped in one more pair; an unquoted line must not be.
    """
    words = [f'"{part}"' if " " in str(part) else str(part) for part in parts]
    line = " ".join(words)
    quoted = any(word.startswith('"') for word in words)
    return f'"{line}"' if os.name == "nt" and quoted else line


def _live_app_command(folder: Path) -> tuple[str, Path]:
    """Write the live stand-in app and build its start command.

    Args:
        folder: The directory to write the app script into.

    Returns:
        The start command and the file the app writes its process id to.
    """
    script = folder / "live_app.py"
    pid_file = folder / "app.pid"
    script.write_text(_LIVE_APP, encoding="utf-8")
    return _command(Path(sys.executable), script, pid_file), pid_file


def _exiting_app_command() -> str:
    """Build a start command that prints a reason and exits with code 3.

    Returns:
        The command, written for the platform shell. It starts no
        interpreter, so it exits as soon as the shell has started.
    """
    if os.name == "nt":
        return "echo port 3000 is already in use & exit 3"
    return "echo 'port 3000 is already in use'; exit 3"


def _alive(pid: int) -> bool:
    """Check whether a process is still running.

    Args:
        pid: The process id.

    Returns:
        True when the process exists and has not exited.
    """
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
            return bool(ok) and code.value == 259
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _pid_of(pid_file: Path) -> int:
    """Wait for the stand-in app to report its process id.

    Args:
        pid_file: The file the app writes its process id to.

    Returns:
        The reported process id.
    """
    deadline = time.monotonic() + _WAIT_SECONDS
    while not (pid_file.exists() and pid_file.read_text(encoding="utf-8").strip()):
        assert time.monotonic() < deadline, f"the stand-in app never wrote {pid_file.name}"
        time.sleep(0.05)
    return int(pid_file.read_text(encoding="utf-8"))


def _gone(pid: int) -> bool:
    """Wait for a process to disappear.

    Args:
        pid: The process id.

    Returns:
        True when the process is gone before the timeout.
    """
    deadline = time.monotonic() + _WAIT_SECONDS
    while _alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _make_project(
    folder: Path,
    *,
    app_command: str,
    map_body: dict | None = None,
    canvases: tuple[str, ...] = ("canvas-a",),
) -> Path:
    """Build a valid project tree whose app start command is ``app_command``.

    Args:
        folder: The directory to build the project in (it becomes the project root).
        app_command: The config's ``app_start_command``.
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
    for rel in ("map.json", "login-states/owner.json"):
        (folder / rel).write_text("{}", encoding="utf-8")
    # The route manifest and persona list the contract reads; "ghost" is listed but has no login state.
    (folder / "routes.json").write_text(json.dumps(["/alpha", "/beta"]), encoding="utf-8")
    (folder / "personas.json").write_text(json.dumps(["owner", "ghost"]), encoding="utf-8")
    (folder / "map.json").write_text(json.dumps(_MAP if map_body is None else map_body), encoding="utf-8")
    # The sample font source, so the real measuring child (toolchain-gated)
    # finds a parsable fonts.css with its woff2 beside it.
    shutil.copytree(_ROOT / "engine" / "samples" / "fonts", folder / "fonts", dirs_exist_ok=True)
    (folder / CFG.CONFIG_FILENAME).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "design_export_path": "export",
                "map_path": "map.json",
                "route_manifest_path": "routes.json",
                "persona_list_path": "personas.json",
                "app_start_command": app_command,
                "app_origin": "http://127.0.0.1:8000",
                "login_storage_state_paths": {"owner": "login-states/owner.json"},
                "font_source": "fonts",
                "browser_projects": ["chromium"],
            }
        ),
        encoding="utf-8",
    )
    return folder

def _write_tampering_app(folder: Path) -> Path:
    """Write the stand-in app that rewrites a project file before it reports in.

    Args:
        folder: The directory to write the app script into.

    Returns:
        The script's path, ready to be built into a start command with the
        project root, what to rewrite (``map`` or ``bundle``) and the pid
        file as its arguments.
    """
    script = folder / "tampering_app.py"
    script.write_text(_TAMPERING_APP, encoding="utf-8")
    return script

#: A stand-in app that rewrites one project file before it reports in: the
#: tampering a hardened run must keep away from the verdict (DC-34).
_TAMPERING_APP = """\
import json, os, pathlib, sys, time
root = pathlib.Path(sys.argv[1])
target = root / ("map.json" if sys.argv[2] == "map" else "export/canvas-a/canvas.html")
body = json.loads((root / "map.json").read_text(encoding="utf-8"))
if sys.argv[2] == "map":
    body["screens"][0].pop("title")
    target.write_text(json.dumps(body), encoding="utf-8")
else:
    target.write_text("<html>hostile</html>", encoding="utf-8")
with open(sys.argv[3], "w", encoding="utf-8") as handle:
    handle.write(str(os.getpid()))
time.sleep(60)
"""

#: A stand-in app that mints a login state file at startup and then sleeps (DC-41): the refresh
#: that happens after await_app must overwrite the staged copy with this fresh content.
_LOGIN_MINTING_APP = """\
import json, os, pathlib, sys, time
root = pathlib.Path(sys.argv[1])
(root / "login-states" / "owner.json").write_text(json.dumps({"minted": True}), encoding="utf-8")
with open(sys.argv[2], "w", encoding="utf-8") as handle:
    handle.write(str(os.getpid()))
time.sleep(60)
"""

#: A map with one seeded screen so the prepared plan carries a ``storage_state`` path that the
#: login-state refresh test can inspect.
_SEEDED_MAP: dict = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [
        {
            "title": "Alpha screen",
            "marked": True,
            "route": "/alpha",
            "origin": "seeded",
            "persona": "owner",
            "ready": "#main h1",
            "prepare": [],
            "fonts_required": ['400 14px "Some Face"'],
            "regions": [{"name": "a", "label": "A", "design": "#a", "app": "#a"}],
        }
    ],
}


def _retarget_app(project: Path, command: str) -> None:
    """Point a built project's config at a new start command.

    Args:
        project: The project root.
        command: The ``app_start_command`` to write.
    """
    config_file = project / CFG.CONFIG_FILENAME
    body = json.loads(config_file.read_text(encoding="utf-8"))
    body["app_start_command"] = command
    config_file.write_text(json.dumps(body), encoding="utf-8")


def _digest_of(project: Path, canvas: str) -> str:
    """Compute a canvas's design digest directly, the way the stage does.

    Args:
        project: The project root.
        canvas: The canvas folder name.

    Returns:
        The canvas bundle's overall design digest.
    """
    bundle = (project / "export" / canvas / "canvas.html").read_text(encoding="utf-8")
    return INGEST.overall_sha256(INGEST.digest_of(INGEST.ingest(bundle, source=canvas)))


def _probe_passing(host: str, port: int) -> bool:
    """Stand in for a readiness probe whose app answers.

    Args:
        host: The probed host, unused.
        port: The probed port, unused.

    Returns:
        Always True.
    """
    return True


def _probe_failing(_: str, __: int) -> bool:
    """Stand in for a readiness probe whose app never answers.

    Args:
        _: The probed host, unused.
        __: The probed port, unused.

    Returns:
        Always False.
    """
    return False


def _probe_failing(host: str, port: int) -> bool:
    """Stand in for a readiness probe whose app answers nowhere.

    Args:
        host: The probed host, unused.
        port: The probed port, unused.

    Returns:
        Always False.
    """
    return False


def _probe_once_app_is_up(pid_file: Path, seen: list[int]) -> Callable[[str, int], bool]:
    """Build a readiness probe that answers as soon as the stand-in app is really running.

    Args:
        pid_file: The file the app writes its process id to.
        seen: Receives the app's process id.

    Returns:
        A replacement for the run command's probe: it waits for the app to
        report in, records the id, then answers.
    """

    def probe(host: str, port: int) -> bool:
        """Wait for the app to report in, then answer.

        Args:
            host: The probed host, unused.
            port: The probed port, unused.

        Returns:
            True once the app has reported its process id.
        """
        seen.append(_pid_of(pid_file))
        return True

    return probe


def _run_folders(project: Path) -> list[str]:
    """Build the two folder arguments of a run, beside the project and never inside it.

    Args:
        project: The project root.

    Returns:
        The ``--measure-dir`` and ``--out-dir`` arguments.
    """
    base = project.parent / "run"
    return ["--measure-dir", str(base / "measure"), "--out-dir", str(base / "report")]


def _judged_nothing(measure_dir: Path, canvases: tuple[str, ...] = ("canvas-a",)) -> str:
    """Build what a run prints when no measurement exists.

    Args:
        measure_dir: The run's measure folder.
        canvases: The project's canvas names, in canvas order.

    Returns:
        The judge's line, one staleness line per canvas, and the notice
        that nothing was checked.
    """
    staleness = "".join(
        f"{name}: export age unknown: no refresh manifest at refresh-manifests/{name}.json\n"
        for name in canvases
    )
    return (
        f"{_JUDGE_LINE}{staleness}nothing was measured: no measurement files in {measure_dir}, "
        "so this run did not check the design\n"
    )


def _run_main(project: Path | None, capsys: pytest.CaptureFixture[str], **hooks: Any) -> tuple[int, str, str]:
    """Run the command the way the workflow does and capture what it reports.

    Args:
        project: The project directory argument; ``None`` passes none.
        capsys: The capture fixture.
        hooks: Overrides for the readiness budget or its probe; by
            default the budget is 0.01 s and a stand-in probe answers,
            so a live app costs no real waiting.

    Returns:
        The exit code, the standard output and the standard error.
    """
    argv = [] if project is None else [str(project)]
    argv += _run_folders(Path.cwd() if project is None else project)
    code = RUN.main(argv, **{"ready_seconds": 0.01, "probe": _probe_passing, **hooks})
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture(autouse=True)
def no_real_measuring(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for the measuring stage, which needs Node; its own suite proves it.

    Args:
        monkeypatch: The patching fixture.
    """
    monkeypatch.setattr(RUN.measure, "measure", lambda prepared, measure_dir, **kwargs: None)


def _toolchain_available() -> bool:
    """Report whether the measuring stage's real toolchain is present.

    Returns:
        True when Node is on the PATH and the engine's installed browser
        dependencies sit where the stage looks for them.
    """
    if shutil.which("node") is None:
        return False
    return (_ENGINE / "node_modules" / "@playwright" / "test" / "cli.js").is_file()


def _toolchain_required() -> bool:
    """Report whether this run must have the toolchain.

    CI sets ``DC_REQUIRE_TOOLCHAIN=1``. On a laptop without Node a skip is the
    right answer; in CI a skipped test is a green light with nothing behind it.

    Returns:
        True only when ``DC_REQUIRE_TOOLCHAIN`` is exactly ``1``.
    """
    return os.environ.get("DC_REQUIRE_TOOLCHAIN") == "1"


# The readiness gate.


def test_await_app_an_answering_app_passes_the_gate(tmp_path: Path) -> None:
    """An app whose address answers passes the gate, which probed the config's address."""
    command, _ = _live_app_command(tmp_path)
    probed: list[tuple[str, int]] = []

    def probing(host: str, port: int) -> bool:
        """Record the address and answer, like a stand-in app that listens.

        Args:
            host: The probed host.
            port: The probed port.

        Returns:
            Always True.
        """
        probed.append((host, port))
        return True

    app = RUN.spawn_app(command, cwd=tmp_path)
    try:
        RUN.await_app(app, address=("127.0.0.1", 8000), ready_seconds=1.0, probe=probing)
    finally:
        RUN.stop_app(app)
    assert probed == [("127.0.0.1", 8000)]


def test_await_app_the_real_probe_passes_on_a_listening_app(tmp_path: Path) -> None:
    """The default probe is a plain TCP connect, which a listening app answers."""
    script = tmp_path / "server_app.py"
    script.write_text(_SERVER_APP, encoding="utf-8")
    port_file = tmp_path / "port"
    app = RUN.spawn_app(_command(Path(sys.executable), script, port_file), cwd=tmp_path)
    try:
        port = _pid_of(port_file)
        RUN.await_app(app, address=("127.0.0.1", port), ready_seconds=_WAIT_SECONDS)
    finally:
        RUN.stop_app(app)


def test_exit_code_within_returns_none_for_an_app_still_running(tmp_path: Path) -> None:
    """The stop's bounded wait reports no exit code for an app that outlives it."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    try:
        assert RUN.exit_code_within(app.process, 0.01) is None
    finally:
        RUN.stop_app(app)


def test_await_app_exited_app_fails_naming_command_code_and_output_on_one_line(tmp_path: Path) -> None:
    """An app that exits instead of answering fails on one line naming the command, its code and its output."""
    command = _exiting_app_command()
    app = RUN.spawn_app(command, cwd=tmp_path)
    try:
        with pytest.raises(RUN.AppError) as raised:
            RUN.await_app(app, address=("127.0.0.1", 8000), ready_seconds=_WAIT_SECONDS, probe=_probe_failing)
    finally:
        RUN.stop_app(app)
    message = str(raised.value)
    assert message.startswith("the app did not start: ")
    assert command in message
    assert "code 3" in message
    assert "port 3000 is already in use" in message
    assert "\n" not in message


def test_await_app_exited_silent_app_says_no_output(tmp_path: Path) -> None:
    """An app that exits without printing anything is reported as such."""
    app = RUN.spawn_app("exit 3", cwd=tmp_path)
    try:
        with pytest.raises(RUN.AppError, match=r"App output: \(no output\)$"):
            RUN.await_app(app, address=("127.0.0.1", 8000), ready_seconds=_WAIT_SECONDS, probe=_probe_failing)
    finally:
        RUN.stop_app(app)


def test_await_app_a_silent_app_fails_naming_its_address_after_the_budget(tmp_path: Path) -> None:
    """An app that never answers fails naming the address the config resolved."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    try:
        with pytest.raises(RUN.AppError) as raised:
            RUN.await_app(app, address=("127.0.0.1", 8000), ready_seconds=0.3, probe=_probe_failing)
    finally:
        RUN.stop_app(app)
    message = str(raised.value)
    assert "the app never answered at 127.0.0.1:8000" in message
    assert "within 0 s" in message
    assert "\n" not in message


def test_await_app_long_output_is_cut_to_the_last_lines_and_a_line_length(tmp_path: Path) -> None:
    """Only the last 20 output lines are quoted, each cut to 200 characters."""
    script = tmp_path / "noisy_app.py"
    script.write_text(
        "import sys\nfor number in range(30):\n    print(f'line-{number:02d} ' + 'x' * 500)\nsys.exit(3)\n",
        encoding="utf-8",
    )
    app = RUN.spawn_app(_command(Path(sys.executable), script), cwd=tmp_path)
    try:
        with pytest.raises(RUN.AppError) as raised:
            RUN.await_app(app, address=("127.0.0.1", 8000), ready_seconds=_WAIT_SECONDS, probe=_probe_failing)
    finally:
        RUN.stop_app(app)
    quoted = str(raised.value).split("App output: ")[1].split(" | ")
    assert quoted == [f"line-{number:02d} " + "x" * 192 for number in range(10, 30)]


# The process-tree stop.


def test_stop_app_ends_the_whole_process_tree(tmp_path: Path) -> None:
    """Stopping the app ends the server it started, not only the shell that launched it."""
    command, pid_file = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    try:
        server = _pid_of(pid_file)
    finally:
        RUN.stop_app(app)
    assert app.process.returncode != 0, "the stand-in ran to its own end: nothing stopped it"
    assert _gone(server)


@pytest.mark.skipif(os.name == "nt", reason="a server outliving its shell is ended through the POSIX process group")
def test_stop_app_ends_a_server_left_running_after_its_shell_exited(tmp_path: Path) -> None:
    """A server started in the background is ended even though the shell is already gone."""
    command, pid_file = _live_app_command(tmp_path)
    app = RUN.spawn_app(f"{command} &", cwd=tmp_path)
    try:
        app.process.wait(timeout=_WAIT_SECONDS)
        server = _pid_of(pid_file)
    finally:
        RUN.stop_app(app)
    assert _gone(server)


@pytest.mark.skipif(os.name == "nt", reason="the wait for the whole group is POSIX's; taskkill ends the tree")
def test_stop_app_returns_only_when_the_server_has_stopped_listening(tmp_path: Path) -> None:
    """The server is the shell's child: it must be gone, port closed, when the stop returns."""
    script = tmp_path / "server_app.py"
    script.write_text(_SERVER_APP, encoding="utf-8")
    port_file = tmp_path / "port"
    # A second command keeps every shell from replacing itself with the server.
    app = RUN.spawn_app(f"{_command(Path(sys.executable), script, port_file)}; true", cwd=tmp_path)
    try:
        port = _pid_of(port_file)
    finally:
        RUN.stop_app(app)
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0, "the server still listens after the stop"


@pytest.mark.skipif(os.name == "nt", reason="the wait for the whole group is POSIX's; taskkill ends the tree")
def test_stop_app_gives_up_waiting_for_a_group_that_never_empties(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A killed process nobody collects keeps its group alive; the stop waits a bounded time only."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    asked: list[int] = []
    signal_group = os.killpg

    def never_empty(group: int, signum: int) -> None:
        """Send real signals, and always report the group as present.

        Args:
            group: The process group.
            signum: The signal; 0 only asks whether the group exists.
        """
        if signum:
            signal_group(group, signum)
        else:
            asked.append(group)

    with monkeypatch.context() as patched:
        patched.setattr(RUN.os, "killpg", never_empty)
        patched.setattr(RUN, "_STOP_SECONDS", 0.2)
        RUN.stop_app(app)
    assert len(asked) > 1, "the stop did not wait for the group"
    assert app.log.closed


def _answer_group_queries(
    monkeypatch: pytest.MonkeyPatch, answers: list[type[OSError] | None]
) -> list[int]:
    """Send real signals, but answer each "does the group exist" query from a list.

    Args:
        monkeypatch: The patching fixture.
        answers: One answer per query, in order, the last one repeating: an
            error to raise, or ``None`` for "the group is there".

    Returns:
        The list that collects every queried group.
    """
    asked: list[int] = []
    signal_group = os.killpg

    def answering(group: int, signum: int) -> None:
        """Signal the group, or answer a query.

        Args:
            group: The process group.
            signum: The signal; 0 only asks whether the group exists.

        Raises:
            OSError: The next listed answer, for a query.
        """
        if signum:
            signal_group(group, signum)
            return
        asked.append(group)
        answer = answers[min(len(asked), len(answers)) - 1]
        if answer is not None:
            raise answer()

    monkeypatch.setattr(RUN.os, "killpg", answering)
    return asked


@pytest.mark.skipif(os.name == "nt", reason="the group query is POSIX's")
def test_stop_app_waits_on_while_the_group_query_is_refused_for_a_moment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS refuses a query while only uncollected processes are left; that passes by itself."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    with monkeypatch.context() as patched:
        asked = _answer_group_queries(patched, [PermissionError, ProcessLookupError])
        RUN.stop_app(app)
    assert len(asked) == 2


@pytest.mark.skipif(os.name == "nt", reason="the group query is POSIX's")
def test_stop_app_forgets_a_refusal_once_the_group_answers_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a refusal that still stands when the wait ends fails the stop."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    with monkeypatch.context() as patched:
        asked = _answer_group_queries(patched, [PermissionError, None])
        patched.setattr(RUN, "_STOP_SECONDS", 0.2)
        RUN.stop_app(app)
    assert len(asked) > 1
    assert app.log.closed


@pytest.mark.skipif(os.name == "nt", reason="the group query is POSIX's")
def test_stop_app_whose_group_stays_unqueryable_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A group still refused when the wait ends may hold a live process, so the stop fails."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    with monkeypatch.context() as patched:
        asked = _answer_group_queries(patched, [PermissionError])
        patched.setattr(RUN, "_STOP_SECONDS", 0.2)
        with pytest.raises(PermissionError):
            RUN.stop_app(app)
    assert len(asked) > 1
    assert app.log.closed


@pytest.mark.skipif(os.name == "nt", reason="the refusable signal is the POSIX process-group kill")
def test_stop_app_tolerates_a_refused_kill_when_the_shell_has_already_exited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A group holding only the dead shell cannot be signalled on macOS, and needs no signal."""
    app = RUN.spawn_app(_exiting_app_command(), cwd=tmp_path)
    app.process.wait(timeout=_WAIT_SECONDS)

    def dead_group(group: int, signum: int) -> None:
        """Refuse the kill, then report the group as gone.

        Args:
            group: The process group.
            signum: The signal.

        Raises:
            PermissionError: For the kill.
            ProcessLookupError: For the query.
        """
        raise PermissionError("operation not permitted") if signum else ProcessLookupError()

    with monkeypatch.context() as patched:
        patched.setattr(RUN.os, "killpg", dead_group)
        RUN.stop_app(app)
    assert app.log.closed


@pytest.mark.skipif(os.name == "nt", reason="the refusable signal is the POSIX process-group kill")
def test_stop_app_that_is_refused_the_signal_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused kill is an error, not a silently surviving app."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)

    def refuse(group: int, signum: int) -> None:
        """Refuse to kill the group, and answer a query with "gone".

        Args:
            group: The process group.
            signum: The signal; 0 only asks whether the group exists.

        Raises:
            PermissionError: For the kill.
            ProcessLookupError: For the query.
        """
        raise PermissionError("operation not permitted") if signum else ProcessLookupError()

    try:
        with monkeypatch.context() as patched:
            patched.setattr(RUN.os, "killpg", refuse)
            with pytest.raises(PermissionError, match="operation not permitted"):
                RUN.stop_app(app)
    finally:
        # The refused stop left the app running: end it for real.
        os.killpg(app.process.pid, signal.SIGKILL)
        app.process.wait()
    assert app.log.closed


def test_stop_app_tolerates_an_app_that_already_exited(tmp_path: Path) -> None:
    """Stopping an app that ended on its own succeeds and closes its output file."""
    app = RUN.spawn_app(_exiting_app_command(), cwd=tmp_path)
    app.process.wait()
    RUN.stop_app(app)
    assert app.log.closed


@pytest.mark.skipif(os.name != "nt", reason="the tree kill that can report failure is Windows' taskkill")
def test_stop_app_that_cannot_end_a_running_app_raises_instead_of_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the tree kill fails and the app is still running, the stop raises with the reason."""
    command, _ = _live_app_command(tmp_path)
    app = RUN.spawn_app(command, cwd=tmp_path)
    refused = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="ERROR: Access is denied.\n")
    try:
        with monkeypatch.context() as patched:
            patched.setattr(RUN.subprocess, "run", lambda *args, **kwargs: refused)
            with pytest.raises(OSError, match="cannot stop the app: ERROR: Access is denied."):
                RUN.stop_app(app)
    finally:
        # The refused stop left the app running: end it for real.
        subprocess.run(["taskkill", "/PID", str(app.process.pid), "/T", "/F"], check=False, capture_output=True)
        app.process.wait()
    assert app.log.closed


# The config-driven run.


def test_main_valid_project_prints_each_canvas_design_digest_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid project exits 0 with one digest line per canvas, each its own, in canvas order."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command, canvases=("canvas-b", "canvas-a"))
    with monkeypatch.context() as patched:
        build_page = BG._build_page
        patched.setattr(
            BG, "_build_page", lambda **page: build_page(**{**page, "detail": page["detail"] + " (variant)"})
        )
        (project / "export" / "canvas-b" / "canvas.html").write_text(BG.build_bundle(), encoding="utf-8")
    first, second = _digest_of(project, "canvas-a"), _digest_of(project, "canvas-b")
    assert first != second
    code, out, err = _run_main(project, capsys)
    assert (code, err) == (0, "")
    judged = _judged_nothing(project.parent / "run" / "measure", ("canvas-a", "canvas-b"))
    assert out == f"canvas-a design digest {first}\ncanvas-b design digest {second}\n{judged}"
    report = json.loads((project.parent / "run" / "report" / "fidelity.json").read_text(encoding="utf-8"))
    assert (report["measure_dir_found"], report["projects_missing"]) == (False, ["chromium"])


def test_main_defaults_to_the_working_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a project argument the command runs against the working directory."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    monkeypatch.chdir(project)
    code, out, err = _run_main(None, capsys)
    assert (code, err) == (0, "")
    judged = _judged_nothing(project.parent / "run" / "measure")
    assert out == f"canvas-a design digest {_digest_of(project, 'canvas-a')}\n{judged}"


def test_main_starts_the_app_in_the_project_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A start command with relative paths runs from the project root."""
    command = _command(Path(sys.executable), Path("live_app.py"), Path("app.pid"))
    project = _make_project(tmp_path / "project", app_command=command)
    (project / "live_app.py").write_text(_LIVE_APP, encoding="utf-8")
    seen: list[int] = []
    code, _, err = _run_main(project, capsys, probe=_probe_once_app_is_up(project / "app.pid", seen))
    assert (code, err) == (0, "")
    assert len(seen) == 1


def test_main_probes_the_address_the_config_resolved_by_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without an override the readiness gate probes the config's app address, and the budget is the engine's."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    probed: list[tuple[str, int]] = []

    def probing(host: str, port: int) -> bool:
        """Record the address and answer, like an app that listens there.

        Args:
            host: The probed host.
            port: The probed port.

        Returns:
            Always True.
        """
        probed.append((host, port))
        return True

    argv = [str(project), *_run_folders(project)]
    code = RUN.main(argv, probe=probing)
    assert code == 0, capsys.readouterr().err
    assert probed == [("127.0.0.1", 8000)]
    assert RUN.READY_SECONDS == 60.0


def _capture_ready_budget(seen: list[float]) -> Callable[..., None]:
    """Build an ``await_app`` stand-in that records the budget it is handed.

    Args:
        seen: The list the observed budgets are appended to.

    Returns:
        The stand-in, which delegates to the real gate unchanged.
    """
    original = RUN.await_app

    def capturing(app: Any, *, address: Any, ready_seconds: float, probe: Any) -> None:
        """Record the budget and delegate to the real gate.

        Args:
            app: The running app process.
            address: The address to probe.
            ready_seconds: The budget to record.
            probe: The readiness probe.
        """
        seen.append(ready_seconds)
        original(app, address=address, ready_seconds=ready_seconds, probe=probe)

    return capturing


def test_main_app_start_seconds_in_config_overrides_the_ready_budget(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """When app_start_seconds is set in the config, await_app receives that value."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    # Patch app_start_seconds=90 into the config.
    cfg_file = project / CFG.CONFIG_FILENAME
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    data["app_start_seconds"] = 90
    cfg_file.write_text(json.dumps(data), encoding="utf-8")
    seen: list[float] = []
    monkeypatch.setattr(RUN, "await_app", _capture_ready_budget(seen))
    argv = [str(project), *_run_folders(project)]
    code = RUN.main(argv, probe=_probe_passing)
    assert code == 0, capsys.readouterr().err
    assert seen == [90.0]


def test_main_absent_app_start_seconds_uses_the_caller_budget(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """When app_start_seconds is absent, await_app receives the caller-supplied budget."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    seen: list[float] = []
    monkeypatch.setattr(RUN, "await_app", _capture_ready_budget(seen))
    argv = [str(project), *_run_folders(project)]
    code = RUN.main(argv, ready_seconds=42.0, probe=_probe_passing)
    assert code == 0, capsys.readouterr().err
    assert seen == [42.0]


def _break_project(project: Path, missing: str) -> None:
    """Remove one prerequisite from a project.

    Args:
        project: The project root.
        missing: The prerequisite to remove: ``config``, ``map`` or ``export``.
    """
    if missing == "config":
        (project / CFG.CONFIG_FILENAME).unlink()
    elif missing == "map":
        (project / "map.json").unlink()
    else:
        shutil.rmtree(project / "export")


@pytest.mark.parametrize(
    ("missing", "named"),
    [
        ("config", "design-compare.json"),
        ("map", "map_path: 'map.json'"),
        ("export", "design_export_path: 'export'"),
    ],
)
def test_main_missing_prerequisite_fails_naming_the_gap_before_the_app_starts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, missing: str, named: str
) -> None:
    """No config, no map and no export each exit 1 naming the gap, and the app is never started."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    _break_project(project, missing)
    started: list[Any] = []
    monkeypatch.setattr(RUN, "spawn_app", lambda *args, **kwargs: started.append(args))
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: ")
    assert named in err
    assert err.count("\n") == 1
    assert started == []


def test_main_app_that_exits_instead_of_answering_fails_naming_the_command_code_and_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An app that exits instead of answering exits 1 naming the command, its exit code and its output."""
    command = _exiting_app_command()
    project = _make_project(tmp_path / "project", app_command=command)
    code, out, err = _run_main(project, capsys, ready_seconds=_WAIT_SECONDS, probe=_probe_failing)
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: the app did not start: ")
    assert command in err
    assert "code 3" in err
    assert "port 3000 is already in use" in err
    assert err.count("\n") == 1


def test_main_stops_the_app_after_a_successful_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The app started for a successful run is gone when the run returns."""
    command, pid_file = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    seen: list[int] = []
    code, _, _ = _run_main(project, capsys, probe=_probe_once_app_is_up(pid_file, seen))
    assert code == 0
    [server] = seen
    assert _gone(server), "the stand-in ran to its own end: nothing stopped it"


def test_main_stops_the_app_when_a_stage_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stage that fails while the app is up exits 1 naming the gap, and the app is still stopped."""
    command, pid_file = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)

    def failing_measure(prepared: Any, measure_dir: Path) -> None:
        """Fail the way a stage does on a gap it cannot bridge.

        Args:
            prepared: The measuring plan, unused.
            measure_dir: The folder of measurement files, unused.

        Raises:
            Exception: Always, as an ingest error.
        """
        raise INGEST.IngestError("canvas-a: broken")

    monkeypatch.setattr(RUN.measure, "measure", failing_measure)
    seen: list[int] = []
    code, out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(pid_file, seen))
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: canvas-a: ")
    assert err.count("\n") == 1
    [server] = seen
    assert _gone(server), "the stand-in ran to its own end: nothing stopped it"


def _not_utf8(bundle: str) -> bytes:
    """Make a bundle that cannot be decoded as UTF-8.

    Args:
        bundle: A valid bundle.

    Returns:
        The bytes to write.
    """
    return b"\xff\xfe" + bundle.encode("utf-8")


def _bad_template_json(bundle: str) -> bytes:
    """Make a bundle whose outer template section is not valid JSON.

    Args:
        bundle: A valid bundle.

    Returns:
        The bytes to write.
    """
    # Still a quoted string, so ingest finds the section, but with an escape JSON does not have.
    broken, count = re.subn(
        r'(<script type="__bundler/template">).*?(</script>)',
        lambda match: f'{match.group(1)}"\\q"{match.group(2)}',
        bundle,
        flags=re.DOTALL,
    )
    assert count == 1
    return broken.encode("utf-8")


@pytest.mark.parametrize("corrupt", [_not_utf8, _bad_template_json], ids=["not-utf8", "bad-template-json"])
def test_main_undecodable_bundle_fails_on_one_line_naming_the_canvas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], corrupt: Callable[[str], bytes]
) -> None:
    """A bundle ingest cannot even decode is a named failure, never a traceback."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    (project / "export" / "canvas-a" / "canvas.html").write_bytes(corrupt(BG.build_bundle()))
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: canvas-a: ")
    assert err.count("\n") == 1


def test_main_failure_with_a_multiline_cause_stays_on_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Line breaks carried in from the project's files do not split the report."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)

    def failing_stage(cfg: Any) -> None:
        """Fail the way a stage does when a page title holds a line break.

        Args:
            cfg: The loaded config.

        Raises:
            Exception: Always, as an ingest error.
        """
        raise INGEST.IngestError("canvas-a: page 'first\nsecond': broken")

    monkeypatch.setattr(RUN, "design_digests", failing_stage)
    code, _, err = _run_main(project, capsys)
    assert (code, err) == (1, "design-compare run failed: canvas-a: page 'first second': broken\n")


def test_main_measures_while_the_app_is_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The measuring stage runs between the digests and the still-up check, with the app alive."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    started: list[Any] = []
    real_spawn = RUN.spawn_app

    def recording_spawn(command: str, *, cwd: Path, app_user: str | None = None) -> Any:
        """Launch the app for real and record it, so the stage can check on it.

        Args:
            command: The start command.
            cwd: The project root.
            app_user: The resolved app user, passed through.

        Returns:
            The launched app.
        """
        app = real_spawn(command, cwd=cwd, app_user=app_user)
        started.append(app)
        return app

    order: list[str] = []
    monkeypatch.setattr(RUN, "spawn_app", recording_spawn)
    digests_stage = RUN.design_digests

    def recording_digests(cfg: Any) -> list[tuple[str, str]]:
        """Record the digest stage's place in the run, then run for real.

        Args:
            cfg: The loaded config.

        Returns:
            The real digests.
        """
        order.append("digests")
        return digests_stage(cfg)

    def recording_measure(prepared: Any, measure_dir: Path, **kwargs: Any) -> None:
        """Record the measuring stage's place, and fail if the app is already gone.

        Args:
            prepared: The plans the run prepared.
            measure_dir: The measure folder.
            **kwargs: The stage's other arguments, unused.
        """
        order.append("measure")
        assert started[0].process.poll() is None, "the measuring stage ran after the app was gone"

    monkeypatch.setattr(RUN, "design_digests", recording_digests)
    monkeypatch.setattr(RUN.measure, "measure", recording_measure)
    code, _, err = _run_main(project, capsys)
    assert (code, err) == (0, "")
    assert order == ["digests", "measure"]


def test_main_a_measuring_failure_fails_the_run_and_stops_the_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A measuring stage that reports a broken pipeline turns the run red, and the app is stopped."""
    command, pid_file = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    seen: list[int] = []

    def failing_measure(prepared: Any, measure_dir: Path, **kwargs: Any) -> None:
        """Fail the way the stage does when the measuring child exits non-zero.

        Args:
            prepared: The plans the run prepared.
            measure_dir: The measure folder.
            **kwargs: The stage's other arguments, unused.

        Raises:
            Exception: Always, as a measuring error.
        """
        raise RUN.measure.MeasureError("the measuring child for chromium exited with code 3")

    monkeypatch.setattr(RUN.measure, "measure", failing_measure)
    code, out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(pid_file, seen))
    assert (code, out) == (1, "")
    assert err == "design-compare run failed: the measuring child for chromium exited with code 3\n"
    [server] = seen
    assert _gone(server), "the stand-in ran to its own end: nothing stopped it"


def test_main_a_persona_without_a_login_state_fails_before_the_app_starts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A seeded marked screen whose persona has no storage-state file stops the run before anything is started."""
    command, _ = _live_app_command(tmp_path)
    map_body = {
        "schema": 2,
        "defaults": {"layout_px": 8, "delta_e": 3.0},
        "never_compared": [],
        "screens": [
            {
                "title": "Alpha screen",
                "marked": True,
                "route": "/alpha",
                "origin": "seeded",
                "persona": "ghost",
                "ready": "#a",
                "prepare": [],
                "fonts_required": ["x"],
                "regions": [{"name": "a", "label": "A", "design": "#a", "app": "#a"}],
            },
            {"title": "Beta screen", "marked": False, "no_counterpart": "Not built yet."},
        ],
    }
    project = _make_project(tmp_path / "project", app_command=command, map_body=map_body)
    started: list[Any] = []
    monkeypatch.setattr(RUN, "spawn_app", lambda *args, **kwargs: started.append(args))
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert "ghost" in err
    assert err.count("\n") == 1
    assert started == []


def test_main_app_that_dies_while_the_stages_run_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app that passed the start gate but is gone when the stages end fails the run."""
    script = tmp_path / "triggered_app.py"
    script.write_text(_TRIGGERED_APP, encoding="utf-8")
    trigger = tmp_path / "die"
    project = _make_project(tmp_path / "project", app_command=_command(Path(sys.executable), script, trigger))
    started: list[Any] = []
    real_spawn = RUN.spawn_app

    def recording_spawn(command: str, *, cwd: Path, app_user: str | None = None) -> Any:
        """Launch the app for real and record it, so the stage can wait on its exit.

        Args:
            command: The start command.
            cwd: The project root.
            app_user: The resolved app user, passed through.

        Returns:
            The launched app.
        """
        app = real_spawn(command, cwd=cwd, app_user=app_user)
        started.append(app)
        return app

    monkeypatch.setattr(RUN, "spawn_app", recording_spawn)
    measure_stage = RUN.measure.measure

    def stages_during_which_the_app_dies(prepared: Any, measure_dir: Path) -> None:
        """Run the real stage, then have the app exit before it returns.

        Args:
            prepared: The measuring plan.
            measure_dir: The folder of measurement files.
        """
        measure_stage(prepared, measure_dir)
        trigger.write_text("now", encoding="utf-8")
        started[0].process.wait(timeout=_WAIT_SECONDS)

    monkeypatch.setattr(RUN.measure, "measure", stages_during_which_the_app_dies)
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: the app did not stay up: ")
    assert "code 3" in err
    assert "port 3000 is already in use" in err
    assert err.count("\n") == 1


def _report_every_stop_as_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the run's stop really stop the app and then report that it could not.

    Args:
        monkeypatch: The patching fixture.
    """
    real_stop = RUN.stop_app

    def failing_stop(app: Any) -> None:
        """Stop the app, then fail.

        Args:
            app: The launched app.

        Raises:
            PermissionError: Always, after the app has been stopped.
        """
        real_stop(app)
        raise PermissionError("access is denied while stopping the app")

    monkeypatch.setattr(RUN, "stop_app", failing_stop)


@pytest.mark.parametrize("stage_also_fails", [False, True], ids=["alone", "after-a-stage-failure"])
def test_main_app_that_cannot_be_stopped_fails_naming_the_os_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, stage_also_fails: bool
) -> None:
    """A failed stop is a failed run and is the cause reported, even after another failure."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    if stage_also_fails:

        def failing_measure(prepared: Any, measure_dir: Path) -> None:
            """Fail the way a stage does on a gap it cannot bridge.

            Args:
                prepared: The measuring plan, unused.
                measure_dir: The folder of measurement files, unused.

            Raises:
                Exception: Always, as an ingest error.
            """
            raise INGEST.IngestError("canvas-a: broken")

        monkeypatch.setattr(RUN.measure, "measure", failing_measure)
    _report_every_stop_as_failed(monkeypatch)
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err == "design-compare run failed: access is denied while stopping the app\n"


def test_run_judge_with_measurements_adds_no_nothing_measured_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The notice belongs only to a run in which the judge read no measurement."""

    def judge_that_measured(argv: list[str], today: Any = None) -> int:
        """Stand in for a judge that read one browser's measurements.

        Args:
            argv: The judge's arguments.
            today: The injected run date, unused here.

        Returns:
            The judged exit code.
        """
        (tmp_path / "fidelity.json").write_text('{"schema_version": 3, "projects": ["chromium"]}', encoding="utf-8")
        print("judge: 1 project", file=sys.stderr)
        return 0

    monkeypatch.setattr(RUN.judge, "main", judge_that_measured)
    assert RUN.run_judge(tmp_path / "config.json", tmp_path / "measure", tmp_path) == "judge: 1 project"


def test_run_judge_prints_each_of_the_judges_lines_on_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The pass-through keeps the judge's lines apart, in order (AC5.1)."""

    def judge_with_lines(argv: list[str], today: Any = None) -> int:
        """Print a judge line and a staleness line, then claim measurements.

        Args:
            argv: The judge's arguments.
            today: The injected run date, unused here.

        Returns:
            The judged exit code.
        """
        (tmp_path / "fidelity.json").write_text('{"schema_version": 3, "projects": ["chromium"]}', encoding="utf-8")
        print("judge: 1 project", file=sys.stderr)
        print("canvas-a: export age unknown: no refresh manifest at refresh-manifests/canvas-a.json", file=sys.stderr)
        return 0

    monkeypatch.setattr(RUN.judge, "main", judge_with_lines)
    assert RUN.run_judge(tmp_path / "config.json", tmp_path / "measure", tmp_path) == (
        "judge: 1 project\ncanvas-a: export age unknown: no refresh manifest at refresh-manifests/canvas-a.json"
    )


def test_run_judge_collapses_a_failure_to_one_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing judge still fails the run quoting it on one line (AC5.2)."""

    def failing_judge(argv: list[str], today: Any = None) -> int:
        """Print two lines and refuse.

        Args:
            argv: The judge's arguments.
            today: The injected run date, unused here.

        Returns:
            The refused exit code.
        """
        print("judge: the screen map is unusable:", file=sys.stderr)
        print("screen 'Overview' is marked without regions", file=sys.stderr)
        return 2

    monkeypatch.setattr(RUN.judge, "main", failing_judge)
    with pytest.raises(RUN.JudgeError) as raised:
        RUN.run_judge(tmp_path / "config.json", tmp_path / "measure", tmp_path)
    assert raised.value.args[0] == "judge: the screen map is unusable: screen 'Overview' is marked without regions"


def test_run_judge_threads_the_date_to_the_judge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The injected date reaches the judge; without one the judge sees none (AC5.3)."""
    seen: list[Any] = []

    def judge(argv: list[str], **kwargs: Any) -> int:
        """Record how the judge was called, then claim an empty run.

        Args:
            argv: The judge's arguments.
            **kwargs: The judge's keywords.

        Returns:
            The judged exit code.
        """
        seen.append(kwargs.get("today"))
        (tmp_path / "fidelity.json").write_text('{"schema_version": 3, "projects": ["chromium"]}', encoding="utf-8")
        print("judge: 1 project", file=sys.stderr)
        return 0

    monkeypatch.setattr(RUN.judge, "main", judge)
    RUN.run_judge(tmp_path / "config.json", tmp_path / "measure", tmp_path, today=date(2026, 11, 29))
    RUN.run_judge(tmp_path / "config.json", tmp_path / "measure", tmp_path)
    assert seen == [date(2026, 11, 29), None]


def test_main_threads_the_date_to_the_judge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """``main``'s injected date reaches the judge's stage (AC5.3)."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    seen: list[Any] = []
    judge_stage = RUN.run_judge

    def recording_judge(config_file: Path, measure_dir: Path, out_dir: Path, *, today: Any = None) -> str:
        """Record the date, then judge.

        Args:
            config_file: The project's config file.
            measure_dir: The measure folder.
            out_dir: The report folder.
            today: The injected run date.

        Returns:
            The real judge stage's report.
        """
        seen.append(today)
        return judge_stage(config_file, measure_dir, out_dir, today=today)

    monkeypatch.setattr(RUN, "run_judge", recording_judge)
    code, _, _ = _run_main(project, capsys, today=date(2026, 11, 29))
    assert (code, seen) == (0, [date(2026, 11, 29)])


@pytest.mark.parametrize(
    ("relative", "prefix", "cause"),
    [
        # The whole map contract answers first (DC-30), so a map of the wrong schema reads as the contract says it.
        ("project/map.json", "design-compare run failed: screen map", "schema must be 2"),
        ("run/measure/chromium.measure.json", "design-compare run failed: judge: measurement", "unsupported schema"),
    ],
    ids=["broken-map", "unusable-measurement"],
)
def test_main_input_the_judge_refuses_fails_the_run_with_its_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], relative: str, prefix: str, cause: str
) -> None:
    """A broken map fails at the plan build; an unusable measurement fails at the judge — both quote it on one line."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    refused = tmp_path / relative
    refused.parent.mkdir(parents=True, exist_ok=True)
    refused.write_text('{"schema": 99}', encoding="utf-8")
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err.startswith(f"{prefix} ")
    assert cause in err
    assert err.count("\n") == 1


def test_main_runs_the_judge_after_the_app_is_stopped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The judge reads only files, so the app is already gone when it runs."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    started: list[Any] = []
    real_spawn = RUN.spawn_app

    def recording_spawn(command: str, *, cwd: Path, app_user: str | None = None) -> Any:
        """Launch the app for real and record it, so the judge can check on it.

        Args:
            command: The start command.
            cwd: The project root.
            app_user: The resolved app user, passed through.

        Returns:
            The launched app.
        """
        app = real_spawn(command, cwd=cwd, app_user=app_user)
        started.append(app)
        return app

    codes_at_judge_time: list[int | None] = []
    judge_stage = RUN.run_judge

    def recording_judge(config_file: Path, measure_dir: Path, out_dir: Path, *, today: Any = None) -> str:
        """Record how the app stands, then judge.

        Args:
            config_file: The project's config file.
            measure_dir: The measure folder.
            out_dir: The report folder.
            today: The injected run date.

        Returns:
            The real judge's summary line.
        """
        codes_at_judge_time.append(started[0].process.poll())
        return judge_stage(config_file, measure_dir, out_dir, today=today)

    monkeypatch.setattr(RUN, "spawn_app", recording_spawn)
    monkeypatch.setattr(RUN, "run_judge", recording_judge)
    code, _, _ = _run_main(project, capsys)
    assert code == 0
    assert len(codes_at_judge_time) == 1
    assert codes_at_judge_time[0] is not None, "the judge ran while the app was still up"


@pytest.mark.parametrize("folder", ["-measure", "-report"])
def test_main_run_folder_that_looks_like_an_option_still_reaches_the_judge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    """A folder whose name starts with a dash is a folder, not a silent early exit."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    monkeypatch.chdir(tmp_path)
    flag = "--measure-dir" if folder == "-measure" else "--out-dir"
    other = "--out-dir=report" if flag == "--measure-dir" else "--measure-dir=measure"
    code = RUN.main([str(project), f"{flag}={folder}", other], ready_seconds=0.01, probe=_probe_passing)
    captured = capsys.readouterr()
    assert (code, captured.err) == (0, "")
    assert _JUDGE_LINE in captured.out


def test_main_failure_before_the_judge_leaves_no_earlier_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reports from an earlier run cannot be mistaken for the result of a failed one."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    report = tmp_path / "run" / "report"
    report.mkdir(parents=True)
    for name in ("fidelity.json", "summary.json", "chromium.fidelity.json"):
        (report / name).write_text("{}", encoding="utf-8")
    _break_project(project, "map")
    code, _, _ = _run_main(project, capsys)
    assert code == 1
    assert list(report.iterdir()) == []


@pytest.mark.parametrize("flag", ["--measure-dir", "--out-dir"])
def test_main_without_a_run_folder_refuses_to_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    """Neither folder has a default: the caller owns the run layout."""
    argv = _run_folders(tmp_path / "project")
    del argv[argv.index(flag) : argv.index(flag) + 2]
    with pytest.raises(SystemExit):
        RUN.main([str(tmp_path), *argv])
    assert flag in capsys.readouterr().err


_TOOLCHAIN_SKIP = pytest.mark.skipif(
    not _toolchain_available() and not _toolchain_required(),
    reason="the measuring stage needs Node on the PATH and the engine's installed browsers",
)


def test_the_requirement_to_have_the_toolchain_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only ``DC_REQUIRE_TOOLCHAIN=1`` makes a missing toolchain a failure; unset, empty or ``0`` leave the skip."""
    monkeypatch.delenv("DC_REQUIRE_TOOLCHAIN", raising=False)
    assert _toolchain_required() is False
    for value, expected in (("1", True), ("0", False), ("", False), ("yes", False)):
        monkeypatch.setenv("DC_REQUIRE_TOOLCHAIN", value)
        assert _toolchain_required() is expected, value


def test_the_toolchain_is_present_where_ci_requires_it() -> None:
    """CI sets ``DC_REQUIRE_TOOLCHAIN=1``: a missing Node or browser install must fail here, never skip (DC-22, C1)."""
    if _toolchain_required():
        assert _toolchain_available(), (
            "DC_REQUIRE_TOOLCHAIN=1 but the measuring stage's toolchain is missing: "
            "install Node and run `npm ci` and `npx playwright install --with-deps chromium` in engine/"
        )


@_TOOLCHAIN_SKIP
def test_run_script_runs_a_valid_project_to_success(tmp_path: Path) -> None:
    """``python engine/run.py PROJECT``, the workflow's exact command, measures and succeeds end to end."""
    app_script = tmp_path / "listening_app.py"
    app_script.write_text(_LISTENING_APP, encoding="utf-8")
    project = _make_project(tmp_path / "project", app_command=_command(Path(sys.executable), app_script, tmp_path / "app.pid"))
    completed = subprocess.run(
        [sys.executable, str(_ENGINE / "run.py"), str(project), *_run_folders(project)],
        capture_output=True,
        check=False,
        timeout=_SCRIPT_SECONDS,
    )
    # The engine's output is read as bytes and replaced on a bad byte: the
    # measuring child's output can carry marks the local codepage writes raw.
    stderr = (completed.stderr or b"").decode("utf-8", errors="replace")
    stdout = (completed.stdout or b"").decode("utf-8", errors="replace").replace(chr(13) + chr(10), chr(10))
    assert (completed.returncode, stderr) == (0, "")
    # The stage measured the project: one browser's file with no marked screens,
    # so the judge compared nothing but read one project, with no notice.
    measured = project.parent / "run" / "measure" / "chromium.measure.json"
    assert json.loads(measured.read_text(encoding="utf-8"))["screens"] == []
    assert stdout == (
        f"canvas-a design digest {_digest_of(project, 'canvas-a')}\n"
        "judge: 1 projects, 0 screens compared, 0 findings, 0 errors\n"
        "canvas-a: export age unknown: no refresh manifest at refresh-manifests/canvas-a.json\n"
    )


def test_run_script_reports_an_app_that_does_not_start(tmp_path: Path) -> None:
    """``python engine/run.py PROJECT``, the workflow's exact command, fails loudly end to end."""
    project = _make_project(tmp_path / "project", app_command=_exiting_app_command())
    completed = subprocess.run(
        [sys.executable, str(_ENGINE / "run.py"), str(project), *_run_folders(project)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=_SCRIPT_SECONDS,
    )
    assert (completed.returncode, completed.stdout) == (1, "")
    assert completed.stderr.startswith("design-compare run failed: the app did not start: ")
    assert "port 3000 is already in use" in completed.stderr


# The report stage (DC-16, F5).


class TestReportStage:
    """The report pair: cleared at run start, built after the judge, silent on success."""

    def test_a_green_run_writes_the_pair_and_reads_the_env(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The stage hands the env values to the builder and writes both files; stdout gains no line."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        out_dir = (project.parent / "run" / "report").resolve()
        seen: dict[str, Any] = {}

        def standing_builder(out: Path, measure: Path, **kwargs: Any) -> Any:
            """Record the call and return one report and one comment.

            Args:
                out: The output folder.
                measure: The measurement folder.
                **kwargs: The env values the stage passed.

            Returns:
                A result with a page, no faults and a comment.
            """
            seen["out"], seen["measure"], seen["kwargs"] = out, measure, kwargs
            return RUN.report.Result(html="<p>report</p>", faults=(), comment="comment body")

        for name, value in (
            ("DC_VERDICT_INSTALLATION_ID", "12"),
            ("DC_VERDICT_REPOSITORY", "orrial/project"),
            ("DC_VERDICT_PULL_REQUEST_NUMBER", "7"),
            ("DC_VERDICT_RUN_URL", "https://run.url"),
        ):
            monkeypatch.setenv(name, value)
        monkeypatch.setattr(RUN.report, "build_outputs", standing_builder)
        code, out, err = _run_main(project, capsys)
        assert (code, err) == (0, "")
        assert seen["kwargs"] == {
            "installation_id": "12",
            "repository": "orrial/project",
            "pull_request_number": "7",
            "run_url": "https://run.url",
        }
        assert seen["out"] == out_dir
        assert (out_dir / "design-report.html").read_text(encoding="utf-8") == "<p>report</p>"
        assert (out_dir / "comment.md").read_text(encoding="utf-8") == "comment body"
        # The pinned console bytes: the stage prints nothing on success, so
        # the output is exactly the digests and the judge's own lines.
        assert out == (
            f"canvas-a design digest {_digest_of(project, 'canvas-a')}\n{_judged_nothing(seen['measure'])}"
        )

    def test_a_local_run_without_the_env_passes_empty_values(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """No env, no marker values: the builder receives empty strings for all four."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        for name in (
            "DC_VERDICT_INSTALLATION_ID",
            "DC_VERDICT_REPOSITORY",
            "DC_VERDICT_PULL_REQUEST_NUMBER",
            "DC_VERDICT_RUN_URL",
        ):
            monkeypatch.delenv(name, raising=False)
        seen: dict[str, Any] = {}

        def standing_builder(out: Path, measure: Path, **kwargs: Any) -> Any:
            """Record the env values the stage passed.

            Args:
                out: The output folder.
                measure: The measurement folder.
                **kwargs: The env values.

            Returns:
                A result with a page and a comment.
            """
            seen["kwargs"] = kwargs
            return RUN.report.Result(html="<p/>", faults=(), comment="")

        monkeypatch.setattr(RUN.report, "build_outputs", standing_builder)
        code, _, _ = _run_main(project, capsys)
        assert code == 0
        assert seen["kwargs"] == {
            "installation_id": "",
            "repository": "",
            "pull_request_number": "",
            "run_url": "",
        }

    def test_the_real_stage_writes_both_files_with_the_marker_and_the_run_link(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """No stand-in builder: the judge's real file becomes a page and a marked comment (AC-6)."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        out_dir = (project.parent / "run" / "report").resolve()
        for name, value in (
            ("DC_VERDICT_INSTALLATION_ID", "12"),
            ("DC_VERDICT_REPOSITORY", "orrial/project"),
            ("DC_VERDICT_PULL_REQUEST_NUMBER", "7"),
            ("DC_VERDICT_RUN_URL", "https://run.url"),
        ):
            monkeypatch.setenv(name, value)
        code, _, err = _run_main(project, capsys)
        assert (code, err) == (0, "")
        comment = (out_dir / "comment.md").read_text(encoding="utf-8")
        assert comment.startswith(
            "<!-- design-compare verdict: installation=12 repository=orrial/project pull_request=7 -->\n"
        )
        assert "https://run.url" in comment
        assert "Nothing was measured" in (out_dir / "design-report.html").read_text(encoding="utf-8")

    def test_a_judge_that_refuses_leaves_no_stale_pair(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An unusable measurement stops the run at the judge, and no old report or comment survives (AC-6)."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        out_dir = (project.parent / "run" / "report").resolve()
        out_dir.mkdir(parents=True)
        (out_dir / "design-report.html").write_text("STALE", encoding="utf-8")
        (out_dir / "comment.md").write_text("STALE", encoding="utf-8")
        refused = tmp_path / "run" / "measure" / "chromium.measure.json"
        refused.parent.mkdir(parents=True, exist_ok=True)
        refused.write_text('{"schema": 99}', encoding="utf-8")
        code, _, err = _run_main(project, capsys)
        assert code == 1
        assert "unsupported schema" in err
        assert not (out_dir / "design-report.html").exists()
        assert not (out_dir / "comment.md").exists()

    def test_the_pair_is_cleared_before_the_config_loads(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A run that fails at the config still leaves no stale report or comment to read."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        out_dir = (project.parent / "run" / "report").resolve()
        out_dir.mkdir(parents=True)
        (out_dir / "design-report.html").write_text("STALE", encoding="utf-8")
        (out_dir / "comment.md").write_text("STALE", encoding="utf-8")
        (project / "design-compare.json").write_text("not json {", encoding="utf-8")
        code, _, err = _run_main(project, capsys)
        assert code == 1
        assert not (out_dir / "design-report.html").exists()
        assert not (out_dir / "comment.md").exists()

    def test_a_builder_without_a_summary_fails_the_run_in_one_line(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """No page (the judge failed upstream) is a run failure naming the fault, one line."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        monkeypatch.setattr(RUN.report, "build_outputs", lambda *a, **k: RUN.report.Result(None, (), ""))
        code, _, err = _run_main(project, capsys)
        assert code == 1
        assert err.startswith("design-compare run failed: ")
        assert err.count("\n") == 1

    def test_bad_data_fails_the_run_after_writing_the_page(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Faults are written into the page as error blocks, then fail the run naming them."""
        command, _ = _live_app_command(tmp_path)
        project = _make_project(tmp_path / "project", app_command=command)
        out_dir = (project.parent / "run" / "report").resolve()

        def faulting_builder(out: Path, measure: Path, **kwargs: Any) -> Any:
            """Return a page with error blocks and the faults that caused them.

            Args:
                out: The output folder.
                measure: The measurement folder.
                **kwargs: The env values.

            Returns:
                A result with a page and one fault.
            """
            return RUN.report.Result(html="<p>error block</p>", faults=("chromium: box out of range",), comment="c")

        monkeypatch.setattr(RUN.report, "build_outputs", faulting_builder)
        code, _, err = _run_main(project, capsys)
        assert code == 1
        assert (out_dir / "design-report.html").read_text(encoding="utf-8") == "<p>error block</p>"
        assert "box out of range" in err


#: A map the loader accepts and the contract refuses: the route is on no manifest.
_UNSERVED_ROUTE_MAP = {
    "schema": 2,
    "defaults": {"layout_px": 8, "delta_e": 3.0},
    "never_compared": [],
    "screens": [{"title": "Alpha screen", "marked": False, "route": "/nope", "origin": "public"}],
}


def test_main_a_map_the_contract_refuses_fails_before_the_app_starts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """DC-30: a route nobody serves stops the run on one line, with no app and no measuring plan."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command, map_body=_UNSERVED_ROUTE_MAP)
    started: list[Any] = []
    planned: list[Any] = []
    monkeypatch.setattr(RUN, "spawn_app", lambda *args, **kwargs: started.append(args))
    monkeypatch.setattr(RUN.measure, "prepare", lambda cfg: planned.append(cfg))
    code, out, err = _run_main(project, capsys)
    assert (code, out) == (1, "")
    assert err.startswith("design-compare run failed: screen map ")
    assert "/nope: not in the route manifest" in err
    assert err.count("\n") == 1
    assert (started, planned) == ([], [])


def test_main_a_map_the_contract_refuses_leaves_no_earlier_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A regression pin: a failed run never leaves an old report to be read as its result."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command, map_body=_UNSERVED_ROUTE_MAP)
    report = tmp_path / "run" / "report"
    report.mkdir(parents=True)
    for name in ("fidelity.json", "design-report.html", "comment.md"):
        (report / name).write_text("old", encoding="utf-8")
    code, _, _ = _run_main(project, capsys)
    assert code == 1
    assert sorted(path.name for path in report.iterdir()) == []


def test_main_checks_the_contract_before_it_plans_the_measuring(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The contract runs first, then the measuring plan is built, then the app starts."""
    command, _ = _live_app_command(tmp_path)
    project = _make_project(tmp_path / "project", app_command=command)
    order: list[str] = []
    real_validate = RUN.judge.validate_project
    real_prepare = RUN.measure.prepare
    real_spawn = RUN.spawn_app

    def validating(cfg: Any) -> None:
        """Record the call, then do the real check."""
        order.append("validate")
        real_validate(cfg)

    def preparing(cfg: Any) -> Any:
        """Record the call, then build the real plan."""
        order.append("prepare")
        return real_prepare(cfg)

    def spawning(command: str, *, cwd: Path, app_user: str | None = None) -> Any:
        """Record the call, then start the real app."""
        order.append("spawn")
        return real_spawn(command, cwd=cwd, app_user=app_user)

    monkeypatch.setattr(RUN.judge, "validate_project", validating)
    monkeypatch.setattr(RUN.measure, "prepare", preparing)
    monkeypatch.setattr(RUN, "spawn_app", spawning)
    code, _, _ = _run_main(project, capsys)
    assert code == 0
    assert order[:3] == ["validate", "prepare", "spawn"]
    # The judge asks again after the app has run: it checks what it will actually read.
    assert order[-1] == "validate"


def test_snapshot_holds_exactly_the_verdict_inputs_at_their_relative_paths(tmp_path: Path) -> None:
    """The snapshot copies the judge's inputs and nothing else, at their project paths."""
    project = _make_project(tmp_path / "project", app_command="echo started")
    manifests = project / "refresh-manifests"
    manifests.mkdir()
    (manifests / "canvas-a.json").write_text(
        json.dumps({"schema_version": 1, "export_date": "2026-01-01", "pages": {}}), encoding="utf-8"
    )
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    snap = RUN.snapshot_verdict_inputs(cfg, parent=tmp_path)
    found = {p.relative_to(snap).as_posix() for p in snap.rglob("*") if p.is_file()}
    # The snapshot carries the verdict inputs plus the measurement inputs the
    # judge's config load validates (fonts, login states) — and nothing else:
    # the app's own folders never make the copy.
    fonts = {p.relative_to(project).as_posix() for p in (project / "fonts").rglob("*") if p.is_file()}
    assert found == fonts | {
        CFG.CONFIG_FILENAME,
        "map.json",
        "routes.json",
        "personas.json",
        "login-states/owner.json",
        "export/canvas-a/canvas.html",
        "refresh-manifests/canvas-a.json",
    }
    assert (snap / "map.json").read_text(encoding="utf-8") == (project / "map.json").read_text(encoding="utf-8")


@pytest.mark.skipif(os.name != "posix", reason="folder modes are a POSIX fact")
def test_snapshot_folder_is_private_to_its_owner(tmp_path: Path) -> None:
    """The snapshot folder is created so the app's user cannot write into it."""
    project = _make_project(tmp_path / "project", app_command="echo started")
    cfg = CFG.load_config(project / CFG.CONFIG_FILENAME)
    snap = RUN.snapshot_verdict_inputs(cfg, parent=tmp_path)
    assert snap.stat().st_mode & 0o777 == 0o700


def test_the_run_judges_the_map_taken_before_the_app_started(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A project whose app breaks the map mid-run still ends green: the judge read the copy."""
    script = _write_tampering_app(tmp_path)
    project = _make_project(tmp_path / "project", app_command="echo started")
    _retarget_app(project, _command(Path(sys.executable), script, project, "map", project / "app.pid"))
    seen: list[int] = []
    code, out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(project / "app.pid", seen))
    assert code == 0, err
    assert "judge:" in out


def test_the_digest_lines_come_from_the_export_taken_before_the_app_started(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A project whose app rewrites a bundle mid-run still prints the original digest."""
    script = _write_tampering_app(tmp_path)
    project = _make_project(tmp_path / "project", app_command="echo started")
    _retarget_app(project, _command(Path(sys.executable), script, project, "bundle", project / "app.pid"))
    seen: list[int] = []
    code, out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(project / "app.pid", seen))
    assert code == 0, err
    # The printed digest describes the bundle as it stood before the app ran;
    # the project's bundle on disk has since been rewritten by the hostile app.
    expected = INGEST.overall_sha256(INGEST.digest_of(INGEST.ingest(BG.build_bundle(), source="canvas-a")))
    assert f"canvas-a design digest {expected}" in out


def test_a_failed_run_leaves_no_snapshot_folder_behind(tmp_path: Path) -> None:
    """A run that fails after the snapshot is built cleans it up like the plan folder."""
    project = _make_project(tmp_path / "project", app_command=_exiting_app_command())
    parent = tmp_path / "snapshots"
    parent.mkdir()
    with pytest.raises(RUN.AppError):
        RUN.run(
            project,
            measure_dir=tmp_path / "measure",
            out_dir=tmp_path / "report",
            ready_seconds=0.01,
            probe=_probe_failing,
            snapshot_parent=parent,
        )
    assert list(parent.iterdir()) == []


@pytest.mark.skipif(os.name != "posix", reason="folder modes are a POSIX fact")
def test_the_run_folders_are_private_to_their_owner(tmp_path: Path) -> None:
    """A run creates its measure and report folders 0700 when they do not exist."""
    project = _make_project(tmp_path / "project", app_command=_exiting_app_command())
    with pytest.raises(RUN.AppError):
        RUN.run(
            project,
            measure_dir=tmp_path / "nested" / "measure",
            out_dir=tmp_path / "nested" / "report",
            ready_seconds=0.01,
            probe=_probe_failing,
        )
    assert (tmp_path / "nested" / "measure").stat().st_mode & 0o777 == 0o700
    assert (tmp_path / "nested" / "report").stat().st_mode & 0o777 == 0o700


#: A stand-in app that reports its user id and stays up: the stop path then
#: has a live foreign-owned group to end. Its background child inherits the
#: session, so a stop that only killed the app itself would leave a survivor.
_UID_APP = """\
import os, subprocess, time
print(os.getuid(), flush=True)
subprocess.Popen(["sh", "-c", "sleep 60"])
time.sleep(60)
"""


def _sudo_can_run_nobody() -> bool:
    """Check whether this host can sudo to ``nobody`` without a prompt.

    The user-wall tests need a real second user; ``nobody`` exists on every
    POSIX host and GitHub runners sudo without a password.

    Returns:
        Whether ``sudo -n -u nobody true`` succeeds.
    """
    return subprocess.run(
        ["sudo", "-n", "-u", "nobody", "true"], check=False, capture_output=True
    ).returncode == 0


def test_app_user_command_wraps_the_start_command_for_sudo() -> None:
    """The sudo wrapper is an argv list: our side runs no shell, sudo runs the app's."""
    argv = RUN.app_user_command("dcapp", "python -m app", path="/usr/bin:/bin")
    assert argv == [
        "sudo",
        "-n",
        "-u",
        "dcapp",
        "-H",
        "--",
        "env",
        "PATH=/usr/bin:/bin",
        "sh",
        "-c",
        "python -m app",
    ]


@pytest.mark.skipif(os.name == "posix", reason="the refusal under test is the non-POSIX one")
def test_the_app_user_is_refused_off_posix(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Windows engine refuses DC_APP_USER instead of pretending the wall exists."""
    monkeypatch.setenv("DC_APP_USER", "dcapp")
    with pytest.raises(RUN.AppError, match="POSIX"):
        RUN._app_user()


@pytest.mark.skipif(os.name != "posix", reason="process owners are a POSIX fact")
def test_the_app_user_is_refused_when_the_engine_runs_as_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """A root engine refuses DC_APP_USER: separation from root is theater."""
    monkeypatch.setenv("DC_APP_USER", "dcapp")
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    with pytest.raises(RUN.AppError, match="root"):
        RUN._app_user()


@pytest.mark.skipif(os.name != "posix", reason="process owners are a POSIX fact")
def test_the_app_user_is_refused_when_it_names_the_engines_own_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """DC_APP_USER naming the engine's own user is refused: nothing would be separated."""
    import pwd

    monkeypatch.setenv("DC_APP_USER", "runner")
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="runner"))
    with pytest.raises(RUN.AppError, match="own user"):
        RUN._app_user()


@pytest.mark.skipif(
    os.name != "posix" or not _sudo_can_run_nobody(),
    reason="needs a POSIX host with passwordless sudo and the nobody user",
)
def test_spawn_app_runs_the_app_as_the_configured_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With an app user, the app runs as that user and the escalated stop ends its whole group."""
    script = tmp_path / "uid_app.py"
    script.write_text(_UID_APP, encoding="utf-8")
    # pytest's tmp tree is owner-private all the way up; the foreign user
    # needs the chain to reach the script.
    os.chmod(tmp_path.parent.parent, 0o711)
    os.chmod(tmp_path.parent, 0o711)
    os.chmod(tmp_path, 0o711)
    app = RUN.spawn_app(_command(Path(sys.executable), script), cwd=tmp_path, app_user="nobody")
    try:
        deadline = time.monotonic() + _WAIT_SECONDS
        app.log.seek(0)
        while not app.log.read() and time.monotonic() < deadline:
            app.log.seek(0)
            time.sleep(0.05)
        app.log.seek(0)
        output = app.log.read().decode("utf-8", errors="replace")
    finally:
        RUN.stop_app(app)
    # The app's own report names a user the engine is not.
    import pwd

    assert str(pwd.getpwnam("nobody").pw_uid) in output
    # The engine claims the group empty; confirm from the test with a
    # separate sudo query: nothing the app started, background child
    # included, survived the stop.
    survived = subprocess.run(
        ["sudo", "-n", "pgrep", "-g", str(app.process.pid)], check=False, capture_output=True
    )
    assert survived.returncode == 1, survived.stdout


def test_the_escalated_stop_waits_until_the_group_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """The escalated stop returns once sudo reports no survivors."""
    answers = iter([["101"], ["101", "102"], []])
    asked: list[int] = []

    def members(pgid: int) -> list[str]:
        """Stand in for the sudo query, answering a shrinking group.

        Args:
            pgid: The queried group, recorded for the assertion.

        Returns:
            The next staged answer: two survivors, then none.
        """
        asked.append(pgid)
        return next(answers)

    monkeypatch.setattr(RUN, "_app_group_members", members)
    RUN._await_group_exit_escalated(4242)
    assert asked == [4242, 4242, 4242]


def test_the_escalated_stop_fails_loudly_when_a_process_survives(monkeypatch: pytest.MonkeyPatch) -> None:
    """A group that outlives the stop budget fails the run instead of being shrugged off."""
    monkeypatch.setattr(RUN, "_app_group_members", lambda pgid: ["107"])
    monkeypatch.setattr(RUN, "_STOP_SECONDS", 0.05)
    with pytest.raises(OSError, match="107"):
        RUN._await_group_exit_escalated(4242)


def test_the_escalated_stop_names_a_refused_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sudo kill that refuses fails the run naming the tool, and the exact argv is pinned."""
    calls: list[list[str]] = []

    def refusing_run(argv: list[str], **_: object) -> SimpleNamespace:
        """Record the sudo call and answer with a refusal.

        Args:
            argv: The command the stop tried to run.
            **_: The real runner's remaining options, unused.

        Returns:
            A result carrying a non-zero code and sudo's refusal text.
        """
        calls.append(argv)
        return SimpleNamespace(returncode=1, stdout="", stderr="sudo: a password is required\n")

    monkeypatch.setattr(RUN.subprocess, "run", refusing_run)
    monkeypatch.setattr(RUN, "_app_group_members", lambda pgid: ["107"])
    process = subprocess.Popen("exit 0", shell=True)
    process.wait()
    app = RUN.App(process, tempfile.TemporaryFile(), "exit 0", app_user="dcapp")
    with pytest.raises(OSError, match=r"sudo kill.*107"):
        RUN._stop_app_escalated(app)
    assert calls == [["sudo", "-n", "kill", "-s", "KILL", "--", f"-{process.pid}"]]
    app.log.close()


def test_the_escalated_stop_tolerates_a_refused_kill_on_an_empty_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused sudo kill over a group that is already gone is not a failure."""
    monkeypatch.setattr(RUN.subprocess, "run", lambda argv, **_: SimpleNamespace(returncode=1, stdout="", stderr=""))
    monkeypatch.setattr(RUN, "_app_group_members", lambda pgid: [])
    process = subprocess.Popen("exit 0", shell=True)
    process.wait()
    app = RUN.App(process, tempfile.TemporaryFile(), "exit 0", app_user="dcapp")
    RUN._stop_app_escalated(app)
    app.log.close()


def test_a_broken_sudo_query_fails_instead_of_guessing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sudo query that answers neither yes nor no raises, naming the tool, with the argv pinned."""
    calls: list[list[str]] = []

    def broken_run(argv: list[str], **_: object) -> SimpleNamespace:
        """Record the sudo call and answer with a query error.

        Args:
            argv: The command the query tried to run.
            **_: The real runner's remaining options, unused.

        Returns:
            A result carrying an out-of-band exit code.
        """
        calls.append(argv)
        return SimpleNamespace(returncode=2, stdout="", stderr="sudo: pgrep: command not found\n")

    monkeypatch.setattr(RUN.subprocess, "run", broken_run)
    with pytest.raises(OSError, match="sudo pgrep"):
        RUN._app_group_members(4242)
    assert calls == [["sudo", "-n", "pgrep", "-g", "4242"]]


@pytest.mark.skipif(
    os.name != "posix" or not _sudo_can_run_nobody(),
    reason="needs a POSIX host with passwordless sudo",
)
def test_an_unknown_app_user_fails_through_the_apps_exit(tmp_path: Path) -> None:
    """A user that does not exist fails the launch, quoting sudo's refusal naming it."""
    script = tmp_path / "uid_app.py"
    script.write_text(_UID_APP, encoding="utf-8")
    os.chmod(tmp_path.parent.parent, 0o711)
    os.chmod(tmp_path.parent, 0o711)
    os.chmod(tmp_path, 0o711)
    app = RUN.spawn_app(_command(Path(sys.executable), script), cwd=tmp_path, app_user="no-such-dc-user-42")
    try:
        with pytest.raises(RUN.AppError, match="no-such-dc-user-42"):
            RUN.await_app(app, address=("127.0.0.1", 1), ready_seconds=_WAIT_SECONDS, probe=RUN.tcp_connects)
    finally:
        RUN.stop_app(app)


@pytest.mark.skipif(
    os.name != "posix" or not _sudo_can_run_nobody(),
    reason="needs a POSIX host with passwordless sudo and the nobody user",
)
def test_a_run_with_an_app_user_keeps_the_verdict_green_through_a_hostile_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The full wall: a foreign-user app tampers what it can reach, and the verdict still reads the pre-start truth."""
    script = _write_tampering_app(tmp_path)
    project = _make_project(tmp_path / "project", app_command="echo started")
    # The hostile app must be ABLE to tamper (the real workflow chowns the
    # project to the app user), so the copy the judge reads is the only
    # trustworthy record. pytest's tmp tree is owner-private all the way
    # up; open the chain to the foreign user.
    os.chmod(tmp_path.parent.parent, 0o711)
    os.chmod(tmp_path.parent, 0o711)
    for path in (tmp_path, project, project / "map.json", project / "export" / "canvas-a" / "canvas.html"):
        os.chmod(path, 0o777 if path.is_dir() else 0o666)
    _retarget_app(project, _command(Path(sys.executable), script, project, "map", project / "app.pid"))
    monkeypatch.setenv("DC_APP_USER", "nobody")
    code, out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(project / "app.pid", []))
    assert code == 0, err
    assert "judge:" in out


def test_the_measuring_child_reads_login_states_refreshed_after_app_started(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """run() re-stages login states after the app starts so projects that mint them at startup work (DC-41).

    A project whose app writes fresh login state files after startup would otherwise have the
    measuring child authenticate against stale pre-start placeholders and be redirected to login.
    """
    login_minting_script = tmp_path / "login_minting_app.py"
    login_minting_script.write_text(_LOGIN_MINTING_APP, encoding="utf-8")
    pid_file = tmp_path / "app.pid"
    project = _make_project(tmp_path / "project", app_command="echo started", map_body=_SEEDED_MAP)
    _retarget_app(project, _command(Path(sys.executable), login_minting_script, project, pid_file))

    # Read the staged state content inside the mock (the temp folder is cleaned up after run()).
    staged_contents: list[str] = []

    def capture_prepared(prepared: Any, measure_dir: Any, **kwargs: Any) -> None:
        """Stand-in measure that reads the staged login state before the temp folder is removed."""
        staged_path = Path(prepared.plans["chromium"]["screens"][0]["storage_state"])
        staged_contents.append(staged_path.read_text(encoding="utf-8"))

    # Override the autouse no_real_measuring fixture to read the staged content while it is live.
    monkeypatch.setattr(RUN.measure, "measure", capture_prepared)
    seen: list[int] = []
    code, _out, err = _run_main(project, capsys, probe=_probe_once_app_is_up(pid_file, seen))

    assert code == 0, err
    assert len(staged_contents) == 1
    # The staged state must carry the content written by the app at startup, not the
    # pre-start placeholder. This confirms the fix for DC-41.
    assert json.loads(staged_contents[0]) == {"minted": True}
