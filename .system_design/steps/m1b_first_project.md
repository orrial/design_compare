---
id: m1b_first_project
depends_on: []
---

# M1b: the first project and the fixes its real export forced (DC-10)

Design: `docs/SYSTEM_DESIGN-design-compare.md`, section "M1b". The project
files live in the first project's own repository.

Engine stages:

1. Ingest decodes HTML entities in page titles (test first).
2. Record the renderer smoke's findings in the design document.

## Implementation notes

2026-12-04, branch `dc10-first-project`, one PR (the first project's own PR is in its repository).

- **Title fix (R11).** `ingest._read_title` decodes entities once with `html.unescape` and refuses a title holding
  any Unicode category C character, a line or paragraph separator, `<` or `>`. A shared case list in
  `tests/unit/test_ingest.py` holds it equal to the judge's `is_title` character rule. Watched 19 cases fail first.
  Numeric references to code points HTML discards (`&#1;`) vanish in decoding instead of failing.
- **Renderer smoke on the real export (31 of 31 pages, Chromium, Windows).** Nothing refused, nothing at the sink,
  four required faces loaded. A normal render asks for no embedded file over the network: the page unpacks its own
  sections into `blob:` URLs. Removing the page's copy of its runtime makes it ask by raw id, which the renderer
  serves. Removing the embedded React or ReactDOM makes it ask jsdelivr: refused with the "live CDN fallback"
  message, nothing mounts. `@babel/standalone` is never requested. R-B1's "normalized ids" wording describes that
  fallback path only; the master wording is the owner's to change.
- **Digest equality (R3).** Both real exports give byte-identical `ingest digest` output, sha256
  `647099af427980d9750daf9f39c6b5a184bbf558053d3843f566ee881ec87cd0` (31 pages).
- **Found by the first full run:** one engine checkout cannot run two comparisons at once, and the measuring
  failure message hides the failed-screen list (both in the design section, "Limits").
- **Tests:** engine unit suite as CI runs it, 16 failures on this Windows machine, all from the environment (a
  `hypothesis` internal error, `WinError 87` starting two real child processes, the known env-var errors); the
  title tests and everything else pass.
