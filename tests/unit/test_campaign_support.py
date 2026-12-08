"""L1 suite: the campaign's clean-failure check tells an engine crash from quoted app output (DC-33, stage 1).

``campaign_support.assert_no_engine_traceback`` keeps the campaign's rule "a failed run shows no
engine traceback" while letting the engine's one-line failure message quote the app's dying
words: when the app is itself a Python program that could not start, that quoted tail is a
traceback, first seen in CI on case 1.6 (Linux, 2026-12-08). Requirement and acceptance traces:
``.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "campaign"))
import campaign_support as support  # noqa: E402


def _result(output: str) -> support.Result:
    """Build a run result with the given output.

    Args:
        output: What the run printed.

    Returns:
        The result; only the output matters to the traceback check.
    """
    return support.Result(code=1, output=output, out_dir=Path("unused"), fidelity_text=None)


def test_a_quoted_app_traceback_is_not_an_engine_crash() -> None:
    """A traceback inside the engine's ``App output:`` span is the app's evidence and passes."""
    quoted = (
        "design-compare run failed: the app did not stay up: python -m http.server 50885 --bind"
        " 127.0.0.1 --directory app exited with code 1 (the start command must keep the app"
        " running in the foreground). App output: Traceback (most recent call last):"
        ' |   File "<frozen runpy>", line 198, in _run_module_as_main'
        " | OSError: [Errno 98] Address already in use"
    )
    support.assert_no_engine_traceback(_result(quoted))


def test_an_engine_traceback_outside_the_quoted_output_is_reported() -> None:
    """A traceback on its own lines is the engine crashing, and the check fails."""
    crashed = (
        "Traceback (most recent call last):\n"
        '  File "run.py", line 1, in <module>\n'
        "KeyError: 'screen'"
    )
    with pytest.raises(AssertionError, match="Traceback"):
        support.assert_no_engine_traceback(_result(crashed))


def test_an_engine_traceback_after_a_quoted_failure_line_is_reported() -> None:
    """A quoted app tail followed by the engine's own crash is still reported: the crash line has no marker."""
    quoted_then_crash = (
        "design-compare run failed: the app did not stay up: python -m http.server 50885 exited"
        " with code 1. App output: (no output)\n"
        "Traceback (most recent call last):\n"
        '  File "run.py", line 9, in <module>\n'
        "IndexError: list index out of range"
    )
    with pytest.raises(AssertionError, match="Traceback"):
        support.assert_no_engine_traceback(_result(quoted_then_crash))


def test_a_failure_line_with_no_traceback_passes() -> None:
    """A plain one-line failure passes the check."""
    support.assert_no_engine_traceback(_result("design-compare run failed: no config at config.json"))
