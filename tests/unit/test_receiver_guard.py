"""Unit tests for the receiver's write-guard rules (DC-24, R8).

Every mutating GitHub call funnels through ``github.check_write``; the
rules are R-H8's: the receiver writes under ``.github/workflows/``
only through the welcome pull request — the caller file on the
welcome branch — never deletes, and never touches any other branch.
Traces to R8 in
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


# github.py uses the engine's plain sibling imports (the module's own
# folder on the path), so loading it needs that folder present first.
sys.path.insert(0, str(_RECEIVER))

GITHUB = _load("receiver_github_under_test", _RECEIVER / "github.py")

_CALLER = ".github/workflows/design-compare-caller.yml"
_WELCOME = "design-compare-welcome"


def test_writing_the_caller_on_the_welcome_branch_is_allowed() -> None:
    """The one write the receiver exists to make passes the guard."""
    assert GITHUB.check_write(_CALLER, _WELCOME) is None


def test_writing_the_config_skeleton_on_the_welcome_branch_is_allowed() -> None:
    """The skeleton is not a workflow file; the welcome branch is the only gate."""
    assert GITHUB.check_write("design-compare.json", _WELCOME) is None


@pytest.mark.parametrize(
    ("path", "branch"),
    [
        (_CALLER, "main"),
        (_CALLER, "some-feature"),
        (".github/workflows/other.yml", _WELCOME),
        (".github/workflows/design-compare-caller.yml.bak", _WELCOME),
        ("design-compare.json", "main"),
    ],
)
def test_a_write_off_the_welcome_branch_or_workflow_set_is_refused(path: str, branch: str) -> None:
    """Any write outside the welcome branch, or of any other workflow file, is refused."""
    assert GITHUB.check_write(path, branch) is not None


def test_a_delete_is_refused_everywhere() -> None:
    """The receiver never deletes repository files."""
    assert GITHUB.check_write(_CALLER, _WELCOME, delete=True) is not None
    assert GITHUB.check_write("design-compare.json", _WELCOME, delete=True) is not None
