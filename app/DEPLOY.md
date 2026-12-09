# Deploying the receiver to Cloud Run staging (M7c — operator runbook)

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

## Prerequisites

The GitHub App must already be registered (`app/REGISTRATION.md`).
Until step 5 below its webhook URL stays the `placeholder.invalid`
placeholder; failed deliveries in the app's webhook log are expected
and harmless.

## Steps

1. **Enable the APIs** (once per project):

   ```
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
   ```

2. **Create the Artifact Registry repository** (once):

   ```
   gcloud artifacts repositories create <repo> --repository-format=docker --location=<region>
   ```

3. **Store the three secret values in Secret Manager** (the other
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

4. **Build and push the image** from the repo root (the Dockerfile
   sits at `app/Dockerfile`, so name it with `--file`):

   ```
   gcloud builds submit --tag <region>-docker.pkg.dev/<project>/<repo>/design-compare-receiver:v1 --file app/Dockerfile .
   ```

5. **Deploy the service.** GitHub must reach the webhook over the
   public internet, so the service allows unauthenticated requests —
   the receiver's own signature gate (`401` on a bad signature) is the
   defense, and Cloud Run's TLS terminates outside the container. The
   six required environment variables: three from Secret Manager, the
   engine pin and bot login as plain values:

   ```
   gcloud run deploy design-compare-receiver \
     --image <region>-docker.pkg.dev/<project>/<repo>/design-compare-receiver:v1 \
     --region <region> \
     --allow-unauthenticated \
     --set-env-vars=DC_ENGINE_REPOSITORY=<owner/repo>,DC_ENGINE_SHA=<40-hex-sha>,DC_APP_BOT_LOGIN=<app-slug>[bot] \
     --set-secrets=DC_APP_ID=dc-app-id:latest,DC_WEBHOOK_SECRET=dc-webhook-secret:latest,DC_PRIVATE_KEY=dc-private-key:latest
   ```

   The deploy prints the service URL. `DC_PORT` needs no setting: the
   receiver serves on 8080 by default, Cloud Run's default port — if
   you ever pass `--port`, set `DC_PORT` to the same value. The
   service account needs `roles/secretmanager.secretAccessor` for the
   secret references to resolve (`gcloud run services describe
   design-compare-receiver --region <region>` shows the account;
   `gcloud projects add-iam-policy-binding <project>
   --member=serviceAccount:<account> --role=roles/secretmanager.secretAccessor`
   grants the role).

6. **Point the webhook at the service.** Smoke-test first:

   ```
   curl https://<service-url>/healthz
   ```

   must answer `ok`. Then, in the app settings, change the webhook URL
   from `https://placeholder.invalid/webhook` to
   `https://<service-url>/webhook` — and update `app/manifest.json`
   **and** `tests/integration/test_app_manifest_contract.py` in the
   same PR, so the contract follows reality (see
   `app/REGISTRATION.md`, "When the receiver exists").

7. **Run the J0 staging checklist** (below).

## J0 staging checklist

The first end-to-end install journey. Each step depends on the one
before; stop and diagnose at the first cross that fails.

- [ ] App installed on a staging repository (the install event arrives;
      see the app's webhook log for the `2XX`)
- [ ] Welcome pull request opened by the app on the staging repository
- [ ] Welcome pull request merged; its caller file and config skeleton
      are on the default branch
- [ ] `design-compare.json` filled in for the staging app (real
      `app_start_command`, `app_origin`, paths)
- [ ] A pull request that touches the app opens and the engine runs
      (Actions tab on the staging repository shows the
      `design-compare` run)
- [ ] The verdict comment appears on the pull request, posted by the
      app's bot login
- [ ] A second pull request updates the same comment in place rather
      than posting a new one

## Updating the deployment

A new receiver or a new engine release repeats steps 4–5 with a new
image tag. **Bump `DC_ENGINE_SHA` at every engine release**: the pin
is deployment configuration, and a stale pin serves an old engine to
every new install. A redeploy may land while a delivery is being
processed; the receiver is stateless, so the delivery either finished
(its effects are on GitHub) or failed (manual redelivery from the
app's webhook log recovers it).
