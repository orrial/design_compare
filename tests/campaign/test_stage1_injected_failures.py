"""L4 campaign, case 1.5: a failing app or page never passes for a good one (DC-33, stage 1; R-7).

Real failures are injected into a one-screen project, each by the smallest change that causes it:
a login the app refuses, a route that answers 404, a ready selector that never appears, a required
font that cannot load, an app that stays up and never answers. Each must end the run non-zero with
no report, whatever the cause. The expected outcomes were read off one run of every case before
these tests were written (REQUIREMENTS section 4): the measuring stage fails the screen, and the
engine's one line then quotes only the end of the browser's output, so it names the gap
(``the measuring child for chromium exited with code 1``) but never the cause. That is a finding,
recorded in the results file and ticketed; these tests assert what the engine really says.

Login has a positive control: the same server with a valid cookie goes green, so a refused login is
not just a broken server. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

_SERVER = Path(__file__).resolve().parent / "app_server.py"
#: What the engine's one line says for every failed screen, whatever the cause.
_MEASURING_FAILED = "the measuring child for chromium exited with code 1"
#: A login state that carries the cookie the ``login-required`` server wants.
_VALID_SESSION = {
    "cookies": [
        {
            "name": "session",
            "value": "ok",
            "domain": "127.0.0.1",
            "path": "/",
            "expires": -1,
            "httpOnly": False,
            "secure": False,
            "sameSite": "Lax",
        }
    ],
    "origins": [],
}
#: The same cookie with an expiry in 2001.
_EXPIRED_SESSION = {"cookies": [{**_VALID_SESSION["cookies"][0], "expires": 1_000_000_000}], "origins": []}


def _one_screen_project(tmp_path: Path) -> Path:
    """Build a one-screen project that matches.

    Args:
        tmp_path: The test's own folder.

    Returns:
        The project's root.
    """
    return builder.build_project(tmp_path / "project", builder.matched_screens(1), port=support.free_port())


def _serve_in_mode(project: Path, mode: str) -> None:
    """Make the project's app the campaign's server in a named mode.

    Args:
        project: The project's root.
        mode: One of the server's modes, such as ``login-required`` or ``hang``.
    """
    port = json.loads((project / "design-compare.json").read_text(encoding="utf-8"))["app_origin"].rsplit(":", 1)[1]
    command = f'python "{_SERVER}" {port} --directory app --mode {mode}'
    support.edit_json(project / "design-compare.json", lambda config: config.update(app_start_command=command))


def _with_login(state: dict, project: Path) -> None:
    """Serve the app behind a login and give the persona a login state.

    Args:
        state: The Playwright storage state the persona holds.
        project: The project's root.
    """
    _serve_in_mode(project, "login-required")
    (project / "login-states" / "active.json").write_text(json.dumps(state), encoding="utf-8", newline="\n")


def _edit_screen(change: Callable[[dict], None], project: Path) -> None:
    """Change the one screen's map entry.

    Args:
        change: A function that edits the entry.
        project: The project's root.
    """
    support.edit_json(project / "map.json", lambda screen_map: change(screen_map["screens"][0]))


def test_a_valid_login_goes_green_so_a_refused_login_means_something(tmp_path: Path) -> None:
    """R-7: the positive control: the login-required server with a good cookie passes with one match."""
    project = _one_screen_project(tmp_path)
    _with_login(_VALID_SESSION, project)

    result = support.run_engine(project, tmp_path / "run")

    assert result.code == 0, result.output
    assert (result.fidelity["findings"], result.fidelity["errors"], result.fidelity["compared"]) == (0, 0, 1)


@pytest.mark.parametrize(
    ("inject", "fragments"),
    [
        (lambda project: _with_login({}, project), (_MEASURING_FAILED,)),
        (lambda project: _with_login(_EXPIRED_SESSION, project), (_MEASURING_FAILED,)),
        # DC-30 fails a route nobody serves at map validation, before the app starts.
        (
            lambda project: _edit_screen(lambda screen: screen.update(route="/s/nowhere/"), project),
            ("breaks the contract", "not in the route manifest"),
        ),
        (
            lambda project: _edit_screen(lambda screen: screen.update(ready="#dc-root main .never-there"), project),
            (_MEASURING_FAILED,),
        ),
        (
            lambda project: _edit_screen(
                lambda screen: screen.update(fonts_required=['400 14px "No Such Face"']), project
            ),
            (_MEASURING_FAILED,),
        ),
        # Which timeout fires first depends on the machine, so only "failed, no report" is asserted.
        (lambda project: _serve_in_mode(project, "hang"), ()),
    ],
    ids=["empty-login", "expired-login", "route-404", "ready-selector", "required-font", "hang"],
)
def test_an_injected_failure_never_passes_for_a_good_run(
    tmp_path: Path, inject: Callable[[Path], None], fragments: tuple[str, ...]
) -> None:
    """R-7: each failure ends the run non-zero, with no report, and never as exit 0 with no findings."""
    project = _one_screen_project(tmp_path)
    inject(project)
    support.plant_stale_reports(tmp_path / "run")

    result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result, *fragments)
