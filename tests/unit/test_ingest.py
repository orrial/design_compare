"""Tests for the M1 ingest module: strict unpack, normalization, digest, refresh.

Each test proves one behaviour of ``engine/ingest.py`` against bundles
built by ``tests/bundle_generator.py`` (valid two-page bundles whose
UUIDs regenerate per build) and broken by ``tests/mutate_bundle.py``
(the M1-side mutations the DC-9 scope note requires). Requirement and
acceptance traces live in
``.requirements/20261125T192327Z_m1_ingest/REQUIREMENTS.md``.
"""

import importlib.util
import json
import re
import sys
from html import unescape
from pathlib import Path
from types import ModuleType

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_TESTS = _ROOT / "tests"


def _load(name: str, path: Path) -> ModuleType:
    """Load a repo script module by file path.

    Args:
        name: The module name to register under ``sys.modules``.
        path: The script's file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


INGEST = _load("ingest_under_test", _ROOT / "engine" / "ingest.py")
BG = _load("bundle_generator_for_ingest", _TESTS / "bundle_generator.py")
MUT = _load("mutate_bundle_for_ingest", _TESTS / "mutate_bundle.py")
JUDGE = _load("judge_for_ingest", _ROOT / "engine" / "judge.py")

UUID_SHAPE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TITLES = ("Alpha screen", "Beta screen")


def _canon(digest: dict) -> str:
    """Serialize a digest the canonical way the module pins.

    Args:
        digest: The digest mapping.

    Returns:
        The canonical JSON text.
    """
    return INGEST.canonical_json(digest)


# --- AC-1: unpack + normalization + digest determinism -------------------


def test_two_builds_differ_raw_but_share_digest_bytes() -> None:
    """Regenerated UUIDs change the bundle, never the digest bytes (AC-1).

    The normalized outer template is asserted separately: page-key
    placeholders live only in the gallery template, which the digest
    deliberately excludes, so equality there is its own property.
    """
    first_build, second_build = BG.build_bundle(), BG.build_bundle()
    assert first_build != second_build
    first_unpacked = INGEST.ingest(first_build)
    second_unpacked = INGEST.ingest(second_build)
    assert _canon(INGEST.digest_of(first_unpacked)) == _canon(INGEST.digest_of(second_unpacked))
    assert first_unpacked.normalized_outer_template == second_unpacked.normalized_outer_template
    assert [page.normalized_markup for page in first_unpacked.pages] == [
        page.normalized_markup for page in second_unpacked.pages
    ]


def test_pages_are_keyed_by_their_titles() -> None:
    """Every page lands in the digest under its recorded title (AC-1)."""
    digest = INGEST.digest_of(INGEST.ingest(BG.build_bundle()))
    assert sorted(digest["pages"]) == sorted(TITLES)


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("Usage &amp; quota", "Usage & quota"),
        ("Don&#39;t &quot;stop&quot;", "Don't \"stop\""),
        ("Fish &amp;amp; chips", "Fish &amp; chips"),
        ("Two&nbsp;words", "Two\N{NO-BREAK SPACE}words"),
    ],
)
def test_a_page_title_is_read_as_the_text_a_reader_sees(written: str, read: str) -> None:
    """A shell ``<title>`` is HTML text, so its entities are decoded exactly once (DC-10 R11).

    The map, the report and the comment all name a page by this text.

    Args:
        written: The title as the shell writes it.
        read: The title a reader sees.
    """
    unpacked = INGEST.ingest(MUT.retitle(BG.build_bundle(), written))

    assert unpacked.pages[0].title == read
    assert read in INGEST.digest_of(unpacked)["pages"]


# One case list for both title rules: what ingest refuses is what the judge refuses (DC-10 R11).
TITLE_CHARACTER_CASES = (
    "&#10;",
    "&#x202E;",
    "&#8232;",
    "&#8233;",
    "&#x200B;",
    "&#xE000;",
    "&#x378;",
    "&lt;",
    "&gt;",
    ">",
    "\t",
    "&amp;",
    "&nbsp;",
    "&#8212;",
    " ",
    "·",
)


@pytest.mark.parametrize("written", TITLE_CHARACTER_CASES)
def test_ingest_refuses_exactly_the_title_characters_the_judge_refuses(written: str) -> None:
    """An entity must not smuggle in a character a title must not carry (DC-10 R11).

    The title is printed by ``ingest check`` and the readers, where a line
    break or a text-direction override would forge or reorder output. The
    refusal names the page by its key and shows the title, escaped.

    Args:
        written: The characters put inside the title, as the shell writes them.
    """
    title = f"Alpha{written}screen"
    html = MUT.retitle(BG.build_bundle(), title)

    if JUDGE.is_title(unescape(title)):
        assert INGEST.ingest(html).pages[0].title == unescape(title)
    else:
        with pytest.raises(INGEST.IngestError) as raised:
            INGEST.ingest(html)
        message = str(raised.value)
        assert "page key '" in message
        assert f"the page title {unescape(title)!r} holds an invisible character, '<' or '>'" in message
        assert message.isprintable()


def test_two_titles_that_read_the_same_are_duplicates() -> None:
    """Uniqueness is judged on the decoded text, which is what keys the digest (DC-10 R11)."""
    html = MUT.retitle(BG.build_bundle(), "Beta&#32;screen")

    _fails(html, "duplicate title")


def test_normalized_markup_carries_resource_placeholders() -> None:
    """Masked markup names resources positionally, not by UUID (AC-1)."""
    unpacked = INGEST.ingest(BG.build_bundle())
    assert "dc-res-1-1" in unpacked.pages[0].normalized_markup
    assert "dc-res-2-1" in unpacked.pages[1].normalized_markup


def test_normalized_outer_template_carries_page_placeholders() -> None:
    """Masked gallery chrome names pages positionally (AC-1)."""
    unpacked = INGEST.ingest(BG.build_bundle())
    assert "dc-page-1" in unpacked.normalized_outer_template
    assert "dc-page-2" in unpacked.normalized_outer_template


def test_no_uuid_survives_masking() -> None:
    """The residual scan leaves no UUID-shaped token anywhere (AC-1, req 5)."""
    unpacked = INGEST.ingest(BG.build_bundle())
    texts = [page.normalized_markup for page in unpacked.pages]
    texts.append(unpacked.normalized_outer_template)
    for text in texts:
        assert UUID_SHAPE.search(text) is None


def test_resource_digest_entries_carry_mime_and_content_hash() -> None:
    """Each embedded resource is hashed by placeholder with its mime (AC-1)."""
    digest = INGEST.digest_of(INGEST.ingest(BG.build_bundle()))
    entry = digest["pages"]["Alpha screen"]
    resource = entry["resources"]["dc-res-1-1"]
    assert resource["mime"] == "text/javascript"
    assert re.fullmatch(r"[0-9a-f]{64}", resource["sha256"])


def test_ext_pairs_are_normalized_provenance_mappings() -> None:
    """Digest ext pairs map URL to placeholder, not to raw UUID (AC-1)."""
    digest = INGEST.digest_of(INGEST.ingest(BG.build_bundle()))
    pairs = digest["pages"]["Alpha screen"]["ext_resources"]
    assert pairs == [
        [
            "https://cdn.jsdelivr.net/npm/react@18.3.1/umd/react.production.min.js",
            "dc-res-1-1",
        ],
        [
            "https://cdn.jsdelivr.net/npm/react-dom@18.3.1/umd/react-dom.production.min.js",
            "dc-res-1-1",
        ],
    ]


def test_fixture_font_fetch_matches_the_recorded_shape() -> None:
    """Fixture markup carries an inline gstatic @font-face, no css2 (req 4)."""
    unpacked = INGEST.ingest(BG.build_bundle())
    markup = unpacked.pages[0].markup
    assert "fonts.googleapis.com/css2" not in markup
    assert "fonts.gstatic.com" in markup
    assert "@font-face" in markup


def test_fixture_page_sections_follow_the_probed_real_order() -> None:
    """Per-page sections are emitted in the probed real file order (req 2)."""
    html = BG.build_bundle()
    page = BG.unpack_bundle(html).pages["Alpha screen"]
    names = re.findall(r'<script type="__bundler/([a-z_]+)">', page.raw_html)
    assert names == ["manifest", "ext_resources", "page_order", "template"]


# --- AC-2: digest sensitivity ---------------------------------------------


def test_one_byte_flip_changes_only_that_page() -> None:
    """A single markup byte flips one page's digest entry, no other (AC-2)."""
    before = INGEST.digest_of(INGEST.ingest(BG.build_bundle()))
    after = INGEST.digest_of(INGEST.ingest(MUT.flip_heading_byte(BG.build_bundle())))
    assert after["pages"]["Alpha screen"] != before["pages"]["Alpha screen"]
    assert after["pages"]["Beta screen"] == before["pages"]["Beta screen"]


# --- AC-3: refresh check ----------------------------------------------------


def _manifest_for(html: str, date: str = "2026-11-25") -> dict:
    """Build a recorded manifest from a bundle.

    Args:
        html: The bundled export.
        date: The export date to record.

    Returns:
        The manifest mapping.
    """
    digest = INGEST.digest_of(INGEST.ingest(html))
    return INGEST.manifest_from(digest, date)


def test_refresh_of_regenerated_build_reports_no_change() -> None:
    """A UUID-regenerating rebuild matches the recorded manifest (AC-3)."""
    report = INGEST.compare(_manifest_for(BG.build_bundle()), INGEST.digest_of(INGEST.ingest(BG.build_bundle())))
    assert not report.flagged
    assert report.changed == [] and report.added == [] and report.removed == []


def test_refresh_of_mutated_build_names_the_changed_page() -> None:
    """The one-byte flip flags exactly the changed page, still exit-0 data (AC-3)."""
    report = INGEST.compare(
        _manifest_for(BG.build_bundle()),
        INGEST.digest_of(INGEST.ingest(MUT.flip_heading_byte(BG.build_bundle()))),
    )
    assert report.flagged
    assert report.changed == ["Alpha screen"]


def test_refresh_reports_removed_and_added_pages() -> None:
    """A dropped page is removed and an injected one added, per title (AC-3)."""
    manifest = _manifest_for(BG.build_bundle())
    removed = INGEST.digest_of(INGEST.ingest(MUT.dropped_page(BG.build_bundle())))
    added = INGEST.digest_of(INGEST.ingest(MUT.added_page(BG.build_bundle())))
    removed_report = INGEST.compare(manifest, removed)
    added_report = INGEST.compare(manifest, added)
    assert removed_report.removed == ["Beta screen"]
    assert added_report.added == ["Gamma screen"]
    assert removed_report.flagged and added_report.flagged


# --- AC-4: loud validation ---------------------------------------------------


def _fails(html: str, match: str) -> None:
    """Assert ingest fails with an IngestError matching the cause.

    Args:
        html: The (broken) bundled export.
        match: The substring the failure message must carry.
    """
    with pytest.raises(INGEST.IngestError, match=re.escape(match)):
        INGEST.ingest(html)


def test_expression_hole_fails_naming_page_and_hole() -> None:
    """``{{ a + b }}`` is a non-lookup expression: loud failure (AC-4)."""
    _fails(BG.build_bundle(bad_hole=True), "a + b")


def test_single_segment_hole_passes() -> None:
    """``{{ nav }}`` is a legal identifier path under the amended grammar (AC-4)."""
    unpacked = INGEST.ingest(MUT.single_segment_hole(BG.build_bundle()))
    assert "dc-res-1-1" in unpacked.pages[0].normalized_markup


def test_bare_constant_outside_hint_attribute_fails() -> None:
    """``{{ false }}`` outside ``hint-placeholder-*`` stays illegal (AC-4)."""
    _fails(MUT.bare_constant_hole(BG.build_bundle()), "false")


def test_missing_nested_template_fails_naming_page() -> None:
    """A page without its nested template is a loud failure (AC-4)."""
    _fails(BG.build_bundle(missing_nested_template=True), "Alpha screen")


def test_missing_page_order_fails_naming_page() -> None:
    """A page without its nested ``page_order`` section fails (AC-4)."""
    _fails(MUT.missing_page_order(BG.build_bundle()), "page_order")


def test_extra_outer_section_fails_naming_section() -> None:
    """An injected outer section is structural drift (AC-4)."""
    _fails(MUT.extra_outer_section(BG.build_bundle()), "settings")


def test_extra_page_section_fails_naming_page() -> None:
    """An injected per-page section is structural drift (AC-4)."""
    _fails(MUT.extra_page_section(BG.build_bundle()), "notes")


def test_unexpected_nested_mime_fails_naming_page() -> None:
    """A nested mime outside the recorded set fails (AC-4)."""
    _fails(BG.build_bundle(unexpected_mime=True), "Alpha screen")


def test_flipped_compression_fails_as_encoding_change() -> None:
    """A plain-base64 page entry with ``compressed: false`` fails (AC-4)."""
    _fails(MUT.non_gzip_entry(BG.build_bundle()), "compressed")


def test_truncated_gzip_fails_naming_page() -> None:
    """A cut-mid-stream gzip stream fails naming the page key (AC-4).

    The title lives inside the gzipped payload, so the failure can only
    name the manifest key — the assertion reads it from the bundle.
    """
    html = BG.build_bundle(truncated_gzip=True)
    first_key = json.loads(BG._section(html, "page_order"))[0]
    _fails(html, first_key)


def test_dangling_ext_uuid_fails_naming_page() -> None:
    """A provenance uuid that resolves to nothing fails (AC-4)."""
    _fails(MUT.dangling_ext_uuid(BG.build_bundle()), "Alpha screen")


def test_duplicate_title_fails() -> None:
    """Two pages under one title cannot both key the digest (AC-4)."""
    _fails(MUT.duplicate_title(BG.build_bundle()), "Alpha screen")


def test_missing_shell_title_fails_naming_page() -> None:
    """A page whose shell carries no ``<title>`` fails (AC-4)."""
    _fails(MUT.missing_title(BG.build_bundle()), "title")


def test_non_uuid_outer_key_fails() -> None:
    """A non-UUID outer manifest key is outside the contract (AC-4)."""
    _fails(MUT.non_uuid_outer_key(BG.build_bundle()), "UUID")


def test_non_uuid_nested_key_fails() -> None:
    """A non-UUID nested manifest key is outside the contract (AC-4)."""
    _fails(MUT.non_uuid_nested_key(BG.build_bundle()), "UUID")


def test_populated_page_order_fails() -> None:
    """The recorded per-page ``page_order`` is always empty (AC-4)."""
    _fails(MUT.populated_page_order(BG.build_bundle()), "page_order")


def test_stray_uuid_in_markup_fails_naming_page() -> None:
    """A UUID token outside the traversal ids cannot be masked (AC-4)."""
    _fails(MUT.stray_uuid_in_markup(BG.build_bundle()), "Alpha screen")


def test_non_utf8_payload_fails_naming_page() -> None:
    """A valid gzip of non-UTF-8 bytes is a loud decode failure (AC-4)."""
    _fails(MUT.non_utf8_payload(BG.build_bundle()), "valid UTF-8")


def test_corrupt_deflate_fails_naming_page() -> None:
    """A corrupted deflate stream is a loud decode failure (AC-4)."""
    _fails(MUT.corrupt_deflate(BG.build_bundle()), "gzip")


def test_non_object_nested_manifest_fails_naming_page() -> None:
    """A nested manifest that decodes to an array fails naming the page (AC-4)."""
    _fails(MUT.nested_manifest_not_object(BG.build_bundle()), "Alpha screen")


def test_duplicate_page_section_fails_naming_page() -> None:
    """A repeated per-page section is structural drift, not first-wins (AC-4)."""
    _fails(MUT.duplicate_page_section(BG.build_bundle()), "exactly")


def test_missing_outer_section_fails_naming_section() -> None:
    """A missing outer section is structural drift (AC-4)."""
    _fails(MUT.missing_outer_section(BG.build_bundle()), "page_order")


def test_duplicate_outer_section_fails_naming_section() -> None:
    """A repeated outer section is structural drift (AC-4)."""
    _fails(MUT.duplicate_outer_section(BG.build_bundle()), "ext_resources")


def test_hint_constant_holes_pass() -> None:
    """The default bundle's ``hint-placeholder-*`` constants ingest cleanly (AC-4)."""
    unpacked = INGEST.ingest(BG.build_bundle())
    assert len(unpacked.pages) == 2


# --- AC-5: token source -------------------------------------------------------


def test_absent_ds_vars_is_data_not_failure() -> None:
    """No ds-vars block anywhere: ingest succeeds, presence False (AC-5)."""
    unpacked = INGEST.ingest(MUT.remove_ds_vars_all(BG.build_bundle()))
    assert unpacked.tokens_present is False


def test_disagreeing_ds_vars_fails_naming_pages() -> None:
    """Pages whose ds-vars inner text differs fail ingest (AC-5)."""
    with pytest.raises(INGEST.IngestError, match="Beta screen"):
        INGEST.ingest(MUT.disagreeing_ds_vars(BG.build_bundle()))


def test_ds_vars_on_only_some_pages_fails_naming_pages() -> None:
    """Present-on-some/absent-on-others is disagreement too (AC-5)."""
    with pytest.raises(INGEST.IngestError, match="Beta screen"):
        INGEST.ingest(MUT.remove_ds_vars_one(BG.build_bundle()))


def test_extra_ds_vars_block_fails_naming_page() -> None:
    """The recorded shape carries exactly one ds-vars block per page (AC-5)."""
    _fails(MUT.add_second_ds_vars(BG.build_bundle()), "exactly one")


# --- AC-6: CLI ------------------------------------------------------------------


def _write_bundle(tmp_path: Path, html: str, name: str = "bundle.html") -> Path:
    """Write a bundle to a temp file.

    Args:
        tmp_path: The pytest temp directory.
        html: The bundle HTML.
        name: The file name.

    Returns:
        The written path.
    """
    path = tmp_path / name
    path.write_text(html, encoding="utf-8")
    return path


def test_cli_digest_is_byte_identical_across_builds(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``digest`` prints identical canonical JSON for regenerating builds (AC-6)."""
    first = _write_bundle(tmp_path, BG.build_bundle(), "first.html")
    second = _write_bundle(tmp_path, BG.build_bundle(), "second.html")
    assert INGEST.main(["digest", str(first)]) == 0
    first_out = capsys.readouterr().out
    assert INGEST.main(["digest", str(second)]) == 0
    assert first_out == capsys.readouterr().out
    assert json.loads(first_out)["pages"]


def test_cli_record_then_check_round_trips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``record`` writes a manifest ``check`` accepts with no flags (AC-6)."""
    bundle = _write_bundle(tmp_path, BG.build_bundle())
    manifest = tmp_path / "manifest.json"
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-11-25"]) == 0
    assert INGEST.main(["check", str(bundle), "--manifest", str(manifest)]) == 0
    assert "design unchanged" in capsys.readouterr().out


def test_cli_check_flags_changed_page_with_exit_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A flagged refresh prints the changed page and still exits 0 (AC-3, AC-6)."""
    manifest = tmp_path / "manifest.json"
    assert INGEST.main(["record", str(_write_bundle(tmp_path, BG.build_bundle(), "a.html")), "--manifest", str(manifest), "--date", "2026-11-25"]) == 0
    changed = _write_bundle(tmp_path, MUT.flip_heading_byte(BG.build_bundle()), "b.html")
    assert INGEST.main(["check", str(changed), "--manifest", str(manifest)]) == 0
    out = capsys.readouterr().out
    assert "design refreshed" in out
    assert "Alpha screen" in out


def test_cli_check_reports_missing_tokens_without_failing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A bundle without ds-vars prints the R-A5 line, exit code untouched (AC-5)."""
    manifest = tmp_path / "manifest.json"
    assert INGEST.main(["record", str(_write_bundle(tmp_path, BG.build_bundle(), "a.html")), "--manifest", str(manifest), "--date", "2026-11-25"]) == 0
    tokenless = _write_bundle(tmp_path, MUT.remove_ds_vars_all(BG.build_bundle()), "b.html")
    assert INGEST.main(["check", str(tokenless), "--manifest", str(manifest)]) == 0
    assert "tokens were not compared" in capsys.readouterr().out


def test_cli_record_refuses_overwrite_without_force(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``record`` never silently replaces a reviewed manifest (AC-6, req 9)."""
    bundle = _write_bundle(tmp_path, BG.build_bundle())
    manifest = tmp_path / "manifest.json"
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-11-25"]) == 0
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-12-01"]) == 1
    assert "2026-11-25" in capsys.readouterr().err
    assert INGEST.main(["record", str(bundle), "--manifest", str(manifest), "--date", "2026-12-01", "--force"]) == 0


def test_cli_check_rejects_foreign_schema_version(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``check`` refuses a manifest whose schema version it does not know (AC-6)."""
    bundle = _write_bundle(tmp_path, BG.build_bundle())
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schema_version": 99, "pages": {}}), encoding="utf-8")
    assert INGEST.main(["check", str(bundle), "--manifest", str(manifest)]) == 1
    assert "schema_version" in capsys.readouterr().err


def test_cli_ingest_failure_exits_non_zero_naming_file_and_cause(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Loud failures print file, page and cause, and exit non-zero (AC-4, AC-6)."""
    broken = _write_bundle(tmp_path, BG.build_bundle(bad_hole=True), "broken.html")
    assert INGEST.main(["digest", str(broken)]) == 1
    err = capsys.readouterr().err
    assert "broken.html" in err
    assert "a + b" in err


# --- M2 render handoff: additive raw fields (AC-2) ------------------------


def test_page_retains_its_raw_shell_html() -> None:
    """Ingest keeps the decoded page shell for the renderer to serve (AC-2).

    The renderer serves the page as it is — the DC runtime boots from its
    own bundler sections in the served DOM — so ``raw_html`` must be the
    exact decoded page payload, bundler sections embedded.
    """
    bundle = BG.build_bundle()
    reference = BG.unpack_bundle(bundle)
    for page in INGEST.ingest(bundle).pages:
        assert page.raw_html == reference.pages[page.title].raw_html
        assert "__bundler/manifest" in page.raw_html
        assert f"<title>{page.title}</title>" in page.raw_html


def test_resources_carry_their_raw_manifest_uuids() -> None:
    """Each resource pairs with the raw manifest key the markup references (AC-2).

    The page's runtime asks for its blobs by the raw ids its own markup
    carries, so ``Resource.uuid`` must repeat the nested manifest keys in
    the same nested-manifest order the placeholder assignment uses.
    """
    bundle = BG.build_bundle()
    reference = BG.unpack_bundle(bundle)
    for page in INGEST.ingest(bundle).pages:
        nested = reference.pages[page.title].manifest
        assert [resource.uuid for resource in page.resources] == list(nested)
        assert [resource.mime for resource in page.resources] == [
            nested[key]["mime"] for key in nested
        ]


def test_render_fields_never_reach_the_digest() -> None:
    """The digest stays UUID-free after the render fields join (AC-2).

    ``raw_html`` and ``Resource.uuid`` exist for the renderer alone: a
    raw UUID anywhere in the digest would break the regenerate-and-match
    property every future export relies on.
    """
    unpacked = INGEST.ingest(BG.build_bundle())
    assert UUID_SHAPE.search(INGEST.canonical_json(INGEST.digest_of(unpacked))) is None


def test_render_probe_build_ingests_clean() -> None:
    """The M2 probe knob's pages pass the strict contract unchanged (AC-3).

    The probe script holds no hole, adds no ds-vars block and adds no
    bundler section, so ingest accepts the probe build like any other.
    """
    unpacked = INGEST.ingest(BG.build_bundle(render_probe=True))
    assert [page.title for page in unpacked.pages] == list(TITLES)
