"""Welcome-PR file rendering for the design-compare receiver.

The welcome pull request carries exactly two files: the caller
workflow, rendered from the committed template by substituting the
deployment's engine pin, and the config skeleton, whose committed
bytes travel unchanged. This module is the only place either file's
content is produced.
"""

from __future__ import annotations

from pathlib import Path

#: The committed caller template, read at call time so a redeployed
#: service picks up the repo's current template.
_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "design-compare.caller.yml"

#: The committed config skeleton, read at call time for the same reason.
_SKELETON_PATH = Path(__file__).resolve().parents[1] / "templates" / "design-compare.json"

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
