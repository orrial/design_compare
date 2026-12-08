# REQUIREMENTS — DC-40: drop the fixture-dependent suites from the public repo

Ticket: https://olyaromanyuk.atlassian.net/browse/DC-40
Owner decision (2026-12-08): drop the test from the public repo.

## 1. As Is

The public repo's `unit-and-contract-tests` CI job is red on `main` since the
release flip `38d25b5`. Two distinct breakages, both "committed test, missing
fixture":

1. `tests/integration/test_e2e_design_compare_render_contract.py` reads
   `design/console/support.js` at module collection (plus three committed
   inputs). The `design/` folder is not in the public repo → collection
   error → whole job red. CI run 48164125227 on `38d25b5` fails this way;
   the pre-flip run on `26c408c` was green.
2. `test_the_judges_expected_projects_are_the_playwright_projects` (inside
   `tests/integration/test_e2e_design_compare_ci_contract.py`, line ~344)
   reads `e2e/playwright.config.ts`, also not in the public repo → test
   failure once breakage 1 is fixed.

The `design/` pages (the first project's real design) are deliberately not
carried here; the owner chose dropping the fixture-dependent suites over
committing the fixtures (privacy) or skipping (forbidden by the DC-22
skip-scan contract without an amendment).

## 2. To Be

- The render-contract suite file is deleted from the public repo; the
  version-pin discipline it carried lives in the full uml_tool checkout.
- The CI workflow's explicit pytest list and the ci-contract suite's
  `CI_TEST_FILES` tuple no longer name the deleted file (both directions of
  `check_ci` keep them in sync).
- The playwright-projects test (breakage 2) is deleted by the same principle;
  the judge's `EXPECTED_PROJECTS` remains, pinned in the full checkout.
- Comments and the design doc no longer name the deleted tests as enforcers.
- The `unit-and-contract-tests` job collects cleanly and passes on the
  public repo.

## 3. Requirements

1. **R1 — Delete the render-contract suite.**
   `tests/integration/test_e2e_design_compare_render_contract.py` is removed.
2. **R2 — CI list stays truthful.** `.github/workflows/ci.yml` drops the
   deleted file from the pytest step; `CI_TEST_FILES` in
   `tests/integration/test_e2e_design_compare_ci_contract.py` drops the
   matching entry.
3. **R3 — Drop the playwright-projects pin.** The
   `test_the_judges_expected_projects_are_the_playwright_projects` function is
   removed from the ci-contract suite (reads an untracked fixture; same class
   as R1, extension of the owner's decision — flagged in PR and Jira).
4. **R4 — No stale enforcer references.** `e2e/helpers/design_render.ts`
   comments (lines ~35, ~43) and the design doc passage naming
   `test_e2e_design_compare_render_contract.py` as the pins' location
   (`docs/SYSTEM_DESIGN-design-compare.md` ~line 3312) are amended; the
   historical uml_tool excerpt `docs/ci-design-compare-job.md` and the step
   notes are NOT touched (they record history, not the current tree).
5. **R5 — Nothing else changes.** No engine code, no other tests, no docs
   beyond R4.

## 4. Acceptance Criteria

- **AC-1 (R1, R2):** `pytest --collect-only` over the exact CI pytest list
  exits 0 with no collection errors (before the change it errors on the
  deleted file).
- **AC-2 (R3):** the ci-contract suite passes locally with the
  playwright-projects test gone; `check_ci` still validates both directions
  (workflow list ⇄ `CI_TEST_FILES`).
- **AC-3 (R4):** `grep test_e2e_design_compare_render_contract` over tracked
  files returns only the historical records (step notes,
  `docs/ci-design-compare-job.md`).
- **AC-4 (R5):** `git diff --name-only` shows exactly:
  deleted render-contract test, `ci.yml`, ci-contract suite,
  `e2e/helpers/design_render.ts`, design doc, plus the new requirements doc.

## 5. Testing Plan

- **Reproduce first:** `pytest --collect-only
  tests/integration/test_e2e_design_compare_render_contract.py` errors with
  FileNotFoundError (matches CI).
- **After the change:** the same `--collect-only` over the full CI list is
  the acceptance test (AC-1); run the ci-contract suite and the workflow
  contract suite locally (AC-2). Never parallel-pytest on this box; local
  failures on the full suite trust CI (standing rule).
- **CI:** the PR's `unit-and-contract-tests` job must be green — the first
  green run since the flip.

## 6. Implementation Plan

1. Delete `tests/integration/test_e2e_design_compare_render_contract.py`.
   Verify: AC-1 (with R2 done).
2. Remove line from `ci.yml` pytest step and the `CI_TEST_FILES` entry.
   Verify: AC-1, AC-2.
3. Delete the playwright-projects test function.
   Verify: AC-2.
4. Amend `design_render.ts` comments and the design doc passage (R4).
   Verify: AC-3.
5. Commit, push, PR; Jira comment on DC-40 documenting the R3 extension.
   Verify: CI green.
