"""L2 suite: the run sheets for stages 2 to 4 cover every case in the plan (DC-33; R-17).

The dev test plan (``docs/dev-test-plan.md``) lists the cases; the run sheets
(``docs/dev-test-stages-2-4.md``) say how to carry each one out. The two documents are kept
in step here: a case added to the plan without a sheet fails, and so does a sheet for a case
the plan does not have. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_DOCS = Path(__file__).resolve().parents[2] / "docs"
LABELS = ("**Steps:**", "**Command:**", "**Expect:**", "**Restore:**")


def _read(name: str) -> str:
    """Read a document with plain newlines.

    Args:
        name: The file name under ``docs/``.

    Returns:
        The text.
    """
    return (_DOCS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def _plan_case_ids() -> list[str]:
    """List the case ids of stages 2 to 4 in the plan's tables.

    Returns:
        The ids, in plan order, such as ``2.1`` or ``4.3``.
    """
    return re.findall(r"^\| ([234]\.\d+) \|", _read("dev-test-plan.md"), flags=re.MULTILINE)


def _blocks() -> dict[str, str]:
    """Split the run sheets into their blocks.

    Returns:
        Each ``###`` or Gate heading's id (``2.1``, or ``gate``) and the text under it.
    """
    blocks: dict[str, str] = {}
    sections = re.split(r"^#{2,3} ", _read("dev-test-stages-2-4.md"), flags=re.MULTILINE)
    for section in sections:
        heading = section.split("\n", 1)[0]
        match = re.match(r"(\d\.\d+) ", heading)
        if match:
            blocks[match.group(1)] = section
        elif heading.startswith("Gate"):
            blocks["gate"] = section
    return blocks


def test_the_plan_lists_the_cases_this_test_expects() -> None:
    """R-17: the plan has stage 2 (eight cases), stage 3 (seventeen) and stage 4 (three); a parse that finds fewer is a broken test."""
    assert len(_plan_case_ids()) == 8 + 17 + 3


@pytest.mark.parametrize("case", _plan_case_ids())
def test_every_case_in_the_plan_has_a_run_sheet_with_all_four_parts(case: str) -> None:
    """R-17: each case has Steps, Command, Expect and Restore, and none of them is empty."""
    block = _blocks().get(case)
    assert block is not None, f"docs/dev-test-stages-2-4.md has no block for case {case}"
    for label in LABELS:
        part = re.search(re.escape(label) + r"(.*?)(?=\n- \*\*|\Z)", block, flags=re.DOTALL)
        assert part is not None, f"case {case} has no {label}"
        assert part.group(1).strip(), f"case {case}: {label} is empty"


def test_the_gate_has_a_run_sheet_with_all_four_parts() -> None:
    """R-17: the gate is a block too, with the same four parts."""
    block = _blocks().get("gate")
    assert block is not None, "docs/dev-test-stages-2-4.md has no Gate block"
    for label in LABELS:
        assert label in block, f"the gate has no {label}"


def test_no_run_sheet_is_for_a_case_the_plan_does_not_have() -> None:
    """R-17: a sheet left behind for a removed or renumbered case fails."""
    assert set(_blocks()) - {"gate"} == set(_plan_case_ids())
