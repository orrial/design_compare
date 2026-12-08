# REQUIREMENTS — M2: offline renderer v2 (DC-11)

Source of truth: REQUIREMENTS `20261125T125704Z_convergence_tool` §3 B
(R-B1..B3) and §4 (their ACs); DC-11 comment 12663 (the R-E2 corrections:
no integrity attributes, embedded-blob serving, dormant jsdelivr
fallback, gstatic-only network, the @babel/standalone observation).
Master plan: implementation-plan step 3 (M2). Integration target: M1b
(DC-10) — the real-export smoke is that ticket's acceptance item, not
executable in this repo (R-I1).

## 1. As Is

- `engine/ingest.py` (M1, merged) is the only engine module: strict
  unpack, UUID normalization, digest, refresh CLI. `Page` carries
  `title`, `markup` (raw UUIDs), `normalized_markup`,
  `resources` (`Resource(placeholder, mime, content)`, placeholder-keyed),
  `ext_pairs` (`(url, placeholder)`), `ds_vars`. The raw page shell HTML
  and the raw UUID→resource pairing are **not retained** — masking
  consumes them and discards both. `Resource` is constructed
  **positionally** at the masking site, so any new field must be added
  last.
- `tests/bundle_generator.py` builds the valid two-page fixture. Its
  markup references the runtime/font UUIDs only through inert
  attributes (`data-runtime`, `data-asset`) and declares the fixture
  face (Schibsted Grotesk) in an `@font-face` pointing at a fixture
  fonts.gstatic.com URL — but **no executable runtime exists**: a
  browser opening the fixture page makes no page-driven network request
  (the only fetch Chromium itself fires is the automatic same-origin
  `/favicon.ico`, which the serving contract 404s like the predecessor).
- The predecessor renderer `e2e/helpers/design_render.ts` (KAN-227)
  established the carried discipline: fake `https://design.test` origin,
  a pure `answer()` router, blocked-URL recording, `assertNoBlocked`,
  `document.fonts.load()` per face (`assertFontsLoaded`), `FROZEN_CLOCK`
  = `Date.UTC(2026, 0, 1)`, `settleLayout`, the CORS header on every
  fulfilled answer, the same-origin-unknown 404 branch, and the
  `data:`/`blob:` passthrough. Its serving contract — unpkg runtime
  files from `node_modules`, integrity attributes, the pinned css2
  stylesheet — is **dead** for the bundled export (research §8 item 7 /
  DC-18): react bytes are embedded per page, pages carry no integrity
  attributes, no css2 request occurs, and the only real render-time
  network is the pages' inline `@font-face` Google-Fonts URLs.
- CI is deliberately Python-only (`ci.yml`): suite list pinned by
  `test_e2e_design_compare_ci_contract.py` — whose `check_ci` enforces
  one direction only (tuple ⊆ workflow list), so a suite added to
  `ci.yml` but forgotten in the tuple would pass today.
- No Node/npm exists on this machine's PATH (memory note
  `scratch-node-for-playwright-recipe` documents the portable-node
  recipe; Chromium 1243/1248 already sit in the shared Playwright
  cache). The predecessor pins `@playwright/test` 1.64.0 (repo-proven).
- The master spec's R-B1 letter says the renderer serves embedded
  resources "by their normalized ids"; the served page's runtime asks by
  the **raw** nested-manifest UUIDs its own markup carries (the
  `dc-res-N-K` placeholders are digest-side only).

## 2. To Be

- **`engine/render.py` (new, Python half)** —
  `render_manifest(unpacked, title)` produces the one unpack-authoritative
  input the TS renderer consumes: `{schema_version: 1, title, shell_html,
  resources: [{uuid, mime, content_base64}] (nested-manifest order),
  cdn_urls}`. Unknown title fails naming it. Plus the **shared URL↔family
  contract core**: `font_pins(css)` (parse `@font-face` url↔family pairs),
  `page_font_pins(markup)` (the same parse over page markup), and
  `font_source_problems(source_pins, files_dir, page_pins)` — every
  Google-Fonts URL the pages reference must be pinned exactly once with
  the exact family, and each pin's file must exist at `files/<basename>`.
  A tiny CLI (`python engine/render.py <bundle> <title> <out.json>`,
  loading `ingest.py` by path beside itself) is the TypeScript side's
  spawn surface — one command builds a page's render manifest. (The L3
  spec needs a probe bundle too, so it spawns
  `tests/build_render_fixture.py`, which calls the same
  `render_manifest`.)
- **`engine/ingest.py` (additive)** — `Page.raw_html` (the decoded page
  shell, sections embedded) and `Resource.uuid` (the raw manifest key,
  added as the **last** field). Digest and normalized outputs
  byte-unchanged.
- **`tests/bundle_generator.py` (additive)** — `render_probe=True` knob:
  injects an executable probe script into both pages' shells (it mounts
  the nested template, fetches the page's runtime and font UUIDs
  origin-relative and sets the heading's font-family to the fixture
  face). Default off → ingest fixtures
  byte-stable.
- **`engine/render.ts` (new, TS half, Playwright)** — the ported
  renderer with the contract replaced (R-B1): serves the page shell at
  the fake origin root; answers `/<uuid>` from the render manifest's
  resources with the entry's mime; answers pinned Google-Fonts URLs from
  the font source; refuses the page's jsdelivr/ext URLs with the
  embedded-blob-broke message naming the URL; refuses every other
  outside URL naming it; records and fails via `assertNoBlocked`.
  Carried verbatim: `FROZEN_CLOCK`, `assertFontsLoaded`
  (`document.fonts.load()` per face, never `fonts.ready`/`check()`),
  `settleLayout` (root selector parameterized), the CORS header on
  every fulfilled answer, the same-origin-unknown 404 branch, the
  `data:`/`blob:` passthrough, method-agnostic answering. A render
  manifest with an unknown `schema_version` fails naming it. Viewport
  and the other display settings are options. `openPage` creates the
  design's context and seals it: request interception plus a per-render
  network sink as its proxy, WebRTC and WebTransport refused, outside
  `favicon.ico` requests recorded. R-B2's project viewport has no source
  yet (the M6a config has no viewport field; M3b decides how it relates
  to the map's `viewport` key).
- **`engine/render.spec.ts` (new, L3)** — recorded-network render of the
  fixture bundle in Chromium (built by `build_render_fixture.py`): only uuid
  + pinned-font requests answered; jsdelivr probe fails naming the URL;
  unknown outside URL fails naming it; fonts happy path real; broken
  font pin fails naming the face.
- **Sample font source** — `engine/samples/fonts` gains `fonts.css` and
  one tiny valid woff2 under `files/` (rebuilt by
  `tests/fixtures/make_font_fixture.py`) so Chromium actually parses the
  served font; a 200-with-garbage would make the happy path fiction.
- **engine TS home** — `engine/package.json` (`@playwright/test` pinned
  to the predecessor-proven 1.64.0), `tsconfig.json`,
  `playwright.config.ts`, committed lockfile; `engine/node_modules/`
  gitignored. No portal terms (R-F1), no real export or personal data
  (R-I1).
- **Python suites** — `tests/unit/test_engine_render.py` (L1) and
  `tests/integration/test_engine_render_contract.py` (L2: render.ts
  text pins on the predecessor pattern — serving branches, CORS header,
  404 branch, `data:`/`blob:` passthrough, fonts.load discipline, no
  babel/unpkg/jsdelivr answer, `FROZEN_CLOCK`, manifest version
  refusal; package↔lock pin; the sample project's URL↔family contract with
  the edited-URL and edited-family mutations); additive cases in
  `test_ingest.py` and `test_bundle_generator.py`.
- **Docs** — the master spec's R-B1 served-ids wording stays as it is;
  the difference is put to the owner (R9).

## 3. Requirements

1. **R1 — Render manifest.** `render_manifest` maps a strict unpack +
   title to the JSON render plan: `schema_version` is `1`; `shell_html`
   is the page's exact decoded payload; resources keep nested-manifest
   order with raw UUIDs and decoded bytes; `cdn_urls` are the page's
   ext ids in order. An unknown title raises naming the title. The CLI
   writes one page's manifest to a file and fails exit 1 naming the
   failure, the ingest CLI's own contract.
2. **R2 — Ingest render fields.** `Page.raw_html` and `Resource.uuid`
   (last field) exist and are additive only: no digest byte changes,
   all existing ingest tests stay green unchanged.
3. **R3 — Fixture render probe.** The knob adds a real fetch probe to
   both fixture pages; the default build is byte-identical to today's;
   probe-on pages still ingest clean — the probe script holds no `{{`
   sequence (hole scan), adds no second ds-vars style block (canvas
   check), adds no `__bundler/` tag (section scan), and passes the
   residual-UUID scan.
4. **R4 — Serving contract (R-B1).** From the fake origin: the shell at
   the root; `/<uuid>` answered with the matching resource's bytes and
   mime; pinned Google-Fonts URLs answered from the font source
   (CORS-carrying); same-origin paths naming neither the shell nor a
   resource get the predecessor's 404 (not a refusal; the design origin's
   `/favicon.ico` is dropped by Playwright and ignored); `data:`/`blob:` pass
   through; any HTTP method gets the same answer. `openPage` creates the
   design's browser context itself. Interception covers the whole context
   — popups included — and every WebSocket the page or a popup opens is
   refused and recorded. Whatever passes interception (worker sockets,
   shared-worker fetches, FedCM, worklet modules, TURN over TCP,
   loopback) reaches a per-render network sink that forwards nothing and
   records the target, so it fails the run too. WebRTC and WebTransport
   are refused in the page and its frames, each attempt recorded. An
   outside `favicon.ico` asked by the design tab or its frames is
   recorded. The sink closes with the context and when opening fails.
   Known unrecorded, nothing leaving: a `favicon.ico` from a dedicated
   worker or popup, WebTransport inside a worker (design doc: open for the owner). Outside-origin
   requests: the page's jsdelivr/ext URLs refused (embedded-blob-broke
   message naming the URL); every other outside URL refused naming it;
   `assertNoBlocked` fails naming every refused URL.
5. **R5 — Headless render (R-B2).** Chromium at the given viewport under
   the frozen clock; the fonts discipline carried (`document.fonts.load()`
   per face, fail naming the face; never `fonts.ready`/`check()`); the
   layout settle fails when no element sits under its root selector.
6. **R6 — Font source contract (R-B3).** The shared contract core runs
   on the sample font source against the sample pages; editing a
   pin's URL or its family makes it fail (both mutations asserted); an
   unpinned page URL fails naming the URL; a missing pin file fails
   naming it; two pins sharing a `files/` basename fail naming both
   URLs; a non-plain-name basename (separators, leading dot,
   `?`/`%`/`..`) fails naming the URL, while a leading `-` or `_` is
   plain; a pin no page references is allowed. Every `url()` of a rule
   counts, CSS comments do not, and both halves parse the same way; the
   renderer also refuses two URLs sharing a file name.
7. **R7 — @babel/standalone decision.** No renderer pin, no special
   case: a live CDN transpile fetch hits the outside-request guard and
   fails the run naming the URL. The contract suite asserts the
   answered set contains no babel/unpkg/jsdelivr entry. The runtime's
   catch behavior on a refused fallback fetch joins DC-10's smoke
   confirmation list.
8. **R8 — CI lockstep.** The new Python suites join `ci.yml` and the
   `CI_TEST_FILES` tuple in one edit, and the lockstep claim is made
   true rather than reworded: `check_ci` gains the reverse direction
   (workflow list ⊆ tuple) plus its own mutation case; the L3 spec
   stays out of CI until M6c (DC-22) — no browser install in this
   repo's CI now.
9. **R9 — Master spec untouched.** R-B1's "normalized ids" letter
   differs from what a served page asks for (raw UUIDs). No owner
   confirmation of new wording is recorded, so the master is not edited:
   the design doc and the PR put the amendment to the owner.
10. **R10 — Engine home hygiene.** All new engine code lives under
    `engine/`; TS deps pinned in a committed lockfile; `node_modules`
    gitignored; Google docstrings/ruff 0.17.0 on the Python side.
11. **R11 — Fit with M6a (DC-20, merged during this task).** The sample
    project's config-driven run gains the M2 Python stages: every sample
    page gets a render manifest and the sample font source is judged
    against the faces those pages reference. There is one committed font
    source (the sample's), shared with the L3 spec. M6a's engine sweep
    and no-fetch-client scan skip exactly the gitignored top-level
    folders `node_modules`, `test-results` and `playwright-report`.

## 4. Acceptance criteria

- **AC-1 (R1):** on a fresh fixture build, `render_manifest`'s
  `schema_version` is `1`, `shell_html` equals the page's decoded
  payload; resources match the nested manifest order one-to-one
  (UUID-shaped `uuid`, bytes decoding to the generator's payloads,
  mimes per entry); `cdn_urls` equal the two jsdelivr URLs in ext
  order; unknown title fails naming it; the CLI writes exactly that
  JSON to the given path and fails exit 1 naming the cause on any
  ingest failure or unknown title.
- **AC-2 (R2):** `page.raw_html` is the gzip-decoded page entry bytes;
  `resource[i].uuid` pairs positionally with the nested manifest keys;
  the full existing ingest suite passes unchanged (digest untouched).
- **AC-3 (R3):** `build_bundle(render_probe=True)` shells contain the
  probe script on both pages and ingests clean (hole scan, ds-vars
  count, section set, residual-UUID scan all pass); the default build
  is byte-identical to the pre-change build.
- **AC-4 (R4, L3 in Chromium):** the recorded network of a rendered
  probe page partitions into answered (exactly the uuid requests plus
  the pinned gstatic URL), refused (none on the happy path), and 404'd
  (an unknown same-origin path); a jsdelivr
  fetch fails the run with the embedded-blob-broke message naming the
  URL; a popup to an outside URL and a WebSocket each fail naming the
  URL; a worker's WebSocket, a shared worker's fetch and a loopback
  request from a worker are each recorded at the sink and fail the run;
  a WebRTC attempt sends no datagram and is recorded; a WebTransport
  attempt is recorded with its URL; an outside `favicon.ico` is recorded;
  the sink's listener closes with the context and when opening fails; a
  font source with two URLs sharing a file name is refused naming both; the
  context takes the caller's display settings; a settle with nothing
  under its selector fails; a POST is answered like a GET; each resource
  arrives with its exact bytes; both parsers give the shared case table's
  answers; an unknown outside
  URL fails naming the URL; a fixture page
  requesting an unpinned Google-Fonts URL fails naming the URL.
- **AC-5 (R5/R6, L3):** `assertFontsLoaded` passes for the fixture face
  against the served woff2; a deliberately broken font pin (missing
  file) fails the render naming the face.
- **AC-6 (R6/R7, L2):** the contract suite fails on: a pin's URL edited,
  a pin's family edited, the fonts.load discipline removed from
  render.ts, the CORS header dropped, the same-origin 404 branch
  removed, the `data:`/`blob:` passthrough removed, the sink proxy or its
  loopback rule removed or overridable, the sink's record or close
  removed, the refused-API list, its application, its throw or its record
  removed, the favicon watch or its record removed, a
  babel/unpkg/jsdelivr entry added to the answered set, the manifest
  schema-version refusal removed, manifest schema key drift, and a
  package.json playwright version that disagrees with the lockfile.
- **AC-7 (R8):** `check_ci` enforces the suite list in both directions
  (its new reverse-direction mutation fails when a suite is added to
  one side only); the updated list matches the collected suites; the
  full Python suite is green locally on 3.11 and green in CI
  (Windows-local failures trust CI per the standing rule).
- **AC-8 (R9):** the master spec is byte-identical to `main`; the design
  doc lists the served-ids difference among the open R-B1 shortfalls.
- **AC-9 (R10):** `ruff 0.17.0` clean on every touched Python path;
  `engine/node_modules/` gitignored.
- **AC-10 (R11):** loading the sample config alone yields a render
  manifest for both sample pages and a problem-free font source; editing
  the sample `fonts.css` URL or family fails naming it; a banned term
  planted in a top-level install/output folder is not reported, while
  one in a deeper same-named folder still is; a committed file in one of
  those folders fails the contract.

## 5. Testing plan

Layers per the repo's test-development standards; lowest layer that
proves each claim.

| Layer | What | Where |
| --- | --- | --- |
| L1 unit | render-manifest mapping + CLI, font-pin parsing, contract-core problem cases (each named breakage), generator knob, ingest additive fields | `tests/unit/test_engine_render.py`, additive cases in `test_bundle_generator.py` / `test_ingest.py` |
| L2 contract | render.ts text pins (serving branches, CORS, 404 branch, `data:`/`blob:`, fonts.load, no babel/unpkg/jsdelivr answer, `FROZEN_CLOCK`, version refusal, the sink, refused-API and favicon-watch pins), manifest schema keys, package↔lock pin, sample-project render manifests and URL↔family contract incl. the two R-B3 edit mutations | `tests/integration/test_engine_render_contract.py` |
| L2 contract (M6a's suite) | the sweep's skip of the three top-level folders, and that none of them holds a tracked file | `tests/integration/test_engine_project_agnostic_contract.py` |
| L3 subsystem | popup, WebSocket, sink, WebRTC, WebTransport and favicon refusals; sink lifetime; display settings; router table and shared parser cases; frozen clock as the page sees it; recorded-network render in Chromium against the fixture bundle + font source on disk (manifest built by `build_render_fixture.py`): happy path, jsdelivr probe, unknown-URL probe, unpinned-font probe, broken-pin probe, fonts happy + broken-face | `engine/render.spec.ts` (local; joins CI with M6c) |
| mutation checks (hand) | drop the jsdelivr refusal branch (L2 pin red), drop the CORS header (L2 red), remove the 404 branch (L2 red), flip a pin family (contract core red), serve resource bytes without the entry mime (L3 red), add a suite to ci.yml only (reverse check_ci red), plus one per network-seal and parser rule added in review | each makes a named test fail |

The L3 spec drives Chromium through Playwright Test; its bundle comes
from the shared Python generator via `tests/build_render_fixture.py`
(spawned by path — the established loader pattern in reverse), so the
fixture source of truth stays single. M3b note: one spawn per rendered page is
fine at M2's scale; a batch mode is M3b's call, not M2's.

## 6. Implementation plan

1. Design doc M2 section, this REQUIREMENTS, step file + regenerated
   index; reviewer pass. Verify:
   `regenerate_step_index.py` exits 0; reviewer findings applied.
2. Ingest additive fields — tests first (`test_ingest.py`), watch red,
   implement (`Resource.uuid` last), watch green; full ingest suite
   unchanged green.
3. Generator `render_probe` knob — tests first
   (`test_bundle_generator.py`), red → green; byte-stability case green.
4. `engine/render.py` — L1 tests first (`test_engine_render.py`), red →
   green; ruff clean.
5. `engine/render.ts` port, then the L2 contract suite pin-by-pin (each
   pin watched red by hand-mutating the file before the suite is
   finalized).
6. L3 spec + font fixture + portable node; run Chromium locally. Verify:
   spec green including every refusal probe.
7. CI lockstep edit + `check_ci` reverse rule; full local suite on 3.11.
   Verify: contract tests + full run green.
8. Serena memory `m2_offline_renderer`; commit, push, PR (product
   context for the PO in the body); Jira implementation comment; watch
   checks and review comments until merge (never merging myself).
