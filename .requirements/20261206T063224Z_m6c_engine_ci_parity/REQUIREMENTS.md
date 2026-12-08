# REQUIREMENTS — M6c: the engine's own CI and local/CI byte parity (DC-22)

Jira: DC-22 (parent DC-5, M6) · Master spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` §3 G
(R-G3), §3 I (R-I1, R-I3), §4 and §6 item 7 · Design doc: section "M6c",
and the sections "M6b", "M4a", "M4c".

Blockers checked 2026-12-06: DC-21 (linked), DC-17, DC-32, DC-13, DC-16,
DC-19, DC-11 — all Done and merged (`main` at `79f27e0`, CI green). The
ticket carried no link to DC-17 although its acceptance compares DC-17's
file; the dependency is satisfied, so nothing was left to record. Not
blockers: DC-10 (the private repo; real exports never enter this CI, R-I1),
DC-30, DC-31, DC-34.

Owner decisions taken 2026-12-06:

- **D-1 What parity promises:** the same `fidelity.json` bytes on a laptop
  and in CI for the same inputs, **provided the same fonts and the same
  browser build are in play**. The remedy for a page that falls back to a
  system font is to ship the font; that remedy is recommended but **not yet
  proven by a test** (the sample uses the system serif, §6). The limit is
  written into the docs, not solved (the alternative, one fixed container
  everywhere, was declined as too large).
- **D-2 Scope:** everything the ticket's twelve comments added, in one pull
  request, built in small commits. One request because the owner asked for
  one and the comments say these items belong to this ticket; the commits
  are separable (each stage is one commit) if review wants it split.
- **D-3 Spec text:** the master requirements are updated to match what was
  built: customers pin an engine **commit**; releases are still tagged, and
  CI checks the tag against the engine's version; R-G1 names the correlation
  upload first; **R-G3 and its acceptance line gain the D-1 qualifier**
  (same fonts, same browser build), so the master text and the design do
  not contradict each other.
- **D-4 Mac:** local runs on macOS are recorded as **untested**. No Mac CI
  job.

Decisions taken by the engineer, to be confirmed by the owner at review
(each recorded with its reason in the design section):

- **A-1 The run date.** Parity is proven with the date injected (tests) or
  ignored (the CI dry-run check). No engine switch is added to set the date:
  it would be product surface used only by tests.
- **A-2 The lint rules.** A narrow set aimed at real defects, not style:
  `E4, E7, E9, F, B` plus `RUF015, SIM102, UP012` (the three the earlier
  comments named), with `B905` ignored. Pinned to ruff 0.17.0.
- **A-3 The runner image.** `ubuntu-26.04`, the operating-system release CI
  measured on (2026-12-04 logs), instead of the floating `ubuntu-latest`.
  It pins the release, **not the image contents**: GitHub rebuilds the
  image weekly (version `20261129.15.1` that day) and `playwright install
  --with-deps` fetches whatever fonts the package archive holds. The golden
  test can therefore go red on `main` with no commit; its failure message
  prints the image version and the browser builds so the first triage step
  is one look (§6). The pin applies to the customer-facing reusable
  workflow too (trade-off in the design section).
- **A-4 The tag format.** `v` + the engine's version, e.g. `v0.1.0`.
- **A-5 Smaller choices, to confirm or override:** ruff's target is Python
  3.11 (the oldest interpreter in use); both browser jobs allow no retries;
  there is no update bot for the pins (a bot's pull requests are reviewable,
  so this is a preference for fewer moving parts, not a safety argument —
  the pins are listed in the guide instead); the unit job's time limit
  rises to 30 minutes in the stage that adds the browser install and is
  trimmed from the measured time on the pull request.

## 1. As Is

- **Parity.** `judge.run` writes `fidelity.json` with the platform's text
  mode: LF on Linux, **CRLF on Windows**. A Windows run and CI's run of the
  same sample differ in every line ending and nowhere else (checked
  2026-12-05: CI run 47313000143's file against a local run, same UTC day:
  identical after line endings are normalised). The report and the comment
  are already written with LF.
- Nothing proves parity. `scripts/compare_dry_run_outputs.py` compares two
  Linux runs (the dry run and a plain run) and ignores `as_of`.
- **CI** (`ci.yml`) has the unit job (Python 3.12, pip, one explicit suite
  list), the dry run and its check. It has no Node and no browser in the
  unit job, so the toolchain tests skip there: the pinned-output test, the
  two-real-runs test, the "local run writes no correlation record"
  assertion, the sample's token assertions and `test_run_script_runs_a_valid_project_to_success`.
  The engine's browser tests (`npm test`: renderer, collector, driver,
  measuring, tokens) and the report's three-browser check never run in CI.
  There is no lint step and no TypeScript type check. Actions in `ci.yml`
  are on floating `@v7` tags; the image is floating `ubuntu-latest`
  (`ubuntu-26.04` since October 2026).
- **Release version.** `engine/version.py` holds `ENGINE_VERSION`; nothing
  checks a release tag against it.
- **Lint.** Under ruff 0.17.0's expanded defaults the repository has 118
  findings; under the classic rule set, 2 (E402, F401). The earlier
  comments name RUF015, SIM102, UP012 as known.
- **TypeScript.** `engine/tsconfig.json` exists but nothing runs the checker
  (no `tsc` dependency, no script), and its hand-written `include` omits the
  report check's three files. A probe (TypeScript 7.0.2, `types: ["node"]`)
  finds 4 errors in `driver.spec.ts` and `measure.ts`.
- **Flaky tests, recorded not understood:** `render.spec.ts` "an outside
  favicon.ico … is recorded" (once in 27 runs) and "a worker's WebSocket is
  stopped at the sink" (once in a full run). `tokens.spec.ts` has one test
  using real time against a short limit.
- **Report tests.** Five cases are untested (§3 Q3); the predecessor's report
  suite (124 tests) was not compared with the engine's (75).
- **Docs.** Master R-I3 says the pin is a tag; R-G1 lists the checkouts
  before the first upload. The m6a requirements still call an accepted note
  a "proposed amendment". No guidance exists for local interpreters.

## 2. To Be

A laptop run and a CI run of the same project produce the same
`fidelity.json`, byte for byte, and CI runs every check the project has:
Python suites, the engine's browser tests, the report's three-browser check,
lint and types. A check that can only run where a toolchain exists can no
longer pass by being skipped in CI.

Out of scope: a fixed container for local runs (D-1); a macOS CI job (D-4);
byte parity of the report page's picture bytes (the page embeds screenshots;
it keeps the equal-apart-from-pictures rule, DC-32); tamper hardening
(DC-34); the real export (DC-10, R-I1).

## 3. Requirements

**Parity (R-G3)**

- **P1 — Line endings.** `fidelity.json` is written with LF on every
  operating system. So is every other file `run.py` leaves in the out-dir.
- **P2 — Location and checkout independence.** For one set of inputs and
  one date, the judge's `fidelity.json` is the same bytes whatever folder the
  project sits in, whichever folder the run starts from, and whether the
  inputs were checked out with LF or CRLF. The file records no absolute
  path and no backslash path.
- **P3 — A pinned expected file.** The repository holds the expected
  `fidelity.json` of the sample project for a fixed date. A real run of the
  sample (the workflow's command, date injected) must reproduce it exactly,
  on a developer's machine and in CI. This is the proof that two operating
  systems agree.
- **P4 — The run date.** Where bytes are compared against another day's run,
  `as_of` is ignored or injected, never both left to chance (A-1). The
  dry-run check's existing allowance stays exactly that narrow.
- **P5 — The limit is written down.** What parity needs and does not promise
  (D-1) is in the docs next to the interpreter guidance.

**CI (M6c)**

- **C1 — The toolchain tests run in CI.** The unit job installs Node 24, the
  engine's locked dependencies and Chromium, and sets
  `DC_REQUIRE_TOOLCHAIN=1`. With it set, a missing toolchain **fails** a
  test instead of skipping. The five tests in §1 therefore run in CI.
  Its job time limit is raised deliberately (measured, §7) because the job
  now installs a browser and runs real sample runs.
- **C1b — No silent skip can be added later.** A contract test scans every
  test file: a `skipif` must be on an allow-list (a condition on `os.name`)
  or use the shared toolchain guard; `pytest.skip` and `importorskip` calls
  outside the allow-list fail it. A new test that skips without the guard
  fails the build. The scan does not see `xfail`, a conditional skip inside
  a fixture, or a `-k` deselect in `ci.yml`; the CI contract pins the
  pytest command's arguments, which covers the last.
- **C1c — The pinned file's actual output can be fetched from CI.** When the
  pinned-file test fails, it writes the run's actual `fidelity.json` to the
  folder named by `DC_ACTUAL_OUTPUT_DIR` when that is set; the unit job sets
  it and uploads the folder, only on failure. A developer can then compare
  or re-record from CI's own bytes, which are the authority.
- **C2 — The engine's browser tests run in CI.** `npm test` in `engine/`
  (Chromium, five spec files) runs on Linux in its own job.
- **C3 — The report check runs in CI.** The report page's three-browser check
  (`playwright test --config=report.config.ts`: Chromium, Firefox, WebKit)
  runs in its own job on the pinned image. Both browser jobs run with no
  retries: a flaky test is fixed (Q1), never retried until green. Playwright
  has supported Ubuntu 26.04 since 1.61; if Firefox or WebKit nevertheless
  cannot be installed there, the work stops and the owner decides (no
  silent image exception).
- **C4 — A lint gate.** `ruff.toml` at the root states the rules (A-2), the
  target Python (3.11, the oldest interpreter in use) and what it does not
  scan (`reference/`, the archived predecessor copies); CI runs ruff pinned
  to 0.17.0 and the gate lands green: the findings under the set are fixed,
  not suppressed, except `B905` (ignored in the config with its reason).
- **C5 — A type check.** TypeScript is a locked dev dependency of `engine/`
  with a `typecheck` script; `tsconfig.json` loads Node's types and its
  `include` is a glob (`*.ts`), so a new engine script or spec is checked
  without anyone remembering to list it, the report check's files included;
  CI runs it; it is clean.
- **C6 — The release tag agrees with the version.** `ci.yml` also runs on a
  pushed tag matching `v*`; on a tag, a step fails unless the tag is `v` +
  `ENGINE_VERSION` (A-4). The check is **detective**: the tag exists before
  CI looks, so a wrong tag is reported red and must be deleted and redone by
  the person who pushed it; nothing publishes from CI, so nothing wrong
  ships.
- **C7 — Pinned and locked down.** Every action in `ci.yml` is pinned to a
  full commit SHA; every job runs on the pinned image (A-3), including the
  reusable workflow and the dry-run check; every job that runs steps has a
  time limit and read-only permissions. The job that *calls* the reusable
  workflow has no `timeout-minutes` (GitHub does not allow the key on a
  calling job); the called workflow's own 30-minute limit bounds it. The
  two images the check compares are the same.
- **C8 — The CI contract pins all of it.** The CI contract test pins each job,
  its toolchain steps, the suite list, the new steps and the pins, with a
  mutation for each rule. The dry-run and its check job stay.

**Quality carried from the comments**

- **Q1 — The flaky tests are understood.** Each of the two named failures has
  a root cause established by experiment, and a fix with a test that fails
  without it. The real-time token test's margin is measured under load and
  documented or widened.
- **Q2 — The five deliberate-break checks are done.** Each of the five
  renderer behaviours (WebTransport refusal; favicon reporting; the proxy
  closed with the context; the proxy closed when opening fails; the layout
  wait refusing an empty result) is broken on purpose and a named test is
  seen to fail. Results are recorded in the step notes.
- **Q3 — The report's missing tests.** Tests exist for: the "pictures do not
  line up" note; "staleness lines left out for length"; "and N more not
  shown" (the difference cap); a broken measure file; a screen-export folder
  name with line breaks in an attached comment line.
- **Q4 — The predecessor's report suite is compared.** Each predecessor test is
  classified: covered by an engine test, no longer applicable (reason), or
  ported. What still matters is ported.
- **Q5 — The UTC pin catches a local-clock regression anywhere.** The test
  for the judge's default date fails if the code reads a local clock, on a
  machine in any timezone.

**Paperwork**

- **D1 — Spec and design text.** Master R-I3, R-G1 and R-G3 with its
  acceptance line (D-3); the m6a note's wording; the design section "M6c";
  the step file and its index; the "known limits" of M6b updated where this
  ticket closes them; a short local-development guide (interpreters,
  Windows, the parity limit and how to re-record the pinned file, where each
  pin lives, Mac untested).

## 4. Acceptance criteria

- **AC-P1 (P1)** A test patches `io.open` and `builtins.open` so a text-write
  open with no `newline` argument asks for `\r\n` — exactly what Python's
  text mode does on Windows, and it covers `Path.write_text`, `open` and
  handles given to `json.dump` alike — and shows the written
  `fidelity.json` still has no `\r`; the same holds for the report and the
  comment. A companion test shows the replacement really writes `\r\n` for a
  plain write, so the check can fail on Linux. Watched red on this Windows
  machine before the fix. (CI is Linux only, so this simulation, not a
  Windows run, is what keeps the regression out of `main`.)
- **AC-P2 (P2)** A test runs the judge over one measured fixture from three
  places (different absolute folders, one with a space and a non-ASCII name;
  different starting folders; inputs rewritten with CRLF) and compares the
  three files byte for byte. A second assertion: the file contains none of
  the temp folders' names and no `\\`.
- **AC-P3 (P3)** The pinned file `tests/fixtures/sample-run/fidelity.json`
  exists, with the recorded measurements it was judged from;
  `.gitattributes` keeps it, the recorded measurements and the sample's
  inputs LF on Windows checkouts (`text=auto eol=lf` on `engine/samples/`
  and `tests/fixtures/`, with `*.woff2` and `*.png` marked `binary`, so the
  sample's font and the recorded pictures are never converted; checked with
  `git ls-files --eol`). A test runs the sample with the workflow's
  command and a fixed date and requires equality. It passes on this Windows
  machine (observed once, by hand: CI has no Windows job, so the laptop half
  is the developer's own run of this test) and on the CI runner (every
  pull request). Changing one value in the pinned file, or any sample input
  that changes a measurement, makes it fail with a readable difference (first
  differing character and lines) and the runner image version, the
  Playwright version and the browser build. A second, browser-free test
  judges the recorded measurements and requires the same bytes, so the
  pinned file and its inputs cannot drift apart unseen. The procedure to
  re-record is in the local-development guide: re-record on a laptop, push,
  and CI must agree; if it does not, CI's Linux output is the authority.
- **AC-P4 (P4)** The comparison script's tests keep every existing case; a new
  case shows that a difference in `age_days` (when a manifest exists) is
  still reported. The design doc states the rule.
- **AC-P5 (P5)** The guide lists what must match for parity (fonts, browser
  build, runner image, date) and the one known divergence.
- **AC-C1 (C1)** In CI the unit job log shows the five tests passed, not
  skipped. A test fails when `DC_REQUIRE_TOOLCHAIN=1` and Node or the
  installed dependencies are missing, and does not when the variable is
  unset. A contract mutation: removing the variable, the Node step, the
  install step or the browser step is reported.
- **AC-C2 (C2)** The `engine-browser-tests` job is green on the pull request
  and its contract rule is mutation-tested.
- **AC-C3 (C3)** The `report-browser-check` job is green on the pull request
  with three browsers installed and run; contract-pinned.
- **AC-C4 (C4)** `ruff check` with `ruff.toml` exits 0 under 0.17.0. A
  planted unused import, a bare mutable bug-class case (B006) and a changed
  pin each fail the CI contract or the run (hand-checked once, recorded).
- **AC-C5 (C5)** `npm run typecheck` exits 0; every `engine/*.ts` is in the
  checked set (`tsc --listFilesOnly` names them all, tested); a planted type
  error in `measure.ts` and in the report spec each fail it (hand-checked
  once).
- **AC-C6 (C6)** A unit suite for `scripts/check_release_tag.py` covers: equal,
  different version, missing `v`, extra suffix, empty, a tag naming a branch.
  `ci.yml` triggers on `push` of `v*` tags as well as branches; the step is
  conditioned on a tag and runs nowhere else; the contract pins the trigger,
  the condition and the command, and a mutation drops each.
- **AC-C1b (C1b)** The skip-scan test passes on the repository; planting a
  `skipif` on `shutil.which("node")` without the guard, and a bare
  `pytest.skip(...)`, each make it fail.
- **AC-C7 (C7)** The contract fails for: a floating action tag, a missing SHA
  comment, `ubuntu-latest` anywhere, a missing `timeout-minutes` on a job
  with steps, widened permissions, `retries` in either browser config. The
  reusable workflow and the check job run on the same image as the dry run.
- **AC-C8 (C8)** `test_e2e_design_compare_ci_contract.py` and
  `test_design_compare_workflow_contract.py` pass and each new rule has a
  mutation that fails it.
- **AC-Q1 (Q1)** For each flaky test the step notes record: the hypotheses,
  the experiment that settled each, the cause and the fix; a test or a
  repeat run (≥ 100 rounds, recorded) shows the fix holds **on the pinned
  Linux runner**, not only on this Windows laptop: a temporary job on this
  branch loops the test there and is removed before the pull request is
  final. The platform of every run is recorded. The token test's slowest
  measured time under load and its limit are recorded.
- **AC-Q2 (Q2)** A table in the step notes: five rows, the break, the test that
  failed, the restore verified.
- **AC-Q3 (Q3)** Five new tests, each seen failing against a hand-broken
  `engine/report.py` before passing.
- **AC-Q4 (Q4)** The step notes hold the classification of all 124
  predecessor tests (counts per class); the tests ported are named.
- **AC-Q5 (Q5)** The test fails if the judge's default date is read from
  `date.today()` or any local-clock call, with the process's timezone set
  both east and west of UTC; passes for the UTC clock.
- **AC-D1 (D1)** `python scripts/regenerate_step_index.py` exits 0; the
  documents say what §3 D1 lists; the master requirements' R-I3 and R-G1
  differ from the text before only as D-3 says.

## 5. Testing plan

| Layer | What | Where |
| --- | --- | --- |
| L1 | Line endings under a simulated Windows text mode (judge, report, comment); the release-tag script; the date pin; the five report cases | `tests/unit/test_engine_judge.py`, `test_engine_report.py`, `test_check_release_tag.py` (new) |
| L2 | Judge output independent of location/checkout/start folder; no absolute path in the file; CI wiring (every job, pin, toolchain step, the new steps, each with a mutation); the workflow's image pin | `tests/integration/test_engine_parity_contract.py` (new), `test_e2e_design_compare_ci_contract.py`, `test_design_compare_workflow_contract.py` |
| L2 | The toolchain guard: required toolchain missing fails, not skips | both modules that gate on it |
| L3 | The sample run reproduces the pinned `fidelity.json` (date injected); the engine's browser tests; the report check in three browsers | the parity contract suite; `engine/*.spec.ts`; `engine/report.spec.ts` |
| L4 | The pull request's own checks: every new job green, the dry run and its check still green | GitHub |
| Hand | Five renderer deliberate-break checks; the lint and type-check plants; repeat runs of the flaky tests | recorded in the step notes |

Layer rule used: each claim at the lowest layer that can prove it. The
parity claim cannot be proven below L3 for the measured numbers (they come
from a real browser), but the file's line endings, location independence and
absence of paths are L1/L2 and are proven there, so the L3 test only has to
prove that the numbers agree.

## 6. Known limits (recorded, not solved here)

- **Fonts and browser build.** Parity needs the same fonts (D-1), the same
  browser build (Playwright is locked to 1.64.0 and the project locks it)
  and the same runner image contents (A-3). A project whose pages use system
  fonts can differ per operating system. Today's sample agrees across
  Windows and Ubuntu most likely because Ubuntu's Liberation Serif (from the
  `fonts-liberation` package the browser install pulls in) is metric-
  compatible with Windows' Times New Roman, the system serif; that is an
  inference, not a tested fact. **Shipped fonts are untested:** the sample
  declares no web font on its page, and Chromium's Linux text settings
  (hinting, sub-pixel positioning) differ from Windows' even for one font
  file. A sample screen that uses a bundled font would close this; it is
  not in this ticket.
- **Floating-point.** The colour distance (CIEDE2000, `judge.py`) uses the
  platform's `sin`, `cos`, `exp` and `atan2`; results are rounded to two
  decimals, which hides last-bit differences, but a value near a rounding
  tie could flip between C libraries. Not observed; not provable here.
- **Browser-reported error text.** A screen the browser failed to measure is
  recorded with the browser's own message (`reason`). That text can carry
  timings and addresses the engine does not control. The golden file holds a
  clean run only.
- **macOS** (D-4): local runs are untested; the stop-the-app wait is proven
  only with simulated responses.
- **A pinned image ages out.** GitHub retires images; the pin must move
  deliberately, and the golden file turns a shift in measurements into a red
  test instead of silent drift. For customers the cost is real: a job pinned
  to a retired label waits for a runner that never comes, and the job's
  time limit does not start until a runner takes it. A customer who pins an
  old engine commit must bump it before the image's retirement date; the
  retirement date is a standing item for the publish runbook (DC-27).
- **Pins move by hand.** About ten action SHAs, the image label, ruff, the
  TypeScript version and Playwright are pinned; there is no automatic
  update bot (a deliberate choice: one more source of unreviewed change).
  Where each lives is listed in the local-development guide.
- **Branch protection is outside the repository.** The checks this ticket
  adds protect `main` only if they are marked required in the repository
  settings. The names to require are listed in the pull request, for the
  owner.
- **Refresh manifests.** If the sample ever gets one, `age_days` and the age
  sentence differ across UTC midnight; the dry-run check and the golden test
  must then handle both (the golden test injects the date, so it is
  unaffected; the check is not).

## 7. Implementation plan

Each stage: failing test first, then the change; the smallest relevant
tests after each; one commit per stage.

1. Design section "M6c", this file, the step file; `system-design-reviewer`
   until no new findings.
2. P1: unit tests for line endings, then the writers in `engine/judge.py`.
3. P2: the location/checkout independence suite (expected green once P1
   holds; if it is not, the failure is the finding).
4. C6: release-tag script and tests; register the suite.
5. Lint: `ruff.toml`, fix the findings, one commit.
6. Types: dev dependencies and lockfile, `tsconfig.json`, four fixes.
7. C1, C1b: the toolchain guard and skip-scan tests, then the CI toolchain
   steps.
8. P3: the pinned sample file, `.gitattributes`, the L3 test.
9. Q1, Q2 **before the browser jobs gate anything**: the flaky-test
   experiments and the five deliberate-break checks, so a job that can fail
   at random is not added to the merge path.
10. C2, C3, C7, C8: contract tests first, then `ci.yml` and the reusable
    workflow (image pin, tag trigger).
11. Q5, then Q3 and Q4 (report tests, predecessor comparison).
12. D1: spec text, guide, notes, step index; full CI list locally; the
    pull request; watch checks and reviewers. The unit job's time limit is
    set from its measured time on the pull request.

## 8. Verified third-party behaviour (2026-12-06)

- **Runner image.** GitHub's changelog (2026-09-17, "Ubuntu 26 generally
  available and latest migration") moves `ubuntu-latest` from 24.04 to 26.04
  between 2026-10-19 and 2026-11-19 and advises pinning for stability. CI's
  own logs (job 144973802111, 2026-12-04) show `Image: ubuntu-26.04`,
  version `20261129.15.1`.
- **TypeScript 7.0.2** is npm's `latest` (2026-12-05). Since 6.0/7.0 the
  `types` option defaults to `[]`, so Node's globals need
  `"types": ["node"]` (release notes; reproduced on a scratch copy: 53
  errors without it, 4 with it).
- **ruff 0.17.0** (2026-10-09) updated the default rule set (changelog item
  "Update the default rule set (#28786)"); the repository's 118 findings
  are measured with `--isolated`. The new config therefore states `select`
  explicitly and does not inherit defaults.
- Kindly Web Search is not available in this session's main thread; the
  facts above were read with the general web search and reproduced locally
  where a command could show them.

## 9. Outcome at hand-off (2026-12-06)

- **Measured job times** (pinned runner, CI run 47624741345): unit and
  contract 1 min 32 s; engine browser tests 1 min 14 s; report browser check
  1 min 51 s; lint and types 11 s. Time limits: 15, 10, 10 and 5 minutes
  (assumption A-5 held: limits trimmed from measured time, no retries, no
  update bot).
- **Flaky tests (Q1):** the favicon flake's cause is **established**:
  Chromium re-requests the framed icon; the test now compares the set of
  URLs. The worker-WebSocket flake's cause is **not established** (no
  reproduction, locally or on the runner); the longer wait is a mitigation.
  Evidence: 600 runs of the two timing-sensitive tests on the pinned runner,
  idle and CPU-saturated: 0 failures. The token real-time test's margin is
  reasoned, not measured. AC-Q1 is therefore met for one of the two flakes.
- **Report tests (Q3, Q4):** five Q3 tests added; Q4 classified at class
  level and 32 tests ported (step notes hold the table). The report suite
  went from 75 to 129 tests.
- **Spec text (D1):** master R-G1, R-G3 (with its acceptance line) and R-I3
  (both places) updated as D-3 says; the m6a note now reads "accepted".
- **Added beyond the plan:** nothing in scope. The "Docs" item gained
  `docs/local-development.md`, which §3 D1 asked for.
