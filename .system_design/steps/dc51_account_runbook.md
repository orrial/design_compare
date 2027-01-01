---
id: dc51_account_runbook
depends_on:
  - dc50_deploy_runbook
  - dc51_deploy_names_account
---

# DC-51 (2) — runbook for the accounts and their rights

`app/DEPLOY.md`: create the account, grant it the three secrets, deploy with it, then take the default account's rights
away. The contract test checks those commands. Requirement R8.

Test: `tests/integration/test_deploy_workflow_contract.py`.

## Implementation notes (2026-12-31)

- A rollback pins traffic: a redeploy of an old image gets none until `update-traffic --to-latest`.
- The older first-deployment steps name no project, so the section sets `CLOUDSDK_CORE_PROJECT` first.
- The runbook check reads `<placeholder>` as plain text; otherwise it cuts a command apart.
- Steps were not renumbered: older documents cite them by number.
