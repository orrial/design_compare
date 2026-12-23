"""Welcome-PR file rendering for the design-compare receiver.

The welcome pull request carries six files: the caller workflow, rendered
from the committed template by substituting the deployment's engine pin; the
config skeleton, whose committed bytes travel unchanged; three design-export
scaffold files (map, routes, personas) whose committed bytes also travel
unchanged; and the setup GitHub Actions workflow that auto-populates the map
from canvas HTML files.  This module is the only place any of those files'
content is produced.
"""

from __future__ import annotations

import json
from pathlib import Path

#: The committed caller template, read at call time so a redeployed
#: service picks up the repo's current template.
_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "design-compare.caller.yml"

#: The committed config skeleton, read at call time for the same reason.
_SKELETON_PATH = Path(__file__).resolve().parents[1] / "templates" / "design-compare.json"

#: The design-export scaffold templates, read at call time.
_SCAFFOLD_DIR = Path(__file__).resolve().parents[1] / "templates" / "design-export"
_MAP_PATH = _SCAFFOLD_DIR / "map.json"
_ROUTES_PATH = _SCAFFOLD_DIR / "routes.json"
_PERSONAS_PATH = _SCAFFOLD_DIR / "personas.json"

#: The setup GitHub Actions workflow template, read at call time.
_SETUP_WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "templates" / "design-compare.setup.yml"

#: The two placeholders the template carries (pinned by the m6b suite,
#: which also proves each occurs exactly once).
_REPOSITORY_PLACEHOLDER = "__ENGINE_REPOSITORY__"
_SHA_PLACEHOLDER = "__ENGINE_SHA__"


def render_caller(engine_repository: str, engine_sha: str) -> str:
    """Render the caller workflow template with the deployment's engine pin.

    Args:
        engine_repository: The engine repository as ``owner/repo``.
        engine_sha: The engine commit SHA the welcome PR pins (40 hex).

    Returns:
        The caller file's full text, pinning
        ``owner/repo/.github/workflows/design-compare.yml@<sha>``.
    """
    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    # Plain substitution, SHA first: the SHA (40 hex) can never contain
    # the repository placeholder, so the order cannot corrupt a
    # pathological repository value. The m6b suite pins that each
    # placeholder occurs exactly once in the template, so none is missed.
    return template.replace(_SHA_PLACEHOLDER, engine_sha).replace(
        _REPOSITORY_PLACEHOLDER, engine_repository
    )


def skeleton_bytes() -> bytes:
    """Read the config skeleton's committed bytes.

    Returns:
        The exact bytes of ``app/templates/design-compare.json``; the
        welcome PR writes them unchanged so installers get the
        documented, commented skeleton.
    """
    return _SKELETON_PATH.read_bytes()


def scaffold_map_bytes() -> bytes:
    """Read the design-export map scaffold's committed bytes.

    Returns:
        The exact bytes of ``app/templates/design-export/map.json``; the
        welcome PR writes them unchanged so installers get the documented
        schema-2 skeleton.
    """
    return _MAP_PATH.read_bytes()


def scaffold_routes_bytes() -> bytes:
    """Read the design-export routes scaffold's committed bytes.

    Returns:
        The exact bytes of ``app/templates/design-export/routes.json``.
    """
    return _ROUTES_PATH.read_bytes()


def scaffold_personas_bytes() -> bytes:
    """Read the design-export personas scaffold's committed bytes.

    Returns:
        The exact bytes of ``app/templates/design-export/personas.json``.
    """
    return _PERSONAS_PATH.read_bytes()


def setup_workflow_bytes() -> bytes:
    """Read the setup GitHub Actions workflow's committed bytes.

    Returns:
        The exact bytes of ``app/templates/design-compare.setup.yml``; the
        welcome PR writes them unchanged so the target repo gets the
        auto-map-population workflow on the welcome branch.
    """
    return _SETUP_WORKFLOW_PATH.read_bytes()


def populated_map_bytes(titles: list[str]) -> bytes:
    """Build a schema-2 map with one stub entry per canvas title.

    Loads the committed scaffold template to inherit ``defaults``,
    ``never_compared``, and the guiding comment, then replaces the
    ``screens`` array with one stub entry per title.

    Args:
        titles: Screen titles extracted from the canvas export.  An empty
            list produces a valid schema-2 map with an empty ``screens``
            array.

    Returns:
        UTF-8 bytes of a JSON object ready to write as ``map.json``.
    """
    base = json.loads(_MAP_PATH.read_bytes())
    base["screens"] = [
        {"title": t, "marked": False, "route": "REPLACE-ME"} for t in titles
    ]
    return json.dumps(base, indent=2).encode("utf-8")


def populated_personas_bytes(demos: list[str]) -> bytes:
    """Build ``personas.json`` from canvas-extracted demo strings.

    Args:
        demos: Demo/persona identifiers extracted from the canvas export.
            Falls back to ``["active"]`` when empty.

    Returns:
        UTF-8 bytes of a JSON array ready to write as ``personas.json``.
    """
    # Canvas may carry no demo data; the engine requires at least one entry.
    result = demos if demos else ["active"]
    return json.dumps(result).encode("utf-8")


def populated_routes_bytes(screens: list[str]) -> bytes:
    """Build ``routes.json`` from canvas-extracted screen slugs.

    Each slug is prefixed with ``/`` to form a valid route path.

    Args:
        screens: Screen slug strings extracted from the canvas export.
            An empty list produces an empty JSON array.

    Returns:
        UTF-8 bytes of a JSON array ready to write as ``routes.json``.
    """
    return json.dumps(["/" + s for s in screens]).encode("utf-8")
