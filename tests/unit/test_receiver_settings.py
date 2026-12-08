"""Unit tests for the receiver's deployment configuration (DC-24, R6, R7).

Configuration arrives as environment (Cloud Run) and is loaded by
``app/receiver/settings.py`` — named settings rather than config so
the engine's own flat-module ``config`` is never shadowed in a shared
process. Tests prove every required value is required, the format
rules for the engine pin and the app bot login, and that errors name
the field — never the value. Traces to R6/R7 in
``.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_RECEIVER = _ROOT / "app" / "receiver"

_CANARY_SECRET = "hunter2-canary"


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


CONFIG = _load("receiver_settings_under_test", _RECEIVER / "settings.py")


def _env(**overrides: str) -> dict[str, str]:
    """Build a valid environment, with named overrides or removals.

    Args:
        overrides: Environment values; a ``None`` value removes the
            variable to simulate it being unset.

    Returns:
        The environment mapping.
    """
    env: dict[str, str] = {
        "DC_APP_ID": "Iv1builder123456",
        "DC_WEBHOOK_SECRET": _CANARY_SECRET,
        "DC_PRIVATE_KEY": "-----BEGIN RSA PRIVATE KEY-----\nfake\n-----END RSA PRIVATE KEY-----\n",
        "DC_ENGINE_REPOSITORY": "orrial/design_compare",
        "DC_ENGINE_SHA": "b" * 40,
        "DC_APP_BOT_LOGIN": "orrial-design-compare[bot]",
        "DC_API_BASE_URL": "https://api.github.example",
        "DC_PORT": "8080",
    }
    for name, value in overrides.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def test_a_valid_environment_loads_every_field() -> None:
    """The happy path parses the environment into a typed configuration."""
    config = CONFIG.load(_env())
    assert config.app_id == "Iv1builder123456"
    assert config.engine_repository == "orrial/design_compare"
    assert config.engine_sha == "b" * 40
    assert config.app_bot_login == "orrial-design-compare[bot]"
    assert config.api_base_url == "https://api.github.example"
    assert config.port == 8080


def test_port_and_api_base_url_have_defaults() -> None:
    """The two optional values fall back to GitHub's public API and port 8080."""
    config = CONFIG.load(_env(DC_PORT=None, DC_API_BASE_URL=None))
    assert config.port == 8080
    assert config.api_base_url == "https://api.github.com"


@pytest.mark.parametrize(
    "name",
    ["DC_APP_ID", "DC_WEBHOOK_SECRET", "DC_PRIVATE_KEY", "DC_ENGINE_REPOSITORY", "DC_ENGINE_SHA", "DC_APP_BOT_LOGIN"],
)
def test_a_missing_required_value_fails_startup_naming_it(name: str) -> None:
    """Each required variable is required; the error names the variable."""
    with pytest.raises(CONFIG.ConfigError) as raised:
        CONFIG.load(_env(**{name: None}))
    assert name in str(raised.value)


def test_a_bad_engine_sha_fails_naming_the_format_rule() -> None:
    """The pin must be 40 lowercase hex characters — anything else is refused at startup."""
    for sha in ("b" * 39, "b" * 41, ("B" * 40), "g" * 40, "main"):
        with pytest.raises(CONFIG.ConfigError) as raised:
            CONFIG.load(_env(DC_ENGINE_SHA=sha))
        assert "DC_ENGINE_SHA" in str(raised.value), sha


def test_a_bad_engine_repository_fails_naming_the_format_rule() -> None:
    """The pin's repository must be owner/repo."""
    for repo in ("orrial", "orrial/design_compare/extra", "", "orrial /design_compare"):
        with pytest.raises(CONFIG.ConfigError) as raised:
            CONFIG.load(_env(DC_ENGINE_REPOSITORY=repo))
        assert "DC_ENGINE_REPOSITORY" in str(raised.value), repo


def test_an_empty_bot_login_fails_startup() -> None:
    """The origin gate (R5) needs the app bot login; without it the receiver refuses to start."""
    with pytest.raises(CONFIG.ConfigError) as raised:
        CONFIG.load(_env(DC_APP_BOT_LOGIN=""))
    assert "DC_APP_BOT_LOGIN" in str(raised.value)


def test_error_messages_never_print_values() -> None:
    """A startup failure must not leak the webhook secret into logs."""
    with pytest.raises(CONFIG.ConfigError) as raised:
        CONFIG.load(_env(DC_ENGINE_SHA=None))
    assert _CANARY_SECRET not in str(raised.value)
