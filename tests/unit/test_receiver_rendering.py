"""Unit tests for the receiver's welcome-PR rendering (DC-24, R3, R7).

The welcome pull request carries exactly two files: the caller
workflow rendered from the committed template with the deployment's
engine pin, and the config skeleton's bytes unchanged. Tests prove the
rendering is a clean substitution, that the skeleton travels
byte-for-byte, and that nothing speculative is added.
Traces to R3/R7 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import yaml

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"
_SKELETON = _ROOT / "app" / "templates" / "design-compare.json"

_ENGINE_REPOSITORY = "orrial/design_compare"
_ENGINE_SHA = "b" * 40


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


RENDERING = _load("receiver_rendering_under_test", _RECEIVER / "rendering.py")
CONTRACT = _load("receiver_contract_under_test", _RECEIVER / "contract.py")


def test_the_rendered_caller_pins_exactly_the_given_engine() -> None:
    """The two placeholders become the deployment's pin, spelled owner/repo@sha."""
    rendered = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    assert f"uses: {_ENGINE_REPOSITORY}/.github/workflows/design-compare.yml@{_ENGINE_SHA}" in rendered


def test_the_rendered_caller_keeps_no_placeholder() -> None:
    """An unrendered placeholder would break the customer's workflow silently."""
    rendered = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    assert "__ENGINE_REPOSITORY__" not in rendered
    assert "__ENGINE_SHA__" not in rendered


def test_the_rendered_caller_is_valid_yaml_with_the_pinned_caller_path() -> None:
    """The rendered text parses and dispatches the reusable workflow by its path."""
    rendered = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    parsed = yaml.safe_load(rendered)
    # PyYAML reads the bare key ``on`` as boolean True (YAML 1.1); the
    # repo's suites normalize it the same way.
    parsed["on"] = parsed.pop(True)
    job = parsed["jobs"]["design-compare"]
    assert job["uses"] == f"{_ENGINE_REPOSITORY}/.github/workflows/design-compare.yml@{_ENGINE_SHA}"
    assert list(parsed["on"]) == ["workflow_dispatch"]


def test_the_caller_lands_at_the_contract_path() -> None:
    """The file name the receiver writes is the one pinned in the contract."""
    assert CONTRACT.CALLER_PATH == ".github/workflows/design-compare-caller.yml"


def test_the_skeleton_travels_byte_for_byte() -> None:
    """The config file the welcome PR writes is the committed skeleton, unchanged."""
    committed = _SKELETON.read_bytes()
    assert RENDERING.skeleton_bytes() == committed


def test_rendering_is_deterministic() -> None:
    """Same pin in, same bytes out — a re-rendered welcome PR cannot drift."""
    first = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    second = RENDERING.render_caller(_ENGINE_REPOSITORY, _ENGINE_SHA)
    assert first == second
    assert "__ENGINE_REPOSITORY__" not in first
    assert "__ENGINE_SHA__" not in first
