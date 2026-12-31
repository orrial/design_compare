# DC-50 — deploy the receiver with one button

Jira: DC-50. Owner decisions taken on 2026-12-31 are marked **(owner)**.

## 1. As Is

- A merged receiver change is live only after a manual deploy: build with `app/cloudbuild.yaml`, `gcloud run deploy`, then
  `gcloud run services update-traffic --to-latest`. The image tag is picked by hand (`v10` live).
- Service: `design-compare-receiver`, project `design-compare-receiver` (number 810375498693), region `europe-west1`,
  public invoker (`allUsers`), runtime account `810375498693-compute@developer.gserviceaccount.com`.
- The engine version new installs get (`DC_ENGINE_SHA`) is changed by hand. It is `7b793db` (2026-12-09).
- That engine crashes on the file layout the current welcome pull request writes (DC-49): `snapshot_verdict_inputs`
  raises `FileExistsError` when `map_path` is inside `design_export_path`. Reproduced on 2026-12-31; `main` is fixed.
- `main` is not protected. No workflow signs in to any cloud.

## 2. To Be

An operator presses **Run workflow** on `deploy-receiver` in the Actions tab. The tested tip of `main` goes live, new
installs get the matching engine, and the run is green only if that is really so.

## 3. Requirements

- **R1 — one button.** The workflow is started by hand and asks for nothing.
- **R2 — tip of `main` only.** It deploys only the commit that is the tip of `main` when the run starts.
- **R3 — tested code only (owner).** The `ci` run of that exact commit on `main` has completed with success.
- **R4 — no stored key.** Sign-in to Google Cloud uses Workload Identity Federation. Google accepts only a token
  from this repository, for this workflow file, on `main`.
- **R5 — image named after the commit.** The image is built from the checked-out commit and tagged with its full SHA.
  The build runs before the sign-in step, so no credential file is in the build folder. It is built on the GitHub
  runner, not by Cloud Build **(owner)**.
- **R6 — only three things change.** The deploy sets the image, `DC_ENGINE_REPOSITORY` (= this repository) and
  `DC_ENGINE_SHA` (= the deployed commit) **(owner: the engine version moves with every deploy)**. Other settings and
  secrets stay.
- **R7 — all traffic, proven.** The run fails unless the latest revision is ready, runs this image, carries this
  engine repository and version and takes 100% of the traffic.
- **R8 — live check.** The run fails unless an unsigned `POST /webhook` to the live service answers `401`.
- **R9 — one deploy at a time.** A running deploy is never cancelled by a second press.
- **R10 — runbook.** `app/DEPLOY.md` describes the button, the one-time Google Cloud setup, what a red run means, how
  to roll back, and no longer asks for a hand-made engine bump. It says the old manual deploy step is for first
  creation, and that any manual deploy must set `DC_ENGINE_SHA` to the commit it built.
- **R11 — least-privilege setup.** The setup in the runbook enables the four APIs federation needs (`iam`,
  `iamcredentials`, `sts`, `cloudresourcemanager`), creates the pool, provider and account `github-deployer`, and grants
  exactly: `run.developer` on the service; `run.viewer` on the project (to follow the deploy operation);
  `iam.serviceAccountUser` on the runtime account only; `artifactregistry.writer` on the `design-compare` repository;
  `iam.workloadIdentityUser` on `github-deployer` for this repository's id. The provider maps `google.subject`,
  `repository_id`, `repository_owner_id`, `ref` and `workflow_ref`.
- **R12 — public logs stay clean.** The repository and its run logs are public. Neither the workflow nor the script
  prints the service description or the value of any setting; a failed check names what is wrong.
- **R13 — workflow safety.** Third-party actions are pinned by commit SHA; the job has a time limit; its permissions
  are exactly `contents: read`, `actions: read`, `id-token: write`; `run` steps use `bash` with `pipefail`; every
  `gcloud run` command names `--project` and `--region`; no step can be skipped or allowed to fail.

Not in scope: automatic rollback; moving the engine version of existing installations (it is pinned in their own
repository); creating the service from nothing; changing the runtime service account; approval gates; `app/manifest.json`.

## 4. Acceptance criteria

| Req | Accepted when |
|---|---|
| R1 | The only trigger is `workflow_dispatch`, with no inputs. |
| R2 | A run on another ref, or on an older commit of `main` (including a re-run of an old run), fails before anything is built, and says why. |
| R3 | The runs looked at are those of `ci.yml` for this commit, branch `main`, event `push`. No such run, a running one, a failed or a cancelled one: the run fails before anything is built, naming which. A success from a pull request or tag run does not count. |
| R4 | No `secrets.*` reference in the workflow. Only this job has `id-token: write`. The setup commands' attribute condition requires (`&&`) the repository id, owner id, `refs/heads/main` and this workflow file. |
| R5 | The image reference is `europe-west1-docker.pkg.dev/design-compare-receiver/design-compare/design-compare-receiver:<sha>`; the build step comes before the sign-in step. |
| R6 | The deploy command uses `--update-env-vars` with exactly those two names; its only options are `--project`, `--region`, `--image`, `--update-env-vars` and `--quiet`. |
| R7 | Traffic is moved with `update-traffic --to-latest`; a service description with a wrong image, engine repository or version, an unready revision or a share below 100 fails the run. |
| R8 | `401` passes; any other answer, or no answer, fails after a bounded number of tries. |
| R9 | Concurrency group `deploy-receiver` with `cancel-in-progress: false`. |
| R10 | The runbook has the button, the setup, the red-run and rollback steps (including existing installs that took a bad engine version), and the rewritten manual-path and per-release notes. |
| R11 | Each API, role and the place it is granted appears in the runbook's commands, and no other role is granted. Pool, provider and account names match the workflow's. |
| R12 | A fake secret placed in the service description given to the script appears in no output; the workflow prints no `describe` result. |
| R13 | Contract test rules, each with a mutation that breaks it. |

## 5. Design (summary)

Steps of the single job: check out → guard (R2, R3) → build → sign in → push → deploy and move traffic → check the
service (R7) → check the live webhook (R8). Every check is a subcommand of `scripts/deploy_checks.py` (standard library
only): `may-deploy`, `serving`, `rejects-unsigned`. The reasons for each choice are in the design document, section
"DC-50".

### Failure modes

| Failure | What happens |
|---|---|
| Wrong or missing pool, provider or condition (or not yet propagated, up to 5 minutes) | The sign-in step fails; nothing changed. |
| A missing role or account binding | A later step fails. If that is the deploy or after it, check what is serving. |
| GitHub API unreachable | The guard step fails; nothing changed. |
| New revision does not start | `gcloud run deploy` fails; the old revision keeps serving. |
| A check fails after traffic moved | The run is red and the new version **is live**; the operator rolls back by hand. |
| A bad engine version went live | Rolling back fixes new installs only. Welcome pull requests made meanwhile keep the bad `uses: …@<sha>` line; change it in each affected repository. |
| Traffic was pinned by a rollback | The next press moves it to the newest revision again. |
| Commit merged during a run | The run finishes with its own commit; press again for the newer one. |
| Third press while one runs and one waits | GitHub drops the waiting run in favour of the newest. |

## 6. Testing plan

- **L1** `tests/unit/test_deploy_checks.py`: every accept and refuse case of the three checks, over every GitHub run
  status and conclusion; no setting value in any message (R12); command-line exit codes.
- **L2** `tests/integration/test_deploy_workflow_contract.py`: the parsed workflow satisfies R1–R9 and R13 (guard
  first) and prints no `describe` result (R12); each rule has a mutation that breaks it; the runbook's setup
  names and roles satisfy R11.
- **L3** same file: `rejects-unsigned` against the real receiver server; a rehearsal that runs the workflow's shell
  steps with stand-in `gh`, `docker` and `gcloud` (Linux only).
- **Not testable before merge:** the real run against Google Cloud. A workflow with `workflow_dispatch` can be started
  only once it is on `main`, and the one-time setup is the operator's.

## 7. Implementation plan

1. `may-deploy` in `scripts/deploy_checks.py`, tests first.
2. `serving`, tests first.
3. `rejects-unsigned`, tests first, including against the real receiver.
4. `.github/workflows/deploy-receiver.yml`, contract test and rehearsal first.
5. `app/DEPLOY.md`, CI suite list (`ci.yml` and `CI_TEST_FILES`), step notes.
