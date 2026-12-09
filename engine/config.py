"""The engine's project config: schema, loader, and validator (DC-20, M6a).

One JSON file — ``design-compare.json`` at the project repo root — is
the engine's whole per-project surface (R-F1). This module is the
schema (version 1), the loader, and the validator; it is stdlib-only
like every engine module. Loading is strict in the ingest style:
unknown keys, wrong types, path violations, and the config file's own
failure modes (absent, unreadable, non-JSON — BOM tolerated) all fail
with :class:`ConfigError` naming field and cause. The config's
failures are pipeline failures, never findings.

Path discipline (R-G3, R-I1): every path is project-repo-relative,
forward-slash, and must exist at load time — file fields are files,
folder fields are directories. Absolute paths, drive letters,
backslashes, ``~``, ``..`` segments, and empty strings are rejected:
absolute paths leak usernames into committed files, and anything else
breaks the pinned-workflow execution model.

The export folder holds one subfolder per canvas, each with exactly
one ``*.html`` bundle; canvases are exposed sorted lexicographically
by folder name — a pure function of names, never of filesystem order
(DC-22's byte-identical output depends on it).

Two things serve the measuring stage (M3b, DC-13). ``app_origin``
(required) is the bare absolute address the project's app answers on —
the readiness check connects to its resolved (host, port). ``viewport``
(optional) is the project's default screen size; a screen's own map
``viewport`` overrides it per screen, and the engine's
:data:`DEFAULT_VIEWPORT` fills an absent one. ``app_start_seconds``
(optional integer ≥ 1) overrides the engine's default 60 s readiness
window; use it for apps whose first start triggers a cold build. Two
things serve the judge. ``site_hosts`` (optional) lists the host
names that belong to the compared site, lower case, a port included
(``["app.example.com", "localhost:3000"]``): a design link to one of
them names the app route of the same path. ``default_tolerances`` stays
optional, and the loader also records which of its keys the file itself
states, because the judge's fallback is the map's ``defaults`` and a
stated value must agree with it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CONFIG_FILENAME = "design-compare.json"
CONFIG_SCHEMA_VERSION = 1
SUPPORTED_BROWSERS = ("chromium",)
DEFAULT_TOLERANCES: dict[str, Any] = {"layout_px": 8, "delta_e": 3.0}
#: The screen size a project is measured at when neither the config nor
#: the map's screen states one (M3b, DC-13).
DEFAULT_VIEWPORT = (1280, 720)

#: Fields every config must carry (``default_tolerances``, ``site_hosts`` and
#: ``viewport`` stay optional).
_REQUIRED_FIELDS = (
    "schema_version",
    "design_export_path",
    "map_path",
    "route_manifest_path",
    "persona_list_path",
    "app_start_command",
    "app_origin",
    "login_storage_state_paths",
    "font_source",
    "browser_projects",
)
_ALL_FIELDS = frozenset(_REQUIRED_FIELDS) | {"app_start_seconds", "default_tolerances", "site_hosts", "viewport"}

_FILE_PATH_FIELDS = ("map_path", "route_manifest_path", "persona_list_path")
_DIR_PATH_FIELDS = ("design_export_path", "font_source")

_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
# A host as a read design link carries it; a contract test pins it to the judge's host pattern.
_SITE_HOST = re.compile(r"[a-z0-9.:-]{1,100}\Z")


class ConfigError(Exception):
    """A config file violated the schema; the message names field and cause."""


@dataclass(frozen=True)
class Canvas:
    """One canvas: an export subfolder holding exactly one bundle file.

    Attributes:
        name: The canvas folder's name (its stable identifier).
        folder: The resolved canvas folder.
        bundle: The resolved path of the single ``*.html`` bundle.
        refresh_manifest_path: The recorded refresh manifest, project-repo-relative.
        refresh_manifest_file: The recorded refresh manifest, resolved. The
            file follows the engine's convention (``refresh-manifests/<canvas
            name>.json``, M4a) and is optional: a project has none until its
            first accepted refresh. The judge reads it; nothing here checks
            that it exists.
    """

    name: str
    folder: Path
    bundle: Path
    refresh_manifest_path: str
    refresh_manifest_file: Path


@dataclass(frozen=True)
class Config:
    """A validated project config: raw strings kept, paths resolved.

    Attributes:
        schema_version: The config schema version (always
            ``CONFIG_SCHEMA_VERSION`` here — anything else fails).
        design_export_path: The export folder, repo-relative.
        map_path: The map file, repo-relative.
        route_manifest_path: The route manifest file, repo-relative.
        persona_list_path: The persona list file, repo-relative.
        app_start_command: The project app's start command.
        app_origin: The bare absolute address the app answers on, as
            written (scheme, host, optional port).
        app_address: The ``(host, port)`` pair the readiness check
            connects to; the scheme's default port when none is stated.
        viewport: The project's default screen size ``(width, height)``;
            :data:`DEFAULT_VIEWPORT` when the config states none.
        login_storage_state_paths: Actor name to storage-state file,
            repo-relative; possibly empty (a public-only project).
        font_source: The font source folder, repo-relative.
        browser_projects: The browser projects to run, in config order.
        default_tolerances: The project-wide default tolerances, with
            engine defaults filled for absent sub-keys.
        project_root: The directory the config file lives in; all
            resolved paths hang off it.
        design_export: Resolved export folder.
        map_file: Resolved map file.
        route_manifest_file: Resolved route manifest file.
        persona_list_file: Resolved persona list file.
        font_source_dir: Resolved font source folder.
        canvases: The export's canvases, lexicographic by name.
        app_start_seconds: Seconds the app has to answer at its address;
            ``None`` when the config omits the field (the engine default
            applies).
        site_hosts: The hosts of the compared site, in config order; empty
            when the file lists none.
        stated_tolerances: The ``default_tolerances`` keys the file itself
            states, with their values; empty when it states none.
    """

    schema_version: int
    design_export_path: str
    map_path: str
    route_manifest_path: str
    persona_list_path: str
    app_start_command: str
    app_origin: str
    app_address: tuple[str, int]
    viewport: tuple[int, int]
    login_storage_state_paths: dict[str, str]
    font_source: str
    browser_projects: tuple[str, ...]
    default_tolerances: dict[str, Any]
    project_root: Path
    design_export: Path
    map_file: Path
    route_manifest_file: Path
    persona_list_file: Path
    font_source_dir: Path
    canvases: tuple[Canvas, ...]
    app_start_seconds: int | None
    site_hosts: tuple[str, ...]
    stated_tolerances: dict[str, Any]


def load_config(path: Path) -> Config:
    """Load and validate a project config file.

    Args:
        path: The config file's path (typically the project root joined
            with :data:`CONFIG_FILENAME`); its parent is the project
            root every relative path resolves against.

    Returns:
        The validated :class:`Config`.

    Raises:
        ConfigError: On any schema, type, path, or file-level violation;
            the message names the field and the cause.
    """
    path = Path(path)
    project_root = path.parent
    data = _read_json(path)
    _check_field_set(data)
    _check_version(data["schema_version"])

    # The per-field gates: shape first (every message names the field),
    # then existence against the project root. The resolved paths feed
    # the Config directly, so the existence check and the field value
    # cannot drift apart.
    resolved: dict[str, Path] = {}
    for field_name in _FILE_PATH_FIELDS:
        rel = _validate_rel_path(field_name, data[field_name])
        resolved[field_name] = _resolve_existing(project_root, field_name, rel, must_be="file")
    for field_name in _DIR_PATH_FIELDS:
        rel = _validate_rel_path(field_name, data[field_name])
        resolved[field_name] = _resolve_existing(project_root, field_name, rel, must_be="dir")

    command = data["app_start_command"]
    if not isinstance(command, str) or not command:
        raise ConfigError("app_start_command must be a non-empty string")

    app_origin = data["app_origin"]
    app_address = _validate_app_origin(app_origin)
    login_states = _validate_storage_states(project_root, data["login_storage_state_paths"])
    browsers = _validate_browsers(data["browser_projects"])
    tolerances = (
        _validate_tolerances(data["default_tolerances"])
        if "default_tolerances" in data
        else dict(DEFAULT_TOLERANCES)
    )
    viewport = _validate_viewport(data["viewport"]) if "viewport" in data else DEFAULT_VIEWPORT
    app_start_seconds = _validate_app_start_seconds(data["app_start_seconds"]) if "app_start_seconds" in data else None
    # Validated above, so the stated object is a mapping with known keys.
    stated = dict(data.get("default_tolerances", {}))
    site_hosts = _validate_site_hosts(data["site_hosts"]) if "site_hosts" in data else ()

    # The export folder is the pipeline's primary input: enumerate its
    # canvases here so an empty or ambiguous folder fails at load time,
    # before any stage runs.
    canvases = _enumerate_canvases(resolved["design_export_path"], project_root)

    return Config(
        schema_version=data["schema_version"],
        design_export_path=data["design_export_path"],
        map_path=data["map_path"],
        route_manifest_path=data["route_manifest_path"],
        persona_list_path=data["persona_list_path"],
        app_start_command=command,
        app_origin=app_origin,
        app_address=app_address,
        viewport=viewport,
        login_storage_state_paths=login_states,
        font_source=data["font_source"],
        browser_projects=browsers,
        default_tolerances=tolerances,
        project_root=project_root,
        design_export=resolved["design_export_path"],
        map_file=resolved["map_path"],
        route_manifest_file=resolved["route_manifest_path"],
        persona_list_file=resolved["persona_list_path"],
        font_source_dir=resolved["font_source"],
        canvases=canvases,
        app_start_seconds=app_start_seconds,
        site_hosts=site_hosts,
        stated_tolerances=stated,
    )


def _reject_constant(token: str) -> float:
    """Reject a NaN/Infinity token — such numbers are not valid config JSON.

    ``json.loads`` accepts them by default; the judge comparing a
    measurement against a NaN tolerance would silently drop every
    finding, exactly the failure shape this module forbids.

    Args:
        token: The offending literal from the JSON text.

    Returns:
        Never — always raises.

    Raises:
        ValueError: Always, naming the token.
    """
    raise ValueError(f"non-finite number {token} is not valid config JSON")


def _read_json(path: Path) -> dict[str, Any]:
    """Read and parse the config file, wrapping every failure in ConfigError.

    Args:
        path: The config file's path.

    Returns:
        The parsed JSON object.

    Raises:
        ConfigError: When the file is absent, unreadable, not valid
            JSON (NaN/Infinity included), or not a JSON object; the BOM
            is tolerated.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"cannot read config file {path}: {error}") from error
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except ValueError as error:
        raise ConfigError(f"config file {path} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise ConfigError(f"config file {path} must contain a JSON object")
    return data


def _check_field_set(data: dict[str, Any]) -> None:
    """Check the config carries exactly the schema's fields, no more, no less.

    Args:
        data: The parsed config object.

    Raises:
        ConfigError: Naming every unknown or missing field.
    """
    unknown = sorted(set(data) - _ALL_FIELDS)
    if unknown:
        raise ConfigError(
            f"unknown config field(s): {', '.join(unknown)}"
            f" (expected: {', '.join(sorted(_ALL_FIELDS))})"
        )
    missing = sorted(name for name in _REQUIRED_FIELDS if name not in data)
    if missing:
        raise ConfigError(f"missing required config field(s): {', '.join(missing)}")


def _check_version(value: Any) -> None:
    """Check the config's schema version is the one this engine reads.

    A newer config meeting an older engine is the on-request upgrade
    path (R-F2): the failure names both versions instead of silently
    misreading the file.

    Args:
        value: The raw ``schema_version`` value.

    Raises:
        ConfigError: When the value is not the supported integer.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError("schema_version must be the integer 1")
    if value != CONFIG_SCHEMA_VERSION:
        raise ConfigError(
            f"config schema_version {value} is not supported by this engine"
            f" (it supports schema version {CONFIG_SCHEMA_VERSION}); engine"
            " updates are on-request only — bump the workflow's engine pin (R-F2)"
        )


def _validate_rel_path(field_name: str, value: Any) -> str:
    """Validate one path field's shape against the path discipline.

    Args:
        field_name: The config field the value came from.
        value: The raw value.

    Returns:
        The validated path string.

    Raises:
        ConfigError: Naming the field and the offending value.
    """
    if not isinstance(value, str):
        raise ConfigError(f"{field_name} must be a relative path string, got {value!r}")
    if value == "":
        raise ConfigError(f"{field_name} is empty; every path must name a file or folder")
    if "\\" in value:
        raise ConfigError(f"{field_name} must use forward slashes, got {value!r}")
    if value.startswith(("/", "~")) or _DRIVE_LETTER.match(value):
        raise ConfigError(f"{field_name} must be a project-relative path, got {value!r}")
    segments = value.split("/")
    if ".." in segments:
        raise ConfigError(f"{field_name} must not contain a '..' segment, got {value!r}")
    if "." in segments:
        raise ConfigError(f"{field_name} must not contain a '.' segment, got {value!r}")
    return value


def _resolve_existing(root: Path, field_name: str, rel: str, *, must_be: str) -> Path:
    """Resolve one validated path against the root and check its existence.

    Args:
        root: The project root.
        field_name: The config field the path came from.
        rel: The validated relative path.
        must_be: ``"file"`` or ``"dir"`` — the type the path must have.

    Returns:
        The resolved path.

    Raises:
        ConfigError: Naming the field and the path when the entry is
            missing or has the wrong type.
    """
    resolved = root / rel
    if must_be == "file":
        if not resolved.is_file():
            raise ConfigError(f"{field_name}: {rel!r} is not an existing file under the project root")
    elif not resolved.is_dir():
        raise ConfigError(f"{field_name}: {rel!r} is not an existing directory under the project root")
    return resolved


def _validate_storage_states(root: Path, value: Any) -> dict[str, str]:
    """Validate the actor-to-storage-state map and each state file.

    An empty map is legal: a public-only project (R-C1's ``public``
    origins) has no login states.

    Args:
        root: The project root.
        value: The raw ``login_storage_state_paths`` value.

    Returns:
        The validated actor-to-relative-path map.

    Raises:
        ConfigError: Naming the field, the actor, and the value.
    """
    if not isinstance(value, dict):
        raise ConfigError("login_storage_state_paths must be an object mapping actor names to storage-state files")
    resolved: dict[str, str] = {}
    for actor, rel in value.items():
        if not isinstance(actor, str) or not actor:
            raise ConfigError("login_storage_state_paths keys must be non-empty actor names")
        rel = _validate_rel_path("login_storage_state_paths", rel)
        if not (root / rel).is_file():
            raise ConfigError(
                f"login_storage_state_paths[{actor!r}]: {rel!r} is not an existing"
                " file under the project root"
            )
        resolved[actor] = rel
    return resolved


def _validate_browsers(value: Any) -> tuple[str, ...]:
    """Validate the browser project list against the engine's supported set.

    Args:
        value: The raw ``browser_projects`` value.

    Returns:
        The validated projects, in config order.

    Raises:
        ConfigError: Naming the field, the shape problem, or the
            unsupported project.
    """
    if not isinstance(value, list) or not value:
        raise ConfigError("browser_projects must be a non-empty list of browser project names")
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            raise ConfigError("browser_projects entries must be strings")
        if item not in SUPPORTED_BROWSERS:
            supported = ", ".join(SUPPORTED_BROWSERS)
            raise ConfigError(f"browser_projects: {item!r} is not supported by this engine (supported: {supported})")
        if item in seen:
            raise ConfigError(f"browser_projects: {item!r} is listed more than once")
        seen.add(item)
    return tuple(value)


def _validate_app_origin(value: Any) -> tuple[str, int]:
    """Validate ``app_origin`` and resolve it to the address the readiness check connects to.

    Args:
        value: The raw field value.

    Returns:
        The ``(host, port)`` pair; the scheme's default port when none is
        stated.

    Raises:
        ConfigError: Naming the field unless the value is a bare absolute
            http(s) origin — scheme, host, optional port in range; no
            path, query, fragment or userinfo (the readiness check and
            the browser navigate this address, so anything else would
            silently measure the wrong page).
    """
    message = (
        "app_origin must be an absolute http(s) origin (scheme, host, "
        "optional port; no path, query, fragment or userinfo)"
    )
    if not isinstance(value, str):
        raise ConfigError(f"{message}, got {value!r}")
    parsed = urlsplit(value)
    default_port = {"http": 80, "https": 443}.get(parsed.scheme)
    if (
        default_port is None
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ConfigError(f"{message}, got {value!r}")
    try:
        port = parsed.port
    except ValueError:
        raise ConfigError(f"{message}, got {value!r}") from None
    if port is not None and not 0 < port <= 65535:
        raise ConfigError(f"{message}, got {value!r}")
    return parsed.hostname, default_port if port is None else port


def _validate_viewport(value: Any) -> tuple[int, int]:
    """Validate the optional project ``viewport``.

    Args:
        value: The raw field value.

    Returns:
        The ``(width, height)`` pair.

    Raises:
        ConfigError: Naming the field unless the value is an object with
            exactly ``width`` and ``height``, positive integers (the
            same shape and rule the map's screen-level ``viewport``
            carries, so both files read alike).
    """
    if not isinstance(value, dict) or set(value) != {"width", "height"}:
        raise ConfigError("viewport must be an object with exactly width and height")
    for key in ("width", "height"):
        item = value[key]
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise ConfigError(f"viewport {key} must be a positive integer")
    return value["width"], value["height"]


def _validate_app_start_seconds(value: Any) -> int:
    """Validate the optional ``app_start_seconds`` field.

    Args:
        value: The raw field value.

    Returns:
        The validated integer.

    Raises:
        ConfigError: Naming the field when the value is not a positive
            integer (bool is excluded: ``true`` is not 1 here).
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError("app_start_seconds must be a positive integer (≥ 1)")
    return value


def _check_layout_px(value: Any) -> Any:
    """Validate one ``layout_px`` tolerance value.

    Args:
        value: The raw value.

    Returns:
        The validated value (number, ``{x, y}`` object, or None).

    Raises:
        ConfigError: Naming the field on any other shape.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise ConfigError("default_tolerances: layout_px must be a number, {x, y} object, or null")
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, dict) and set(value) == {"x", "y"} and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in value.values()
    ):
        return {"x": value["x"], "y": value["y"]}
    raise ConfigError("default_tolerances: layout_px must be a number, {x, y} object, or null")


def _check_delta_e(value: Any) -> Any:
    """Validate one ``delta_e`` tolerance value.

    Args:
        value: The raw value.

    Returns:
        The validated value (number or None).

    Raises:
        ConfigError: Naming the field on any other shape.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("default_tolerances: delta_e must be a number or null")
    return value


def _validate_site_hosts(value: Any) -> tuple[str, ...]:
    """Validate the ``site_hosts`` field.

    Args:
        value: The raw ``site_hosts`` value.

    Returns:
        The hosts, in config order.

    Raises:
        ConfigError: When it is not a list of lower-case host names (letters,
            digits, ``.``, ``-`` and ``:``, at most 100 characters).
    """
    if not isinstance(value, list) or not all(isinstance(host, str) and _SITE_HOST.match(host) for host in value):
        raise ConfigError(
            "site_hosts must be a list of lower-case host names (letters, digits, '.', '-', ':'; at most 100)"
        )
    return tuple(value)


def _validate_tolerances(value: Any) -> dict[str, Any]:
    """Validate the default tolerances and fill absent sub-keys with defaults.

    Args:
        value: The raw ``default_tolerances`` value.

    Returns:
        The validated map with engine defaults filled in.

    Raises:
        ConfigError: Naming the field on any shape violation.
    """
    if not isinstance(value, dict):
        raise ConfigError("default_tolerances must be an object (layout_px, delta_e)")
    unknown = sorted(set(value) - {"layout_px", "delta_e"})
    if unknown:
        raise ConfigError(f"default_tolerances: unknown key(s) {', '.join(unknown)}")
    result = dict(DEFAULT_TOLERANCES)
    if "layout_px" in value:
        result["layout_px"] = _check_layout_px(value["layout_px"])
    if "delta_e" in value:
        result["delta_e"] = _check_delta_e(value["delta_e"])
    return result


def _enumerate_canvases(export_dir: Path, project_root: Path) -> tuple[Canvas, ...]:
    """Enumerate the export folder's canvases, lexicographic by folder name.

    The sort keys on the plain name (not the Path — path comparison
    case-folds on Windows but not on POSIX, which would make the order
    platform-dependent and break DC-22's byte-identical-output
    premise). The bundle suffix match is explicit and case-sensitive on
    every platform (``Path.glob`` is platform-dependent). Each canvas
    also gets its recorded refresh manifest's path by convention
    (M4a): ``refresh-manifests/<canvas name>.json``, at the project
    root so a refreshed export folder cannot take the record with it.

    Args:
        export_dir: The resolved export folder.
        project_root: The directory the config file lives in; the
            ``refresh-manifests`` folder hangs off it.

    Returns:
        One :class:`Canvas` per subfolder, sorted by name.

    Raises:
        ConfigError: When the folder holds no canvas subfolders, or a
            canvas folder holds zero or several bundles.
    """
    canvas_dirs = sorted(
        (entry for entry in export_dir.iterdir() if entry.is_dir()),
        key=lambda entry: entry.name,
    )
    if not canvas_dirs:
        raise ConfigError(f"design_export_path: {export_dir.name!r} contains no canvas subfolders")
    canvases: list[Canvas] = []
    for folder in canvas_dirs:
        bundles = sorted(
            entry for entry in folder.iterdir() if entry.is_file() and entry.suffix == ".html"
        )
        if not bundles:
            raise ConfigError(f"design_export_path: canvas folder {folder.name!r} holds no *.html bundle")
        if len(bundles) > 1:
            raise ConfigError(
                f"design_export_path: canvas folder {folder.name!r} holds"
                f" {len(bundles)} *.html bundles; exactly one per canvas"
            )
        record = f"refresh-manifests/{folder.name}.json"
        canvases.append(
            Canvas(
                name=folder.name,
                folder=folder,
                bundle=bundles[0],
                refresh_manifest_path=record,
                refresh_manifest_file=project_root / "refresh-manifests" / f"{folder.name}.json",
            )
        )
    return tuple(canvases)
