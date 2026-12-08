"""L4 campaign, cases 1.9 and 1.10: the same run twenty times, and the same on every system (DC-33, stage 1; R-11, R-12).

A four-screen project, one screen of each kind of finding (a screen that matches, a moved card, an extra
list entry, a different background), is run twenty times in a row with the date fixed. The verdict file of
every run must be byte-for-byte the same, and it must be the pinned file in
``tests/fixtures/campaign-run/fidelity.json``. The pin is the platform-parity check: it was first recorded
on the developer's Windows machine, and the authority is the first Linux run in CI; if Linux differs, the
pinned file is replaced with CI's bytes and the difference is recorded in the results file. The repeated
runs run one after another: the measuring stage writes to a folder shared by every run in a checkout.
Requirement and acceptance traces:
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

REPEATS = 20
PINNED = Path(__file__).resolve().parents[1] / "fixtures" / "campaign-run" / "fidelity.json"
SCREENS = [
    builder.Screen(title="Control"),
    builder.Screen(title="Move", app=builder.Look(card_left=24)),
    builder.Screen(title="Item count", app=builder.Look(items=4)),
    builder.Screen(title="Background", app=builder.Look(card_bg="rgb(255, 235, 238)")),
]


@pytest.fixture(scope="module")
def verdicts(tmp_path_factory: pytest.TempPathFactory) -> list[str]:
    """Run the project twenty times, one after another, and give each run's verdict text.

    Args:
        tmp_path_factory: The session's folder factory.

    Returns:
        The twenty ``fidelity.json`` texts, in run order.
    """
    root = tmp_path_factory.mktemp("repeat")
    project = builder.build_project(root / "project", SCREENS, port=support.free_port())
    texts = []
    for attempt in range(REPEATS):
        result = support.run_engine(project, root / f"run-{attempt:02d}")
        assert result.code == 0, f"run {attempt + 1} failed:\n{result.output}"
        texts.append(result.fidelity_text)
    return texts


def test_twenty_runs_of_the_same_project_give_the_same_bytes(verdicts: list[str]) -> None:
    """R-11: every run's ``fidelity.json`` equals the first, byte for byte; the first difference is named."""
    differing = [number + 1 for number, text in enumerate(verdicts) if text != verdicts[0]]
    assert differing == [], f"runs {differing} differ from run 1"


def test_the_verdict_equals_the_pinned_file_so_every_system_agrees(verdicts: list[str]) -> None:
    """R-12: the run's bytes are the pinned bytes, with line endings untouched."""
    actual = verdicts[0].encode("utf-8")
    # CI's bytes are the authority for the pinned file, so a difference is left where the workflow uploads it from.
    folder = os.environ.get("DC_ACTUAL_OUTPUT_DIR")
    if folder and actual != PINNED.read_bytes():
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / "fidelity.json").write_bytes(actual)
    assert actual == PINNED.read_bytes()
