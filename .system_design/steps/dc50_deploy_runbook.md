---
id: dc50_deploy_runbook
depends_on:
  - dc50_deploy_workflow
---

# DC-50 (3) — runbook and CI wiring

`app/DEPLOY.md`: the button, the one-time least-privilege Google Cloud setup, red runs, rollback, and the manual path
and per-release notes rewritten. The two new test files join CI. Requirements R10, R11.

Test: `tests/integration/test_deploy_workflow_contract.py`, `tests/integration/test_e2e_design_compare_ci_contract.py`.

## Implementation notes (2026-12-31)

- `gcloud` follows a deploy through an operation outside the service, so the account also gets `roles/run.viewer` on
  the project (`run.operations.get`, read-only).
- Not proven anywhere before the owner's first press: the one-time setup, the image build on the runner, the sign-in,
  push and deploy.
