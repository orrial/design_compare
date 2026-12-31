---
id: dc50_deploy_workflow
depends_on:
  - dc50_deploy_checks
---

# DC-50 (2) — the `deploy-receiver` workflow

`.github/workflows/deploy-receiver.yml`: started by hand, one job: guard, build, sign in without a stored key, push,
deploy with the matching engine version, move traffic, check. Requirements R1, R4–R6, R9, R13.

Test: `tests/integration/test_deploy_workflow_contract.py` (rules with mutations, and a rehearsal with stand-ins).

## Implementation notes (2026-12-31)

- The contract compares each shell step line for line. Rules that only looked for a command let `|| true` on the live
  check, `set +e` or an extra printing command through with everything green.
- The rehearsal runs on Linux only (CI); on Windows it is skipped. Its stand-ins must answer in GitHub's real shape:
  a missing `path` made it unable to pass, unseen on Windows. Locally: run the file inside WSL.
- `run:` without `shell: bash` has no `pipefail`, so the workflow sets it for every step.
