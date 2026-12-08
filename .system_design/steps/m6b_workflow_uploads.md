---
id: m6b_workflow_uploads
depends_on:
  - m4b_report_comment
  - m4c_fidelity_contract
  - m6b_reusable_workflow
  - m7b_receiver_service
---

# M6b remainder: the workflow hands over the run's results (DC-32)

Goal: full R-G1. The reusable workflow uploads the report, the comment and
the data file under fixed names, nothing in the project's text becomes a
link in the bot comment, and CI proves the uploads equal a plain run.
Design: `docs/SYSTEM_DESIGN-design-compare.md`, section "M6b", "The
hand-over (DC-32)".

Atomic stages (each verifiable on its own):

1. Design doc and task REQUIREMENTS. Verify: `system-design-reviewer` has
   no open finding.
2. Link rule tests in `tests/unit/test_engine_report.py` first, then
   `engine/report.py`. Verify: watched red; suite green.
3. Workflow contract and cross-component name tests first, then the three
   upload steps. Verify: committed files clean; every mutation reported.
4. `tests/unit/test_compare_dry_run_outputs.py` first, then
   `scripts/compare_dry_run_outputs.py`; register in `ci.yml` and the CI
   contract. Verify: watched red; green.
5. Check job contract first, then `design-compare-dry-run-check` in
   `ci.yml`. Verify: green on the pull request.
6. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-32 (blockers DC-13, DC-16, DC-17 Done; blocks DC-25
and DC-33); follow-up DC-34 (tamper hardening); REQUIREMENTS
`.requirements/20261203T145014Z_m6b_workflow_uploads/REQUIREMENTS.md`.

Scope boundaries: no byte parity (DC-22), no receiver change, no token
section (DC-19).

## Implementation notes (2026-12-03)

- Built: the link rule (`_AUTOLINK` in `engine/report.py`); the engine step
  id and three upload steps; `scripts/compare_dry_run_outputs.py`; the
  `design-compare-dry-run-check` job; contract and name-agreement tests.
- The code review covered stages 2–5 as one pass, not one per stage. It
  found two gaps, both fixed with a failing test or a new mutation: a
  failed report comparison printed two identical-looking lines (the page is
  one very long line), and several rules of the check job had no mutation.
  It also tightened the date allowance: the field must still be present, in
  place and text.
- Hand mutation run on the link rule and the comparison script: 16 of 16
  caught.
- Known limit: the unit job has no Node or browsers, so the two-real-runs
  test and the "local run writes no `correlation.json`" assertion run only
  on a developer machine. In CI the check job proves the equality.
- Gotcha: killing a timed-out engine run on Windows can leave the sample's
  `http.server` holding port 8765, which fails the next real-run test.
- Gotcha: one real run of the sample takes about 50 s on this laptop and
  has exceeded 60 s under load; the two-runs test allows 300 s each.
