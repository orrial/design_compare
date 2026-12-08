# M4c: the versioned agent contract `fidelity.json` (DC-17)

Owner decisions (2026-11-30, this conversation):

1. **One merged file.** The single `fidelity.json` carries the rollup
   *and* the per-browser screen results; `summary.json` and the
   `<browser>.fidelity.json` files both retire.
2. **`schema_version: 3`.** The judge's output keeps its own lineage
   (v2 = the per-browser files + `summary.json`, v3 = the single file);
   the field is named `schema_version` (the config/manifest convention).
   Map and measurement files keep `schema: 2` — their shapes are
   unchanged.

## As Is

- `judge.run` writes N+1 files into `--out-dir`:
  - one `<browser>.fidelity.json` per measured browser:
    `{"schema": 2, "project": "<browser>", "screens": [ ... ]}`, each
    screen result `title`, optional `state`, `verdict`, `findings`,
    `regions`, and optionally `reason`, `blocks`, `texts`, `navigation`;
  - one `summary.json` rollup: `{"schema": 2, "as_of",
    "measure_dir_found", "projects", "projects_missing",
    "status_counts", "convergence", "staleness", "compared",
    "not_compared", "errors", "findings", "coverage"}` (M4a added
    `as_of`, `convergence`, `staleness`).
- `judge.SCHEMA = 2` is shared: it stamps the output files and
  validates the map (`load_map`) and the measurement files
  (`load_measurements`).
- `_clear_outputs` removes `summary.json` and every `*.fidelity.json`
  (the per-browser pattern does not match a file named
  `fidelity.json`) before a run and before the config is read, so a
  failed run leaves nothing old to read.
- `run.run_judge` reads `summary.json["projects"]` for the
  "nothing was measured" notice.
- No test pins the rollup's field set against accidental removal or
  rename; no schema document for agents exists; token drift has no
  home yet (R-E1 is M5).
- Consumers of the current files (engine only; the `e2e/` predecessor
  is untouched): `engine/run.py`; `tests/unit/test_engine_judge.py`
  (clear-outputs fixtures); `tests/unit/test_engine_run.py` (output
  reads, fake out-dirs, legacy-file list);
  `tests/integration/test_engine_judge_contract.py` (`_judged` reads
  `chromium.fidelity.json`, the script test and `_staleness_of` read
  `summary.json`); `tests/integration/test_design_compare_workflow_contract.py`
  (the sample run asserts `summary.json` exists).

## To Be

- The judge writes exactly one machine file, `<out-dir>/fidelity.json`,
  an object with, in this key order:
  `schema_version` (3), `as_of`, `measure_dir_found`, `projects`
  (measured browsers, sorted), `projects_missing` (configured browsers
  without a measurement file, config order), `status_counts`,
  `convergence` (unchanged M4a records, map order), `staleness`
  (unchanged M4a records, canvas order), `compared`, `not_compared`,
  `errors`, `findings`, `coverage` (`{"lowest", "highest"}` or `null`),
  `screens` — an object keyed by measured browser (same order as
  `projects`), each value the list of screen results exactly as the
  per-browser files carried them.
- `summary.json` and `<browser>.fidelity.json` are no longer written;
  a successful run's out-dir holds only `fidelity.json`.
- `_clear_outputs` removes `fidelity.json`, any legacy
  `*fidelity.json` (per-browser leftovers from an older engine) and a
  legacy `summary.json`; the "failed run leaves nothing old to read"
  rule keeps its meaning (exit 2 from any point after the folder is
  known leaves no machine file).
- The exit codes are unchanged: findings advisory (0), broken pipeline
  (2), and on 2 nothing is written and nothing old remains.
- `run.run_judge`'s notice reads `fidelity.json["projects"]`.
- New constant `judge.FIDELITY_SCHEMA_VERSION = 3`; `judge.SCHEMA`
  stays 2 for the map and the measurement files.
- A new contract suite pins the contract mechanically:
  - the field set at every level and presence state (top level;
    `convergence[]`; `staleness[]` per state — `missing`, `unusable`,
    `recorded`; screen results per verdict kind — `match`, `differs`,
    `not_compared`, `error` — with their optional records), compared
    against real judge runs, so any removed or renamed field fails
    while `schema_version` is 3, and the top-level key *order* is
    pinned equally;
  - doc⇄code sync: `docs/fidelity-schema.md`'s field rows equal the
    suite's per-level, per-state pin tables — dynamic keys
    (`screens.<browser>`, `status_counts.<status>`) are listed in the
    doc by convention rows (`screens.<browser>`, `status_counts.<status>`)
    and the comparison follows the same convention, so the test fails
    when a listed field does not exist or an existing field is not
    listed;
  - the version history: the doc records the 2→3 breaking change, and
    the test fails when the doc's current version is not the
    constant.
  Known limit, recorded so the mechanism is not over-trusted: a
  reviewed rename that updates both the pin tables and the doc but
  forgets to bump `FIDELITY_SCHEMA_VERSION` passes every automated
  check — the review flow guards that case.
- `docs/fidelity-schema.md` documents every field of the file for
  agents (types, meaning, presence conditions), states the advisory
  invariant and the exit-2 rule, and carries the version history.
- Token drift has no field in v3; R-E1 (M5) adds it additively — a
  new field is not a breaking change.
- The design doc gains an M4c section; the cross-references that
  would otherwise contradict the code are updated: the M3c data-flow
  sentence, the M4a rollup references, and M6b's
  progressive-acceptance bullet (`fidelity.json` exists from M4c;
  the report zip, `comment.md` and their upload steps stay
  M4b/M5/DC-32's).

## Requirements

- **F1** The judge writes one `fidelity.json` with `schema_version` 3
  carrying the rollup and the per-browser screens as specified above.
- **F2** `summary.json` and per-browser files are no longer written.
- **F3** `_clear_outputs` clears `fidelity.json`, legacy
  `*fidelity.json` files and a legacy `summary.json`, before a run and
  before the config is read.
- **F4** The nothing-measured notice reads `fidelity.json`.
- **F5** A contract test fails on any removed/renamed field while
  `schema_version` is 3, fails when `docs/fidelity-schema.md` and the
  written file disagree, and fails when the doc's current version is
  not `FIDELITY_SCHEMA_VERSION`.
- **F6** `docs/fidelity-schema.md` lists every field with type,
  meaning and presence conditions, records the 2→3 breaking change in
  a version history, and states the advisory and exit-2 invariants.
- **F7** The M4a fields (`as_of`, `convergence`, `staleness`) and the
  screen-result records move into the file unchanged in content.
- **F8** The new contract suite is registered in the CI list
  (`CI_TEST_FILES` and the ci.yml pytest step).

## Acceptance criteria

- **AC-F1.1** A judge run over a measured fixture writes
  `<out-dir>/fidelity.json` whose top-level keys are exactly the
  specified set *in the specified order*, with `schema_version` 3 and
  `screens.chromium` equal to the screen results the old per-browser
  file carried (the order is load-bearing: DC-22's byte parity
  compares file bytes).
- **AC-F1.2** With no measurement folder, the file is still written:
  `measure_dir_found` false, `projects` `[]`, `screens` `{}`.
- **AC-F1.3** A run that exits 2 (a stale map, unusable map or config
  input, a bundle that cannot be unpacked — an unusable *refresh
  manifest* is not on this list: M4a's owner decision keeps it
  advisory, exit 0) writes no `fidelity.json` and leaves none from an
  earlier run.
- **AC-F2.1** After a successful run the out-dir holds exactly one
  file, `fidelity.json`.
- **AC-F3.1** A run into a folder holding a stale `summary.json` and a
  stale `chromium.fidelity.json` removes both, on success and on
  exit 2.
- **AC-F4.1** The run command prints the nothing-measured notice from
  `fidelity.json` (the fake-judge pins updated).
- **AC-F5.1** Removing or renaming any written field makes the
  contract suite fail naming the field and the rule (bump the version
  + update the doc); restoring it makes the suite pass.
- **AC-F5.2** Dropping a field from the doc, or adding a field to the
  file without listing it, makes the doc-sync test fail.
- **AC-F5.3** Changing `FIDELITY_SCHEMA_VERSION` without the doc's
  history/current-version row, or vice versa, fails the test.
- **AC-F6.1** Every field the judge writes appears in the doc with a
  type and a presence condition; spot-read by review, enforced by
  AC-F5.2.
- **AC-F7.1** For the same inputs, `convergence`, `staleness` and each
  screen result are deep-equal to the pre-change records (existing
  M4a tests updated to the new location still pass, asserting the same
  facts).
- **AC-F8.1** `CI_TEST_FILES` and the ci.yml pytest step both name the
  new suite; the CI contract test's two-direction check passes.

## Testing plan

Layers (per the test-development skill):

- **L1 unit** — `tests/unit/test_engine_judge.py`: the single file's
  shape (AC-F1.1, F1.2), retired files absent (AC-F2.1),
  `_clear_outputs` with legacy leftovers (AC-F3.1), exit-2 writes
  nothing (AC-F1.3). `tests/unit/test_engine_run.py`: the notice
  (AC-F4.1) and the run-level output reads.
- **L2 contract** — new `tests/integration/test_fidelity_json_contract.py`:
  field pins at every level and presence state against real
  `judge.py` subprocess runs. The fixture matrix the pins need: three
  canvases (no manifest / an unusable manifest / a recorded manifest),
  screens producing `match`, `differs`, `skipped` (`not_compared`)
  and missing-measurement (`error`) verdicts with `blocks`, `texts`
  and `navigation` present, one state-ed screen — plus the sample
  project's no-measurement run for the `measure_dir_found` false /
  `coverage` null / `screens` `{}` shapes. Doc⇄code sync parses the
  doc's field tables and compares them to the suite's per-level,
  per-state tables (dynamic keys by the `<placeholder>` convention),
  plus the version-history and current-version checks (AC-F5.x, F6).
  Existing suites updated to read the new file:
  `test_engine_judge_contract.py` (`_judged`, script test,
  `_staleness_of` — same facts, new location),
  `test_design_compare_workflow_contract.py` (the sample run asserts
  `fidelity.json` exists).
- **Mutation-style checks** — hand mutations, each watched to turn a
  named test red: drop a top-level field; rename `staleness` →
  `stale`; bump the constant without the doc; drop a doc row; write
  `screens` with the per-browser file names.
- **Smoke** — the full local CI list on Python 3.12; the sample
  dry-run pin must stay byte-identical (no output-line changes in
  this task).

Third-party components: none new (stdlib `json`, `pathlib` only); no
Kindly Web Search needed — no integration, library or cloud surface
changes.

## Implementation plan

1. Design doc M4c section + step file + this REQUIREMENTS; review
   with `system-design-reviewer` until no new findings.
   Verify: reviewer passes; step index regenerated (exit 0).
2. `tests/unit/test_engine_judge.py` first: single-file shape (set
   *and order*), retired files, legacy cleanup, exit-2 nothing-written
   (exit-2 causes: stale map, unusable map/config input, an unpackable
   bundle). Watch each red. Then `engine/judge.py`:
   `FIDELITY_SCHEMA_VERSION`, the merged write, `_clear_outputs`, and
   the four in-code statements of the old contract — the `SCHEMA`
   comment ("the one schema number…"), the module docstring, the
   `run()` docstring, the `_clear_outputs` docstring. Watch green.
3. `tests/unit/test_engine_run.py` first: the notice and the run-level
   reads on `fidelity.json` (the fake out-dirs write
   `{"schema_version": 3, "projects": ["chromium"]}` to
   `fidelity.json`; the legacy-file list updates). Watch red.
   Then `engine/run.py:362`. Watch green.
4. `docs/fidelity-schema.md` written from a real generated file;
   `tests/integration/test_fidelity_json_contract.py` first (field
   pins, doc sync, version history), then registered in
   `CI_TEST_FILES` + ci.yml. Watch red for the right reasons, then
   green.
5. Update `test_engine_judge_contract.py` (`_judged`, script test,
   `_staleness_of`) and `test_design_compare_workflow_contract.py`
   (sample pin) to the new file. Verify: suites green, same facts.
6. Design-doc touch-ups (M3c data-flow line, M4a rollup lines, M6b's
   progressive-acceptance bullet, the M4c section), step-file
   implementation notes, Serena memory. Verify:
   full local CI list green on Python 3.12 (Windows env-var artifact
   trusted to CI per standing rule).
7. One PR `dc17-fidelity-contract` → `main`; Jira comment; watch
   checks and reviews; owner merges.

Traceability: Jira DC-17 (unblocked — DC-14 Done; feeds DC-32's
upload, DC-16's readers, DC-22's byte parity); parent spec §3 D
(R-D5, R-D1/R-D2 records carried); comment 12724 (consumers treat the
file as controllable by the PR — unchanged receiver-side duty, DC-32's
upload reads this file); comment 12785 (the rollup fields' shapes and
this ticket's ownership of the bump, the contract tests and the
retirement).
