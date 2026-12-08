"""Unit tests for the receiver's app-JWT minting (DC-24, R6).

GitHub requires the app JWT to be RS256-signed with the app's private
key, header ``{"typ": "JWT", "alg": "RS256"}``, ``iss`` the client/app
id, ``iat`` in the recent past and ``exp`` no more than 10 minutes
from ``iat`` (docs.github.com "Generating a JSON Web Token (JWT) for a
GitHub App", fetched 2026-11-29). Tests mint with a real RSA key and
verify with its public half; the clock is injected. Traces to R6 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.hazmat.primitives.serialization import NoEncryption
from cryptography.hazmat.primitives.serialization import PrivateFormat

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

_NOW = 1_790_000_000.0
_APP_ID = "Iv1builder123456"
# Known-answer: base64url(no pad) of the exact header JSON.
_HEADER_SEGMENT = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo module by path, the way every suite in this repo does.

    Args:
        name: The module name to register in ``sys.modules``.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


JWT = _load("receiver_jwt_under_test", _RECEIVER / "jwt.py")

# A real 2048-bit RSA key pair, generated once per test session.
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _KEY.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def _claims(token: str) -> dict:
    """Decode a token's payload segment.

    Args:
        token: The minted JWT.

    Returns:
        The payload's claims.
    """
    payload_segment = token.split(".")[1]
    padded = payload_segment + "=" * (-len(payload_segment) % 4)
    return json.loads(base64.urlsafe_b64decode(padded))


def test_the_header_is_the_documented_exact_segment() -> None:
    """The JWT header is byte-identical to GitHub's documented form."""
    token = JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW)
    assert token.split(".")[0] == _HEADER_SEGMENT


def test_the_claims_match_the_documented_shape() -> None:
    """iss is the app id; iat sits a minute in the past; exp stays within ten minutes."""
    claims = _claims(JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW))
    assert claims["iss"] == _APP_ID
    assert claims["iat"] == int(_NOW) - 60
    assert claims["exp"] - claims["iat"] <= 600


def test_the_signature_verifies_against_the_key_pair() -> None:
    """RS256 over header.payload verifies with the matching public key."""
    token = JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW)
    signing_input, signature_segment = token.rsplit(".", 1)
    padded = signature_segment + "=" * (-len(signature_segment) % 4)
    signature = base64.urlsafe_b64decode(padded)
    _KEY.public_key().verify(signature, signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())


def test_a_foreign_public_key_rejects_the_signature() -> None:
    """A token minted by one key fails verification with another key."""
    token = JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing_input, signature_segment = token.rsplit(".", 1)
    padded = signature_segment + "=" * (-len(signature_segment) % 4)
    signature = base64.urlsafe_b64decode(padded)
    with pytest.raises(InvalidSignature):
        other.public_key().verify(
            signature, signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256()
        )


def test_minting_is_deterministic_for_fixed_inputs() -> None:
    """The same key, id and time mint byte-identical tokens (no jti, no nonce)."""
    assert JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW) == JWT.mint(_APP_ID, _PRIVATE_PEM, _NOW)


def test_another_app_id_changes_the_claims() -> None:
    """The token is bound to its issuer."""
    other = _claims(JWT.mint("Iv1other99999999", _PRIVATE_PEM, _NOW))
    assert other["iss"] == "Iv1other99999999"
