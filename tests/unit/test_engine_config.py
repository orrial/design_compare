"""Unit tests for the engine's project config schema and loader (DC-20, M6a).

Each test proves one behaviour of ``engine/config.py`` against a
synthetic project tree built in a temporary directory: the schema
version 1 field set (R-F1), strict failure modes naming field and
cause, path discipline, the canvas enumeration contract, and the
tolerance/version gates. Traces to the ACs in
``.requirements/20261127T135432Z_m6a_config_schema/REQUIREMENTS.md``
(F1-F6).
"""

from __future__ import annotations

import importlib.util
import json
import string
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE = _ROOT / "engine"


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


CFG = _load("config_under_test", _ENGINE / "config.py")
VER = _load("version_under_test", _ENGINE / "version.py")

BASE_CONFIG: dict[str, Any] = {
    "schema_version": 1,
    "design_export_path": "export",
    "map_path": "screens.json",
    "route_manifest_path": "routes.json",
    "persona_list_path": "personas.json",
    "app_start_command": "npm run dev",
    "app_origin": "http://127.0.0.1:8080",
    "login_storage_state_paths": {"owner": "login-states/owner.json"},
    "font_source": "fonts",
    "browser_projects": ["chromium"],
}


def _make_project(tmp_path: Path, config: dict[str, Any] | None = None) -> Path:
    """Build a minimal valid project tree and write its config file.

    Args:
        tmp_path: The directory to build the project in (its root).
        config: The config content; ``BASE_CONFIG`` when omitted.

    Returns:
        The project root (the directory holding the config file).
    """
    (tmp_path / "export" / "canvas-a").mkdir(parents=True, exist_ok=True)
    (tmp_path / "export" / "canvas-a" / "canvas.html").write_text(
        "<!DOCTYPE html><html><body>fixture</body></html>", encoding="utf-8"
    )
    (tmp_path / "login-states").mkdir(exist_ok=True)
    for rel in ("screens.json", "routes.json", "personas.json", "login-states/owner.json"):
        (tmp_path / rel).write_text("{}", encoding="utf-8")
    (tmp_path / "fonts").mkdir(exist_ok=True)
    _write_config(tmp_path, config if config is not None else dict(BASE_CONFIG))
    return tmp_path


def _write_config(root: Path, data: dict[str, Any], *, encoding: str = "utf-8") -> None:
    """Write the config content as JSON into a project root.

    Args:
        root: The project root holding ``design-compare.json``.
        data: The config content.
        encoding: The text encoding to write with (``utf-8-sig`` adds a BOM).
    """
    (root / CFG.CONFIG_FILENAME).write_text(json.dumps(data), encoding=encoding)


def _load_project(tmp_path: Path, config: dict[str, Any] | None = None) -> Any:
    """Build a project tree and load its config, failing loudly if invalid.

    Args:
        tmp_path: The directory to build the project in.
        config: The config content; ``BASE_CONFIG`` when omitted.

    Returns:
        The loaded ``Config``.
    """
    return CFG.load_config(_make_project(tmp_path, config) / CFG.CONFIG_FILENAME)


# F1 — the field set, types, and the config file's own failure modes.


def test_minimal_valid_config_loads_all_fields_typed_and_resolved(tmp_path: Path) -> None:
    """A minimal valid config loads with every field typed and path-resolved."""
    cfg = _load_project(tmp_path)
    assert cfg.schema_version == 1
    assert cfg.design_export_path == "export"
    assert cfg.map_path == "screens.json"
    assert cfg.route_manifest_path == "routes.json"
    assert cfg.persona_list_path == "personas.json"
    assert cfg.app_start_command == "npm run dev"
    assert cfg.app_origin == "http://127.0.0.1:8080"
    assert cfg.app_address == ("127.0.0.1", 8080)
    assert cfg.viewport == (1280, 720)
    assert cfg.login_storage_state_paths == {"owner": "login-states/owner.json"}
    assert cfg.font_source == "fonts"
    assert cfg.browser_projects == ("chromium",)
    assert cfg.project_root == tmp_path
    assert cfg.design_export == tmp_path / "export"
    assert cfg.map_file == tmp_path / "screens.json"
    assert cfg.route_manifest_file == tmp_path / "routes.json"
    assert cfg.persona_list_file == tmp_path / "personas.json"
    assert cfg.font_source_dir == tmp_path / "fonts"


def test_unknown_key_fails_naming_it(tmp_path: Path) -> None:
    """A config carrying a key outside the schema fails naming the key."""
    config = dict(BASE_CONFIG, extra_field="nope")
    with pytest.raises(CFG.ConfigError, match="extra_field"):
        _load_project(tmp_path, config)


def test_missing_required_key_fails_naming_it(tmp_path: Path) -> None:
    """A config missing a required field fails naming the field."""
    config = dict(BASE_CONFIG)
    del config["map_path"]
    with pytest.raises(CFG.ConfigError, match="map_path"):
        _load_project(tmp_path, config)


def test_app_start_command_wrong_type_fails_naming_the_field(tmp_path: Path) -> None:
    """A non-string start command fails naming ``app_start_command``."""
    with pytest.raises(CFG.ConfigError, match="app_start_command"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_command=42))


def test_login_storage_state_paths_list_fails_naming_the_field(tmp_path: Path) -> None:
    """A list where the actor-to-file map belongs fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="login_storage_state_paths"):
        _load_project(tmp_path, dict(BASE_CONFIG, login_storage_state_paths=["x"]))


def test_empty_browser_projects_fails(tmp_path: Path) -> None:
    """An empty browser list fails — the engine cannot know what to run."""
    with pytest.raises(CFG.ConfigError, match="browser_projects"):
        _load_project(tmp_path, dict(BASE_CONFIG, browser_projects=[]))


def test_absent_config_file_fails_naming_the_file(tmp_path: Path) -> None:
    """A missing config file is a ConfigError naming the file, not an OSError."""
    with pytest.raises(CFG.ConfigError, match=CFG.CONFIG_FILENAME):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


def test_invalid_json_fails_naming_file_and_error(tmp_path: Path) -> None:
    """A non-JSON config file is a ConfigError naming the file and the cause."""
    _make_project(tmp_path)
    (tmp_path / CFG.CONFIG_FILENAME).write_text("not json at all", encoding="utf-8")
    with pytest.raises(CFG.ConfigError) as excinfo:
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)
    assert CFG.CONFIG_FILENAME in str(excinfo.value)
    assert "JSON" in str(excinfo.value)


def test_non_finite_numbers_fail_naming_the_token(tmp_path: Path) -> None:
    """A NaN tolerance is rejected: json.dumps emits it, RFC 8259 forbids it."""
    config = dict(BASE_CONFIG, default_tolerances={"delta_e": float("nan")})
    _make_project(tmp_path, config)
    with pytest.raises(CFG.ConfigError, match="non-finite number NaN"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


def test_bom_prefixed_config_loads(tmp_path: Path) -> None:
    """A config written by a Windows editor with a BOM loads fine."""
    _make_project(tmp_path)
    _write_config(tmp_path, dict(BASE_CONFIG), encoding="utf-8-sig")
    cfg = CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)
    assert cfg.schema_version == 1


# F2 — path discipline: shape rules, existence, and the typed file/dir checks.

ILLEGAL_PATHS = [
    "/etc/design",
    "C:\\design",
    "..\\design",
    "../design",
    "design/../map",
    "design/./map",
    ".",
    "~/design",
    "design\\export",
    "",
]


@pytest.mark.parametrize("bad", ILLEGAL_PATHS)
def test_illegal_path_value_fails_naming_the_field(tmp_path: Path, bad: str) -> None:
    """Each illegal path shape fails naming the field, whatever field it sits in."""
    for field in ("design_export_path", "map_path"):
        config = dict(BASE_CONFIG, **{field: bad})
        with pytest.raises(CFG.ConfigError, match=field):
            _load_project(tmp_path, config)


_name = st.text(alphabet=string.ascii_letters + string.digits + "-_", min_size=1, max_size=8)


@settings(max_examples=25, deadline=None)
@given(
    st.one_of(
        st.builds(lambda n: f"/{n}/x", _name),
        st.builds(lambda n: f"{n}\\sub", _name),
        st.builds(lambda a, b: f"{a}/../{b}", _name, _name),
    )
)
def test_property_every_illegal_path_shape_is_rejected_naming_the_field(bad: str) -> None:
    """Every generated illegal path shape is rejected with the field named."""
    import tempfile

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _make_project(root, dict(BASE_CONFIG, map_path=bad))
        with pytest.raises(CFG.ConfigError, match="map_path"):
            CFG.load_config(root / CFG.CONFIG_FILENAME)


def test_missing_map_file_fails_naming_field_and_path(tmp_path: Path) -> None:
    """A path field naming a missing file fails with the field and the path."""
    config = dict(BASE_CONFIG, map_path="screens-missing.json")
    _make_project(tmp_path, config)
    with pytest.raises(CFG.ConfigError) as excinfo:
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)
    assert "map_path" in str(excinfo.value)
    assert "screens-missing.json" in str(excinfo.value)


def test_font_source_pointing_at_file_fails(tmp_path: Path) -> None:
    """A folder field pointing at a plain file fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="font_source"):
        _load_project(tmp_path, dict(BASE_CONFIG, font_source="screens.json"))


def test_storage_state_pointing_at_directory_fails(tmp_path: Path) -> None:
    """A login storage state naming a directory instead of a file fails."""
    with pytest.raises(CFG.ConfigError, match="login_storage_state_paths"):
        _load_project(tmp_path, dict(BASE_CONFIG, login_storage_state_paths={"owner": "fonts"}))


def test_storage_state_missing_file_fails_naming_the_actor(tmp_path: Path) -> None:
    """A storage state naming a missing file fails naming field and value."""
    config = dict(BASE_CONFIG, login_storage_state_paths={"customer": "login-states/ghost.json"})
    with pytest.raises(CFG.ConfigError, match="customer"):
        _load_project(tmp_path, config)


def test_empty_login_storage_state_map_loads(tmp_path: Path) -> None:
    """An empty storage-state map loads: a public-only project has no logins."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, login_storage_state_paths={}))
    assert cfg.login_storage_state_paths == {}


# F3 — the export folder contract: canvases as subfolders, one bundle each.


def test_canvas_list_exposes_the_bundle_path(tmp_path: Path) -> None:
    """A one-canvas export folder resolves to that canvas and its bundle."""
    cfg = _load_project(tmp_path)
    assert [c.name for c in cfg.canvases] == ["canvas-a"]
    assert cfg.canvases[0].bundle == tmp_path / "export" / "canvas-a" / "canvas.html"


def test_two_canvases_exposed_in_lexicographic_name_order(tmp_path: Path) -> None:
    """Canvas order follows the folder names by codepoint, not the platform.

    Path comparison case-folds on Windows and not on POSIX, so the sort
    keys on the plain name: mixed-case names must order identically on
    both.
    """
    root = tmp_path
    (root / "export" / "alpha" / "").mkdir(parents=True)
    (root / "export" / "alpha" / "late.html").write_text("<html></html>", encoding="utf-8")
    (root / "export" / "Beta" / "").mkdir(parents=True)
    (root / "export" / "Beta" / "early.html").write_text("<html></html>", encoding="utf-8")
    (root / "export" / "notes.md").write_text("not a canvas", encoding="utf-8")
    for rel in ("screens.json", "routes.json", "personas.json", "login-states/owner.json"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("{}", encoding="utf-8")
    (root / "fonts").mkdir(exist_ok=True)
    _write_config(root, dict(BASE_CONFIG))
    cfg = CFG.load_config(root / CFG.CONFIG_FILENAME)
    assert [c.name for c in cfg.canvases] == ["Beta", "alpha"]


def test_bundle_suffix_match_is_case_sensitive(tmp_path: Path) -> None:
    """A ``Bundle.HTML`` file is not a bundle on any platform."""
    config = dict(BASE_CONFIG, design_export_path="export")
    _make_project(tmp_path, config)
    (tmp_path / "export" / "canvas-a" / "canvas.html").unlink()
    (tmp_path / "export" / "canvas-a" / "Bundle.HTML").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(CFG.ConfigError, match="holds no"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


def test_empty_export_folder_fails_naming_it(tmp_path: Path) -> None:
    """An export folder with no canvas subfolders fails naming the folder."""
    config = dict(BASE_CONFIG, design_export_path="empty-export")
    _make_project(tmp_path, config)
    (tmp_path / "empty-export").mkdir()
    with pytest.raises(CFG.ConfigError, match="empty-export"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


def test_canvas_folder_without_html_fails_naming_it(tmp_path: Path) -> None:
    """A canvas folder holding no bundle fails naming the folder."""
    config = dict(BASE_CONFIG, design_export_path="export")
    _make_project(tmp_path, config)
    (tmp_path / "export" / "canvas-a" / "canvas.html").unlink()
    with pytest.raises(CFG.ConfigError, match="canvas-a"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


def test_canvas_folder_with_two_bundles_fails_naming_it(tmp_path: Path) -> None:
    """A canvas folder holding two bundles is ambiguous and fails naming the folder."""
    config = dict(BASE_CONFIG, design_export_path="export")
    _make_project(tmp_path, config)
    (tmp_path / "export" / "canvas-a" / "other.html").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(CFG.ConfigError, match="canvas-a"):
        CFG.load_config(tmp_path / CFG.CONFIG_FILENAME)


# M4a (DC-15) — the recorded refresh manifest's place (F2): a convention,
# not a config field; the file is written after the first accepted refresh
# and so need not exist.


def test_each_canvas_names_its_recorded_manifest_by_convention(tmp_path: Path) -> None:
    """Each canvas carries its record's path and file, derived, not configured (AC2.1)."""
    cfg = _load_project(tmp_path)
    assert cfg.canvases[0].refresh_manifest_path == "refresh-manifests/canvas-a.json"
    assert cfg.canvases[0].refresh_manifest_file == tmp_path / "refresh-manifests" / "canvas-a.json"


def test_a_missing_refresh_manifest_file_is_not_a_config_error(tmp_path: Path) -> None:
    """A canvas without a recorded manifest loads: the record comes with the first refresh (AC2.2)."""
    cfg = _load_project(tmp_path)
    assert not cfg.canvases[0].refresh_manifest_file.exists()


# F4 — browser projects: non-empty, supported, no duplicates.


def test_unsupported_browser_project_fails_naming_it(tmp_path: Path) -> None:
    """A browser the v1 engine does not support fails naming the project."""
    with pytest.raises(CFG.ConfigError, match="firefox"):
        _load_project(tmp_path, dict(BASE_CONFIG, browser_projects=["firefox"]))


def test_duplicate_browser_projects_fail(tmp_path: Path) -> None:
    """A duplicated browser project fails instead of running the project twice."""
    with pytest.raises(CFG.ConfigError, match="browser_projects"):
        _load_project(tmp_path, dict(BASE_CONFIG, browser_projects=["chromium", "chromium"]))


# F5 — default tolerances: shape gate and the defaults fill.


def test_layout_px_number_passes(tmp_path: Path) -> None:
    """A numeric layout_px is accepted; the other axis keeps the engine default."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances={"layout_px": 8}))
    assert cfg.default_tolerances == {"layout_px": 8, "delta_e": 3.0}


def test_layout_px_xy_object_passes(tmp_path: Path) -> None:
    """A per-axis layout_px object is accepted."""
    tolerances = {"layout_px": {"x": 2, "y": 4}, "delta_e": None}
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances=tolerances))
    assert cfg.default_tolerances == tolerances


def test_layout_px_null_switches_the_axis_off(tmp_path: Path) -> None:
    """An explicit null layout_px is kept (axis off); delta_e keeps its default."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances={"layout_px": None}))
    assert cfg.default_tolerances == {"layout_px": None, "delta_e": 3.0}


def test_layout_px_string_fails(tmp_path: Path) -> None:
    """A string layout_px fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="default_tolerances"):
        _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances={"layout_px": "8"}))


def test_delta_e_list_fails(tmp_path: Path) -> None:
    """A list delta_e fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="default_tolerances"):
        _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances={"delta_e": [1]}))


def test_unknown_tolerance_key_fails(tmp_path: Path) -> None:
    """A tolerance key outside the schema fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="default_tolerances"):
        _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances={"unknown": 1}))


def test_absent_tolerances_fill_the_engine_defaults(tmp_path: Path) -> None:
    """An absent default_tolerances field loads with the engine defaults filled."""
    cfg = _load_project(tmp_path)
    assert cfg.default_tolerances == {"layout_px": 8, "delta_e": 3.0}
    assert CFG.DEFAULT_TOLERANCES == {"layout_px": 8, "delta_e": 3.0}


# M3c — what the file itself states, so the judge can tell it from a filled default.


def test_absent_tolerances_are_reported_as_not_stated(tmp_path: Path) -> None:
    """A config without default_tolerances states none, whatever the engine fills in."""
    assert _load_project(tmp_path).stated_tolerances == {}


@pytest.mark.parametrize(
    "stated",
    [{}, {"layout_px": 10}, {"delta_e": None}, {"layout_px": {"x": 2, "y": 4}, "delta_e": 5}],
)
def test_stated_tolerances_hold_exactly_the_keys_the_file_states(tmp_path: Path, stated: dict) -> None:
    """Only the sub-keys the file writes are reported, with their values.

    Args:
        stated: The tolerance keys the config states.
    """
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, default_tolerances=stated))
    assert cfg.stated_tolerances == stated


# M3c — the compared site's own hosts.


def test_absent_site_hosts_load_as_none(tmp_path: Path) -> None:
    """A config without site_hosts loads with an empty list of hosts."""
    assert _load_project(tmp_path).site_hosts == ()


def test_site_hosts_load_in_order(tmp_path: Path) -> None:
    """A list of lower-case hosts, a port included, loads as written."""
    hosts = ["app.example.com", "www.app.example.com", "localhost:3000"]
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, site_hosts=hosts))
    assert cfg.site_hosts == tuple(hosts)


@pytest.mark.parametrize(
    "hosts",
    [
        pytest.param("app.example.com", id="not a list"),
        pytest.param(None, id="null"),
        pytest.param([3], id="an entry that is not text"),
        pytest.param([""], id="an empty entry"),
        pytest.param(["App.Example.com"], id="capitals never match a read link"),
        pytest.param(["https://app.example.com"], id="a scheme"),
        pytest.param(["app.example.com/"], id="a path"),
        pytest.param(["a" * 101], id="past 100 characters"),
    ],
)
def test_a_bad_site_hosts_value_fails_naming_the_field(tmp_path: Path, hosts: object) -> None:
    """Anything that is not a list of plain hosts fails the load.

    Args:
        hosts: The ``site_hosts`` value.
    """
    with pytest.raises(CFG.ConfigError, match="site_hosts must be a list"):
        _load_project(tmp_path, dict(BASE_CONFIG, site_hosts=hosts))


# DC-13 (M3b) — the app address and the project viewport (F1's field-set
# rules applied to the measuring stage's inputs).


def test_missing_app_origin_fails_naming_the_field(tmp_path: Path) -> None:
    """The app address is required: measuring cannot run without knowing where the app answers."""
    config = dict(BASE_CONFIG)
    del config["app_origin"]
    with pytest.raises(CFG.ConfigError, match="missing required config field"):
        _load_project(tmp_path, config)


@pytest.mark.parametrize(
    "bad",
    [
        "not a url",
        "ftp://127.0.0.1:8080",
        "http://",
        "http://127.0.0.1:8080/app",
        "http://127.0.0.1:8080/app?x=1",
        "http://127.0.0.1:8080#frag",
        "http://user@127.0.0.1:8080",
        "http://127.0.0.1:0",
        "http://127.0.0.1:70000",
        "http://127.0.0.1:console",
    ],
)
def test_a_bad_app_origin_fails_naming_the_field(tmp_path: Path, bad: str) -> None:
    """A value that is not a bare absolute http(s) origin fails naming ``app_origin``."""
    with pytest.raises(CFG.ConfigError, match="app_origin must be an absolute http\\(s\\) origin"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_origin=bad))


def test_app_origin_keeps_the_address_and_resolves_its_port(tmp_path: Path) -> None:
    """The origin is kept as written and resolved to the host and port the readiness check connects to."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, app_origin="http://127.0.0.1:8765"))
    assert cfg.app_origin == "http://127.0.0.1:8765"
    assert cfg.app_address == ("127.0.0.1", 8765)


def test_app_origin_without_a_port_takes_the_scheme_s_default(tmp_path: Path) -> None:
    """An origin with no explicit port answers on the scheme's default port."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, app_origin="https://app.example.com"))
    assert cfg.app_address == ("app.example.com", 443)


def test_absent_viewport_fills_the_engine_default(tmp_path: Path) -> None:
    """A config with no viewport measures at the engine's default size."""
    cfg = _load_project(tmp_path)
    assert cfg.viewport == CFG.DEFAULT_VIEWPORT == (1280, 720)


def test_viewport_loads_typed(tmp_path: Path) -> None:
    """A stated viewport is kept as its width and height."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, viewport={"width": 390, "height": 844}))
    assert cfg.viewport == (390, 844)


@pytest.mark.parametrize(
    ("bad", "fragment"),
    [
        ("wide", "exactly width and height"),
        (["wide"], "exactly width and height"),
        ({"width": 100}, "exactly width and height"),
        ({"width": 100, "height": 100, "depth": 2}, "exactly width and height"),
        ({"width": 1.5, "height": 100}, "positive integer"),
        ({"width": 100, "height": True}, "positive integer"),
        ({"width": 100, "height": 0}, "positive integer"),
        ({"width": -1, "height": 100}, "positive integer"),
    ],
)
def test_a_bad_viewport_fails_naming_the_field(tmp_path: Path, bad: object, fragment: str) -> None:
    """A viewport that is not {width, height} positive integers fails naming ``viewport``."""
    with pytest.raises(CFG.ConfigError, match=fragment):
        _load_project(tmp_path, dict(BASE_CONFIG, viewport=bad))


# F6 — the schema version gate.


def test_version_string_fails(tmp_path: Path) -> None:
    """A string schema_version fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="schema_version"):
        _load_project(tmp_path, dict(BASE_CONFIG, schema_version="1"))


def test_unknown_version_fails_naming_both_versions(tmp_path: Path) -> None:
    """A newer schema version fails naming the config's and the engine's version."""
    with pytest.raises(CFG.ConfigError) as excinfo:
        _load_project(tmp_path, dict(BASE_CONFIG, schema_version=2))
    message = str(excinfo.value)
    assert "schema_version 2" in message
    assert "schema version 1" in message


def test_missing_schema_version_fails(tmp_path: Path) -> None:
    """A config without schema_version fails naming the field."""
    config = dict(BASE_CONFIG)
    del config["schema_version"]
    with pytest.raises(CFG.ConfigError, match="schema_version"):
        _load_project(tmp_path, config)


# F8 — the version stamp (unit half: the constant itself; the contract half is L2).


def test_engine_version_is_semver() -> None:
    """The engine version stamp is a MAJOR.MINOR.PATCH string."""
    import re

    assert re.fullmatch(r"\d+\.\d+\.\d+", VER.ENGINE_VERSION), VER.ENGINE_VERSION


def test_a_config_that_is_not_utf_8_fails_as_a_config_error(tmp_path: Path) -> None:
    """A file saved in another encoding is reported, not a crash.

    Args:
        tmp_path: The project folder.
    """
    path = tmp_path / CFG.CONFIG_FILENAME
    path.write_bytes(b'{"app_start_command": "caf\xe9"}')
    with pytest.raises(CFG.ConfigError, match="cannot read config file"):
        CFG.load_config(path)


# F9 — app_start_seconds: optional positive integer for configurable app readiness window.


def test_app_start_seconds_absent_loads_as_none(tmp_path: Path) -> None:
    """A config without app_start_seconds loads with the field set to None."""
    cfg = _load_project(tmp_path)
    assert cfg.app_start_seconds is None


def test_app_start_seconds_positive_loads(tmp_path: Path) -> None:
    """A config with app_start_seconds set to 120 loads and the value is preserved."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=120))
    assert cfg.app_start_seconds == 120


def test_app_start_seconds_minimum_value_loads(tmp_path: Path) -> None:
    """A config with app_start_seconds set to 1 (the minimum) loads successfully."""
    cfg = _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=1))
    assert cfg.app_start_seconds == 1


def test_app_start_seconds_zero_fails(tmp_path: Path) -> None:
    """A config with app_start_seconds set to 0 fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="app_start_seconds"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=0))


def test_app_start_seconds_negative_fails(tmp_path: Path) -> None:
    """A config with app_start_seconds set to a negative value fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="app_start_seconds"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=-1))


def test_app_start_seconds_string_fails(tmp_path: Path) -> None:
    """A string where app_start_seconds belongs fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="app_start_seconds"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds="120"))


def test_app_start_seconds_float_fails(tmp_path: Path) -> None:
    """A float where app_start_seconds belongs fails naming the field."""
    with pytest.raises(CFG.ConfigError, match="app_start_seconds"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=1.5))


def test_app_start_seconds_bool_fails(tmp_path: Path) -> None:
    """A boolean where app_start_seconds belongs fails — bool is not an int here."""
    with pytest.raises(CFG.ConfigError, match="app_start_seconds"):
        _load_project(tmp_path, dict(BASE_CONFIG, app_start_seconds=True))
