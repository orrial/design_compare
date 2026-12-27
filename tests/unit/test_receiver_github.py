"""Unit tests for Session.list_tree and Session.read_file (DC-45).

Both methods are thin wrappers around Session.get_json; the tests prove
that list_tree extracts the ``path`` fields from the tree array and that
read_file base64-decodes the ``content`` field.  Error propagation is
tested by patching urlopen to raise an HTTPError.

Traces to TC-01..TC-04 in
``.requirements/20261223T151551Z_dc45_github_session_tree_read/REQUIREMENTS.md``.
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

# The receiver modules import each other by bare name; expose the dir.
sys.path.insert(0, str(_RECEIVER))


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


GITHUB = _load("receiver_github_unit_target", _RECEIVER / "github.py")


def _session() -> object:
    """Build a Session with fake credentials pointing at a fake base URL.

    Returns:
        A :class:`Session` instance ready for patched HTTP calls.
    """
    return GITHUB.Session(
        api_base="https://api.github.example",
        token="tok-test",
        installation_id="99",
    )


def _ok_response(payload: object) -> MagicMock:
    """Build a mock urllib response for a 200 JSON reply.

    Args:
        payload: The object to serialise as the response body.

    Returns:
        A context-manager mock whose ``read()`` returns the JSON bytes.
    """
    mock = MagicMock()
    mock.status = 200
    mock.read.return_value = json.dumps(payload).encode()
    mock.__enter__ = lambda s: s
    mock.__exit__ = MagicMock(return_value=False)
    return mock


def _http_error(status: int) -> urllib.error.HTTPError:
    """Build an HTTPError that urlopen raises on failure.

    Args:
        status: The HTTP status code.

    Returns:
        An :class:`urllib.error.HTTPError` with an empty JSON body.
    """
    body = json.dumps({"message": "Not Found"}).encode()
    return urllib.error.HTTPError(
        url="https://api.github.example/repos/x/y",
        code=status,
        msg="error",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(body),
    )


# ---------------------------------------------------------------------------
# TC-01: list_tree returns paths from a tree response
# ---------------------------------------------------------------------------


def test_list_tree_returns_paths_from_response() -> None:
    """list_tree extracts the path field from every item in the tree array."""
    tree_response = {
        "sha": "abc123",
        "tree": [
            {"path": "a.py", "type": "blob"},
            {"path": "b.py", "type": "blob"},
            {"path": "c.txt", "type": "blob"},
        ],
        "truncated": False,
    }
    session = _session()
    with patch("urllib.request.urlopen", return_value=_ok_response(tree_response)):
        result = session.list_tree("owner/repo", "abc123")
    assert result == ["a.py", "b.py", "c.txt"]


# ---------------------------------------------------------------------------
# TC-02: list_tree raises ApiError on a non-2xx response
# ---------------------------------------------------------------------------


def test_list_tree_raises_on_non_2xx() -> None:
    """list_tree propagates ApiError when the GitHub API returns 404."""
    session = _session()
    with patch("urllib.request.urlopen", side_effect=_http_error(404)):
        with pytest.raises(GITHUB.ApiError) as exc_info:
            session.list_tree("owner/repo", "deadbeef")
    assert exc_info.value.status == 404


# ---------------------------------------------------------------------------
# TC-03: read_file decodes base64 content
# ---------------------------------------------------------------------------


def test_read_file_decodes_base64_content() -> None:
    """read_file base64-decodes the content field and returns a UTF-8 string."""
    raw = "hello from the repo"
    contents_response = {
        "path": "README.md",
        "content": base64.b64encode(raw.encode()).decode("ascii"),
        "sha": "d" * 40,
    }
    session = _session()
    with patch("urllib.request.urlopen", return_value=_ok_response(contents_response)):
        result = session.read_file("owner/repo", "README.md", "main")
    assert result == raw


def test_read_file_decodes_base64_content_with_embedded_newlines() -> None:
    """read_file tolerates the newlines GitHub embeds every 60 chars in content.

    GitHub's real API encodes file content with ``base64.encodebytes``, which
    inserts a ``\\n`` after every 60 output characters.  Python's
    ``base64.b64decode`` silently discards non-alphabet bytes by default, so
    the implementation handles this without any extra stripping.
    """
    import base64 as _b64

    raw = "x" * 200  # long enough that encodebytes inserts several newlines
    # Simulate GitHub's encoding: newline every 60 chars.
    chunked = "\n".join(
        _b64.b64encode(raw.encode()).decode()[i : i + 60]
        for i in range(0, len(_b64.b64encode(raw.encode()).decode()), 60)
    )
    contents_response = {"path": "big.txt", "content": chunked, "sha": "e" * 40}
    session = _session()
    with patch("urllib.request.urlopen", return_value=_ok_response(contents_response)):
        result = session.read_file("owner/repo", "big.txt", "main")
    assert result == raw


def test_read_file_percent_encodes_the_path() -> None:
    """A folder or file name with spaces or accents reaches GitHub encoded (DC-49 R2)."""
    response = {"content": base64.b64encode(b"x").decode("ascii"), "sha": "d" * 40}
    session = _session()
    with patch("urllib.request.urlopen", return_value=_ok_response(response)) as urlopen:
        session.read_file("owner/repo", "design-export/My App/caf\u00e9 #1.html", "main")
    assert urlopen.call_args[0][0].full_url == (
        "https://api.github.example/repos/owner/repo/contents/"
        "design-export/My%20App/caf%C3%A9%20%231.html?ref=main"
    )


# ---------------------------------------------------------------------------
# TC-04: read_file raises ApiError on a non-2xx response
# ---------------------------------------------------------------------------


def test_read_file_raises_on_non_2xx() -> None:
    """read_file propagates ApiError when the GitHub API returns 404."""
    session = _session()
    with patch("urllib.request.urlopen", side_effect=_http_error(404)):
        with pytest.raises(GITHUB.ApiError) as exc_info:
            session.read_file("owner/repo", "missing.txt", "main")
    assert exc_info.value.status == 404


# ---------------------------------------------------------------------------
# TC-05/TC-06: interface contract — both methods callable on Session
# ---------------------------------------------------------------------------


def test_session_exposes_list_tree_and_read_file() -> None:
    """Session has list_tree and read_file as callable attributes (interface contract).

    Proves R3 of the REQUIREMENTS: the two new methods are reachable from
    any code that holds a Session instance.
    """
    assert callable(getattr(GITHUB.Session, "list_tree", None)), "list_tree missing from Session"
    assert callable(getattr(GITHUB.Session, "read_file", None)), "read_file missing from Session"
