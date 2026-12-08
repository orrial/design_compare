"""Unit tests for the receiver's event routing table (DC-24, R2).

Only four event/action pairs drive work; everything else is
acknowledged with 2XX and must cause no API call. Each test proves one
row of the routing table in ``app/receiver/events.py``. Traces to the
R2 acceptance criteria in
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


EVENTS = _load("receiver_events_under_test", _RECEIVER / "events.py")
FLOW = EVENTS.Flow


@pytest.mark.parametrize(
    ("event", "action", "flow"),
    [
        ("installation", "created", FLOW.WELCOME),
        ("installation_repositories", "added", FLOW.WELCOME),
        ("pull_request", "opened", FLOW.DISPATCH),
        ("pull_request", "reopened", FLOW.DISPATCH),
        ("pull_request", "synchronize", FLOW.DISPATCH),
        ("workflow_run", "completed", FLOW.VERDICT),
    ],
)
def test_a_routed_pair_reaches_its_flow(event: str, action: str, flow: object) -> None:
    """Each of the three flows is reached by exactly its event/action pairs."""
    assert EVENTS.route(event, action) is flow


@pytest.mark.parametrize(
    ("event", "action"),
    [
        ("installation", "deleted"),
        ("installation", "suspend"),
        ("installation", "unsuspend"),
        ("installation", "new_permissions_accepted"),
        ("installation_repositories", "removed"),
        ("pull_request", "closed"),
        ("pull_request", "edited"),
        ("pull_request", "labeled"),
        ("pull_request", "assigned"),
        ("pull_request", "ready_for_review"),
        ("workflow_run", "requested"),
        ("workflow_run", "in_progress"),
        ("push", None),
        ("ping", None),
    ],
)
def test_an_ignored_pair_routes_nowhere(event: str, action: str | None) -> None:
    """Every event or action outside the table is acknowledged and dropped."""
    assert EVENTS.route(event, action) is None


def test_a_missing_action_routes_nowhere() -> None:
    """A payload without an ``action`` field drives nothing."""
    assert EVENTS.route("pull_request", None) is None


def test_an_unknown_event_routes_nowhere() -> None:
    """An event name the receiver never subscribed to drives nothing."""
    assert EVENTS.route("issue_comment", "created") is None
