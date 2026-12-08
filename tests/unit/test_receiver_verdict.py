"""Unit tests for the receiver's verdict decision table (DC-24, R5).

Four inputs — the run's origin (app-dispatched or not), whether the
run's head is still the pull request's head, the run's conclusion, and
the state of the comment artifact — decide between posting the verdict,
the failure line, the fallback line, or nothing. Every row of that
table is pinned here; the handler then carries out the decision.
Traces to R5 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by path, the way every suite in this repo does.

    Args:
        name: The module name to register in ``sys.modules``.
        path: The file to load.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


VERDICT = _load("receiver_verdict_under_test", _RECEIVER / "verdict.py")
APP = True
NOT_APP = False
CURRENT = True
STALE = False
DECISION = VERDICT.Decision
ARTIFACT = VERDICT.Artifact


def _decide(*, origin: bool = APP, head: bool = CURRENT, conclusion: str | None = "success", artifact: object = None) -> object:
    """Run the decision function with defaults for the happy path.

    Args:
        origin: Whether the run was dispatched by the app.
        head: Whether the run's head SHA is the PR's current head.
        conclusion: The run's conclusion.
        artifact: The comment artifact's state.

    Returns:
        The decision.
    """
    return VERDICT.decide(origin_is_app=origin, head_current=head, conclusion=conclusion, artifact=artifact)


def test_a_run_not_dispatched_by_the_app_is_silent() -> None:
    """A writer's manual dispatch must never mint a bot comment, whatever it produced."""
    for conclusion in ("success", "failure", "cancelled", None):
        for artifact in ARTIFACT:
            decided = _decide(origin=NOT_APP, conclusion=conclusion, artifact=artifact)
            assert decided is DECISION.SILENT, (conclusion, artifact)


def test_a_run_of_an_old_head_is_silent() -> None:
    """Nothing is posted for a run whose head is no longer the PR's head, whatever its conclusion."""
    for conclusion in ("success", "failure", "cancelled"):
        decided = _decide(head=STALE, conclusion=conclusion, artifact=ARTIFACT.PRESENT)
        assert decided is DECISION.SILENT, conclusion


def test_a_successful_run_with_a_readable_comment_posts_the_verdict() -> None:
    """The happy path: the artifact's comment.md goes out verbatim."""
    assert _decide(artifact=ARTIFACT.PRESENT) is DECISION.POST_VERDICT


def test_a_successful_run_without_artifacts_posts_the_failure_line() -> None:
    """A completed run that left nothing to read is a failure line, not silence."""
    assert _decide(artifact=ARTIFACT.MISSING) is DECISION.POST_FAILURE


@pytest.mark.parametrize("artifact", [ARTIFACT.DOWNLOAD_FAILED, ARTIFACT.CORRUPT_ZIP])
def test_a_failed_or_corrupt_download_posts_the_failure_line(artifact: object) -> None:
    """A download failure or a malformed zip is a failed run: the failure line names the run."""
    assert _decide(artifact=artifact) is DECISION.POST_FAILURE


@pytest.mark.parametrize("artifact", [ARTIFACT.OVERSIZE, ARTIFACT.UNDECODABLE])
def test_an_unpostable_comment_posts_the_fallback_line(artifact: object) -> None:
    """An oversize or undecodable comment.md is never posted; the fallback names the artifact."""
    assert _decide(artifact=artifact) is DECISION.POST_FALLBACK


@pytest.mark.parametrize(
    "conclusion",
    [
        "failure",
        "cancelled",
        "timed_out",
        "action_required",
        "stale",
        "skipped",
        "neutral",
        "startup_failure",
        None,
        "something-unheard-of",
    ],
)
def test_any_non_success_conclusion_posts_the_failure_line(conclusion: str | None) -> None:
    """Only success can produce a verdict; every other conclusion — known or not — is the failure line.

    GitHub does not enumerate conclusion values in one documented place,
    so the receiver treats "not success" as the failure path and DC-26
    verifies the live values.
    """
    assert _decide(conclusion=conclusion, artifact=ARTIFACT.PRESENT) is DECISION.POST_FAILURE
