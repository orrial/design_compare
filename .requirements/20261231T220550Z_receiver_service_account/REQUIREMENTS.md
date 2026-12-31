# DC-51 — the receiver runs as its own account

Jira: DC-51. Owner decisions taken on 2026-12-31 are marked **(owner)**.

## 1. As Is

Read from the live project `design-compare-receiver` (number 810375498693) on 2026-12-31.

- The public Cloud Run service `design-compare-receiver` (`europe-west1`) runs as the default compute account
  `810375498693-compute@developer.gserviceaccount.com`.
- That account holds `roles/editor` and `roles/secretmanager.secretAccessor` on the project. The three secrets
  (`dc-app-id`, `dc-webhook-secret`, `dc-private-key`) have no policy of their own.
- `github-deployer` holds `roles/iam.serviceAccountUser` on that account.
- The manual build (`gcloud builds submit`) runs as that account: it is the project's default build account, and all
  17 manual builds used it.
- Nothing else found that uses it: one Cloud Run service, no Cloud Run jobs, the Compute Engine API is off, the account
  has no user-made keys. Admin activity logs of the last 30 days show one call by it (a bucket creation). Data access
  logs are off, so the logs cannot show reads.

## 2. To Be

The receiver runs as `receiver-runtime@design-compare-receiver.iam.gserviceaccount.com`, which can read the service's
three secrets and nothing else. The default compute account can build images and no longer has Editor or secret access.

## 3. Requirements

- **R1 — own account.** A dedicated account `receiver-runtime` exists and has no role on the project.
- **R2 — three secrets.** It holds `roles/secretmanager.secretAccessor` on each of `dc-app-id`, `dc-webhook-secret` and
  `dc-private-key`, granted on the secret, and no other role anywhere.
- **R3 — the service runs as it.**
- **R4 — the button keeps it.** The workflow's deploy command names the account.
- **R5 — the deploy account acts as it only.** `github-deployer` holds `serviceAccountUser` on `receiver-runtime` and on
  no other account.
- **R6 — default account: builds only (owner).** It loses `roles/editor` and `roles/secretmanager.secretAccessor` and
  holds `roles/cloudbuild.builds.builder`, so the manual build keeps working.
- **R7 — no outage.** Order: add the new account and its grants; move the service; check it; only then remove rights.
- **R8 — runbook.** `app/DEPLOY.md` creates the account, gives the default account the builder role before the manual
  build, deploys with the new account, takes the default account's rights away only after the deploy, warns that older
  revisions cannot be rolled back to, and nowhere grants project-wide secret access. The contract test checks this.
- **R9 — proven live.** A button run is green, one real GitHub event is handled from start to finish, and a manual
  build succeeds. The button runs `main`, so before the merge it proves the rights, not the new flag; the flag is run by
  hand in the move (§7) and by the button on the first press after the merge.

Not in scope: protecting `main` (DC-7); a separate build account (owner chose not to); pinning secret versions; the
legacy `810375498693@cloudbuild.gserviceaccount.com` account.

## 4. Acceptance criteria

| Req | Accepted when |
|---|---|
| R1 | The project policy has no binding that names `receiver-runtime`. |
| R2 | Each of the three secret policies binds `receiver-runtime` as accessor. Runbook check fails on a missing or extra grant, and on a secret the deploy command sets that has no grant. |
| R3 | The serving revision's `serviceAccountName` is `receiver-runtime`. |
| R4 | The contract test fails when the workflow's deploy command lacks `--service-account` or names another account. |
| R5 | The default account's policy no longer names `github-deployer`; `receiver-runtime`'s policy does. Runbook check fails if the setup grants act-as on another account. |
| R6 | The project policy gives the default account exactly `roles/cloudbuild.builds.builder`. |
| R7 | The unsigned-request check answers `401` after the move and again after the rights are removed. A new instance, started after the removal, serves. |
| R8 | Runbook check fails if the account, a grant or a removal is missing or added, if a removal comes before the deploy, if the builder grant comes after the manual build, if a grant comes before its account or after the deploy, if a rights command names no project, if the first deployment does not fix the shell's project or replaces a policy, if the rollback list does not show each revision's account or the warning is gone, or if `secretAccessor` appears anywhere in the file other than a grant on one secret or the removal. |
| R9 | Green `deploy-receiver` run after the change; a GitHub delivery answered and its effect visible on GitHub; a manual build with status `SUCCESS`. |

## 5. Design

- **Grants on each secret, not on the project**: a new secret is then not readable by default.
- **No role for logging or image pull**: Cloud Run collects stdout itself and pulls the image as its service agent.
  To be proven on the live service in check V2 below (log lines from the new revision).
- **`--service-account` in the workflow** rather than relying on `gcloud` keeping the setting: a hand-changed account is
  put back by the next press.
- **Builder role for the default account** (owner): Google's ready-made role for builds. It can still write images and
  storage; after this change only a project owner can act as the account.

### Failure modes

| Failure | What happens / what to do |
|---|---|
| Grant not yet applied by Google when the service is moved | The deploy is refused or the new revision does not start; the old one keeps serving. Wait and retry. |
| Rollback to a revision made before the move | Its instances cannot read the secrets and do not start. Roll back only to later revisions; for older code, deploy the old image again with its `DC_ENGINE_SHA`, then `update-traffic --to-latest`. |
| Something unknown needed Editor | It fails with a permission error. Grant that one role; do not restore Editor. |
| Button pressed on a commit without `--service-account` | `gcloud` keeps the account the service has. |
| A check run right after a removal passes on the old rights | Wait 10 minutes (Google applies changes in about 2, sometimes 7 or more) and start a new instance before judging. |

## 6. Testing plan

- **L2** `tests/integration/test_deploy_workflow_contract.py`: deploy command names the account; runbook section for
  first deployment creates it, grants exactly, removes exactly, in a safe order; every rule has a mutation.
- **L3** same file: the rehearsal still passes (Linux; run in WSL).
- **Live** (operator checks, in this order):
  - V1 secret policies and project policy read back (R1, R2);
  - V2 after the move: the revision with 100% of traffic runs as `receiver-runtime`, `401`, start-up log lines (R3, R7);
  - V3 10 minutes after the removal: button run on `main`, which starts a new instance (R5, R7, R9);
  - V4 a real GitHub event, and the project and account policies read back (R5, R6, R9);
  - V5 manual build (R6, R9).

## 7. Implementation plan

1. Contract test for the workflow, watch it fail, add `--service-account`.
2. Contract test for the runbook, watch it fail, rewrite `app/DEPLOY.md`. The new commands use shell variables; the test
   reads a remaining `<placeholder>` as plain text, or it would cut the deploy command apart.
3. Cloud changes, below.
4. Step file notes, pull request, Jira comment. After the merge: press the button once and check the serving account.

### One-time move of the live service (run once)

Every command names the project: the `gcloud` default on the operator's machine is another one.

```
P=design-compare-receiver
NEW=receiver-runtime@design-compare-receiver.iam.gserviceaccount.com
OLD=810375498693-compute@developer.gserviceaccount.com
DEPLOYER=github-deployer@design-compare-receiver.iam.gserviceaccount.com

# 1. Add. Nothing is taken away yet.
gcloud iam service-accounts create receiver-runtime --project $P
for s in dc-app-id dc-webhook-secret dc-private-key; do
  gcloud secrets add-iam-policy-binding $s --project $P --role=roles/secretmanager.secretAccessor --member=serviceAccount:$NEW
done
gcloud iam service-accounts add-iam-policy-binding $NEW --project $P --role=roles/iam.serviceAccountUser --member=serviceAccount:$DEPLOYER
gcloud projects add-iam-policy-binding $P --role=roles/cloudbuild.builds.builder --member=serviceAccount:$OLD --condition=None

# 2. Move: the workflow's own deploy command, with the image and engine version that are live.
gcloud run deploy design-compare-receiver --project $P --region europe-west1 --image <live image> \
  --service-account $NEW --update-env-vars DC_ENGINE_REPOSITORY=orrial/design_compare,DC_ENGINE_SHA=<live sha> --quiet

# 3. Stop unless V2 passes.

# 4. Remove the three old rights.
gcloud projects remove-iam-policy-binding $P --role=roles/editor --member=serviceAccount:$OLD --condition=None
gcloud projects remove-iam-policy-binding $P --role=roles/secretmanager.secretAccessor --member=serviceAccount:$OLD --condition=None
gcloud iam service-accounts remove-iam-policy-binding $OLD --project $P --role=roles/iam.serviceAccountUser --member=serviceAccount:$DEPLOYER

# 5. Wait 10 minutes, then V3, V4, V5.
```

**Undo.** Before step 4: `gcloud run services update-traffic design-compare-receiver --project $P --region europe-west1
--to-revisions=design-compare-receiver-00017-st8=100`, and `--to-latest` again before a retry. After step 4: fix the new
account's grants rather than going back. If going back is unavoidable, add all three removed rights again, wait, then
deploy with `--service-account $OLD` and check the traffic.
