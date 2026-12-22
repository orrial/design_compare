"""Contract tests for the GitHub App registration manifest (DC-23, M7a).

The app is registered from ``app/manifest.json`` through GitHub's
manifest flow; this suite pins that file to the canonical registration
input. Exact equality, not a superset check: a permission added "just
in case" must fail here, not surface later as the app's blast radius.

Facts checked against GitHub Docs on 2026-11-25: manifest permission
values are the literals ``read``/``write`` (``write`` renders as "Read
and write"); metadata read is held by every app and cannot be requested
in a manifest; ``installation`` and ``installation_repositories`` are
delivered to every app and cannot be subscribed manually, so they are
deliberately absent from ``default_events``; the manifest cannot carry
a webhook secret (GitHub generates one and returns it in the conversion
exchange). Checked on 2026-11-29: an app needs the ``workflows``
permission to edit files under ``.github/workflows/``.

The suite also holds the operator runbook to the manifest: the table the
operator verifies the registration against must show every permission.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_FILE = ROOT / "app" / "manifest.json"
RUNBOOK_FILE = ROOT / "app" / "REGISTRATION.md"

# The canonical registration input, key by key. A key missing from the
# manifest fails registration; a key added to it grows the app beyond
# its requirements. The events are exactly the two the receiver's flows
# subscribe to: the installation events are implicit (every app
# receives them) and the workflow_dispatch *event* is not how a
# dispatched run is observed (workflow_run is).
CANONICAL: dict[str, Any] = {
    "url": "https://github.com/orrial/design_compare",
    "description": (
        "Compares a project's implemented web site against its Claude "
        "design artifacts; advisory findings only."
    ),
    "public": True,
    "redirect_url": "http://127.0.0.1:8799/registered",
    "hook_attributes": {
        "url": "https://design-compare-receiver-810375498693.europe-west1.run.app/webhook",
        "active": True,
    },
    "default_events": ["pull_request", "workflow_run"],
    "default_permissions": {
        "contents": "write",
        "actions": "write",
        "pull_requests": "write",
        "workflows": "write",
        "issues": "write",
    },
}


def _real() -> dict[str, Any]:
    """Load the committed manifest, the input every test judges.

    Returns:
        The parsed ``app/manifest.json``. A missing or invalid file
        fails the suite loudly — the artifact the contract is about
        does not exist yet.
    """
    return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))


def check_manifest(manifest: dict[str, Any]) -> list[str]:
    """Find what is wrong with the app registration manifest.

    Compares the manifest against the canonical registration input key
    by key: a missing key, an unexpected key, or a changed value is a
    problem, because the file is the exact input the registration form
    consumes and the exact set the receiver work contract-checks.

    Args:
        manifest: The parsed ``app/manifest.json``.

    Returns:
        A list of problems, each naming the offending path and what the
        contract expects; empty when the manifest is the canonical one.
    """
    problems: list[str] = []
    _diff("manifest", manifest, CANONICAL, problems)
    return problems


def _diff(path: str, got: Any, want: Any, problems: list[str]) -> None:
    """Record every difference between the manifest and the contract.

    Mappings are compared key by key so a problem names its exact path;
    lists are compared order-insensitively (GitHub reads ``default_events``
    as a set of subscriptions, not a sequence); anything else is compared
    by value.

    Args:
        path: The dotted path being compared, for the problem message.
        got: The manifest's value at the path.
        want: The contract's value at the path.
        problems: The list problem messages are appended to.
    """
    if isinstance(want, dict):
        if not isinstance(got, dict):
            problems.append(f"{path} must be the contract's mapping, got {type(got).__name__}")
            return
        for key in sorted(set(got) - set(want)):
            problems.append(f"{path}.{key} is not part of the contract (unexpected key)")
        for key in sorted(set(want) - set(got)):
            problems.append(f"{path}.{key} is missing (the contract requires it)")
        for key in sorted(set(got) & set(want)):
            _diff(f"{path}.{key}", got[key], want[key], problems)
        return
    if isinstance(want, list):
        # Order does not matter for a subscription list, but a manifest
        # that swapped the list for something unsortable must still
        # produce a problem message, not a TypeError.
        try:
            same = sorted(got) == sorted(want)
        except TypeError:
            same = got == want
        if not same:
            problems.append(f"{path} must be exactly {want}, got {got}")
        return
    if got != want:
        problems.append(f"{path} must be {want!r}, got {got!r}")


def test_the_committed_manifest_is_the_canonical_registration_input() -> None:
    """The file GitHub's registration form consumes is exactly the contract."""
    assert check_manifest(_real()) == []


def test_the_runbook_verifies_every_requested_permission() -> None:
    """The operator checks the registration against a table naming each permission."""
    runbook = RUNBOOK_FILE.read_text(encoding="utf-8")
    shown = dict(re.findall(r"^ *\| ([A-Z][A-Za-z ]+?) +\| (Read[^|]*?) +\|", runbook, flags=re.MULTILINE))
    # The settings page words the manifest's keys ("pull_requests" is "Pull requests"); metadata is implicit.
    expected = {key.replace("_", " ").capitalize(): "Read and write" for key in _real()["default_permissions"]}
    expected["Metadata"] = "Read-only (fixed)"
    assert shown == expected


# Each mutation is one way the registration could quietly grow beyond
# what the receiver requirements state, or one way it could stop
# working. The id names the mistake; the test message points back to it.
_MUTATIONS: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
    ("extra-permission-requested", lambda m: m["default_permissions"].update({"deployments": "write"})),
    ("permission-dropped", lambda m: m["default_permissions"].pop("pull_requests")),
    ("contents-weakened-to-read", lambda m: m["default_permissions"].update({"contents": "read"})),
    # Without it the welcome pull request cannot add the caller workflow (R-H1).
    ("workflows-dropped", lambda m: m["default_permissions"].pop("workflows")),
    ("workflows-weakened-to-read", lambda m: m["default_permissions"].update({"workflows": "read"})),
    # Without it the receiver cannot post or update the verdict comment,
    # which is an issue comment (R-H3; owner approved 2026-11-30).
    ("issues-dropped", lambda m: m["default_permissions"].pop("issues")),
    ("issues-weakened-to-read", lambda m: m["default_permissions"].update({"issues": "read"})),
    ("extra-event-subscribed", lambda m: m["default_events"].append("push")),
    ("event-dropped", lambda m: m["default_events"].remove("workflow_run")),
    ("app-made-private", lambda m: m.update({"public": False})),
    ("webhook-disabled", lambda m: m["hook_attributes"].update({"active": False})),
    ("unexpected-key-sneaks-in", lambda m: m.update({"token": "1h"})),
    ("canonical-key-missing", lambda m: m.pop("url")),
    ("secret-sneaks-into-hook", lambda m: m["hook_attributes"].update({"secret": "hunter2"})),
    ("webhook-url-changed-without-contract-change", lambda m: m["hook_attributes"].update({"url": "https://receiver.example.com/webhook"})),
]


@pytest.mark.parametrize(("name", "mutate"), _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_each_contract_rule_fails_when_it_is_broken(name: str, mutate: Callable[[dict[str, Any]], None]) -> None:
    """A rule that nothing can break is not a rule: every mutation must be reported."""
    manifest = copy.deepcopy(_real())
    mutate(manifest)
    assert check_manifest(manifest) != [], name
