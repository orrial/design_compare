"""L1 unit suite: the synthetic bundle generator (DC-8, M0).

``tests/bundle_generator.py`` builds a valid minimal two-page bundle in the
recorded bundled-single-file-export layout, with corruption knobs for each
ingest-failure contract, plus a reference unpacker the tests inspect. These
tests pin the layout against the recorded real export's structure and prove
the CI digest-equality property: every build regenerates all UUIDs, so raw
bytes never repeat while UUID-masked content always matches. The real export
never enters this repo (R-I1).
"""

from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

_TESTS = Path(__file__).resolve().parents[1]

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SECTION = r'<script type="__bundler/%s">\s*(.*?)\s*</script>'
OUTER_SECTIONS = {"template", "page_order", "manifest", "ext_resources"}
PAGE_SECTIONS = {"template", "manifest", "page_order", "ext_resources"}
RECORDED_MIMES = {"text/html", "text/javascript", "font/woff2"}
TITLES = ("Alpha screen", "Beta screen")


def _load() -> ModuleType:
    """Load the generator module by file path.

    Returns:
        The loaded module.
    """
    spec = importlib.util.spec_from_file_location(
        "bundle_generator_under_test", _TESTS / "bundle_generator.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bg = _load()


def _sections(html: str) -> set[str]:
    """List the __bundler section types a bundle page or gallery carries.

    Args:
        html: The raw bundled HTML text.

    Returns:
        The set of section type names found.
    """
    return set(re.findall(r'<script type="__bundler/([a-z_]+)"', html))


def _section_text(html: str, name: str) -> str:
    """Read one __bundler section's text content.

    Args:
        html: The raw bundled HTML text.
        name: The section type name.

    Returns:
        The stripped section content.
    """
    return re.search(SECTION % re.escape(name), html, re.DOTALL).group(1).strip()


def _decode_page(entry: dict) -> str:
    """Decode one outer manifest entry into its page HTML.

    Args:
        entry: The manifest entry (mime, compressed, data).

    Returns:
        The decoded page HTML.
    """
    blob = base64.b64decode(entry["data"])
    return gzip.decompress(blob).decode("utf-8") if entry["compressed"] else blob.decode("utf-8")


class TestLayout:
    """The generated bundle matches the recorded real export's shape."""

    def test_valid_bundle_round_trips_two_pages_by_title(self):
        """Round-trips a clean build into two pages addressed by title."""
        unpacked = bg.unpack_bundle(bg.build_bundle())
        assert sorted(unpacked.pages) == sorted(TITLES)
        assert [unpacked.page_for_key(k).title for k in unpacked.page_order] == list(TITLES)

    def test_outer_layout_matches_the_recorded_shape(self):
        """Carries exactly the recorded outer sections, fields and order."""
        html = bg.build_bundle()
        assert _sections(html) == OUTER_SECTIONS
        unpacked = bg.unpack_bundle(html)
        assert json.loads(_section_text(html, "ext_resources")) == []
        order = json.loads(_section_text(html, "page_order"))
        manifest = json.loads(_section_text(html, "manifest"))
        assert order == list(manifest)
        # The gallery shell embeds every page key, as the real one does —
        # what makes the masked-outer-template comparison non-vacuous.
        assert all(key in bg.unpack_bundle(html).outer_template for key in order)
        for entry in manifest.values():
            assert set(entry) == {"mime", "compressed", "data"}
            assert entry["mime"] == "text/html"
            assert entry["compressed"] is True
        assert [_decode_page(manifest[k]) for k in order] == [
            unpacked.page_for_key(k).raw_html for k in order
        ]

    def test_page_layout_matches_the_recorded_shape(self):
        """Carries exactly the recorded per-page sections and entry shapes."""
        unpacked = bg.unpack_bundle(bg.build_bundle())
        for page in unpacked.pages.values():
            assert _sections(page.raw_html) == PAGE_SECTIONS
            assert json.loads(_section_text(page.raw_html, "page_order")) == []
            for entry in page.manifest.values():
                assert set(entry) == {"mime", "compressed", "data"}
                assert entry["mime"] in {"text/javascript", "font/woff2"}
                assert isinstance(entry["compressed"], bool)
            ext = json.loads(_section_text(page.raw_html, "ext_resources"))
            assert ext, "real pages list their network fetches in ext_resources"
            for item in ext:
                assert set(item) == {"id", "uuid"}
                assert item["id"].startswith("https://")

    def test_markup_references_its_nested_manifest_uuids(self):
        """References nested manifest keys, as the real page markup does."""
        unpacked = bg.unpack_bundle(bg.build_bundle())
        for page in unpacked.pages.values():
            referenced = [k for k in page.manifest if k in page.markup]
            assert referenced, "masking is only meaningful if markup carries UUIDs"

    def test_markup_is_real_dc_markup(self):
        """Exercises the DC constructs the ingest contract speaks about."""
        markup = bg.unpack_bundle(bg.build_bundle()).pages[TITLES[0]].markup
        assert "<x-dc>" in markup
        assert "<helmet data-dc-atomics>" in markup
        assert 'hint-placeholder-hidden="{{ false }}"' in markup
        assert 'hint-placeholder-empty="{{ true }}"' in markup
        assert "{{ content.heading }}" in markup
        assert 'type="text/x-dc"' in markup and "data-dc-script" in markup
        assert "class Component extends DCLogic" in markup and "state" in markup
        # Every hole in a clean build is a dotted lookup or a hint
        # constant — R-A4's allowed set, so ingest has nothing to reject.
        holes = re.findall(r"\{\{(.*?)\}\}", markup)
        assert holes and all(
            h.strip() in {"true", "false"}
            or re.fullmatch(r"[A-Za-z_]\w*(?:\.\w+)+", h.strip())
            for h in holes
        )


class TestUuidRegeneration:
    """Every build regenerates UUIDs; masked content still matches."""

    def test_raw_bytes_differ_but_masked_content_matches(self):
        """Proves the CI digest-equality property on two fresh builds."""
        first, second = bg.build_bundle(), bg.build_bundle()
        assert first != second
        a, b = bg.unpack_bundle(first), bg.unpack_bundle(second)
        assert sorted(a.pages) == sorted(b.pages) == sorted(TITLES)
        # No UUID is reused between builds: page keys, order, nested ids.
        first_order = json.loads(_section_text(first, "page_order"))
        second_order = json.loads(_section_text(second, "page_order"))
        assert first_order != second_order
        assert set(first_order).isdisjoint(second_order)
        for title in TITLES:
            pa, pb = a.pages[title], b.pages[title]
            assert set(pa.manifest) & set(pb.manifest) == set()
            assert [i["uuid"] for i in pa.ext_resources] != [
                i["uuid"] for i in pb.ext_resources
            ]
            assert UUID.sub("UUID", pa.markup) == UUID.sub("UUID", pb.markup)
        assert UUID.sub("UUID", a.outer_template) == UUID.sub("UUID", b.outer_template)


class TestCorruptionKnobs:
    """Each knob produces exactly its named ingest-failure breakage."""

    def test_bad_hole_knob_injects_a_non_lookup_hole(self):
        """Puts a non-dotted {{ }} hole into page one's body text only."""
        unpacked = bg.unpack_bundle(bg.build_bundle(bad_hole=True))
        first, second = unpacked.pages[TITLES[0]], unpacked.pages[TITLES[1]]
        assert '<p style="font-size: 14px">{{ a + b }}</p>' in first.markup
        assert 'hint-placeholder-hidden="{{ false }}"' in first.markup
        assert "{{ a + b }}" not in second.markup

    def test_missing_nested_template_knob_removes_page_ones_template(self):
        """Strips page one's nested template section, leaves page two's."""
        unpacked = bg.unpack_bundle(bg.build_bundle(missing_nested_template=True))
        assert "template" not in _sections(unpacked.pages[TITLES[0]].raw_html)
        assert "template" in _sections(unpacked.pages[TITLES[1]].raw_html)

    def test_unexpected_mime_knob_adds_an_unrecorded_mime(self):
        """Adds a nested manifest entry outside the recorded mime set."""
        unpacked = bg.unpack_bundle(bg.build_bundle(unexpected_mime=True))
        first, second = unpacked.pages[TITLES[0]], unpacked.pages[TITLES[1]]
        assert any(m not in RECORDED_MIMES for m in (e["mime"] for e in first.manifest.values()))
        assert all(m in RECORDED_MIMES for m in (e["mime"] for e in second.manifest.values()))

    def test_truncated_gzip_knob_breaks_page_ones_gzip_stream(self):
        """Cuts page one's manifest data so gzip decompression fails."""
        html = bg.build_bundle(truncated_gzip=True)
        manifest = json.loads(_section_text(html, "manifest"))
        order = json.loads(_section_text(html, "page_order"))
        with pytest.raises((gzip.BadGzipFile, EOFError)):
            gzip.decompress(base64.b64decode(manifest[order[0]]["data"]))
        assert _decode_page(manifest[order[1]])  # page two still decodes


class TestRenderProbe:
    """The M2 render-probe knob makes the fixture pages exercise the renderer."""

    MARKER = "data-dc-render-probe"

    def test_default_build_carries_no_probe(self):
        """The knob is opt-in: the default build has no probe in shell or markup."""
        unpacked = bg.unpack_bundle(bg.build_bundle())
        for page in unpacked.pages.values():
            assert self.MARKER not in page.raw_html
            assert self.MARKER not in page.markup

    def test_probe_knob_adds_the_probe_to_both_shells(self):
        """Both shells probe: the mount, the two uuid fetches, and the fixture face."""
        unpacked = bg.unpack_bundle(bg.build_bundle(render_probe=True))
        for page in unpacked.pages.values():
            probe = page.raw_html.split(self.MARKER, 1)[1]
            assert "mount.id = 'dc-root'" in probe
            assert "mount.innerHTML = banner + markup" in probe
            assert "fetch('/' + runtime.getAttribute" in probe
            assert "fetch('/' + font.getAttribute" in probe
            assert '"Schibsted Grotesk"' in probe

    def test_probe_mounts_the_sample_banner_the_map_hides(self):
        """The mount carries a .sample-banner, so a map's prepare has something real to hide (M3b)."""
        unpacked = bg.unpack_bundle(bg.build_bundle(render_probe=True))
        for page in unpacked.pages.values():
            probe = page.raw_html.split(self.MARKER, 1)[1]
            assert 'class="sample-banner"' in probe

    def test_probe_reads_uuids_from_the_markup_never_literals(self):
        """No UUID literal in the probe: it reads the mounted markup's attributes at runtime.

        A literal would still ingest fine (masking handles any UUID text),
        but the probe's fetches must target the page's own ids, not stale
        ones from some other build.
        """
        for page in bg.unpack_bundle(bg.build_bundle(render_probe=True)).pages.values():
            probe = page.raw_html.split(self.MARKER, 1)[1]
            assert UUID.search(probe) is None

    def test_probe_markup_stays_inside_the_ingest_hazards(self):
        """No {{ hole, no second ds-vars block, no literal bundler tag anywhere.

        The probe pages must stay valid ingests: the hole scan, the
        ds-vars count and the section scan all run over the whole page.
        """
        for page in bg.unpack_bundle(bg.build_bundle(render_probe=True)).pages.values():
            probe = page.raw_html.split(self.MARKER, 1)[1]
            assert "{{" not in probe
            # The real ingest hazard is a literal bundler script tag (the
            # section scan); selector strings naming the section types are
            # how the probe boots and are not tags.
            assert '<script type="__bundler/' not in probe
            faces = re.findall(r"<style[^>]*data-dc-design-system-vars", page.markup)
            assert len(faces) == 1

    def test_probe_build_pages_are_browser_safe(self):
        """The probe build's served shell cannot be cut by its own markup.

        The browser's HTML parser closes a script element at the first
        literal ``</script>``, so the probe build JSON-escapes every close
        tag inside the template section; the default build (never served)
        stays byte-stable with its raw closer.
        """
        probe_raw = bg.unpack_bundle(bg.build_bundle(render_probe=True)).pages[TITLES[0]].raw_html
        assert "</script>" not in bg._section(probe_raw, "template")
        default_raw = bg.unpack_bundle(bg.build_bundle()).pages[TITLES[0]].raw_html
        assert "</script>" in bg._section(default_raw, "template")


class TestPageSpecs:
    """The ``pages`` input builds a bundle of any number of pages with their own content (DC-33)."""

    @staticmethod
    def _ingest(html: str):
        """Run the engine's own ingest over a built bundle.

        Args:
            html: The complete bundled export.

        Returns:
            The engine's unpacked bundle.
        """
        spec = importlib.util.spec_from_file_location(
            "ingest_for_page_spec_tests", _TESTS.parent / "engine" / "ingest.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module.ingest(html)

    def test_pages_build_the_named_pages_in_the_given_order(self):
        """Thirty-one specs give thirty-one pages, titled and ordered as given."""
        titles = [f"Screen {number:02d}" for number in range(31)]
        html = bg.build_bundle(pages=[bg.PageSpec(title=title) for title in titles])
        unpacked = bg.unpack_bundle(html)
        assert [unpacked.page_for_key(key).title for key in unpacked.page_order] == titles

    def test_a_page_main_replaces_the_default_content(self):
        """The given main markup is what the page carries; the default heading hole is gone."""
        main = '<h1 style="font-size: 24px">Usage</h1>'
        page = bg.unpack_bundle(bg.build_bundle(pages=[bg.PageSpec(title="Usage", main=main)])).pages["Usage"]
        assert main in page.markup
        assert "{{ content.heading }}" not in page.markup

    def test_a_page_without_main_keeps_the_default_content(self):
        """A spec with no main gets the same holes the two-page default build has."""
        page = bg.unpack_bundle(bg.build_bundle(pages=[bg.PageSpec(title="Plain")])).pages["Plain"]
        assert "{{ content.heading }}" in page.markup

    def test_no_pages_input_still_builds_the_two_default_pages(self):
        """Leaving the input out changes nothing for every existing caller."""
        assert list(bg.unpack_bundle(bg.build_bundle()).pages) == list(TITLES)

    def test_the_default_build_markup_is_frozen_once_ids_are_masked(self):
        """The default page is the one every older suite was written against, so its markup is pinned as a literal."""
        masked = re.sub(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", "<uuid>", bg.unpack_bundle(bg.build_bundle()).pages["Alpha screen"].markup)
        assert masked == (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>Alpha screen</title>\n'
            '<style data-dc-design-system-vars data-asset="<uuid>">:root { --surface: #f4f4f4; }</style>\n'
            "</head>\n<body>\n<x-dc>\n  <helmet data-dc-atomics>\n"
            '    <style>@font-face { font-family: "Schibsted Grotesk"; src: url('
            '"https://fonts.gstatic.com/s/schibstedgrotesk/v1/example-Regular.woff2") format("woff2"); }</style>\n'
            '  </helmet>\n  <main style="padding: 16px">\n    <h1 style="font-size: 24px">{{ content.heading }}</h1>\n'
            '    <sc-if hint-placeholder-hidden="{{ false }}">\n      <p style="font-size: 14px">{{ content.detail }}</p>\n'
            '    </sc-if>\n    <sc-for hint-placeholder-empty="{{ true }}"></sc-for>\n  </main>\n'
            '  <script type="text/x-dc" data-dc-script data-runtime="<uuid>" data-props=\'{"screen": "alpha"}\'>\n'
            '    class Component extends DCLogic {\n      state = { screen: "alpha" };\n      renderVals() {\n'
            '        return { content: { heading: "Alpha", detail: "The alpha screen" } };\n      }\n    }\n'
            "  </script>\n</x-dc>\n</body>\n</html>"
        )

    def test_the_engines_ingest_accepts_a_probe_build_of_static_pages(self):
        """Static pages with the probe are a valid ingest, so a campaign project can use them."""
        specs = [bg.PageSpec(title=f"Page {n}", main=f"<h1>Page {n}</h1>") for n in range(3)]
        unpacked = self._ingest(bg.build_bundle(pages=specs, render_probe=True))
        assert [page.title for page in unpacked.pages] == ["Page 0", "Page 1", "Page 2"]

    def test_a_corruption_knob_still_breaks_the_first_page_only(self):
        """Knobs keep their meaning with the pages input: the first page breaks, the rest stay clean."""
        specs = [bg.PageSpec(title="First"), bg.PageSpec(title="Second")]
        unpacked = bg.unpack_bundle(bg.build_bundle(pages=specs, bad_hole=True))
        assert "{{ a + b }}" in unpacked.pages["First"].markup
        assert "{{ a + b }}" not in unpacked.pages["Second"].markup
