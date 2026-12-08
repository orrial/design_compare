# REQUIREMENTS — DC-33: the dev test campaign, stage 1 built and run; stages 2–4 prepared

Jira: DC-33 (parent DC-7, M8) · Plan: `docs/dev-test-plan.md` (PR #12) ·
Design doc: section "DC-33" (written with this task) and "Going public".
Revision 3 (2026-12-06): folds in the first design review (five blockers) and the
second (one blocker, nine concerns); see §8.

Blockers checked 2026-12-06 (live): DC-32, DC-24, DC-22, DC-10 — all Done
(DC-10's last pull request, uml_tool #349, merged 14:50 UTC). DC-31 is the
reverse link (DC-33 blocks it). Nothing was left to record.

## 0. Owner decisions taken 2026-12-06 (this conversation)

- **D-1 Scope.** Stage 1 is **built and run**. Stages 2, 3 and 4 are
  **prepared only**: run sheets, no GitHub setting, secret, app or Cloud Run
  service is touched. *Why (owner's choice of three):* stages 2–4 change real
  repository settings, open a hostile pull request and need an app and a
  receiver that only the owner can register.
- **D-2 Status of the results.** A **rehearsal**, not the gate. The plan
  needs the final run on the exact published commit, after the publication
  clean-up (checklist items 1–3), which has not happened. This pull request
  **does not close DC-33**.
- **D-3 Toolchain.** Node 24.22.1 was installed on the owner's machine
  (winget, user scope), with the owner's approval.
- **D-4 No click-destination seed.** The synthetic design has no runtime to
  click through (the same gap DC-35 names for real designs). One deviation
  from plan case 1.2, accepted by the owner; covered by `collector.spec.ts`
  and `driver.spec.ts`.
- **D-5 One run, one screen per seed.** Independence by construction. Measured
  2026-12-06: about 7 to 12 seconds per screen, 12 screens in 90 to 150 seconds,
  instead of 12 runs of a minute or more.
- **D-6 Own workflow, not per pull request.** A manual workflow, about 35
  minutes; per-PR CI keeps its 15-minute cap and gains only the fast tests.

## 1. As Is

- The plan lists stage 1 cases 1.1–1.11. None is automated end to end.
  Today's tests are unit tests with fakes and single-file contract tests;
  `tests/unit/test_engine_run.py` runs the real `run.py` only on the sample
  and on a failing app; `test_engine_parity_contract.py` pins one sample run.
- The committed sample (`engine/samples`) is measurable since M3b (it boots
  under `#dc-root`), but it is the generator's probe build: its design prints
  its template holes (`{{ content.heading }}`), its app differs on purpose, and
  a run finds 8 differences. The plan's case 1.1 needs "an app that matches
  its design"; **no such project exists**. (The plan's "DC-13 carries the
  bootable sample" was met for booting, not for matching.)
- Verified by experiment (scratch, 2026-12-06): a design of plain static
  markup and an app page repeating it runs to **0 findings, 0 errors**. A
  matching pair can be built from the existing generator and engine.
- `docs/dev-test-plan.md` says stage 1 needs "a way to generate the 31-screen
  project of case 2.8". It does not exist.
- The engine has **no early port-in-use check**: `await_app` polls the process
  once and then tries a TCP connect (`run.py`); a squatter already listening
  answers that connect. A **late** check exists (`check_app_still_up`, after
  measuring): on Linux the app's own bind failure then ends the run with
  "did not stay up". So a squatter is found only after a full measurement, and
  only if the squatter does not itself answer as the app.
- Sample run: about 43 s locally; a 12-screen run about 90 to 150 s. Node was
  missing before D-3. The measuring stage writes to `engine/test-results`, shared
  by every run in one checkout: **runs must be serial** (two at once corrupted
  each other's trace files during review).

## 2. To Be

A **campaign suite** (`tests/campaign/`, layer L4 product tests) drives the
real engine (`run.py`, real Chromium, a real app server) against synthetic
projects from one builder, with every expected result written down **before**
the first run (§4). It runs in a manual workflow. Results are recorded in
`docs/dev-test-results.md` (one row per case and platform). The run sheets for
what happens on GitHub are in `docs/dev-test-stages-2-4.md`. A small set of
fast tests (builder, generator, id checks, workflow contract) joins per-PR CI.

## 3. Requirements

**R-1 Builder.** One module writes a synthetic project in a folder: a design
export of N probe-booting pages with plain static markup (no template holes),
N app pages, config, map, route and persona lists, login state, fonts. It has a
command line (`--screens N --out DIR`), so a 31-screen project can be made
for case 2.8. It takes an optional ready-made export, so the corruption cases
(R-6) can put a generator bundle into a project.
**R-1b App server.** A small standard-library server for the campaign with named
modes: `static` (default), `login-required` (redirects every mapped route to a
login page unless a cookie is present), `hang` (accepts a connection and never
answers), `die-on-route=X` (exits when X is requested). Used by R-7 and R-8.
**R-2 (1.1) Matching project.** A project whose page equals its design: exit 0,
`findings == 0`, `errors == 0`, `projects_missing == []`, every screen's verdict
`match`, `compared` equals the number of marked screens, and each screen's
`blocks.design.coverage` and `blocks.app.coverage` both equal 14.3 (worked out
from the region sizes; the 10% floor applies to matched screens only).
**R-3 (1.2) Seeded differences.** For each seed in §4 the run's findings equal
the declared list, compared as `(region, kind, axis or property or None,
design value, page value)` with the delta, and the screen's records
(`blocks`, `texts`) equal the declared ones.
**R-4 (1.2) Tolerance edges.** With the map defaults (8 px, ΔE 3.0): a shift of
7 px and one of exactly 8 px give no finding (the judge fails only when the
distance is *greater* than the tolerance); 9 px gives exactly one.
**R-5 (1.3) Refreshed export.** The builder changes one page's design; with a
manifest recorded from export A, checking export B names the changed page and
not the others. A precondition asserts that B's digest differs from A's.
**R-6 (1.4) Broken inputs.** No config, no map, no export, a corrupted export, an
app that does not start, an app that dies mid-run, a stale design selector, a
tolerance conflict: each ends non-zero with one line naming the gap, with no
`fidelity.json` and no `judge:` line, even when a **stale `fidelity.json` and a
stale report were planted** in the output folder first (both must be gone).
Corrupted exports: every corruption the generator knobs and `tests/mutate_bundle.py`
can make **that stops ingest**, run through the engine on a generator bundle
inside a project whose map uses the generator's own titles (so a title mismatch
cannot be the reason a row fails). An explicit table says, per public function,
`fails` (with ingest's own message substring, asserted) or `still_ingests`
(several are valid changes, e.g. a flipped heading byte); a new function
without a row fails the suite, and each `still_ingests` row is verified with
ingest alone.
**R-7 (1.5) Injected failures.** Wrong login (`login-required` server with an
empty login state) and an **expired** login (the cookie's expiry in the past),
each paired with a **positive control**: the same server with a valid
`session=ok` login state goes green, so a refused login is not just a broken
server; a route returning 404, a ready selector that never appears, a required font that fails,
an app that stays up but never answers (`hang`): each ends non-zero **or**
reports differences, and **never** exit 0 with `findings == 0 and errors == 0`;
each asserts a stable substring for its cause (the route, the selector, the
font face) **if the engine's one-line message carries it**. The measuring
stage quotes only the last lines of the child's output, so the cause may be cut
off; before this is relied on, each case is run once and what the message
really holds is written down. If the cause is cut, that is a finding and a
ticket, not a patch here. The hang case uses a one-screen project and asserts only "non-zero,
no `fidelity.json`", since the text depends on which timeout fires first.
**R-8 (1.6) Port taken.** Run on a one-screen project. (a) A bare listener on the
port: exit non-zero, never green; on Linux the output holds "did not stay up"
and the bind error (the late check), found only after a full measurement; the
engine has no early check. (b) A listener that answers HTTP (a leaked server from the last run): the expectation, declared
now, is "non-zero"; if the run passes green, that is a **finding for the owner**
(the engine would measure the wrong server) and is recorded with a ticket, not
hidden. On Windows both cases run 5 times and the spread is recorded (the
second bind can succeed there). The Windows-only test uses `skipif(os.name != "nt")`.
**R-9 (1.7) Browser with no measurement.** The measuring child exits 0 without
writing the browser's file: the run fails and names the browser. Done with a
`node` stand-in earlier on the PATH if that is workable on both systems;
otherwise recorded as covered only by `test_engine_run.py` / `test_engine_measure.py`
(then noted so in the results). `projects_missing` is not asserted in R-2 (the
run raises before it could be non-empty).
**R-10 (1.8) Nothing fetched from outside.** The probe mounts the design's markup
as text (`innerHTML`), so a design's markup can only ask for outside **files**
(an image, a stylesheet), not run script. Rows, on both systems: a plain HTTP
image is refused and the run fails naming the **URL**; an HTTPS stylesheet and
an HTTPS image are caught by the sink and named by **host**. The rows that need
script (WSS, a worker's request, a popup, WebTransport, and the two limits the
design doc records as not caught) are covered by `engine/render.spec.ts`; the
results file says so rather than claiming them here.
**R-11 (1.9) Repeatability.** A four-screen project, one screen of each finding
kind (control, move, item count, background), 20 runs in a row with the date
injected: 20 byte-equal `fidelity.json`; any failure fails the test. Serial
only. (Four screens, about 35 s a run, 12 minutes in all; the 12-screen
project would take 30.)
**R-12 (1.10) Platform parity.** The repeatability project's `fidelity.json` is pinned
under `tests/fixtures/campaign-run/` (forced LF by `.gitattributes`), recorded
from CI's Linux run (the authority) and reproduced by this machine. No refresh
manifest exists in the pinned project (so `age_days` is absent). macOS:
recorded unsupported (DC-22 D-4).
**R-13 (1.11) Real first project.** Run on this machine against the Orrial
console project; outputs go in a folder outside the repository; the Jira
comment gets **counts only** (no titles, no text). Pass: exit 0 and
`errors == 0`; any other result is recorded as a finding. `git status` and the
Jira text are both checked for leaks. The owner's spot-check of the findings
against the screens is left to the owner.
**R-14 (supports 2.8) 31-screen run.** The builder's 31-screen project runs once
locally and once in the campaign workflow; the engine run alone is timed; the
assertion is a ceiling of 20 minutes (the plan says "well inside 30"; about
7 minutes is expected). Not
case 2.8 itself, which runs through the GitHub workflow (run sheet: commit the
generated project to a throwaway branch).
**R-15 Workflow.** `dev-campaign.yml`: `workflow_dispatch`, one job on the pinned
image, pytest run serially, `DC_REQUIRE_TOOLCHAIN=1`, `timeout-minutes: 60`
(estimated 40), a concurrency group that cancels an older run, read-only token,
actions pinned to commits, no retries, failure artifacts. A **temporary**
`push` trigger, allowed by the contract check only with a `branches` filter
naming this task's branch, is added to obtain the first CI run (a dispatched
workflow must be on the default branch); it is removed in the last commit, which
also adds the test that no `push` trigger remains. The campaign test modules
define the exact guard (`_toolchain_available`, `_toolchain_required`) the
repository's skip scan allows. A
`check_campaign_workflow` contract check with mutation tests (same style as
`check_engine_ci`) pins all of that. New per-PR tests are added to **both** the
`ci.yml` list and `CI_TEST_FILES` in one commit.
**R-16 Results record.** `docs/dev-test-results.md`: one row per (case,
platform): status, evidence, date, engine commit. Labelled a rehearsal. Case 1.2
is marked "partial" with the DC-35 link (D-4). "Going public" item 1 gains a
line: this file is rewritten by the final run; the rehearsal copy is not in the
published tree.
**R-17 Run sheets.** `docs/dev-test-stages-2-4.md`: one block per case 2.1–4.3
and the gate, each with **Steps / Command / Expect / Restore**; a test checks
each id has all four. The plan gains a short "Amendments" paragraph recording
D-4 and A-9. No GitHub setting is touched.
**R-18 Reporting.** Jira comment and PR text say what was built, how, what
passed, what failed and what is left; DC-33 stays open. Every engine gap the
campaign finds (so far: the missing early port check; text in paragraphs is not
compared) carries a ticket id there.

## 4. Seeds, written down before the first run

Every screen draws: heading `usage`; a card (600 × 48 px with its text in a
heading, 2 px border, background rgb(232, 240, 254), border rgb(26, 115, 232)); a list
of three entries (600 × 72 px); a footer (full width × 16 px). Texts are
lowercase words only (the judge shows no other kind). Map defaults 8 px / ΔE 3.0,
no per-region override, no `relative_to`, no per-screen viewport, the banner is
hidden by `prepare`. Design page height = 720 (viewport) since content is
248 px. Positions: heading y 16; card y 64; list y 128; footer y 216.

| Screen | The page differs by | Expected findings (region, kind, axis/prop, design → page) | Expected records |
|---|---|---|---|
| control | nothing | none; verdict `match` | no one-sided text; same page height |
| move | card pushed right 24 px | (card, layout, x, 16 → 40, +24) | — |
| resize | card width 600 → 560 | (card, layout, w, 600 → 560, −40) | page coverage 14.1 |
| under | card pushed 7 px | none | — |
| edge | card pushed 8 px | none | — |
| over | card pushed 9 px | (card, layout, x, 16 → 25, +9) | — |
| page height | 800 px spacer at the end | none (page height is a record, not a finding) | `blocks`: design page 720, page 1048; page coverage 9.8 |
| background | card background rgb(255, 235, 238) | (card, colour, bg, ΔE > 3) | — |
| border | card border rgb(198, 40, 40) | (card, colour, border, ΔE > 3) | — |
| item count | fourth entry in the list | in the judge's order: (list, layout, h, 72 → 96, +24); (list, count, 3 → 4, no axis, no delta); (footer, layout, y, 216 → 240, +24) | page coverage 15.9 |
| missing text | card text removed (height kept) | none | `texts.design` = `quota resets monthly`, `texts.app` empty |
| extra text | one extra heading outside every region's markup | none | `texts.app` = `extra note` (region none), `texts.design` empty |

Every other record cell is "equal on both sides"; design coverage is 14.3 on
every screen and page coverage is 14.3 unless the row says otherwise
(coverage = region area ÷ page area: 131 904 ÷ 921 600; resize 129 984 ÷ 921 600;
item count 146 304 ÷ 921 600; page height 131 904 ÷ 1 341 440). The colour rows
assert detection (ΔE > 3), not the value: the arithmetic of ΔE is the judge's
own unit tests' job, and hard-coding the judge's output here would be circular.
The text rows read the full `texts` record (shown entries, region, hidden and
truncated counts).

If a run disagrees with this table, the disagreement is investigated by the
falsification rule before anything changes; an engine defect is recorded as a
campaign result and a ticket, never patched silently in this PR.

**Correction found by the first seeded run (2026-12-06, 23 of 25 checks passed).**
Two rows were written with their texts in a paragraph and a span. The engine's
text check reads **headings, buttons and labels only** (`engine/measure.ts`,
`collectTextElements`: "Collect the visible text of headings, buttons and
labels"), so a paragraph's text is never compared. That is the engine's
documented behaviour and my wrong assumption, not a defect. The two seeds now
use a heading (the card's text is an `h2`, the extra line an `h3`); every other
row is unchanged. Consequence for the product, recorded in the results file:
**text that sits in paragraphs or spans is not checked at all.**

## 5. Acceptance criteria

- R-1: unit tests build a 3, a 5 and a 31 screen project; the config loader and
  ingest accept them; titles are unique and a repeated title is refused; two
  builds have the same digest; the command line writes the same project; a
  ready-made export replaces the built one.
- R-1b: unit tests start each mode and check its observable behaviour on a
  loopback port (static file served; redirect to login without cookie; no
  answer in `hang`; process exit after the named route).
- R-2 to R-4: the campaign tests assert §4 exactly (they compare lists, not
  counts). A watched-red check per area: the matched app is made to differ in
  a scratch copy and the test goes red naming the difference.
- R-5 to R-10: as written in §3, each with a watched-red run.
- R-11, R-12: 20 equal files; pinned file equal on CI and on this machine.
- R-13, R-14: as written; the time is in the results file.
- R-15: `check_campaign_workflow` passes on the file and fails on each planted
  mutation (unpinned action, missing toolchain variable, retries, no time
  limit, write permission, a `pull_request` trigger).
- R-16, R-17: tests check that every case id of the plan appears in the results
  file (once per platform row) and that each run-sheet block has the four
  fields.
- R-18: comment and PR text exist and match the files.

**Process rules (not tests):** the §4 table is committed before the first
seeded run; a failing expectation follows the falsification rule; reviews by
the `code-reviewer` after each test and each code change.

## 6. Decisions and their why (and where this departs from the plan)

| # | Decision | Why, and the alternative not taken |
|---|---|---|
| A-1 | The campaign design uses **plain static markup**, not the template holes the probe prints. | An app cannot honestly match raw `{{ … }}`. Static markup keeps the same boot path (probe, `#dc-root`). Alternative: edit the committed sample — rejected: it would move DC-22's pinned parity file. |
| A-2 | All seeds in **one run** (D-5). | Cost. The price: the measuring spec is all-or-nothing, so one broken screen hides the others' results; the seed table is therefore validated seed by seed once, by hand, before it is relied on. |
| A-3 | Layout independent of fonts: px sizes, margins and line heights; sibling regions, no nesting, no `relative_to`; a shift is done with `left`; both sides paint a background and a border. | DC-22 D-1: parity holds only with the same fonts. Nesting or `relative_to` would let one seed move another's finding; one-sided paint would give `colour_missing`, not `colour`. |
| A-4 | No click-destination seed (D-4). | See D-4. |
| A-5 | One **pinned seeded file** (R-12), recorded on CI's Linux. | DC-22 pins the sample; this pins a run with differences. It is checked only by the campaign, not per PR: a drift in the judge's bytes is caught per PR by DC-22's pin; the campaign adds the full-run check. |
| A-6 | Own folder and workflow (D-6). | L4 tests are slow; the plan says nightly or at release. |
| A-7 | Case 1.11 results stay in Jira (counts only). | The plan: nothing from the real export enters this repository (R-I1). |
| A-8 | "Rehearsal" in every results row. | D-2. |
| A-9 | Page height is a **record, not a finding**. | `blocks.page_height` in the judge; the seed asserts the record. The plan's "page height" seed is met by that record (amendment in the plan). |
| A-10 | Its own app server (R-1b). | A bare file server cannot refuse a login, hang, or die on one route; "die on one route" makes the failing screen fixed (Chromium's extra requests, such as the favicon, would move a "die after N requests" trigger). The start command quotes the script path in double quotes, valid in `cmd` and `sh`. |
| A-11 | Corruptions run on a **generator bundle**, not on static markup. | The mutators anchor on the generator's markup text; on static markup they would change nothing and the run would pass for the wrong reason. |
| A-12 | The date is injected by a driver (`run.main(..., today=...)`), like `scripts/record_sample_run.py`. | The command line has no date switch by design (DC-22 A-1); `as_of` would differ across UTC midnight. |
| A-13 | The temporary `push` trigger. | A dispatched workflow must be on the default branch (plan, stage 2 setup), so before merge only a push to this branch can run it; removed in the last commit. |

## 7. Implementation plan (smallest steps; each: how it is tested)

1. Design section "DC-33" in the design doc + step files; re-run the design
   review. Test: reviewer has no open blocker; `python scripts/regenerate_step_index.py` exits 0.
2. Generator `pages` input — **done**: `tests/unit/test_bundle_generator.py`
   (6 new tests, watched red; default build identical once ids are masked).
3. Builder (R-1) incl. lowercase texts, ready-made export, command line.
4. App server (R-1b).
5. Matched run (R-2). 6. Seeds and edges (R-3, R-4): table committed first.
7. Refreshed export (R-5). 8. Broken inputs with the table (R-6).
9. Injected failures (R-7), port (R-8), browser (R-9), outside fetch (R-10).
10. Repeatability, pinned file, driver (R-11, R-12); 31 screens (R-14).
11. Workflow, contract check, both lists (R-15); CI run on this branch; record
    the pin from CI's bytes; remove the temporary trigger.
12. Real project (R-13); results; run sheets; plan amendments; id checks
    (R-16, R-17); Jira comment, PR text, Serena memories (R-18).

## 8. Review log

Review 1 (2026-12-06, `system-design-reviewer`): five blockers (seeds not
expressible as findings; mutators do not work on static markup; port case
expectation wrong and no port check in the engine; no app server defined;
workflow dispatch and toolchain wiring) and a set of concerns (tolerance
values, pinned-file location and date, R-9 and R-10 gaps, acceptance criteria
that could not fail, time budgets, contract coverage). All folded into
revision 2 above. Pending: review 2 of the design section and this revision.

Review 2 (2026-12-06, `system-design-reviewer`, which also ran the table
against the real engine): the geometry, tolerance and independence rows were
confirmed; one blocker (the two text seeds could not fire: the engine reads
only headings, buttons and labels, which my own first seeded run had found
independently) and nine concerns (table order and record cells, run-time
budget, the late port check, how a design can ask for an outside address, a
positive control for the login case, the skip-scan guard text and the
temporary trigger, concurrent runs, whether an error message names its cause,
a wording point), plus five suggestions. All accepted except hard-coding ΔE
values (declined, §4, with the reason).
