"""Live integration test: welcome pre-population pipeline against the real uml_tool repo.

Calls the real GitHub API using a token from the ``DC_UML_TOOL_TOKEN``
environment variable.  Fails with a clear message when the variable is not
set so a missing CI secret does not silently produce a green build.

The test proves that :meth:`github.Session.list_tree` finds canvas files at
``design-export/`` in ``orrial/uml_tool``, that
:func:`map_updater.extract_states_data` can parse their content, and that the
resulting :func:`rendering.populated_personas_bytes` and
:func:`rendering.populated_routes_bytes` differ from their scaffold fallbacks.
This catches two failure modes the hermetic subsystem suite cannot:

- The canvas being at an unexpected path (e.g. ``design_export/`` with an
  underscore), so the path filter matches nothing.
- A canvas format change that makes ``extract_states_data`` return empty lists.

Requires ``DC_UML_TOOL_TOKEN`` — a GitHub personal access token with
``contents:read`` permission on ``orrial/uml_tool``.  To configure once::

    gh secret set DC_UML_TOOL_TOKEN --body <token>  # in the design-compare repo

Traces to DC-48 in
``.requirements/20261223T000000Z_dc48_welcome_prepop_live_test/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"
_SCRIPTS = _ROOT / "app" / "scripts"

# The receiver and scripts modules import each other by bare name.
sys.path.insert(0, str(_RECEIVER))
sys.path.insert(0, str(_SCRIPTS))

_TARGET_REPO = "orrial/uml_tool"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by absolute path.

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


_GITHUB = _load("github_live_int", _RECEIVER / "github.py")
_MAP_UPDATER = _load("map_updater_live_int", _SCRIPTS / "map_updater.py")
_RENDERING = _load("rendering_live_int", _RECEIVER / "rendering.py")


def _token() -> str:
    """Return the GitHub token for the live test, or fail clearly.

    Returns:
        The token string.

    Raises:
        RuntimeError: When ``DC_UML_TOOL_TOKEN`` is not set, with instructions
            for configuring the secret.
    """
    token = os.environ.get("DC_UML_TOOL_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "DC_UML_TOOL_TOKEN is not set.\n"
            "Add a GitHub PAT with contents:read on orrial/uml_tool as a "
            "repository secret:\n"
            "  gh secret set DC_UML_TOOL_TOKEN --body <token>"
        )
    return token


def test_canvas_pipeline_produces_populated_scaffold() -> None:
    """The pipeline list_tree → read_file → extract_states_data produces populated output.

    Verifies three claims against the real ``orrial/uml_tool`` repository:

    1. At least one ``*.dc.html`` file exists under ``design-export/`` on the
       default branch — the path filter the welcome flow uses.
    2. ``extract_states_data`` returns non-empty titles, demos, and screens for
       every canvas found.
    3. The populated scaffold bytes differ from the empty-scaffold fallback,
       confirming the data flows through to the rendered files.
    """
    session = _GITHUB.Session("https://api.github.com", _token(), "0")

    # Resolve the default branch HEAD the welcome flow would use.
    repo = session.get_repository(_TARGET_REPO)
    head = session.get_branch_sha(_TARGET_REPO, repo["default_branch"])
    assert head, f"Could not resolve HEAD of {_TARGET_REPO}"

    # Find canvas files — same filter the welcome flow applies.
    paths = session.list_tree(_TARGET_REPO, head)
    canvas_paths = [
        p for p in paths
        if p.endswith(".dc.html") and p.startswith("design-export/")
    ]
    assert canvas_paths, (
        f"No .dc.html files found under design-export/ in {_TARGET_REPO} "
        f"(tree has {len(paths)} paths). "
        f"All .dc.html paths: {[p for p in paths if '.dc.html' in p]}"
    )

    # Parse every canvas and collect the results.
    all_titles: list[str] = []
    all_demos: list[str] = []
    all_screens: list[str] = []
    for canvas_path in canvas_paths:
        content = session.read_file(_TARGET_REPO, canvas_path, head)
        titles, demos, screens = _MAP_UPDATER.extract_states_data(content)
        assert titles, f"{canvas_path}: extract_states_data returned no titles"
        assert demos, f"{canvas_path}: extract_states_data returned no demos"
        assert screens, f"{canvas_path}: extract_states_data returned no screens"
        all_titles.extend(titles)
        all_demos.extend(demos)
        all_screens.extend(screens)

    # Dedup (mirrors the welcome flow logic).
    all_demos = list(dict.fromkeys(all_demos))
    all_screens = list(dict.fromkeys(all_screens))
    screens_clean = [s.lstrip("/") for s in all_screens]

    # Confirm the populated bytes differ from the scaffold fallback.
    personas = _RENDERING.populated_personas_bytes(all_demos)
    assert personas != _RENDERING.scaffold_personas_bytes(), (
        "populated_personas_bytes returned the scaffold fallback — "
        "demos list is empty or rendering is broken"
    )

    routes = _RENDERING.populated_routes_bytes(screens_clean)
    assert routes != _RENDERING.scaffold_routes_bytes(), (
        "populated_routes_bytes returned the scaffold fallback — "
        "screens list is empty or rendering is broken"
    )
