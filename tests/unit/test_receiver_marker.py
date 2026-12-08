"""Unit tests for the receiver's comment marker (DC-24, R5, R-D4).

The marker is the hidden HTML comment naming installation, repository
and pull request by which the receiver finds and updates its own
comment in place. Tests prove the exact pinned format, the matcher's
triple equality, and its refusal of tweaked or foreign markers.
Traces to R5/R7 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

_INSTALLATION = "12"
_REPOSITORY = "orrial/project"
_PULL_REQUEST = "7"
_MARKER = (
    f"<!-- design-compare verdict: installation={_INSTALLATION} "
    f"repository={_REPOSITORY} pull_request={_PULL_REQUEST} -->"
)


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


CONTRACT = _load("receiver_contract_under_test", _RECEIVER / "contract.py")


def test_the_marker_is_the_pinned_exact_string() -> None:
    """The format the receiver and DC-16's renderer must agree on, byte for byte."""
    built = CONTRACT.marker(_INSTALLATION, _REPOSITORY, _PULL_REQUEST)
    assert built == _MARKER


def _comment(comment_id: int, body: str) -> dict:
    """Build an issue-comment shape as the API returns it.

    Args:
        comment_id: The comment's id.
        body: The comment's Markdown body.

    Returns:
        The minimal comment mapping the matcher consumes.
    """
    return {"id": comment_id, "body": body}


def test_a_comment_carrying_the_marker_is_found() -> None:
    """The receiver's own comment is found among a PR's comments."""
    comments = [
        _comment(101, "An unrelated human comment"),
        _comment(102, f"Verdict text\n{_MARKER}\n"),
        _comment(103, "Another human comment"),
    ]
    found = CONTRACT.find_marked_comment(comments, _INSTALLATION, _REPOSITORY, _PULL_REQUEST)
    assert found == 102


def test_a_marker_naming_another_pull_request_is_not_matched() -> None:
    """A comment whose marker names a different PR of the same repo is never updated."""
    other = CONTRACT.marker(_INSTALLATION, _REPOSITORY, "8")
    assert CONTRACT.find_marked_comment([_comment(201, other)], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None


def test_a_marker_naming_another_repository_is_not_matched() -> None:
    """A comment whose marker names a different repository is never updated."""
    other = CONTRACT.marker(_INSTALLATION, "orrial/other", _PULL_REQUEST)
    assert CONTRACT.find_marked_comment([_comment(202, other)], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None


def test_a_marker_naming_another_installation_is_not_matched() -> None:
    """A comment whose marker names a different installation is never updated."""
    other = CONTRACT.marker("13", _REPOSITORY, _PULL_REQUEST)
    assert CONTRACT.find_marked_comment([_comment(203, other)], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None


def test_a_tweaked_marker_is_not_matched() -> None:
    """A near-identical forged marker (spacing, wording) is not the receiver's."""
    tweaked = _MARKER.replace("verdict: ", "verdict:  ")
    assert CONTRACT.find_marked_comment([_comment(204, tweaked)], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None


def test_the_first_marked_comment_wins() -> None:
    """With two matching comments (should not happen), the earliest is updated."""
    comments = [_comment(301, f"x{_MARKER}"), _comment(302, _MARKER)]
    found = CONTRACT.find_marked_comment(comments, _INSTALLATION, _REPOSITORY, _PULL_REQUEST)
    assert found == 301


def test_no_matching_comment_yields_none() -> None:
    """A PR the receiver never commented on yields no match, not an error."""
    assert CONTRACT.find_marked_comment([], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None
    assert CONTRACT.find_marked_comment([_comment(303, "no marker")], _INSTALLATION, _REPOSITORY, _PULL_REQUEST) is None


def test_a_pasted_marker_by_another_author_is_not_matched() -> None:
    """The marker's values are public; only the receiver's own author counts.

    A commenter pasting the derivable marker into their own comment
    must not get that comment replaced by the verdict.
    """
    pasted = _comment(304, f"Looks great {_MARKER}")
    pasted["user"] = {"login": "some-commenter"}
    assert (
        CONTRACT.find_marked_comment(
            [pasted], _INSTALLATION, _REPOSITORY, _PULL_REQUEST, author_login="orrial-design-compare[bot]"
        )
        is None
    )
    own = dict(_comment(305, _MARKER))
    own["user"] = {"login": "orrial-design-compare[bot]"}
    assert (
        CONTRACT.find_marked_comment(
            [own], _INSTALLATION, _REPOSITORY, _PULL_REQUEST, author_login="orrial-design-compare[bot]"
        )
        == 305
    )
