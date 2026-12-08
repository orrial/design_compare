"""Deployment configuration for the design-compare receiver.

Configuration arrives as environment variables (Cloud Run in
production, the process environment in tests). The service refuses to
start unless every required value is present and well-formed, naming
the variable and the rule — never the value, which must not leak into
logs.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

#: The owner/repo shape the engine pin's repository half must have.
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

#: The engine pin's commit SHA must be a full lowercase hex SHA (R-G2).
_SHA_40 = re.compile(r"^[0-9a-f]{40}$")


class ConfigError(Exception):
    """Raised when the environment cannot configure the receiver."""


@dataclass(frozen=True)
class Config:
    """The receiver's deployment configuration.

    Attributes:
        app_id: The app's client ID or numeric app id (either is a
            valid JWT ``iss``).
        webhook_secret: The webhook secret, for the signature gate.
        private_key: The app's PEM private key, for the app JWT.
        engine_repository: The engine repository the welcome PR pins.
        engine_sha: The engine commit SHA the welcome PR pins.
        app_bot_login: The app's bot login, for the dispatch-origin
            gate.
        api_base_url: The GitHub API base (overridable for tests and
            the fake API).
        port: The port to serve on.
    """

    app_id: str
    webhook_secret: bytes
    private_key: bytes
    engine_repository: str
    engine_sha: str
    app_bot_login: str
    api_base_url: str
    port: int


#: Required variables, in the error's listing order.
_REQUIRED = (
    "DC_APP_ID",
    "DC_WEBHOOK_SECRET",
    "DC_PRIVATE_KEY",
    "DC_ENGINE_REPOSITORY",
    "DC_ENGINE_SHA",
    "DC_APP_BOT_LOGIN",
)

#: The fallback API base when none is configured.
_DEFAULT_API_BASE = "https://api.github.com"
_DEFAULT_PORT = 8080


def load(env: Mapping[str, str]) -> Config:
    """Build the receiver's configuration from an environment.

    Args:
        env: The environment mapping (e.g. ``os.environ``).

    Returns:
        The parsed configuration.

    Raises:
        ConfigError: When a required value is missing, a format rule
            is broken, or a numeric value does not parse. The message
            names variables and rules, never values.
    """
    problems: list[str] = []

    # Presence first: each missing variable is named, values never are.
    for name in _REQUIRED:
        if not env.get(name):
            problems.append(f"{name} is required but not set")

    engine_repository = env.get("DC_ENGINE_REPOSITORY", "")
    if engine_repository and not _REPOSITORY.match(engine_repository):
        problems.append("DC_ENGINE_REPOSITORY must be owner/repo")

    engine_sha = env.get("DC_ENGINE_SHA", "")
    if engine_sha and not _SHA_40.match(engine_sha):
        problems.append("DC_ENGINE_SHA must be 40 lowercase hex characters")

    bot_login = env.get("DC_APP_BOT_LOGIN")
    if bot_login is not None and not bot_login.strip():
        problems.append("DC_APP_BOT_LOGIN must name the app's bot login")

    port = _DEFAULT_PORT
    raw_port = env.get("DC_PORT")
    if raw_port:
        try:
            port = int(raw_port)
        except ValueError:
            problems.append("DC_PORT must be an integer")

    if problems:
        raise ConfigError("; ".join(problems))
    return Config(
        app_id=env["DC_APP_ID"],
        webhook_secret=env["DC_WEBHOOK_SECRET"].encode("utf-8"),
        private_key=env["DC_PRIVATE_KEY"].encode("utf-8"),
        engine_repository=engine_repository,
        engine_sha=engine_sha,
        app_bot_login=bot_login,
        api_base_url=env.get("DC_API_BASE_URL") or _DEFAULT_API_BASE,
        port=port,
    )
