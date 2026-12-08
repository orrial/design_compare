"""Webhook signature verification for the design-compare receiver.

Every delivery the receiver accepts must carry ``x-hub-signature-256``
exactly as GitHub documents it: ``sha256=`` followed by the lowercase
hex HMAC-SHA256 digest of the raw request body, keyed by the webhook
secret. This module is the only place that decision is made; callers
get a boolean and reject the delivery before any parsing.
"""

from __future__ import annotations

import hashlib
import hmac

#: The scheme prefix GitHub puts on the signature header. Anything not
#: spelled exactly like this is a rejection, not a parsing exercise.
_PREFIX = "sha256="


def sign_body(secret: bytes, body: bytes) -> str:
    """Compute the hex HMAC-SHA256 digest of a body with a secret.

    Args:
        secret: The webhook secret, raw bytes.
        body: The exact request body, raw bytes.

    Returns:
        The lowercase hex digest, the part after ``sha256=`` in the
        ``x-hub-signature-256`` header.
    """
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify_signature(secret: bytes, body: bytes, header: str | None) -> bool:
    """Check a delivery's ``x-hub-signature-256`` header against its body.

    The header must be present, carry the ``sha256=`` scheme prefix,
    and equal the body's digest exactly; the comparison is constant
    time (``hmac.compare_digest``) per GitHub's guidance.

    Args:
        secret: The webhook secret, raw bytes.
        body: The exact request body, raw bytes.
        header: The ``x-hub-signature-256`` header value, or ``None``
            when the header is absent.

    Returns:
        True only for a correctly signed delivery; anything missing,
        malformed or wrong returns False and the caller must reject
        the delivery (R1: 401, no processing).
    """
    if not header or not header.startswith(_PREFIX):
        return False
    expected = (_PREFIX + sign_body(secret, body)).encode("ascii")
    try:
        header_bytes = header.encode("utf-8")
    except UnicodeEncodeError:
        return False
    # Constant-time byte comparison: a plain == would leak the digest
    # byte by byte through timing, and compare_digest on str raises
    # for non-ASCII input instead of merely mismatching.
    return hmac.compare_digest(expected, header_bytes)
