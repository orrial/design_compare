"""L4 campaign, case 1.3: a refreshed design export flags exactly the pages that changed (DC-33, stage 1; R-5).

A designer re-exports the design and one page changes. The project holds the
manifest recorded for the old export, so the run must say the design was
refreshed and name that page, and only that page, while still comparing it: the
changed design now sits 24 px to the right of the page, a finding written down
before the run. A refresh is a flag, never a failure (R-A3), so the run exits 0.
Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

#: The day the old export was taken, and so the age the run must report on 2026-12-01.
EXPORT_DATE = "2026-11-20"
EXPECTED_AGE_DAYS = 11


def _export_file(project: Path) -> Path:
    """Find the one export file a built project carries.

    Args:
        project: The project's root.

    Returns:
        The bundle's path.
    """
    (bundle,) = (project / "export" / "campaign-canvas").glob("*.html")
    return bundle


def _digest(project: Path) -> dict:
    """Read a project's export the way the engine does and digest it.

    Args:
        project: The project's root.

    Returns:
        The design digest.
    """
    ingest = support.RUN.ingest
    return ingest.digest_of(ingest.ingest(_export_file(project).read_text(encoding="utf-8")))


def test_a_refreshed_export_names_the_changed_page_and_only_that_page(tmp_path: Path) -> None:
    """R-5: the staleness record names page two as changed, adds and removes nothing, and page two is still compared."""
    port = support.free_port()
    screens = builder.matched_screens(3)
    project = builder.build_project(tmp_path / "project", screens, port=port)
    old_digest = _digest(project)
    # The recorder does not create the folder; a project that adopts the convention carries it.
    (project / "refresh-manifests").mkdir()
    support.RUN.ingest.write_manifest(project / "refresh-manifests" / "campaign-canvas.json", old_digest, EXPORT_DATE)

    # The designer refreshes page two: its design now draws the card 24 px to the right.
    refreshed = [screens[0], builder.Screen(title=screens[1].title, design=builder.Look(card_left=24)), screens[2]]
    shutil.copyfile(
        _export_file(builder.build_project(tmp_path / "refreshed", refreshed, port=port)), _export_file(project)
    )
    # The precondition that makes the test mean something: the new export really is a different design.
    assert _digest(project) != old_digest

    result = support.run_engine(project, tmp_path / "run")

    assert result.code == 0, result.output
    verdict = result.fidelity
    (record,) = verdict["staleness"]
    assert record["refresh_manifest"] == "recorded"
    assert record["design_refreshed"] is True
    assert (record["changed"], record["added"], record["removed"]) == ([screens[1].title], [], [])
    assert record["age_days"] == EXPECTED_AGE_DAYS
    findings = {
        screen["title"]: [(f["region"], f["axis"], f["design"], f["app"], f["delta"]) for f in screen["findings"]]
        for screen in verdict["screens"]["chromium"]
    }
    assert findings == {
        "Screen 01": [],
        "Screen 02": [("card", "x", 40, 16, -24)],
        "Screen 03": [],
    }
