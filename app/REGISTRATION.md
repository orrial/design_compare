# Registering the GitHub App (M7a — operator runbook)

One-time registration of the app from `app/manifest.json` via GitHub's
**manifest flow**. GitHub has no API that creates an app: a person
confirms the registration in a browser. GitHub bounds the whole flow —
open → create → code exchange — at **one hour**, and the exchange
endpoint is rate limited, so do it in one sitting.

What you need: this repo checked out, Python 3, `curl`, a browser, and
a GitHub account that is an **owner of the `orrial` organization**. The
app is registered **under the organization**: while `public` is `false`
it installs only on the account that owns it, so an app registered on a
personal account could not be installed on the organization's
repositories. Run the shell commands from **Git Bash** (the Python
one-liner uses bash quoting; PowerShell mangles it).

The display name is typed at GitHub's confirmation page (a brand
choice, editable later in app settings); it is deliberately not in the
manifest, so the contract pins only what the receiver depends on.

## Steps

1. **Start the code catcher.** From any folder:

   ```
   python -m http.server 8799 --bind 127.0.0.1
   ```

   Nothing needs to serve content — the catcher only receives the
   browser's redirect so you can read the `code` query value. The
   loopback binding keeps the catcher off the LAN; there is no reason
   to expose a registration code, however short-lived.

2. **Generate the registration page.** From the repo root:

   ```
   python scripts/make_register_page.py
   ```

   This writes `register.html` (generated, gitignored, never
   committed): a one-button form that POSTs the manifest to GitHub's
   manifest-flow URL, with the JSON **HTML-escaped** inside the hidden
   input — raw JSON carries the double quotes that would truncate the
   value and break the registration.

3. **Open `register.html` in a browser logged in to GitHub and click
   *Create GitHub App*.** A logged-out click is eaten by the login
   redirect and the form must be replayed. You may edit the app name
   on the confirmation page before clicking. The page posts the manifest
   to `https://github.com/organizations/orrial/settings/apps/new`;
   **before clicking, check that the confirmation page names the `orrial`
   organization**, not your personal account.

4. **Capture the code.** The browser lands on
   `http://127.0.0.1:8799/registered?code=…`. Copy the `code` query
   value. It is a temporary registration code; treat it as single-use
   and spend it well within the hour. (If the browser cannot connect
   to the catcher, the URL in its address bar still shows the code —
   read it there.)

5. **Exchange the code for the app's credentials** (within the hour):

   ```
   curl -X POST -H "Accept: application/vnd.github+json" https://api.github.com/app-manifests/CODE/conversions
   ```

   This must be real `curl` — in Git Bash, or any shell where `curl
   --version` prints the curl tool. In Windows **PowerShell** `curl` is
   an alias for `Invoke-WebRequest`, which sends a different request;
   if you must stay in PowerShell, use `Invoke-RestMethod -Method Post
   -Headers @{Accept="application/vnd.github+json"}
   -Uri https://api.github.com/app-manifests/CODE/conversions` instead.

   The `201` response carries `id`, `slug`, `html_url`, `pem`,
   `webhook_secret`, `client_id`, `client_secret`.

6. **Store the credentials in your operator secret store now.** The
   `pem` and `webhook_secret` exist only in this response — GitHub
   cannot show them again (settings can only generate *new* keys, and
   an auto-generated webhook secret is never displayed after the fact).
   Nothing secret ever enters this repo (R-H5: private key custody
   stays operator-side forever).

7. **Verify the registration against the contract.** The `orrial`
   organization → Settings → Developer settings → GitHub Apps → *Edit* →
   **Permissions & events**:

   | Permission        | Shown value       |
   |-------------------|-------------------|
   | Contents          | Read and write    |
   | Actions           | Read and write    |
   | Pull requests     | Read and write    |
   | Workflows         | Read and write    |
   | Issues            | Read and write    |
   | Metadata          | Read-only (fixed) |

   *Workflows* lets the welcome pull request add the caller file under
   `.github/workflows/`. It also lets whoever holds the private key
   (step 6) add or change workflows in every repository where the app is
   installed, and so read the secrets available to those repositories.
   *Issues* is what lets the receiver post and update the verdict
   comment on a pull request — PR conversation comments are issue
   comments (owner approved 2026-11-30). It also lets whoever holds
   the private key write on issues across the installed repositories.

   Webhook: **Active**. Subscribed events: `pull_request`,
   `workflow_run`. (`installation` and `installation_repositories` are
   delivered to every app and are not listed as subscriptions.) Until
   M7c the webhook URL is the `placeholder.invalid` placeholder, which
   never resolves by design — failed deliveries in the app's webhook
   log are expected and harmless. (If GitHub's registration form were
   to reject the placeholder host, swap in any URL you control until
   the M7c update and note it in the checklist below.) The
   manifest's literal `write` values are what render as "Read and
   write" here — compare against `app/manifest.json`, which
   `tests/integration/test_app_manifest_contract.py` pins.

8. **Fill in the completion checklist below** (non-secrets only) and
   delete `register.html`.

## When the receiver exists (M7c)

App settings → change the webhook URL from the
`https://placeholder.invalid/webhook` placeholder to the Cloud Run
receiver URL — and update `app/manifest.json` **and**
`tests/integration/test_app_manifest_contract.py` in the same PR, so
the contract follows reality.

The app is made publicly installable as part of the M8 publish runbook
(`app/DEPLOY.md` → "M8 publish runbook" section).

## Completion checklist (fill in at registration — non-secrets only)

- [ ] Registered on (date):
- [ ] App id:
- [ ] Slug:
- [ ] html_url:
- [ ] Registered under the `orrial` organization
- [ ] Permissions page verified (contents / actions / pull requests /
      workflows / issues Read and write, metadata Read-only, webhook active)
- [ ] `pem` + `webhook_secret` + `client_id` + `client_secret` in the
      operator secret store
- [ ] `register.html` deleted
