"""Build the L3 render fixtures: a probe bundle and one render manifest per page.

Test tooling for ``engine/render.spec.ts`` (DC-11): ``argv[1]`` is the
bundle output path, ``argv[2]`` the manifests output directory. Loads the
generator and the engine modules by path — the spec's single spawn
surface, so the fixture source of truth stays ``tests/bundle_generator.py``
and the unpack authority stays ``engine/ingest.py``. Prints the fixture
paths as one JSON line for the spec to parse.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

_ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo script module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The script's file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    """Build the probe bundle and every page's render manifest.

    Returns:
        The process exit code: 0 on success, 1 on usage or ingest
        failure (the cause on stderr).
    """
    if len(sys.argv) != 3:
        print("usage: build_render_fixture.py <bundle-out> <manifests-dir>", file=sys.stderr)
        return 1
    bundle_out, manifests_dir = Path(sys.argv[1]), Path(sys.argv[2])
    generator = _load("fixture_bundle_generator", _ROOT / "tests" / "bundle_generator.py")
    ingest = _load("fixture_ingest", _ROOT / "engine" / "ingest.py")
    render = _load("fixture_render", _ROOT / "engine" / "render.py")

    bundle = generator.build_bundle(render_probe=True)
    bundle_out.write_text(bundle, encoding="utf-8")
    manifests_dir.mkdir(parents=True, exist_ok=True)
    unpacked = ingest.ingest(bundle, source=str(bundle_out))
    manifests = {}
    for position, page in enumerate(unpacked.pages, 1):
        out = manifests_dir / f"page-{position}.json"
        out.write_text(json.dumps(render.render_manifest(unpacked, page.title), indent=2) + "\n", encoding="utf-8")
        manifests[page.title] = str(out)
    print(json.dumps({"bundle": str(bundle_out), "manifests": manifests}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
