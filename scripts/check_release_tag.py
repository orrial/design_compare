"""Check that a release tag names the engine's version (DC-22, R-I3).

Engine releases are git tags and the tag is ``v`` plus ``ENGINE_VERSION``
from ``engine/version.py``. CI calls this on every pushed tag::

    python scripts/check_release_tag.py "$GITHUB_REF_NAME"

The check is detective: the tag exists before CI looks, so a wrong tag
shows red and its author deletes and redoes it. Nothing publishes from CI.
See ``docs/SYSTEM_DESIGN-design-compare.md``, section "M6c".
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

_VERSION_FILE = Path(__file__).resolve().parent.parent / "engine" / "version.py"


def engine_version() -> str:
    """Read the engine's version stamp.

    Returns:
        The value of ``ENGINE_VERSION`` in ``engine/version.py``.
    """
    # Loaded by path, so no engine import side effect and no sys.path change.
    spec = importlib.util.spec_from_file_location("engine_version_for_release_check", _VERSION_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.ENGINE_VERSION)


def problems(tag: str, version: str) -> list[str]:
    """Find what is wrong with a release tag.

    Args:
        tag: The pushed tag's name.
        version: The engine's version.

    Returns:
        At most one problem; empty when the tag is exactly ``v`` plus the version.
    """
    if not tag:
        return ["no tag was given"]
    if not tag.startswith("v"):
        return [f"tag {tag!r} must start with v: release tags are v + the engine's version, v{version}"]
    if tag != f"v{version}":
        return [f"tag {tag!r} does not name the engine's version: engine/version.py says {version}, so the tag is v{version}"]
    return []


def main(argv: list[str] | None = None) -> int:
    """Run the check from the command line.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        0 when the tag is right, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description="Check that a release tag is v + the engine's version.")
    parser.add_argument("tag", help="the pushed tag's name")
    found = problems(parser.parse_args(argv).tag, engine_version())
    if found:
        print("\n".join(found), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
