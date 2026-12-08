# Dev test results — the stage 1 rehearsal (DC-33)

**This is a rehearsal, not the gate** (owner decision D-2, 2026-12-06): the
plan's gate needs the final run on the exact published commit, after the
publication clean-up (checklist items 1 to 3). DC-33 stays open. The final run
rewrites this file; the rehearsal copy is not in the published tree (design
record, "Going public" item 1).

All stage 1 rows: **2026-12-08**, suite `tests/campaign/`. Linux rows: CI run
[48084133827](https://github.com/orrial/design_compare/actions/runs/48084133827)
(84 passed, 1 skipped, 4m40s — the skip is the Windows-only half of case 1.6),
engine commit `af384de`. Windows rows: re-run after the merge of DC-30 (merge
commit `265c8c5`, 2026-12-08), 84 passed, 1 skipped, 19m23s; engine's run-time
map contract (DC-30) verified on the real project's tracked map — passes clean;
case 1.5's route-404 row updated to expect DC-30's earlier map-validation failure
(a bogus route is caught before the app starts, not after). The original pre-merge
run on this machine was 33m48s. macOS is recorded unsupported (DC-22 D-4). Stages
2 to 4 are **prepared, not run** (owner decision D-1): the run sheets are in
[dev-test-stages-2-4.md](dev-test-stages-2-4.md) and need GitHub settings, an
app registration and a receiver only the owner can make.

## Stage 1 — the whole engine, on a developer machine and in CI

| Case | Platform | Status | Evidence |
| --- | --- | --- | --- |
| 1.1 | Windows | pass | matched project: exit 0, 0 findings, 0 errors, no missing browser, every marked screen compared, both coverages 14.3 (`test_stage1_matching`) |
| 1.1 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.2 | Windows | Partial (DC-35) | the 12 seeded screens' findings equal the table written in advance (requirements §4), compared as region, kind, axis, design → page, delta; 7 px and 8 px shifts give no finding, 9 px gives one (`test_stage1_seeds`). Partial: no click-destination seed (D-4, DC-35); text in paragraphs or spans is not compared at all (DC-37) |
| 1.2 | Linux | Partial (DC-35) | same assertions green in CI run 48084133827; same two limits (DC-35, DC-37) |
| 1.3 | Windows | pass | refreshed export: the changed page is named, the others are not; the preconditions assert the digest changed (`test_stage1_refresh`) |
| 1.3 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.4 | Windows | pass | every corruption row fails with ingest's own message substring, one line, no `fidelity.json`, no `judge:` line, planted stale outputs gone (`test_stage1_broken_inputs`; a new mutator without a row fails the suite) |
| 1.4 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.5 | Windows | pass | wrong login, expired login, 404 route, selector that never appears, failing font, hanging app: each ends non-zero or reports differences, never a silent green; each has a green positive control (`test_stage1_injected_failures`) |
| 1.5 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.6 | Windows | pass (gap DC-38) | bare listener: run fails cleanly (39 s). Leftover answering server: 5 runs, each holds the invariant (no engine traceback, no wrong findings); the survey's green outcomes — the engine measuring the wrong server — are the finding, ticketed DC-38 (`test_stage1_port_taken`) |
| 1.6 | Linux | pass (gap DC-38) | leftover server: fails non-zero, "did not stay up", bind error named. The first CI run failed the *test*: the engine's one-line failure quotes the app's own bind traceback after `App output:`, and the clean-failure check called any traceback an engine crash. Fixed in `af384de` (the helper now exempts the quoted span); the engine was not changed — quoting the app's dying words is its designed diagnostic |
| 1.7 | Windows | pass | a browser whose measuring child exits 0 without writing its file: the run fails and names the browser (`test_stage1_browser_without_measurement`) |
| 1.7 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.8 | Windows | pass | plain-HTTP image refused, run names the URL; HTTPS stylesheet and image caught by the sink, named by host (`test_stage1_outside_requests`). The script-needing rows (WSS, worker, popup, WebTransport, two known limits) stay with `engine/render.spec.ts` and are not re-proven here |
| 1.8 | Linux | pass | same assertions green in CI run 48084133827 |
| 1.9 | Windows | pass | 20 runs, date injected: 20 byte-equal `fidelity.json` (repeatability fixture 16m42s on this machine) |
| 1.9 | Linux | pass | same, 102 s on the runner |
| 1.10 | Windows | pass | the run's bytes equal the pinned `tests/fixtures/campaign-run/fidelity.json` — first recorded on this machine, then confirmed against CI |
| 1.10 | Linux | pass | CI's Linux bytes equal the same pin (the authority), verified on both campaign runs; macOS recorded unsupported (DC-22 D-4) |
| 1.11 | Windows | pass (counts only) | the Orrial console project: exit 0, 11 screens compared, **14 findings, 0 errors** (2026-12-08, uml_tool `ef58e94`, engine `af384de`); outputs written outside the repository; `git status` of both repositories checked clean; counts only here per R-I1. The spot-check of the findings against the screens is the owner's. The export predates the checkout by one console change (uml_tool `ef58e94`, a pricing-page change); the counts match the expectation recorded on DC-33 (comment 12884) |
| 1.11 | Linux | not run | developer-machine-only case per the plan |

## Stage 2 — on GitHub, inside the engine repository

All cases **prepared**; each has a run sheet (Steps / Command / Expect /
Restore) in [dev-test-stages-2-4.md](dev-test-stages-2-4.md). Nothing has run;
the setup touches real repository settings and is the owner's call.

| Case | Platform | Status | Evidence |
| --- | --- | --- | --- |
| 2.1 | Windows | prepared | run sheet 2.1; needs the caller file on the default branch |
| 2.1 | Linux | prepared | run sheet 2.1 |
| 2.2 | Windows | prepared | run sheet 2.2 |
| 2.2 | Linux | prepared | run sheet 2.2 |
| 2.3 | Windows | prepared | run sheet 2.3 |
| 2.3 | Linux | prepared | run sheet 2.3 |
| 2.4 | Windows | prepared | run sheet 2.4; see also the failed-run upload check from DC-32 (comment 12834) |
| 2.4 | Linux | prepared | run sheet 2.4 |
| 2.5 | Windows | prepared | run sheet 2.5 (feeds DC-26) |
| 2.5 | Linux | prepared | run sheet 2.5 |
| 2.6 | Windows | prepared | run sheet 2.6 |
| 2.6 | Linux | prepared | run sheet 2.6 |
| 2.7 | Windows | prepared | run sheet 2.7 (hostile pull request; dummy secret and read-write token restored after) |
| 2.7 | Linux | prepared | run sheet 2.7 |
| 2.8 | Windows | prepared | run sheet 2.8; the 31-screen project itself is proven by `test_stage1_scale` (3m16s on this machine, 29 s on the runner — well inside the 30-minute limit) |
| 2.8 | Linux | prepared | run sheet 2.8 |

## Stage 3 — the full loop on a development app

All cases **prepared**; they need the development app registration, the
development receiver (Cloud Run) and test repositories, which only the owner
can make (DC-33 comment 12882). Run sheets as above.

| Case | Platform | Status | Evidence |
| --- | --- | --- | --- |
| 3.1 | Windows | prepared | run sheet 3.1 (first live proof of the app) |
| 3.1 | Linux | prepared | run sheet 3.1 |
| 3.2 | Windows | prepared | run sheet 3.2 |
| 3.2 | Linux | prepared | run sheet 3.2 |
| 3.3 | Windows | prepared | run sheet 3.3 |
| 3.3 | Linux | prepared | run sheet 3.3 |
| 3.4 | Windows | prepared | run sheet 3.4; first read of a really uploaded `comment.md` (comment 12834); the `@name` render checks from DC-16 (comment 12822) ride on this case |
| 3.4 | Linux | prepared | run sheet 3.4 |
| 3.5 | Windows | prepared | run sheet 3.5; uploads after a failed run recorded per comment 12834 |
| 3.5 | Linux | prepared | run sheet 3.5 |
| 3.6 | Windows | prepared | run sheet 3.6 |
| 3.6 | Linux | prepared | run sheet 3.6 |
| 3.7 | Windows | prepared | run sheet 3.7 |
| 3.7 | Linux | prepared | run sheet 3.7 |
| 3.8 | Windows | prepared | run sheet 3.8 |
| 3.8 | Linux | prepared | run sheet 3.8 |
| 3.9 | Windows | prepared | run sheet 3.9 |
| 3.9 | Linux | prepared | run sheet 3.9 |
| 3.10 | Windows | prepared | run sheet 3.10; recorded limits per comment 12834 |
| 3.10 | Linux | prepared | run sheet 3.10 |
| 3.11 | Windows | prepared | run sheet 3.11 |
| 3.11 | Linux | prepared | run sheet 3.11 |
| 3.12 | Windows | prepared | run sheet 3.12 |
| 3.12 | Linux | prepared | run sheet 3.12 |
| 3.13 | Windows | prepared | run sheet 3.13 (hardening is DC-34) |
| 3.13 | Linux | prepared | run sheet 3.13 |
| 3.14 | Windows | prepared | run sheet 3.14 |
| 3.14 | Linux | prepared | run sheet 3.14 |
| 3.15 | Windows | prepared | run sheet 3.15 |
| 3.15 | Linux | prepared | run sheet 3.15 |
| 3.16 | Windows | prepared | run sheet 3.16 |
| 3.16 | Linux | prepared | run sheet 3.16 |
| 3.17 | Windows | prepared | run sheet 3.17 (R-H8 review of every write the app made) |
| 3.17 | Linux | prepared | run sheet 3.17 |

## Stage 4 — from another repository, while the engine is unpublished

All cases **prepared**; 4.3 needs stage 3's app. Run sheets as above.

| Case | Platform | Status | Evidence |
| --- | --- | --- | --- |
| 4.1 | Windows | prepared | run sheet 4.1 |
| 4.1 | Linux | prepared | run sheet 4.1 |
| 4.2 | Windows | prepared | run sheet 4.2 (expected to fail: that is the assumption being confirmed) |
| 4.2 | Linux | prepared | run sheet 4.2 |
| 4.3 | Windows | prepared | run sheet 4.3 |
| 4.3 | Linux | prepared | run sheet 4.3 |

## What the rehearsal found

1. **Text in paragraphs or spans is never compared** (DC-37, Medium): the
   engine reads only headings, buttons and labels. Found by the first seeded
   run; the campaign's seeds moved their strings into headings to stay
   checkable. The product either reads body text or documents the limit.
2. **No early port-in-use check** (DC-38, Medium): `await_app` accepts any
   listener as the app. On Linux a leftover server costs a full measurement
   before the late check fires; on Windows the run can pass green while the
   engine measured the wrong server.
3. **The judge's output is byte-stable across platforms** for a run *with*
   differences: one pinned `fidelity.json` (Windows-recorded) equals CI's
   Linux bytes — the platform-parity claim now covers seeded runs, where
   DC-22's pin covers only the clean sample.
4. **Runner speed**: the whole suite takes 4m40s on `ubuntu-26.04` versus
   33m48s on this machine; the 31-screen run is 29 s versus 3m16s. The
   requirements' 7–12 s-per-screen estimates were laptop-based; the case 2.8
   ceiling (20 minutes) is comfortable on both.
5. **The engine quotes a failing app's own output** (traceback and all) in its
   one-line failure message. That is designed diagnostic behaviour
   (`engine/run.py`, `_exit_error`), confirmed useful: the bind error is
   visible without opening any artifact. The campaign's clean-failure check
   was taught the difference (`af384de`); the engine was not touched.
6. **Not defects, recorded limits**: the click check's page-only menu entries
   (DC-35) sit inside case 1.11's 14 findings; shipped-fonts parity is not
   exercised (DC-22 D-1, the synthetic fonts are placeholders); two
   plain-HTTP outside requests still pass unnoticed (plan amendment, 1.8).
