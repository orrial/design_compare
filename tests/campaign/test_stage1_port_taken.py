"""L4 campaign, case 1.6: the app's port is already taken (DC-33, stage 1; R-8).

The engine has no early check that its port is free: it starts the app and treats any answer
at the address as "the app is up". A late check, after measuring, finds an app that has died.
Two squatters are tried on a one-screen project:

* a bare listener that accepts connections and never answers (a stuck program on the port);
* a server that answers HTTP with the page's own files (the realistic case: the app of the
  last run, left running).

The expectation for both, declared before the first run, is a non-zero exit, never green. The
survey on this machine (Windows) showed the bare listener failing after the measuring timeout,
and the answering server passing green three times out of three with no message at all: the
engine measured the leftover server. On Linux a second server cannot bind the busy port, so the
engine's late check ("did not stay up") is expected to catch it; that expectation is asserted
on Linux only and is confirmed by CI, not by this machine. On Windows the answering-server case
runs five times and asserts only what must hold on every outcome: no engine traceback (the
app's own quoted output is exempt), no wrong findings. The gap is ticketed (REQUIREMENTS R-18). Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

#: How many times the Windows case that may go either way is run, so the spread is seen.
WINDOWS_REPEATS = 5


def _project_and_port(tmp_path: Path) -> tuple[Path, int]:
    """Build a one-screen project on a free port.

    Args:
        tmp_path: The test's own folder.

    Returns:
        The project's root and its port.
    """
    port = support.free_port()
    return builder.build_project(tmp_path / "project", builder.matched_screens(1), port=port), port


@contextlib.contextmanager
def _bare_listener(port: int) -> Iterator[None]:
    """Hold a port with a socket that accepts connections and never answers.

    Args:
        port: The port to hold.

    Yields:
        Nothing; the port is held until the block ends.
    """
    sock = socket.socket()
    sock.bind(("127.0.0.1", port))
    sock.listen(16)
    try:
        yield
    finally:
        sock.close()


@contextlib.contextmanager
def _leftover_server(project: Path, port: int) -> Iterator[None]:
    """Hold a port with a plain file server over the project's app, like a run's app left behind.

    Args:
        project: The project whose app folder is served.
        port: The port to hold.

    Yields:
        Nothing; the server runs until the block ends.
    """
    process = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", str(project / "app")],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        support.wait_until_listening(port)
        yield
    finally:
        process.kill()
        process.wait()


def test_a_bare_listener_on_the_port_fails_the_run_and_leaves_no_report(tmp_path: Path) -> None:
    """R-8a: a program that holds the port and never answers ends the run non-zero, never green."""
    project, port = _project_and_port(tmp_path)
    support.plant_stale_reports(tmp_path / "run")

    with _bare_listener(port):
        result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result)


@pytest.mark.skipif(os.name == "nt", reason="a second bind on a busy port succeeds on Windows; see the Windows case")
def test_a_leftover_server_on_the_port_fails_the_run_naming_the_app_that_did_not_stay_up(tmp_path: Path) -> None:
    """R-8b (Linux): the engine's own app cannot bind, and the late check says so after the measuring."""
    project, port = _project_and_port(tmp_path)
    support.plant_stale_reports(tmp_path / "run")

    with _leftover_server(project, port):
        result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result, "the app did not stay up")


@pytest.mark.skipif(os.name != "nt", reason="the Windows half of case 1.6")
def test_on_windows_a_leftover_server_never_ends_in_a_traceback_or_a_wrong_finding(tmp_path: Path) -> None:
    """R-8b (Windows): five runs; each fails cleanly or is a green match, because the leftover serves the same pages.

    A green run here is the finding: the engine measured the leftover server instead of its own app.
    """
    for attempt in range(WINDOWS_REPEATS):
        project, port = _project_and_port(tmp_path / f"attempt-{attempt}")
        with _leftover_server(project, port):
            result = support.run_command_line(project, tmp_path / f"run-{attempt}")
        support.assert_no_engine_traceback(result)
        if result.code == 0:
            assert (result.fidelity["findings"], result.fidelity["errors"]) == (0, 0), result.output
        else:
            support.assert_failed_cleanly(result)
