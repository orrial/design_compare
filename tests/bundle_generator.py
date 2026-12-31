"""Synthetic bundled-single-file-export generator for the engine's tests.

Builds a valid minimal two-page bundle in the recorded real export's layout
(DC-8, M0): an outer gallery of ``manifest``/``ext_resources``/
``page_order``/``template`` sections, each page itself a nested bundle of
``template``/``manifest``/``page_order``/``ext_resources``. Every build
regenerates all UUIDs, so the tests can prove the digest-equality property
(raw bytes never repeat, UUID-masked content always matches) without any
real export in the repo (R-I1). One corruption knob per ingest-failure
contract (R-A4) breaks the first page in exactly one recorded way.

This module is fixture tooling for tests, not engine code: the reference
unpacker at the bottom mirrors the normalization prototype's parsing so
tests can inspect what was built; M1's ingest module replaces it.
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

# The outer and per-page section names, in the order the real export
# writes them (per-page order probed 2026-11-25: manifest first, template
# last); the generator must reproduce this file layout exactly.
_OUTER_SECTION_ORDER = ("manifest", "ext_resources", "page_order", "template")
_PAGE_SECTION_ORDER = ("manifest", "ext_resources", "page_order", "template")

# The recorded network fetches a page lists in ext_resources (public CDN
# URLs, exactly the ones the offline renderer will be pinned to).
_EXT_RESOURCES = (
    "https://cdn.jsdelivr.net/npm/react@18.3.1/umd/react.production.min.js",
    "https://cdn.jsdelivr.net/npm/react-dom@18.3.1/umd/react-dom.production.min.js",
)

# The DC markup a page carries inside its nested template. Real markup has
# no ids/classes, uses structural tags, {{ }} dotted lookups and
# hint-placeholder-* constants; it references its nested manifest UUIDs
# (the font via the design-system vars style, the runtime via the script
# tag), which is what makes UUID masking meaningful per page. % formatting
# keeps every brace literal.
_PAGE_MARKUP = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>%(title)s</title>
<style data-dc-design-system-vars data-asset="%(font_id)s">:root { --surface: #f4f4f4; }</style>
</head>
<body>
<x-dc>
  <helmet data-dc-atomics>
    <style>@font-face { font-family: "Schibsted Grotesk"; src: url("https://fonts.gstatic.com/s/schibstedgrotesk/v1/example-Regular.woff2") format("woff2"); }</style>
  </helmet>
  <main style="padding: 16px">
    %(main)s
  </main>
  <script type="text/x-dc" data-dc-script data-runtime="%(runtime_id)s" data-props='{"screen": "%(screen)s"}'>
    class Component extends DCLogic {
      state = { screen: "%(screen)s" };
      renderVals() {
        return { content: { heading: "%(heading)s", detail: "%(detail)s" } };
      }
    }
  </script>
</x-dc>
</body>
</html>"""

# What a page's <main> holds unless a PageSpec gives its own (the holes the
# real runtime fills; the probe prints them as they are).
_DEFAULT_MAIN = """<h1 style="font-size: 24px">{{ content.heading }}</h1>
    <sc-if hint-placeholder-hidden="{{ false }}">
      <p style="font-size: 14px">{{ content.detail }}</p>
    </sc-if>
    <sc-for hint-placeholder-empty="{{ true }}"></sc-for>"""

# The HTML shell around a page's bundler sections; the real export wraps
# its sections in the same minimal doctype/head/title/body shape.
_PAGE_SHELL = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>%(title)s</title>
</head>
<body style="margin: 0">
%(sections)s
</body>
</html>"""

# The executable probe the render knob appends to both pages' shells
# (M2, DC-11). It boots like the real DC runtime — decodes the nested
# template (a JSON string in the page's own bundler sections) and mounts
# it, so the markup's elements become live DOM and its references become
# requests — then probes the serving contract: fetches the page's
# runtime and font UUIDs origin-relative (reading the ids off the
# mounted markup's attributes, never literals) and puts the fixture face
# on the heading so Chromium's lazy font loader actually fetches the
# pinned Google-Fonts URL. Ingest hazards kept clear on purpose: no
# ``{{`` hole, no second ds-vars style block, no literal bundler script
# tag — the probe pages must stay valid ingests. The mount carries the
# real runtime's ``#dc-root`` id and a sample banner a screen map's
# ``prepare`` can hide (M3b, DC-13): the probe build is the one the
# engine commits and measures.
_RENDER_PROBE = """<script type="text/javascript" data-dc-render-probe>
(function () {
  var section = function (name) {
    var tag = document.querySelector('script[type="__bundler/' + name + '"]');
    return tag ? JSON.parse(tag.textContent.trim()) : null;
  };
  var mount = document.createElement('div');
  mount.id = 'dc-root';
  document.body.appendChild(mount);
  var markup = section('template');
  var banner = '<div class="sample-banner">Sample data</div>';
  if (markup) mount.innerHTML = banner + markup;
  var runtime = mount.querySelector('[data-runtime]');
  var font = mount.querySelector('[data-dc-design-system-vars]');
  fetch('/' + runtime.getAttribute('data-runtime'));
  fetch('/' + font.getAttribute('data-asset'));
  var heading = mount.querySelector('h1');
  if (heading) heading.style.fontFamily = '"Schibsted Grotesk"';
})();
</script>"""


@dataclass(frozen=True)
class PageSpec:
    """What one page of a built bundle holds (DC-33, the campaign's projects).

    Attributes:
        title: The page title (the stable map key).
        main: The markup inside the page's ``<main>``; ``None`` keeps the
            default heading and detail holes.
        heading: The heading text the default markup's lookup resolves to;
            the title when ``None``.
        detail: The detail text the default markup's lookup resolves to;
            ``"The <title>"`` when ``None``.
        screen: The screen name in the markup's state and props; the
            lower-cased, dash-joined title when ``None``.
        label: The page's name on the outer gallery (its ``<iframe title>``);
            the title when ``None``. Real exports use a shorter one (DC-49).
    """

    title: str
    main: str | None = None
    heading: str | None = None
    detail: str | None = None
    screen: str | None = None
    label: str | None = None


# The two pages a build holds when it is given no PageSpecs (DC-8's fixture).
_DEFAULT_PAGES = (
    PageSpec(title="Alpha screen", heading="Alpha", detail="The alpha screen", screen="alpha"),
    PageSpec(title="Beta screen", heading="Beta", detail="The beta screen", screen="beta"),
)


@dataclass
class Page:
    """One decoded bundle page and its nested bundle sections.

    Attributes:
        title: The page title (the stable map key).
        markup: The nested template's decoded DC markup, or the raw page
            HTML when the nested template section is absent (the same
            fallback the normalization prototype used).
        manifest: The nested manifest (UUID to resource entry).
        ext_resources: The nested network fetch list.
        raw_html: The page HTML exactly as the outer manifest carried it.
    """

    title: str
    markup: str
    manifest: dict[str, dict[str, Any]]
    ext_resources: list[dict[str, str]]
    raw_html: str


@dataclass
class UnpackedBundle:
    """The unpack of a bundled export's outer gallery.

    Attributes:
        outer_template: The decoded gallery template (viewer shell).
        page_order: The manifest keys in their recorded order.
        pages: The decoded pages, keyed by title.
        ext_resources: The outer network fetch list (empty in every
            recorded export).
        _by_key: The pages keyed by manifest key, backing ``page_for_key``.
    """

    outer_template: str
    page_order: list[str]
    pages: dict[str, Page]
    ext_resources: list[dict[str, str]]
    _by_key: dict[str, Page]

    def page_for_key(self, key: str) -> Page:
        """Return the page a manifest key unpacks to.

        Args:
            key: The outer manifest key (a UUID string).

        Returns:
            The decoded page.
        """
        return self._by_key[key]


def build_bundle(
    *,
    pages: Sequence[PageSpec] | None = None,
    bad_hole: bool = False,
    missing_nested_template: bool = False,
    unexpected_mime: bool = False,
    truncated_gzip: bool = False,
    render_probe: bool = False,
    titles: tuple[str, str] = ("Alpha screen", "Beta screen"),
) -> str:
    """Build a valid minimal two-page bundle, optionally corrupted.

    Every call generates fresh UUIDs for the page keys, the page order and
    every nested resource, so two builds never share bytes but always
    match after UUID masking — the property the design digest pins.

    Args:
        pages: The pages to build, in order; the two default pages when
            omitted. The corruption knobs below break the first page only.
        bad_hole: Put a non-dotted ``{{ a + b }}`` hole into page one's
            markup (R-A4's named breakage; the dotted lookups and the
            ``hint-placeholder-*`` constants stay legal).
        missing_nested_template: Remove page one's nested ``template``
            section (page two's stays).
        unexpected_mime: Add a nested manifest entry whose mime is outside
            the recorded set (page one only).
        truncated_gzip: Cut page one's outer manifest ``data`` mid-stream
            so gzip decompression fails (page two's stays decodable).
        render_probe: Append the executable render probe to both pages'
            shells (M2's recorded-network fixture; the pages must stay
            valid ingests).
        titles: The two pages' titles, for a project whose map names screens
            other than the generator's (DC-30: the map contract holds every
            screen title to the design digest).

    Returns:
        The complete bundled single-file export as an HTML string.
    """
    specs = _DEFAULT_PAGES if pages is None else tuple(pages)
    # ``titles`` retitles the default pages only (DC-30's map-contract
    # fixtures); a caller handing PageSpecs names its own titles there.
    if pages is None:
        specs = tuple(replace(spec, title=title) for spec, title in zip(specs, titles))
    built = [
        _build_page(
            title=spec.title,
            heading=spec.heading if spec.heading is not None else spec.title,
            detail=spec.detail if spec.detail is not None else f"The {spec.title}",
            screen=spec.screen if spec.screen is not None else spec.title.lower().replace(" ", "-"),
            main=spec.main,
            # The knobs break the first page only; the others stay clean.
            bad_hole=bad_hole and index == 0,
            missing_nested_template=missing_nested_template and index == 0,
            unexpected_mime=unexpected_mime and index == 0,
            render_probe=render_probe,
        )
        for index, spec in enumerate(specs)
    ]

    # Assemble the outer gallery in the recorded file order: the manifest
    # maps fresh page keys to the gzipped pages, the template is the JSON
    # string of a viewer shell whose boards reference those same keys.
    manifest: dict[str, dict[str, Any]] = {}
    boards = []
    for spec, (page_key, shell) in zip(specs, built):
        manifest[page_key] = _entry(shell.encode("utf-8"), "text/html", compressed=True)
        title = spec.label or re.search(r"<title>([^<]*)</title>", shell).group(1)
        boards.append(
            f'<div class="board"><h2>{title}</h2>'
            f'<iframe data-page-id="{page_key}" title="{title}"></iframe></div>'
        )
    if truncated_gzip:
        first_key = next(iter(manifest))
        manifest[first_key]["data"] = manifest[first_key]["data"][: (len(manifest[first_key]["data"]) // 2 // 4) * 4]
    outer_template = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        "<title>Fixture canvas</title></head>"
        '<body class="board-gallery">{}</body></html>'.format("".join(boards))
    )
    sections = {
        "manifest": json.dumps(manifest),
        "ext_resources": json.dumps([]),
        "page_order": json.dumps(list(manifest)),
        "template": json.dumps(outer_template),
    }
    body = "".join(
        f'<script type="__bundler/{name}">{sections[name]}</script>'
        for name in _OUTER_SECTION_ORDER
    )
    return (
        "<!DOCTYPE html>\n<html>\n<head><meta charset=\"utf-8\"></head>\n"
        f"<body style=\"margin: 0\">\n{body}\n</body>\n</html>"
    )


def unpack_bundle(html: str) -> UnpackedBundle:
    """Parse a bundled export the way the normalization prototype did.

    Lenient on purpose, like the prototype: a missing per-page section
    falls back (empty manifest, raw HTML as markup) so tests can unpack
    knobbed bundles; decode errors (a truncated gzip stream) propagate.

    Args:
        html: The complete bundled single-file export.

    Returns:
        The unpacked outer gallery and its decoded pages.
    """
    manifest = json.loads(_section(html, "manifest"))

    # Decode every page, key it by its recorded title, and split out the
    # nested template/manifest/ext_resources the way ingest will see them.
    by_key: dict[str, Page] = {}
    for page_key, entry in manifest.items():
        blob = base64.b64decode(entry["data"])
        raw = gzip.decompress(blob).decode("utf-8") if entry.get("compressed") else blob.decode("utf-8")
        title = re.search(r"<title>([^<]*)</title>", raw).group(1)
        template = _section(raw, "template")
        by_key[page_key] = Page(
            title=title,
            markup=json.loads(template) if template else raw,
            manifest=json.loads(_section(raw, "manifest")) if _section(raw, "manifest") else {},
            ext_resources=json.loads(_section(raw, "ext_resources")) if _section(raw, "ext_resources") else [],
            raw_html=raw,
        )
    template = _section(html, "template")
    return UnpackedBundle(
        outer_template=json.loads(template) if template else "",
        page_order=json.loads(_section(html, "page_order")),
        pages={page.title: page for page in by_key.values()},
        ext_resources=json.loads(_section(html, "ext_resources")),
        _by_key=by_key,
    )


def _build_page(
    *,
    title: str,
    heading: str,
    detail: str,
    screen: str,
    main: str | None = None,
    bad_hole: bool = False,
    missing_nested_template: bool = False,
    unexpected_mime: bool = False,
    render_probe: bool = False,
) -> tuple[str, str]:
    """Build one page's HTML shell and its outer manifest key.

    Args:
        title: The page title (the stable map key).
        heading: The heading text the markup's lookup resolves to.
        detail: The detail text the markup's lookup resolves to.
        screen: The screen name in the markup's state and props.
        main: The markup inside ``<main>``; the default holes when ``None``.
        bad_hole: Replace the dotted detail lookup with a non-dotted hole.
        missing_nested_template: Omit the nested ``template`` section.
        unexpected_mime: Add a nested entry with an unrecorded mime.
        render_probe: Append the executable render probe to the page shell.

    Returns:
        The (manifest key, page HTML) pair.
    """
    runtime_id, font_id = str(uuid.uuid4()), str(uuid.uuid4())
    markup = _PAGE_MARKUP % {
        "title": title,
        "heading": heading,
        "detail": detail,
        "screen": screen,
        "main": _DEFAULT_MAIN if main is None else main,
        "runtime_id": runtime_id,
        "font_id": font_id,
    }

    # The bad-hole knob breaks exactly one lookup: the detail hole becomes
    # a non-dotted expression, the shape R-A4 says ingest must reject.
    if bad_hole:
        markup = markup.replace("{{ content.detail }}", "{{ a + b }}")

    # Nested resources: one runtime script (gzipped, like the real ones)
    # and one embedded font (already compressed, stored plain), both under
    # fresh UUIDs, referenced from the markup above.
    nested: dict[str, dict[str, Any]] = {
        runtime_id: _entry(
            b"/* synthetic design runtime for tests */\nDCRuntime.register(%s);\n"
            % json.dumps(screen).encode("utf-8"),
            "text/javascript",
            compressed=True,
        ),
        font_id: _entry(b"wOF2" + b"\x00" * 32, "font/woff2", compressed=False),
    }
    if unexpected_mime:
        nested[str(uuid.uuid4())] = _entry(b"\x89PNG-synthetic", "image/png", compressed=False)
    # Provenance mappings (DC-18 amendment, verified against the real
    # export): each ext entry maps a network URL to the id of the embedded
    # resource that answers it — both jsdelivr URLs to the runtime entry.
    ext = [{"id": url, "uuid": runtime_id} for url in _EXT_RESOURCES]
    # The probe build's pages are SERVED as documents: the browser's HTML
    # parser would close the template section's script element at the
    # first literal ``</script>`` inside the JSON string (the markup's
    # own DCLogic closer), so every close tag is JSON-escaped — ``\/``
    # decodes to ``/`` and ingest reads the markup byte-identically.
    template_json = json.dumps(markup)
    if render_probe:
        template_json = template_json.replace("</", "<\\/")
    page_sections = {
        "template": template_json,
        "manifest": json.dumps(nested),
        "page_order": json.dumps([]),
        "ext_resources": json.dumps(ext),
    }
    if missing_nested_template:
        del page_sections["template"]
    body = "".join(
        f'<script type="__bundler/{name}">{page_sections[name]}</script>'
        for name in _PAGE_SECTION_ORDER
        if name in page_sections
    )
    # The render-probe knob appends an executable script to the SHELL
    # (never the markup): the probe is the page's only executable code,
    # so it must sit in the served DOM beside the bundler sections — the
    # markup itself travels as a JSON string and mounts only when the
    # probe boots it. The probe reads whatever ids the markup ended up
    # carrying.
    shell = _PAGE_SHELL % {"title": title, "sections": body}
    if render_probe:
        shell = shell.replace("</body>", _RENDER_PROBE + "</body>")
    return str(uuid.uuid4()), shell


def _entry(payload: bytes, mime: str, *, compressed: bool) -> dict[str, Any]:
    """Encode one manifest entry.

    Args:
        payload: The entry's content bytes.
        mime: The entry's recorded mime type.
        compressed: Whether the payload is gzipped before base64.

    Returns:
        The manifest entry (mime, compressed, data).
    """
    blob = gzip.compress(payload) if compressed else payload
    return {"mime": mime, "compressed": compressed, "data": base64.b64encode(blob).decode("ascii")}


def _section(html: str, name: str) -> str | None:
    """Read one __bundler section's text content.

    A template section needs its own scan: its content is a JSON string
    that itself contains ``</script>`` (the markup's DCLogic block), so a
    non-greedy scan to the first closing tag would stop inside the string
    — the prototype's quoted-string regex is the proven way to read it.

    Args:
        html: The raw bundled HTML text.
        name: The section type name.

    Returns:
        The stripped section content, or None when the section is absent.
    """
    if name == "template":
        match = re.search(
            r'<script type="__bundler/template">\s*("(?:[^"\\]|\\.)*")\s*</script>',
            html,
            re.DOTALL,
        )
        return match.group(1).strip() if match else None
    pattern = rf'<script type="__bundler/{re.escape(name)}">\s*(.*?)\s*</script>'
    match = re.search(pattern, html, re.DOTALL)
    return match.group(1).strip() if match else None
