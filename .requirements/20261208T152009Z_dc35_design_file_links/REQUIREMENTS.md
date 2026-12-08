# REQUIREMENTS — DC-35: the click check follows the design's file links

## As Is

- The design's menu entries and footer links are links to other files of
  the export (`Tokens.dc.html`, found on the first real run, DC-10).
  `readDesignAddress` (engine/measure.ts) returns `null` for a same-origin
  href, and `collectDesignNavigation` drops the item, so the design side
  never reports the menu entries.
- The page side does report them (the app's menu is real links), so the
  judge lists the five console menu entries as `only_page` on every
  console screen — noise that can hide real click differences. The DC-10
  project switched the click check off on the two screens where the noise
  dominated (`navigation: false`, measured 8 one-sided lines each).
- The bundle records no file-to-page lookup (page keys are UUIDs; titles
  do not derive the file names — probed 2026-12-08 on the real export).
- A rendered design link's click is a real navigation (probed: no runtime
  interception); the offline renderer answers a sibling path with a plain
  404, so a followed click would land on the 404 body, break the restore
  and cost the screen its navigation record.
- The judge's navigation context resolves a design click's landing
  fingerprint against the measured screens' own fingerprints
  (`navigation_context`), and compares a read link's host/path against
  the config's site hosts (KAN-336). Map contract: `SCREEN_KEYS`,
  per-screen rules in `_contract_screen`.

## To Be

- A map screen may declare `design_file` — the plain file name of the
  design page it compares (`"Tokens.dc.html"`). Owner decision 2026-12-08
  (recorded in the design doc M3e): the mapping comes from the map, not
  from scraping the design tool's internals or from name guessing.
- The collector records a same-origin, non-fragment, http(s) design link
  as a read link naming its file — the resolved path's final segment
  (the design tab sits at the origin root, so `href="Tokens.dc.html"`
  resolves to `/Tokens.dc.html` and the segment is the file name); no
  search is recorded, and a multi-segment path stays unrecorded (not a
  file name the map can declare). It is never clicked. Cross-origin
  links keep KAN-336's host+path; non-http(s), malformed and too-long
  links stay dropped.
- The judge resolves a file item through its context (`design_files`,
  built from the map's marked screens) to a screen destination: `same`
  iff the page link's route equals the screen's route, `differs`
  otherwise, `unmapped` when the file names no declared screen (advisory,
  never a difference). A file declared by several screens is one entry
  when their routes agree (the honest shape: state screens of one page
  share the file and the route) and names nothing when their routes
  differ — the `routes` table's ambiguity rule. The screen's own file
  link resolves to its own route and reads `same` against the page's
  link to itself.
- The map contract shapes `design_file`: non-empty, at most 200
  characters, no whitespace/control character/slash; only a marked screen
  carries it (a marked screen always has a route). Several screens may
  declare one file; the resolution names nothing when their routes
  differ.
- Compatibility: the fidelity record's destination shapes are unchanged;
  `FIDELITY_SCHEMA_VERSION` stays 3. Measured design items gain a third
  shape (`file`), exactly one of landing / host+path / file.

## Requirements

1. **R1 — map declaration.** A screen entry may carry `design_file: <string>`.
2. **R2 — contract.** `design_file` must be a plain file name (1–200
   chars, no whitespace, control character or `/`); only a marked screen
   may carry it (a marked screen always has a route — the counterpart
   rule already requires one, so no separate route rule). A file may be
   declared by several screens; the resolution, not the contract, makes
   a file whose declaring screens' routes differ name nothing.
3. **R3 — collector.** A same-origin, non-fragment, http(s) design link
   is recorded as `{label, kind: "link", file: <final path segment>}`;
   the search is dropped, and a path whose final segment cannot satisfy
   the plain-name shape (multi-segment, empty — a link to the root —,
   longer than 200, whitespace or control character) stays unrecorded,
   so the judge is never handed a file item it would have to refuse.
   Nothing same-origin flat is dropped silently any more.
4. **R4 — judge validation.** A design item carries exactly one of
   `landing`, `host`+`path`, `file`; a `file` item is a link, its value a
   plain file name; a page item carrying `file` is refused (page items
   know routes and hosts only).
5. **R5 — judge resolution.** `navigation_context` builds `design_files`
   from the map's marked screens — regardless of whether the screen
   measured this run or whether its own click check is on (the
   declaration is map knowledge, not measurement knowledge). Same file
   declared with one route is one entry — title when the declaring
   screens agree, `None` (display-only) when they differ — and names
   nothing when their routes differ: the `routes` table's ambiguity rule
   verbatim. `_design_destination` resolves a
   file item to `screen`/`unmapped`; the result classification works
   unchanged. A declaration can move a line's side: a `(label, page)`
   pin for a label that resolves stops filtering and the line reappears
   (loud, never silent). The run-wide context is what carries a
   declaration across screens; the single-screen fallback context
   resolves only its own screen's declaration.
6. **R6 — plan transport.** `design_file` rides in the plan's screen
   entry to the measuring child (no TS consumption needed).

## Acceptance Criteria

- AC-R1: a map with `design_file: "Tokens.dc.html"` on a marked screen
  with a route passes the contract and the loader.
- AC-R2: each broken shape (empty, >200, whitespace, control char, `/`,
  on an unmarked screen) produces a named contract problem; the message
  starts `screen N (<title>):` per the M3d heading rule.
- AC-R3: a rendered same-origin link `href="Tokens.dc.html"` on
  `https://design.test/` is recorded as a file item `Tokens.dc.html` (the
  final segment of `/Tokens.dc.html`); a fragment link and a cross-origin
  link behave exactly as before; a `javascript:` href is still dropped; a
  link resolving to a multi-segment path, to the root (empty segment), or
  to an over-200/whitespace segment stays unrecorded.
- AC-R4: a design item with `file` and a `landing` is refused; a `file`
  value with whitespace or `/` is refused; a page-side item carrying
  `file` is refused (page items know routes and hosts only).
- AC-R5: file → declared screen with matching route + page link to that
  route ⇒ `same`; page link to another route ⇒ `differs`; undeclared or
  ambiguous file ⇒ `unmapped`; a file item against a page button ⇒
  `differs`. Two same-label file items naming different files ⇒ the label
  is ambiguous (`unmapped`). The same file declared by two screens of one
  route resolves to one entry (title `None` when their titles differ —
  display-only); by screens of different routes — including routes that
  differ only by a query — the file names nothing (`unmapped`). A
  declaration on a `navigation: false` screen still resolves for the
  project (map knowledge). A `(label, page)` pin stops filtering a label
  once a declaration resolves it — the line reappears in the record.
- AC-R6: the plan's screen entries carry `design_file` unchanged.

## Testing Plan

Layer allocation (test-development skill): the URL classification
(`readDesignFile`) and the judge's resolution are pure logic — L1. The
collector's file-link cases run against real rendered pages in the
browser spec (L2-ish: the rendered DOM and the page's base URL are part
of the behaviour). The contract rules are L2 (docs ⇄ code / schema
conformance). No L3/L4 claims change: the render pipeline and the report
are untouched.

- TS (collector): extend the collector spec's rendered-page cases —
  same-origin flat link recorded as the final segment; fragment /
  cross-origin / javascript / multi-segment unchanged. Watch each new
  case red before the change.
- Python units (judge): file-item validation cases (design and page
  sides); `design_files` build + the routes-mirroring ambiguity rules
  (one route shared, routes differing, nav-off screen still declares);
  resolution × result classification table; the pin side-flip (a
  `(label, page)` pin stops filtering a label a declaration resolves).
- Contract suite: the shared breakage table gains `design_file` shapes
  through `validate_project` on a copy of the sample project; the
  literal key-set pin in `test_engine_judge_contract.py` gains
  `design_file`.
- Mutation check on the resolution rule (the `same`/`differs` branch):
  one watched mutant.
- Full local suite: compare failing-test SETS against the known Windows
  baseline (trust CI per the standing rule).

## Implementation Plan

1. Judge: `SCREEN_KEYS` + `_contract_screen` rule for `design_file`
   (tests first: AC-R2). Verify: contract cases red → green.
2. Judge: `_side_navigation` third shape, page-side `file` refused
   (tests first: AC-R4). Verify: red → green.
3. Judge: `navigation_context` `design_files` + `_design_destination`
   resolution (tests first: AC-R5, including the pin side-flip).
   Verify: red → green; mutation watch.
4. Collector TS: file-link recording (tests first: AC-R3). Verify: spec
   red → green.
5. Plan transport: assert the entry rides (test first: AC-R6).
6. Full suite + sample pinned-output bytes unchanged (the sample project
   gains no file links, so its digest and records must not move).
