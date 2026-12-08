---
id: dc35_design_file_links
depends_on:
  - m1b_first_project
  - m3b_measuring_spec
  - m4c_fidelity_contract
---

# DC-35: the click check follows the design's file links

Goal: the click check reads the design's file links. A map screen
declares its design page's file name; the collector records same-origin
design links as read links naming their file; the judge resolves them
against the map and compares routes like a fingerprint landing, so the
five console menu entries stop reading as "only on the page".

Atomic stages (each verifiable on its own):

1. Design doc M3e and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. Judge contract: `design_file` in `SCREEN_KEYS` and its shape rules
   (marked only, plain name), tests first. Verify: watched red, then
   green; sample map unchanged.
3. Judge validation: the third design-item shape (`file`), page-side
   `file` refused, tests first. Verify: watched red, then green.
4. Judge resolution: `design_files` in the context (routes-mirroring
   ambiguity: one route shared resolves — title `None` when the
   declaring screens' titles differ — differing routes name nothing),
   resolution to `screen`/`unmapped`, ambiguity rules, pin
   side-flip, tests first. Verify: watched red, then green; one watched
   mutant on the same/differs branch.
5. Collector: same-origin http(s) links recorded as file items,
   tests first in the collector spec. Verify: watched red, then green;
   the fragment/cross-origin cases unchanged.
6. Plan transport assertion. Verify: red → green.
7. Full local suite; sample pinned output byte-identical. Verify:
   failing-test set unchanged vs the Windows baseline.

Implementation notes (2026-12-08, branch `dc35-design-file-links`):

- Stages 2-4 (judge): `engine/judge.py` gained `_FILE`
  (`[^\s\x00-\x1f\x7f-\x9f/]{1,200}` — the full Unicode Cc class, so the
  contract's "no control character" wording is literally true; the
  pre-existing `_ROUTE` deliberately keeps its narrower class),
  `design_file` in `SCREEN_KEYS`, the third `_side_navigation` design
  shape (`file` exclusive of `landing`/`host`/`path`, page items refuse
  it), `design_files` in `navigation_context` (built from the map alone,
  ambiguity mirroring the `routes` table: one route shared → one entry,
  title `None` display-only on title conflict, differing routes —
  query variants count as different — name nothing once ambiguous),
  `_design_destination` resolving file → declared screen → `screen`
  with the route (else `unmapped`), the ambiguity tuple carrying
  `file`, and `_contract_screen` shaping `design_file`.
- Stage 5 (collector): `engine/measure.ts` gained `readDesignFile`
  (same-origin http(s) only; resolved path's final segment; the search
  dropped; multi-segment, empty and shape-failing segments stay
  unrecorded; the plain-name regex mirrors `_FILE` exactly), the link
  branch records a file when `readDesignAddress` returns null, `file`
  items are pushed in the items loop without being clicked (mirroring
  the host/path branch), `DesignNavItem` gained `file?: string`.
  `engine/collector.spec.ts`: one server-backed test pins the flat
  file name, the dropped search, subfolder/root/cross-origin/
  bad-host/over-cap/`javascript:`/fragment rows and the never-clicked
  shape; mutation analysis showed the origin-check and cap mutants
  would have survived without the bad-host and over-cap rows — added.
- Stage 6: `tests/unit/test_engine_measure.py` pins `design_file`
  riding the plan unchanged (deep-copied map).
- Stage 7: TS suite 15 collector + full Playwright 80 green (one
  first-run failure was test-in-parallel contention, green alone —
  the standing no-parallel-tests rule); CI-list pytest run compared
  against the Windows baseline; sample pinned outputs unmoved.
- Reviews: system-design 3 passes (converged; blockers folded:
  declared-once broke the state-switcher shape → routes-mirroring;
  pathname leading-slash contradicted the flat-name rule → final
  segment). Code reviews 2 passes: judge pass folded a control-char
  test-row blocker (mutant killing) + the Cc-class extension +
  docstring/fallback/line-wrap nits; collector pass APPROVE'd with
  two surviving-mutant rows + the `javascript:` pin, folded.
