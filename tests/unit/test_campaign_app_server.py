"""L1 suite: the campaign's app server and its named failure modes (DC-33, stage 1; R-1b).

The campaign needs an app that can refuse a login, never answer, or die on one
route, which a plain file server cannot do. ``tests/campaign/app_server.py``
serves a folder and adds those modes. These tests start it as a real process on
a loopback port and watch what a client sees. Requirement and acceptance
traces: ``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import contextlib
import http.client
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

_SERVER = Path(__file__).resolve().parents[1] / "campaign" / "app_server.py"


def _free_port() -> int:
    """Ask the system for a port nobody is using.

    Returns:
        A free loopback port.
    """
    with contextlib.closing(socket.socket()) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextlib.contextmanager
def _serving(folder: Path, *extra: str) -> Iterator[tuple[int, subprocess.Popen]]:
    """Run the server as its own process until the block ends.

    Args:
        folder: The folder to serve.
        *extra: Further arguments, such as a mode.

    Yields:
        The port and the process.
    """
    port = _free_port()
    process = subprocess.Popen([sys.executable, str(_SERVER), str(port), "--directory", str(folder), *extra])
    try:
        # Wait on a condition, not on a sleep: the port answers once the server is up.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            # A server that has already exited will never listen, so stop waiting for it.
            assert process.poll() is None, f"the server exited with code {process.returncode} before listening"
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("the server never listened")
        yield port, process
    finally:
        process.kill()
        process.wait()


def _get(port: int, path: str, *, cookie: str | None = None, timeout: float = 5) -> http.client.HTTPResponse:
    """Fetch one path without following redirects.

    Args:
        port: The server's port.
        path: The request path.
        cookie: A ``Cookie`` header value, if any.
        timeout: Seconds before the client gives up.

    Returns:
        The response, body not yet read.
    """
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    connection.request("GET", path, headers={"Cookie": cookie} if cookie else {})
    return connection.getresponse()


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """Make a small served folder with one mapped route.

    Args:
        tmp_path: The test's own folder.

    Returns:
        The folder to serve.
    """
    page = tmp_path / "s" / "alpha"
    page.mkdir(parents=True)
    (page / "index.html").write_text("<main><h1>alpha page</h1></main>", encoding="utf-8")
    return tmp_path


def test_static_mode_serves_the_folders_files(site: Path) -> None:
    """R-1b: the default mode is a file server, as the sample's start command is."""
    with _serving(site) as (port, _):
        response = _get(port, "/s/alpha/")
        assert response.status == 200
        assert b"alpha page" in response.read()


def test_static_mode_answers_404_for_a_route_that_is_not_there(site: Path) -> None:
    """R-7: a mapped route with no page is a plain 404, which case 1.5 relies on."""
    with _serving(site) as (port, _):
        assert _get(port, "/s/missing/").status == 404


def test_login_required_redirects_a_mapped_route_without_the_cookie(site: Path) -> None:
    """R-7: no session cookie means the page is replaced by a redirect to the login page."""
    with _serving(site, "--mode", "login-required") as (port, _):
        response = _get(port, "/s/alpha/")
        assert response.status == 302
        assert response.getheader("Location") == "/login/"


def test_login_required_serves_the_route_with_the_cookie(site: Path) -> None:
    """R-7: with the session cookie the same route is served, so a good login still works."""
    with _serving(site, "--mode", "login-required") as (port, _):
        response = _get(port, "/s/alpha/", cookie="session=ok")
        assert response.status == 200
        assert b"alpha page" in response.read()


def test_login_required_serves_a_login_page_a_browser_can_land_on(site: Path) -> None:
    """R-7: the redirect target exists, so a wrong login ends on a real page, not a second error."""
    with _serving(site, "--mode", "login-required") as (port, _):
        response = _get(port, "/login/")
        assert response.status == 200
        assert b"<main>" in response.read()


def test_hang_mode_accepts_the_connection_and_never_answers(site: Path) -> None:
    """R-7: the port is open (readiness passes) but a request gets no reply within the client's patience."""
    with _serving(site, "--mode", "hang") as (port, _):
        with pytest.raises(TimeoutError):
            _get(port, "/s/alpha/", timeout=1)


def test_die_on_route_exits_the_process_when_that_route_is_asked_for(site: Path) -> None:
    """R-6: the app dies on one named route, so the screen that kills it is fixed, whatever else the browser asks."""
    with _serving(site, "--mode", "die-on-route=/s/alpha/") as (port, process):
        assert _get(port, "/favicon.ico").status == 404
        with pytest.raises(OSError):
            _get(port, "/s/alpha/")
        assert process.wait(timeout=5) == 3


def test_an_unknown_mode_is_refused_with_a_message(site: Path) -> None:
    """R-1b: a typo in a mode must not quietly give the default server."""
    result = subprocess.run(
        [sys.executable, str(_SERVER), str(_free_port()), "--directory", str(site), "--mode", "banana"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "banana" in result.stderr
