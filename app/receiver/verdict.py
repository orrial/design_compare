"""The verdict decision table for the design-compare receiver.

Given the gathered facts about a completed run — who dispatched it,
whether its head is still the pull request's head, how it concluded,
what became of the comment artifact — one pure function decides
between the verdict, the failure line, the fallback line, and silence.
Carrying out the decision (API calls) lives in the handler; this
module is where the rules of R5 live and are tested.
"""

from __future__ import annotations

import enum


class Decision(enum.Enum):
    """What the receiver does with a completed run.

    Attributes:
        POST_VERDICT: Post (or update in place) the artifact's
            ``comment.md`` verbatim.
        POST_FAILURE: Post the fixed failure line naming the run.
        POST_FALLBACK: Post the fixed fallback line pointing at the
            artifact (the comment file exists but cannot be posted).
        SILENT: Post nothing.
    """

    POST_VERDICT = "post-verdict"
    POST_FAILURE = "post-failure"
    POST_FALLBACK = "post-fallback"
    SILENT = "silent"


class Artifact(enum.Enum):
    """The state of the run's comment artifact after download.

    The split follows R5 exactly: a run that fails to deliver a
    readable result (nothing uploaded, the download failing, a corrupt
    zip) gets the failure line naming the run; only a verdict that
    exists but cannot be posted (undecodable, oversize) gets the
    fallback line pointing at the artifact.

    Attributes:
        PRESENT: Downloaded and UTF-8-decoded, within the body limit.
        MISSING: No such artifact on the run.
        DOWNLOAD_FAILED: The download request failed.
        CORRUPT_ZIP: The artifact downloaded but its zip is malformed
            or holds no ``comment.md``.
        UNDECODABLE: The file downloaded but is not valid UTF-8.
        OVERSIZE: Read, but longer than the comment body limit.
    """

    PRESENT = "present"
    MISSING = "missing"
    DOWNLOAD_FAILED = "download-failed"
    CORRUPT_ZIP = "corrupt-zip"
    UNDECODABLE = "undecodable"
    OVERSIZE = "oversize"


#: The one conclusion that counts as success. GitHub does not document
#: the conclusion value list in a single place, so the receiver treats
#: *not success* — any other string, or none — as the failure path;
#: DC-26 verifies the live values (including ``startup_failure``).
SUCCESS = "success"


def decide(
    *,
    origin_is_app: bool,
    head_current: bool,
    conclusion: str | None,
    artifact: Artifact,
) -> Decision:
    """Decide what a completed run's delivery produces.

    Args:
        origin_is_app: Whether the run was dispatched by the app (the
            origin gate; a writer's manual dispatch is not).
        head_current: Whether the run's head SHA is the pull request's
            current head.
        conclusion: The run's ``conclusion`` value, or ``None``.
        artifact: The state of the comment artifact.

    Returns:
        The decision. Silence covers both guard failures — a run the
        receiver did not dispatch, and a run of an old head — whatever
        the run produced.
    """
    # The guards come first and are absolute: no origin, no verdict;
    # no current head, no post (an old re-run must not overwrite the
    # newer head's result).
    if not origin_is_app or not head_current:
        return Decision.SILENT
    if conclusion != SUCCESS:
        return Decision.POST_FAILURE

    # A successful run is judged by what it left readable: the verdict
    # posts when it downloaded cleanly; an existing-but-unpostable
    # verdict gets the fallback line; every other gap (nothing
    # uploaded, download failure, corrupt zip) is the failure line.
    if artifact is Artifact.PRESENT:
        return Decision.POST_VERDICT
    if artifact in (Artifact.OVERSIZE, Artifact.UNDECODABLE):
        return Decision.POST_FALLBACK
    return Decision.POST_FAILURE
