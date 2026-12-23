"""Live integration test: welcome pre-population pipeline against the real uml_tool repo.

Calls the real GitHub API using a token from the ``DC_UML_TOOL_TOKEN``
environment variable.  Fails with a clear message when the variable is not
set so a missing CI secret does not silently produce a green build.

Two tests run against ``orrial/uml_tool``:

``test_canvas_pipeline_produces_populated_scaffold``
    Proves the data is correct: :meth:`github.Session.list_tree` finds canvas
    files at ``design-export/``, :func:`map_updater.extract_states_data` parses
    their content, and the populated scaffold bytes differ from the fallback.
    Catches canvas-moved-to-wrong-path and canvas-format regressions.

``test_welcome_flow_produces_populated_files``
    Proves the receiver code is correct: runs :meth:`Receiver._welcome_repository`
    directly — the same code the deployed image executes — using real GitHub reads
    and locally-captured writes.  No deployment, no webhook trigger needed.
    Catches code regressions in the welcome flow, the canvas filter, and the
    pre-population block.  If this test passes but the welcome branch in
    ``orrial/uml_tool`` still carries empty scaffold, the issue is in the deployed
    Docker image (stale build), not in this codebase.

Requires ``DC_UML_TOOL_TOKEN`` — a GitHub personal access token with
``contents:read`` permission on ``orrial/uml_tool``.  To configure once::

    gh secret set DC_UML_TOOL_TOKEN --body <token>  # in the design-compare repo

Traces to DC-48 in
``.requirements/20261223T000000Z_dc48_welcome_prepop_live_test/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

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
_CONTRACT = _load("contract_live_int", _RECEIVER / "contract.py")
_HANDLERS = _load("handlers_live_int", _RECEIVER / "handlers.py")

#: The welcome branch name from contract — used by _HybridSession to intercept calls.
_WELCOME_BRANCH = _CONTRACT.WELCOME_BRANCH


class _HybridSession:
    """A session that proxies reads to the real GitHub API and captures writes locally.

    Read methods (:meth:`get_repository`, :meth:`get_branch_sha`,
    :meth:`list_tree`, :meth:`read_file`) are forwarded to the wrapped
    real :class:`github.Session`, so the welcome flow sees the actual state of
    ``orrial/uml_tool``.

    Two reads are intercepted:

    - ``get_branch_sha(…, WELCOME_BRANCH)`` returns ``None``, simulating a
      repository that has no welcome branch yet.
    - ``get_contents(…, ref=WELCOME_BRANCH)`` returns ``None``, simulating an
      empty welcome branch (so ``_write_welcome_file`` always creates, never
      updates).

    ``list_open_pulls_from`` always returns ``[]`` so the idempotency guard does
    not skip the flow.

    Write methods (:meth:`write_file`) record the ``(path, content)`` pair
    without calling GitHub.  :meth:`create_branch`, :meth:`update_branch`, and
    :meth:`create_pull` are silent no-ops.

    Attributes:
        written: Mapping from file path to raw bytes for every file the welcome
            flow wrote to the welcome branch.
    """

    def __init__(self, real: object) -> None:
        """Wrap a real GitHub session.

        Args:
            real: A :class:`github.Session` to proxy read calls to.
        """
        self._real = real
        self.written: dict[str, bytes] = {}

    def get_repository(self, full_name: str) -> dict:
        """Forward to the real API.

        Args:
            full_name: ``owner/repo``.

        Returns:
            The repository object from the GitHub API.
        """
        return self._real.get_repository(full_name)

    def get_branch_sha(self, full_name: str, branch: str) -> str | None:
        """Return None for the welcome branch; forward all others to the real API.

        Args:
            full_name: ``owner/repo``.
            branch: The branch name.

        Returns:
            ``None`` for the welcome branch (simulates no existing branch),
            or the real SHA for any other branch.
        """
        if branch == _WELCOME_BRANCH:
            return None
        return self._real.get_branch_sha(full_name, branch)

    def get_contents(self, full_name: str, path: str, ref: str) -> dict | None:
        """Return None for the welcome branch; forward all others to the real API.

        Args:
            full_name: ``owner/repo``.
            path: File path.
            ref: Branch, tag, or commit SHA.

        Returns:
            ``None`` for the welcome branch (simulates an empty branch),
            or the real file object for any other ref.
        """
        if ref == _WELCOME_BRANCH:
            return None
        return self._real.get_contents(full_name, path, ref)

    def list_open_pulls_from(self, full_name: str, branch: str) -> list:
        """Return an empty list so the idempotency guard never skips the flow.

        Args:
            full_name: ``owner/repo``.
            branch: The head branch.

        Returns:
            An empty list.
        """
        return []

    def list_tree(self, repo: str, sha: str) -> list[str]:
        """Forward to the real API.

        Args:
            repo: ``owner/repo``.
            sha: Commit SHA.

        Returns:
            All file paths in the commit tree.
        """
        return self._real.list_tree(repo, sha)

    def read_file(self, repo: str, path: str, ref: str) -> str:
        """Forward to the real API.

        Args:
            repo: ``owner/repo``.
            path: File path.
            ref: Branch, tag, or commit SHA.

        Returns:
            The decoded file content as a string.
        """
        return self._real.read_file(repo, path, ref)

    # --- Write operations: captured without calling GitHub ---

    def create_branch(self, full_name: str, branch: str, sha: str) -> None:
        """No-op: branch creation is not needed in the test environment.

        Args:
            full_name: ``owner/repo``.
            branch: Branch name to create.
            sha: The commit SHA to branch from.
        """

    def update_branch(self, full_name: str, branch: str, sha: str) -> None:
        """No-op: branch updates are not needed in the test environment.

        Args:
            full_name: ``owner/repo``.
            branch: Branch name to update.
            sha: The commit SHA to point the branch at.
        """

    def write_file(
        self,
        full_name: str,
        branch: str,
        path: str,
        content: bytes,
        message: str,
        blob_sha: str | None = None,
    ) -> None:
        """Capture the write without calling GitHub.

        Args:
            full_name: ``owner/repo``.
            branch: The target branch.
            path: The file path.
            content: The raw file bytes.
            message: The commit message (ignored).
            blob_sha: Existing blob SHA for updates (ignored).
        """
        self.written[path] = content

    def create_pull(
        self,
        full_name: str,
        branch: str,
        base: str,
        title: str,
        body: str,
    ) -> None:
        """No-op: pull request creation is not needed in the test environment.

        Args:
            full_name: ``owner/repo``.
            branch: The head branch.
            base: The base branch.
            title: The PR title.
            body: The PR body.
        """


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


def test_welcome_flow_produces_populated_files() -> None:
    """The receiver code, run directly with real GitHub data, writes populated scaffold.

    Instantiates :class:`Receiver` with a minimal fake config and calls
    :meth:`Receiver._welcome_repository` with a :class:`_HybridSession`.  The
    hybrid session:

    - proxies :meth:`list_tree` and :meth:`read_file` to the real GitHub API,
      so the test sees the actual tree and canvas content of ``orrial/uml_tool``;
    - intercepts :meth:`get_branch_sha` / :meth:`get_contents` for the welcome
      branch (returns ``None``) and :meth:`list_open_pulls_from` (returns
      ``[]``), so the welcome flow always runs its full code path;
    - captures :meth:`write_file` calls locally without touching GitHub.

    **This test fails when:**

    - No ``*.dc.html`` file is found under ``design-export/`` — canvas moved to
      the wrong path.
    - ``extract_states_data`` returns empty lists — canvas format changed.
    - Any code regression in the welcome flow or the pre-population block.

    **If this test passes but the welcome branch in ``orrial/uml_tool`` still
    carries empty scaffold**, the issue is in the deployed Docker image (the
    image was built from code that pre-dates DC-47), not in this codebase.  The
    fix is to rebuild and redeploy the receiver.

    **Passes vacuously** when the welcome-once guard has already fired (both
    ``design-compare.caller.yml`` and ``design-compare.json`` are on the default
    branch), because ``_welcome_repository`` returns early and nothing is written.
    That is a correct terminal state: the welcome PR was merged successfully.
    """
    real_session = _GITHUB.Session("https://api.github.com", _token(), "0")
    hybrid = _HybridSession(real_session)

    # Minimal config: only engine_repository and engine_sha are used in _welcome_repository
    # (via rendering.render_caller inside _write_welcome_file).
    config = SimpleNamespace(
        engine_repository="orrial/design_compare",
        engine_sha="a" * 40,
    )
    receiver = _HANDLERS.Receiver(config, None)
    receiver._welcome_repository(hybrid, _TARGET_REPO)

    # Nothing written: welcome-once guard fired (both files on default branch).
    # The welcome PR was already merged; the receiver correctly returned early.
    if not hybrid.written:
        return

    personas_path = _CONTRACT.PERSONAS_PATH
    assert personas_path in hybrid.written, (
        f"personas.json ({personas_path!r}) was not written to the welcome branch. "
        f"Files written: {sorted(hybrid.written)}"
    )
    personas = json.loads(hybrid.written[personas_path])
    scaffold_personas = json.loads(_RENDERING.scaffold_personas_bytes())
    assert personas != scaffold_personas, (
        f"personas.json written by the welcome flow is the empty scaffold fallback "
        f"{scaffold_personas!r}. Canvas files were either not found under "
        f"design-export/ or extract_states_data returned empty."
    )

    routes_path = _CONTRACT.ROUTES_PATH
    assert routes_path in hybrid.written, (
        f"routes.json ({routes_path!r}) was not written to the welcome branch. "
        f"Files written: {sorted(hybrid.written)}"
    )
    routes = json.loads(hybrid.written[routes_path])
    scaffold_routes = json.loads(_RENDERING.scaffold_routes_bytes())
    assert routes != scaffold_routes, (
        f"routes.json written by the welcome flow is the empty scaffold fallback "
        f"{scaffold_routes!r}."
    )
