"""M1-side bundle mutations for the ingest tests (DC-9 scope note 2).

Each public function takes a ``build_bundle()`` product and returns a
bundle broken in exactly one named way, by decoding the relevant piece
(page raw HTML, outer section JSON, markup string), mutating it, and
re-encoding with the generator's own entry/section helpers. The DC-8
knob list stays closed; everything here was added on the M1 side per
the DC-9 handoff comment. Fixture tooling only — never engine code.
"""

import importlib.util
import json
import re
import sys
import uuid
from pathlib import Path
from types import ModuleType

_TESTS = Path(__file__).resolve().parent


def _load_generator() -> ModuleType:
    """Load the bundle generator module by file path.

    Returns:
        The loaded ``bundle_generator`` module.
    """
    spec = importlib.util.spec_from_file_location("bundle_generator_for_mutations", _TESTS / "bundle_generator.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_BG = _load_generator()

_TITLE_RE = re.compile(r"<title>[^<]*</title>")
_DS_VARS_STYLE_RE = re.compile(r"<style[^>]*data-dc-design-system-vars[^>]*>.*?</style>", re.DOTALL)


def _outer_pairs(html: str) -> list[tuple[str, str]]:
    """Read the outer sections as (name, raw content) pairs in file order.

    Args:
        html: The complete bundled export.

    Returns:
        The section pairs.
    """
    names = re.findall(r'<script type="__bundler/([a-z_]+)">', html)
    pairs = []
    for name in names:
        content = _BG._section(html, name)
        assert content is not None
        pairs.append((name, content))
    return pairs


def _rebuild_outer(pairs: list[tuple[str, str]]) -> str:
    """Reassemble a bundle from outer section pairs, mirroring the generator.

    Args:
        pairs: The (name, content) pairs in emission order.

    Returns:
        The complete bundled HTML.
    """
    body = "".join(f'<script type="__bundler/{name}">{content}</script>' for name, content in pairs)
    return (
        '<!DOCTYPE html>\n<html>\n<head><meta charset="utf-8"></head>\n'
        f'<body style="margin: 0">\n{body}\n</body>\n</html>'
    )


def _page_pairs(raw: str) -> list[tuple[str, str]]:
    """Read one page's sections as (name, raw content) pairs in file order.

    Args:
        raw: The page's decoded HTML shell.

    Returns:
        The section pairs.
    """
    names = re.findall(r'<script type="__bundler/([a-z_]+)">', raw)
    pairs = []
    for name in names:
        content = _BG._section(raw, name)
        assert content is not None
        pairs.append((name, content))
    return pairs


def _rebuild_page(raw: str, pairs: list[tuple[str, str]]) -> str:
    """Reassemble a page shell around mutated section pairs.

    Args:
        raw: The page's original decoded HTML (for its shell head).
        pairs: The (name, content) pairs in emission order.

    Returns:
        The complete page HTML.
    """
    head = raw.split('<script type="__bundler/')[0]
    title_match = _TITLE_RE.search(head)
    title = title_match.group(0) if title_match else ""
    body = "".join(f'<script type="__bundler/{name}">{content}</script>' for name, content in pairs)
    return (
        f"<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n{title}\n</head>\n"
        f'<body style="margin: 0">\n{body}\n</body>\n</html>'
    )


def _decode_page(html: str, index: int) -> str:
    """Decode one page's manifest entry to its raw HTML shell.

    Args:
        html: The complete bundled export.
        index: The page's position in ``page_order``.

    Returns:
        The page's raw HTML.
    """
    manifest = json.loads(_BG._section(html, "manifest"))
    page_order = json.loads(_BG._section(html, "page_order"))
    entry = manifest[page_order[index]]
    blob = __import__("base64").b64decode(entry["data"])
    import gzip

    return gzip.decompress(blob).decode("utf-8")


def _encode_page(html: str, index: int, raw: str) -> str:
    """Re-encode one page's manifest entry from a mutated raw shell.

    Args:
        html: The complete bundled export.
        index: The page's position in ``page_order``.
        raw: The mutated page HTML.

    Returns:
        The complete bundled HTML.
    """
    pairs = _outer_pairs(html)
    rebuilt = []
    for name, content in pairs:
        if name == "manifest":
            manifest = json.loads(content)
            page_order = json.loads(_BG._section(html, "page_order"))
            manifest[page_order[index]] = _BG._entry(raw.encode("utf-8"), "text/html", compressed=True)
            content = json.dumps(manifest)
        rebuilt.append((name, content))
    return _rebuild_outer(rebuilt)


def _mutate_markup(html: str, index: int, mutate) -> str:
    """Apply a mutation to one page's decoded markup string.

    Args:
        html: The complete bundled export.
        index: The page's position in ``page_order``.
        mutate: Callable taking the markup string, returning the mutated one.

    Returns:
        The complete bundled HTML.
    """
    raw = _decode_page(html, index)
    pairs = _page_pairs(raw)
    rebuilt = []
    for name, content in pairs:
        if name == "template":
            markup = json.loads(content)
            content = json.dumps(mutate(markup))
        rebuilt.append((name, content))
    return _encode_page(html, index, _rebuild_page(raw, rebuilt))


def _mutate_page_section(html: str, index: int, name: str, mutate) -> str:
    """Apply a mutation to one page's named section content.

    Args:
        html: The complete bundled export.
        index: The page's position in ``page_order``.
        name: The section name.
        mutate: Callable taking the decoded section (JSON-parsed), returning
            the mutated value.

    Returns:
        The complete bundled HTML.
    """
    raw = _decode_page(html, index)
    pairs = _page_pairs(raw)
    rebuilt = []
    for pair_name, content in pairs:
        if pair_name == name:
            content = json.dumps(mutate(json.loads(content)))
        rebuilt.append((pair_name, content))
    return _encode_page(html, index, _rebuild_page(raw, rebuilt))


def _mutate_outer_manifest_entry(html: str, index: int, mutate) -> str:
    """Apply a mutation to one page's outer manifest entry dict.

    Args:
        html: The complete bundled export.
        index: The page's position in ``page_order``.
        mutate: Callable taking the entry dict, returning the mutated one.

    Returns:
        The complete bundled HTML.
    """
    pairs = _outer_pairs(html)
    rebuilt = []
    for name, content in pairs:
        if name == "manifest":
            manifest = json.loads(content)
            page_order = json.loads(_BG._section(html, "page_order"))
            manifest[page_order[index]] = mutate(manifest[page_order[index]])
            content = json.dumps(manifest)
        rebuilt.append((name, content))
    return _rebuild_outer(rebuilt)


# --- markup mutations -----------------------------------------------------


def flip_heading_byte(html: str) -> str:
    """Flip one byte inside a page's heading value (digest sensitivity).

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: m.replace('heading: "Alpha"', 'heading: "Alphb"'))


def single_segment_hole(html: str) -> str:
    """Swap a dotted lookup for a legal single-segment one (``{{ nav }}``).

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: m.replace("{{ content.detail }}", "{{ nav }}"))


def bare_constant_hole(html: str) -> str:
    """Put ``{{ false }}`` outside any ``hint-placeholder-*`` attribute.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: m.replace("{{ content.detail }}", "{{ false }}"))


def disagreeing_ds_vars(html: str) -> str:
    """Change page one's ds-vars inner text so the pages disagree.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: m.replace(":root { --surface: #f4f4f4; }", ":root { --surface: #000000; }"))


def remove_ds_vars_all(html: str) -> str:
    """Remove the ds-vars style block from every page (absence case).

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    out = html
    for index in range(len(json.loads(_BG._section(out, "page_order")))):
        out = _mutate_markup(out, index, lambda m: _DS_VARS_STYLE_RE.sub("", m, count=1))
    return out


def remove_ds_vars_one(html: str) -> str:
    """Remove the ds-vars block from page one only (disagreement case).

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: _DS_VARS_STYLE_RE.sub("", m, count=1))


def stray_uuid_in_markup(html: str) -> str:
    """Inject an unresolvable UUID attribute into page one's markup.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    orphan = str(uuid.uuid4())
    return _mutate_markup(html, 0, lambda m: m.replace("<x-dc>", f'<x-dc data-orphan="{orphan}">'))


# --- page-structure mutations ----------------------------------------------


def missing_page_order(html: str) -> str:
    """Drop page one's nested ``page_order`` section.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 0)
    pairs = [pair for pair in _page_pairs(raw) if pair[0] != "page_order"]
    return _encode_page(html, 0, _rebuild_page(raw, pairs))


def extra_page_section(html: str) -> str:
    """Inject an unrecorded ``notes`` section into page one.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 0)
    pairs = _page_pairs(raw)
    pairs.append(("notes", "{}"))
    return _encode_page(html, 0, _rebuild_page(raw, pairs))


def populated_page_order(html: str) -> str:
    """Give page one's nested ``page_order`` a non-empty value.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_page_section(html, 0, "page_order", lambda po: ["a"])


def missing_title(html: str) -> str:
    """Remove page one's shell ``<title>`` element.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 0)
    stripped = _TITLE_RE.sub("", raw, count=1)
    return _encode_page(html, 0, stripped)


def retitle(html: str, title: str) -> str:
    """Replace the text of page one's shell ``<title>`` element.

    Args:
        html: The complete bundled export.
        title: The new title text, written exactly as given (entities and all).

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 0)
    retitled = _TITLE_RE.sub(lambda _match: f"<title>{title}</title>", raw, count=1)
    return _encode_page(html, 0, retitled)


def duplicate_title(html: str) -> str:
    """Rename page two to page one's title so two pages share a key.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 1)
    return _encode_page(html, 1, raw.replace("Beta screen", "Alpha screen"))


def non_uuid_nested_key(html: str) -> str:
    """Rename page one's first nested manifest key to a non-UUID string.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """

    def rename(nested: dict) -> dict:
        """Rename the first key, preserving insertion order.

        Args:
            nested: The nested manifest mapping.

        Returns:
            The renamed mapping.
        """
        first = next(iter(nested))
        return {"not-a-uuid" if key == first else key: value for key, value in nested.items()}

    return _mutate_page_section(html, 0, "manifest", rename)


# --- outer-level mutations --------------------------------------------------


def extra_outer_section(html: str) -> str:
    """Inject an unrecorded ``settings`` section into the outer gallery.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    pairs = _outer_pairs(html)
    pairs.append(("settings", "{}"))
    return _rebuild_outer(pairs)


def non_gzip_entry(html: str) -> str:
    """Flip page one's outer entry to uncompressed plain base64 (encoding change).

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    import base64

    def flip(entry: dict) -> dict:
        """Replace the gzipped payload with plain base64 of the raw page.

        Args:
            entry: The outer manifest entry.

        Returns:
            The flipped entry.
        """
        raw = _decode_page(html, 0)
        return {"mime": "text/html", "compressed": False, "data": base64.b64encode(raw.encode("utf-8")).decode("ascii")}

    return _mutate_outer_manifest_entry(html, 0, flip)


def dangling_ext_uuid(html: str) -> str:
    """Point page one's first ext entry at a uuid no nested id satisfies.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    orphan = str(uuid.uuid4())
    return _mutate_page_section(html, 0, "ext_resources", lambda ext: [{**ext[0], "uuid": orphan}] + ext[1:])


def non_uuid_outer_key(html: str) -> str:
    """Rename page one's outer manifest key to a non-UUID string.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    pairs = _outer_pairs(html)
    rebuilt = []
    manifest: dict = {}
    page_order: list = []
    for name, content in pairs:
        if name == "manifest":
            manifest = json.loads(content)
        elif name == "page_order":
            page_order = json.loads(content)
    key = page_order[0]
    rebuilt_manifest = {}
    for existing_key, value in manifest.items():
        rebuilt_manifest["not-a-uuid" if existing_key == key else existing_key] = value
    new_order = ["not-a-uuid" if existing_key == key else existing_key for existing_key in page_order]
    template_text = json.loads(_BG._section(html, "template"))
    new_template = template_text.replace(key, "not-a-uuid")
    for name, content in pairs:
        if name == "manifest":
            rebuilt.append((name, json.dumps(rebuilt_manifest)))
        elif name == "page_order":
            rebuilt.append((name, json.dumps(new_order)))
        elif name == "template":
            rebuilt.append((name, json.dumps(new_template)))
        else:
            rebuilt.append((name, content))
    return _rebuild_outer(rebuilt)


def dropped_page(html: str) -> str:
    """Remove page two from manifest, page_order and gallery template.

    The removal stays internally consistent (as a fresh export of a
    smaller canvas would be), so ingest passes and the refresh check
    reports the removed title.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    pairs = _outer_pairs(html)
    page_order = json.loads(_BG._section(html, "page_order"))
    key = page_order[1]
    title = "Beta screen"
    template_text = json.loads(_BG._section(html, "template"))
    board = f'<div class="board"><h2>{title}</h2><iframe data-page-id="{key}" title="{title}"></iframe></div>'
    rebuilt = []
    for name, content in pairs:
        if name == "manifest":
            remaining = {existing_key: value for existing_key, value in json.loads(content).items() if existing_key != key}
            content = json.dumps(remaining)
        elif name == "page_order":
            content = json.dumps([existing_key for existing_key in json.loads(content) if existing_key != key])
        elif name == "template":
            content = json.dumps(template_text.replace(board, ""))
        rebuilt.append((name, content))
    return _rebuild_outer(rebuilt)


def added_page(html: str) -> str:
    """Append a fresh third page (fresh key and fresh title) to the bundle.

    The addition stays internally consistent (as a fresh export of a
    larger canvas would be), so ingest passes and the refresh check
    reports the added title.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    key, shell = _BG._build_page(title="Gamma screen", heading="Gamma", detail="The gamma screen", screen="gamma")
    pairs = _outer_pairs(html)
    rebuilt = []
    for name, content in pairs:
        if name == "manifest":
            manifest = json.loads(content)
            manifest[key] = _BG._entry(shell.encode("utf-8"), "text/html", compressed=True)
            content = json.dumps(manifest)
        elif name == "page_order":
            page_order = json.loads(content)
            page_order.append(key)
            content = json.dumps(page_order)
        elif name == "template":
            board = f'<div class="board"><h2>Gamma screen</h2><iframe data-page-id="{key}" title="Gamma screen"></iframe></div>'
            content = json.dumps(json.loads(content).replace("</body>", board + "</body>"))
        rebuilt.append((name, content))
    return _rebuild_outer(rebuilt)


# --- review-driven mutations (loud-failure contract paths) ------------------


def non_utf8_payload(html: str) -> str:
    """Replace page one's payload with valid gzip of non-UTF-8 bytes.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    import base64
    import gzip as gzip_mod

    def replace(entry: dict) -> dict:
        """Swap the payload for gzipped non-UTF-8 bytes.

        Args:
            entry: The outer manifest entry.

        Returns:
            The replaced entry.
        """
        entry["data"] = base64.b64encode(gzip_mod.compress(b"\xff\xfe\x00-not-utf-8")).decode("ascii")
        return entry

    return _mutate_outer_manifest_entry(html, 0, replace)


def corrupt_deflate(html: str) -> str:
    """Flip a mid-stream byte of page one's payload, deterministically in the
    zlib error arm.

    A single blind flip lands in ``zlib.error`` only ~85% of builds (the
    rest trip the CRC trailer's ``BadGzipFile`` arm), which would make
    the proving test probabilistic — so the mutation scans offsets after
    the gzip header and keeps the first flip whose decompression raises
    ``zlib.error``, refusing loudly when none does.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    import base64
    import gzip as gzip_mod
    import zlib

    def corrupt(entry: dict) -> dict:
        """Find the flip that lands in the zlib arm.

        Args:
            entry: The outer manifest entry.

        Returns:
            The corrupted entry.

        Raises:
            AssertionError: When no flip in this stream lands in the
                zlib arm (the check would be probabilistic — refuse).
        """
        blob = bytearray(base64.b64decode(entry["data"]))
        for offset in range(12, len(blob) - 8):
            candidate = bytearray(blob)
            candidate[offset] ^= 0xFF
            try:
                gzip_mod.decompress(bytes(candidate))
            except zlib.error:
                entry["data"] = base64.b64encode(bytes(candidate)).decode("ascii")
                return entry
            except (OSError, EOFError):
                continue
        raise AssertionError("corrupt_deflate: no flip lands in the zlib.error arm; the check would be probabilistic")

    return _mutate_outer_manifest_entry(html, 0, corrupt)


def nested_manifest_not_object(html: str) -> str:
    """Make page one's nested manifest decode to an array, not an object.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_page_section(html, 0, "manifest", lambda nested: [])


def duplicate_page_section(html: str) -> str:
    """Emit page one's manifest section twice.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    raw = _decode_page(html, 0)
    pairs = _page_pairs(raw)
    manifest_pair = next(pair for pair in pairs if pair[0] == "manifest")
    pairs.append(manifest_pair)
    return _encode_page(html, 0, _rebuild_page(raw, pairs))


def missing_outer_section(html: str) -> str:
    """Drop the outer ``page_order`` section entirely.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    pairs = [pair for pair in _outer_pairs(html) if pair[0] != "page_order"]
    return _rebuild_outer(pairs)


def duplicate_outer_section(html: str) -> str:
    """Emit the outer ``ext_resources`` section twice.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    pairs = _outer_pairs(html)
    ext_pair = next(pair for pair in pairs if pair[0] == "ext_resources")
    pairs.append(ext_pair)
    return _rebuild_outer(pairs)


def add_second_ds_vars(html: str) -> str:
    """Inject a second ds-vars block into page one's head.

    Args:
        html: The complete bundled export.

    Returns:
        The mutated bundled HTML.
    """
    return _mutate_markup(html, 0, lambda m: m.replace("</head>", '<style data-dc-design-system-vars>:root { --surface: #123456; }</style></head>'))
