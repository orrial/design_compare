"""L4 campaign, case 1.1: an app that matches its design runs clean (DC-33, stage 1; R-2).

Zero findings alone is not proof of a match: a run that measured nothing also
has zero findings. So the test asks for the verdict of every screen and for
the coverage the regions really had, which was worked out before the first run:
the four regions are 1248 x 32, 600 x 48, 600 x 72 and 1248 x 16 pixels on a
1280 x 720 screen, which is 131 904 of 921 600 pixels, or 14.3 per cent.
Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

#: Worked out in advance from the region sizes (see the module docstring).
EXPECTED_COVERAGE = 14.3


def test_a_page_that_matches_its_design_has_no_findings_and_every_region_is_measured(tmp_path: Path) -> None:
    """R-2: two matching screens give exit 0, no findings, verdict ``match``, and the coverage worked out in advance."""
    project = builder.build_project(tmp_path / "project", builder.matched_screens(2), port=support.free_port())

    result = support.run_engine(project, tmp_path / "run")

    assert result.code == 0, result.output
    verdict = result.fidelity
    assert (verdict["findings"], verdict["errors"], verdict["compared"], verdict["not_compared"]) == (0, 0, 2, 0)
    assert verdict["projects_missing"] == []
    screens = verdict["screens"]["chromium"]
    assert [screen["verdict"] for screen in screens] == ["match", "match"]
    # Each screen's own coverage on both sides, not just the roll-up below.
    for screen in screens:
        assert (screen["blocks"]["design"]["coverage"], screen["blocks"]["app"]["coverage"]) == (
            EXPECTED_COVERAGE,
            EXPECTED_COVERAGE,
        )
    assert verdict["coverage"] == {"lowest": EXPECTED_COVERAGE, "highest": EXPECTED_COVERAGE}
