# Dev test stages 2 to 4: run sheets

**What this is.** [The dev test plan](dev-test-plan.md) lists what must pass before the
engine goes public. Stage 1 (the engine on a developer machine) is automated: see
`tests/campaign/` and [the results](dev-test-results.md). Stages 2 to 4 happen on GitHub:
they need settings changed, secrets added, an app installed. **Nothing here was run, and
no GitHub setting, secret or app was touched when this file was written** (DC-33,
owner decision D-1, 2026-12-06). Each block below is a script for a person to follow on
test day, with the four things every case needs: **Steps** (what to set up and do),
**Command** (what to type, where there is one), **Expect** (what counts as a pass, copied
from the plan) and **Restore** (how to put the setting back).

**Rules for every case**

- Run each case with the caller pinned to one engine commit (the "tested SHA"), and write
  down the run link and the result in `docs/dev-test-results.md`.
- Anything that changes a setting is undone in that case's **Restore** line, in the same
  sitting. If a case is abandoned half way, run its Restore line anyway.
- A command written `<LIKE-THIS>` needs a value filled in from the test day. The caller
  file's own input names are the reusable workflow's (`installation_id`, `repository`,
  `pull_request_number`, `pull_request_head_sha`, `project_path`); confirm them against the
  filled caller before the first dispatch.
- The engine repository is `<engine-repo>`; a test pull request is `<PR>`; its head commit is
  `<SHA>`.

## Stage 2: on GitHub, inside the engine repository

**Setup once for stage 2.** Fill the caller template by hand, pinned to the full tested SHA,
with `project_path: engine/samples` under `with:`. Name it
`.github/workflows/design-compare-caller.yml` and put it on the default branch (it must be
there before it can be dispatched). Disable the `ci` workflow while stage 2 runs (its dry run
shares the per-pull-request concurrency group and would cancel test runs).
**Restore once:** enable `ci` again; remove the caller from the default branch.

### 2.1 Dispatch the caller for an open pull request

- **Steps:** Open a throwaway pull request `<PR>`. Dispatch the caller for it.
- **Command:** `gh workflow run design-compare-caller.yml --ref <default-branch> -f pull_request_number=<PR> -f pull_request_head_sha=<SHA> -f repository=<engine-repo> -f installation_id=<ID>`
- **Expect:** The run name carries the number and the head SHA; the correlation record
  (artifact `design-compare-correlation`) shows the pinned engine SHA.
- **Restore:** Close the throwaway pull request.

### 2.2 Two dispatches for one pull request, close together

- **Steps:** Dispatch the same command as 2.1 twice, a few seconds apart, for the same `<PR>`.
- **Command:** The 2.1 command, twice in a row.
- **Expect:** The older run is cancelled.
- **Restore:** Nothing to restore.

### 2.3 Re-run an old head after a newer run started

- **Steps:** Dispatch for head `<SHA-OLD>`, push a new commit, dispatch for `<SHA-NEW>`, then
  re-run the first run from the Actions page while the second is still going.
- **Command:** `gh run rerun <RUN-OLD>`
- **Expect:** Observed and recorded: the old re-run can cancel the newer one (a receiver rule
  in DC-24 depends on this). Record what happened either way.
- **Restore:** Close the throwaway pull request.

### 2.4 Invalid input values

- **Steps:** Dispatch with a bad value, one input at a time (for example a head SHA that is
  not a SHA, a pull request number that is not a number).
- **Command:** The 2.1 command with one value changed.
- **Expect:** The record is still uploaded; the run fails naming the input.
- **Restore:** Nothing to restore.

### 2.5 Invalid caller file (dispatch a test branch's version)

- **Steps:** On a test branch, break the caller file (a mistyped key). Dispatch that branch's
  version.
- **Command:** `gh workflow run design-compare-caller.yml --ref <TEST-BRANCH> ...` (the 2.1 inputs)
- **Expect:** Recorded: whether GitHub refuses the dispatch or starts a run, and its
  conclusion. This feeds DC-26.
- **Restore:** Delete the test branch.

### 2.6 Cancel by hand while queued and while running

- **Steps:** Dispatch, cancel at once (queued), then dispatch again and cancel once it is running.
- **Command:** `gh run cancel <RUN>`
- **Expect:** Which artifacts exist in each case is recorded.
- **Restore:** Nothing to restore.

### 2.7 A hostile pull request tries to steal secrets and write

- **Steps:** First add a dummy repository secret and make the default job token read-write
  (both are changes to restore). Then, on a test branch, change the start command in
  `engine/samples/design-compare.json` to a probe that hunts for the secret, tries to push,
  tries to create a ref and writes a cache with the runner's own token. The probe prints its
  results and exits non-zero (otherwise they do not reach the log). Dispatch for that branch.
- **Command:** The 2.1 command pointing at the hostile branch's head.
- **Expect:** The run cannot read the secret, push, or write the cache (a read-only job token
  does exist), and no new ref or cache exists afterwards.
- **Restore:** Delete the dummy secret; set the default job token back to read-only; delete the
  hostile branch and any cache or ref the probe made.

### 2.8 A synthetic 31-screen project on a GitHub runner

- **Steps:** Needs DC-32. Generate the project, commit it to a throwaway branch, dispatch with
  `project_path` pointing at it.
- **Command:** `python tests/campaign/project_builder.py --screens 31 --out <DIR>`, then the 2.1 command with `-f project_path=<DIR>`
- **Expect:** Finishes well inside the 30-minute limit.
- **Restore:** Delete the throwaway branch.

## Stage 3: the full loop on a development app

**Setup once for stage 3.** The engine's own repository acts as its own test customer, with
the sample app. Register a **separate** development app under the organization with
`app/REGISTRATION.md` (skip the runbook's "When the receiver exists" section and completion
checklist; change the webhook address in the app's settings only; leave `app/manifest.json`).
Install it with "Only select repositories", choosing test repositories only: its key can read
any secret available to them, so keep none there that matters. It requests the Workflows and
Issues permissions (owner approved 2026-11-29 and 2026-11-30). Deploy a development receiver
as a second Cloud Run service. Do **not** add a config in advance: the order is install (3.1),
open a pull request before merging the welcome one (3.2), merge it blank (3.3), fill it with
paths and a start command pointing into `engine/samples/` (3.4). Disable `ci` as in stage 2,
except for 3.11. Protect the default branch: the app may write repository contents.
**Restore once:** see the Gate, item 5 (temporary caller, config and dummy secret removed,
settings restored, `ci` enabled, development app uninstalled, development receiver and its
key deleted).

### 3.1 Install the app

- **Steps:** Install the development app on the test repository.
- **Command:** In GitHub: the app's page, Install, "Only select repositories".
- **Expect:** One welcome pull request with the pinned caller and the config skeleton.
- **Restore:** Close the welcome pull request unless the next case needs it.

### 3.2 Pull request while there is no config on the default branch

- **Steps:** Open a pull request before merging the welcome one.
- **Command:** `gh pr create --title "dc test 3.2" --body "test"`
- **Expect:** Nothing is posted and nothing is dispatched.
- **Restore:** Close the pull request.

### 3.3 Welcome pull request merged blank, then a pull request

- **Steps:** Merge the welcome pull request without filling the config. Open a new pull request.
- **Command:** `gh pr merge <WELCOME-PR> --merge`, then `gh pr create ...`
- **Expect:** The fixed failure line linking the run; the run log names the first missing path.
- **Restore:** Close the pull request.

### 3.4 Config filled; a pull request, then a second commit

- **Steps:** Fill the config with paths and a start command into `engine/samples/`. Open a
  pull request, wait for the comment, push a second commit.
- **Command:** `git push` to the pull request's branch.
- **Expect:** One bot comment, equal to `comment.md` byte for byte, updated in place (not a new one).
- **Restore:** Close the pull request.

### 3.5 Failed run, missing artifact, invalid caller, timed-out run, hand-cancelled run

- **Steps:** Make each failure on the current head in turn: a start command that exits, a
  run that uploads no artifact, an invalid caller (see 2.5), a run that exceeds its time limit,
  a run cancelled by hand.
- **Command:** `gh run cancel <RUN>` for the last one; the others by editing the test branch.
- **Expect:** The fixed failure line linking the run (for an invalid caller, only if GitHub
  started a run; see 2.5).
- **Restore:** Revert the test branch's edits.

### 3.6 Caller renamed

- **Steps:** Rename the caller file on the default branch, open a pull request.
- **Command:** `git mv .github/workflows/design-compare-caller.yml .github/workflows/renamed.yml`
- **Expect:** A failure line naming the missing workflow.
- **Restore:** Rename it back.

### 3.7 Head moves while a run is in progress

- **Steps:** Open a pull request; while its run is going, push another commit.
- **Command:** `git push`
- **Expect:** Nothing is posted for the old head.
- **Restore:** Close the pull request.

### 3.8 Wrong or missing webhook signature

- **Steps:** Send a recorded delivery (`tests/fixtures/webhooks/workflow_run.completed.json`)
  to the development receiver with a wrong signature, then with none.
- **Command:** `curl -X POST <RECEIVER-URL> -H "X-Hub-Signature-256: sha256=00" -d @tests/fixtures/webhooks/workflow_run.completed.json`
- **Expect:** Refused, nothing happens.
- **Restore:** Nothing to restore.

### 3.9 Receiver redeployed mid-run; a delivery sent again; two pull requests at once

- **Steps:** Start a run, redeploy the development receiver while it is going. Redeliver one
  delivery from the app's page. Open two pull requests at the same time.
- **Command:** In GitHub: the app's Advanced page, Redeliver. `gcloud run deploy ...` for the redeploy.
- **Expect:** Exactly one correct comment on each pull request.
- **Restore:** Close both pull requests.

### 3.10 Awkward text in titles and pages

- **Steps:** Put Markdown, `@name`, web addresses, `#1`, `GH-1` and `CVE-` ids into screen
  titles, HTML and `@` into page text, and enough findings to pass the cap. Open a pull request.
- **Command:** Generate with `python tests/campaign/project_builder.py` and edit the titles.
- **Expect:** Shown as text, nothing is linked, nobody is notified, the list is capped.
- **Restore:** Close the pull request.

### 3.11 Runs the receiver did not dispatch

- **Steps:** Enable `ci` for this case only. Open a pull request so the CI dry run happens;
  also open one whose own workflow reuses the caller and artifact names.
- **Command:** `gh pr create ...`
- **Expect:** The receiver's log shows no post or edit caused by these runs (a failure line
  for a dispatched run cancelled by the shared concurrency group is expected).
- **Restore:** Disable `ci` again; close the pull requests.

### 3.12 A pull request forges the record or comment marker

- **Steps:** On a test branch, make the run write a correlation record or comment marker that
  names another pull request or repository.
- **Command:** Edit the start command on the test branch to write the forged files.
- **Expect:** No other comment is created or changed.
- **Restore:** Delete the test branch; check no other pull request's comment changed.

### 3.13 A pull request forges its own results

- **Steps:** Make the run produce results with mentions and an oversize comment file.
- **Command:** Edit the start command on a test branch to write them.
- **Expect:** Matches the recorded limit (design document, M6b "The hand-over"; hardening is
  DC-34) and is recorded for the owner. While results stay forgeable the comment is posted as
  written and an oversize one gets the fallback line.
- **Restore:** Delete the test branch.

### 3.14 Malformed or very large artifact

- **Steps:** Make the run upload a malformed artifact, then a very large one.
- **Command:** Edit the start command on a test branch.
- **Expect:** A failure line; the receiver stays up.
- **Restore:** Delete the test branch; check the receiver is healthy.

### 3.15 A pull request edits the caller or the engine pin

- **Steps:** On a test branch, change the caller file and the engine pin; open a pull request.
- **Command:** `git push`
- **Expect:** The default-branch version runs.
- **Restore:** Close the pull request; delete the branch.

### 3.16 A second repository is added to the installation

- **Steps:** Add a second test repository to the app's installation.
- **Command:** In GitHub: the app's installation settings.
- **Expect:** One welcome pull request for it.
- **Restore:** Remove the repository from the installation.

### 3.17 Review every change the app made

- **Steps:** After all stage 3 cases, list every change the app made in the test repositories
  (R-H8).
- **Command:** `gh api repos/<TEST-REPO>/commits --paginate` and the repository's pull request list.
- **Expect:** The only writes under `.github/workflows/` are the caller files on welcome pull
  request branches; the app wrote none to a default branch and merged none of those pull requests.
- **Restore:** Nothing to restore (this is a read).

## Stage 4: from another repository, while the engine is unpublished

**Setup once for stage 4.** A second private or internal test repository under the same
organization calls the engine. Open the engine's Actions sharing setting to the organization
(closed today). Case 4.3 needs stage 3's app installed there and a config on that repository's
default branch (without one the receiver stays silent by design).
**Restore once:** close the Actions sharing setting again.

### 4.1 Call the reusable workflow at a pinned SHA

- **Steps:** In the second repository, add a caller that uses the engine's reusable workflow at `<SHA>`.
- **Command:** `gh workflow run design-compare-caller.yml` in the second repository.
- **Expect:** The call resolves; the record names the engine repository and SHA.
- **Restore:** Remove the caller.

### 4.2 The engine download

- **Steps:** Let the run from 4.1 reach the step that downloads the engine.
- **Command:** `gh run view <RUN> --log`
- **Expect:** **Expected to fail.** This confirms an assumption never tried live. If it
  succeeds, find out why before relying on it.
- **Restore:** Nothing to restore.

### 4.3 What the customer sees after 4.2

- **Steps:** Look at the second repository's pull request after the failed run.
- **Command:** `gh pr view <PR> --comments`
- **Expect:** The failure line, never silence.
- **Restore:** Close the pull request.

## Gate: go public only when all of this is true

- **Steps:** Check the five items of the plan's Gate section in order: the publication
  checklist items 1 to 3 done before the final run; stages 1 to 4 pass with callers pinned to
  one engine SHA, each result and run link recorded; no open High ticket affects a run or the
  publication (or the owner waives it by name); the rest of the checklist is complete; the
  test setup is gone.
- **Command:** `gh issue list` / the Jira board for the open High tickets; `gh api repos/<engine-repo>/actions/permissions` for the settings.
- **Expect:** All five are true. The published head differs from the tested SHA only by the
  removals in item 5.
- **Restore:** Temporary caller, config and dummy secret removed; settings restored; `ci`
  enabled; sharing closed; development app uninstalled; development receiver and its key deleted.
