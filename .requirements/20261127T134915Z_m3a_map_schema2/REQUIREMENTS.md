# REQUIREMENTS — M3a: Map schema 2 + contract tests (DC-12)

Source: master REQUIREMENTS `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
§3 C (R-C1), §4 (R-C1 acceptance), §5 (L2 contract layer); Jira DC-12; design doc
`docs/SYSTEM_DESIGN-design-compare.md`. Revised after system-design review
2026-11-27 (container semantics, acceptance coverage, reason shape, sample
enumeration, step-label check, carried-field decisions).

## 1. As Is

- The engine repo still carries the predecessor's **schema 1** map
  (`e2e/design_compare/screens.json`) and its contract test
  (`tests/integration/test_e2e_design_compare_map_contract.py`). Schema 1
  addresses screens by `id` + display `title`, points `design.page` at the
  retired `design/console/` snapshots, and validates routes/personas against
  the uml_tool portal's `e2e/routes.json`/`personas.json`. That suite is
  **portal-gated**: it is deliberately absent from this repo's CI
  (`PORTAL_GATED_TEST_FILES` in the CI contract test) and runs only in a full
  uml_tool checkout.
- M1 (DC-9, merged via PR #5) landed `engine/ingest.py`: `ingest(html)`
  strictly unpacks the bundled export, masks UUIDs, and `digest_of(unpacked)`
  builds the design digest `{"pages": {<bundle page title>: {markup_sha256,
  resources, ext_resources}}}` — the bundle page title is the stable map key.
  The test also holds each page's normalized markup (`Unpacked.pages`).
- M0 (DC-8, PR #3) landed `tests/bundle_generator.py` (`build_bundle()` →
  valid two-page bundle, titles `"Alpha screen"` / `"Beta screen"`, fresh
  UUIDs per build). The Alpha page's markup contains, among others, the
  literal texts `"Alpha"`, `"The alpha screen"`, `"Schibsted Grotesk"`.
- CI (`.github/workflows/ci.yml`) runs an **explicit pytest suite list**,
  pinned by `tests/integration/test_e2e_design_compare_ci_contract.py`
  (`CI_TEST_FILES`). A new suite joins CI by being added to both.
- No schema-2 map exists yet; nothing consumes the digest for addressing.

## 2. To Be

A **schema 2** screen map (R-C1) — one entry per design screen, addressed by
**bundle page title present in the design digest**, plus an optional
**within-page state** — with a hermetic **L2 contract test** that keeps the
map honest. The engine repo commits a sanitized **sample** map + sample
config/route-manifest/persona-list under `engine/samples/`; the real 31-screen
map, config and personas live only in the private Orrial first-project repo
(R-I1). The contract test consumes the config's named paths, builds a digest
from generator fixtures via M1's `ingest` + `digest_of`, and validates the map
against it. The old schema-1 files stay untouched in this change: they are
replaced over M3b (measuring spec) and M3c (judge), and the e2e pipeline still
reads them until then.

### Schema 2 shape (decisions and why)

- Top level: `"schema": 2`, `defaults` (`layout_px` 8, `delta_e` 3.0 — the
  recorded starting values), `never_compared` (list of `{name, label,
  reason}`), `screens` (non-empty list), optional `_comment` (documentation
  convention carried from schema 1). **Closed keys everywhere else**: any
  unknown key at any level fails the contract — the same exact-equality
  stance the app-manifest contract takes, because "minimal" is the
  requirement and a typo'd key must not silently disable a rule.
- **Address**: screen `title` = bundle page title (non-empty; must exist in
  the digest); optional `state` = list of steps, each carrying **exactly
  one** of `{"click": label}` / `{"select": label}` with a non-empty label
  that **occurs in the addressed page's normalized markup** (the predecessor
  checked step labels against the design files; the schema-2 equivalent is
  the page markup the test already holds — a typo'd label is caught at
  contract time, not at render time). Identity is the `(title, state)` pair
  — one title can carry several states (schema 1's Overview + quota-reached
  pattern). Why title and not id: exports regenerate every UUID per export
  (settled two-export diff), the title is the only stable address the digest
  pins.
- **Counterpart**, exactly one of:
  - `route` (a path starting with `/`; scheme or host rejected; optional
    query allowed **only when its path is served** — the real map carries
    `/console/auth/cancelled?trip=login`), `origin` (`public` | `seeded`),
    `persona` — required and in the persona list when `seeded`; absent when
    `public` (a public page has no logged-in fixture customer — carried from
    schema 1's rule); or
  - `no_counterpart`: non-empty stated reason. Then `route`/`origin`/
    `persona` are absent and the screen must be unmarked (nothing to
    compare).
- `marked`: owner-only bool. **marked ⇔ regions**: a marked screen needs ≥1
  region plus `ready`, `prepare`, `fonts_required` (what measuring
  consumes); an unmarked screen must not carry regions. Owner-only fields
  (`marked`, tolerances, switch-offs, `never_compared`) are protected by
  convention and review, not technical enforcement (§2 of the master
  REQUIREMENTS).
- **Regions**: unique snake_case `name`; non-empty display `label` (kept
  from schema 1 — the M4 report and comment render labels, not names; ≤ 40
  chars, not equal to the name); non-empty `design` and `app` selectors;
  `layout_px` a number > 0 or a per-axis object (`x`/`y`/`w`/`h`, each a
  number > 0 or `null`); `delta_e` number > 0; `relative_to` names another
  region of the same screen (never itself).
- **Switch-offs and reasons** (the schema-2 change). The switch-off markers,
  with schema-1 semantics preserved exactly: a boolean flag that may only be
  `false` — `colours`, `texts`, `counts`, and screen-level `navigation` —
  and an axis `null` in `layout_px`. **`container` is not a switch-off**: it
  is the enabling opt-in (`true`) that turns on the item-count check
  (KAN-283), and `counts: false` is legal only on a region with
  `container: true`. Every switch-off must carry its reason in a sibling
  `reasons` object (region-level; screen-level for `navigation`), keyed by
  the marker: `"colours"`, `"texts"`, `"counts"` (never `"container"`),
  `"navigation"`, `"layout_px.h"`, … Each reason entry is an object:
  `{"measured": <number>, "date": "YYYY-MM-DD", "text": "<prose>"}` —
  `measured` a JSON number (calendar-valid ISO date, parsed, not just
  regex-matched; non-empty `text` ≤ 200 chars). Why markers instead of
  object-valued switches: R-C1 pins "`null` switches an axis off"
  literally, and keeping schema-1 marker semantics minimizes the M3b/M3c
  porting churn. Why structured entries: the predecessor kept these numbers
  in SYSTEM_DESIGN prose tables checked by string tests; the map becomes the
  contract, so the value and date travel with the switch-off in a
  machine-checkable shape. The bijection is exact: every off marker has
  exactly one reason, and no reason exists for a marker that is not off.
- **Carried-field decisions** (schema-1 fields the shape must rule on now,
  so M3b/M3c do not churn the contract later): region `label` — kept (above);
  screen-level `nav_scope`, `viewport`, and `expected_clicks` — **deferred to
  M3b/M3c** (they parameterize measuring and judging behaviour, not map
  identity; R-C1 does not name them, and their schema-2 rules belong to the
  tickets that own those behaviours). Recorded as interpretation 4 below.
- `no_counterpart` and `never_compared` reasons stay non-empty prose
  (≤ 200 chars); the measured-value+date rule binds switch-off reasons only.

### Sample artifacts (enumerated)

Under `engine/samples/` (config-relative paths — the config names its
siblings; the same convention works unchanged in the private repo):

- `config.json`: `{"map_path": "map.json", "route_manifest_path":
  "routes.json", "persona_list_path": "personas.json"}` (only the three
  R-F1 path fields M3a consumes; M6a owns the full schema).
- `routes.json`: `["/alpha", "/beta"]`.
- `personas.json`: `["active", "fresh"]`.
- `map.json` — three entries covering every counterpart branch:
  1. **marked + seeded counterpart** — title `"Alpha screen"`, route
     `/alpha`, origin `seeded`, persona `active`, `ready`/`prepare`/
     `fonts_required`, screen-level `navigation: false` with its
     screen-level `reasons` entry (the only exercisable case for the
     screen-level placement rule), and five regions exercising every
     tolerance and switch-off form: a number tolerance (header); a
     per-axis object with an axis `null` (+ reason), `delta_e` and
     `relative_to` (card); a `colours: false` (+ reason); a `texts: false`
     (+ reason); and a `container: true` with `counts: false` (+ reason).
  2. **unmarked + public counterpart** — title `"Beta screen"`, route
     `/beta?ref=docs` (query over a served path — exercises the query rule
     in the sample itself), origin `public`, no persona, no regions.
  3. **unmarked + `no_counterpart` + state addressing** — title
     `"Alpha screen"`, state `[{"select": "Alpha"}]` (occurs in that page's
     markup — the occurrence rule checks text presence, not control
     semantics, so the label is illustrative), `no_counterpart` reason, no
     route/origin/persona.
  Plus one `never_compared` entry. All names, labels and selectors are
  synthetic (R-I1).

### Interpretations flagged for owner review (not silent choices)

1. The measured-value+date rule applies to **switch-off reasons only**;
   `never_compared` and `no_counterpart` reasons stay non-empty prose (R-C1
   attaches "measured values and dates" to switch-offs specifically).
2. The sample route manifest / persona list are **minimal shapes**
   (`routes.json` = list of paths, `personas.json` = list of names), and
   config paths resolve **relative to the config file's directory**. M6a
   (DC-20) owns the real config schema; if M6a renames fields or pins a
   different path base, M3a's contract test follows in a small follow-up.
3. The master acceptance binds "a reason without measured values" to fail —
   so **every** switch-off reason needs a number, including structural
   switch-offs like schema 1's "the wrapper paints nothing in one version".
   When the real 31-screen map ports to schema 2, such reasons must record
   the number that justifies the off (e.g. the last measured delta before
   switching off, or the count proving the structural claim) — the owner
   may prefer a stated escape; until then the test enforces the master
   wording literally. Some schema-1 `no_counterpart` reasons also approach
   the 200-char cap — the same port review should confirm they still fit.
4. `nav_scope`, `viewport`, `expected_clicks` are **deferred to M3b/M3c**
   with their owning tickets (measuring/judging behaviour, not R-C1 scope);
   schema 2 will gain them there, with contract cases, in those changes.
5. The engine-side test proves only the synthetic sample; the private repo's
   dogfood duty (the M1b pattern) is to re-run `check_map` against the real
   map/bundle/config. Schema 1's screen floor (`MIN_SCREENS = 10`, "a floor,
   not a pin") is not carried into schema 2's engine-side rule (`screens`
   non-empty); the private copy may add a floor for its real map.

## 3. Requirements

1. **R1 — Document shape**: the map declares `schema: 2`; `defaults` carry
   numeric `layout_px` and `delta_e` > 0; `never_compared` entries have
   `name`, `label`, non-empty `reason` (≤ 200 chars); `screens` is a
   non-empty list; no unknown keys at any level (except the optional
   top-level `_comment`).
2. **R2 — Addressing**: every screen `title` is a non-empty string present
   in the design digest; `state` is a list of steps each carrying exactly
   one of `click`/`select` with a non-empty label occurring in the addressed
   page's normalized markup; `(title, state)` pairs are unique.
3. **R3 — Counterpart**: route must be a path in the route manifest (starts
   with `/`; scheme/host rejected; query allowed only when its path is
   served); `origin` is `public` or `seeded`; `seeded` requires a `persona`
   present in the persona list; `public` requires no `persona`;
   `no_counterpart` is a non-empty reason (≤ 200 chars) that excludes
   route/origin/persona and `marked: true`.
4. **R4 — Owner switch and measuring fields**: `marked` is a bool; marked ⇒
   ≥1 region, `ready`, `prepare`, `fonts_required`; unmarked ⇒ no `regions`,
   `ready`, `prepare`, `fonts_required` (they are marked-only keys —
   measuring inputs an unmarked screen never needs).
5. **R5 — Regions**: unique snake_case names; non-empty display `label`
   (≤ 40 chars, ≠ name, plain letters/digits/spaces/hyphens only — M4's
   plain layer embeds labels anywhere); non-empty `design`/`app` selectors;
   tolerance
   shapes per §2; `relative_to` names another region of the same screen;
   `container` is only ever `true`; `colours`/`texts`/`counts`/
   `navigation` may only be `false` (`counts` only alongside
   `container: true`); exact bijection between off markers and `reasons`
   entries; each reason carries numeric `measured`, calendar-valid ISO
   `date`, non-empty `text` (≤ 200 chars).
6. **R6 — Config consumption**: the sample `config.json` names `map_path`,
   `route_manifest_path`, `persona_list_path` (resolved relative to the
   config file's directory); the contract test resolves all three and fails
   loudly when a file is missing.
7. **R7 — CI membership**: the contract suite is collected by
   `.github/workflows/ci.yml`'s pytest step and listed in the CI contract
   test's `CI_TEST_FILES`.
8. **R8 — Committed sample soundness**: the committed sample map passes the
   contract test (§4 R-C1).

## 4. Acceptance criteria

- **AC-1 (R8, §4 R-C1)**: the committed sample map passes the contract test.
- **AC-2 (R1)**: the test fails on `schema` ≠ 2, a missing/non-numeric/≤ 0
  default, an incomplete `never_compared` entry (missing `label` or blank
  `reason`), an over-long `never_compared` `reason`, an empty `screens`
  list, and an unknown key at top/screen/region level.
- **AC-3 (R2)**: the test fails on a title not in the digest, a blank title,
  a duplicate `(title, state)` pair, a step with two actions, a step with
  neither action, an empty step label, and a step label that does not occur
  in the addressed page's markup.
- **AC-4 (R3)**: the test fails on a route not in the config's route
  manifest, a route with a scheme or host, a query over an unserved path, a
  persona not in the config's persona list, a bad origin, a public screen
  with a persona, a seeded screen without a persona, a blank
  `no_counterpart`, an over-long `no_counterpart` reason, and a marked
  screen with `no_counterpart`.
- **AC-5 (R4)**: the test fails on a marked screen without regions, an
  unmarked screen with regions, a marked screen missing `ready`,
  `prepare`, or `fonts_required` (each separately), and an unmarked screen
  carrying `ready`, `prepare`, or `fonts_required`.
- **AC-6 (R5)**: the test fails on a duplicate region name, a non-snake_case
  region name, an empty selector, a missing region `label`, a label equal to
  the name, a label with characters outside letters/digits/spaces/hyphens, a
  `relative_to` naming an unknown or own region, a bad
  `layout_px` axis, a zero tolerance, `colours`/`texts`/`counts`/
  `navigation` spelled `true`, `container: false`, `counts: false` without
  `container: true`, an
  off marker without a reason, a reason without an off marker, a non-numeric
  `measured`, an unparseable `date`, a blank `text`, and an over-long
  reason `text`.
- **AC-7 (R6)**: the test fails when the config omits a path field or names
  a missing file.
- **AC-8 (R7)**: the CI contract test's suite-list assertion passes with the
  new suite in both lists; every suite-referenced path exists.

## 5. Testing plan

L2 contract layer (the lowest layer that can prove map⇄digest⇄config⇄markup
agreement); no L1 code changes (M1/M0 modules are reused, not modified), no
L3/L4 (renderer is M2, staging is M7c). Shape per the house real/mutations
contract pattern:

- A pure `check_map(body, digest_titles, page_markup, routes, personas)
  -> list[str]` inside the test module — returns one message per problem,
  empty when sound (schema-1 `check_map` shape). `page_markup` maps bundle
  title → normalized markup (the test holds the `Unpacked` before
  digesting). Deterministic: fixed fixtures, no clock, no network, no
  ordering sensitivity (messages asserted by substring, one logical fact per
  case).
- **AC-1**: load `engine/samples/config.json` + named files, build digest
  titles and per-page markup from `build_bundle()` → `ingest()`, assert
  `check_map` returns no problems.
- **AC-2..AC-7**: one parametrized case per named breakage (deep-copy
  mutate, assert some message contains the expected substring) — each case
  is written first and watched to fail on the unimplemented rules.
- **AC-8**: extend `CI_TEST_FILES` and the ci.yml list together; the
  existing CI contract test then verifies both.
- Hand mutation check (post-green): weaken the reason well-formedness rule
  (accept any non-empty string) → the AC-6 measured/date cases must fail;
  drop the digest membership check → the AC-3 title case must fail.

## 6. Implementation plan

1. **Sample artifacts** (`engine/samples/config.json`, `map.json`,
   `routes.json`, `personas.json`) with the enumerated contents of §2 —
   verify: the real-map test passes once `check_map` exists.
2. **Contract suite** `tests/integration/test_map_schema2_contract.py`:
   loader helpers + `check_map` + AC-1 test + AC-2..AC-7 parametrized cases;
   write tests first, watch each rule group fail, then implement.
   Verify: the whole suite green locally; mutation spot-checks.
3. **CI wiring**: add the suite to `.github/workflows/ci.yml`'s pytest step
   and to `CI_TEST_FILES`. Verify:
   `pytest tests/integration/test_e2e_design_compare_ci_contract.py` green.
4. **Design doc**: add an "M3a — the map schema 2" section to
   `docs/SYSTEM_DESIGN-design-compare.md` recording the decisions above and
   their why, including the private-repo duty to re-run `check_map` against
   the real map (interpretation 5). Verify: the doc renders the schema shape
   a maintainer can follow without this conversation.
5. **Full suite + PR**: run every CI-listed suite locally (Windows caveat:
   ported suites may fail on this CRLF checkout — trust CI), open the PR,
   comment on DC-12, watch checks and reviews.
