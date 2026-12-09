# Deploying and operating the design-compare GitHub App

Operator runbook for the Cloud Run receiver. Covers the first deploy
(Staging J0), the M8 publish step that makes the app publicly
installable, and the recurring tasks that follow every engine release.

## Staging J0 checklist (first deploy to Cloud Run)

Run once after the receiver image is deployed for the first time
(M7c, DC-25). Every item must be ticked before closing the staging run.

- [ ] Cloud Run service is running and responds on its URL.
- [ ] Webhook URL in GitHub App settings → **Active**.  Confirm the
      configured URL matches the Cloud Run service URL (`/webhook`
      suffix). If still set to `https://placeholder.invalid/webhook`
      (the registration placeholder), update it now.
- [ ] **Issues permission approved.**  GitHub App settings →
      Permissions & events shows **Issues: Read and write**.  Installing
      users must also explicitly grant this permission when they install
      the app; verify the app's installation page shows the permission
      and an existing installation has approved it.  The receiver posts
      and updates the verdict comment via the Issues API; without this
      approval, every post is a 403.
- [ ] A test pull request triggers a `workflow_run` delivery and the
      receiver logs a successful dispatch.
- [ ] No `500` errors in Cloud Run logs during the test run.

## M8 publish runbook (make the app publicly installable)

Run once after the staging J0 checklist is complete and the engine
repository is public (DC-39/DC-31). Each step is a deliberate operator
action — nothing here runs automatically.

### 1 — Enable the install-URL in GitHub App settings

`app/manifest.json` now carries `"public": true`; the GitHub App settings
must reflect this.

1. Go to the `orrial` organisation → **Settings** → **Developer
   settings** → **GitHub Apps** → *Edit* the design-compare app.
2. Under **Make this GitHub App public**, check the box and save.
3. Verify: the app's public install URL is now shown in settings (format
   `https://github.com/apps/<slug>/installations/new`). Confirm the URL
   is accessible from a browser that is not signed in to the `orrial`
   organisation.

### 2 — Protect the default branch with required status checks

Branch protection lives outside the repository (GitHub Settings, not a
file). These checks MUST be marked **required** on the engine repo's
default branch before any customer can rely on the engine:

| Check name                         | Job in `ci.yml`             |
|------------------------------------|-----------------------------|
| `unit-and-contract-tests`          | `unit-and-contract-tests`   |
| `lint-and-types`                   | `lint-and-types`            |
| `engine-browser-tests`             | `engine-browser-tests`      |
| `report-browser-check`             | `report-browser-check`      |
| `design-compare-dry-run-check`     | `design-compare-dry-run-check` |

Steps:
1. Go to the engine repo → **Settings** → **Branches** → **Add branch
   protection rule** (or edit if one exists).
2. Branch name pattern: `main` (or the default branch name).
3. Enable **Require status checks to pass before merging**.
4. Search for and add each check name from the table above.
5. Enable **Require branches to be up to date before merging**.
6. Save.

Until branch protection is set, the engine's CI is advisory and a bad
commit can be pushed to the default branch without CI running.

### 3 — Tag the first release

The engine's CI runs a release-tag check on every `v*` push.  It
verifies the pushed tag equals `ENGINE_VERSION` (currently `0.1.0`).
The check is detective: the tag exists before CI sees it; a wrong tag
shows red and must be deleted and retagged.

```
git tag v0.1.0 <SHA-of-initial-public-release>
git push origin v0.1.0
```

Where `<SHA-of-initial-public-release>` is the commit SHA of the
"Initial public release" commit on the engine repo's default branch
(the first clean-history commit, `38d25b5`).

After pushing the tag, confirm CI runs the `release-tag-check` job and
it passes.

### 4 — Enable secret scanning with push protection

Go to the engine repo → **Settings** → **Code security and analysis**:
- Enable **Secret scanning**.
- Enable **Push protection** (blocks a push that contains a secret).

### 5 — Review fork pull-request settings

Go to the engine repo → **Settings** → **Actions** → **General**:
- Under **Fork pull request workflows from outside collaborators**,
  choose **Require approval for first-time contributors** (or stricter).
- Confirm that no repository secrets are available to fork PRs.

### 6 — Completion checklist

- [ ] GitHub App is public (install URL accessible without org login).
- [ ] Branch protection set with all five required checks.
- [ ] Release tag `v0.1.0` pushed and release-tag-check CI job green.
- [ ] Secret scanning + push protection enabled on the engine repo.
- [ ] Fork PR workflow approval setting confirmed.

## Per-release checklist

Run at every engine release (a commit that bumps `ENGINE_VERSION` in
`engine/version.py` and is pushed to the default branch).

### Per-release engine-pin bump

The receiver's welcome-PR template carries the engine commit SHA as
deployment configuration (`DC_ENGINE_SHA` in the Cloud Run service
environment).  It is not read from the engine repo at runtime — a
customer's installation token cannot read the engine repo (the receiver
stays stateless), and updates are on-request (R-H1/R-F2).  The SHA
must be bumped by hand at every release:

1. Identify the full 40-character SHA of the new release commit.
2. In the Cloud Run service configuration, update the environment
   variable `DC_ENGINE_SHA` to the new SHA.
3. Deploy the updated service revision.
4. Verify the welcome PR created by the next installation carries the
   new SHA in the caller-file `engine_ref` line.

### Tag the release

```
git tag v<ENGINE_VERSION> <release-commit-SHA>
git push origin v<ENGINE_VERSION>
```

Confirm CI's `release-tag-check` job passes.

### Notify installers

For each installed customer:
- File or update a pull request that bumps `engine_ref` in their
  `.github/workflows/design-compare.yml` to the new commit SHA.  A tag
  name in the commit message makes the bump reviewable with a human
  label next to it, but the pinned value MUST be the commit SHA
  (R-G2/R-F2: re-running a job with a tag ref can silently run a
  different engine commit if the tag is moved).

## Runner image retirement (standing item)

The engine CI and the customer workflow pin the runner image
`ubuntu-26.04`.  GitHub refreshes the packages inside this image weekly
and will retire the label when a new LTS is released.  When GitHub
announces retirement:

1. In one pull request, bump the image label in all three places
   together:
   - `.github/workflows/ci.yml` (the `runs-on:` line)
   - `.github/workflows/design-compare.yml` (the reusable workflow)
   - `tests/integration/test_design_compare_workflow_contract.py`
     (the `_IMAGE` constant)
2. Re-run the full CI suite.  If `engine/samples/` golden files
   disagree after the image change, re-record them (CI's output is the
   authority).
3. Tell installers (bump their caller files, as per the per-release
   checklist), because a customer's caller pins the same image label
   and their jobs will queue forever once the label is retired.
