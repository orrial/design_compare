"""L2 suite: the results record holds every case of the plan, once per platform (DC-33; R-16).

The stage 1 rehearsal records what each campaign case did on this machine (Windows) and in CI
(Linux), and marks the stage 2 to 4 cases the run sheets prepare but nothing has run yet. The
dev test plan (``docs/dev-test-plan.md``) and the results record
(``docs/dev-test-results.md``) are kept in step here: a case added to the plan without a
results row for a platform fails. Case 1.2 stays marked partial until DC-35 closes, on both
platforms. Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_DOCS = Path(__file__).resolve().parents[2] / "docs"
PLATFORMS = ("Windows", "Linux")


def _read(name: str) -> str:
    """Read a document with plain newlines.

    Args:
        name: The file name under ``docs/``.

    Returns:
        The text.
    """
    return (_DOCS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def _plan_case_ids() -> list[str]:
    """List every case id in the plan's tables, all four stages.

    Returns:
        The ids, in plan order, such as ``1.1`` or ``4.3``.
    """
    return re.findall(r"^\| ([1-4]\.\d+) \|", _read("dev-test-plan.md"), flags=re.MULTILINE)


def _result_rows() -> dict[tuple[str, str], str]:
    """Read the results record's case rows.

    Returns:
        Each ``(case id, platform)`` pair and its row's status cells.
    """
    rows: dict[tuple[str, str], str] = {}
    for line in _read("dev-test-results.md").splitlines():
        match = re.match(r"^\| ([1-4]\.\d+) \| (Windows|Linux) \|", line)
        if match:
            rows[(match.group(1), match.group(2))] = line
    return rows


def test_the_plan_has_the_cases_this_test_expects() -> None:
    """A parse that finds fewer than the plan's 39 cases is a broken test, not a broken plan."""
    assert len(_plan_case_ids()) == 11 + 8 + 17 + 3


@pytest.mark.parametrize("case", _plan_case_ids())
@pytest.mark.parametrize("platform", PLATFORMS)
def test_every_case_has_a_results_row_for_the_platform(case: str, platform: str) -> None:
    """R-16: each plan case has exactly one results row per platform."""
    rows = _result_rows()
    assert (case, platform) in rows, f"docs/dev-test-results.md has no {platform} row for case {case}"


def test_the_seeded_differences_case_is_marked_partial_until_dc35_closes() ->None:
    """D-4: the click-destination seed is not built (DC-35), so case 1.2 says so on both platforms."""
    for platform in PLATFORMS:
        row = _result_rows().get(("1.2", platform))
        assert row is not None, f"case 1.2 has no {platform} row"
        assert "partial" in row.lower(), f"case 1.2's {platform} row must be marked partial: {row!r}"
        assert "DC-35" in row, f"case 1.2's {platform} row must name DC-35: {row!r}"
