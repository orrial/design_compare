---
id: dc51_move_live_service
depends_on:
  - dc51_account_runbook
---

# DC-51 (3) — move the live service and remove the old rights

The one-time change to the Google Cloud project, in the order of the requirements: add, move, check, remove.
Requirements R1–R3, R5–R7, R9.

Test: the live checks V1–V5 in `.requirements/20261231T220550Z_receiver_service_account/REQUIREMENTS.md`.

## Implementation notes (2026-12-31, times UTC)

- 22:21 moved: revision `00018-tbs` served as `receiver-runtime`; start-up line logged; unsigned request answered `401`.
- 22:24:53 removed Editor, project-wide secret access and the deploy account's act-as on the default account.
- 22:32–22:34 a real pull request event went through: comparison started, passed, comment updated.
- 22:35 `deploy-receiver` run 53049364337 green (new revision `00019-dj2`, same account).
- 22:35 manual build succeeded as the default account; its test image was deleted.
