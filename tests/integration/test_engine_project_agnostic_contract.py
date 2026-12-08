"""Contract tests: the engine is project-agnostic and versioned (DC-20, M6a).

Three contracts, each with negative probes that prove it can fail (the
planted trees are temporary copies, never the real tree):

1. The project-agnostic sweep — no banned term (``portal``,
   ``uml_tool``, ``uml-tool``, ``orrial``) in any engine file under
   ``engine/`` (F9a; since DC-11 the gitignored top-level install and
   run-output folders are not engine files, and must stay uncommitted). Scope is ``engine/`` only, on purpose: the
   predecessor ``e2e/`` machinery waits for its own milestones (M2-M5)
   and the tests themselves must write the banned terms down to test
   the ban.
2. The no-fetch-client ban — no import of ``urllib.request``,
   ``http.client``, ``requests``, or ``httpx`` in any engine ``.py``
   file under ``engine/``, matched at the AST level on resolved module
   names (F9b). This is R-F2's engine half: no engine code path
   fetches anything; updates reach a project only when an installer
   bumps the workflow pin. Serving locally (M2's ``http.server``) is
   not fetching and must survive this contract.
3. The sample-project run from config alone (F10, R-F1): a synthetic
   project (generator-built bundle, stub sources, one config file
   referencing only project-relative paths) loads via
   ``engine.config.load_config`` and drives the available pipeline —
   ingest + digest per canvas here; M2's render stages run over the
   same sample config in ``test_engine_render_contract.py``, and later
   milestones extend the run likewise.

Also pins the config filename constant (F7) and the version stamp's
presence (F8; the scanned-set self-check makes a removed
``engine/version.py`` fail).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_ENGINE_DIR = _ROOT / "engine"

BANNED_TERMS = ("portal", "uml_tool", "uml-tool", "orrial")
FETCH_CLIENT_ROOTS = ("urllib.request", "http.client", "requests", "httpx")
#: The modules the sweep must always be scanning — a refactor that
#: leaves the scan walking zero files cannot pass vacuously.
KNOWN_ENGINE_MODULES = ("ingest.py", "config.py", "version.py", "run.py", "judge.py", "plain.py", "measure.py")
#: Top-level engine folders that hold the browser half's installed
#: dependencies and Playwright run output (gitignored; DC-11).
NOT_ENGINE_CODE = ("node_modules", "test-results", "playwright-report")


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


CFG = _load("config_contract_under_test", _ENGINE_DIR / "config.py")
VER = _load("version_contract_under_test", _ENGINE_DIR / "version.py")
INGEST = _load("ingest_contract_under_test", _ENGINE_DIR / "ingest.py")
BG = _load("bundle_generator_contract", _ROOT / "tests" / "bundle_generator.py")


def engine_files(engine_dir: Path) -> list[Path]:
    """List every engine file, recursively.

    The top-level folders in :data:`NOT_ENGINE_CODE` are left out: they
    are gitignored installs and run output, not the engine.

    Args:
        engine_dir: The engine folder to scan.

    Returns:
        The file paths, sorted for stable failure messages.
    """
    return sorted(
        path
        for path in engine_dir.rglob("*")
        if path.is_file() and path.relative_to(engine_dir).parts[0] not in NOT_ENGINE_CODE
    )


def committed_in_unswept_folders(repo_dir: Path) -> list[str]:
    """List the files git tracks inside the folders both scans skip.

    Args:
        repo_dir: The repository root holding ``engine/``.

    Returns:
        The tracked paths, relative to the root; empty when none.
    """
    return subprocess.run(
        ["git", "ls-files", "--", *(f"engine/{folder}" for folder in NOT_ENGINE_CODE)],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()


def find_banned_terms(engine_dir: Path) -> list[str]:
    """Scan every file under an engine folder for banned project terms.

    Args:
        engine_dir: The engine folder to scan.

    Returns:
        One message per hit, naming the file and the term; empty when clean.
    """
    hits: list[str] = []
    for path in engine_files(engine_dir):
        text = path.read_text(encoding="utf-8-sig", errors="replace").lower()
        for term in BANNED_TERMS:
            if term in text:
                rel = path.relative_to(engine_dir)
                hits.append(f"engine/{rel}: contains banned term {term!r}")
    return hits


def _imported_roots(node: ast.AST):
    """Yield the resolved dotted module names one AST import node brings in.

    Covers ``import urllib.request`` (the alias's dotted name) and
    ``from urllib import request`` (the module-alias pair, joined) plus
    the plain ``from http.client import X`` form. A bare ``import
    urllib`` brings no banned root and yields no hit, by design.

    Args:
        node: An ``ast.Import`` or ``ast.ImportFrom`` node.

    Yields:
        Resolved dotted module names.
    """
    if isinstance(node, ast.Import):
        for alias in node.names:
            yield alias.name
    elif isinstance(node, ast.ImportFrom) and node.module is not None:
        yield node.module
        for alias in node.names:
            yield f"{node.module}.{alias.name}"


def _is_banned_root(name: str) -> bool:
    """Check one resolved module name against the banned fetch-client roots.

    Args:
        name: The dotted module name an import resolved to.

    Returns:
        True when the name equals a banned root or starts with one at a
        segment boundary (``urllib.request_foo`` is not a hit).
    """
    return any(name == root or name.startswith(root + ".") for root in FETCH_CLIENT_ROOTS)


def find_fetch_client_imports(engine_dir: Path) -> list[str]:
    """Scan every ``.py`` file under an engine folder for fetch-client imports.

    Args:
        engine_dir: The engine folder to scan.

    Returns:
        One message per hit, naming the file and the import; empty when clean.
    """
    hits: list[str] = []
    for path in engine_files(engine_dir):
        if path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            for name in _imported_roots(node):
                if _is_banned_root(name):
                    rel = path.relative_to(engine_dir)
                    hits.append(f"engine/{rel}: imports fetch client {name!r}")
    return hits


def _planted_engine(tmp_path: Path) -> Path:
    """Build a minimal engine-shaped tree so probes scan a realistic set.

    Args:
        tmp_path: The directory to build ``engine/`` in.

    Returns:
        The fake engine folder (the known modules as stubs).
    """
    engine = tmp_path / "engine"
    engine.mkdir()
    for name in KNOWN_ENGINE_MODULES:
        (engine / name).write_text('"""Stub module for a planted-tree probe."""\n', encoding="utf-8")
    return engine


# F9a — the banned-term sweep on the real tree, plus probes.


def test_engine_carries_no_banned_terms() -> None:
    """The engine as committed is free of portal/uml_tool/orrial terms."""
    hits = find_banned_terms(_ENGINE_DIR)
    assert hits == [], "\n".join(hits)


def test_sweep_actually_scans_the_known_engine_modules() -> None:
    """The scan walks the real engine modules — an empty scan cannot pass."""
    scanned = {path.name for path in engine_files(_ENGINE_DIR)}
    missing = set(KNOWN_ENGINE_MODULES) - scanned
    assert not missing, f"the sweep missed known engine modules: {sorted(missing)}"


def test_probe_banned_term_in_planted_file_is_caught(tmp_path: Path) -> None:
    """A planted 'portal' is caught, naming the file and the term."""
    engine = _planted_engine(tmp_path)
    (engine / "staging.py").write_text('APP = "the portal service"\n', encoding="utf-8")
    hits = find_banned_terms(engine)
    assert len(hits) == 1, hits
    assert "staging.py" in hits[0]
    assert "portal" in hits[0]


def test_probe_banned_term_is_case_insensitive(tmp_path: Path) -> None:
    """A planted 'Orrial' (capital O) is caught like its lowercase form."""
    engine = _planted_engine(tmp_path)
    (engine / "naming.py").write_text('PROJECT = "Orrial console"\n', encoding="utf-8")
    hits = find_banned_terms(engine)
    assert len(hits) == 1, hits
    assert "orrial" in hits[0]


def test_probe_installed_dependencies_and_run_output_are_not_swept(tmp_path: Path) -> None:
    """Gitignored folders under the engine are not engine code (DC-11).

    ``engine/node_modules`` holds third-party text and the Playwright run
    folders hold output; only those top-level folders are skipped, so a
    same-named folder deeper in the engine is still swept.
    """
    engine = _planted_engine(tmp_path)
    for folder in ("node_modules", "test-results", "playwright-report", "samples/node_modules"):
        (engine / folder).mkdir(parents=True)
        (engine / folder / "planted.js").write_text("portal\n", encoding="utf-8")
    hits = find_banned_terms(engine)
    assert len(hits) == 1, hits
    assert "samples" in hits[0]


def test_nothing_in_an_unswept_folder_is_committed() -> None:
    """The folders both scans skip hold no tracked file (DC-11).

    The skip is by folder name, so a force-added file or a dropped
    ``.gitignore`` line would otherwise put committed engine content
    outside both scans.
    """
    tracked = committed_in_unswept_folders(_ROOT)
    assert tracked == [], "committed files sit in folders the engine scans skip: " + ", ".join(tracked)


def test_probe_a_committed_file_in_an_unswept_folder_is_reported(tmp_path: Path) -> None:
    """A file forced into git under a skipped folder is reported by path (DC-11)."""
    planted = tmp_path / "engine" / "node_modules" / "planted.js"
    planted.parent.mkdir(parents=True)
    planted.write_text("portal\n", encoding="utf-8")
    for command in (["git", "init", "--quiet"], ["git", "add", "--force", "engine"]):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    assert committed_in_unswept_folders(tmp_path) == ["engine/node_modules/planted.js"]


# F9b — the no-fetch-client ban on the real tree, plus probes.


def test_engine_imports_no_fetch_clients() -> None:
    """The engine as committed imports no network fetch client."""
    hits = find_fetch_client_imports(_ENGINE_DIR)
    assert hits == [], "\n".join(hits)


def test_probe_plain_fetch_import_is_caught(tmp_path: Path) -> None:
    """A planted ``import urllib.request`` is caught, naming file and import."""
    engine = _planted_engine(tmp_path)
    (engine / "fetcher.py").write_text("import urllib.request\n", encoding="utf-8")
    hits = find_fetch_client_imports(engine)
    assert len(hits) == 1, hits
    assert "fetcher.py" in hits[0]
    assert "urllib.request" in hits[0]


def test_probe_from_import_fetch_form_is_caught(tmp_path: Path) -> None:
    """A planted ``from urllib import request`` is caught like the plain form."""
    engine = _planted_engine(tmp_path)
    (engine / "fetcher.py").write_text("from urllib import request\n", encoding="utf-8")
    hits = find_fetch_client_imports(engine)
    assert len(hits) == 1, hits
    assert "fetcher.py" in hits[0]
    assert "urllib.request" in hits[0]


def test_probe_harmless_urls_escape_the_ban(tmp_path: Path) -> None:
    """``from urllib.parse import urlparse`` and ``import http.server`` pass.

    The ban covers fetch clients, not every module under a banned
    root's package: URL parsing is string handling, and M2's renderer
    serves pages locally via ``http.server``.
    """
    engine = _planted_engine(tmp_path)
    (engine / "parsing.py").write_text(
        "from urllib.parse import urlparse\nimport http.server\n", encoding="utf-8"
    )
    assert find_fetch_client_imports(engine) == []


# F7/F8 — the config filename constant and the version stamp.


def test_config_filename_constant_is_pinned() -> None:
    """The conventional config file name is the single pinned constant."""
    assert CFG.CONFIG_FILENAME == "design-compare.json"


def test_engine_version_stamp_is_semver() -> None:
    """The engine version stamp exists and is a MAJOR.MINOR.PATCH string."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", VER.ENGINE_VERSION), VER.ENGINE_VERSION


# F10 — the committed sample project runs the pipeline from the config alone.

_SAMPLES = _ROOT / "engine" / "samples"


def test_committed_sample_project_loads_and_runs_the_pipeline() -> None:
    """The committed sample project loads from config alone and runs the pipeline.

    The sample project (``engine/samples/``) is the engine's committed
    example: a schema-v1 config, the generator-built export bundle, and
    the stub sources the config names. This case runs ingest and the
    design digest; each later milestone (M2-M5) extends the same
    config-driven run (M2's stages are in
    ``test_engine_render_contract.py``).
    """
    cfg = CFG.load_config(_SAMPLES / CFG.CONFIG_FILENAME)
    assert [canvas.name for canvas in cfg.canvases] == ["sample-canvas"]
    assert cfg.default_tolerances == {"layout_px": 8, "delta_e": 3.0}
    for canvas in cfg.canvases:
        unpacked = INGEST.ingest(canvas.bundle.read_text(encoding="utf-8"), source=canvas.name)
        digest = INGEST.digest_of(unpacked)
        assert set(digest["pages"]) == {"Alpha screen", "Beta screen"}
        for page in digest["pages"].values():
            assert re.fullmatch(r"[0-9a-f]{64}", page["markup_sha256"])
        assert re.fullmatch(r"[0-9a-f]{64}", INGEST.overall_sha256(digest))


def test_committed_sample_bundle_matches_the_generator() -> None:
    """The committed sample bundle stays the generator's output (digest-equal).

    The generator regenerates every UUID per build; the digest
    normalizes them away, so a committed bundle that drifts from the
    generator fails here and must be regenerated. The committed sample
    is the probe build (M3b): the bundle a browser can boot, so that is
    the build the digest is compared against.
    """
    committed = (_SAMPLES / "export" / "sample-canvas" / "sample.html").read_text(encoding="utf-8")
    # The digest cannot tell the builds apart (it covers markup, not the
    # shell), so the probe build itself is pinned where it lives: the
    # pages' shells inside the manifest.
    unpacked = INGEST.ingest(committed, source="committed")
    for page in unpacked.pages:
        assert "data-dc-render-probe" in page.raw_html
        assert "mount.id = 'dc-root'" in page.raw_html
        assert 'class="sample-banner"' in page.raw_html
    committed_digest = INGEST.overall_sha256(INGEST.digest_of(unpacked))
    fresh_digest = INGEST.overall_sha256(
        INGEST.digest_of(INGEST.ingest(BG.build_bundle(render_probe=True), source="fresh"))
    )
    assert committed_digest == fresh_digest


def test_sample_project_fails_at_load_before_any_stage(tmp_path: Path) -> None:
    """A config naming a missing source fails at load, before any ingest runs."""
    import shutil

    project = tmp_path / "project"
    shutil.copytree(_SAMPLES, project)
    config = json.loads((project / CFG.CONFIG_FILENAME).read_text(encoding="utf-8"))
    config["map_path"] = "ghost.json"
    (project / CFG.CONFIG_FILENAME).write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(CFG.ConfigError, match="ghost.json"):
        CFG.load_config(project / CFG.CONFIG_FILENAME)
