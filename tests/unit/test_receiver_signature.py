"""Unit tests for the receiver's webhook signature gate (DC-24, R1).

Each test proves one behaviour of ``app/receiver/signature.py`` against
GitHub's documented scheme (docs.github.com "Validating webhook
deliveries", fetched 2026-11-29): the ``x-hub-signature-256`` header is
``sha256=`` plus the HMAC-SHA256 hex digest of the raw request body
keyed by the webhook secret, compared in constant time. Traces to the
R1 acceptance criteria in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from hypothesis import given
from hypothesis import strategies as st

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

SECRET = b"webhook-secret"
BODY = b"payload-body"
# Known-answer vector, computed once outside the code under test with
# an independent invocation of the standard library, so the test and
# the implementation cannot share a bug.
KNOWN_DIGEST = "cb8b6232823862d8990a156f6cddb96da2f75c4a1ee2b53d938734cdbe817710"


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


SIG = _load("receiver_signature_under_test", _RECEIVER / "signature.py")


def test_a_correctly_signed_delivery_is_accepted() -> None:
    """The documented known-answer signature verifies."""
    assert SIG.verify_signature(SECRET, BODY, "sha256=" + KNOWN_DIGEST)


def test_a_wrong_signature_is_rejected() -> None:
    """A signature computed over different input does not verify."""
    assert not SIG.verify_signature(SECRET, b"tampered-body", "sha256=" + KNOWN_DIGEST)


def test_a_wrong_secret_is_rejected() -> None:
    """A signature keyed by a different secret does not verify."""
    assert not SIG.verify_signature(b"other-secret", BODY, "sha256=" + KNOWN_DIGEST)


def test_a_missing_signature_is_rejected() -> None:
    """No header at all is a rejection, not an accepted default."""
    assert not SIG.verify_signature(SECRET, BODY, None)


def test_an_uppercase_or_padded_digest_is_rejected() -> None:
    """Only the exact documented spelling verifies; near-misses do not.

    An attacker-controlled header must not pass by accepting an
    uppercase hex rendering or stray whitespace around the value.
    """
    assert not SIG.verify_signature(SECRET, BODY, "sha256=" + KNOWN_DIGEST.upper())
    assert not SIG.verify_signature(SECRET, BODY, " sha256=" + KNOWN_DIGEST)


def test_a_malformed_signature_is_rejected() -> None:
    """Headers without the scheme prefix or with a broken digest fail closed."""
    for header in (
        KNOWN_DIGEST,
        "sha1=" + KNOWN_DIGEST,
        "sha256=zz" + KNOWN_DIGEST[2:],
        "sha256=" + KNOWN_DIGEST[:-1],
        "sha256=" + KNOWN_DIGEST + "0",
        "",
        "sha256=",
        # Non-ASCII junk after a valid prefix: compare_digest raises on
        # non-ASCII str, so the check must reject rather than raise.
        "sha256=é" + KNOWN_DIGEST[2:],
    ):
        assert not SIG.verify_signature(SECRET, BODY, header), header


@given(body=st.binary(max_size=256), secret=st.binary(max_size=64))
def test_every_body_and_secret_pair_verifies_its_own_signature(body: bytes, secret: bytes) -> None:
    """Sign and verify round-trip for arbitrary inputs: the rule, not just the example."""
    digest = SIG.sign_body(secret, body)
    assert SIG.verify_signature(secret, body, "sha256=" + digest)
    assert digest == digest.lower()
