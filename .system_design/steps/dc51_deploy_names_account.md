---
id: dc51_deploy_names_account
depends_on:
  - dc50_deploy_workflow
---

# DC-51 (1) — the button deploys the receiver as its own account

`.github/workflows/deploy-receiver.yml`: the deploy command names `receiver-runtime` with `--service-account`.
Requirement R4.

Test: `tests/integration/test_deploy_workflow_contract.py`.

## Implementation notes (2026-12-31)

- The same deploy command, run by hand with the live image, moved the service, so the flag is proven to work. The
  workflow itself runs it first at the first button press after the merge.
