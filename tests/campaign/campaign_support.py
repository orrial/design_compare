"""Shared helpers for the dev test campaign's L4 tests (DC-33, stage 1).

The campaign drives the real engine: ``engine/run.py``, real Chromium and a
real app server. This module loads the engine's runner, picks free ports,
runs a project (in this process with a fixed date, or as the command line a
person types) and reads the run's ``fidelity.json``. It is fixture tooling for
tests, never engine code.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
#: The run date every campaign run that is compared byte for byte uses (the sample recorder's date).
DAY = date(2026, 12, 1)


def _toolchain_available() -> bool:
    """Report whether the measuring stage's real toolchain is present.

    Returns:
        True when Node is on the PATH and the engine's browser dependencies are installed.
    """
    if shutil.which("node") is None:
        return False
    return (ENGINE / "node_modules" / "@playwright" / "test" / "cli.js").is_file()


def _toolchain_required() -> bool:
    """Report whether this run must have the toolchain.

    CI sets ``DC_REQUIRE_TOOLCHAIN=1``; a laptop without Node may skip, CI may not.

    Returns:
        True only when ``DC_REQUIRE_TOOLCHAIN`` is exactly ``1``.
    """
    return os.environ.get("DC_REQUIRE_TOOLCHAIN") == "1"


#: The mark every campaign module uses: skipped on a laptop without Node, a failure in CI (the repository's guard).
NEEDS_TOOLCHAIN = pytest.mark.skipif(
    not _toolchain_available() and not _toolchain_required(),
    reason="the measuring stage needs Node and the engine's browser dependencies",
)


def _load_run() -> ModuleType:
    """Load ``engine/run.py``, whose bare imports need the engine folder on the path.

    Returns:
        The loaded module.
    """
    sys.path.insert(0, str(ENGINE))
    try:
        spec = importlib.util.spec_from_file_location("run_for_campaign", ENGINE / "run.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)


RUN = _load_run()


def free_port() -> int:
    """Ask the system for a port nobody is using.

    Returns:
        A free loopback port.
    """
    with contextlib.closing(socket.socket()) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_until_listening(port: int, *, seconds: float = 10.0) -> None:
    """Wait until something accepts connections on a loopback port.

    Args:
        port: The port.
        seconds: How long to wait before giving up.

    Raises:
        AssertionError: When nothing listens within the time.
    """
    # A condition with a deadline, never a fixed sleep: the server's start time varies with the machine.
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"nothing listened on port {port} within {seconds:.0f} s")


@dataclass
class Result:
    """What one engine run left behind.

    Attributes:
        code: The run's exit code.
        output: Everything the run printed, standard output and standard error together.
        out_dir: The folder the run was told to write its reports to.
        fidelity_text: The text of ``fidelity.json``, or ``None`` when none was written.
    """

    code: int
    output: str
    out_dir: Path
    fidelity_text: str | None

    @property
    def fidelity(self) -> dict:
        """Return the parsed ``fidelity.json``.

        Returns:
            The verdict file as a dictionary.

        Raises:
            AssertionError: When the run wrote none.
        """
        assert self.fidelity_text is not None, f"no fidelity.json was written; the run said:\n{self.output}"
        return json.loads(self.fidelity_text)


def _result(code: int, output: str, out_dir: Path) -> Result:
    """Gather a finished run's files into a result.

    Args:
        code: The exit code.
        output: What the run printed.
        out_dir: The report folder.

    Returns:
        The result.
    """
    path = out_dir / "fidelity.json"
    return Result(code, output, out_dir, path.read_bytes().decode("utf-8") if path.is_file() else None)


def run_engine(project: Path, work: Path, *, today: date = DAY) -> Result:
    """Run a project through the engine in this process, with the date fixed.

    Args:
        project: The project's root.
        work: A folder for the run's measurements and reports; created here.
        today: The run's date; the same date every time keeps ``fidelity.json`` byte-stable.

    Returns:
        The run's result.
    """
    out_dir = work / "report"
    argv = [str(project), "--measure-dir", str(work / "measure"), "--out-dir", str(out_dir)]
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
        code = RUN.main(argv, today=today)
    return _result(code, captured.getvalue(), out_dir)


def run_command_line(project: Path, work: Path, *, timeout: int = 900) -> Result:
    """Run a project the way a person does: the engine's command line, as its own process.

    Args:
        project: The project's root.
        work: A folder for the run's measurements and reports.
        timeout: Seconds before the run is given up on.

    Returns:
        The run's result; the date is today's, as in a real run.
    """
    out_dir = work / "report"
    command = [
        sys.executable,
        str(ENGINE / "run.py"),
        str(project),
        "--measure-dir",
        str(work / "measure"),
        "--out-dir",
        str(out_dir),
    ]
    done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    return _result(done.returncode, done.stdout + done.stderr, out_dir)


def plant_stale_reports(work: Path) -> None:
    """Leave an earlier good run's report where the next run will write.

    Args:
        work: The run's work folder; its ``report`` folder gets the stale files.
    """
    report = work / "report"
    report.mkdir(parents=True)
    (report / "fidelity.json").write_text('{"findings": 0}\n', encoding="utf-8")
    (report / "design-report.html").write_text("<p>stale</p>", encoding="utf-8")
    (report / "comment.md").write_text("stale\n", encoding="utf-8")


def assert_no_engine_traceback(result: Result) -> None:
    """Check the engine did not crash: no traceback outside the app output it quotes.

    A failed run's one line quotes the app's dying words after ``App output:``; when the app is
    itself a Python program that could not start, that quoted tail is a traceback. It is the
    app's own evidence, not an engine fault.

    Args:
        result: The run's result.
    """
    outside = "\n".join(line.split("App output:", 1)[0] for line in result.output.splitlines())
    assert "Traceback" not in outside, result.output


def assert_failed_cleanly(result: Result, *fragments: str) -> None:
    """Check a failed run: non-zero, no leftover report, no engine traceback, and the last line names the gap.

    Args:
        result: The run's result.
        *fragments: Texts the run's last line must hold.
    """
    assert result.code != 0, f"the run must fail; it said:\n{result.output}"
    assert result.fidelity_text is None, "a failed run must leave no fidelity.json, not even the stale one"
    for stale in ("design-report.html", "comment.md"):
        assert not (result.out_dir / stale).exists(), f"the stale {stale} survived a failed run"
    assert_no_engine_traceback(result)
    assert not re.search(r"judge: \d+ projects", result.output), "a failed run must not print the judge's summary"
    last = [line for line in result.output.splitlines() if line.strip()][-1]
    for fragment in fragments:
        assert fragment in last, f"the last line should name {fragment!r}: {last!r}"


def edit_json(path: Path, change: Callable[[dict], None]) -> None:
    """Change a project's JSON file in place.

    Args:
        path: The file.
        change: A function that edits the parsed content.
    """
    content = json.loads(path.read_text(encoding="utf-8"))
    change(content)
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
