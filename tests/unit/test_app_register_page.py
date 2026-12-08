"""Unit tests for the manifest-flow registration page generator (DC-23).

The registration page is the one button the operator clicks; its hidden
``manifest`` input must survive the HTML form round-trip byte for byte.
A raw JSON payload carries double quotes that would terminate the value
attribute and truncate the manifest (found in review, DC-23), so the
generator must HTML-escape the payload — this suite proves the
round-trip through a real HTML parser.
"""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from scripts.make_register_page import FORM_URL, make_page

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_FILE = ROOT / "app" / "manifest.json"


class _FormReader(HTMLParser):
    """Capture the action URL and the hidden inputs a form posts."""

    def __init__(self) -> None:
        """Start with no action and no captured fields."""
        super().__init__()
        self.action: str | None = None
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record the form's action and every named input's value."""
        plain = {k: v for k, v in attrs}
        if tag == "form":
            self.action = plain.get("action")
        if tag == "input" and plain.get("type") == "hidden":
            self.fields[plain.get("name", "")] = plain.get("value") or ""


def _manifest() -> dict[str, Any]:
    """Load the committed manifest, the input the page is built from."""
    return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))


def test_the_registration_page_posts_the_manifest_unchanged() -> None:
    """The form's hidden input carries the exact manifest, not a truncation."""
    reader = _FormReader()
    reader.feed(make_page(_manifest()))
    assert reader.action == FORM_URL
    assert json.loads(reader.fields["manifest"]) == _manifest()


def test_the_registration_page_registers_under_the_repository_owners_organization() -> None:
    """A private app installs only on its owner, so the organization must own it."""
    organization = _manifest()["url"].removeprefix("https://github.com/").split("/")[0]
    assert FORM_URL == f"https://github.com/organizations/{organization}/settings/apps/new"
