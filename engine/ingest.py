"""Ingest for bundled design exports: unpack, normalize, digest, refresh.

The engine's first runtime module (M1, DC-9). It unpacks a bundled
single-file export strictly per the recorded contract (R-A1, R-A4),
normalizes every UUID to a stable positional placeholder (R-A2),
produces the design digest (R-A3), reports the design-system token
source's presence (R-A5), and compares recorded refresh manifests
against current digests — flag-only, never a pipeline failure. Every
contract violation raises :class:`IngestError` naming the file, page
or section and the cause. The task spec is
``.requirements/20261125T192327Z_m1_ingest/REQUIREMENTS.md``; the
design narrative lives in ``docs/SYSTEM_DESIGN-design-compare.md``
(To-Be section, M1 paragraphs).

Run as a script::

    python engine/ingest.py digest <bundle.html>
    python engine/ingest.py check <bundle.html> --manifest manifest.json
    python engine/ingest.py record <bundle.html> --manifest manifest.json --date 2026-11-25
"""

import argparse
import base64
import binascii
import gzip
import hashlib
import json
import re
import sys
import unicodedata
import zlib
from dataclasses import dataclass
from datetime import date
from html import unescape
from pathlib import Path

UUID_SHAPE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# The recorded bundle contract (probed against both real exports,
# 2026-11-25). The outer gallery carries these sections, in file order;
# each page carries the same four sections as a set (the real per-page
# file order happens to match, but the contract is a set contract).
OUTER_SECTIONS = ("manifest", "ext_resources", "page_order", "template")
PAGE_SECTIONS = frozenset(OUTER_SECTIONS)

# Compression is pinned per recorded mime: the DC-9 scope note's
# non-gzip breakage (flip ``compressed`` with plain base64) decodes
# cleanly to identical bytes, so only the recorded pin catches it.
RECORDED_PAGE_MIME = "text/html"
RECORDED_NESTED_MIMES = ("text/javascript", "font/woff2")
COMPRESSION_PINS = {"text/html": True, "text/javascript": True, "font/woff2": False}

# Hole grammar (R-A4 as amended, probe 2026-11-25): identifier paths —
# single names or dot-separated — are legal anywhere in markup; the
# bare constants are legal only inside hint-placeholder-* attributes.
HOLE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
IDENT_PATH = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")
HINT_ATTR = re.compile(r'hint-placeholder-[A-Za-z0-9_-]+="[^"]*"')
BARE_CONSTANT = frozenset({"true", "false"})

# Token-source detection (R-A5, DC-18): presence of the style block's
# attribute, parsed order-insensitively; the compared content is the
# inner text only.
DS_VARS_BLOCK = re.compile(r"<style\b[^>]*\bdata-dc-design-system-vars\b[^>]*>(.*?)</style>", re.DOTALL)

TITLE = re.compile(r"<title>([^<]*)</title>")
TEMPLATE_SECTION = re.compile(r'<script type="__bundler/template">\s*("(?:[^"\\]|\\.)*")\s*</script>', re.DOTALL)
SECTION_OPEN = re.compile(r'<script type="__bundler/([a-z_]+)">')

MANIFEST_SCHEMA_VERSION = 1


class IngestError(Exception):
    """A loud ingest failure: the message names file, page/section and cause."""


@dataclass
class Resource:
    """One embedded resource, keyed by its normalized placeholder.

    Attributes:
        placeholder: The stable positional placeholder (``dc-res-N-K``).
        mime: The entry's recorded mime type.
        content: The decoded payload bytes (compression undone).
        uuid: The raw manifest key (a UUID string) the page's own markup
            references — the renderer serves the blob under it; it never
            reaches any normalized text or the digest.
    """

    placeholder: str
    mime: str
    content: bytes
    uuid: str


@dataclass
class Page:
    """One unpacked, normalized page of the design.

    Attributes:
        title: The page shell's ``<title>`` text with its HTML entities decoded
            (the stable map key).
        markup: The decoded nested-template markup, UUIDs still raw.
        normalized_markup: The markup with every UUID masked.
        raw_html: The page's decoded shell HTML with its bundler sections
            embedded, exactly as the outer manifest carried it — the
            renderer serves it as the page document; it never reaches any
            normalized text or the digest.
        resources: The page's embedded resources in nested-manifest order.
        ext_pairs: The normalized provenance pairs (URL, placeholder).
        ds_vars: The ds-vars style block's inner text, or ``None``.
    """

    title: str
    markup: str
    normalized_markup: str
    raw_html: str
    resources: list[Resource]
    ext_pairs: list[tuple[str, str]]
    ds_vars: str | None


@dataclass
class Unpacked:
    """The strict unpack of one bundle.

    Attributes:
        pages: The pages in ``page_order`` order.
        tokens_present: Whether the pages carry a ds-vars token source.
        normalized_outer_template: The gallery template with page keys masked.
    """

    pages: list[Page]
    tokens_present: bool
    normalized_outer_template: str


@dataclass
class RefreshReport:
    """The outcome of comparing a recorded manifest against a digest.

    Attributes:
        changed: Titles whose digest entries differ.
        added: Titles present now but not in the manifest.
        removed: Titles recorded but absent now.
    """

    changed: list[str]
    added: list[str]
    removed: list[str]

    @property
    def flagged(self) -> bool:
        """Whether the design changed at all (digest differences are flags).

        Returns:
            True when any page changed, was added or was removed.
        """
        return bool(self.changed or self.added or self.removed)

    def lines(self) -> list[str]:
        """Render the report as human-readable lines.

        Returns:
            One line per fact: the verdict, then the affected titles.
        """
        if not self.flagged:
            return ["design unchanged"]
        out = ["design refreshed — review the findings"]
        if self.changed:
            out.append("changed pages: " + ", ".join(self.changed))
        if self.added:
            out.append("added pages: " + ", ".join(self.added))
        if self.removed:
            out.append("removed pages: " + ", ".join(self.removed))
        return out


def _fail(source: str, where: str, cause: str) -> IngestError:
    """Build the one loud failure this module ever raises.

    Args:
        source: The bundle file label (path when run via the CLI).
        where: The page, section or manifest the failure belongs to.
        cause: What exactly violated the contract.

    Returns:
        The exception to raise.
    """
    return IngestError(f"{source}: {where}: {cause}")


def _read_title(written: str, source: str, where: str) -> str:
    """Read a page shell's ``<title>`` text as the text a reader sees.

    The judge's title character rule is repeated here rather than imported:
    this is the engine's bottom module, and a title is printed by ``check``
    and the readers before the judge ever sees it. A shared case list in the
    tests keeps the two rules equal.

    Args:
        written: The element's raw text, HTML entities and all.
        source: The bundle file label.
        where: The page the title belongs to.

    Returns:
        The title with its entities decoded once.

    Raises:
        IngestError: When the title holds an invisible character, ``<`` or ``>``.
    """
    title = unescape(written)
    # Categories C* are control, format, private-use and unassigned; Zl and Zp break lines.
    hidden = any(unicodedata.category(c).startswith("C") or unicodedata.category(c) in ("Zl", "Zp") for c in title)
    if hidden or {"<", ">"} & set(title):
        # repr escapes the invisible characters, so naming the title here is safe to print.
        raise _fail(source, where, f"the page title {title!r} holds an invisible character, '<' or '>'")
    return title


def _read_section(html: str, name: str, source: str) -> str:
    """Read one ``__bundler`` section's raw text content.

    A template section needs its own scan: its content is a JSON string
    that itself contains ``</script>`` (the markup's DCLogic block), so
    a non-greedy scan to the first closing tag would stop inside the
    string — the prototype's quoted-string regex is the proven way.

    Args:
        html: The complete bundled HTML text.
        name: The section type name.
        source: The bundle file label for error messages.

    Returns:
        The stripped section content.

    Raises:
        IngestError: When the section is absent.
    """
    if name == "template":
        match = TEMPLATE_SECTION.search(html)
    else:
        match = re.search(
            rf'<script type="__bundler/{re.escape(name)}">\s*(.*?)\s*</script>', html, re.DOTALL
        )
    if match is None:
        raise _fail(source, "structural", f"missing outer section '{name}'")
    return match.group(1).strip()


def _json_section(html: str, name: str, source: str) -> object:
    """Read one outer section and JSON-decode it.

    Args:
        html: The complete bundled HTML text.
        name: The section type name.
        source: The bundle file label for error messages.

    Returns:
        The decoded JSON value.

    Raises:
        IngestError: When the section is absent or not valid JSON.
    """
    text = _read_section(html, name, source)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _fail(source, f"outer section '{name}'", f"not valid JSON: {exc}") from exc


def _decode_payload(entry: dict, source: str, where: str) -> bytes:
    """Decode one manifest entry's payload (base64, gzip where pinned).

    Args:
        entry: The manifest entry (mime, compressed, data).
        source: The bundle file label for error messages.
        where: The page or key the entry belongs to.

    Returns:
        The decoded content bytes.

    Raises:
        IngestError: On any base64 or gzip failure (the R-A4 encoding
            change class).
    """
    try:
        blob = base64.b64decode(entry["data"], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _fail(source, where, f"payload is not valid base64: {exc}") from exc
    if entry["compressed"]:
        try:
            blob = gzip.decompress(blob)
        except (OSError, EOFError, zlib.error) as exc:
            raise _fail(source, where, f"payload does not decompress as gzip: {exc}") from exc
    return blob


def _check_entry(entry: object, source: str, where: str, mime_set: tuple[str, ...]) -> None:
    """Validate one manifest entry against the recorded contract.

    Checks the exact field set, the recorded mime set and the per-mime
    compression pin (the R-A4 encoding-change class).

    Args:
        entry: The raw manifest entry value.
        source: The bundle file label for error messages.
        where: The page or key the entry belongs to.
        mime_set: The mimes this manifest level records.

    Raises:
        IngestError: On any contract violation.
    """
    if not isinstance(entry, dict) or set(entry) != {"mime", "compressed", "data"}:
        raise _fail(source, where, f"manifest entry fields {sorted(entry) if isinstance(entry, dict) else type(entry).__name__} are not exactly [compressed, data, mime]")
    mime = entry["mime"]
    if mime not in mime_set:
        raise _fail(source, where, f"unexpected mime '{mime}' (recorded: {', '.join(mime_set)})")
    if entry["compressed"] is not COMPRESSION_PINS[mime]:
        expected = "compressed" if COMPRESSION_PINS[mime] else "uncompressed"
        raise _fail(source, where, f"encoding change: recorded contract pins this mime {expected}, entry says compressed={entry['compressed']}")
    if not isinstance(entry["data"], str):
        raise _fail(source, where, "payload 'data' is not a base64 string")


def _check_holes(markup: str, source: str, title: str) -> None:
    """Validate every ``{{ }}`` hole in a page's markup (R-A4 as amended).

    Identifier paths are legal anywhere; the bare constants only inside
    ``hint-placeholder-*`` attribute values.

    Args:
        markup: The decoded nested-template markup.
        source: The bundle file label for error messages.
        title: The page title for error messages.

    Raises:
        IngestError: Naming the page and the offending hole.
    """
    hint_spans = [(m.start(), m.end()) for m in HINT_ATTR.finditer(markup)]
    for hole in HOLE.finditer(markup):
        body = hole.group(1).strip()
        in_hint = any(start <= hole.start() < end for start, end in hint_spans)
        if in_hint:
            if body not in BARE_CONSTANT:
                raise _fail(source, f"page '{title}'", f"non-constant hole {hole.group(0)!r} inside a hint-placeholder attribute (only true/false allowed there)")
        elif body in BARE_CONSTANT:
            raise _fail(source, f"page '{title}'", f"bare constant {hole.group(0)!r} outside a hint-placeholder attribute")
        elif not IDENT_PATH.fullmatch(body):
            raise _fail(source, f"page '{title}'", f"non-lookup hole {hole.group(0)!r} (identifier paths only)")


def _mask(text: str, mapping: dict[str, str], where: str) -> str:
    """Replace every known UUID with its placeholder, then prove none survive.

    Args:
        text: The raw text (markup or outer template).
        mapping: The UUID → placeholder assignment.
        where: The text's location for error messages.

    Returns:
        The normalized text.

    Raises:
        IngestError: When a UUID-shaped token survives the substitution
            (it would silently poison the digest).
    """
    for raw_uuid, placeholder in mapping.items():
        text = text.replace(raw_uuid, placeholder)
    survivor = UUID_SHAPE.search(text)
    if survivor is not None:
        raise IngestError(f"{where}: unmasked UUID {survivor.group(0)} survives normalization")
    return text


def ingest(html: str, *, source: str = "<bundle>") -> Unpacked:
    """Unpack a bundled export strictly and normalize its UUIDs.

    Enforces the recorded contract exactly (R-A1, R-A4): outer and
    per-page section sets, entry shapes, per-mime compression pins,
    provenance resolution, hole grammar, unique shell titles, the empty
    per-page ``page_order``, and ds-vars agreement across pages. On
    success every UUID is masked positionally (R-A2).

    Args:
        html: The complete bundled single-file export.
        source: The bundle file label for error messages (the CLI passes
            the path).

    Returns:
        The unpacked pages, token presence and masked gallery template.

    Raises:
        IngestError: On any contract violation, naming file, page or
            section and cause.
    """
    names = [m.group(1) for m in SECTION_OPEN.finditer(html)]
    if names != list(OUTER_SECTIONS):
        raise _fail(source, "structural", f"outer sections {names} are not exactly {list(OUTER_SECTIONS)} in recorded order")
    manifest = _json_section(html, "manifest", source)
    ext_resources = _json_section(html, "ext_resources", source)
    page_order = _json_section(html, "page_order", source)
    if ext_resources != []:
        raise _fail(source, "outer section 'ext_resources'", f"the recorded outer list is empty, got {ext_resources!r}")
    if not isinstance(manifest, dict) or not isinstance(page_order, list):
        raise _fail(source, "structural", "manifest must be an object and page_order an array")
    if page_order != list(manifest):
        raise _fail(source, "structural", "page_order does not equal the manifest keys in order")
    for key in manifest:
        if not UUID_SHAPE.fullmatch(key):
            raise _fail(source, "structural", f"outer manifest key '{key}' is not a UUID")

    # First pass: strict per-page validation, raw content collection and
    # placeholder assignment (positions are known here; masking follows).
    pages: list[Page] = []
    ext_pairs_by_page: list[list[tuple[str, str]]] = []
    titles_seen: dict[str, str] = {}
    ds_values: dict[str, str | None] = {}
    mapping: dict[str, str] = {}
    for position, key in enumerate(page_order, 1):
        mapping[key] = f"dc-page-{position}"
        entry = manifest[key]
        where = f"page key '{key}'"
        _check_entry(entry, source, where, (RECORDED_PAGE_MIME,))
        payload = _decode_payload(entry, source, where)
        try:
            raw = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _fail(source, where, f"payload is not valid UTF-8: {exc}") from exc
        head = raw.split('<script type="__bundler/')[0]
        title_match = TITLE.search(head)
        if title_match is None:
            raise _fail(source, where, "the page shell carries no <title>")
        title = _read_title(title_match.group(1), source, where)
        if title in titles_seen:
            raise _fail(source, f"page '{title}'", f"duplicate title (also on page '{titles_seen[title]}')")
        titles_seen[title] = title

        section_names = [m.group(1) for m in SECTION_OPEN.finditer(raw)]
        missing = PAGE_SECTIONS - set(section_names)
        extra = set(section_names) - PAGE_SECTIONS
        if missing or extra or len(section_names) != len(PAGE_SECTIONS):
            raise _fail(source, f"page '{title}'", f"per-page sections {section_names} are not exactly the recorded set once each (missing: {sorted(missing)}, unexpected: {sorted(extra)})")

        nested = _page_section(raw, "manifest", source, title)
        if not isinstance(nested, dict):
            raise _fail(source, f"page '{title}'", f"the nested manifest is {type(nested).__name__}, not an object")
        markup_text = _page_section(raw, "template", source, title)
        page_ext = _page_section(raw, "ext_resources", source, title)
        page_page_order = _page_section(raw, "page_order", source, title)
        if page_page_order != []:
            raise _fail(source, f"page '{title}'", f"the recorded per-page page_order is always empty, got {page_page_order!r}")

        resources: list[Resource] = []
        for order, (nested_key, nested_entry) in enumerate(nested.items(), 1):
            nested_where = f"page '{title}', resource '{nested_key[:8]}…'"
            if not UUID_SHAPE.fullmatch(nested_key):
                raise _fail(source, f"page '{title}'", f"nested manifest key '{nested_key}' is not a UUID")
            _check_entry(nested_entry, source, nested_where, RECORDED_NESTED_MIMES)
            placeholder = f"dc-res-{position}-{order}"
            mapping[nested_key] = placeholder
            resources.append(
                Resource(
                    placeholder=placeholder,
                    mime=nested_entry["mime"],
                    content=_decode_payload(nested_entry, source, nested_where),
                    uuid=nested_key,
                )
            )

        ext_pairs_raw: list[tuple[str, str]] = []
        if not isinstance(page_ext, list):
            raise _fail(source, f"page '{title}'", "ext_resources must be an array")
        for index, item in enumerate(page_ext):
            if not isinstance(item, dict) or set(item) != {"id", "uuid"}:
                raise _fail(source, f"page '{title}'", f"ext_resources[{index}] fields are not exactly [id, uuid]")
            if not isinstance(item["id"], str) or not item["id"].startswith("https://"):
                raise _fail(source, f"page '{title}'", f"ext_resources[{index}] id is not an https URL")
            if item["uuid"] not in nested:
                raise _fail(source, f"page '{title}'", f"ext_resources[{index}] uuid resolves to no embedded resource of this page")
            ext_pairs_raw.append((item["id"], item["uuid"]))

        if not isinstance(markup_text, str):
            raise _fail(source, f"page '{title}'", "the nested template is not a JSON string of markup")
        _check_holes(markup_text, source, title)
        ds_blocks = DS_VARS_BLOCK.findall(markup_text)
        if len(ds_blocks) > 1:
            raise _fail(source, f"page '{title}'", f"{len(ds_blocks)} data-dc-design-system-vars blocks (the recorded shape carries exactly one)")
        ds_values[title] = ds_blocks[0] if ds_blocks else None
        ext_pairs_by_page.append(ext_pairs_raw)
        pages.append(
            Page(
                title=title,
                markup=markup_text,
                normalized_markup="",
                raw_html=raw,
                resources=resources,
                ext_pairs=[],
                ds_vars=ds_values[title],
            )
        )

    # Second pass: mask every text with the complete mapping and convert
    # the ext uuids to their placeholders, then settle the canvas-global
    # token source.
    normalized_template = _mask(json.loads(_read_section(html, "template", source)), mapping, f"{source}: outer template")
    for page, ext_pairs_raw in zip(pages, ext_pairs_by_page):
        page.normalized_markup = _mask(page.markup, mapping, f"{source}: page '{page.title}'")
        page.ext_pairs = [(url, mapping[raw_uuid]) for url, raw_uuid in ext_pairs_raw]
    present = {title: text for title, text in ds_values.items() if text is not None}
    if present:
        distinct = set(present.values())
        if len(distinct) > 1:
            raise _fail(source, "token source", f"data-dc-design-system-vars blocks disagree between pages: {', '.join(sorted(present))}")
        absent = [title for title, text in ds_values.items() if text is None]
        if absent:
            raise _fail(source, "token source", f"data-dc-design-system-vars blocks disagree: present on {', '.join(sorted(present))} but missing on {', '.join(sorted(absent))}")
    return Unpacked(pages=pages, tokens_present=bool(present), normalized_outer_template=normalized_template)


def _page_section(raw: str, name: str, source: str, title: str) -> object:
    """Read and JSON-decode one per-page section.

    The template section is read with the quoted-string scan: its
    content is a JSON string that itself contains ``</script>``.

    Args:
        raw: The page's decoded HTML shell.
        name: The section to read.
        source: The bundle file label for error messages.
        title: The page title for error messages.

    Returns:
        The decoded JSON value.

    Raises:
        IngestError: When the section is absent or not valid JSON.
    """
    if name == "template":
        match = TEMPLATE_SECTION.search(raw)
        if match is None:
            raise _fail(source, f"page '{title}'", "the nested template section is missing")
        text = match.group(1).strip()
    else:
        match = re.search(rf'<script type="__bundler/{name}">\s*(.*?)\s*</script>', raw, re.DOTALL)
        if match is None:
            raise _fail(source, f"page '{title}'", f"missing section '{name}'")
        text = match.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _fail(source, f"page '{title}'", f"section '{name}' is not valid JSON: {exc}") from exc


def digest_of(unpacked: Unpacked) -> dict:
    """Build the design digest of an unpacked bundle (R-A3).

    Per page: the sha256 of the normalized markup, per-resource mime +
    sha256 keyed by placeholder, and the normalized ext pairs. The
    outer gallery template is deliberately excluded — viewer chrome
    whose page count/order changes already surface as added/removed
    pages.

    Args:
        unpacked: The strict unpack of a bundle.

    Returns:
        The digest mapping (canonicalizable with :func:`canonical_json`).
    """
    pages: dict[str, dict] = {}
    for page in unpacked.pages:
        pages[page.title] = {
            "markup_sha256": hashlib.sha256(page.normalized_markup.encode("utf-8")).hexdigest(),
            "resources": {
                resource.placeholder: {
                    "mime": resource.mime,
                    "sha256": hashlib.sha256(resource.content).hexdigest(),
                }
                for resource in page.resources
            },
            "ext_resources": [[url, placeholder] for url, placeholder in page.ext_pairs],
        }
    return {"pages": pages}


def canonical_json(digest: dict) -> str:
    """Serialize a digest the one canonical way (byte-identical outputs).

    Args:
        digest: The digest mapping.

    Returns:
        The canonical JSON text.
    """
    return json.dumps(digest, sort_keys=True, indent=2)


def overall_sha256(digest: dict) -> str:
    """Hash the canonical serialization of a digest.

    Args:
        digest: The digest mapping.

    Returns:
        The hex digest over :func:`canonical_json` output.
    """
    return hashlib.sha256(canonical_json(digest).encode("utf-8")).hexdigest()


def manifest_from(digest: dict, export_date: str) -> dict:
    """Build a recorded refresh manifest from a digest (R-A3).

    ``digest_sha256`` is the whole-digest hash for quick human/CLI
    comparison of two recordings; :func:`compare` deliberately works
    per page so its report can name the changed pages.

    Args:
        digest: The digest mapping.
        export_date: The export date (ISO ``YYYY-MM-DD``).

    Returns:
        The manifest mapping ready to write with :func:`write_manifest`.
    """
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "export_date": export_date,
        "digest_sha256": overall_sha256(digest),
        "pages": digest["pages"],
    }


def load_manifest(path: Path) -> dict:
    """Read a recorded refresh manifest.

    Args:
        path: The manifest file.

    Returns:
        The manifest mapping.

    Raises:
        IngestError: When the file is unreadable or not valid JSON.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise IngestError(f"cannot read manifest {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise IngestError(f"manifest {path} is not valid JSON: {exc}") from exc


def write_manifest(path: Path, digest: dict, export_date: str, *, force: bool = False) -> None:
    """Write a recorded refresh manifest, never silently overwriting.

    Recording is an explicit action in the J1 refresh commit after the
    changed-pages report is reviewed — a stray invocation must not
    replace the reviewed artifact staleness visibility depends on
    (R-D2).

    Args:
        path: The manifest file to write.
        digest: The digest mapping.
        export_date: The export date (ISO ``YYYY-MM-DD``).
        force: Allow replacing an existing manifest.

    Raises:
        IngestError: On an invalid date, or when the file exists and
            ``force`` is false (the message names the recorded date).
    """
    try:
        date.fromisoformat(export_date)
    except ValueError as exc:
        raise IngestError(f"invalid export date {export_date!r}: {exc}") from exc
    if path.exists() and not force:
        try:
            recorded_date = json.loads(path.read_text(encoding="utf-8")).get("export_date")
        except (OSError, json.JSONDecodeError):
            recorded_date = "unknown"
        raise IngestError(f"refusing to overwrite {path} (export date {recorded_date}); pass --force to replace it")
    path.write_text(canonical_json(manifest_from(digest, export_date)) + "\n", encoding="utf-8")


def compare(manifest: dict, digest: dict) -> RefreshReport:
    """Compare a recorded manifest against a current digest (R-A3).

    Any difference is a flag — findings-adjacent, never a pipeline
    failure; the caller decides when to record the new manifest.

    Args:
        manifest: The recorded manifest mapping.
        digest: The current digest mapping.

    Returns:
        The per-page refresh report.

    Raises:
        IngestError: When the manifest's schema version is unknown —
            never compare a file the module does not understand.
    """
    version = manifest.get("schema_version")
    if version != MANIFEST_SCHEMA_VERSION:
        raise IngestError(f"unsupported manifest schema_version: {version!r} (this engine records {MANIFEST_SCHEMA_VERSION})")
    recorded = manifest.get("pages", {})
    current = digest["pages"]
    changed = sorted(title for title in recorded.keys() & current.keys() if recorded[title] != current[title])
    added = sorted(current.keys() - recorded.keys())
    removed = sorted(recorded.keys() - current.keys())
    return RefreshReport(changed=changed, added=added, removed=removed)


def main(argv: list[str] | None = None) -> int:
    """Run the ingest CLI.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        The process exit code: 0 on success (refresh flags included),
        1 on any ingest or IO failure.
    """
    parser = argparse.ArgumentParser(
        prog="ingest",
        description="Unpack, normalize and digest a bundled design export; refresh-check it against a recorded manifest.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    digest_command = commands.add_parser("digest", help="print the canonical design digest JSON")
    digest_command.add_argument("bundle", help="the bundled single-file export")
    check_command = commands.add_parser("check", help="compare a bundle against a recorded manifest (flags exit 0)")
    check_command.add_argument("bundle", help="the bundled single-file export")
    check_command.add_argument("--manifest", required=True, help="the recorded refresh manifest")
    record_command = commands.add_parser("record", help="record a refresh manifest for a bundle")
    record_command.add_argument("bundle", help="the bundled single-file export")
    record_command.add_argument("--manifest", required=True, help="the manifest file to write")
    record_command.add_argument("--date", required=True, help="the export date (YYYY-MM-DD)")
    record_command.add_argument("--force", action="store_true", help="allow replacing an existing manifest")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except (IngestError, OSError) as exc:
        print(f"ingest failed: {exc}", file=sys.stderr)
        return 1


def _read_bundle(path: str) -> str:
    """Read a bundle file, naming it in any decode failure.

    Args:
        path: The bundle file path.

    Returns:
        The file's UTF-8 text.

    Raises:
        IngestError: When the file is not valid UTF-8 (OSError for
            unreadable files propagates to main unchanged).
    """
    try:
        return Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise IngestError(f"bundle {path} is not valid UTF-8: {exc}") from exc


def _run(args: argparse.Namespace) -> int:
    """Dispatch one parsed CLI command.

    Args:
        args: The parsed arguments.

    Returns:
        The process exit code.

    Raises:
        IngestError: On any ingest failure (main turns it into exit 1).
        OSError: On unreadable inputs (same handling).
    """
    html = _read_bundle(args.bundle)
    unpacked = ingest(html, source=args.bundle)
    digest = digest_of(unpacked)
    if args.command == "digest":
        print(canonical_json(digest))
        return 0
    if args.command == "check":
        manifest = load_manifest(Path(args.manifest))
        for line in compare(manifest, digest).lines():
            print(line)
        if not unpacked.tokens_present:
            print("tokens were not compared")
        return 0
    write_manifest(Path(args.manifest), digest, args.date, force=args.force)
    print(f"recorded {args.manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
