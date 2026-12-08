---
id: m4c_fidelity_contract
depends_on:
  - m3c_judge_plain_adaptation
  - m4a_status_staleness
---

# M4c: the versioned agent contract `fidelity.json` (DC-17)

Goal: the machine-readable output is one file, `fidelity.json`
(`schema_version: 3`), carrying the rollup and, under `screens`, the
per-browser screen results; `summary.json` and the per-browser files
retire; `docs/fidelity-schema.md` lists every field; a contract suite
fails on removed/renamed fields without a version bump and on doc⇄file
disagreement (R-D5).

Atomic stages (each verifiable on its own):

1. Design doc M4c section and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. `tests/unit/test_engine_judge.py` first (single file's shape,
   retired files, legacy cleanup, exit 2 writes nothing), then
   `engine/judge.py` (`FIDELITY_SCHEMA_VERSION`, the merged write,
   `_clear_outputs`). Verify: each new test watched red; suite green.
3. `tests/unit/test_engine_run.py` first (the notice and the run-level
   reads on `fidelity.json`), then `engine/run.py`. Verify: watched
   red; suite green.
4. `docs/fidelity-schema.md` from a real generated file;
   `tests/integration/test_fidelity_json_contract.py` first (field
   pins, doc⇄code sync, version history), registered in
   `CI_TEST_FILES` and ci.yml. Verify: each rule watched red for the
   right reason; suite green.
5. `tests/integration/test_engine_judge_contract.py` and
   `test_design_compare_workflow_contract.py` moved to the new file,
   asserting the same facts. Verify: suites green.
6. Full local CI list on Python 3.12; the sample dry-run pin
   byte-identical. Verify: green (Windows render-contract artifact
   trusted to CI per the standing rule).
7. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-17 (unblocked — DC-14 Done; blocks DC-32, feeds
DC-16 and DC-22); REQUIREMENTS
`.requirements/20261130T210832Z_m4c_fidelity_contract/REQUIREMENTS.md`
(F1–F8); parent spec §3 D (R-D5; R-D1/R-D2 records carried);
comments 12724, 12785; design doc section "M4c".

Scope boundaries: no report or `comment.md` (DC-16), no token-drift
field (M5, R-E1, additive), no workflow upload (DC-32), no change to
the map or measurement `schema: 2`, the `e2e/` predecessor untouched,
no output-line changes.

## Implementation notes (2026-11-30)

- Built as staged, TDD on `dc17-fidelity-contract` (base: origin/main
  after DC-13's merge): the judge's merged write (F1, F2, F3, F7),
  the run command's notice (F4), the schema document + contract suite
  + CI registration (F5, F6, F8), the integration consumers, then the
  design review's fixes. Six commits.
- The design review ran before any code: one blocker (AC-F1.3 wrongly
  listed "unusable record" among the exit-2 causes — M4a's owner
  decision keeps it advisory, exit 0), three concerns (the sync
  test's fixture matrix and doc⇄pin definition, M6b's
  progressive-acceptance cross-reference, four in-code statements of
  the old contract) and three suggestions, all folded in; the second
  pass verdict was "covers the task".
- The code review's blocker: the contract suite carried the
  `unusable` staleness state only in the doc-sync constants, never
  against a real run — renaming `problem` in the judge stayed green.
  The fixture gained canvas-c (junk manifest) and pins the unusable
  record's field set; the mutation now turns the measured-run pin
  red. Its concerns (the cleanup's success direction, the
  coverage-null pin, a doc-section completeness guard) and two
  wording fixes folded in the same commit.
- Ten hand mutations in total, each watched red: drop `coverage`,
  rename `staleness`, bump the constant without the doc, drop a doc
  row, per-browser names as `screens` keys, rename `problem`.
- Gotchas for the next fixture author: measured boxes (regions,
  page_box) are axis dicts, measured blocks are flat axis dicts, and
  a design navigation click item must not carry `host`/`path` keys at
  all (presence even as `null` makes it a read link).
- Suites on Python 3.12 (`py -3.12`): judge unit 524, run command 43
  (9 skipped), contract 16, judge contract + workflow contract 236
  (1 skipped); the full local CI list 2775 passed, 10 skipped, 10
  errors — the ten the known Windows render-contract env-var artifact
  ("Windows failures trust CI").
