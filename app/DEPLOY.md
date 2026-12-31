# Deploying and operating the design-compare GitHub App

Operator runbook for the Cloud Run receiver. Sections in order:
1. [Deploy with one button](#deploy-with-one-button) — how a new version goes live
2. [Initial Cloud Run staging deploy](#initial-cloud-run-staging-deploy-m7c)
3. [J0 staging checklist](#j0-staging-checklist)
4. [M8 publish runbook](#m8-publish-runbook-make-the-app-publicly-installable)
5. [Per-release checklist](#per-release-checklist)
6. [Runner image retirement](#runner-image-retirement-standing-item)

---

## Deploy with one button

Actions tab → **deploy-receiver** → **Run workflow** (branch `main`). Nothing to fill in.

The run takes the latest commit of `main`, and refuses it unless its `ci` run passed. It builds the image, deploys it,
sets the engine version new installs get (`DC_ENGINE_SHA`) to the same commit, moves all traffic to the new version,
and checks that it is serving and that the webhook rejects an unsigned request. Other settings and secrets stay.

Anyone with write access to the repository can press the button.

### One-time setup

Run once, before the first press, signed in to `gcloud` as an owner of the project. It lets this repository's deploy
workflow on `main`, and nothing else, sign in without a stored key. The service and its account come first
([initial deploy](#initial-cloud-run-staging-deploy-m7c), steps 1 to 5).

```
PROJECT=design-compare-receiver
REGION=europe-west1
SA=github-deployer@design-compare-receiver.iam.gserviceaccount.com
RUNTIME=receiver-runtime@design-compare-receiver.iam.gserviceaccount.com
POOL=projects/810375498693/locations/global/workloadIdentityPools/github

gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com --project $PROJECT

gcloud iam service-accounts create github-deployer --project $PROJECT

gcloud iam workload-identity-pools create "github" --location=global --project $PROJECT

gcloud iam workload-identity-pools providers create-oidc "design-compare" \
  --project $PROJECT --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.repository_owner_id=assertion.repository_owner_id,attribute.ref=assertion.ref,attribute.workflow_ref=assertion.workflow_ref" \
  --attribute-condition="assertion.repository_id == '1489013109' && assertion.repository_owner_id == '334984977' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref == 'orrial/design_compare/.github/workflows/deploy-receiver.yml@refs/heads/main'"

gcloud iam service-accounts add-iam-policy-binding $SA --project $PROJECT \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/$POOL/attribute.repository_id/1489013109"

gcloud run services add-iam-policy-binding design-compare-receiver --project $PROJECT --region $REGION \
  --role=roles/run.developer --member="serviceAccount:$SA"

gcloud projects add-iam-policy-binding design-compare-receiver \
  --role=roles/run.viewer --member="serviceAccount:$SA" --condition=None

gcloud iam service-accounts add-iam-policy-binding $RUNTIME --project $PROJECT \
  --role=roles/iam.serviceAccountUser --member="serviceAccount:$SA"

gcloud artifacts repositories add-iam-policy-binding design-compare --project $PROJECT --location $REGION \
  --role=roles/artifactregistry.writer --member="serviceAccount:$SA"
```

Google can take up to five minutes to apply these. A new account can take a minute to appear: if a command says
`github-deployer` does not exist, wait a minute and run it again.

### If a run is red

| Failed step | What is live | What to do |
|---|---|---|
| Refuse anything but the tested tip of main | The old version | Wait for `ci` to pass on the latest commit, then press again (do not use "Re-run" on an old run). |
| Build, sign in or push | The old version | Read the step's log. At sign-in: check the setup above. |
| Deploy, then move all traffic | Usually the old version | Check what serves (below) before pressing again. |
| Either check | **Possibly the new version** | Check what serves; roll back if it is broken. |

See what serves, and roll back to an earlier revision:

```
gcloud run revisions list --service design-compare-receiver --project design-compare-receiver --region europe-west1 \
  --format="table(metadata.name,metadata.creationTimestamp,spec.serviceAccountName)"
gcloud run services update-traffic design-compare-receiver --project design-compare-receiver --region europe-west1 \
  --to-revisions=<earlier-revision>=100
```

Roll back only to a revision whose account is `receiver-runtime`. Older ones ran as the default compute account, which
can no longer read the secrets, so they cannot start. For code from before that, deploy the old image again with its
engine version, then move the traffic (a rollback holds it on the revision you picked):

```
gcloud run deploy design-compare-receiver --project design-compare-receiver --region europe-west1 \
  --image <old-image> --update-env-vars DC_ENGINE_SHA=<its-commit>
gcloud run services update-traffic design-compare-receiver --project design-compare-receiver --region europe-west1 \
  --to-latest
```

The next press moves the traffic to the newest version again.

A rollback does **not** undo the engine version for installs made while the bad one was live: their welcome pull
request carries it in the `uses: …@<sha>` line of `.github/workflows/design-compare.yml`. Change that line in each
affected repository (see "Notify installers" below).

---

## Initial Cloud Run staging deploy (M7c)

One-time staging deploy of the receiver service (`app/receiver/main.py`)
to Google Cloud Run, so the GitHub App's webhook has a real URL and the
first end-to-end install (J0) can run. The receiver is stateless: every
request carries everything it needs, so Cloud Run may scale it to zero
between deliveries and may start a fresh instance at any moment —
nothing is lost. The image holds only the receiver code and its one
non-stdlib dependency (`cryptography`).

What you need: the `gcloud` CLI installed and logged in
(`gcloud auth login`) against the operator's Google Cloud project,
the app's credentials from `app/REGISTRATION.md` step 6 (app id, PEM
private key, webhook secret — the bot login is the app's slug from
the registration checklist with `[bot]` appended, GitHub's convention
for app bot accounts), and the engine pin
values (the public repo `owner/repo` and the `main` commit SHA to
serve). Run the commands from the repo root. Values in `<>` are
placeholders you fill in.

### Prerequisites

The GitHub App must already be registered (`app/REGISTRATION.md`).
Until step 5 below its webhook URL stays the `placeholder.invalid`
placeholder; failed deliveries in the app's webhook log are expected
and harmless.

### Steps

1. **Enable the APIs** (once per project). The first line points every
   later command in this shell at the project, whatever your default
   is. For another project, change it here, and `PROJECT`, `RUNTIME`
   and `DEFAULT` in step 3 (`DEFAULT` starts with the project number).

   ```
   export CLOUDSDK_CORE_PROJECT=design-compare-receiver
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
   ```

2. **Create the Artifact Registry repository** (once):

   ```
   gcloud artifacts repositories create <repo> --repository-format=docker --location=<region>
   ```

3. **Store the three secret values in Secret Manager, and give the
   service its own account** (the other
   three required values are deployment configuration, not secrets,
   and go directly on the service in step 5):

   ```
   gcloud secrets create dc-app-id --data-file=-          # app id from registration
   gcloud secrets create dc-webhook-secret --data-file=-  # webhook secret from registration
   gcloud secrets create dc-private-key --data-file=-     # the PEM private key
   ```

   (`--data-file=-` reads the value from standard input; end with
   Ctrl-D on a line of its own.) **No trailing newline after the final
   character of any value** — a trailing newline silently becomes part
   of the value, and for `DC_WEBHOOK_SECRET` a single extra byte
   changes the signature key: every delivery would 401 with no
   diagnosis. Feed each value through `printf '%s' <value> |` instead
   of pasting multi-line input, so what is stored is exactly the
   value.

   The service runs as `receiver-runtime`, which can read these three
   secrets and nothing else. It gets no role on the project. The last
   command is for step 4: builds run as the default compute account,
   and this role is all it needs.

   ```
   PROJECT=design-compare-receiver
   RUNTIME=receiver-runtime@design-compare-receiver.iam.gserviceaccount.com
   DEFAULT=810375498693-compute@developer.gserviceaccount.com

   gcloud iam service-accounts create receiver-runtime --project $PROJECT

   gcloud secrets add-iam-policy-binding dc-app-id --project $PROJECT \
     --role=roles/secretmanager.secretAccessor --member="serviceAccount:$RUNTIME"
   gcloud secrets add-iam-policy-binding dc-webhook-secret --project $PROJECT \
     --role=roles/secretmanager.secretAccessor --member="serviceAccount:$RUNTIME"
   gcloud secrets add-iam-policy-binding dc-private-key --project $PROJECT \
     --role=roles/secretmanager.secretAccessor --member="serviceAccount:$RUNTIME"

   gcloud projects add-iam-policy-binding $PROJECT \
     --role=roles/cloudbuild.builds.builder --member="serviceAccount:$DEFAULT" --condition=None
   ```

   A new account can take a minute to appear: if a grant says
   `receiver-runtime` does not exist, wait and run it again.

4. **Build and push the image** from the repo root. Because the
   Dockerfile sits at `app/Dockerfile` (not the workspace root),
   use the Cloud Build config at `app/cloudbuild.yaml`:

   ```
   gcloud builds submit \
     --config app/cloudbuild.yaml \
     --substitutions _IMAGE=<region>-docker.pkg.dev/<project>/<repo>/design-compare-receiver:v1 \
     .
   ```

5. **Deploy the service.** This step is for creating the service. To ship a new version, use
   [the button](#deploy-with-one-button). If you ever deploy by hand, any manual deploy must set
   `DC_ENGINE_SHA` to the commit it built: the receiver writes the files that engine reads.
   GitHub must reach the webhook over the
   public internet, so the service allows unauthenticated requests —
   the receiver's own signature gate (`401` on a bad signature) is the
   defense, and Cloud Run's TLS terminates outside the container. The
   six required environment variables: three from Secret Manager, the
   engine pin and bot login as plain values:

   ```
   gcloud run deploy design-compare-receiver \
     --image <region>-docker.pkg.dev/<project>/<repo>/design-compare-receiver:v1 \
     --project $PROJECT \
     --region <region> \
     --service-account $RUNTIME \
     --allow-unauthenticated \
     --set-env-vars=DC_ENGINE_REPOSITORY=<owner/repo>,DC_ENGINE_SHA=<40-hex-sha>,DC_APP_BOT_LOGIN=<app-slug>[bot] \
     --set-secrets=DC_APP_ID=dc-app-id:latest,DC_WEBHOOK_SECRET=dc-webhook-secret:latest,DC_PRIVATE_KEY=dc-private-key:latest
   ```

   The deploy prints the service URL. `DC_PORT` needs no setting: the
   receiver serves on 8080 by default, Cloud Run's default port — if
   you ever pass `--port`, set `DC_PORT` to the same value.

   **Then take the default compute account's rights away.** Google may
   give it Editor on a new project. First check that the service runs
   as `receiver-runtime`: this must print that account.

   ```
   gcloud run services describe design-compare-receiver --project $PROJECT --region <region> \
     --format="value(spec.template.spec.serviceAccountName)"
   ```

   Only if it does:

   ```
   gcloud projects remove-iam-policy-binding $PROJECT \
     --role=roles/editor --member="serviceAccount:$DEFAULT" --condition=None
   gcloud projects remove-iam-policy-binding $PROJECT \
     --role=roles/secretmanager.secretAccessor --member="serviceAccount:$DEFAULT" --condition=None
   ```

   A "binding not found" answer means the account never had that role.

6. **Point the webhook at the service.**

   **Routing delay warning:** a fresh GCP project's Cloud Run front
   end can take 5–30 minutes to propagate routing to an active
   revision. During that window, every request returns a Google HTML
   404, which looks like a broken deploy but is not. Confirm the
   revision is ready first:

   ```
   gcloud run services describe design-compare-receiver --region <region> \
     --format 'value(status.conditions)'
   ```

   The revision is ready when the `Ready` condition shows `True`.

   Smoke-test the signature gate:

   ```
   curl -s -o /dev/null -w "%{http_code}" \
     -X POST https://<service-url>/webhook \
     -H "Content-Type: application/json" \
     -d '{}'
   ```

   must print `401` (unsigned request rejected; the container is
   reachable). Note: `GET /healthz` is intercepted by Cloud Run's
   own front end on this service and never reaches the container.

   Then, in the app settings, change the webhook URL from
   `https://placeholder.invalid/webhook` to
   `https://<service-url>/webhook` — and update `app/manifest.json`
   **and** `tests/integration/test_app_manifest_contract.py` in the
   same PR, so the contract follows reality (see
   `app/REGISTRATION.md`, "When the receiver exists").

7. **Run the J0 staging checklist** (below).

---

## J0 staging checklist

The first end-to-end install journey. Each step depends on the one
before; stop and diagnose at the first cross that fails.

- [ ] Cloud Run service signature gate reachable: `curl -s -o /dev/null -w "%{http_code}" -X POST https://<service-url>/webhook -H "Content-Type: application/json" -d '{}'` → `401`. (Note: `GET /healthz` is intercepted by Cloud Run's front end; use the POST test.)
- [ ] Webhook URL in GitHub App settings → **Active** and pointing at
      the Cloud Run service URL (`/webhook` suffix).
- [ ] **Issues permission approved.**  GitHub App settings →
      Permissions & events shows **Issues: Read and write**.  Installing
      users must also explicitly grant this permission when they install
      the app; verify the app's installation page shows the permission
      and an existing installation has approved it.  The receiver posts
      and updates the verdict comment via the Issues API; without this
      approval, every post is a 403.
- [ ] App installed on a staging repository (the install event arrives;
      see the app's webhook log for the `2XX`).
- [ ] Welcome pull request opened by the app on the staging repository.
- [ ] Welcome pull request merged; its caller file and config skeleton
      are on the default branch.
- [ ] `design-compare.json` filled in for the staging app (real
      `app_start_command`, `app_origin`, paths).
- [ ] A pull request that touches the app opens and the engine runs
      (Actions tab on the staging repository shows the
      `design-compare` run).
- [ ] The verdict comment appears on the pull request, posted by the
      app's bot login.
- [ ] A second pull request updates the same comment in place rather
      than posting a new one.
- [ ] No `500` errors in Cloud Run logs during the test run.

---

## M8 publish runbook (make the app publicly installable)

Run once after the J0 staging checklist is complete and the engine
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

---

## Per-release checklist

Run at every engine release (a commit that bumps `ENGINE_VERSION` in
`engine/version.py` and is pushed to the default branch).

### The engine version new installs get

Nothing to change by hand. The receiver's welcome-PR template carries the engine commit SHA as deployment
configuration (`DC_ENGINE_SHA` in the Cloud Run service environment), and
[the button](#deploy-with-one-button) sets it to the commit it deploys. After a release, press it, then check that
the welcome PR of the next installation carries that SHA in the caller file's `uses:` line.

A redeploy may land while a delivery is being processed; the receiver
is stateless, so the delivery either finished (its effects are on
GitHub) or failed (manual redelivery from the app's webhook log
recovers it).

### Tag the release

```
git tag v<ENGINE_VERSION> <release-commit-SHA>
git push origin v<ENGINE_VERSION>
```

Confirm CI's `release-tag-check` job passes.

### Notify installers

For each installed customer:
- File or update a pull request that bumps the commit SHA after `@` in the `uses:` line in their
  `.github/workflows/design-compare.yml` to the new commit SHA.  A tag
  name in the commit message makes the bump reviewable with a human
  label next to it, but the pinned value MUST be the commit SHA
  (R-G2/R-F2: re-running a job with a tag ref can silently run a
  different engine commit if the tag is moved).

---

## Runner image retirement (standing item)

The engine CI and the customer workflow pin the runner image
`ubuntu-26.04`.  GitHub refreshes the packages inside this image weekly
and will retire the label when a new LTS is released.  When GitHub
announces retirement:

1. In one pull request, bump the image label in all these places
   together:
   - `.github/workflows/ci.yml` (the `runs-on:` line)
   - `.github/workflows/design-compare.yml` (the reusable workflow)
   - `tests/integration/test_design_compare_workflow_contract.py`
     (the `_IMAGE` constant)
   - `.github/workflows/deploy-receiver.yml` and the `runs-on` rule in
     `tests/integration/test_deploy_workflow_contract.py`
2. Re-run the full CI suite.  If `engine/samples/` golden files
   disagree after the image change, re-record them (CI's output is the
   authority).
3. Tell installers (bump their caller files, as per the per-release
   checklist), because a customer's caller pins the same image label
   and their jobs will queue forever once the label is retired.
