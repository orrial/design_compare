"""Correlation-record validation for the design-compare receiver.

Everything a workflow run uploads is attacker-controllable, the
correlation record included, so the receiver validates it before
trusting it: first the DC-21 field table (shape, types, formats),
then equality against the signed delivery. A record that fails either
check drives the failure line, never a verdict post.
"""

from __future__ import annotations

import re
from typing import Any

#: The record's top-level fields: the four dispatch inputs plus the
#: groups DC-21's field table defines.
_DISPATCH_INPUTS = ("installation_id", "repository", "pull_request_number", "pull_request_head_sha")
_INPUT_NAMES = (*_DISPATCH_INPUTS, "project_path")
_TOP_LEVEL_FIELDS = sorted([*_DISPATCH_INPUTS, "engine", "inputs", "run", "schema_version"])

#: Field formats: the pull request number is a digit string, both
#: commit SHAs are 40 lowercase hex characters.
_PR_NUMBER = re.compile(r"^[0-9]+$")
_SHA_40 = re.compile(r"^[0-9a-f]{40}$")


def validate(record: Any) -> list[str]:
    """Check a record against the DC-21 field table.

    The rules are shape-only: exact field sets, types and formats.
    Whether the record belongs to *this* delivery is a separate
    question (see :func:`matches_delivery`).

    Args:
        record: The parsed ``correlation.json`` — any JSON value, since
            an artifact can contain anything.

    Returns:
        One message per broken rule, naming field and cause; empty
        when the record is a valid correlation record.
    """
    if not isinstance(record, dict):
        return ["the record must be a JSON object"]

    problems: list[str] = []

    # Exact field set, both directions: a missing field and an
    # unexpected field (a smuggled instruction, a future format) are
    # both problems.
    fields = sorted(record)
    if fields != _TOP_LEVEL_FIELDS:
        problems.append(
            f"record fields must be exactly {_TOP_LEVEL_FIELDS}, got {fields}"
        )
        return problems

    # Schema version first: an unknown format must not be half-read.
    # True and 1.0 both equal 1, so the type is checked explicitly.
    if not isinstance(record["schema_version"], int) or isinstance(record["schema_version"], bool) or record["schema_version"] != 1:
        problems.append(f"record schema_version must be the integer 1, got {record['schema_version']!r}")

    for name in _DISPATCH_INPUTS:
        value = record[name]
        if not isinstance(value, str):
            problems.append(f"record {name} must be a string, got {type(value).__name__}")
    if not _PR_NUMBER.match(str(record["pull_request_number"])):
        problems.append(f"record pull_request_number must be digits, got {record['pull_request_number']!r}")
    if not _SHA_40.match(str(record["pull_request_head_sha"])):
        problems.append(
            f"record pull_request_head_sha must be 40 lowercase hex characters,"
            f" got {record['pull_request_head_sha']!r}"
        )

    problems.extend(_check_inputs(record["inputs"]))
    problems.extend(_check_engine(record["engine"]))
    problems.extend(_check_run(record["run"]))
    return problems


def _check_inputs(inputs: Any) -> list[str]:
    """Check the record's ``inputs`` group against the five dispatch inputs.

    Args:
        inputs: The record's ``inputs`` value.

    Returns:
        One message per broken rule.
    """
    if not isinstance(inputs, dict):
        return [f"record inputs must be an object, got {type(inputs).__name__}"]
    problems: list[str] = []
    if sorted(inputs) != sorted(_INPUT_NAMES):
        problems.append(f"record inputs must have exactly the keys {sorted(_INPUT_NAMES)}, got {sorted(inputs)}")
    for name, value in inputs.items():
        if not isinstance(value, str):
            problems.append(f"record inputs.{name} must be a string, got {type(value).__name__}")
    return problems


def _check_engine(engine: Any) -> list[str]:
    """Check the record's ``engine`` group (repository and pinned SHA).

    Args:
        engine: The record's ``engine`` value.

    Returns:
        One message per broken rule.
    """
    if not isinstance(engine, dict) or sorted(engine) != ["repository", "sha"]:
        return ["record engine must be an object with exactly the keys ['repository', 'sha']"]
    problems: list[str] = []
    if not isinstance(engine["repository"], str) or not engine["repository"]:
        problems.append("record engine.repository must be a non-empty string")
    if not _SHA_40.match(str(engine["sha"])):
        problems.append(f"record engine.sha must be 40 lowercase hex characters, got {engine['sha']!r}")
    return problems


def _check_run(run: Any) -> list[str]:
    """Check the record's ``run`` group (id and attempt, both integers).

    Args:
        run: The record's ``run`` value.

    Returns:
        One message per broken rule.
    """
    if not isinstance(run, dict) or sorted(run) != ["attempt", "id"]:
        return ["record run must be an object with exactly the keys ['attempt', 'id']"]
    problems: list[str] = []
    for name in ("id", "attempt"):
        if not isinstance(run[name], int) or isinstance(run[name], bool):
            problems.append(f"record run.{name} must be an integer, got {run[name]!r}")
    return problems


def matches_delivery(
    record: Any,
    *,
    installation_id: str,
    repository: str,
    run_id: int | str,
) -> bool:
    """Check that a record belongs to the delivery it arrived with.

    Installation and repository come from the signed webhook, never
    from the artifact, and the record must echo them; the record's run
    id must be the delivered run's. The attempt is deliberately not
    compared: GitHub's "re-run failed jobs" re-runs no successful step,
    so the surviving record keeps attempt 1 while the completion
    reports attempt 2 (the binding is run.id only).

    Args:
        record: The parsed ``correlation.json``.
        installation_id: The installation id from the signed delivery.
        repository: The repository from the signed delivery.
        run_id: The delivered run's id, as a number or digit string.

    Returns:
        True only when the record is shape-valid (per
        :func:`validate`) and matches the delivery on all three values.
    """
    if validate(record):
        return False
    if record["installation_id"] != installation_id:
        return False
    if record["repository"] != repository:
        return False
    return int(record["run"]["id"]) == int(run_id)
