# REQUIREMENTS — M4b: report v2 + comment.md with the machine marker (DC-16)

Jira: DC-16 (parent DC-3, M4) · Master spec: `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` §3 D (R-D3, R-D4), §4 (R-D3/D4 ACs) · Design doc: section "M4b" (written by stage 1 of the implementation plan) · Predecessor sources: `e2e/scripts/design_compare_report.py`, `e2e/scripts/pr_feedback.py`, `e2e/tests/design_compare.spec.ts`, `e2e/report_tests/design_report.spec.ts` (adapted copies, per the M3c pattern — originals byte-untouched).

Owner decisions taken 2026-11-30 (this conversation):

- **D-1 Marker plumbing:** env vars on the reusable workflow's engine step (`DC_VERDICT_*`), read by `engine/run.py`; absent (or empty — see F4) locally → `comment.md` is written without the marker line. Follows the M6b precedent ("values reach scripts through env; no `${{ }}` inside a `run:` block").
- **D-2 Report link:** the comment's closing sentence points at the Actions run's artifacts (run URL via env) and names the report file to open after download/unzip — the v1 wording pattern, matching the receiver's failure/fallback lines, which link the same run URL. **Why a run URL and not the v1 direct artifact link:** the engine renders `comment.md` before any upload exists, so the artifact id is unknowable at render time; the run URL is the only stable link the engine can bake in (the receiver's own lines do the same). Report artifact/zip name stays `design-compare-report` (v1's); DC-32 confirms when it wires the upload.

Master-AC deviations, stated for the audit trail (flagged to the owner for the master-spec text):

- Master R-D4's AC says the comment "ends with" the "and N more in the report" line; this task implements it as "ends its per-screen section with" — the footer and the report sentence follow, the predecessor's proven shape.
- Master R-D3's "gains the token subsection" and its AC's "new heading" complete at DC-19; this task verifies the R-D3 ACs that do not involve tokens.

**Update 2026-12-03:** DC-17 (M4c) merged while this task was in progress. The
judge now writes one `fidelity.json` (`schema_version` 3); `summary.json` and the
per-browser fidelity files are gone. §1 records the state at the start; §2 onwards
is current.

## 1. As Is (verified 2026-11-30, `main` at `1b76d1d`)

- The engine measures (M3b) and judges (M3c/M4a) but renders nothing a
  person reads: no HTML report, no `comment.md`. The predecessor's
  report/comment builders (`e2e/scripts/design_compare_report.py`,
  `pr_feedback.py`) serve only the old e2e pipeline and stay untouched
  (as do all predecessor files under `e2e/`).
- The measuring stage captures no pictures: DC-13's port dropped the
  predecessor's PNG captures deliberately ("the report's pictures are
  DC-16/DC-32's call"), and the measure record has no `images` field.
- `summary.json` (M4a) records `convergence[]` (per map screen:
  `title`, optional `state`, `status` ∈ `differs` /
  `no differences in the measured part` / `not measured`),
  `staleness[]` (per canvas: manifest state, `export_date`, `age_days`,
  `design_refreshed`, `changed`, `added`, `removed`) and `as_of` —
  recorded only; no reader words them. The staleness lines a run
  prints are composed by the judge at print time from the records'
  fields; `summary.json` holds no line text.
- The receiver (M7b) posts `comment.md` verbatim from the
  `design-compare-comment` artifact (a zip holding `comment.md` at its
  root), refuses bodies over 65,536 characters (`COMMENT_BODY_LIMIT`,
  posts the fallback line instead), and finds its previous comment by
  the machine marker `<!-- design-compare verdict: installation={id}
  repository={owner/repo} pull_request={n} -->` (pinned byte-for-byte
  in `app/receiver/contract.py::marker`). No engine code renders that
  marker today.
- The reusable workflow (M6b) receives `installation_id`,
  `repository`, `pull_request_number` as inputs and passes the engine
  only `--measure-dir` / `--out-dir`; its contract test pins nine steps
  by position, forbids `${{ }}` inside `run:` blocks, and pins the
  record step's env.
- The engine's run command output is pinned byte-for-byte on the
  sample project (toolchain-gated); the report stage must not add
  console lines.
- J1 (refresh journey) tells the owner to "record the new digest
  manifest" but names no path; M4a fixed the convention
  `refresh-manifests/<canvas>.json` at the project root and left its
  written home to DC-16.

## 2. To Be

A local run and every workflow run produce, in the out-dir, a
`design-report.html` and a `comment.md` — the two things J2/J3 readers
actually open. The report keeps the predecessor's proven shape (per
screen and browser: side-by-side, slider, difference view, red numbered
outlines, plain sentences, the `Measured:` coverage sentence), now fed
by the engine's schema-2 records through `engine/plain.py`. Clean
screens read "No differences in the measured part", never "Matches the
design". The measuring stage captures each side of every measured
screen; pictures ride in the measure dir as PNG files named by the
measure record's new `images` field. `comment.md` is rendered by the
same plain layer from the same parsed model, so report and comment
cannot disagree; it is capped under GitHub's 65,536-character body
limit with the predecessor's fold rule and opens with the machine
marker (values from `DC_VERDICT_*` env; omitted when they are absent
or empty — every local run) so the receiver updates one comment in
place. Per-screen convergence statuses are worded; a screen's canvas
staleness (design refreshed, changed pages) is attached to the screen
whose title matches; the staleness lines reach the comment verbatim
(the judge records the line it prints as an additive summary field).
The workflow hands the engine the marker triple and the run URL via
env on its engine step; the contract test pins them. J1 names the
refresh-manifest convention.

Out of scope: the token subsection (DC-19), any workflow upload step or
zip building (DC-32), the shape of `fidelity.json` (DC-17), the receiver
(Done in M7b), changes to the judge's records' meaning (M4a owns them;
one additive summary field is this task's exception, see F7),
predecessor files under `e2e/` (all byte-untouched).

## 3. Requirements

- **F1 — Capture in the measuring stage.** For every marked screen the
  driver measures, it captures both sides as PNG files in the measure
  dir: the app side after the route/landmark asserts and before
  regions are measured; the design side after ready/fonts/settle and
  before regions are measured. The recipe is the predecessor's: full
  page, CSS-pixel scale, animations disabled, caret hidden (mask
  selectors stay dropped — project-specific). The screen's measure
  record gains `images: {design, app}` (file names only); the record
  schema stays 2 (additive field, the M4a precedent). File names are
  engine-generated to the predecessor's safe-name pattern
  (`[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png`) — schema 2 has no screen
  id, so names derive from browser + address, slugged, with a digest
  suffix keeping them unique and collision-proof. `measure.py` clears
  stale `*.png` from the measure dir alongside stale
  `*.measure.json`. A failed capture fails the screen (the stage's
  all-or-nothing rule unchanged); a screen measured without pictures
  is a stage fault, never a silent picture-less report. A capture's
  dimensions must match the record's own `page_box` geometry — pinned
  by the measure-record contract test, so an outline can never sit on
  a picture taken at another size or scale.
- **F2 — Report v2 (`engine/report.py`, adapted copy).** One new
  stdlib module parses the run's records — measure files via
  `engine/plain.py` parsers and the single `fidelity.json` (an unknown
  `schema_version` is refused as bad data) — and writes `design-report.html` into the out-dir:
  per screen and browser the side-by-side, slider and difference views
  over the two pictures (data URIs), red numbered outlines for listed
  findings (one number per region per side, numbers fixed per screen,
  tooltip carries the region's sentences), dashed outlines for **blocks
  no listed region covers** (the predecessor's unlisted-block dash and
  its share-of-page sentence), plain sentences from the plain layer,
  the `Measured:` coverage sentence, per-screen convergence status
  words (R-D1's three strings only), the canvas staleness attached to
  the screen whose title matches (changed pages named; "design
  refreshed — review the findings" wording when the screen's page is
  in the canvas's `changed` list), the staleness lines quoted verbatim
  from the records (F7), and the "nothing was measured" notice when
  the summary says so. A clean screen reads "No differences in the
  measured part"; the words "Matches the design" appear nowhere.
  Copied prose is re-worded project-agnostic ("the design exports" —
  never "Claude Design", never "the console"). Screens are keyed and
  labelled by title and state; every untrusted string is escaped for
  HTML — screen titles, and staleness page titles explicitly (they
  are raw ingest text and never passed the title rule; the export is
  checked out at the PR head, so a PR can plant a hostile title that
  reaches a bot-posted comment and the uploaded report). Trust and
  caps carry from the predecessor: every string escaped, CSP as the
  first `<head>` element with the one hashed inline script, no outside
  requests, per-picture checks (PNG signature, ≤2 MiB, ≤8,000 px a
  side, ≤12 MP — a picture whose declared or decoded geometry
  disagrees with the record's `page_box` is vetted out like an
  unreadable one, with the visible note) with a left-out picture noted
  visibly while the run stays exit 0, per-screen/browser/difference
  caps, the 12 MiB total file cap with the predecessor's budget
  (pictures are added project by project until the cap; the rest are
  left out and named in a note), and bad *data* (unreadable JSON,
  wrong shape, non-finite box) as an error block plus exit 2. No
  report possible (no summary) is the judge's failure, already fatal
  upstream.
- **F3 — comment.md.** The same module renders `comment.md` into the
  out-dir from the same parsed model: hidden marker line first (when
  the env triple exists — F4), then one section per **map screen**
  (all of them, differing screens first, then the rest — the
  predecessor's set), each section: bold title with its convergence
  status, then the predecessor's block, byte-equal to the report's
  sentences — up to four difference lines (largest first, each naming
  its browsers), "and N more in the report" when more, the coverage
  sentence, the blocks sentence, the texts sentence, the navigation
  line — then the screen's attached staleness facts; then once the
  footer with counts, the browsers-without-measurement note, the
  staleness lines (verbatim from the records), and the closing report
  sentence. Total length stays under 65,536 characters: sections are
  sorted differing-first and whole sections are dropped from the
  ordered end (matching screens are dropped first), reserving room
  for the footer and the closing sentence, until the body fits;
  dropped screens are counted and named in an "and N more screens in
  the report" line after the last kept section, before the footer. The variable
  lists inside what remains — a screen's difference lines, a canvas's
  `changed`/`added`/`removed` page titles — are capped as the
  predecessor caps every list it prints; if even the fixed content
  (marker, one section, footer, closing sentence) plus capped lists
  cannot fit, the page lists are truncated with a visible note, and
  the receiver's fallback line remains the accepted backstop for the
  theoretically unreachable remainder. A screen's
  state is a list of steps and is worded with the title. The blocks,
  texts and clicks lines carry the largest figure of any compared
  browser per side, and a browser with no verdict is named. The
  page's screen cap takes differing screens first. Titles and page
  titles are escaped for Markdown (the same text as the report once rendered): a
  zero-width space follows every `@` (a backslash does not stop a
  GitHub mention), and square brackets, backticks and backslashes are
  escaped. The quoted staleness lines stay byte-equal to the run's
  printed line and sit in a code span, so nothing in them mentions,
  links or renders. A bare URL in a title still auto-links (stated limit). The closing
  sentence names the report file and links the
  run (`DC_VERDICT_RUN_URL`), worded like the receiver's lines;
  without a non-empty run URL (local runs) it names the file only.
  The URL is workflow-assembled trusted context; a locally planted
  value lands only in a local file nobody posts, and is accepted as
  such.
- **F4 — Machine marker.** The engine builds the marker to the exact
  receiver format: one line, single spaces, no trailing text —
  byte-equal to `app/receiver/contract.marker()` for the same triple,
  pinned by a contract test that imports both modules. It is rendered
  as `comment.md`'s first line exactly when all three `DC_VERDICT_*`
  triple values are present **and non-empty** (an empty value counts
  as missing — `os.environ` cannot be trusted to distinguish, and a
  half marker could never match the receiver's scan); no placeholder
  values are ever invented (a made-up triple could collide with a real
  PR's marker if a local file were pasted by hand).
- **F5 — run.py wiring.** The report pair is cleared at run start —
  beside the judge's own output cleanup, before the config loads — so
  a run that fails anywhere (app never starts, judge exits 2, report
  stage exits 2) leaves no stale `design-report.html` / `comment.md`
  to read. The report stage then runs after the judge, in process,
  and writes both files into the out-dir. Marker values come from env
  `DC_VERDICT_INSTALLATION_ID`, `DC_VERDICT_REPOSITORY`,
  `DC_VERDICT_PULL_REQUEST_NUMBER`, `DC_VERDICT_RUN_URL`; any triple
  member missing or empty means no marker; the run URL is independent
  of the triple. A report-stage failure fails the run (exit 1 — the
  run command's own failure code, as for the judge, app and measuring
  stages; exit 2 is the judge CLI's pipeline-fault code) with one
  line. The stage prints nothing on success — the sample run's pinned
  console bytes are unchanged.
- **F6 — Workflow env.** The reusable workflow's engine step gains
  `env:` with exactly: `DC_VERDICT_INSTALLATION_ID:
  ${{ inputs.installation_id }}`, `DC_VERDICT_REPOSITORY:
  ${{ inputs.repository }}`, `DC_VERDICT_PULL_REQUEST_NUMBER:
  ${{ inputs.pull_request_number }}`,
  `DC_VERDICT_RUN_URL: ${{ github.server_url }}/${{ github.repository
  }}/actions/runs/${{ github.run_id }}` (pinned literally, as the
  record step's env is, so the comment's link cannot drift from the
  receiver's lines). Step count stays nine; no `${{ }}` inside `run:`
  blocks; the contract test pins the engine step's env keys and each
  mapping.
- **F7 — Words from the M4a records.** The convergence status is
  worded per screen from `fidelity.json`'s `convergence` (`title`, `state` when the
  map screen has one, `status` — one entry per map screen in map
  order), using only R-D1's three strings; per-browser reasons are
  worded from the verdicts behind them. The judge records each
  canvas's printed staleness line verbatim as an additive
  `fidelity.json` field (one `line` per staleness record; an addition,
  so no version bump, per `docs/fidelity-schema.md`) — one composer per sentence, and the
  readers quote it, so a comment's line can never drift from the
  printed one. A canvas's `changed`/`added`/`removed` page titles
  attach to the screen whose title matches; pages with no matching
  screen stay listed under their canvas. Titles and page titles for
  all of this are read from the records (raw), never from a printed
  line (printed lines have control characters replaced), and are
  escaped for HTML and Markdown at render (F2/F3).
- **F8 — Runbook wording.** J1 (the owner's refresh journey) names the
  convention in its step 2: the refresh commit records
  `refresh-manifests/<canvas>.json` at the project root. No other
  journey or README change.

Hand-offs recorded for the tickets that follow (the DC-20 field-name
coordination is the precedent for this class of cross-ticket pin):

- **DC-32 must zip the out-dir's contents at the artifact zip's root**:
  `design-report.html` (and `comment.md`, which lives there too) sit
  directly inside `design-compare-report.zip` — the same flat layout
  the receiver's comment artifact already uses, and the layout the
  closing sentence's "open `design-report.html`" instruction assumes.
  The same flat rule applies to `design-compare-comment`: it must
  hold `comment.md` at its root — the receiver reads that exact
  member.
- **DC-22** wires the report browser check into CI's browser job when
  it lands (see AC-10).

## 4. Acceptance criteria

- **AC-1 (F1)** A sample-project run with the toolchain writes, per
  measured screen per browser, two PNGs in the measure dir whose names
  match the safe-name pattern and whose dimensions match the record's
  `page_box`; the screen's measure record names exactly those files;
  a re-run replaces them (no stale picture from the previous run
  survives); a capture failure fails the stage naming the screen and
  side. Without the toolchain the Python suites skip with a stated
  reason (existing gate).
- **AC-2 (F2)** A report built from a match screen contains
  "No differences in the measured part" and the `Measured:` sentence
  and does not contain "Matches the design"; a differing screen shows
  its two pictures in all three views with numbered outlines whose
  numbers match the listed findings, and dashed outlines (with the
  share sentence) for blocks no listed region covers; a screen no
  browser compared shows no "matches" wording and no outlines.
- **AC-3 (F2)** A fixture whose picture is not a PNG, exceeds 2 MiB,
  8,000 px a side or 12 MP — or whose geometry disagrees with the
  record's `page_box` — is left out with a visible note, exit 0; a
  fixture whose pictures together pass the 12 MiB file cap drops the
  later pictures with the budget note, list complete; a fixture with
  malformed JSON, a wrong-shaped record or a non-finite box produces
  that screen's error block and exit 2.
- **AC-4 (F3)** A comment built from a 20-finding fixture stays under
  65,536 characters, ends its per-screen section with the
  "and N more in the report" line, and every sentence it shares with
  the report is byte-equal to the report's (same plain layer, same
  parse); a fixture whose sections overflow the cap trims whole
  sections from the ordered end and says so; a fixture whose fixed
  content plus capped lists exceeds the cap truncates the page lists
  with the visible note and still stays under the cap; the staleness
  line in the comment is byte-equal to the line the run printed (L2
  pin).
- **AC-5 (F4)** For the same triple, the engine's marker string equals
  `contract.marker()`'s byte-for-byte (contract test, both imported);
  with any triple member missing **or empty**, `comment.md` starts
  with the body, not a marker, and no `installation=` placeholder
  appears anywhere; with all three set, the marker is exactly one line
  with single spaces and no trailing text on that line.
- **AC-6 (F5)** A sample run without the env writes both files and
  leaves the pinned console output byte-identical; with the env set to
  the dry run's values, `comment.md` opens with the marker and carries
  the run-URL sentence; a stale report/comment pair from a previous
  run is gone after a run that fails **before the report stage** (the
  judge exits 2) as well as after one that fails in it.
- **AC-7 (F6)** The workflow contract test passes with the engine
  step's env pinned key-for-key to the four literal mappings of F6,
  and still fails the pinned mutations plus new ones: a removed var, a
  wrong mapping, a second job.
- **AC-8 (F7)** In the **report and the comment both**, fixtures with
  one `differs`, one `no differences in the measured part` and one
  `not measured` screen word all three and no fourth string; a screen
  whose canvas record shows its page in `changed` reads "design
  refreshed — review the findings" with the changed page named; the
  staleness lines in both outputs are byte-equal to the summary's
  recorded `line` fields; changed pages with no matching screen appear
  only under their canvas; a screen title containing `@` and
  punctuation and a changed-page title containing markup each render
  escaped in both outputs and unescaped in no attribute.
- **AC-9 (F8)** J1's step 2 names `refresh-manifests/<canvas>.json`
  at the project root.
- **AC-10 (carried)** The engine's own report browser check —
  `engine/report.spec.ts`, an adapted copy of the predecessor spec;
  no `e2e/` file changes — opens an engine-built report (the L3
  sample run's output) in Chromium, Firefox and WebKit plus its
  canaries: views switch, outlines render, the CSP holds, no console
  errors. It runs wherever the toolchain exists and skips with a
  stated reason where it does not (CI's browser job is DC-22's).
- **AC-11 (project-agnostic)** The rendered report and comment contain
  none of the predecessor's project-specific strings ("Claude Design",
  "the console"); the project-agnostic grep contract stays green.

## 5. Testing plan

Layers (per the test-development standard — lowest layer that can
prove each claim):

- **L1 unit** (`tests/unit/test_engine_report.py`, new; adapted in
  intent from `tests/unit/test_e2e_design_compare_report.py` and the
  predecessor's comment suites): parse/model (measure + fidelity.json through `plain.py`), HTML rendering (views, outlines,
  dashes, escapes, caps, budget, error blocks, picture vetting),
  comment rendering (screen set and order, per-section block, fold,
  cap floor, footer, marker placement, link sentence, list caps),
  convergence wording, staleness verbatim quoting, changed-page
  attachment, env-absent and env-empty behavior. Hypothesis where the
  predecessor used it (oversized boxes, weird titles). Capture unit
  tests join the engine's TS suites (`measure.spec.ts` planted-engine
  path) with the existing toolchain gate.
- **L2 contract**: engine marker ↔ `app/receiver/contract.marker()`
  byte equality; engine's body-limit constant ↔ the receiver's
  `COMMENT_BODY_LIMIT` byte equality (the `CONFIG_FILENAME`
  precedent: re-declared, pinned by contract test — the engine cannot
  import the app); measure-record `images` shape and capture geometry
  ↔ report reader (caps table pinned both sides, M3b pattern);
  report ↔ comment sentence equality; comment staleness line ↔ the
  run's printed line (same recorded field both read); workflow env
  pin in `tests/integration/test_design_compare_workflow_contract.py`.
- **L3 subsystem**: `engine/run.py` on the sample project
  (toolchain-gated, existing pattern) produces both files; env-absent
  and env-set variants; stale-output cleanup including the
  early-failure case; exit codes.
- **L4 product**: `engine/report.spec.ts` (adapted copy of
  `e2e/report_tests/design_report.spec.ts`) against the L3
  engine-built report — Chromium/Firefox/WebKit + canaries,
  toolchain-gated until DC-22 wires the CI browser job.
- **Determinism**: fixtures over live exports; the report dates
  nothing itself (`as_of` comes from the summary); no sleep waits in
  the TS tests (existing pattern).
- **Mutation checks** (hand-turned, one test each): escape dropped for
  one field (title); escape dropped for a changed-page title; cap
  check off by one; marker single-space doubled; "no differences in
  the measured part" flipped to "matches"; a changed page attached to
  the wrong screen; a staleness line recomposed instead of quoted;
  capture failure swallowed.

## 6. Implementation plan (smallest sequential changes; test first)

1. Design doc "M4b" section (To Be + decisions + why), step file
   `.system_design/steps/m4b_report_comment.md` (`depends_on:
   m3b_measuring_spec, m3c_judge_plain_adaptation, m4a_status_staleness,
   m6b_reusable_workflow, m7b_receiver_service`), index regen.
   Verify: `system-design-reviewer` has no open finding;
   `python scripts/regenerate_step_index.py` exits 0.
2. F4 marker + F3's body-limit constant: contract tests first (red:
   no engine marker or limit exists), then the two constants in the
   new module. Verify: contract tests green; receiver suite untouched
   and green.
3. F1 capture: TS tests first (`measure.spec.ts` / `driver.spec.ts`
   planted-engine cases for images, recipe, cleanup), then
   `measure.ts` capture + record `images`, `measure.py` PNG cleanup.
   Verify: new tests watched red; engine TS + Python measure suites
   green.
4. F2 parse/model + HTML report: port the predecessor unit suite
   adapted to schema-2 records and the new wording (watch the ported
   tests fail on the missing module), then build the module to green:
   parsers → model → HTML render → picture vetting → caps → budget.
   Verify: suite green; the two wording ACs watched red first.
   Register `tests/unit/test_engine_report.py` in `ci.yml` and
   `CI_TEST_FILES` in the same change — a suite absent from both
   silently never runs in CI (two-way pin).
5. F7 judge field: unit tests first on the judge (one additive `line`
   per staleness record; printed line == recorded line), then the
   one-line judge change and the M4a pin update. Verify: judge suite
   green; dry-run pin unchanged (the console line bytes are the
   field's source, not a second composer).
6. F3 comment builder: unit tests first (screen set and order,
   per-section block, fold, floor, footer, link sentence, list caps,
   Markdown escapes), then implement.
   Verify: red → green per test.
7. F5 run.py stage: `tests/unit/test_engine_run.py` first (pair
   cleared at start including the early-failure case, files written,
   env variants, silent success, failure line), then wire.
   Verify: suite green; sample exact-output pin unchanged.
8. F6 workflow env: contract test additions first (red on current
   file), then the workflow edit. Verify: contract suite green, all
   pinned mutations still fail, new ones fail on the old file.
9. F8 J1 wording. Verify: grep finds the convention path in J1.
10. Browser check carried: write `engine/report.spec.ts` (adapted
    copy; no `e2e/` file changes), fed by the L3 sample run's report.
    Verify: runs locally where the toolchain exists; skips stated
    otherwise.
11. Full local suite on Python 3.12; hand mutation checks (§5);
    index regen. Verify: green (known Windows-only render-contract
    artifacts excluded per the standing rule "Windows failures trust
    CI"); `regenerate_step_index.py` exits 0.
12. One PR from `dc16-report-comment`; Jira pickup comment (scope +
    decisions + this plan) before the PR, completion comment when
    checks are green. PR watched until merge; not merged by me.
