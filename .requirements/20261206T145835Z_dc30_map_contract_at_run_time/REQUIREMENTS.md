# DC-30 — the whole screen-map contract on every real run

Source: DC-30 (follow-up from DC-14, owner decision 7); design doc
`docs/SYSTEM_DESIGN-design-compare.md`, sections "M3c" ("What guards the
map at run time") and the new "M3d".

## 1. As Is

- The rules that keep a screen map honest live in the test
  `check_map` (`tests/integration/test_map_schema2_contract.py`). That
  test runs them on the **committed sample map** only.
- At run time the judge's `load_map` refuses a smaller set: no screens,
  unknown keys, missing/non-boolean `marked`, a marked screen without
  regions, repeated addresses or region names, bad names and labels,
  bad tolerances, a switch spelled the wrong way, bad titles.
- These stay **silent at run time** (design doc, M3c): a switch-off
  without a reason (it still removes findings); routes and personas that
  are not in the lists the config names; screen titles that are not in
  the design digest (and state-step labels not on the page); a screen
  that is both `marked` and `no_counterpart` (it is judged *and* counted
  as having no counterpart); the shapes of the measuring inputs
  (`ready`, `prepare`, `fonts_required`).
- `engine/run.py` already has a static gate before the app starts
  (`measure.prepare`: config, `judge.load_map`, one ingest per canvas).
  `judge.main` is also a command line of its own.

## 2. To Be

Before anything is measured or judged, the engine reads the project's own
map, route manifest, persona list and design bundles and runs the **whole**
contract on them. A broken map stops the run, one message naming every
problem. The contract is written once, in the engine; the contract test
calls it.

Data flow: config (paths) → map + route manifest + persona list + one
ingest per canvas (page titles, page markup) → `judge.check_map_contract`
→ no problems: go on / problems: `InputError` naming all of them.

### Engineering decisions (for owner review at the PR)

- **E-1 The check runs in two places, one function.**
  `judge.validate_project(config)` is called (a) by `run.py` right after
  the config loads, before the app starts, and (b) by `judge.main`, so
  the judge's own command line cannot judge a broken map either. *Why
  (a):* a broken map would otherwise cost an app start and a browser
  run before the judge noticed; the measuring stage consumes the same
  routes, personas and state steps. *Why (b):* the judge is the stage
  that turns the map into verdicts; the guard belongs to it, not to one
  of its callers. *Not chosen:* only in the judge (wastes the browser
  run); only in `run.py` (the judge command line, and any caller that
  skips `run.py`, would judge a broken map).
  *Cost, accepted:* a full run validates twice (`run_judge` calls
  `judge.main`), and the bundles are read once more. The second call is
  not a cheap repeat: the app runs with the project as its working
  directory and is the pull request's own code, so it can rewrite the map,
  the lists and the bundles; the judge's call checks what the judge
  actually reads. Skipping it would need a switch on the judge, and a
  guard with an off switch is the gap again. *Reverses one M4a line:* "no record, no
  bundle read" held for the judge's staleness step; the judge command
  line now always reads the bundles, because the contract needs their
  page titles. Flagged.
- **E-2 The rules move into `engine/judge.py`, not a new module.** The
  contract needs the judge's own title rule, click-list rule, key sets
  and `InputError`. The judge loads its sibling modules by path and never
  imports them flat (tests load it by path without the engine folder on
  the path). A separate `engine/mapcheck.py` is possible, as
  `tokens.py` is (it imports nothing back from the judge and is handed
  what it needs), but here it would have to be handed the title rule and
  the click-list rule too, or take them over from the judge; a module
  that imports the judge back would need a circular import or a second
  copy of `InputError` (an `except judge.InputError` would miss it).
  This is a trade of cost, not an impossibility: keeping the rules next
  to the code they must agree with won. *Cost:* the judge file grows by
  the contract (about 450 lines). *What stays twice:* the loader's own
  checks (`load_map`) and the contract overlap; the shared table of
  broken maps (every map the contract accepts the loader accepts) is
  what keeps them in step. *Not chosen:* `engine/mapcheck.py`.
- **E-3 Exit codes follow each command's own convention.** The judge's
  command line exits **2** (broken pipeline input; the ticket's "exit
  2"). The run command has one failure code, **1** (design doc M4b:
  "exit 1, the run command's failure code"), and keeps it; its message
  names the problems. **Flagged for the owner, built as stated here:**
  the ticket's "a real run exits 2" is read as "the judge exits 2, the
  run command fails the way it fails for every broken input". Giving
  the run command a second failure code would be a larger design change
  (the workflow and the receiver read it as pass/fail only).
- **E-4 `load_map`, `judge.run` and `measure.prepare` are unchanged.**
  Their callers (many unit tests with synthetic maps and no config) keep
  working; the full contract is a project-level check that needs the
  config's other files. `load_map` stays the cheap guard on its own.
- **E-5 Several canvases: the digest is the union.** A screen title is
  accepted when any canvas has a page of that title; a state-step label
  is accepted when it occurs in the markup of a page of that title on
  any canvas. The contract keeps its one-markup-per-title shape: for a
  title on two canvases `validate_project` hands over the two pages'
  markup joined with a newline (no step label contains one, so a label
  cannot match across the seam). That a *marked* title sits on exactly one canvas is
  already `measure.prepare`'s rule and stays there.
- **E-6 The messages keep their text; each screen's problems gain a
  prefix.** The 120 breakage cases are substring checks, so a message
  keeps every word it has. A problem found on a screen starts
  `screen N (<title>):` (N counts from 1) so that, on a map of dozens of
  screens, a person can tell which one it is. The path in the click-list
  message becomes the real map path in a real run.
- **E-8 One message, bounded.** `validate_project` raises one
  `InputError`: `screen map <path> breaks the contract (N problems):
  <p1>; <p2>; ...`, at most the first 20, then `; and M more`. N is the
  count of all of them. Each problem is made safe for one printed line
  before it is joined: the judge's `_shown_title` turns control and
  line-separator characters into spaces, whitespace is collapsed, and a
  problem longer than 300 characters is cut with `…`. Titles, routes and
  names are text from the pull request, and the judge prints the message
  as it stands. A screen with no usable title is headed `screen N:`.
- **E-9 The measuring inputs' element types join the contract.** Every
  entry of `prepare` and of `fonts_required` must be a non-empty string
  (the measuring child types both as `string[]`; `prepare: [1]` would
  fail inside the browser run, after the app started). Selectors are
  not checked for syntax: a selector that matches nothing is found by
  the measuring stage (it says "update the map").
- **E-10 Compatibility.** A stricter engine can turn a project's
  previously green run red (a switch-off without a reason, a persona
  not in the list). `ENGINE_VERSION` stays `0.1.0`: no engine has been
  released (design doc, M3c), and installers pin a commit, so a stricter
  check reaches a project only when it moves its pin. The red run says
  what to fix (E-6, E-8). Before the first release this needs no
  further step; after it, a new rule is a version bump with a note.
- **E-7 Advisory stays advisory.** Nothing about *differences* changes:
  only a broken map fails a run.

## 3. Requirements

- **R1** `judge.check_map_contract(body, digest_titles, page_markup,
  routes, personas, path)` returns one message per problem, empty when
  the map is sound: the rules of today's test `check_map`, moved without
  a change of meaning (stage 2), then R10's heading and R11's element
  types, each added on its own (stages 3 and 4).
- **R2** `judge.validate_project(config)` reads the map, the route
  manifest, the persona list and every canvas bundle named by the config
  and raises `InputError` when `check_map_contract` finds any problem.
  The message names the map file, the count of **all** problems and
  the first 20 of them (E-8).
- **R3** A route manifest that is not a JSON list of strings, a persona
  list that is not a JSON list of strings, a file that is not JSON or not
  readable (`OSError`), a map that is not JSON, or a bundle that cannot
  be ingested is `InputError` naming the file (never a traceback).
  Whatever JSON the map holds, `check_map_contract` returns a list or
  the caller gets an `InputError`; never another exception.
- **R4** `judge.main` calls `validate_project` after the config loads and
  before any measurement is read; a broken map exits 2, prints `judge:
  <message>` and leaves no earlier report in the output folder.
- **R5** `run.run` calls `validate_project` right after the config loads,
  before `measure.prepare` and before the app starts; a broken map ends
  the run command with its failure code and message, leaves no earlier
  report, and starts no app.
- **R6** `tests/integration/test_map_schema2_contract.py` calls
  `judge.check_map_contract`; it keeps no rule of its own, only a thin
  `check_map` wrapper (`tests/integration/test_engine_judge_contract.py`
  calls it, line 77). The four **independent pins** (`_SNAKE`,
  `_DISPLAY`, `_REGION_KEYS`, `_SCREEN_KEYS`) move to that file, next to
  the comparisons with the judge's constants (lines 557-565 there), and
  a fifth pins the contract's own top-level key set. The 120 cases and
  the sample-map check pass unchanged in meaning. The contract reuses
  the judge's own key sets and patterns (rules once); the pins stay
  literal so they remain an outside check on them.
- **R7** The committed sample project (`engine/samples`, the real sample
  bundle) runs clean (judge and run command): the pinned output files are
  byte-identical. The synthetic project fixtures that never met the
  contract (`_make_project` in `tests/unit/test_engine_run.py`, `project()`
  in `tests/unit/test_engine_judge.py`, and any other caller of
  `run.main` / `judge.main`) are migrated to contract-sound projects;
  their assertions keep their meaning. Where the contract now answers
  first, the expected text changes: `test_engine_run.py` writes
  `{"schema": 99}` and expects "unsupported schema" (the contract says
  "schema must be 2"), and its persona `"ghost"` test needs the persona
  listed so that `measure.prepare`'s own login-state rule still fires.
- **R8** Findings stay advisory: a map that is sound but whose app
  differs from the design still exits 0.
- **R9** Documentation: the design doc records the decisions above and
  closes the "known silent gaps" of M3c.

## 4. Acceptance criteria

- **R1** (a) every case of the contract table still reports its
  substring through `judge.check_map_contract`; (b) the sample map gives
  `[]`; (c) a mutation that drops one rule (watched) turns a case red.
- **R2** (a) a project whose map names a route not in the manifest →
  `InputError` containing that route; (b) a persona not in the list;
  (c) a title not in the digest; (d) a state label not on its page;
  (e) a switch-off with no reason; (f) a screen both marked and
  `no_counterpart`; (g) a map with three different problems → the one
  message names all three; (g2) a map with 25 problems → the message says
  25 and lists 20 and "and 5 more"; (h) the sample project → no error; (i) two
  canvases: a title on the second canvas only is accepted (E-5).
- **R3** (a) `routes.json` containing an object → `InputError` naming
  `routes.json`; (b) a persona list with a number in it; (c) invalid
  JSON in the routes file, the personas file and the map each → named;
  (d) an undecodable bundle → names the canvas.
- **R4** (a) judge command line on a project with a broken map: exit 2,
  stderr `judge: ... <problem>`, the output folder holds no
  `fidelity.json` even when one was there before; (b) on the sample
  project: exit 0, same bytes as today; (c) the validation runs before
  measurements are read (a corrupt `*.measure.json` beside a map the loader
  accepts but the contract refuses, a switch-off with no reason, still
  reports the map, not the measurement file; a map `load_map` already
  refuses would pass this before the change); (d) "no earlier
  report" is a **regression pin** (the judge cleared before this
  change), not a new behaviour.
- **R5** (a) a project with a broken map: `run.main` returns 1, prints
  the problems on one line, the app is never spawned (`RUN.spawn_app` replaced
  by a recorder that stays empty); (b) sample run output byte-identical; (c) run order:
  validate is called before `measure.prepare`; (d) an earlier report is
  gone: a regression pin, as R4(d).
- **R6** the test file defines no rule function (only the wrapper and
  the pins); `test_engine_judge_contract.py` stays green.
- **R7** `test_fidelity_json_contract.py` and the sample-run pin are
  unchanged and green; the migrated fixtures' tests keep their names and
  assertions.
- **R8** judge on a sound map with a deliberately different measurement
  → exit 0 with findings.
- **R10** Every problem found on a screen starts `screen N (<title>):`
  (N from 1; the title safe for one line and at most 60 characters;
  `screen N:` when there is none). The 120 cases' substrings still match.
- **R11** Every entry of a marked screen's `prepare` and
  `fonts_required` must be a non-empty string (E-9).
- **R10** (a) two screens, the second broken: the problem starts
  `screen 2 (<its title>):`; (b) a title with a newline or control
  character is shown on one line; (c) a title of 200 characters is cut to
  60; (d) a screen with no title: `screen N:`; (e) the old 120 substrings
  all still match.
- **R11** (a) `prepare: [1]`; (b) `prepare: [""]`; (c) `fonts_required:
  [null]` each report "every ... entry must be a non-empty string";
  (d) the sample map stays sound.
- **R9** The M3c bullet speaks of the gaps in the past tense and points
  to M3d; `check_map` in the design doc reads "(now
  `judge.check_map_contract`)" where it names the function. Other tickets'
  step files are never edited (house rule), so theirs keep the old name.

## 5. Testing plan

Order inside each step: test first, watched red, then code.

- **L1 unit** (`tests/unit/test_engine_judge.py`): `check_map_contract`
  small cases that the contract table does not cover (non-dict body);
  `validate_project` against `tmp_path` projects built from the sample
  files: one case per R2/R3 item, the multi-problem message, the
  two-canvas union (the label only on the second canvas's page), an
  arbitrary-JSON-never-a-traceback case, the message cap. `judge.main`
  exit-2 cases (R4).
- **L2 contract** (`tests/integration/test_map_schema2_contract.py`):
  the existing 120 cases and sample check now run through the engine
  function. A run-time table: the same breakages applied to a copy of the
  sample **project** and run through `judge.validate_project` — proving
  the contract the test checks is the contract a real run enforces
  (the ticket's "rules exist once"). Watched-red mutation: delete one
  rule from the engine and see a case fail.
- **L3** (`tests/unit/test_engine_run.py`): `run.run` with a broken map
  never spawns the app, leaves no earlier report, returns the problems;
  order versus `measure.prepare`.
- **Sample pins**: the CI Python job list, including the pinned verdict
  file and `test_fidelity_json_contract.py`.
- Local baseline before the change is recorded; the full CI Python list
  runs before and after (known Windows-local failures excluded as in the
  Serena memory `windows-local-suite-failures`).

## 6. Implementation plan

1. Design doc (M3d) + this file + step file. *Verify:*
   `system-design-reviewer` has no open finding.
2. Move: add `check_map_contract` and its helpers to `judge.py` with
   the rules unchanged (renamed `_contract_*`), point the contract test at
   it, delete the test's copy, move the pins to
   `test_engine_judge_contract.py`. *Verify:* the 120 cases green with
   no change.
3. R10: the `screen N (<title>):` heading, tests first. R11: the element
   types of `prepare` and `fonts_required`, tests first, with table cases.
   *Verify:* watched red, then green.
4. `validate_project` + file readers + message format (E-8), tests first.
   *Verify:* L1 cases.
5. Migrate the synthetic fixtures (`_make_project`, `project()` and any
   other `run.main` / `judge.main` caller) to contract-sound projects built
   from a copy of the sample. *Verify:* their suites stay green before
   the wiring (the new check is not on yet). The two tests named in R7
   get a contract-sound map so the lower layer still fires.
6. Wire `judge.main`, tests first. *Verify:* R4 cases, judge suites.
7. Wire `run.run`, tests first. *Verify:* R5 cases, run suite, sample
   pins.
8. Run-time contract table (L2) and mutation check; full CI list.
9. Implementation notes in the step file; Serena memory; PR.
