"""Unit tests for the receiver's welcome-PR rendering (DC-24, DC-46, R3, R7).

The welcome pull request carries five files: the caller workflow rendered from
the committed template with the deployment's engine pin, the config skeleton,
and three design-export scaffold files (map, routes, personas). Tests prove the
rendering is a clean substitution, that verbatim files travel byte-for-byte,
and that the scaffolds are structurally valid JSON.
Traces to R3/R7 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md`` and
DC-46 in ``.requirements/20261222T150000Z_dc46_design_export_scaffold/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import yaml

import json

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"
_SKELETON = _ROOT / "app" / "templates" / "design-compare.json"
_SCAFFOLD_MAP = _ROOT / "app" / "templates" / "design-export" / "map.json"
_SCAFFOLD_ROUTES = _ROOT / "app" / "templates" / "design-export" / "routes.json"
_SCAFFOLD_PERSONAS = _ROOT / "app" / "templates" / "design-export" / "personas.json"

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


def test_scaffold_map_travels_byte_for_byte() -> None:
    """The map scaffold the welcome PR writes is the committed template, unchanged."""
    assert RENDERING.scaffold_map_bytes() == _SCAFFOLD_MAP.read_bytes()


def test_scaffold_routes_travels_byte_for_byte() -> None:
    """The routes scaffold the welcome PR writes is the committed template, unchanged."""
    assert RENDERING.scaffold_routes_bytes() == _SCAFFOLD_ROUTES.read_bytes()


def test_scaffold_personas_travels_byte_for_byte() -> None:
    """The personas scaffold the welcome PR writes is the committed template, unchanged."""
    assert RENDERING.scaffold_personas_bytes() == _SCAFFOLD_PERSONAS.read_bytes()


def test_scaffold_map_is_valid_json_with_schema_2() -> None:
    """The map scaffold parses as JSON, declares schema 2, and has defaults and screens keys."""
    parsed = json.loads(RENDERING.scaffold_map_bytes())
    assert parsed["schema"] == 2
    assert "defaults" in parsed
    assert "screens" in parsed


def test_scaffold_routes_is_a_json_array() -> None:
    """The routes scaffold parses as a JSON array."""
    assert isinstance(json.loads(RENDERING.scaffold_routes_bytes()), list)


def test_scaffold_personas_is_a_json_array() -> None:
    """The personas scaffold parses as a JSON array."""
    assert isinstance(json.loads(RENDERING.scaffold_personas_bytes()), list)


def test_setup_workflow_travels_byte_for_byte() -> None:
    """setup_workflow_bytes() equals the committed template file verbatim."""
    _TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"
    expected = (_TEMPLATES / "design-compare.setup.yml").read_bytes()
    assert RENDERING.setup_workflow_bytes() == expected


# ---------------------------------------------------------------------------
# DC-46: populated rendering functions
# ---------------------------------------------------------------------------


def test_populated_map_bytes_produces_valid_json() -> None:
    """populated_map_bytes returns bytes that parse as a JSON dict (AC1)."""
    result = json.loads(RENDERING.populated_map_bytes(["Home"]))
    assert isinstance(result, dict)


def test_populated_map_bytes_empty_produces_schema2_empty_screens() -> None:
    """populated_map_bytes([]) yields schema-2 JSON with an empty screens array (AC2)."""
    result = json.loads(RENDERING.populated_map_bytes([]))
    assert result["schema"] == 2
    assert result["screens"] == []


def test_populated_map_bytes_produces_one_stub_per_title() -> None:
    """Each title maps to one stub entry with marked=False and route=REPLACE-ME (AC3)."""
    result = json.loads(RENDERING.populated_map_bytes(["Home", "Settings"]))
    assert len(result["screens"]) == 2
    for screen in result["screens"]:
        assert screen["marked"] is False
        assert screen["route"] == "REPLACE-ME"


def test_populated_map_bytes_round_trip() -> None:
    """json.loads round-trip confirms exact structure for a known title list (AC2, AC3)."""
    result = json.loads(RENDERING.populated_map_bytes(["Alpha", "Beta"]))
    assert result["schema"] == 2
    assert result["screens"] == [
        {"title": "Alpha", "marked": False, "route": "REPLACE-ME"},
        {"title": "Beta", "marked": False, "route": "REPLACE-ME"},
    ]


def test_populated_personas_bytes_passthrough() -> None:
    """populated_personas_bytes returns the given demos as a JSON array (AC4)."""
    demos = ["light", "dark"]
    assert json.loads(RENDERING.populated_personas_bytes(demos)) == demos


def test_populated_personas_bytes_empty_falls_back_to_active() -> None:
    """populated_personas_bytes([]) returns [\"active\"] as the fallback (AC5)."""
    assert json.loads(RENDERING.populated_personas_bytes([])) == ["active"]


def test_populated_routes_bytes_prefixes_slash() -> None:
    """populated_routes_bytes prefixes each screen slug with / (AC6)."""
    assert json.loads(RENDERING.populated_routes_bytes(["home", "settings"])) == [
        "/home",
        "/settings",
    ]


def test_populated_routes_bytes_empty_returns_empty_array() -> None:
    """populated_routes_bytes([]) returns [] (AC7)."""
    assert json.loads(RENDERING.populated_routes_bytes([])) == []


def test_populated_rendering_functions_return_bytes() -> None:
    """All three populated functions return bytes, not str (AC8)."""
    assert isinstance(RENDERING.populated_map_bytes([]), bytes)
    assert isinstance(RENDERING.populated_personas_bytes([]), bytes)
    assert isinstance(RENDERING.populated_routes_bytes([]), bytes)
