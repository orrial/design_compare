"""L1 suite: the check that a release tag names the engine's version (DC-22, R-I3).

Engine releases are git tags, and a customer's pin bump should be a
reviewable one-line change with a human name beside the commit. That only
holds if the name is honest, so CI runs ``scripts/check_release_tag.py`` on
every pushed tag. Traces to C6 and AC-C6 in
``.requirements/20261206T063224Z_m6c_engine_ci_parity/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "check_release_tag.py"
_VERSION_FILE = _ROOT / "engine" / "version.py"


def _load() -> ModuleType:
    """Load the script by path, the way every suite in this repo does.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location("check_release_tag_under_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load()


def test_a_tag_that_is_v_plus_the_version_has_no_problem() -> None:
    """The one accepted shape."""
    assert CHECK.problems("v0.1.0", "0.1.0") == []


@pytest.mark.parametrize(
    ("tag", "fragment"),
    [
        ("v0.1.1", "does not name the engine's version"),
        ("v0.2.0", "does not name the engine's version"),
        ("0.1.0", "must start with v"),
        ("V0.1.0", "must start with v"),
        ("v0.1.0-rc1", "does not name the engine's version"),
        ("v0.1.0 ", "does not name the engine's version"),
        ("vv0.1.0", "does not name the engine's version"),
        ("v", "does not name the engine's version"),
        ("", "no tag"),
        ("main", "must start with v"),
    ],
)
def test_each_wrong_tag_is_reported_with_its_reason(tag: str, fragment: str) -> None:
    """A tag that is not exactly ``v`` plus the version fails, and the message says why."""
    found = CHECK.problems(tag, "0.1.0")
    assert len(found) == 1
    assert fragment in found[0]


def test_the_engines_own_version_is_read_from_its_stamp() -> None:
    """The script reads the same constant the engine stamps releases with (DC-20), not a copy."""
    stamped = [
        line.split("=", 1)[1].strip().strip('"')
        for line in _VERSION_FILE.read_text(encoding="utf-8").splitlines()
        if line.startswith("ENGINE_VERSION")
    ]
    assert stamped, "engine/version.py defines no ENGINE_VERSION"
    assert CHECK.engine_version() == stamped[0]


def test_main_exits_0_for_the_right_tag_and_1_naming_the_problem_otherwise(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command line is what CI runs: the exit code is the verdict, the message is on stderr."""
    assert CHECK.main([f"v{CHECK.engine_version()}"]) == 0
    assert CHECK.main(["v999.0.0"]) == 1
    assert "v999.0.0" in capsys.readouterr().err


def test_main_without_a_tag_fails_instead_of_passing() -> None:
    """A missing argument must never read as a pass."""
    with pytest.raises(SystemExit):
        CHECK.main([])
