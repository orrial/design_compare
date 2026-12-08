"""Unit tests for the receiver's correlation-record validation (DC-24, R5).

The correlation record is the workflow's own upload, but everything a
run uploads is attacker-controllable, so the receiver validates it
against the DC-21 field table and against the signed delivery before
trusting it. Tests prove the shape rules, the delivery match, and the
run.id-only binding (attempt equality is deliberately not required —
GitHub's "re-run failed jobs" never re-executes the record step).
Traces to R5 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

_INSTALLATION = "12"
_REPOSITORY = "orrial/project"
_PULL_REQUEST = "7"
_HEAD_SHA = "a" * 40
_ENGINE_REPOSITORY = "orrial/design_compare"
_ENGINE_SHA = "b" * 40
_RUN_ID = 1234
_RUN_ATTEMPT = 1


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


RECORDS = _load("receiver_records_under_test", _RECEIVER / "records.py")


def _record() -> dict:
    """Build a canonical record exactly as the workflow's script writes it.

    Returns:
        The record mapping with every DC-21 field table field.
    """
    inputs = {
        "installation_id": _INSTALLATION,
        "repository": _REPOSITORY,
        "pull_request_number": _PULL_REQUEST,
        "pull_request_head_sha": _HEAD_SHA,
        "project_path": "engine/samples",
    }
    return {
        "schema_version": 1,
        # The four dispatch inputs sit at the top level; all five
        # (project_path included) are echoed inside ``inputs`` — the
        # DC-21 field table, per the m6b checker.
        "installation_id": _INSTALLATION,
        "repository": _REPOSITORY,
        "pull_request_number": _PULL_REQUEST,
        "pull_request_head_sha": _HEAD_SHA,
        "inputs": inputs,
        "engine": {"repository": _ENGINE_REPOSITORY, "sha": _ENGINE_SHA},
        "run": {"id": _RUN_ID, "attempt": _RUN_ATTEMPT},
    }


def test_the_canonical_record_is_valid() -> None:
    """The record the workflow writes, as DC-21 defines it, validates clean."""
    assert RECORDS.validate(_record()) == []


def test_a_record_with_a_missing_field_is_invalid() -> None:
    """Every field-table field is required; a dropped one is named."""
    record = _record()
    del record["pull_request_head_sha"]
    problems = RECORDS.validate(record)
    assert problems and "pull_request_head_sha" in problems[0]


def test_a_record_with_an_extra_field_is_invalid() -> None:
    """An unexpected top-level field is a problem, not a tolerated extra."""
    record = _record()
    record["note"] = "hello"
    problems = RECORDS.validate(record)
    assert problems and "note" in problems[0]


def test_a_malformed_record_is_invalid() -> None:
    """Broken formats are named, field and cause.

    Args:
        mutate: A function that breaks one rule of a copy of the
            canonical record.
    """
    cases = {
        "schema-version-drift": lambda r: r.update({"schema_version": 2}),
        "schema-version-bool": lambda r: r.update({"schema_version": True}),
        "schema-version-float": lambda r: r.update({"schema_version": 1.0}),
        "pr-number-not-digits": lambda r: r.update({"pull_request_number": "7a"}),
        "pr-number-numeric": lambda r: r.update({"pull_request_number": 7}),
        "head-sha-short": lambda r: r.update({"pull_request_head_sha": "a" * 39}),
        "head-sha-not-hex": lambda r: r.update({"pull_request_head_sha": "z" * 40}),
        "engine-incomplete": lambda r: r["engine"].pop("sha"),
        "run-id-string": lambda r: r["run"].update({"id": "1234"}),
        "inputs-missing-member": lambda r: r["inputs"].pop("project_path"),
        "inputs-extra-member": lambda r: r["inputs"].update({"extra": "x"}),
    }
    for name, mutate in cases.items():
        record = _record()
        mutate(record)
        problems = RECORDS.validate(record)
        assert problems, name


def test_a_non_mapping_record_is_invalid() -> None:
    """A zip-bomb or a JSON array in the artifact is invalid, not a crash."""
    for junk in ([], "x", None, 3):
        assert RECORDS.validate(junk), type(junk).__name__


@pytest.mark.parametrize(
    ("field", "value"),
    [("installation_id", "13"), ("repository", "orrial/other")],
)
def test_a_record_from_another_installation_or_repository_does_not_match(field: str, value: str) -> None:
    """Installation and repository come from the signed delivery, and must equal it."""
    record = _record()
    record[field] = value
    assert not RECORDS.matches_delivery(record, installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=_RUN_ID)


def test_a_record_of_another_run_does_not_match() -> None:
    """A record naming a different run id is not this delivery's record."""
    assert not RECORDS.matches_delivery(_record(), installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=999)


def test_the_run_id_matches_numerically() -> None:
    """The delivery's numeric run id matches the record's, however strung."""
    assert RECORDS.matches_delivery(_record(), installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=1234)
    assert RECORDS.matches_delivery(_record(), installation_id=_INSTALLATION, repository=_REPOSITORY, run_id="1234")


def test_a_record_from_attempt_one_matches_an_attempt_two_completion() -> None:
    """"Re-run failed jobs" keeps the attempt-1 record; the binding is run.id only."""
    record = _record()
    assert record["run"]["attempt"] == _RUN_ATTEMPT
    assert RECORDS.matches_delivery(record, installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=_RUN_ID)
    # A record carrying any other attempt value matches the same run:
    # the attempt plays no part in the match.
    record["run"]["attempt"] = 2
    assert RECORDS.matches_delivery(record, installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=_RUN_ID)


def test_an_invalid_record_never_matches() -> None:
    """Shape-invalid content fails the delivery match too, whatever its fields say."""
    record = _record()
    record["installation_id"] = _INSTALLATION
    record["repository"] = _REPOSITORY
    record["run"] = {"id": _RUN_ID, "attempt": _RUN_ATTEMPT, "extra": True}
    assert not RECORDS.matches_delivery(record, installation_id=_INSTALLATION, repository=_REPOSITORY, run_id=_RUN_ID)


def test_validating_a_copy_leaves_the_input_unmodified() -> None:
    """Validation is read-only: the caller may still log the record verbatim."""
    record = _record()
    record["schema_version"] = 2
    snapshot = copy.deepcopy(record)
    RECORDS.validate(record)
    assert record == snapshot
