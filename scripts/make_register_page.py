"""Generate the one-click registration page from the app manifest.

Reads ``app/manifest.json`` and writes ``register.html``: an HTML form
that POSTs the manifest to GitHub's manifest-flow URL. The JSON payload
is HTML-escaped inside the hidden input's value — raw JSON carries the
double quotes that would terminate the attribute and truncate the
manifest (found in review, DC-23). Generated output; ``register.html``
is gitignored and never committed.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_FILE = ROOT / "app" / "manifest.json"
PAGE_FILE = ROOT / "register.html"

# The organization's address, not the personal one: a private app installs only on the account that owns it.
FORM_URL = "https://github.com/organizations/orrial/settings/apps/new"


def make_page(manifest: dict) -> str:
    """Render the registration form for the given manifest.

    Args:
        manifest: The parsed ``app/manifest.json``.

    Returns:
        The HTML of a one-button form whose hidden ``manifest`` input
        carries the JSON-serialized, HTML-escaped manifest, addressed
        to GitHub's manifest-flow URL.
    """
    # quote=True: the payload sits inside a double-quoted attribute, so
    # its own double quotes must become &quot; or the browser truncates
    # the manifest at the first one.
    payload = html.escape(json.dumps(manifest), quote=True)
    return (
        "<!doctype html>\n"
        f'<form method="post" action="{FORM_URL}">\n'
        f'  <input type="hidden" name="manifest" value="{payload}">\n'
        '  <button type="submit">Create GitHub App</button>\n'
        "</form>\n"
    )


def main() -> int:
    """Write ``register.html`` from the committed manifest.

    Returns:
        0 when the page was written.
    """
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    PAGE_FILE.write_text(make_page(manifest), encoding="utf-8", newline="\n")
    print(f"wrote {PAGE_FILE.relative_to(ROOT)} — open it, click, then follow app/REGISTRATION.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
