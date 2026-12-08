---
id: dc33_dev_test_campaign_stage1
depends_on:
  - m1b_first_project
  - m5_token_conformance
  - m6b_workflow_uploads
  - m6c_engine_ci_parity
  - m7b_receiver_service
---

# DC-33: the dev test campaign — stage 1 built and run; stages 2–4 prepared

Goal: prove the whole engine on a developer machine and in CI with failures
and seeded differences injected, and prepare the GitHub stages. A rehearsal,
not the gate (the gate needs the published commit). Design:
`docs/SYSTEM_DESIGN-design-compare.md`, section "DC-33". Requirements:
`.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md`.

Atomic stages (each verifiable on its own; tests first):

1. Design section, requirements, this file. Verify: `system-design-reviewer`
   has no open blocker; `python scripts/regenerate_step_index.py` exits 0.
2. Generator `pages` input (`tests/bundle_generator.py`). Verify:
   `tests/unit/test_bundle_generator.py` watched red, then green; the default
   build is identical once ids are masked.
3. Builder (R-1) with a ready-made export input and a command line. Verify:
   `tests/unit/test_campaign_project.py` watched red, then green.
4. App server with named modes (R-1b). Verify: its unit tests, red first.
5. Matched run (R-2). Verify: the campaign test, and red when the page is made
   to differ in a scratch copy.
6. Seeds and tolerance edges (R-3, R-4). Verify: the §4 table committed before
   the first seeded run; every row asserted exactly.
7. Refreshed export (R-5). Verify: changed page named, others not.
8. Broken inputs with the corruption table (R-6). Verify: each fails with one
   line, no `fidelity.json`, stale outputs gone; the table covers every
   public mutator and knob.
9. Injected failures, port, browser, outside fetch (R-7 to R-10). Verify: each
   case as written in the requirements; a green exit with no findings fails.
10. Repeatability, the date-injecting driver, the pinned file, the 31-screen run
    (R-11, R-12, R-14). Verify: 20 equal files; pin equal on this machine and CI.
11. Workflow, its contract check and both suite lists (R-15). Verify: the check
    passes on the file and fails on each planted mutation; one CI run of the
    suite; the temporary trigger removed.
12. Real project run, results file, run sheets, plan amendments, id checks,
    Jira comment, PR text, memories (R-13, R-16, R-17, R-18). Verify: the id
    tests; no repository file comes from the real project.
