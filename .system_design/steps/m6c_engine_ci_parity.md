---
id: m6c_engine_ci_parity
depends_on:
  - m4c_fidelity_contract
  - m5_token_conformance
  - m6a_config_schema
  - m6b_reusable_workflow
  - m6b_workflow_uploads
---

# M6c: the engine's own CI and local/CI byte parity (DC-22)

Goal: R-G3 holds and is proven — a laptop run and a CI run of the same
project write the same `fidelity.json` — and every check the engine owns
runs in CI: the toolchain tests, the browser tests, the report's
three-browser check, lint and types. Design: `docs/SYSTEM_DESIGN-design-compare.md`,
section "M6c".

Atomic stages (each verifiable on its own; tests first):

1. Design section, task REQUIREMENTS, this file. Verify:
   `system-design-reviewer` has no open finding.
2. P1 line endings: unit tests under a simulated Windows text mode, then
   `engine/judge.py`. Verify: watched red here; suite green.
3. P2 location/checkout independence suite. Verify: green, and red when the
   file is made to carry a path.
4. C6 release-tag check: `tests/unit/test_check_release_tag.py`, then
   `scripts/check_release_tag.py`. Verify: watched red; green.
5. C4 lint: `ruff.toml`; findings fixed. Verify: `ruff check` exits 0 under
   0.17.0; a planted finding fails.
6. C5 types: locked dev dependencies, `tsconfig.json`, four fixes. Verify:
   `npm run typecheck` exits 0; a planted error fails.
7. C1, C1b toolchain guard and skip-scan tests, then the unit job's
   toolchain steps. Verify: the five tests run, not skip, in CI; a planted
   unguarded skip fails the scan.
8. P3 pinned sample file, `.gitattributes`, the L3 test. Verify: green on
   this machine and on the runner; one changed value is a readable failure
   that names the image and browser versions.
9. Q1, Q2 flaky-test experiments and the five deliberate-break checks —
   **before** the browser jobs join the merge path. Verify: causes
   recorded; repeat runs recorded.
10. C2, C3, C7, C8: contract tests first, then `ci.yml` (browser jobs, tag
    trigger, SHA pins, image pin) and the reusable workflow's image pin.
    Verify: every mutation reported; new jobs green on the pull request.
11. Q5, Q3, Q4: the date pin; five report tests; the predecessor
    comparison. Verify: each new test watched red against a hand-broken
    report builder.
12. D1 paperwork: master R-I3/R-G1/R-G3, the m6a note, the guide, notes,
    index. Verify: `python scripts/regenerate_step_index.py` exits 0; full
    CI list green locally and on the pull request.

Traceability: Jira DC-22 (parent DC-5); blockers DC-21 (linked), DC-17
(unlinked, Done); blocks DC-33; scope comments 12661, 12673, 12708, 12725,
12732, 12739, 12772, 12786, 12793, 12821, 12833, 12839; REQUIREMENTS
`.requirements/20261206T063224Z_m6c_engine_ci_parity/REQUIREMENTS.md`.

Scope boundaries: no container for local runs, no macOS job, no change to
what the report, comment or data file say, no tamper hardening (DC-34), no
real export (DC-10).

## Implementation notes (DC-22, written at hand-off)

**What was built.** One CI file now guards the engine itself: six jobs on
`ubuntu-26.04` (unit and contract tests, lint and types, engine browser
tests, report browser check, dry run, dry-run check), every action pinned to
a commit SHA with a version comment, every job with a time limit, and a
release-tag check. A pinned real run of the sample (`tests/fixtures/sample-run/`)
must come out byte-identical on the laptop and on the runner (R-G3).

**Measured on the pinned runner** (CI run 47624741345, the branch's second
green run): unit and contract 1 min 32 s, engine browser tests 1 min 14 s,
report browser check 1 min 51 s, lint and types 11 s. Limits are 15, 10, 10
and 5 minutes: roughly six to ten times the measured time, so a hung job is
stopped without a slow day failing a good one (A-5). The two dry-run jobs
are skipped on a push and run on the pull request.

**Flaky-test experiments (Q1).** Each hypothesis was settled with evidence:

| Hypothesis | Result |
|---|---|
| The favicon test loses the record on a slow machine | Falsified: 100 idle rounds, slowest 381 ms. |
| Our code reports the favicon twice | Falsified: the browser's own events carry a distinct request id for the second request. |
| An extra "connect" record from the sink | Falsified: never seen. |
| Chromium re-requests the framed favicon 4 ms to 0.4 s later (89 of 100 rounds) | **Confirmed.** The old exact-list assertion passed only when it looked before the repeat landed. Fix: compare the set of URLs; a new test pins "asked twice is recorded each time". |
| The worker-WebSocket test is too impatient under load | **Cause not established.** It did not reproduce locally (100 rounds, slowest 348 ms) and not on the pinned runner either (below). The 30 s patient wait (`RECORD_POLL`) is a **mitigation** for a suspected cause, not a proven fix: there is no failing baseline to show it helped. **Evidence on the pinned runner** (temporary probe workflow, run 47624741370, since deleted): 100 rounds idle and 100 rounds with the CPU saturated (twice as many busy processes as cores), three tests each: 600 runs, 0 failures with the patient wait in place. If the test ever flakes in CI, this row is where to start. |

The token real-time test (a 10 ms budget against a 30 ms busy wait) was
**reasoned, not measured**: the busy wait runs 30 ms against a 10 ms budget, so
load can only make it throw sooner. Documented, not widened.

**Deliberate-break checks (Q2).** One line of `engine/render.ts` broken at a
time, the named browser test run, the file restored (restore verified
byte-for-byte). Every break turned its test red:

| # | Break | Test run (selected by name) |
|---|---|---|
| 1 | WebTransport removed from the refused list | "a WebTransport attempt" |
| 2 | Outside favicon no longer reported | "outside favicon.ico" |
| 3 | Sink's listener not closed with the context | "sink's listener closes" |
| 4a | Listener not closed when opening fails (no context) | "sink's listener closes" |
| 4b | Context not closed when opening fails | "sink's listener closes" |
| 5 | Layout wait no longer refuses an empty result | "a layout that empties" |

The unbroken file is green (full `npm test` on the runner).

**Lint and type plants (AC-C4, AC-C5), hand-checked once.** ruff 0.17.0 with
the repo's `ruff.toml` on a file with an unused import, an unused loop
variable and an indexed list comprehension: three findings, non-zero exit.
`npm run typecheck` with a file holding `const n: number = "not a number"`:
`error TS2322`, exit 1; plant removed, exit 0.

**Dry-run check (AC-P4).** A new case, `age-days-changed`, makes the two
sides differ only in a staleness record's `age_days`; widening the script to
forgive it turns the case red (hand-checked).

**Parity guards that cannot fail yet (review finding).** The CRLF and
path-leak assertions (AC-P2) hold trivially with today's sample: every judged
input is JSON and the verdict has no path field. They are labelled structural
guards in their docstrings; the location test and the pinned-file tests are
the real proof. They bite when the sample gains a line-read text input.

**Report tests (Q3, Q4, Q5).**

- Q5: the judge's default date is tested from a clock injected at two
  instants, one east and one west of UTC (+9 h and -8 h). The old test missed
  a fixed-zone regression; the new one catches all three regressions tried.
- Q3: five tests the earlier review found missing (the "pictures do not line
  up" note, staleness lines left out for length, differences past the cap, a
  measure file that is not JSON, a canvas name with line breaks and markup).
  Each watched red against a hand-broken `report.py`.
- Q4: the predecessor's report suite (124 tests in
  `tests/unit/test_e2e_design_compare_report.py`) against the engine's; the
  engine's report suite grew from 75 to 129 tests. **Method and limit:** a
  first-pass script looked for each predecessor test's asserted wording in the
  engine's code and tests (28 asserted in engine tests, 17 present in code but
  unasserted, 79 wording not present); then every class was read and its
  claims compared with the engine's tests by hand. The result is a
  class-level judgement, not a 124-line audit; the ported tests are named below.

| Predecessor class | Tests | Disposition |
|---|---|---|
| TestNoInput | 3 | No longer applicable as written (the old command-line script is replaced by `run.py`); the no-input case is `TestStalenessAndStatus.test_no_contract_file_is_no_input` and `test_engine_run.py`. |
| TestCommandLine | 5 | Covered: all five asserted in engine tests. |
| TestContent | 18 | Covered by `TestCleanWording`, the plain layer's `TestFold` and `TestBrowsersAndVerdicts`; **ported** the heading and "Seen in" naming, the within-the-limit sentences and the not-compared wording. |
| TestPictures | 22 | Covered by `report.spec.ts` (modes, slider, every picture once, the script's hash). **Ported** shared scale, outline placement in percent, one outline per region with all its numbers and the tooltip, per-browser numbering, no outline for an unlisted difference, outlines only where the region exists, and the reading line. The engine's picture vetting is stricter than the predecessor's (`TestVetting`, `TestBadInput`). |
| TestSafety | 9 | Covered: CSP, script hash, no inline handler (`TestTrust`, `report.spec.ts`). **Ported** the allow-list and no-URL tests on a page with every section. A first version was vacuous (its hostile title was refused, so the page had no pictures); a break check found it, and the test now asserts that the page really holds each tag. |
| TestFaultsAndLimits | 17 | Covered by `TestVetting`, `TestBudget`, `TestBadInput`, `TestManyScreens`, and the five Q3 tests. |
| TestBlocks | 14 | Covered by the plain layer's `TestBlocks`, `TestAnchor` and `TestMeasuredFacts` (parsing and wording) and `TestOutlinesAndVetting` (dashed outlines); **ported** the "only as good as the part measured" lead. |
| TestCounts | 8 | Covered by the plain layer's `TestCounts`; **ported** the counting wording across browsers. |
| TestTexts | 11 | Plain layer's `TestTexts`; **ported** the page-level listing, the hidden and not-collected sentences, the first-browser rule and the malformed-record fault. |
| TestNavigation | 13 | Plain layer's `TestNavigation`; **ported** the page-level sentences, hostile labels, counts and the malformed-record fault. |
| TestOtherBrowsersCompared | 4 | **Ported** (seven tests: the four, plus three the engine's wording needed). |

**Ported tests, by class:** `TestOtherBrowsersCompared` (7),
`TestPageSafetyAndSections` (14), `TestPicturesAndOutlines` (11). Every group
was watched red against a hand-broken `engine/report.py`: the other-browsers
logic (3 breaks), the allow-lists and display gates (4), the reading line and
lead (2), outline geometry, numbering, tooltip, scale and per-browser numbers
(5), and the "Seen in" wording (1).

**Seen and left alone (for the owner).**

1. `report.py` swallows the reason a measurement file could not be read
   (`except ReportFault: measures[project] = {}`): the page says only "no
   measurement for this screen". Pinned by a Q3 test; a better message is a
   separate small change.
2. The page names only Chromium by a display name; other browsers appear as
   their config names (`firefox`, `webkit`). Pinned in the ported tests so a
   change is deliberate.
3. The predecessor's "worst verdict wins" rule is gone by design: the
   screen's word comes from the recorded fold (M4c), and a browser that could
   not be compared is named beside it.

**Hand checks.** The golden file: changing one value fails with a readable
message that names the image and browser versions. Not stageable locally: the
report spec's "browser missing" failure (all three browsers are installed
here); the `DC_REQUIRE_TOOLCHAIN` tests and the CI job cover it.

**Known limits (D-1, D-4).** Parity holds with the same fonts and browser
build. The shipped-fonts remedy is untested. A near-tie in the platform math
library could differ (none seen). CI is Linux only; macOS local runs are
recorded as untested. GitHub refreshes the contents of the pinned image
weekly; the release is pinned.
