"""The receiver's cross-ticket contracts, in one module.

Every name another ticket must match — the installed caller's path,
the artifact names, the comment machine marker, the wording of the
receiver's fixed lines — lives here, so the contracts have exactly one
home. ``design-compare-comment``/``comment.md`` are handed to DC-32
(the workflow uploads under these names); the marker is handed to
DC-16 (every comment the plain layer renders carries it). The L2
contract suite pins each constant with named mutations.
"""

from __future__ import annotations

from collections.abc import Iterable

#: The caller workflow's path inside an installer's repository. Decided
#: in DC-24 (owner, 2026-11-29): a name of its own, because the engine
#: repository's own ``.github/workflows/design-compare.yml`` is the
#: reusable workflow this caller calls — and the engine repo is the
#: tool's first test customer.
CALLER_PATH = ".github/workflows/design-compare-caller.yml"

#: The branch the welcome pull request is opened from (R-H1, R-H8):
#: one fixed name, reused and healed across redeliveries.
WELCOME_BRANCH = "design-compare-welcome"

#: The welcome pull request's constant title and body (R-H1).
WELCOME_TITLE = "Set up the design-compare comparison"
WELCOME_BODY = (
    "This pull request adds the design-compare caller workflow and a"
    " config skeleton. Fill in the config (your app's start command and"
    " paths), then merge. From then on every pull request gets a"
    " design-fidelity comment."
)

#: The correlation artifact and its file, fixed by DC-21 (M6b).
CORRELATION_ARTIFACT = "design-compare-correlation"
CORRELATION_FILE = "correlation.json"

#: The comment artifact and its file, fixed here and handed to DC-32:
#: the workflow uploads the verdict file under this name; the receiver
#: posts ``comment.md`` bytes verbatim (R-H3).
COMMENT_ARTIFACT = "design-compare-comment"
COMMENT_FILE = "comment.md"

#: GitHub's documented comment body limit; past it the receiver posts
#: the fallback line instead (R-H3).
COMMENT_BODY_LIMIT = 65536

#: The project config's file name — the same name the engine loads
#: (``engine/config.py``), kept in sync by contract test, not copied.
CONFIG_FILENAME = "design-compare.json"

#: Paths of the three design-export scaffold files the welcome PR creates.
#: Values must equal ``design_export_path/field`` from the config skeleton
#: (kept in sync by contract test, not copied).
MAP_PATH = "design-export/map.json"
ROUTES_PATH = "design-export/routes.json"
PERSONAS_PATH = "design-export/personas.json"

#: The permissions the receiver's installation token needs: exactly the
#: manifest's ``default_permissions``. Metadata read is granted to
#: every app and cannot be requested, so it is absent here by
#: definition. ``issues`` is what lets the receiver post and update the
#: verdict comment — PR conversation comments are issue comments
#: (owner approved 2026-11-30).
REQUIRED_PERMISSIONS = {
    "contents": "write",
    "actions": "write",
    "pull_requests": "write",
    "workflows": "write",
    "issues": "write",
}

#: The machine marker (R-D4): the hidden HTML comment naming the
#: installation, repository and pull request the comment belongs to.
#: The receiver scans a PR's comments for this exact substring to find
#: the comment it may update in place; DC-16 renders it into every
#: comment it renders.
_MARKER_TEMPLATE = (
    "<!-- design-compare verdict: installation={installation_id}"
    " repository={repository}"
    " pull_request={pull_request_number} -->"
)


def marker(installation_id: str, repository: str, pull_request_number: str) -> str:
    """Build the machine marker for one pull request.

    Args:
        installation_id: The app installation's id, as GitHub spells
            it in the signed delivery.
        repository: The repository as ``owner/repo``.
        pull_request_number: The pull request's number.

    Returns:
        The exact marker string; an HTML comment invisible in the
        rendered comment.
    """
    return _MARKER_TEMPLATE.format(
        installation_id=installation_id,
        repository=repository,
        pull_request_number=pull_request_number,
    )


def find_marked_comment(
    comments: Iterable[dict],
    installation_id: str,
    repository: str,
    pull_request_number: str,
    author_login: str | None = None,
) -> int | None:
    """Find the receiver's own comment on a pull request by its marker.

    A comment belongs to the receiver only when its body contains the
    exact marker for this installation/repository/pull request triple;
    a marker naming any other triple, or a tweaked near-match, is
    someone else's comment and is never touched (dev case 3.12). The
    marker's values are public, so a commenter could paste the right
    marker into their own comment — when ``author_login`` is given,
    only a comment authored by that login counts as the receiver's, so
    a pasted marker cannot get a human comment replaced, and deleting
    the receiver's comment is the only way to remove a verdict.

    Args:
        comments: The pull request's comments as the API returns them
            (mappings with ``id`` and ``body``, optionally ``user``),
            in API order. The caller feeds pages until a match or
            exhaustion, so pagination never hides the comment (R5).
        author_login: When given, the author login a matching comment
            must carry.

    Returns:
        The id of the first comment carrying the marker, or ``None``
        when none does.
    """
    wanted = marker(installation_id, repository, pull_request_number)
    for comment in comments:
        if author_login is not None:
            author = (comment.get("user") or {}).get("login")
            if author != author_login:
                continue
        if wanted in str(comment.get("body", "")):
            return int(comment["id"])
    return None


def failure_line(marker_text: str, run_html_url: str) -> str:
    """Build the fixed failure line for a run that left no verdict.

    The line is constant: it names the Actions run and embeds the same
    machine marker as a verdict, so a later successful run replaces it
    in place (master R-H7's failed-then-success sequence).

    Args:
        marker_text: The marker for this delivery's triple.
        run_html_url: The run's HTML URL, shown to the installer.

    Returns:
        The exact failure comment body.
    """
    return (
        f"{marker_text}\n"
        f"design-compare did not produce a verdict for this pull request — "
        f"its Actions run {run_html_url} failed or left no readable result. "
        f"Open the run to see what went wrong."
    )


def missing_workflow_line(marker_text: str) -> str:
    """Build the fixed failure line for a run of a workflow file that is gone.

    The variant of :func:`failure_line` used when the dispatch itself
    fails: the caller file named by the contract is missing from the
    default branch (renamed, deleted).

    Args:
        marker_text: The marker for this delivery's triple.

    Returns:
        The exact missing-workflow comment body.
    """
    return (
        f"{marker_text}\n"
        f"design-compare could not start — the workflow file {CALLER_PATH} "
        f"is missing from the default branch. Restore it (the welcome "
        f"pull request adds it)."
    )


def fallback_line(marker_text: str, run_html_url: str) -> str:
    """Build the fixed fallback line for an unpostable verdict.

    The verdict file exists but cannot go out as a comment (over the
    body limit, undecodable); the line points at the artifact instead.
    It embeds the marker like any other receiver line (R7).

    Args:
        marker_text: The marker for this delivery's triple.
        run_html_url: The run's HTML URL, where the artifact lives.

    Returns:
        The exact fallback comment body.
    """
    return (
        f"{marker_text}\n"
        f"design-compare produced a verdict larger than GitHub's comment "
        f"limit. Read it in the run's artifacts instead: {run_html_url} "
        f"({COMMENT_FILE} inside the {COMMENT_ARTIFACT} archive)."
    )
