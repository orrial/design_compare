---
id: m4a_status_staleness
depends_on:
  - m3c_judge_plain_adaptation
  - m6a_config_schema
  - m6b_reusable_workflow
---

# M4a: convergence status + export staleness (DC-15)

Goal: every judge run records a convergence status per screen (R-D1)
and each canvas's export age and changed pages, read from its recorded
refresh manifest (R-D2), and prints the staleness on every run. All of
it is advisory: nothing here changes an exit code.

Atomic stages (each verifiable on its own):

1. Design doc M4a section and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. `tests/unit/test_engine_config.py` first, then the record's place in
   `engine/config.py` (`refresh-manifests/<canvas>.json`). Verify: the
   new tests watched red, suite green.
3. `TestConvergence` in `tests/unit/test_engine_judge.py` first, then
   `convergence` and `as_of` in the judge's summary. Verify: each
   status watched red; suite green.
4. `TestStaleness` in the same suite first, then the `staleness`
   records in the judge. Verify: missing, recorded, refreshed,
   unusable and the broken bundle each watched red.
5. The staleness lines, the injected date and the judge's command line
   in `tests/unit/test_engine_judge.py` first, then in the judge.
   Verify: the line tests watched red.
6. `tests/unit/test_engine_run.py` first, then the pass-through and
   `today` in `engine/run.py`; the M6b pins and the dry-run pin
   updated. Verify: suite green, the pin the same bytes on any day.
7. The refresh-flow contract test in
   `tests/integration/test_engine_judge_contract.py`; the hand
   mutation checks; the full CI list on Python 3.12.
8. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-15 (blocked by DC-14, Done; feeds DC-16 and
DC-17, which the board does not link); REQUIREMENTS
`.requirements/20261129T152306Z_m4a_status_staleness/REQUIREMENTS.md`
(F1–F6); parent spec §3 D (R-D1, R-D2); design doc section "M4a".

Scope boundaries: no report or `comment.md` (DC-16), no single
`fidelity.json` (DC-17), no per-screen "design refreshed" flag (DC-16,
after DC-13's title decision), no change to `ingest record` or
`ingest check`, no record in the sample project.

## Implementation notes (2026-11-30)

- Built as staged, TDD: the record's place (F2), convergence and
  `as_of` (F1), staleness records (F3), staleness lines and the
  judge's command line (F4), the run command's pass-through and
  `today` threading with the updated pins (F5), the refresh-flow
  contract test (L2). Six commits on `dc15-status-staleness`.
- The design review ran before any code: no blockers, ten findings
  (seven concerns, three suggestions), all folded into the
  REQUIREMENTS and the design doc first, then confirmed addressed in a
  second pass.
- Seven hand mutation checks, each turned a named test red: the fold
  ranking inverted, the state dropped from a status entry, the age
  counted backwards, the record read from inside the export folder,
  the `schema_version` check skipped, the summary written before the
  staleness, the judge's lines collapsed back into one.
- Gotchas: `ingest record` writes only into an existing folder, so a
  project adopting the convention carries `refresh-manifests/` in its
  tree (the M1 writer stays unchanged by decision); the run-command
  test stand-ins for `judge.main` needed the new `today` keyword; the
  dry-run pin gained exactly one deterministic line.
- Full CI suite list locally on Python 3.12: 2527 passed, 8 skipped,
  10 errors — all ten the known Windows-only render-contract
  env-var-length artifact, green on CI ("Windows failures trust CI").
