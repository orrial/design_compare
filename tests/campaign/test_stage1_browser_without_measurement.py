"""L4 campaign, case 1.7: a browser that measures nothing fails the run (DC-33, stage 1; R-9).

The measuring stage starts one child per browser and expects a measurement file from each. A child
that exits 0 and writes nothing (a browser that quietly did no work) must not read as a clean run:
the run fails and names the browser and the missing file. A real browser cannot be made to do this on
demand, so a stand-in ``node`` that exits 0 at once is put first on the search path; the engine finds
``node`` by name, so the stand-in is what the measuring stage starts. It is a script on both systems
(a ``.cmd`` file on Windows, an executable file elsewhere). Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN


def _stand_in_node(folder: Path) -> Path:
    """Write a ``node`` that exits 0 and does nothing.

    Args:
        folder: The folder to put it in; created if missing.

    Returns:
        The folder, ready to go first on the search path.
    """
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (folder / "node.cmd").write_text("@echo off\r\nexit /b 0\r\n", encoding="ascii", newline="")
    else:
        script = folder / "node"
        script.write_text("#!/bin/sh\nexit 0\n", encoding="ascii", newline="\n")
        script.chmod(0o755)
    return folder


def test_a_child_that_exits_green_without_a_measurement_fails_the_run_naming_the_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-9: exit 0 with no file is "exited green but left no chromium.measure.json", and no report is written."""
    project = builder.build_project(tmp_path / "project", builder.matched_screens(1), port=support.free_port())
    support.plant_stale_reports(tmp_path / "run")
    stand_in = _stand_in_node(tmp_path / "fake-node")
    monkeypatch.setenv("PATH", f"{stand_in}{os.pathsep}{os.environ['PATH']}")

    result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(
        result, "the measuring child for chromium exited green but left no chromium.measure.json"
    )
