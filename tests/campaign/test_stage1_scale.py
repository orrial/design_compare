"""L4 campaign, case 2.8's support: a 31-screen project through the engine (DC-33, stage 1; R-14).

The plan asks whether a 31-screen project finishes well inside the 30-minute limit on a GitHub
runner (case 2.8). That case itself is run by hand through the workflow (see the run sheet). What
this test proves is the part that needs no GitHub: the project the builder makes for it is a real,
matching project of 31 screens, the engine compares every one, and the whole engine run finishes
inside a ceiling of 20 minutes. The ceiling is generous on purpose (about 7 minutes is expected):
it catches a run that has become several times slower, and the measured time is printed so the
results file can record it. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

SCREENS = 31
CEILING_SECONDS = 20 * 60


def test_a_project_of_thirty_one_matching_screens_is_compared_whole_inside_the_ceiling(tmp_path: Path) -> None:
    """R-14: 31 screens, all compared, no findings, no errors, and the engine run alone is timed."""
    project = builder.build_project(tmp_path / "project", builder.matched_screens(SCREENS), port=support.free_port())

    started = time.monotonic()
    result = support.run_engine(project, tmp_path / "run")
    seconds = time.monotonic() - started

    # The time goes in the report (pytest -s, or the durations list) for the results file.
    print(f"engine run of {SCREENS} screens: {seconds:.0f} s")
    assert result.code == 0, result.output
    verdict = result.fidelity
    assert (verdict["compared"], verdict["not_compared"], verdict["findings"], verdict["errors"]) == (SCREENS, 0, 0, 0)
    assert seconds < CEILING_SECONDS, f"{SCREENS} screens took {seconds:.0f} s, past the {CEILING_SECONDS} s ceiling"
