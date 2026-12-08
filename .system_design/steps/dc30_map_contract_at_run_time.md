---
id: dc30_map_contract_at_run_time
depends_on:
  - m3a_map_schema2
  - m3c_judge_plain_adaptation
  - m6b_reusable_workflow
---

# DC-30: the whole screen-map contract on every real run

Goal: a project's own map, checked against its own route manifest,
persona list and design bundles, fails the run before anything is
measured or judged, giving the count of its problems and the first 20;
the rules exist once.

Atomic stages (each verifiable on its own):

1. Design doc M3d, the task REQUIREMENTS and this step. Verify:
   `system-design-reviewer` has no open finding.
2. Move the contract's rules into `engine/judge.py`
   (`check_map_contract`), point the contract test at them, move the
   pins to `test_engine_judge_contract.py`. Verify: the existing 120
   cases and the sample-map check stay green with no change of text.
3. R10 (the `screen N (<title>):` heading) and R11 (element types of
   `prepare` and `fonts_required`), each tests first. Verify: watched
   red, then green.
4. `validate_project(config)`, its file readers and the bounded message
   (E-8), tests first. Verify: unit cases for each rule at run time, each
   file fault, the multi-problem message, the cap and the two-canvas
   union.
5. Migrate the synthetic fixtures (`_make_project`, `project()`, other
   `run.main` / `judge.main` callers) to contract-sound projects. Verify:
   their suites stay green before the wiring.
6. `judge.main` calls it, tests first. Verify: exit 2, no earlier report,
   validation before measurements are read; sample bytes unchanged.
7. `run.run` calls it before the app starts, tests first. Verify: app
   never spawned, no earlier report, sample output pinned.
8. Run-time contract table and a watched mutation. Verify: the same
   breakages through `validate_project` on a copy of the sample project.
9. CI registration (if a new test file) and the full CI Python list.

## Implementation notes (2026-12-06)

Built as designed in M3d. Code: `engine/judge.py` (`check_map_contract`,
`validate_project`, the `_contract_*` rules), one call each in `judge.main`
and `engine/run.py`. Tests: `tests/unit/test_engine_map_contract.py` (new,
registered in CI), the contract table now runs twice (directly and through a
real project), the synthetic project fixtures of the run and judge suites made
contract-sound.

Order differed from the plan in one place: the wiring tests (stages 6, 7) were
written and watched red after the run suite's fixture was migrated and before
the wiring, then the judge suite's fixtures were migrated from the failures the
wiring caused (stage 5 split in two).

What the reviews changed:

- Design review 1: fixtures and a second consumer of the test's private names
  were missing from the plan; the "inputs cannot change between the two calls"
  reason was false (the app is the pull request's code and runs in the project
  folder), so the second call is stated as the check of what the judge reads.
- Design review 2: message cap and wording, the screen heading, element types
  of `prepare` / `fonts_required`, a compatibility note, pins moved next to
  their consumer.
- Code review: a very deeply nested `state` could raise `RecursionError` out
  of the contract (now guarded and tested); message building split out so the
  junk sweep covers it; a named test that a difference still exits 0.

Mutations watched red: the heading, the element-type rule, a route check, a
switch spelling, the "any problem raises" line, the stack-limit guard; the
real-run table catches a removed rule and the direct table catches another.

Verification: full CI Python list locally on Windows / Python 3.10: failing
set identical to main's (56 failed, 10 errors: property-test library, ruff
version and receiver-dependency problems of this machine), 3254 passed.
The receiver suites need `cryptography` and did not run here.

Not built, on purpose: no off switch for the check; selectors are not
syntax-checked; no cap on the number of regions; `load_map` and the measuring
plan keep their own, smaller guards. Flagged for the owner: the run command
exits 1 where the ticket says "exit 2" (the judge exits 2); the judge file
grew by about 450 lines instead of a new module; the judge's command line now
always reads the design bundles.
