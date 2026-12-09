# REQUIREMENTS — the design-compare convergence tool

Task folder: `20261125T125704Z_convergence_tool`. Inputs: the settled
design tree and journeys (`docs/tool-user-journeys.md`), the research
record (`docs/research-claude-design-artifacts.md`, §8 resolutions), the
export contract (`orrial-export-bundle-format` findings, mirrored in the
research doc), and the predecessor's design narrative
(`docs/SYSTEM_DESIGN-design-compare.md` — "The convergence tool (To Be)"
section at the top, predecessor text below it).

Owner decisions referenced below as (Q-x) are recorded in the journeys
doc; where no rationale was given, none is invented.

## 1. As Is (verified 2026-11-24/25)

- The predecessor subsystem (KAN-226/227 era) compares a real page against
  a **three-file Claude Design export** (`design/console/*.dc.html` +
  `support.js`, React 18.3.1/ReactDOM/Babel 7.29.0 fetched from
  `unpkg.com` with integrity hashes). Map schema 1 addresses screens by
  file + state-switcher. Measuring (TS/Playwright) and judging (Python,
  stdlib) are split; one plain layer feeds the HTML report and a CI-posted
  PR comment section; verdicts advisory; pipeline failures fail loudly.
- That export contract is **dead**: standalone Claude Design closed
  (2026-12-14); designs live in Claude as artifacts; the Orrial canvas was
  moved to claude.ai on 2026-11-05 and exports as a **bundled single-file
  HTML** ("Orrial console screens.html", 5.4 MB): outer gallery manifest →
  31 pages, each a nested bundle (real DC markup template, embedded
  runtime ×3 JS + Schibsted Grotesk woff2, `ext_resources` still fetched
  from the network: react@18.3.1 + react-dom@18.3.1 from
  **cdn.jsdelivr.net**, IBM Plex Mono woff2 from fonts.gstatic.com).
  No tool consumes this format yet. (Corrected 2026-11-25, research doc
  §8 item 7: `ext_resources` entries are URL→embedded-blob provenance
  mappings — react/react-dom bytes are embedded per page; the render-time
  network is fonts.gstatic.com only.)
- Two exports of the unchanged canvas **never match byte-for-byte** (all
  UUIDs regenerate per export; proven 2026-11-25 by diffing two exports:
  31/31 pages identical after UUID masking, everything else identical).
- There is no reusable engine, no workflow, no app, no receiver. The
  predecessor's `pr_feedback.py` posts comments from CI with
  `GITHUB_TOKEN`; the tool's model (receiver posts as a bot) does not
  exist. GitHub facts verified: PR comment body limit 65,536 characters;
  workflow dispatch requires Actions:write on an installed app token;
  `GITHUB_TOKEN` cannot read another private repo.

## 2. To Be

A public, installable convergence tool (GitHub App) that compares Claude
design artifacts with the implemented web site: the **engine** (ingest,
offline render, measure, judge, token conformance, report/comment), a
**reusable workflow** (runs the engine in the installer's Actions at a
pinned engine SHA), and an **app + thin webhook receiver** (welcome PR,
dispatch, bot comment). Two repos: public engine (sanitized), private
first-project repo (Orrial: config, map, export, personas, fonts) as the
dogfood installer. Journeys J0–J7 in `docs/tool-user-journeys.md` are the
behavioural spine; the requirement ids below trace to them.

v1 scope carried from the tree: desktop-only comparisons; owner-only map
fields protected by convention and review, not technical enforcement; no
no-app fallback CI mode; free, no metering.

## 3. Requirements

### A — Bundle ingestion (J1)

- **R-A1** The engine unpacks the bundled single-file export into
  per-page artifacts: for each manifest entry (keyed by UUID, gzip+base64
  `text/html`), the decoded page, its nested template (the real DC
  markup), its nested embedded resources (runtime JS, fonts), and its
  `ext_resources` list (URL→embedded-blob provenance mappings — each maps
  a network URL to the UUID of a resource embedded in the same page).
- **R-A2** Ingest **normalizes** UUIDs: every UUID (page keys, nested
  resource ids, template references) is replaced by a stable placeholder
  so the normalized output is deterministic across exports.
- **R-A3** Ingest produces a **design digest**: the sha256 of each
  normalized page markup plus the content hash of each embedded resource
  and the normalized `ext_resources` mapping pairs (URL→resource id,
  taken after UUID normalization — raw ids regenerate per export). A
  refresh compares digests: match =
  design unchanged; any difference = design changed, reported per page
  ("design refreshed — review the findings"), never silently ignored
  (Q2-§8, Q5-R1). The recorded refresh manifest (digest + export date)
  is updated as part of the J1 refresh commit once the changed-pages
  report is reviewed and accepted; until then, later runs keep flagging.
- **R-A4** Ingest validates loudly, failing the run naming file and
  cause: a `{{ }}` hole in page markup that is not a legal lookup —
  outside `hint-placeholder-*` attributes, an identifier path (one or
  more dot-separated identifiers: `{{ nav }}`, `{{ item.badge }}`);
  inside them, only the bare constants `true`/`false` (a non-constant
  hole in a hint attribute fails, and a bare constant outside one
  fails);
  a page whose nested template is missing; a missing `page_order`; and
  any structural element outside the recorded bundle contract — a new
  manifest section, an unexpected embedded mime type, an encoding change;
  and pages whose `data-dc-design-system-vars` blocks disagree (the token
  source is canvas-global — R-E2)
  — naming what changed. **A changed page count is a design change, not
  a structural break**: it routes through R-A3's digest flag (the owner
  brings new screens under comparison in J5), never an ingest failure.
  The recorded structural contract itself changes only via an explicit
  engine change (this is J1's "file-list contract").
  *Amendment, hole grammar (owner-accepted via DC-29):* R-A4's letter
  said "not a dotted lookup"; the merged engine (DC-9 / PR #5) enforces
  the grammar above, evidence-backed by a read-only probe of both real
  exports (2026-11-25): 215 distinct hole contents across the 31 pages,
  every one an identifier path — a dotted-only rule would fail every
  real page and contradict R-A2's own acceptance (the real exports must
  ingest). The intent — rejecting non-lookup expressions — is unchanged:
  `{{ a + b }}` still fails. The research doc's §5 "dotted lookups only"
  Interpolation row is annotated accordingly; the M0 generator spec's
  dotted-fixture wording stays as written — the generator emits only
  dotted lookups, a valid subset of the amended grammar.
- **R-A5** Ingest reports whether the unpack carries a design-system
  token source — presence is a `<style data-dc-design-system-vars>`
  block in a page's markup, absence is no such block; absence is data,
  not a failure (see R-E2).

### B — Offline rendering (J2)

- **R-B1** The renderer loads the page from the fake `https://design.test`
  origin and answers, from the render manifest, exactly the requests the
  page makes: the shell at the origin root; `/<uuid>` requests with the
  matching embedded resource's bytes and mime type; and every Google-Fonts
  URL the pages reference answered from the project's font source per R-B3.
  In a healthy render the page unpacks its `__bundler` sections into
  `blob:` URLs and makes **no network requests for embedded resources**;
  the renderer's `/<uuid>` path is a fallback triggered only when the
  page's own runtime script is missing, and the page then asks by the raw
  nested-manifest UUIDs its markup carries (the `dc-res-N-K` placeholders
  are digest-side only). The pages carry **no integrity attributes** on
  any script tag (settled 2026-11-25, R-E2), so none need preserving.
  The runtime's jsdelivr fallback URLs are **not served**: a request to
  one fails the run naming the URL — a live CDN fallback means
  embedded-blob serving broke. Any other outside request **fails the run
  naming the URL**.
- **R-B2** The renderer loads each page headless (Chromium in v1) at the
  project's viewport, loads the required font faces via
  `document.fonts.load()` and fails naming the face if one does not load
  (carried discipline from the predecessor).
- **R-B3** The project's font source (@font-face rules + woff2 files)
  answers every Google-Fonts URL in the unpacked pages — in the
  recorded export these are the fonts.gstatic.com woff2 files referenced
  by the pages' inline `@font-face` set (no css2 request occurs); each
  URL↔family pair pinned by the same contract test as R-B1's
  allow-list.

### C — Map, measurement, judgement (J2, J5)

- **R-C1** Map schema 2: one entry per design screen, addressed by
  **bundle page title** (a title present in the design digest) with an
  optional within-page state; the real route, validated against the
  route manifest the config names; origin (`public`/`seeded`) and
  fixture customer, validated against the persona list the config
  names, or a stated `no_counterpart` reason; the owner's
  `marked` flag; `prepare`, `fonts_required`, ready selector; regions
  with design/app selectors, tolerances (`layout_px` per-axis or number,
  `delta_e`, `null` switches an axis off, `relative_to`), switch-offs
  with reasons carrying measured values and dates; top-level
  `never_compared` (name, label, reason). Owner-only fields: `marked`,
  tolerances, switch-offs, `never_compared`. A contract test keeps the
  map honest (titles exist in the digest, routes exist in the config's
  route manifest, customers exist in the config's persona list, marked ⇔
  regions, reasons well-formed).
- **R-C2** Measurement is carried from the predecessor: boxes, computed
  background/border colours (CIEDE2000), texts present on one side only,
  where clicks lead, page heights, and per-side coverage of the listed
  regions — TS measures, Python judges, nothing judges in the browser.
- **R-C3** Judgement keeps the predecessor's invariants: findings are
  advisory and never fail a build; a difference is found when a measure
  exceeds the region's tolerance; numbers never change a verdict; a stale
  design selector fails the run as a stale map, never as a finding.

### D — Statuses, readers, contract (J2, J3, J6)

- **R-D1** The judge computes a per-screen **convergence status** —
  `differs` / `no differences in the measured part` / `not measured` —
  into the versioned `fidelity.json` machine contract (R-D5); advisory,
  never a gate.
- **R-D2** Every run's output carries **staleness visibility**: the
  export's age (from a recorded refresh manifest: export date + digest)
  and, on a digest mismatch, the changed pages.
- **R-D3** The HTML report keeps the predecessor's shape (per screen and
  browser: side-by-side, slider, difference view, red numbered outlines,
  plain sentences, `Measured:` coverage sentence) and gains the token
  subsection; a clean screen reads "No differences in the measured part",
  never "Matches the design".
- **R-D4** The comment is rendered by the same plain layer as
  `comment.md` (the file the receiver posts verbatim), capped under the
  GitHub 65,536-character body limit by the predecessor's rule ("and N
  more in the report"); the report and the comment cannot disagree. Each
  `comment.md` carries a hidden machine marker (an HTML comment naming
  installation, repo and PR) by which the receiver finds and updates its
  comment in place (R-H3, R-H7).
- **R-D5** The machine-readable output is a **single versioned stable
  contract file, `fidelity.json`** (schema-version field; it carries the
  summary rollup the predecessor kept in `summary.json`, so there is one
  name): findings, per-screen status, staleness, coverage, token drift —
  documented so agents consume data without prose parsing. Breaking
  changes bump the version and are recorded.

### E — Token conformance (J4; gated)

- **R-E1** When a design-system token source is present in the unpack
  — a `<style data-dc-design-system-vars>` block (the settled shape,
  R-E2) — the engine checks the implemented site's **colors and
  typography** against it and reports drift as advisory findings in the
  "Token conformance" subsection, worded by the plain layer. Absent
  source: the subsection states tokens were not compared; never a
  failure. Spacing/radii/shadows are out of v1. Staleness of the source
  against the ds artifact is reported when known, never fatal — and in
  v1 it is never known (the bundle carries no ds metadata; reported as
  unknown).
- **R-E2** Before any M5 code lands, one hands-on verification settles
  whether the bundled export carries the installed design-system token
  source (the 2026-11-25 inspection inventoried none; the known
  `project/ds/` container belongs to the canvas/zip layout). If absent,
  the owner decides with the facts: examine the zip variant as a
  supplementary token source, source tokens from a separate
  design-system artifact export, or keep J4 gated. The outcome and the
  chosen path are recorded in the research doc (§8) and referenced here;
  no token-source path is built on an unverified format assumption.
  **Settled 2026-11-25 (research doc §8 item 7, owner decision):** the
  bundled export carries the tokens **inline** — one identical
  `<style data-dc-design-system-vars>` block on every page (93 CSS
  custom properties: colors, spacing, radii, layout widths, font
  families, typography scale), with no design-system files or metadata.
  That inline block is the **v1 token source**; staleness against the
  design-system source is reported as unknown; the zip variant stays
  unexamined. Pages carry no integrity attributes on script tags (SRI
  hashes exist only as dormant fallback constants inside the embedded
  runtime), so R-B1's renderer has none to preserve. M5 is unblocked.
  The pages' ds-vars blocks are compared at ingest: any disagreement
  between pages is a loud ingest failure naming the pages (the R-A4
  philosophy applied to the token source; default chosen 2026-11-25,
  owner may override in review).

### F — Engine packaging (J0, J7)

- **R-F1** The engine is project-agnostic: every project-specific value
  comes from one config file (design export path, map path, route
  manifest path, persona list path, app start command, login
  storage-state paths, font source, browser projects, default
  tolerances) plus the map and the sources it names; multiple canvases
  are subfolders of the export folder; no portal/uml_tool terms anywhere
  in the engine.
- **R-F2** The engine carries a version stamp; updates reach a project
  **on request only** (the installer bumps the workflow's pinned ref; no
  auto-update mechanism exists).

### G — Reusable workflow (J2 CI half)

- **R-G1** A reusable workflow runs the pinned engine in the installer's
  Actions. Its always-running first step uploads a tiny **correlation
  artifact** (installation, repo, PR, dispatch inputs; verified at M7).
  It then checks out the installer repo **at the PR head** (the system
  under test) and the engine at the pinned SHA, starts the project's app
  (config's start command), runs measure → judge → report, and uploads the
  report (zip), `comment.md`, and `fidelity.json` as artifacts.
- **R-G2** The workflow fails loudly on missing prerequisites (no map, no
  export, app does not start), each failure naming the gap; least-
  privilege `permissions:`; a per-PR concurrency group; third-party
  actions pinned to full commit SHAs, the engine ref pinned.
- **R-G3** The engine runs locally without CI (same config, same outputs)
  so the developer loop (J2) and agents (J6) work offline; local and CI
  runs on identical inputs **with the same fonts and the same browser
  build** produce byte-identical `fidelity.json` (paths recorded
  repo-relative only). Where fonts or browser build differ, the numbers can
  differ; the engine does not hide that (DC-22, decision D-1).

### H — App and receiver (J0, J7)

- **R-H1** On `installation.created` — and on repos later added to an
  existing installation (event semantics verified at M7) — the receiver
  opens a **welcome PR** on the repo's default branch: the caller
  workflow (engine pinned to the current engine SHA) and a commented
  config skeleton. Each repo in a multi-repo installation gets its own.
- **R-H2** On `pull_request` events for an installation: if the config
  file is present **on the default branch**, dispatch the
  **default-branch version of the caller
  workflow** (Actions:write) — the workflow checks out the PR head only
  as the system under test, so PR-authored workflow edits or engine-pin
  edits never execute (R-F2 holds under PRs); pull requests from forks
  get no dispatch (recorded v1 limitation). If the config is absent,
  **stay silent** (no comment, no dispatch). Exact dispatch/ref
  semantics verified at M7.
- **R-H3** On the workflow's completion, the receiver downloads the
  artifacts and posts `comment.md` **verbatim** as the app bot on the PR
  (updating the existing comment in place). If the file exceeds the
  65,536-character API limit (the plain layer prevents this), the
  receiver posts a fixed constant fallback line pointing at the artifact
  — never an edited comment.
- **R-H4** The receiver verifies every webhook signature
  (`x-hub-signature-256`, HMAC-SHA256 with the webhook secret) and
  rejects the rest. App permissions are minimal: contents read/write,
  actions write, pull requests write, workflows write (the welcome PR
  adds the caller file under `.github/workflows/`, R-H1; owner approved
  2026-11-29), issues write (the verdict comment on a PR is an issue
  comment; owner approved 2026-11-30), metadata read.
- **R-H5** The receiver is a stateless service on Google Cloud Run; the
  app's private key lives only operator-side; it mints 1-hour
  installation tokens per event; installer repos hold no secrets.
- **R-H6** There is no fallback comment identity: no app credentials on
  an event path means the receiver did not run; the workflow's own
  prerequisite failures name the gap.
- **R-H7** A configured PR is never left silently without a verdict:
  when the dispatched workflow fails, completes without artifacts, or
  the artifact download fails, the receiver posts a fixed constant
  failure line naming the Actions run. The failure line embeds the same
  machine marker (R-D4); the receiver correlates a run to its PR via
  the correlation artifact the workflow uploads as its always-running
  first step (R-G1) — dispatch inputs verified to surface in the
  `workflow_run` payload at M7, including the `startup_failure`
  conclusion (an invalid caller workflow runs no step and leaves no
  correlation artifact). It finds and updates its existing
  comment by the machine marker. Missed events (receiver
  downtime) are recoverable by manual redelivery from the app's
  settings — not auto-retried in v1.
- **R-H8** The receiver creates, changes or deletes files under
  `.github/workflows/` **only through the welcome pull request**
  (R-H1): on a new branch, never directly on the default branch;
  merging it is the installer's action (owner, 2026-11-29). This guards
  against the receiver's own mistakes. GitHub cannot scope the
  permission this narrowly, so it does not restrain someone who holds
  the app's key (R-H4, R-H5).

### I — Privacy, publish, operate (J7)

- **R-I1** The engine repo contains no personal identifiers and no real
  exports: fixtures are synthetic bundles built by a generator in the
  engine's tests; the real export, map and personas live only in the
  private first-project repo.
- **R-I2** Publish sequence: engine repo **private while tested** → flip
  public → app installable via URL → marketplace listing (free plan) once
  proven. Each step is a deliberate operator action.
- **R-I3** Receiver operation: deploy/monitor on Cloud Run; key custody
  operator-side. Installers pin an engine **commit** (the pinned SHA, R-G1);
  engine releases are also tagged `v` + the engine's version, and CI checks
  the tag against that version, so a pin bump is a reviewable one-line
  commit whose SHA a person can match to a release (DC-22, decision D-3).

## 4. Acceptance criteria

- **R-A1** Unpacking the recorded real export yields 31 pages whose
  decoded markup equals the gzip-decompressed manifest entries; a
  truncated or non-gzip entry fails naming the page.
- **R-A2** Unpacking the two recorded exports ("Orrial console screens
  .html", "… screens 1.html") produces **byte-identical normalized
  output**; the prototype `scratch/diff_exports2.py` results (31/31
  masked-identical) are reproduced by the engine's normalizer. In the
  engine's CI this property is proven on generator fixtures whose UUIDs
  regenerate between builds; the two-real-export check is the private
  repo's dogfood check, recorded there (R-I1).
- **R-A3** The digest of export 1 equals the digest of export 2; flipping
  one byte inside a page's markup (fixture) changes that page's digest
  and no other; the refresh check reports the changed page and exits 0
  with the flag (digest differences are findings-adjacent flags, not
  pipeline failures).
- **R-A4** A fixture page with `{{ a + b }}` in markup fails ingest
  naming the file and hole; identifier-path holes — single-segment
  (`{{ nav }}`) and dotted (`{{ item.badge }}`) — pass; bare
  `{{ true }}`/`{{ false }}` outside `hint-placeholder-*` attributes
  fail; `hint-placeholder-val="{{ true }}"` passes; a page missing its
  nested template fails naming the page.
- **R-A5** A bundle without token source prints "tokens were not
  compared"; none of A5's outcomes affects the exit code.
- **R-A4/R-E2** A fixture whose second page's `data-dc-design-system-vars`
  block differs by one byte from the first page's fails ingest naming
  the pages.
- **R-B1** A recorded offline render requests only its embedded-blob
  ids and the gstatic font URLs, all answered from disk; a request to a
  jsdelivr fallback URL fails the run naming the URL; a fixture page
  adding a new outside URL fails the run naming the URL.
- **R-B2** A render with a deliberately broken font URL fails naming the
  face; the carried `document.fonts.load()` behaviour is preserved.
- **R-B3** The contract test fails when a pin's URL or family is edited.
- **R-C1** The committed sample map passes the contract test; a title not
  in the digest, a route not in the config's route manifest, a marked screen
  without regions, an unmarked one with regions, and a reason without
  measured values each fail the test.
- **R-C2/R-C3** The predecessor's judge/plain unit suites, adapted to
  schema 2, pass unchanged in intent: numbers never change a verdict; a
  stale selector is a run failure; tolerance breaches are findings.
- **R-D1** A recorded match screen with regions yields "no differences in
  the measured part"; a screen with a tolerance breach yields `differs`;
  an unmarked screen yields `not measured`; none changes the exit code.
- **R-D2** After a digest mismatch the output names the changed pages;
  with a recorded refresh manifest the output prints the export age.
- **R-D3** A report built from a match screen contains the new heading and
  the `Measured:` sentence and does not contain "Matches the design".
- **R-D4** A comment built from a 20-finding fixture stays under 65,536
  characters, ends with the "and N more in the report" line, and equals
  the report's sentences (shared plain layer).
- **R-D5** The JSON contract test fails on any removed/renamed field
  without a version bump; the schema document lists every field.
- **R-E1** With a synthetic token source present, a colour drift in a
  fixture page produces a "Token conformance" finding; without it, the
  subsection says tokens were not compared; exit code unaffected in both.
- **R-E2** The bundled export is inspected for a token source and
  integrity attributes; the outcome, the decision path, and the
  integrity-attribute finding are recorded in the research doc (§8) and
  referenced here, before any M5 code lands.
- **R-F1** A config referencing only engine-relative paths runs the whole
  pipeline on the sample project; a grep contract fails on portal terms
  in the engine.
- **R-F2** No engine code path fetches a newer engine; the workflow's
  engine ref is a literal pin in the installer's file.
- **R-G1** A dry run of the workflow against the sample project (act or
  recorded steps) produces the same run outputs — report zip,
  `comment.md`, `fidelity.json` — as a local run (the correlation
  artifact is CI-only).
- **R-G2** A workflow with an unpinned third-party action or a removed
  `permissions:` block fails the workflow contract test; two concurrent
  runs on one PR share the concurrency group.
- **R-G3** Local and CI runs on identical inputs, with the same fonts and
  the same browser build, produce byte-identical `fidelity.json` (paths
  recorded repo-relative only). A pinned run of the sample reproduces the
  recorded file on a developer machine and on the CI runner.
- **R-H1** A recorded `installation.created` webhook yields exactly one
  PR containing the workflow file (pinned ref) and the config skeleton,
  targeted at the default branch; adding a repo to an existing
  installation yields the same welcome PR for that repo.
- **R-H2** A PR webhook with the config present **on the default
  branch** dispatches the default-branch workflow once (idempotent under
  retry); a PR that edits the caller workflow or the engine pin still
  executes the default-branch version; a fork PR dispatches nothing; a
  setup PR that adds the config (not yet on the default branch)
  dispatches nothing; without config, no API mutation occurs
  (verifiable from the receiver's log).
- **R-H3** A recorded `workflow_run.completed` posts `comment.md` bytes
  verbatim; a re-run updates the same comment; an oversized file yields
  the fixed fallback line.
- **R-H4** A webhook with a wrong or missing signature gets HTTP 401 and
  no processing; the permissions block matches the minimal set exactly.
- **R-H5** The receiver holds no state between requests (redeploy mid-
  flow is safe); secrets appear only from the platform's secret store.
- **R-H6** No code path posts with `GITHUB_TOKEN`; grep contract.
- **R-H7** A recorded failed workflow run (no artifacts) posts the
  constant failure line carrying the machine marker; a later successful
  run updates the same comment via the marker; an event with a valid
  signature but a renamed caller workflow posts the failure line naming
  the missing workflow; a `startup_failure` run (invalid caller
  workflow — no step ran, no correlation artifact) posts the failure
  line too.
- **R-H8** Against the fake GitHub API, across every event the receiver
  handles and every way of writing a file or moving a branch, the only
  write under `.github/workflows/` is the caller file on the welcome
  pull request's new branch; nothing writes it to the default branch and
  the receiver never merges that pull request.
- **R-I1** A repo-content scan (names, sample data, absolute paths) finds
  no personal identifiers in the engine; the generator-built fixture
  bundle contains only synthetic names.
- **R-I2** The publish checklist exists as a runbook; each step is a
  separate operator action (docs, not code).
- **R-I3** Engine releases are git tags named `v` + the engine's version;
  CI fails a tag that does not match the version in the code. The sample
  workflow's pin is the commit that tag points to.

## 5. Testing plan

Layers per the repo's test-development standards; tests first, smallest
layer that proves each requirement.

| Layer | What | Notes |
| --- | --- | --- |
| L1 unit | normalizer/digest (R-A2, R-A3), ingest validation (R-A4), judge + plain adaptations, converged status, staleness, token drift, comment size rule (R-D4) | Python, stdlib + pytest/hypothesis as before; **synthetic bundle generator** (a tiny 2-page valid bundle + corruption knobs) is the fixture source — no real export in the engine repo |
| L2 contract | map schema 2, JSON output contract, engine config schema, workflow file (SHA pins, permissions, concurrency), URL↔font pins, verbatim-comment contract, comment machine-marker, no-`GITHUB_TOKEN`/no-portal-terms greps | each contract test fails on its named breakage |
| L3 subsystem | offline renderer against the synthetic bundle in Chromium (recorded network: only pinned URLs), refresh flow end-to-end on fixtures, receiver against a fake GitHub API (recorded webhooks) including failure paths: failed workflow, missing artifact, download failure, dispatch of a renamed workflow | the real 5.4 MB export is exercised only in the private project repo |
| L4 product | the carried report browser-check (Chromium/Firefox/WebKit; canaries) adapted to the new report; a staging J0 run: install app on the private repo → welcome PR → merge → PR run → bot comment | receiver deployed to Cloud Run staging |
| mutation checks (hand) | drop the digest masking, let numbers change a verdict, edit `comment.md` in the receiver, remove a pin, weaken the signature check | each must make a named test fail |

Carried suites: the predecessor's unit suites (judge, plain, report,
PR fidelity) are adapted, not rewritten; the map/CI/render contract tests
are replaced by their schema-2 versions.

## 6. Implementation plan (smallest sequential changes; test first)

1. **M0 — synthetic bundle generator.** Build the fixture generator (valid
   minimal bundle + corruption knobs) from the decoded real layout.
   Verify: L1 tests of the generator round-trip; layout matches the
   recorded export's shape — including the inline ds-vars token block
   (R-E2).
2. **M1 — ingest: unpack, normalize, digest, refresh check** (R-A1..A5).
   Test: L1 digest equality on generator fixtures whose UUIDs regenerate
   between builds. Verify: R-A1..A5. (The two-real-export equality check
   is M1b's dogfood check.)
2b. **M1b — private first-project repo.** Create the Orrial repo: config,
   the 31-screen schema-2 map, personas, font source, the bundled export
   checked in with its recorded digest manifest. Verify: the dogfood
   digest-equality check on the two real exports (R-A2's private half);
   the repo becomes M2's integration target and M7/M8's staging
   installer.
3. **M2 — offline renderer v2** (R-B1..B3): serve the unpacked pages'
   embedded blobs + gstatic fonts from a fake origin; port the fonts
   discipline. Verify: R-B1/B2 recorded-network render; contract test
   for pins.
4. **M3 — map schema 2 + measuring spec + judge** (R-C1..C3): port the
   collector/measurer; title-addressed screens; adapt judge/plain unit
   suites. Verify: R-C*; predecessor suites pass in intent.
5. **M4 — statuses and readers** (R-D1..D5): converged status, staleness
   lines, report additions, `comment.md` rendering under the size cap,
   JSON schema document. Verify: R-D*.
6. **M5 — token conformance v1** (R-E1): colors + typography vs the
   unpacked token source (the inline `data-dc-design-system-vars` block
   per R-E2's settled outcome). Verify: R-E1 fixtures.
7. **M6 — engine packaging + reusable workflow** (R-F*, R-G*): config
   schema, project-agnostic sweep, version stamp, reusable workflow +
   caller template + engine CI. Verify: R-F*/R-G* contracts; local/CI
   parity dry run.
8. **M7 — app + receiver** (R-H*): app registration (minimal
   permissions), receiver service (signature verify, welcome PR,
   dispatch, artifact→verbatim comment), Cloud Run staging deploy.
   Verify: R-H* against recorded webhooks, then the staging J0 run.
9. **M8 — publish + operate** (R-I*): flip engine public, install-URL,
   runbook, marketplace listing later. Verify: R-I2 checklist executed.

Dependency notes: M2–M5 depend on M1's normalized unpack; M1b (the
private first-project repo) lands right after M1 and is M2's integration
target and M7/M8's staging installer; M5 starts only after R-E2's
verification is recorded; M7 depends on M6's workflow and is where the
dispatch/ref and `installation_repositories` semantics get verified
(R-H1, R-H2) along with R-H7's dispatch-input and `startup_failure`
verification; M8 last.
