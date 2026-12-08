# Font source

The project font source the config's `font_source` names. The engine
checks that the folder exists when it loads the config (M6a); its content
contract is R-B3 (M2):

- `fonts.css` holds one `@font-face` rule per pinned font, with `src:`
  set to the exact Google-Fonts URL the design pages reference.
- `files/` holds the woff2 files, each named by its URL's last path
  segment.

Every Google-Fonts URL the pages reference must be pinned once, with the
same family name. Two pins may not share a file name. A pin no page
references is allowed. `engine/render.py` judges these rules
(`font_source_problems`).

The sample woff2 is a four-glyph stand-in, rebuilt with
`tests/fixtures/make_font_fixture.py`.
