"""The M2 render half's Python side: the render manifest and the shared font-pin contract.

The offline renderer (DC-11, R-B1..B3) is TypeScript
(``engine/render.ts``, Playwright) but never unpacks: this module maps a
strict unpack (:mod:`engine.ingest`) plus a page title to the **render
manifest** — the page's shell HTML, its embedded resources with raw
UUIDs, mimes and decoded bytes in nested-manifest order, and its
jsdelivr ext ids — the one unpack-authoritative input the TS renderer
consumes (``python engine/render.py <bundle> <title> <out.json>``). It
also owns the shared URL↔family font-pin contract core: the same
parse-and-judge the engine's contract suite runs on its sample project
is what the private repo (M1b) runs against its real pages, so the pins
cannot drift between the code that serves and the code that verifies.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from engine.ingest import Unpacked

RENDER_MANIFEST_SCHEMA_VERSION = 1

# One @font-face block (no nested braces exist inside one), a font-family
# declaration with its optional quotes, and a url() with its optional
# quotes: the three shapes every pin — source-side and page-side — is
# written in.
FONT_FACE_BLOCK = re.compile(r"@font-face\s*\{[^}]*\}", re.DOTALL)
FONT_FAMILY_DECL = re.compile(r"font-family\s*:\s*(?:\"([^\"]+)\"|'([^']+)'|([^;}]+))")
FONT_URL_DECL = re.compile(r"url\(\s*(?:\"([^\"]+)\"|'([^']+)'|([^)\"'\s]+))\s*\)")

# The Google-Fonts origins the contract pins. Embedded-blob faces (the
# page's own UUID paths) are the serving contract's business, not the
# font source's, so they never pin.
GOOGLE_FONTS_URL = re.compile(r"^https://fonts\.(?:googleapis|gstatic)\.com/")

# A plain file name: no separators, no leading dot, no ``..``, no
# percent-escapes, so the derived ``files/`` path can never leave its
# folder. A leading ``-`` or ``_`` is plain: Google serves such names.
PLAIN_BASENAME = re.compile(r"(?!.*\.\.)[A-Za-z0-9_-][A-Za-z0-9._-]*")

# A quoted string (kept) or a CSS comment (dropped; an unterminated one
# runs to the end). Matching strings too keeps a ``/*`` inside one.
CSS_STRING_OR_COMMENT = re.compile(
    r"(\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')|/\*.*?(?:\*/|\Z)", re.DOTALL
)

# One style element of page markup: only its body is CSS, so only there
# may a ``/*`` start a comment.
STYLE_ELEMENT = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.DOTALL | re.IGNORECASE)


class RenderError(Exception):
    """A loud render-manifest failure: the message names the page and cause."""


def _load_ingest() -> ModuleType:
    """Load the sibling ingest module by file path.

    The repo loads engine scripts by path everywhere (no package import);
    the CLI needs ingest's strict unpack, so it loads the module that
    sits beside this file.

    Returns:
        The loaded ``engine/ingest.py`` module.

    Raises:
        OSError: When the sibling module is missing (an installed engine
            is incomplete).
    """
    path = Path(__file__).resolve().parent / "ingest.py"
    spec = importlib.util.spec_from_file_location("engine_ingest_for_render", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_INGEST = _load_ingest()


def render_manifest(unpacked: Unpacked, title: str) -> dict[str, Any]:
    """Map one unpacked page to its render manifest.

    The manifest is the single input the TS renderer consumes, so it
    carries everything serving needs and nothing normalized: the shell
    exactly as the export carried it, the resources with the raw UUIDs
    the page's own markup references, and the ext URLs the renderer must
    refuse.

    Args:
        unpacked: The strict unpack of the whole bundle.
        title: The page title to manifest.

    Returns:
        The render manifest as a JSON-ready dict.

    Raises:
        RenderError: When no page carries the title (the message names
            the titles the unpack carries).
    """
    # One pass over the small page list; the titles are unique (ingest
    # enforces it), so the first match is the only match.
    page = next((candidate for candidate in unpacked.pages if candidate.title == title), None)
    if page is None:
        known = ", ".join(f"'{candidate.title}'" for candidate in unpacked.pages)
        raise RenderError(f"no page titled '{title}' in the unpack (its pages: {known})")
    return {
        "schema_version": RENDER_MANIFEST_SCHEMA_VERSION,
        "title": page.title,
        "shell_html": page.raw_html,
        "resources": [
            {
                "uuid": resource.uuid,
                "mime": resource.mime,
                "content_base64": base64.b64encode(resource.content).decode("ascii"),
            }
            for resource in page.resources
        ],
        "cdn_urls": [url for url, _placeholder in page.ext_pairs],
    }


def _without_css_comments(css: str) -> str:
    """Drop the comments of a CSS text, leaving its strings alone.

    Args:
        css: CSS text.

    Returns:
        The text with every comment replaced by a space.
    """
    return CSS_STRING_OR_COMMENT.sub(lambda found: found.group(1) or " ", css)


def _face_pins(text: str) -> list[dict[str, str]]:
    """Extract the Google-Fonts (url, family) pairs from comment-free text.

    Args:
        text: Text holding ``@font-face`` rules, its CSS comments already
            dropped.

    Returns:
        One ``{"url", "family"}`` dict per Google-Fonts URL of every rule
        that declares a family; rules without one and non-Google URLs
        (embedded blobs, relative paths) are skipped.
    """
    pins: list[dict[str, str]] = []
    for block in FONT_FACE_BLOCK.findall(text):
        family = FONT_FAMILY_DECL.search(block)
        if family is None:
            continue
        # Exactly one of the alternatives matched; the next non-None
        # group is the value.
        family_value = next(group for group in family.groups() if group is not None).strip()
        for url in FONT_URL_DECL.finditer(block):
            url_value = next(group for group in url.groups() if group is not None).strip()
            if GOOGLE_FONTS_URL.match(url_value):
                pins.append({"url": url_value, "family": family_value})
    return pins


def font_pins(css: str) -> list[dict[str, str]]:
    """Parse the font source's ``fonts.css`` into its URL↔family pins.

    Args:
        css: The font source's ``@font-face`` stylesheet.

    Returns:
        One ``{"url", "family"}`` dict per pinned Google-Fonts URL.
    """
    return _face_pins(_without_css_comments(css))


def page_font_pins(markup: str) -> list[dict[str, str]]:
    """Parse a page's markup into the Google-Fonts faces it references.

    Args:
        markup: The page markup (the faces live in its inline styles).

    Returns:
        One ``{"url", "family"}`` dict per referenced Google-Fonts URL.
    """
    return _face_pins(
        STYLE_ELEMENT.sub(
            lambda found: found.group(1) + _without_css_comments(found.group(2)) + found.group(3), markup
        )
    )


def font_source_problems(
    source_pins: list[dict[str, str]],
    files_dir: Path,
    page_pins: list[dict[str, str]],
) -> list[str]:
    """Judge a font source against the faces the pages reference.

    The shared contract (R-B3, one test in two repos): every Google-Fonts
    URL the pages reference is pinned exactly once with the exact
    family; every pin's woff2 file exists under ``files/<basename>``;
    no two pins share a file name; every file name is a plain name.

    Args:
        source_pins: The font source's pins (``font_pins`` output).
        files_dir: The font source's ``files/`` folder.
        page_pins: The pages' referenced faces (``page_font_pins`` output).

    Returns:
        Every violation once, as a message naming the pin; empty when the
        contract holds.
    """
    problems: list[str] = []
    by_url: dict[str, dict[str, str]] = {}
    by_basename: dict[str, str] = {}
    for pin in source_pins:
        url, family = pin["url"], pin["family"]
        if url in by_url:
            problems.append(
                f"font pin {url} is pinned more than once ('{by_url[url]['family']}' and '{family}'); "
                "keep one @font-face rule per URL"
            )
            continue
        by_url[url] = pin
        # Only the last path segment becomes the file name, so mid-URL
        # dots cannot traverse; a dangerous segment is a rejected *name*.
        basename = url.rstrip("/").rsplit("/", 1)[-1]
        if PLAIN_BASENAME.fullmatch(basename) is None:
            problems.append(f"font pin {url}'s file name '{basename}' is not a plain name; it cannot sit under files/")
            continue
        if basename in by_basename:
            problems.append(
                f"font pins {by_basename[basename]} and {url} share the file name '{basename}'; "
                "one file cannot answer two faces"
            )
        else:
            by_basename[basename] = url
        if not (files_dir / basename).is_file():
            problems.append(f"font pin {url}'s file files/{basename} does not exist in the font source")
    for pin in page_pins:
        url, family = pin["url"], pin["family"]
        hit = by_url.get(url)
        if hit is None:
            problems.append(
                f"the pages' face asks {url} but no font pin answers it — record it in the font source (family '{family}')"
            )
        elif hit["family"] != family:
            problems.append(f"font pin {url} says family '{hit['family']}' but the pages' face says '{family}'")
    # Many pages ask for the same face; one fault is one message.
    return list(dict.fromkeys(problems))


def main(argv: list[str] | None = None) -> int:
    """Run the render-manifest CLI.

    The TypeScript side's spawn surface: one command unpacks a bundle and
    writes one page's render manifest for the renderer to consume.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        The process exit code: 0 on success, 1 on any ingest, render or
        IO failure (the cause on stderr, ingest-CLI style).
    """
    parser = argparse.ArgumentParser(
        prog="render",
        description="Write one page's render manifest for the offline renderer.",
    )
    parser.add_argument("bundle", help="the bundled single-file export")
    parser.add_argument("title", help="the page title to manifest")
    parser.add_argument("out", help="the render manifest JSON file to write")
    args = parser.parse_args(argv)
    try:
        html = Path(args.bundle).read_text(encoding="utf-8")
        unpacked = _INGEST.ingest(html, source=args.bundle)
        manifest = render_manifest(unpacked, args.title)
        Path(args.out).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return 0
    except (RenderError, _INGEST.IngestError, OSError, ValueError) as exc:
        print(f"render failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
