# M3b — the measuring spec: TypeScript measures while the app runs (DC-13)

Task: DC-13 (Jira). Milestone M3b of the convergence-tool plan
(`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`,
R-C2 plus the R-F config and R-G workflow surfaces it touches).
Requirements settled 2026-11-29: the owner approved every decision in
§2.7 (batched AskUserQuestion, 2026-11-29 — all options ticked as
recommended).

## 1. As Is

- `engine/run.py` starts the app (a 5-second exit window means
  "started"), ingests the export into per-canvas design digests, then
  runs the judge on whatever `*.measure.json` files sit in
  `--measure-dir`. Nothing writes them: every run ends
  `judge: 0 projects, 0 screens compared, 0 findings, 0 errors` plus the
  "nothing was measured" notice, exit 0.
- The renderer (M2, `engine/render.ts`) opens one design page offline
  (`openPage`, `assertNoBlocked`, `assertFontsLoaded`, `settleLayout`,
  `FROZEN_CLOCK`) but no caller measures anything.
- The map (M3a) has no `viewport` or `nav_scope` keys; the judge (M3c)
  already accepts both at screen level, and
  `tests/integration/test_engine_judge_contract.py` pins
  `JUDGE.SCREEN_KEYS == MAP._SCREEN_KEYS | {"viewport", "nav_scope"}`.
- The config (M6a) has no app address and no viewport field;
  `login_storage_state_paths` keys are free actor names — the sample
  keys an `owner` that no persona uses.
- The reusable workflow (M6b) sets up only Python 3.12; the
  `design-compare-dry-run` job therefore runs an engine that measures
  nothing.
- The committed sample bundle is the generator's default build: it
  mounts nothing and has no `#dc-root`, so it cannot be measured; the
  sample map's `card` design selector (`#dc-root main > p`) names an
  element that build does not draw (the `<p>` sits inside `<sc-if>`),
  and its `prepare` hides a `.sample-banner` that does not exist.
- The predecessor's measuring machinery lives unported:
  `e2e/helpers/design_measure.ts` (the collector),
  `e2e/helpers/design_render.ts` (`waitForDesign`, `runDesignSteps`),
  `e2e/tests/design_compare.spec.ts` (the per-screen flow), against the
  judge's already-ported record shapes (M3c design doc, "Record
  shapes").
- Hand-offs owed by this ticket: DC-12 comment 12684 (`viewport` +
  `nav_scope` join the map contract with their cases), DC-14 comment
  12715 (address echo, `schema: 2`, project = browser name, one address
  per file, a stale design selector stays a failed run), DC-21 comments
  12722 + 12731 (measuring joins `run.py` while the app is up; failures
  fail the run; old `*.measure.json` removed first; a configured browser
  with no measurement fails the run; readiness replaces the 5-second
  window behind the same failure, respecting the fetch-client ban; the
  sample server's `/alpha` → `/alpha/` redirect; the reusable workflow
  gains Node + the browser, SHA-pinned, safety-rule tests updated in the
  same change), DC-11 comment 12738 (the renderer call contract:
  `openPage` per screen, `assertNoBlocked` after the last measurement,
  explicit display settings, frozen clock does not freeze the time zone;
  a browser-bootable sample with `#dc-root`; unique titles across
  canvases; run `npm test` after any renderer or Playwright change).

## 2. To Be

A **measuring stage** joins `engine/run.py` between the app start and
the judge. While the app is up, it drives a Playwright Test run
(`engine/measure.spec.ts` + `engine/measure.ts`, Node) that, for every
marked screen in the map, opens the design offline (M2's renderer) and
the real app page at the same viewport and writes one
`<browser>.measure.json` per configured browser into the measure dir.
TypeScript measures; nothing judges in the browser. The run fails when
measuring fails; differences remain advisory findings for the judge.

Config: a required `app_origin` (where the app answers), an optional
`viewport` (the project's default screen size). Map: screen-level
`viewport` and `nav_scope` join schema 2 with contract cases. The sample
project becomes measurable end to end (probe build under `#dc-root`,
fixed selector, `app_origin`, persona-keyed login state), and the
reusable workflow gains Node + Chromium so every project's pull request
runs a real measurement.

### 2.1 The stage and its failures

- Order inside `run()`: load config → **map pre-flight** (load the map
  with the judge's loader; every persona a seeded marked screen names
  must have a storage-state file — failure stops the run **before the
  app starts**) → spawn the app → **readiness** → design digests →
  **plan build** (title uniqueness, render manifests, viewport
  resolution) → **measuring child** → app-still-up check → stop the app
  → judge. The judge's position and behaviour are unchanged.
- **Readiness replaces the 5-second exit window** (approved). "App
  started" = the child has not exited and a plain TCP connect to
  `app_origin`'s host and port succeeds, polled until a code constant
  (`READY_SECONDS`, 60) runs out. An app that exits while waiting fails
  with today's failure shape; an app that never answers fails naming
  `app_origin`. The check is `socket.create_connection` — stdlib, not
  an HTTP client — so M6a's fetch-client ban stays untouched (the seam
  the M6b REQUIREMENTS recorded, §3 G). The `startup_seconds` /
  `wait_for_exit` test seams are replaced by an injectable readiness
  seam in the same spirit.
- **A measuring failure fails the run** (exit 1, one-line message, like
  every other stage): the child process exits non-zero; Node or the
  engine's `node_modules` is missing (message names the fix: install
  Node ≥ 20 and run `npm ci` in `engine/`); a configured browser has no
  measurement file after the child exits 0.
- **Old `*.measure.json` files are removed before measuring** (today
  only the judge's own outputs are cleared), so a failed run can never
  be read as a measured one.
- **A configured browser with no measurement fails the run** (approved
  decision on DC-21's open question; the judge's `projects_missing`
  path stays for direct judge runs). A map with zero marked screens
  still writes one file per browser with an empty `screens` list — the
  stage ran and measured nothing to compare; the judge then reports
  0 screens, as it does today.

### 2.2 The plan (Python → TypeScript)

Python hands the spec a **plan JSON** through the environment variable
`DC_MEASURE_PLAN` (an absolute path; written with the per-screen render
manifests into a temporary directory that the stage removes after the
child exits):

```json
{
  "schema_version": 1,
  "browser": "chromium",
  "app_origin": "http://127.0.0.1:8765",
  "viewport": {"width": 1280, "height": 720},
  "font_source": "<absolute path to the config's font dir>",
  "out_dir": "<absolute measure dir>",
  "screens": [
    {
      "title": "Alpha screen", "state": ["...steps..."],
      "route": "/alpha", "origin": "seeded", "persona": "active",
      "ready": "…", "prepare": ["…"], "fonts_required": ["…"],
      "navigation": false, "nav_scope": "…",
      "viewport": {"width": 390, "height": 844},
      "regions": [{"name": "…", "design": "…", "app": "…", "container": true}],
      "manifest": "<absolute path to that screen's render manifest>",
      "storage_state": "<absolute path, present only when origin is seeded>"
    }
  ]
}
```

Each screen entry is the map's own screen verbatim (the fields the
collector reads) plus `manifest` and, for a seeded screen,
`storage_state`. Python spawns
`node node_modules/@playwright/test/cli.js test measure.spec.ts
--project=<browser>` with `cwd` = the engine directory — `measure.py`'s
own folder, so the stage works from any checkout location — no shell,
capturing output for the failure tail. A child that overruns a
screen-scaled budget (a code constant per screen plus a fixed startup
allowance) is killed and fails the run with its tail, so a hung browser
cannot hang the run. The plan build also refuses a screen `viewport`
that is not `{width, height}` positive integers: the judge reads the
key but does not shape-check it, so this is the run-time guard. The engine module
`engine/measure.py` owns the pre-flight, plan build, child spawn,
old-file removal and file verification; `run.py` calls it in-process
and `main`'s failure tuple gains its error type. `measure.py` joins
`KNOWN_ENGINE_MODULES`.

### 2.3 What the spec measures per marked screen (ported, project-agnostic)

App side (the real page, its own context per screen so the persona's
storage state applies): `page.clock.setFixedTime(FROZEN_CLOCK)` before
`goto` (the same frozen clock the design side uses — wall-clock text
cannot differ between sides); `goto(app_origin + route)`; the response
status must be < 400; the page must end on the mapped route (pathname +
query) with exactly one exception (approved): a redirect that only
appends the folder's trailing slash (`/alpha` → `/alpha/`) is the same
page; the `main` landmark must be visible; the page's fonts are waited
to `document.fonts.status === "loaded"` (bounded, so a page that never
finishes font loading fails the screen, not the run's determinism);
then, in order: regions, blocks, texts, and the page's navigation (read
only).

Design side (M2's `openPage` with the screen's render manifest, the
config's font source, and explicit display settings): run the `state`
steps (ported `runDesignSteps` semantics: a control that matches other
than exactly one visible control fails naming the label — a stale map);
wait for the `ready` selector; check every `prepare` selector matches
at least one element (a stale one fails naming it, as a stale region
selector does) and hide them; `assertFontsLoaded(fonts_required)`;
settle the layout; then regions, blocks, texts (scoped to `nav_scope`
when present); `assertNoBlocked` **after the last measurement** (DC-11
call contract); navigation last (click-through) when the screen's
`navigation` is not `false`.

Carried rules, verbatim in intent from the predecessor: a design
selector must match exactly one element (zero or several = stale map =
failed run); an app selector matching nothing is an "absent" finding
(`box: null`), several fail the run; regions carry box, composited
background, border colour, and (container regions) the child count;
blocks (`MIN_BLOCK_PX` 40, cap 200), `page_box`, `truncated`; texts are
`h1–h6, button, label` (the predecessor's project-specific selector
tail is dropped — links are covered by the click-destination check),
normalised (lower case, digits removed, whitespace collapsed) with the
per-region attribution; page navigation is read only (`a[href]`,
`button`, `summary`, `input[type=submit]`, `input[type=button]`; route /
external host / in-page jump rules); design navigation clicks each
unique visible control once, recognises the landing by fingerprint,
restores the screen (clear storage, reload, re-reach) and reads links
to other addresses as host + path; a disabled control stays put;
`NavigationUnavailable` → no navigation data for that screen plus a
notice (never a red run); any non-GET request from the app page →
navigation withheld plus a notice (the check must not change anything).
The collector's caps are pinned to the judge's by a contract test
(MAX_BLOCKS 200, MAX_TEXTS 200, MAX_TEXT_LEN 40, MAX_NAV_ITEMS 60).

**One test, one file, all-or-nothing** (approved: no measurement =
failed run): the spec is a single test that loops over the plan's
screens sequentially, catches per-screen failures, and writes the
`<browser>.measure.json` file only when every screen measured; any
failure is re-thrown as one aggregated error naming every failed screen
(title, state, reason) so the child exits non-zero and the run fails
listing them all (fix every stale selector in one pass). The test's
timeout is derived from the plan's screen count (the predecessor's
per-screen budget). Without `DC_MEASURE_PLAN` the spec skips, so plain
`npm test` still runs the renderer and collector suites.

### 2.4 Addressing, viewport, login

- Each measured screen echoes the map's `title` and `state`; the file
  is `{schema: 2, project: <browser>, screens: [...]}`, one address per
  file, every screen `status: "measured"` (nothing is "skipped" in v1:
  only Chromium is configurable, and a screen that cannot be measured
  fails the run instead). Side shapes are exactly M3c's "Record shapes"
  (`regions` by name, `blocks`, `page_box`, `truncated`, `texts`,
  optional `navigation`).
- **Marked screen titles must be unique across canvases** (approved).
  The plan build resolves every marked screen's title against the
  canvases' digest pages: a title on two canvases, or on none, fails
  the run naming the title and the canvases. No canvas field joins the
  map (deferred until a real project shares a title).
- **Viewport** (approved): an optional config `viewport {width, height}`
  is the project default (engine default 1280×720); a screen-level map
  `viewport` overrides it for that screen; design and app are measured
  at the same size. The engine fixes `deviceScaleFactor: 1`, `locale:
  "en-US"`, `timezoneId: "UTC"`, `colorScheme: "light"` on both sides
  (the frozen clock does not freeze the time zone).
- **Login state by persona** (approved): a seeded marked screen opens
  the app with the storage-state file keyed by its persona in
  `login_storage_state_paths`; a persona without a file fails before
  app start. The sample's login state is re-keyed `owner` → `active`
  (the persona its marked screen names); the file is `{}` — Playwright
  reads a missing `cookies`/`origins` as empty (verified §7).

### 2.5 Sample, workflow, CI

- The committed sample bundle becomes the generator's **probe build**,
  with the probe mounting under `<div id="dc-root">` (as the real
  runtime does) and drawing the `.sample-banner` the map's `prepare`
  hides. Both are shell-level, so the design digest is unchanged
  (`0ebd5ff3…`); `build_bundle(render_probe=True)` stays opt-in so
  every ingest fixture stays byte-stable; the committed-bundle test
  builds with the knob. The sample map's `card` design selector changes
  to `#dc-root main sc-if > p` (the element the markup actually holds).
  The sample config gains `app_origin` (`http://127.0.0.1:8765`, its
  own `python -m http.server`). The sample login state becomes
  `login-states/active.json`.
- The reusable workflow `.github/workflows/design-compare.yml` gains,
  between "Set up Python" and "Run the engine": `actions/setup-node`
  (pinned to a full commit SHA, `node-version` pinned), `npm ci` in
  `engine/`, and the Playwright Chromium install — nine steps total.
  The workflow contract test's step keys, pinned rules and mutation
  indices move with them. `ci.yml`'s Python unit job is unchanged
  (DC-22 adds the browser suite there — approved); the
  `design-compare-dry-run` job calls the reusable workflow, so every
  PR's dry run is the measuring stage's first Linux proof (the renderer
  network seal has been proven only on Windows; flagged §2.8).
- Python suites that need the real toolchain (Node on PATH, the
  engine's `node_modules`, an installed Chromium) probe for it and skip
  with a stated reason when absent; they run locally and in the dry
  run's environment, and CI's unit job stays green without Node. The
  engine command itself now requires Node + Chromium — a product fact
  recorded in the design doc.

### 2.6 Dropped predecessor pieces (approved)

PNG captures and their CSS-width checks (the report's pictures are
DC-16/DC-32's to decide); the external-font audit; mask selectors; the
part-file / nav-file merge machinery (one writer, one file); the
separate navigation-only pass (navigation is collected inline, best
effort); the phone skip (only `chromium` is configurable in v1); the
project-specific text-selector tail (`a.o-btn, .o-console__nav a`) and
the portal's analysis-poll route answering (`freezeAnalysis`) — the
engine never answers an app-side route. The collector's comments carry
no banned term (the project-agnostic sweep covers `engine/`).

### 2.7 Owner decisions (all approved 2026-11-29, batched question)

1. App address + readiness (TCP, 60 s, same failure for a quitting
   app; the import ban untouched).
2. A browser with no measurement, and any failed screen, fail the run.
3. Marked titles unique across canvases.
4. Folder redirect: only the trailing-slash folder redirect is the same
   page; any other redirect or an error status fails the screen.
5. Viewport: config default, map override, fixed display settings.
6. Login state keyed by persona; sample re-keyed to `active`.
7. Old-tool pieces left behind (the §2.6 list).
8. Sample project changes (probe build under `#dc-root`, banner, the
   one selector fix, `app_origin`).
9. CI: browser in the reusable workflow only; the main test job stays
   Python-only until DC-22.

### 2.8 Interpretations and calls flagged for owner review at PR time

1. **The pinned sample output's CI coverage** (my call): the
   engine-command test that pins the sample's exact output needs the
   real toolchain, so it skips in the Python unit job and is proven by
   the dry-run job (pipeline success, exit codes) and locally (exact
   output). Exact-output drift is caught locally and fully in CI once
   DC-22 adds the browser suite to the unit job.
2. **App-side settling** (my call): fonts are waited to loaded; no
   strict two-frame layout settle on the app side (the predecessor had
   none beyond the screenshot; a page that animates forever would fail
   it). The design side keeps the strict settle. Stated limit in the
   design doc.
3. **The root `.system_design/SYSTEM_DESIGN.md`** (stated in the
   report, unobjected): a short pointer to
   `docs/SYSTEM_DESIGN-design-compare.md`, completing the house
   `.system_design/` structure the earlier milestones left implicit.
4. **The skeleton's login-state key**: if the workflow contract's
   shape check requires the skeleton's `login_storage_state_paths` keys
   to equal the sample's, the skeleton re-keys `owner` → `active` with
   the sample (its personas are illustrative either way).
5. **Harness shape** (my call, recorded for the reviewer): one
   Playwright test per plan with a plan-derived timeout; plan via
   `DC_MEASURE_PLAN`; `node …/cli.js test measure.spec.ts --project=…`;
   `engine/measure.py` mirrors `judge.py`/`plain.py` (stdlib, script,
   error type); the measuring stage is injectable for hermetic tests
   like the startup hooks are.

## 3. Requirements

1. **R1 — App address**: `app_origin` is a required config field: an
   absolute `http`/`https` origin (host, optional port; no userinfo,
   path, query or fragment; port 1–65535 when present); invalid values
   fail config load. The skeleton and sample config both carry it;
   `schema_version` stays 1 (nothing has shipped).
2. **R2 — Readiness**: "app started" = the child has not exited and a
   plain TCP connect to `app_origin`'s host:port succeeds within
   `READY_SECONDS` (60); a quitting app keeps today's failure; a silent
   one fails naming `app_origin`; the check uses `socket`, never an
   HTTP client; the seam is injectable for tests.
3. **R3 — Viewport (config)**: an optional `viewport {width, height}`
   (positive integers, closed keys) sets the project default
   (1280×720 when absent); a screen's map `viewport` overrides it for
   that screen; both sides are measured at the same size with
   `deviceScaleFactor 1`, `en-US`, `UTC`, `light`.
4. **R4 — Map `viewport` / `nav_scope`**: schema 2 gains both at screen
   level, marked screens only: `viewport` = `{width, height}` positive
   integers (closed keys); `nav_scope` = non-empty selector string.
   Unknown keys stay refused; the judge contract re-pins
   `JUDGE.SCREEN_KEYS == MAP._SCREEN_KEYS` exactly.
5. **R5 — Login state by persona**: a seeded marked screen's app
   context is opened with the storage-state file keyed by its persona;
   a persona with no file fails the run before the app starts; the
   sample and (if the shape rule forces it) the skeleton re-key the
   login state to `active`.
6. **R6 — Unique titles**: every marked screen's title resolves to
   exactly one canvas; a title on two canvases or none fails the run
   naming the title and the canvases.
7. **R7 — The stage joins the run**: measuring runs while the app is
   up, after the digests, before the still-up check; the judge's place
   and behaviour are unchanged; old `*.measure.json` files are removed
   before measuring; a missing toolchain, a non-zero child, or a
   configured browser without its file fails the run with a one-line
   message; `MeasureError` joins `main`'s failure tuple;
   `engine/measure.py` joins `KNOWN_ENGINE_MODULES` and the
   project-agnostic sweep; no fetch-client import enters the engine.
8. **R8 — Every marked screen measures or the run fails**: per-screen
   failures (stale design/prepare/step selector, design that does not
   render, missing font, blocked outside request, error status, wrong
   redirect, ambiguous app selector) are all collected and re-thrown as
   one aggregated error naming every screen (title, state, reason); the
   file is written only when every screen measured; the child exits
   non-zero.
9. **R9 — The collector ports the predecessor's behaviours** (§2.3):
   regions/boxes/colours/children, blocks/page_box/truncated, texts
   with normalisation and attribution, read-only page navigation,
   click-through design navigation with fingerprint landing + restore +
   read links + disabled-stays-put, `NavigationUnavailable` → no data +
   notice, non-GET → withheld + notice, frozen clock on the app page,
   fonts waited on both sides, `main` landmark, `assertNoBlocked` after
   the last measurement, selector cardinality rules, caps pinned to the
   judge's.
10. **R10 — Record shape**: one `<browser>.measure.json` per configured
    browser: `{schema: 2, project, screens}`; each screen echoes the
    map's `title`/`state`, `status: "measured"`, and `design`/`app`
    sides in M3c's pinned shapes; one address per file; nothing is
    written when any screen failed.
11. **R11 — Folder redirect rule**: the app page must end on the
    mapped route (pathname + query); the only accepted divergence is a
    redirect that appends the folder's trailing slash with the same
    query; anything else, or a status ≥ 400, fails that screen.
12. **R12 — Sample measured end to end**: the committed bundle is the
    probe build mounting under `#dc-root` with the sample banner; the
    sample map's `card` design selector matches it; the sample config
    carries `app_origin`; the login state is `active`; the engine
    script on the sample prints the unchanged digest line plus a judge
    line that compares the marked screen (the pinned sample output is
    updated to the measured reality; the "nothing was measured" notice
    is gone from measured runs).
13. **R13 — Workflow gains Node + Chromium**: the reusable workflow
    sets up Node (SHA-pinned action, pinned version), runs `npm ci` in
    `engine/`, installs Playwright's Chromium, all before the engine
    step and after Python; the workflow contract test pins the nine
    steps, their keys, the new rules and re-indexed mutations; `ci.yml`'s
    unit job is unchanged; toolchain-needing Python suites skip with a
    stated reason where the toolchain is absent; the dry-run job proves
    measuring on every PR.
14. **R14 — Dropped predecessor pieces** (§2.6): none of them returns
    in this change; no banned term enters any engine file.

## 4. Acceptance criteria

- **AC-1 (R1)**: config tests fail on a missing `app_origin`, a
  non-string, a non-http(s) scheme, a missing host, userinfo, any
  path/query/fragment, and an out-of-range port; a valid origin loads;
  the skeleton and sample both carry it and keep passing their
  contracts.
- **AC-2 (R2)**: a run whose app listens succeeds past readiness; an
  app that exits while waiting fails with today's message; an app that
  never listens fails naming `app_origin` within the budget; the
  default budget is 60 s (observed through the seam); no HTTP-client
  import appears under `engine/`.
- **AC-3 (R3)**: config tests fail on a non-object `viewport`, unknown
  keys, non-integer or non-positive width/height (booleans included);
  the plan carries the resolved viewport; a screen with its own
  `viewport` is measured at it, both sides, with the fixed display
  settings (TS suite).
- **AC-4 (R4)**: map contract cases fail on `viewport` with unknown
  keys / non-integer / non-positive values, `nav_scope` that is empty
  or not a string, either key on an unmarked screen, and the committed
  sample map with a screen-level `viewport`/`nav_scope` added stays
  sound; the judge contract pins `SCREEN_KEYS` exactly equal.
- **AC-5 (R5)**: a map whose seeded marked screen names a persona with
  no storage-state file fails the run **before** the app starts
  (process never spawned); the sample's login state is keyed `active`
  and its measured run opens the app through it (TS/Py end to end).
- **AC-6 (R6)**: the plan build fails on a title present on two
  canvases and on a title present on none, naming the title and the
  canvases; a title on exactly one canvas passes.
- **AC-7 (R7)**: with the stage stubbed, the existing `run.py` suite
  keeps its meanings; the real stage removes old `*.measure.json`
  files before measuring; a missing `node`/`node_modules` fails with
  the fix named; a non-zero child fails the run with the output tail; a
  child that overruns its budget is killed and fails the run; the plan
  build refuses a screen `viewport` that is not `{width, height}`
  positive integers; a browser without its file after exit 0 fails the
  run; `measure.py` appears in `KNOWN_ENGINE_MODULES`' pinned set and
  the sweep passes.
- **AC-8 (R8)**: the TS suite fails a plan whose screen has a stale
  design selector / missing font / error page / wrong redirect and the
  aggregated error names every failed screen; a plan with one good and
  one bad screen writes no file and names the bad one; all-good plans
  write the file.
- **AC-9 (R9)**: the collector suite (browser unit) proves the carried
  behaviours: box/bg/border compositing, child counting, block
  collection (threshold, cap, truncation, page box), text
  normalisation + region attribution + scope, page-item rules (jump,
  route, external, dedup), design click-through (landing fingerprint,
  restore, read link, disabled), `NavigationUnavailable` and non-GET
  withholding; the Python contract suite pins the caps and the frozen
  clock to the judge's and renderer's.
- **AC-10 (R10)**: the written file matches the judge's loader on the
  sample run (no `InputError`, the marked screen judged); a screen is
  listed once per address; `status` is `measured`.
- **AC-11 (R11)**: the TS suite proves `/alpha` → `/alpha/` (same
  query) is accepted and `/alpha` → `/login` is a failed screen, plus
  status ≥ 400 failing the screen.
- **AC-12 (R12)**: the committed bundle is the probe build under
  `#dc-root` with the banner (generator pins updated, ingest fixtures
  byte-stable, digest pin unchanged); the sample map's `card` selector
  matches; the toolchain-gated engine-command test on the sample prints
  the digest line + the new judge line (pinned) and no
  nothing-measured notice.
- **AC-13 (R13)**: the workflow contract suite passes with nine pinned
  steps (new rules: SHA-pinned setup-node, pinned Node version, `npm
  ci` in `engine/`, Chromium install before the engine step) and its
  mutations still fail when re-indexed; the CI contract suite passes
  with the new suites listed; ci.yml's unit job is unchanged apart from
  the suite list; toolchain-gated tests skip cleanly without Node.
- **AC-14 (R14)**: the project-agnostic sweep passes; no PNG, font
  audit, mask, part-file, phone-skip or project-specific selector code
  enters the engine.

## 5. Testing plan

Layer allocation (lowest layer that can prove each claim):

- **L1 Python** (`tests/unit/`): config validation (AC-1, AC-3) in
  `test_engine_config.py`; the measure stage's pure logic (plan build,
  title uniqueness, persona pre-flight, old-file removal, child/verify
  failure paths with a fake child) in a new `test_engine_measure.py`;
  `run.py` orchestration updates in `test_engine_run.py` (readiness
  stand-in for existing hermetic tests, real-socket readiness tests
  with a listening fake app, stage-order and failure tests).
- **L1 TypeScript** (`engine/`): a collector self-test spec
  (`collector.spec.ts`) on pages it builds — the ported
  `design_measure.spec.ts` intent (AC-8, AC-9, AC-11); the plan-driven
  `measure.spec.ts` skips without `DC_MEASURE_PLAN`.
- **L2 Python** (`tests/integration/`): map contract rows for
  `viewport`/`nav_scope` + the exact `SCREEN_KEYS` re-pin (AC-4); a new
  `test_engine_measure_contract.py` pinning the TS constants to the
  judge's, the plan env var, the file naming, the frozen clock and the
  selector set (AC-9, AC-10); the workflow contract with nine steps
  (AC-13); the CI contract with the new suites; the project-agnostic
  contract with `measure.py`.
- **L3** (toolchain-gated, skip with a stated reason where Node or
  Chromium is absent): the engine script on the sample (AC-12) and on a
  synthetic probe-build project (AC-7's happy path end to end); the
  readiness tests use a real listening socket.
- **L4**: the PR's `design-compare-dry-run` job — the installer's own
  pull-request experience, the measuring stage's first Linux run.

Determinism: the frozen clock on both sides; fixed display settings; no
sleep-based waits (conditions with timeouts); the plan is a file, not
argv; the sample's finding count is a pinned deterministic value. Every
new test is watched to fail first; mutation spot-checks per the house
real/mutations pattern (each contract rule has a case that breaks it).

## 6. Implementation plan

1. **Map contract + judge pin** (R4): write the failing rule rows and
   the exact-equality pin, then add `viewport`/`nav_scope` to
   `_SCREEN_KEYS` + rules in `check_map`/`_check_screen`; add a
   screen-level `viewport` (and `nav_scope` if the sample needs it) to
   the sample map. Verify: map + judge contract suites green.
2. **Config** (R1, R3, R5): failing config tests, then `app_origin` +
   `viewport` validation, `Config` fields, skeleton + sample updates,
   login re-key. Verify: config suite + workflow contract (skeleton
   shape) + sample soundness.
3. **Generator + sample bundle** (R12): failing generator pins, then
   the probe mount under `#dc-root` + the banner; regenerate the
   committed sample (probe build); fix the sample map's `card`
   selector. Verify: generator, ingest, map suites green; digest pin
   unchanged.
4. **TS collector + driver** (R8–R11): `engine/measure.ts` +
   `collector.spec.ts` TDD per behaviour; then `measure.spec.ts` (plan
   reading, per-screen aggregation, file writing, skip without plan);
   extend `playwright.config.ts`/`tsconfig.json`. Verify:
   `npm test` (Node PATH prepended) green; no banned terms.
5. **Python stage** (R5–R7): `test_engine_measure.py` first (fake
   child), then `engine/measure.py` (pre-flight, plan build, spawn,
   verify, clear) + `KNOWN_ENGINE_MODULES`. Verify: unit suite green.
6. **run.py + readiness** (R1, R2, R7): failing tests, then the
   readiness loop (socket, budget, seam) replacing the window, the
   stage call, `MeasureError` in `main`. Verify: `test_engine_run.py`
   green (hermetic) + listening-app tests.
7. **L2 contracts** (R9, R10): `test_engine_measure_contract.py`
   (TS⇄Python pins). Verify: suite green.
8. **Workflow + CI** (R13): workflow contract tests first (nine steps,
   new rules, re-indexed mutations), then the YAML. CI list + `CI_TEST_FILES`
   with the new suites; toolchain gates. Verify: workflow + CI contract
   suites green; unit job needs no Node.
9. **Sample end to end** (R12): run the engine script on the sample
   with Node; update the pinned output to the measured reality.
   Verify: toolchain-gated tests green; determinism (two runs, same
   output).
10. **Full local pass + docs + PR**: every CI-listed suite (Windows
    caveat: known CRLF/local failures trust CI), `npm test`, design-doc
    M3b section, step file notes, root `.system_design/SYSTEM_DESIGN.md`
    pointer; one PR, DC-13 comment; watch checks; do not merge.

## 7. External components (behaviour to verify)

Kindly Web Search is not available in the main session (the reviewer
subagents have it); the system-design/code reviewer pass verifies, and
confirmed behaviours are recorded to Serena memories:

- Playwright 1.64.0 `storageState`: a `{}` file (no `cookies`/`origins`
  keys) is accepted and means "no state" (§2.4).
- `page.clock.setFixedTime` on a page of a `browser.newContext()`
  context (not only test-managed pages) in 1.64.
- `npx playwright install --with-deps chromium` on `ubuntu-latest`
  (flags, what `chromium` alone installs — browser vs headless shell —
  given DC-11's finding that the default headless Chromium is the
  sealed one).
- `actions/setup-node`: current major, `node-version` input, full
  commit-SHA pinning; Node 24 (the version tested here) vs the lock's
  `>= 20` engines floor; `npm ci` with the committed
  `engine/package-lock.json`.
- Playwright Test: skipping a whole spec at load time when an env var
  is absent; `--project` selection; the `browser` fixture per project;
  `test.setTimeout` inside a test.
- `page.goto` on a redirect: which response is returned (status check
  semantics).
