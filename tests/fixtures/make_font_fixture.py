"""One-time generator for the M2 fixture font (dev-env tool; output committed).

Builds a minimal valid TrueType font (four glyphs) and saves it as woff2
under the sample project's font source (``engine/samples/fonts``), so
Chromium's font parser accepts the bytes the offline renderer serves
(DC-11). The font's internal family name is irrelevant: the browser
matches the ``@font-face`` rule's family, so the file only needs to parse.

Run it by hand when the fixture must be rebuilt. It needs fontTools,
which no suite and no CI job imports::

    uv run --with fonttools python tests/fixtures/make_font_fixture.py
"""

from __future__ import annotations

import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "engine" / "samples" / "fonts" / "files" / "example-Regular.woff2"


def main() -> int:
    """Build the fixture font and write it into the sample font source.

    Returns:
        The process exit code: 0 on success.
    """
    # Imported here: only a by-hand rebuild needs fontTools, and a
    # top-level import would make this module unusable without it.
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    glyphs = [".notdef", "g0", "g1", "g2"]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyphs)
    builder.setupCharacterMap({ord("a"): "g0", ord("b"): "g1", ord("c"): "g2"})

    # One solid box for every mapped glyph and an empty .notdef: the
    # shapes are never compared, only parsed.
    solid = TTGlyphPen(None)
    solid.moveTo((0, 0))
    solid.lineTo((500, 0))
    solid.lineTo((500, 700))
    solid.lineTo((0, 700))
    solid.closePath()
    empty = TTGlyphPen(None).glyph()
    builder.setupGlyf({".notdef": empty, "g0": solid.glyph(), "g1": solid.glyph(), "g2": solid.glyph()})
    builder.setupHorizontalMetrics({glyph: (600, 50) for glyph in glyphs})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "DesignCompareFixture", "styleName": "Regular"})
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWeightClass=400)
    builder.setupPost()

    builder.save(OUT)
    print(f"written {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
