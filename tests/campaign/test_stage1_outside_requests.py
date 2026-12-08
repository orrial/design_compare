"""L4 campaign, case 1.8: a design that asks for something outside the sealed renderer (DC-33, stage 1; R-10).

The renderer answers the design's files from disk and refuses everything else, recording each refusal;
the run is meant to fail rather than measure a design that reached outside. The design's markup is
mounted as text, so it can only ask for outside **files** (an image, a stylesheet); the cases that
need script (a WebSocket, a worker, a popup) are covered by ``engine/render.spec.ts`` and are not
repeated here.

What the campaign found, by running each row first and writing the outcome down (REQUIREMENTS section 4):

* An image over plain HTTP by hostname, an image over HTTPS and a stylesheet over HTTPS fail the run.
  The engine's one line says only that the measuring child failed: the URL or host is cut off.
* An image over plain HTTP by **IP address** and a stylesheet over plain HTTP by hostname **pass
  green** with no message, three runs out of three. The design reached outside and the run said
  nothing. The cause was not established (the engine's own browser test polls for the refusal record,
  so it is recorded late, but the result here is stable, which a race would not be). It is a finding
  for the owner, ticketed (REQUIREMENTS R-18).

The repository forbids ``xfail``, so the two gaps are pinned as what is true today, under names that
say "known gap": when the engine is fixed they fail, and the fix flips them. Requirement and acceptance
traces: ``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_support as support  # noqa: E402
import project_builder as builder  # noqa: E402

pytestmark = support.NEEDS_TOOLCHAIN

_MEASURING_FAILED = "the measuring child for chromium exited with code 1"
#: Extra markup the design carries, by case; the page carries none.
CAUGHT = {
    "http-image-by-name": '<img src="http://assets.example.invalid/pixel.png" alt="">',
    "https-image": '<img src="https://assets.example.invalid/pixel.png" alt="">',
    "https-stylesheet": '<link rel="stylesheet" href="https://styles.example.invalid/site.css">',
}
#: The two requests that pass today; 203.0.113.9 is an address reserved for documentation.
KNOWN_GAPS = {
    "http-image-by-ip": '<img src="http://203.0.113.9/pixel.png" alt="">',
    "http-stylesheet-by-name": '<link rel="stylesheet" href="http://styles.example.invalid/site.css">',
}


def _project_whose_design_asks_for(tmp_path: Path, markup: str) -> Path:
    """Build a one-screen project whose design page carries one outside request.

    Args:
        tmp_path: The test's own folder.
        markup: The markup, appended to the design's content.

    Returns:
        The project's root.
    """
    generator = builder._BG
    main = builder.usage_main(builder.Look()) + "\n    " + markup
    bundle = generator.build_bundle(pages=[generator.PageSpec(title="Screen 01", main=main)], render_probe=True)
    return builder.build_project(
        tmp_path / "project", builder.matched_screens(1), port=support.free_port(), export_html=bundle
    )


@pytest.mark.parametrize("markup", CAUGHT.values(), ids=CAUGHT.keys())
def test_a_design_that_reaches_outside_fails_the_run_with_no_report(tmp_path: Path, markup: str) -> None:
    """R-10: each caught request ends the run non-zero, never as a clean match."""
    project = _project_whose_design_asks_for(tmp_path, markup)
    support.plant_stale_reports(tmp_path / "run")

    result = support.run_command_line(project, tmp_path / "run")

    support.assert_failed_cleanly(result, _MEASURING_FAILED)


@pytest.mark.parametrize("markup", KNOWN_GAPS.values(), ids=KNOWN_GAPS.keys())
def test_known_gap_a_design_that_reaches_outside_this_way_passes_green_unnoticed(tmp_path: Path, markup: str) -> None:
    """R-10 (known gap): these two requests are not caught today; when the engine catches them, flip this to the case above."""
    project = _project_whose_design_asks_for(tmp_path, markup)

    result = support.run_command_line(project, tmp_path / "run")

    assert result.code == 0, result.output
    assert (result.fidelity["findings"], result.fidelity["errors"], result.fidelity["compared"]) == (0, 0, 1)
