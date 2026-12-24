"""The engine's config-driven run: load the project, start its app, run the stages (DC-21, M6b).

One command serves the reusable workflow and a developer's terminal
(R-G1, R-G3): ``python engine/run.py [PROJECT_DIR] --measure-dir DIR
--out-dir DIR`` loads ``design-compare.json`` from the project root,
builds the measuring plan (before anything is started, so a broken
project never starts an app), starts the project's app with the
config's start command, waits until the app answers at its configured
``app_origin`` — a plain TCP readiness check, the seam M6b recorded —
runs the stages while the app is up (the design digest per canvas,
then the measuring stage), stops the app, and has :mod:`judge` judge
the measurements. The judge reads only files, so it runs after the app
is stopped.

The app runs in a cell (DC-34): the judge and the design digests read a
snapshot of the verdict inputs taken before the app starts, so a project
app that rewrites its own files judges nothing; and when ``DC_APP_USER``
names a user, the app starts as that user behind ``sudo``, so it cannot
reach the engine's files or processes at all — and the escalated stop
verifies, with a root query, that nothing it started survived.

Every missing prerequisite fails loudly on one line that names the gap
(R-G2): the config's own failures (no map, no export folder, absent
config) come from :mod:`config` and stop the run before anything is
started; an app that exits during startup, or before the stages end,
raises :class:`AppError` carrying the command, its exit code and its
last output lines. The app is stopped on every path. Stdlib-only, like
every engine module.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import IO

import config
import ingest
import judge
import measure
import report

#: How long the app has to answer at its configured address before the
#: run gives up on it. Readiness replaced M6b's five-second exit window:
#: "started" now means "answers where the config says it answers".
READY_SECONDS = 60.0
#: How often readiness asks.
_READY_POLL_SECONDS = 0.1
#: How many of the app's last output lines a start failure quotes.
_OUTPUT_TAIL_LINES = 20
#: How many characters of each quoted output line are kept.
_OUTPUT_LINE_CHARS = 200
#: The longest a stop waits for killed processes to be gone.
_STOP_SECONDS = 5.0
#: How often a stop asks whether they are.
_STOP_POLL_SECONDS = 0.02

#: A readiness probe: given the address the config resolved, whether
#: something answers there. A plain TCP connect by default; injectable
#: so tests depend on neither timing nor ports.
ReadinessProbe = Callable[[str, int], bool]


class AppError(Exception):
    """The project app did not start or stay up, or cannot be separated to its own user; the message names the fault."""


class JudgeError(Exception):
    """The judge reported a broken pipeline; the message is the judge's own."""


class ReportError(Exception):
    """The report stage reported bad data or no fidelity.json; the message names the fault."""


@dataclass(frozen=True)
class App:
    """A project app that has been launched.

    Attributes:
        process: The launched process (the platform shell running the start command,
            or ``sudo`` when the app runs as its own user).
        log: The temporary file receiving the app's output.
        command: The start command the config named.
        app_user: The user the app runs as when ``DC_APP_USER`` separated it;
            ``None`` for a same-uid run.
    """

    process: subprocess.Popen[bytes]
    log: IO[bytes]
    command: str
    app_user: str | None = None


def app_user_command(user: str, command: str, *, path: str) -> list[str]:
    """Wrap a start command so sudo runs it as ``user`` without a shell of our own.

    The engine executes the returned argv list directly: its own side never
    interprets the app's command, so no engine-controlled quoting decides
    what the app may run. ``-H`` gives the user its own HOME, ``env`` hands
    it the engine's PATH (sudo resets the environment otherwise), and
    ``-n`` refuses to prompt — a sudo that wants a password fails loudly
    instead of hanging the run.

    Args:
        user: The user the app runs as.
        command: The config's ``app_start_command`` (the app's own shell line).
        path: The engine's ``PATH`` to hand the app.

    Returns:
        The argv list to execute.
    """
    return ["sudo", "-n", "-u", user, "-H", "--", "env", f"PATH={path}", "sh", "-c", command]


def _app_user() -> str | None:
    """Resolve ``DC_APP_USER``, refusing the settings that defeat the user wall.

    ``main()`` is the only reader: everything downstream takes the
    resolved user as a plain argument. The wall only separates when the
    engine is a plain user and the app gets a different one; anything
    else is refused loudly rather than pretending (DC-34). An unknown
    user is not checked here: ``sudo`` fails the launch, and the app's
    exit path names the command.

    Returns:
        The user the app runs as, or ``None`` for today's same-uid run.

    Raises:
        AppError: When ``DC_APP_USER`` is set where it cannot work: off
            POSIX, on a root engine, or naming the engine's own user.
    """
    user = os.environ.get("DC_APP_USER") or None
    if user is None:
        return None
    if os.name != "posix":
        raise AppError(f"cannot run the app as user {user!r}: DC_APP_USER is POSIX-only and this host is {os.name}")
    import pwd

    if os.geteuid() == 0:
        raise AppError(
            f"cannot run the app as user {user!r}: the engine itself runs as root, "
            "so the user wall would be theater"
        )
    if pwd.getpwuid(os.geteuid()).pw_name == user:
        raise AppError(
            f"cannot run the app as user {user!r}: that is the engine's own user, "
            "and the app would keep every engine permission"
        )
    return user


def spawn_app(command: str, *, cwd: Path, app_user: str | None = None) -> App:
    """Launch the project's app start command in its own session.

    With an ``app_user``, the command runs as that user behind ``sudo``
    (DC-34): the app cannot touch the engine's files or processes, and
    its group is ended by an escalated stop.

    Args:
        command: The config's ``app_start_command``.
        cwd: The project root; the command runs there.
        app_user: The user to run the app as, resolved by the caller;
            ``None`` keeps the engine's own user. ``run()`` takes it from
            ``main()``, the only place ``DC_APP_USER`` is read.

    Returns:
        The launched app, carrying the user it was separated to.

    Raises:
        OSError: When the platform shell cannot be started.
    """
    # A file, never a pipe (an undrained pipe blocks the app); stop_app closes it.
    log = tempfile.TemporaryFile()  # noqa: SIM115
    # One session per app, so stop_app can end the shell and all it started together.
    if app_user is None:
        process = subprocess.Popen(
            command,
            shell=True,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    else:
        # sudo is the session leader, so the app's group is sudo's pid and
        # the escalated stop can reach every process the app started.
        process = subprocess.Popen(
            app_user_command(app_user, command, path=os.environ.get("PATH", "")),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return App(process, log, command, app_user=app_user)


def tcp_connects(host: str, port: int) -> bool:
    """Make one plain TCP connection attempt to the address.

    A connect is a liveness probe, not a request: ``socket`` stays
    outside the engine's fetch-client ban, and no HTTP client is needed
    to learn that the app's port answers.

    Args:
        host: The host to connect to (from the config's ``app_origin``).
        port: The port to connect to.

    Returns:
        Whether the connection succeeded.
    """
    try:
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except OSError:
        return False


def exit_code_within(process: subprocess.Popen[bytes], seconds: float) -> int | None:
    """Wait up to ``seconds`` for a process to exit.

    Args:
        process: The process to watch.
        seconds: The longest time to wait.

    Returns:
        The exit code as soon as the process ends, or ``None`` when it is
        still running after ``seconds``.
    """
    try:
        return process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return None


def await_app(
    app: App,
    *,
    address: tuple[str, int],
    ready_seconds: float = READY_SECONDS,
    probe: ReadinessProbe = tcp_connects,
) -> None:
    """Wait until the app answers at its address, and fail while it does not.

    "App started" (M3b) means the app has not exited and something
    accepts connections where the config's ``app_origin`` names. An app
    that exits while it is waited for keeps today's failure, naming its
    command, exit code and output.

    Args:
        app: The launched app.
        address: The ``(host, port)`` pair the config resolved from ``app_origin``.
        ready_seconds: How long the app has to answer.
        probe: The readiness probe; injectable so tests depend on neither
            timing nor ports.

    Raises:
        AppError: When the app exited before answering, or never answered
            within ``ready_seconds``.
    """
    host, port = address
    deadline = time.monotonic() + ready_seconds
    while True:
        # An app that died along the way fails with its own words, not as "no answer".
        code = app.process.poll()
        if code is not None:
            raise _exit_error(app, code, "did not start")
        if probe(host, port):
            return
        if time.monotonic() >= deadline:
            raise AppError(
                f"the app never answered at {host}:{port} within {ready_seconds:.0f} s "
                f"(app_origin in {config.CONFIG_FILENAME})"
            )
        time.sleep(_READY_POLL_SECONDS)


def check_app_still_up(app: App) -> None:
    """Fail if the app is no longer running.

    Args:
        app: The launched app.

    Raises:
        AppError: When the app has exited.
    """
    code = app.process.poll()
    if code is not None:
        raise _exit_error(app, code, "did not stay up")


def _exit_error(app: App, code: int, what: str) -> AppError:
    """Build the one-line failure for an app that exited when it should be running.

    Args:
        app: The launched app.
        code: The exit code it ended with.
        what: What it failed to do, completing "the app ...".

    Returns:
        The error naming the command, the exit code and the app's last output lines.
    """
    # The app's own words are the best name for the gap; the report stays on one line.
    app.log.seek(0)
    lines = app.log.read().decode("utf-8", errors="replace").strip().splitlines()
    tail = " | ".join(line[:_OUTPUT_LINE_CHARS] for line in lines[-_OUTPUT_TAIL_LINES:]) or "(no output)"
    command = " ".join(app.command.splitlines())
    return AppError(
        f"the app {what}: {command} exited with code {code} "
        f"(the start command must keep the app running in the foreground). App output: {tail}"
    )


def _await_group_exit(group: int) -> None:
    """Wait, for at most ``_STOP_SECONDS``, until a killed process group is empty.

    A kill is not instant: a server can hold its port a moment longer. A
    dead process nobody collects keeps its group alive, and the wait cannot
    tell it from one still exiting, so running out of time is not an error.

    Args:
        group: The process group that was killed.

    Raises:
        PermissionError: When the group still refuses the query at the end of the wait.
    """
    refused: PermissionError | None = None
    deadline = time.monotonic() + _STOP_SECONDS
    while time.monotonic() < deadline:
        try:
            os.killpg(group, 0)
            refused = None
        except ProcessLookupError:
            return
        except PermissionError as exc:
            # macOS answers this while only dead, uncollected processes are left.
            refused = exc
        time.sleep(_STOP_POLL_SECONDS)
    if refused is not None:
        raise refused


def _app_group_members(pgid: int) -> list[str]:
    """List the processes still in the app's group, asking sudo for the truth.

    The engine's own user cannot signal another user's processes, so the
    escalated stop verifies emptiness with a root query instead of the
    same-uid signal-0 trick (DC-34). ``pgrep`` counts unreaped zombies as
    found; the seconds of reap lag are what the stop budget absorbs.

    Args:
        pgid: The app's process group (the sudo monitor's pid).

    Returns:
        The surviving pids, empty when the group is gone.

    Raises:
        OSError: When the query itself breaks (pgrep exit 2 or worse).
    """
    asked = subprocess.run(
        ["sudo", "-n", "pgrep", "-g", str(pgid)],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    if asked.returncode == 1:
        return []
    if asked.returncode != 0:
        detail = " ".join(asked.stderr.split()) or "(no stderr)"
        raise OSError(
            f"cannot verify the app stopped: sudo pgrep -g {pgid} failed with code "
            f"{asked.returncode}: {detail}"
        )
    return asked.stdout.split()


def _await_group_exit_escalated(pgid: int) -> None:
    """Wait, for at most ``_STOP_SECONDS``, until sudo reports the group empty.

    Unlike the same-uid wait, this poll has ground truth, so a group that
    survives the budget fails the run loudly: a surviving app process is
    exactly what a verdict run may not shrug off (DC-34).

    Args:
        pgid: The app's process group.

    Raises:
        OSError: When processes survive the budget, or the query breaks.
    """
    deadline = time.monotonic() + _STOP_SECONDS
    while True:
        members = _app_group_members(pgid)
        if not members:
            return
        if time.monotonic() >= deadline:
            raise OSError(
                f"the app's processes survived SIGKILL in group {pgid}: {' '.join(members)}"
            )
        time.sleep(_STOP_POLL_SECONDS)


def _stop_app_escalated(app: App) -> None:
    """Kill the app's group via sudo and verify the group is really empty.

    Args:
        app: The launched app (spawned under ``DC_APP_USER``).

    Raises:
        OSError: When the kill fails with processes still alive, or the
            verification fails.
    """
    pgid = app.process.pid
    killed = subprocess.run(
        ["sudo", "-n", "kill", "-s", "KILL", "--", f"-{pgid}"],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    if killed.returncode != 0:
        # An already-empty group refuses the kill ("no such process"); the
        # poll is the ground truth either way.
        members = _app_group_members(pgid)
        if members:
            detail = " ".join(killed.stderr.split()) or "(no stderr)"
            raise OSError(
                f"cannot stop the app: sudo kill -s KILL -- -{pgid} failed with code "
                f"{killed.returncode}: {detail}; still alive: {' '.join(members)}"
            )
    app.process.wait()
    _await_group_exit_escalated(pgid)


def stop_app(app: App) -> None:
    """Stop the app together with every process it started, and close its log.

    On Windows a command that already exited leaves nothing to walk, so a
    server it started in the background keeps running.

    Args:
        app: The launched app; it may already have exited.

    Raises:
        OSError: When the app cannot be stopped.
    """
    try:
        # The server is the shell's child, so end the whole tree, never only the shell.
        if os.name == "nt":
            if app.process.poll() is None:
                killed = subprocess.run(
                    ["taskkill", "/PID", str(app.process.pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                    text=True,
                    errors="replace",
                )
                # Waiting on a process that survived would hang the run forever.
                if killed.returncode != 0 and exit_code_within(app.process, _STOP_SECONDS) is None:
                    raise OSError(f"cannot stop the app: {' '.join(killed.stderr.split())}")
        elif app.app_user is not None:
            # The engine cannot signal another user's processes: the kill and
            # the emptiness check both go through sudo (DC-34).
            _stop_app_escalated(app)
        else:
            # The group can outlive the shell, so signal it even after the shell exited.
            try:
                os.killpg(app.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                # macOS refuses a group holding only a dead shell; a live one is a real refusal.
                if app.process.poll() is None:
                    raise
            app.process.wait()
            # The shell is collected; the processes it started may still be exiting.
            _await_group_exit(app.process.pid)
    finally:
        app.log.close()


def design_digests(cfg: config.Config) -> list[tuple[str, str]]:
    """Run the stages that exist today on every canvas: ingest, then the design digest.

    Args:
        cfg: The loaded project config.

    Returns:
        ``(canvas name, design digest)`` pairs in canvas order.

    Raises:
        ingest.IngestError: When a canvas bundle cannot be ingested; the message names the canvas.
    """
    pairs: list[tuple[str, str]] = []
    for canvas in cfg.canvases:
        # Bytes ingest cannot decode surface as plain errors: name the canvas for those too.
        try:
            unpacked = ingest.ingest(canvas.bundle.read_text(encoding="utf-8"), source=canvas.name)
            digest = ingest.overall_sha256(ingest.digest_of(unpacked))
        except (ValueError, TypeError) as exc:
            raise ingest.IngestError(f"{canvas.name}: {exc}") from exc
        pairs.append((canvas.name, digest))
    return pairs


def run_judge(config_file: Path, measure_dir: Path, out_dir: Path, *, today: date | None = None) -> str:
    """Run the judge on the measurements, as its own command line does.

    Args:
        config_file: The project's config file.
        measure_dir: The folder of measurement files; it may not exist yet.
        out_dir: Where the judge writes its reports.
        today: The run's date, injectable so tests never depend on the clock;
            the judge reads the UTC clock when omitted (M4a).

    Returns:
        The judge's one-line summary, one staleness line per canvas, and a notice
        line when it read no measurement.

    Raises:
        JudgeError: When the judge reports unusable input, a tolerance conflict or a stale map.
        OSError: When the reports cannot be written.
    """
    # The judge speaks on stderr; capture it so a failure stays one line.
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        # "flag=value" keeps a folder starting with "-" from being read as an option.
        code = judge.main([f"--config={config_file}", f"--measure-dir={measure_dir}", f"--out-dir={out_dir}"], today=today)
    if code != 0:
        # A cause can quote text from the project's files; the failure stays one line.
        raise JudgeError(" ".join(said.getvalue().split()))
    # The staleness lines are one per canvas: they keep their own lines where people read them.
    report = "\n".join(line for line in (raw.strip() for raw in said.getvalue().splitlines()) if line)
    # A green run that compared nothing must say so where people read it.
    if not json.loads((out_dir / "fidelity.json").read_text(encoding="utf-8"))["projects"]:
        report += (
            f"\nnothing was measured: no measurement files in {measure_dir}, "
            "so this run did not check the design"
        )
    return report


def build_reports(out_dir: Path, measure_dir: Path) -> None:
    """Build the report and the comment into the output folder (DC-16, F5).

    The stage is silent on success: the run command's output is pinned
    byte-for-byte on the sample project. A fault (bad data the page shows as
    error blocks) is raised after both files are written, so the reader sees
    the blocks and the run still fails.

    Args:
        out_dir: The folder the judge wrote its reports into; the report and
            the comment land beside them.
        measure_dir: The measurement folder, whose pictures the report shows.

    Raises:
        ReportError: When the judge left no fidelity.json (nothing to report) or
            the records carry bad data (the page names every fault).
    """
    out_dir = Path(out_dir)
    measure_dir = Path(measure_dir)
    result = report.build_outputs(
        out_dir,
        measure_dir,
        installation_id=os.environ.get("DC_VERDICT_INSTALLATION_ID", ""),
        repository=os.environ.get("DC_VERDICT_REPOSITORY", ""),
        pull_request_number=os.environ.get("DC_VERDICT_PULL_REQUEST_NUMBER", ""),
        run_url=os.environ.get("DC_VERDICT_RUN_URL", ""),
    )
    if result.html is None:
        raise ReportError("the judge left no fidelity.json; there is nothing to report")
    # newline="\n": the page's CSP names its script by the hash of the exact
    # bytes, so the file on disk must carry the same line endings the hash was
    # taken over — Windows' default translation would break the script (the
    # carried browser check exists to catch exactly this).
    (out_dir / report.REPORT_NAME).write_text(result.html, encoding="utf-8", newline="\n")
    (out_dir / report.COMMENT_NAME).write_text(result.comment, encoding="utf-8", newline="\n")
    if result.faults:
        raise ReportError("; ".join(result.faults))


def snapshot_verdict_inputs(cfg: config.Config, *, parent: Path | None = None) -> Path:
    """Copy the verdict inputs into a private folder, before the app starts.

    The judge re-reads the map, the route manifest, the persona list, the
    design export and the refresh manifests after the app has run; an app
    that rewrites them would otherwise be judging itself (DC-34). The
    snapshot is taken once, before :func:`spawn_app`, and the judge and the
    design digests read only the copy. The font folder and the login storage
    states come along because the judge's own config load validates their
    existence under the config's root: a snapshot without them could not be
    judged at all.

    Args:
        cfg: The loaded project config.
        parent: Where the snapshot folder is created; the system temp
            directory when omitted. Injectable so tests can inspect and
            count the snapshots a run leaves behind.

    Returns:
        The snapshot folder's path, laid out like the project root.

    Raises:
        OSError: When the snapshot folder cannot be created or copied; the
            partial snapshot is removed first.
    """
    snap = Path(tempfile.mkdtemp(prefix="dc-verdict-inputs-", dir=parent))
    try:
        # Files and folders copy at their project-relative spots, so the
        # judge's second config load resolves every path inside the copy.
        for source, relative in (
            (cfg.project_root / config.CONFIG_FILENAME, config.CONFIG_FILENAME),
            (cfg.map_file, cfg.map_path),
            (cfg.route_manifest_file, cfg.route_manifest_path),
            (cfg.persona_list_file, cfg.persona_list_path),
        ):
            target = snap / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        # dirs_exist_ok=True handles the case where map_path, route_manifest_path, or
        # persona_list_path are inside design_export_path: the loop above creates the
        # directory as a parent before copytree runs (DC-67).
        shutil.copytree(cfg.design_export, snap / cfg.design_export_path, dirs_exist_ok=True)
        # Measurement inputs: the judge's config load validates the font
        # folder and every login storage state under the config's root.
        shutil.copytree(cfg.font_source_dir, snap / cfg.font_source)
        for relative in cfg.login_storage_state_paths.values():
            source = cfg.project_root / relative
            target = snap / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        # Refresh manifests exist per canvas export (M4a); a project without
        # any has nothing to snapshot. The folder name follows config.py's
        # convention rather than a shared constant, matching its literals.
        manifests = cfg.project_root / "refresh-manifests"
        if manifests.exists():
            shutil.copytree(manifests, snap / "refresh-manifests")
    except BaseException:
        shutil.rmtree(snap, ignore_errors=True)
        raise
    return snap


def run(
    project_root: Path,
    *,
    measure_dir: Path,
    out_dir: Path,
    ready_seconds: float = READY_SECONDS,
    probe: ReadinessProbe = tcp_connects,
    today: date | None = None,
    snapshot_parent: Path | None = None,
    app_user: str | None = None,
) -> tuple[list[tuple[str, str]], str]:
    """Run the engine against a project: config, plan, app, stages, stop, judge.

    Args:
        project_root: The folder holding ``design-compare.json``.
        measure_dir: The folder of measurement files.
        out_dir: Where the judge writes its reports.
        ready_seconds: How long the app has to answer at its address.
        probe: The readiness probe; injectable so tests depend on
            neither timing nor ports.
        today: The run's date, injectable so tests never depend on the clock;
            the judge reads the UTC clock when omitted (M4a).
        snapshot_parent: Where the verdict-input snapshot is created;
            injectable so tests can verify the snapshot's lifecycle.
        app_user: The user to run the app as (DC-34); ``None`` keeps the
            engine's own user. ``main()`` resolves it from ``DC_APP_USER``.

    Returns:
        ``(canvas name, design digest)`` pairs in canvas order, and the judge's report.

    Raises:
        JudgeError: When the judge reports a broken pipeline.
        judge.InputError: When the map breaks the contract (:func:`judge.validate_project`), before the
            app starts, or the measuring plan cannot be built from it.
        config.ConfigError: When the config or a source it names is missing or invalid.
        AppError: When the app exited instead of answering, or died before the stages ended.
        measure.MeasureError: When the measuring stage reports a broken pipeline.
        ingest.IngestError: When a canvas bundle cannot be ingested.
        OSError: When the app cannot be launched or stopped, or the verdict-input
            snapshot cannot be taken.
    """
    # A run that fails early must leave no earlier report to be read as its result.
    # Every folder is resolved: the measuring child runs with its own working
    # directory, so every path the run hands it must be absolute.
    project_root = Path(project_root).resolve()
    measure_dir = Path(measure_dir).resolve()
    out_dir = Path(out_dir).resolve()
    # Engine-owned folders are private to their owner (DC-34): a same-uid
    # app could otherwise read the measurements or drop files into the
    # report. Only a folder the engine creates is chmod'd; the workflow's
    # own hand-over folder arrives already 0700.
    for directory in (measure_dir, out_dir):
        if not directory.exists():
            directory.mkdir(parents=True)
            if os.name != "nt":
                directory.chmod(0o700)
    judge._clear_outputs(out_dir)
    # The report pair is the report stage's own output (DC-16, F5): a run
    # that fails anywhere leaves no earlier report or comment to read.
    for name in (report.REPORT_NAME, report.COMMENT_NAME):
        path = out_dir / name
        if path.exists():
            path.unlink()
    # The config and the measuring plan load before anything is started,
    # so a missing prerequisite or a persona without a login state never
    # starts an app.
    config_file = project_root / config.CONFIG_FILENAME
    cfg = config.load_config(config_file)
    # app_start_seconds in the config overrides the caller's default (DC-25): a
    # project whose cold build takes longer than 60 s sets it explicitly.
    effective_ready = float(cfg.app_start_seconds) if cfg.app_start_seconds is not None else ready_seconds
    # The whole map contract (DC-30): a broken map costs no app start and no browser run.
    judge.validate_project(cfg)
    prepared = measure.prepare(cfg)
    # The verdict inputs are snapshot before the app starts (DC-34): the
    # digests and the judge read the copy, so a rewriting app edits files
    # nobody reads. The snapshot lives exactly as long as the run does.
    snapshot = snapshot_verdict_inputs(cfg, parent=snapshot_parent)
    try:
        digests = design_digests(config.load_config(snapshot / config.CONFIG_FILENAME))
        try:
            app = spawn_app(cfg.app_start_command, cwd=cfg.project_root, app_user=app_user)
            try:
                await_app(app, address=cfg.app_address, ready_seconds=effective_ready, probe=probe)
                # Projects that mint login states at startup (DC-41) have written
                # fresh files by the time we reach here. Re-stage so the measuring
                # child reads the post-start content, not the pre-start snapshot.
                prepared.refresh_login_states()
                # Measuring runs while the app is up; the plan is already built.
                measure.measure(prepared, measure_dir)
                # A run whose app died along the way must not end green.
                check_app_still_up(app)
            finally:
                # The app must not outlive the run on any path, success or failure.
                stop_app(app)
        finally:
            prepared.cleanup()
        judged = run_judge(snapshot / config.CONFIG_FILENAME, measure_dir, out_dir, today=today)
    finally:
        shutil.rmtree(snapshot, ignore_errors=True)
    # The report stage runs after the judge, in process: a local run and a
    # workflow run produce the same outputs (R-G1).
    build_reports(out_dir, measure_dir)
    return digests, judged


def main(
    argv: list[str] | None = None,
    *,
    ready_seconds: float = READY_SECONDS,
    probe: ReadinessProbe = tcp_connects,
    today: date | None = None,
) -> int:
    """Run the run CLI.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).
        ready_seconds: How long the app has to answer at its address.
        probe: The readiness probe; injectable so tests depend on
            neither timing nor ports.
        today: The run's date, injectable so tests never depend on the clock;
            the judge reads the UTC clock when omitted (M4a).

    Returns:
        The process exit code: 0 on success, 1 on any config, app,
        ingest, measuring, judge or IO failure.
    """
    parser = argparse.ArgumentParser(
        prog="run",
        description="Run the engine against a project: load its config, start its app, measure and judge.",
    )
    parser.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="the project root: the folder holding design-compare.json (default: the working directory)",
    )
    parser.add_argument("--measure-dir", type=Path, required=True, help="the measurement files' folder")
    parser.add_argument("--out-dir", type=Path, required=True, help="where to write the reports")
    args = parser.parse_args(argv)
    try:
        # DC_APP_USER is read here and only here (DC-34): everything
        # downstream takes the resolved user as a plain argument.
        app_user = _app_user()
        digests, judged = run(
            Path(args.project_dir),
            measure_dir=args.measure_dir,
            out_dir=args.out_dir,
            ready_seconds=ready_seconds,
            probe=probe,
            today=today,
            app_user=app_user,
        )
    except (
        config.ConfigError,
        AppError,
        ingest.IngestError,
        judge.InputError,
        measure.MeasureError,
        JudgeError,
        ReportError,
        OSError,
    ) as exc:
        # A cause can quote text from the project's files; the report stays on one line.
        print(f"design-compare run failed: {' '.join(str(exc).splitlines())}", file=sys.stderr)
        return 1
    for canvas, digest in digests:
        print(f"{canvas} design digest {digest}")
    print(judged)
    return 0


if __name__ == "__main__":
    sys.exit(main())
