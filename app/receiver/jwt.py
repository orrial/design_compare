"""GitHub App JWT minting for the design-compare receiver.

GitHub authenticates app-level API calls with a JWT signed RS256 by
the app's private key: header ``{"typ": "JWT", "alg": "RS256"}``,
``iss`` the client/app id, ``iat`` a minute in the past (clock drift),
``exp`` at most ten minutes after ``iat``. This is the only
third-party dependency in the receiver's runtime (``cryptography``,
for the RSA signature); everything else is standard library.
"""

from __future__ import annotations

import base64
import json
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key

#: How many seconds before ``now`` the token claims to be issued
#: (GitHub's clock-drift recommendation).
_IAT_BACKDATED_BY = 60

#: The token's lifetime measured from ``iat``; GitHub's maximum is ten
#: minutes, and the full window is used for margin.
_LIFETIME_SECONDS = 600

#: The header segment, fixed bytes: ``{"typ": "JWT", "alg": "RS256"}``
#: in exactly GitHub's documented key order, base64url without padding.
_HEADER_SEGMENT = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9"


def _b64url(payload: bytes) -> str:
    """Encode bytes as unpadded base64url.

    Args:
        payload: The raw bytes to encode.

    Returns:
        The base64url text without ``=`` padding.
    """
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def mint(app_id: str, private_key_pem: bytes, now: float | None = None) -> str:
    """Mint the app JWT for app-level API authentication.

    Args:
        app_id: The app's client ID or numeric app id — either is a
            valid ``iss``.
        private_key_pem: The app's private key, PEM-encoded.
        now: The current time as a POSIX timestamp; ``None`` uses the
            real clock (tests inject a fixed one).

    Returns:
        The compact JWT (three dot-separated segments).
    """
    if now is None:
        now = time.time()

    # Claims per GitHub's documented shape: a back-dated iat for clock
    # drift, exp at the ten-minute maximum from iat.
    issued_at = int(now) - _IAT_BACKDATED_BY
    claims = {"iss": app_id, "iat": issued_at, "exp": issued_at + _LIFETIME_SECONDS}
    payload_segment = _b64url(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{_HEADER_SEGMENT}.{payload_segment}"

    # RS256 over the ASCII signing input, exactly as the docs require.
    key = load_pem_private_key(private_key_pem, password=None)
    signature = key.sign(signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(signature)}"
