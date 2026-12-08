---
id: m6b_reusable_workflow
depends_on:
  - m6a_config_schema
---

# M6b: reusable workflow + caller template (DC-21)

Goal: a project's pull request gets the pinned engine run against it
without the project holding engine code or secrets (R-G1, R-G2): a
reusable workflow, the engine's config-driven run command, the caller
template and config skeleton the receiver will install, and the contract
tests that hold their safety rules.

Atomic stages (each verifiable on its own):

1. Design doc M6b section and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. `tests/unit/test_engine_run.py` first, then `engine/run.py` (config →
   start app → stages → check → stop); `run.py` joins the swept engine
   modules. Verify: each failure case watched red; suite green.
3. Runnable sample app under `engine/samples/app/` and the sample's start
   command. Verify: every mapped route is served with its app-side
   selectors; `engine/run.py engine/samples` exits 0.
4. `tests/integration/test_design_compare_workflow_contract.py` first,
   then the reusable workflow, caller template and config skeleton.
   Verify: committed files clean; every mutation reported.
5. `design-compare-dry-run` job and both suites in `ci.yml` and the CI
   contract. Verify: CI contract green; the real dry run green on the
   pull request.
6. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-21 (was blocked by DC-20, merged 2026-11-27 as
PR #8; blocks DC-22 M6c and DC-24 M7b); REQUIREMENTS
`.requirements/20261127T194324Z_m6b_reusable_workflow/REQUIREMENTS.md`;
parent spec §3 G (R-G1, R-G2), §3 F (R-F2), consumed by §3 H.

Scope boundaries: no receiver (DC-24), no engine CI rebuild or byte
parity (DC-22), no measuring or reporting stage (DC-13/14/16/17).

## Implementation notes (2026-11-28)

- Built as staged: `engine/run.py`, the sample app, the reusable workflow,
  the caller template, the config skeleton, the contract suite and the CI
  dry-run job.
- Added after DC-14 merged mid-task (ticket comment 12717): the judge runs
  as the last stage of `run.py`, which now requires `--measure-dir` and
  `--out-dir`. Nothing measures yet, so it reports no measurements.
- The sample command in stages 2-3 now also takes the two folder flags.
- The first CI run found the stop returning while the server still held
  its port: on Linux the shell's child outlives the shell by a moment, so
  the stop now waits for the process group.
- Verified locally on Windows and Linux. GitHub-side behaviour (call
  syntax, `job.workflow_*`, `cache-mode`, `python3` on the runner) is
  provable only by the real dry run on the pull request.
- Gotchas: on Windows `shell=True` already adds `cmd.exe /c "..."`, so
  quote a whole command line only when it holds quoted words; a server
  that a Windows start command leaves in the background cannot be found
  and stopped; `http.server` answers a folder without a page with a 200
  listing, so the route test compares bytes.
