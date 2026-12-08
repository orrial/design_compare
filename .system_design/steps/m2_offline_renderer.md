---
id: m2_offline_renderer
depends_on:
  - m6a_config_schema
---

# M2: offline renderer v2 — jsdelivr + gstatic answered from disk (DC-11)

Goal: render unpacked design pages headless with zero unexpected
network (R-B1..B3). The renderer serves the pages' embedded blobs by
their raw ids and the pages' Google-Fonts URLs from the project's font
source, refuses the dormant jsdelivr fallback and every other outside
URL naming it, and carries the `document.fonts.load()` discipline.

Atomic stages (each verifiable on its own):

1. Design doc M2 section (To Be: the two-half engine — Python render
   manifest + TS renderer; serving contract incl. same-origin 404,
   CORS header, `data:`/`blob:` passthrough; font source format +
   derivation rules; the babel decision; CI boundary). Verify: matches
   REQUIREMENTS §3 B; system-design reviewer findings applied.
2. Master-spec R-B1 sync (docs-only): "normalized ids" → the raw
   nested-manifest UUIDs the served pages reference, with an amendment
   note citing DC-11 comment 12663 (DC-29 precedent). Verify: no other
   master wording changed.
3. Ingest additive render fields (`Page.raw_html`, `Resource.uuid` as
   last field), tests first. Verify: new tests red → green; existing
   ingest suite unchanged green (digest byte-untouched).
4. Generator `render_probe` knob, tests first. Verify: red → green;
   default build byte-identical to the pre-change build; probe pages
   pass hole scan, ds-vars count, section set, residual-UUID scan.
5. `engine/render.py` — render manifest (versioned), the shared
   URL↔family contract core, and the small CLI spawn surface, L1 tests
   first. Verify: red → green; ruff 0.17.0 clean.
6. `engine/render.ts` port + `engine/render.spec.ts` (L3, Chromium,
   portable node) + engine TS home (package/tsconfig/lockfile). Verify:
   recorded-network happy path plus every refusal probe green locally.
7. L2 contract suite `tests/integration/test_engine_render_contract.py`
   pin-by-pin, each pin watched red by hand-mutating render.ts. Verify:
   the edited-URL and edited-family mutations (R-B3 ACs) each fail the
   suite naming the breakage.
8. CI lockstep: new Python suites into `ci.yml` + `CI_TEST_FILES` in one
   edit; `check_ci` gains the reverse direction (workflow list ⊆ tuple)
   with its own mutation case; L3 stays out of CI until M6c (DC-22).
   Verify: ci contract test green both directions; full local suite
   green on 3.11.
9. Regenerated step index; implementation notes appended here. Verify:
   `python scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-11 (parent DC-1, blocked-by DC-9 [Done], blocks
DC-13); REQUIREMENTS `.requirements/20261125T125704Z_convergence_tool/`
M2 + §3 B (R-B1..B3) + §4 ACs; scope corrections DC-11 comment 12663
(R-E2); task REQUIREMENTS
`.requirements/20261127T143233Z_m2_offline_renderer/REQUIREMENTS.md`;
predecessor discipline `e2e/helpers/design_render.ts`; research
`docs/research-claude-design-artifacts.md` §8 item 7.

## Implementation notes

- Landed 2026-11-27 on branch `worktree-alice-dc11` (PR to `main`).
- Design review round 1 (system-design-reviewer): 10 findings, none
  blocking — all applied: same-origin 404 + favicon accounting, master
  R-B1 served-ids sync, CORS-header + 404 L2 pins, `check_ci` reverse
  direction, render-manifest `schema_version` + refusal, font-source
  derivation rules (basename collisions, plain-name shape, unreferenced
  pins allowed), concrete CLI spawn surface, overview sentence reword,
  babel catch-behavior on DC-10's smoke list, garbled-sentence fix.
- Stages 3-7 landed test-first. What the plan did not foresee:
  - The render probe first sat inside the markup and never ran (the
    markup travels as a JSON string). It moved to the page shell, which
    mounts the template; the probe build escapes `</` in that string so
    the browser parser cannot cut the section.
  - L2's comment stripper must only drop whole-line comments: the route
    glob `"**/*"` opens a "block comment" for a naive regex.
  - Mutation watch on the contract core found two tests a weaker rule
    still satisfied (non-plain name, URL pinned twice); both now assert
    the named reason.
  - The L3 happy path also asserts each uuid's served mime: the probe's
    `fetch()` calls alone would pass with any mime.
- DC-20 (M6a) merged mid-task. Reconciled here: the one committed font
  source moved to `engine/samples/fonts` and the sample run covers the
  M2 Python stages; M6a's engine sweep skips the gitignored top-level
  `node_modules` / `test-results` / `playwright-report`.
- Stage 8: `check_ci` holds the suite list in both directions.
- Design review of the M6a reconciliation (system-design-reviewer, 9
  findings): viewport and sweep-scope wording corrected; sample bundle
  recorded as manifest-only (M3b makes it bootable) with the
  cross-canvas title rule; CI-rule sentence narrowed; Python-only fetch
  ban recorded; tracked-file check added for the unswept folders.
- Network seal: a docs check plus a probe showed that tab-level routing
  misses popups' first requests and all WebSockets (both reached the real
  network). Interception moved to the context, WebSockets are refused,
  and `openPage` requires a context with no tab — a change from the
  predecessor that M3b must follow.
- Verified locally 2026-11-27: the 15 CI suites on Python 3.11 (1386
  passed), `npm --prefix engine test` (5/5 Chromium), six hand mutations
  all red. `ruff 0.17.0` clean except one pre-existing RUF015 line in
  the CI contract suite (DC-22's).
- Rebuild the L3 setup: portable Node, `npm ci` in `engine/`, `python`
  (or `RENDER_PYTHON`) on PATH for the fixture builder.
- Code review (2026-11-28) found the seal still leaky: worker and service
  worker sockets, shared-worker fetches, FedCM, audio worklets and
  TURN-over-TCP passed routing. Supersedes the note above: `openPage` now
  takes the browser, creates the design's context itself with a loopback
  network sink as its proxy, refuses WebRTC and WebTransport (recorded),
  and watches the protocol for `favicon.ico`, which Playwright drops
  before routing. M3b opens the design through this call and closes the
  returned context.
- Same review: Google file names may start with `-` (real IBM Plex Mono);
  both parsers read every `url()` and ignore CSS comments, held together
  by `tests/fixtures/font_pin_cases.json`; the renderer refuses two URLs
  sharing a file name; a settle with nothing under its selector fails.
- Open for the owner (design doc, M2): host-only naming for sink hits,
  past-routing requests for embedded resources failing, WebRTC recorded
  by API name, two unrecorded (nothing-leaves) cases, one-rule-per-URL
  for Google's repeated CSS.
- Final reviews: code review APPROVE, design review converged. Verified
  locally 2026-11-28: the 15 CI suites on Python 3.11 (1421 passed),
  31/31 Chromium; ruff clean but for the same RUF015 line. Hand mutations:
  16 of 21 ran, all red; the run was stopped for low memory before the
  WebTransport, favicon, two sink-lifetime and empty-settle cases.
- Stage 2 withdrawn 2026-11-29: DC-11 records no owner acceptance of new
  R-B1 wording, so the master amendment was reverted and the served-ids
  difference joined the open items for the owner.
