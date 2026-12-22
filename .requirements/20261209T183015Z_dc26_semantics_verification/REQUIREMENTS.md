# M7d: Semantics verification (DC-26)

Ticket: DC-26 (parent DC-6, blocks DC-26 staging J0). Branch:
`dc26-semantics-verification`. Unblocked 2026-12-09: app registered
(id 6132333, slug `design-compare`), Cloud Run receiver live at
`https://design-compare-receiver-4sj3vol2pa-ew.a.run.app`, DC-42
merged, webhook URL live.

Scope sources: DC-26 description; comments 12668, 12770, 12963;
M7b REQUIREMENTS §"Facts deliberately not relied on";
`docs/SYSTEM_DESIGN-design-compare.md` §M7a/M7b/M7c.

## 1. As Is

- Receiver live at Cloud Run; signature gate confirmed (`POST /webhook`
  with no signature → `401`).
- Six semantics from M7b were left unverified and load-bearing code
  paths hedged (origin gate fails closed; dispatch skip uses PR head
  SHA which may not match the run's recorded `head_sha`; second
  PR-resolution source assumes inputs surface in the payload; run-name
  resolution assumed for `startup_failure`).
- Three manifest-flow facts from DC-23 (comment 12668) were not
  verified during registration (placeholder URL acceptance, code
  expiry, secret rotation).
- `app/DEPLOY.md` step 4 build command and step 6 smoke test are both
  wrong (confirmed during the 2026-12-09 staging deploy; comment 12963).
- J0 checklist first item references `GET /healthz`, which Cloud Run
  intercepts before the container on this service.

## 2. To Be

Every hedge in M7b's "Facts deliberately not relied on" is resolved with
evidence. DEPLOY.md and the J0 checklist are corrected. Where reality
diverges from the M7b assumption, receiver code or comments are updated.

**Registration-flow facts (from comment 12668):**
- **F1 — placeholder URL acceptance**: GitHub's registration form
  accepts a non-resolvable webhook host (`https://placeholder.invalid/
  webhook`). Verified by the actual 2026-12-09 registration.
- **F2 — redirect `code` semantics**: The code in the manifest-flow
  redirect is single-use and expires with the one-hour flow bound
  (GitHub Docs, "Registering a GitHub App using URL parameters").
  No live verification required; documented behaviour.
- **F3 — webhook-secret rotation**: The settings-page overwrite works
  blind (set a new value, never see the old one). Not load-bearing for
  the receiver; rotation is an operator procedure.

**Receiver-semantic facts (from M7b, comment 12770):**
- **F4 — `sender.login` for app-dispatched runs**: `design-compare[bot]`
  — the app installation bot identity. Confirmed by GitHub community
  documentation: when a GitHub App dispatches a workflow via an
  installation token, all of `sender.login`, `github.actor`,
  `github.triggering_actor`, `workflow_run.actor`, and
  `workflow_run.triggering_actor` show `<slug>[bot]`.
  **Code impact**: the origin gate already checks
  `sender.login == config.app_bot_login`; this confirmation lifts the
  "fail closed until verified" caveat. No code change needed.
- **F5 — `inputs` in `workflow_run` payload**: NOT present. The
  GitHub REST API schema for the workflow run object contains no
  `inputs` field. The second PR-resolution source (`run.get("inputs")`)
  returns `None`; `... or {}` makes it a silent no-op. The receiver
  code handles this gracefully already. No code change.
- **F6 — `run-name` for `startup_failure`**: PENDING live evidence.
  For a `startup_failure` caused by an invalid `uses:` path (the
  expected scenario — a bad engine SHA in the welcome PR's caller), the
  caller YAML is syntactically valid and the dispatch inputs ARE
  supplied; GitHub is expected to evaluate `run-name` before attempting
  to load the reusable workflow. The `_RUN_NAME` regex in `handlers.py`
  matches `PR {number} at {sha}` anywhere in the name. Live evidence
  required: trigger a `startup_failure` by deploying a caller with a
  non-existent engine SHA and inspect the resulting `workflow_run.name`
  in the webhook delivery log.
- **F7 — artifact retention across re-run attempts**: PENDING live
  evidence. M7b's design deliberately does not require attempt equality
  in correlation-record validation, so `attempt 1` artifacts remain
  listed for an `attempt 2` completion. Live evidence required: re-run
  a failed job and confirm `GET /repos/{r}/actions/runs/{id}/artifacts`
  still lists the attempt-1 artifact.
- **F8 — `head_sha` for app-dispatched runs**: The dispatched ref's
  tip (the default branch HEAD), NOT the PR head SHA. Confirmed by
  GitHub Docs: for `workflow_dispatch`, `GITHUB_SHA` is "the last
  commit on `GITHUB_REF`", and the receiver dispatches with
  `ref = default_branch`. Consequence: `list_runs_for_head(full_name,
  pr_head_sha)` never finds app-dispatched runs, so the R4 dispatch
  skip is a no-op for redeliveries. The concurrency group
  (`cancel-in-progress: true`) in the reusable workflow provides the
  safety net: a re-dispatch cancels the current run and starts fresh
  with the same inputs, producing the same result. No code change;
  comments updated in `dispatch()`.

**Additional facts from comment 12770:**
- **F9 — `installation_repositories` `selected → all`**: When
  `repository_selection` changes from `selected` to `all`, the
  `repositories_added` array is empty (confirmed by GitHub webhook
  docs). The receiver skips a delivery with an empty array (R3 guard).
  No code change.
- **F10 — redelivery GUID reuse**: GitHub redelivers with the original
  GUID (confirmed, documented). The receiver does not key on the GUID,
  so this is non-load-bearing.

**DEPLOY.md / J0 fixes (from comment 12963):**
- **F11 — step 4 build command**: `gcloud builds submit --tag <tag>
  --file app/Dockerfile .` fails: `--file` is not a recognized flag
  of `gcloud builds submit`, and a bare `--tag` fails when the
  Dockerfile is not at the workspace root. Workaround: a custom
  `app/cloudbuild.yaml` submitted via `--config`.
- **F12 — GET /healthz**: Cloud Run's front end intercepts `GET
  /healthz` and returns a 1568-byte HTML 404 before the container.
  `POST /webhook` with an empty JSON body → `401` is the correct
  smoke test. The receiver's `/healthz` handler is kept for local use.
- **F13 — routing propagation**: A fresh GCP project's Cloud Run
  front end can take 5–30 minutes to route to an active revision.

## 3. Requirements

**R1 DEPLOY.md step 4 (F11).** Step 4 instructs the operator to run
`gcloud builds submit --tag <tag> --file app/Dockerfile .`. The
`--file` flag does not exist on `gcloud builds submit`; a bare `--tag`
only works when the Dockerfile is at the workspace root. A new file
`app/cloudbuild.yaml` with a Docker build step sets `--file
app/Dockerfile` correctly, and step 4 is updated to use `--config
app/cloudbuild.yaml --substitutions _IMAGE=<tag>`.

**R2 DEPLOY.md step 6 and J0 checklist (F12).** The smoke test `curl
https://<service-url>/healthz` must answer `ok` is replaced by `curl
-s -o /dev/null -w "%{http_code}" -X POST https://<service-url>/webhook
-H "Content-Type: application/json" -d '{}'` → expect `401`. Revision
readiness is checked via `gcloud run services describe --format
'value(status.conditions)'`. The J0 checklist's first item is updated
the same way.

**R3 DEPLOY.md routing warning (F13).** A new warning paragraph
precedes step 6, noting that a fresh GCP project may take 5–30 minutes
to propagate routing and that the Google HTML 404 during that window is
not a broken deploy.

**R4 Verified-fact comments in `handlers.py` (F5, F8).** The two DC-26
hedges with confirmed findings receive updated inline comments:
`_resolve_pull_request`'s inputs branch documents "inputs not in
payload (DC-26 F5)"; `dispatch`'s skip loop documents "head_sha =
default branch tip (DC-26 F8), concurrency group is the safety net."

**R5 REQUIREMENTS updated for F4 (sender).** The M7b "Facts
deliberately not relied on" in
`.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md` is
updated with verified findings for F4 (`sender.login`), F5 (`inputs`),
F8 (`head_sha`), F9, F10; F6 and F7 are marked pending live evidence.

**R6 System design M7d section.** A new `## M7d — semantics
verification (DC-26)` section is added to
`docs/SYSTEM_DESIGN-design-compare.md` recording the verified facts,
the DEPLOY.md fixes, and the two pending live verifications.

## 4. Acceptance criteria

| Req | Accepted when |
| --- | --- |
| R1 | `app/cloudbuild.yaml` exists; DEPLOY.md step 4 uses `--config app/cloudbuild.yaml`; a CI contract check would catch a drift |
| R2 | DEPLOY.md step 6 and J0 checklist first item both use the POST /webhook smoke test |
| R3 | DEPLOY.md contains the routing propagation warning before step 6 |
| R4 | `handlers.py` comments for `_resolve_pull_request` inputs branch and `dispatch` skip reference DC-26 fact numbers |
| R5 | M7b REQUIREMENTS §"Facts deliberately not relied on" updated with verified findings; F6/F7 marked pending live evidence |
| R6 | `docs/SYSTEM_DESIGN-design-compare.md` contains a `## M7d` section; `python scripts/regenerate_step_index.py` exits 0 |

## 5. Testing plan

This milestone is primarily verification and documentation. There is no
new logic to prove wrong. The existing receiver test suite (L1/L2/L3)
continues to gate correctness; this change adds comments and fixes docs.

- **L2 — DEPLOY.md prose**: manual review confirms each fix matches
  the experience documented in comment 12963.
- **L2 — cloudbuild.yaml**: manual review confirms the Docker build
  args are equivalent to `docker build -t <tag> -f app/Dockerfile .`.
- **Hand checks**: the receiver test suite (`py -3.12 -m pytest
  tests/unit/test_receiver_*.py tests/integration/test_receiver_*.py`)
  passes unchanged, confirming no logic was altered.
- **Index check**: `python scripts/regenerate_step_index.py` exits 0
  after the step file is added.

## 6. Implementation plan

Each step is atomic and reviewable on its own.

1. Create `.requirements/20261209T183015Z_dc26_semantics_verification/
   REQUIREMENTS.md` (this file) → system-design-reviewer finds no
   new findings.
2. Create `app/cloudbuild.yaml` → verify: file is syntactically valid
   YAML, Docker build step references `app/Dockerfile`.
3. Update `app/DEPLOY.md` (R1–R3): step 4 command, step 6 smoke test,
   routing warning → verify: reviewer finds R1–R3 all satisfied.
4. Update `app/DEPLOY.md` J0 checklist (R2) → same review pass.
5. Update `app/receiver/handlers.py` comments (R4).
6. Update `.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md`
   facts section (R5).
7. Add `## M7d` section to `docs/SYSTEM_DESIGN-design-compare.md` and
   create `.system_design/steps/m7d_semantics_verification.md` (R6).
8. Run `python scripts/regenerate_step_index.py` → verify exits 0.
9. Run `py -3.12 -m pytest tests/unit/test_receiver_*.py
   tests/integration/test_receiver_*.py` → verify all pass.
10. One PR, Jira comment, watch checks and reviews, do not merge.

## Third-party facts verified 2026-12-09

| Fact | Finding | Source |
| --- | --- | --- |
| GitHub accepts non-resolvable webhook host in registration form | YES — `placeholder.invalid` accepted in the 2026-12-09 registration | Live evidence (comment 12963) |
| `sender.login` for app-dispatched `workflow_run` | `<slug>[bot]` = `design-compare[bot]` | GitHub community documentation (sisakulint #897; SlashNephy/actions PR #49) |
| `inputs` on `workflow_run` REST API object | NOT present — no `inputs` field in schema | GitHub REST API docs for workflow runs (`apiVersion=2022-11-28`) |
| `head_sha` for `workflow_dispatch`-triggered run | Dispatched ref's tip, NOT the PR head SHA | GitHub Docs: "For `workflow_dispatch`, `GITHUB_SHA` is the last commit on `GITHUB_REF`" |
| `workflow_run` for `workflow_dispatch` triggered parent | `workflow_run.head_sha` = default branch tip; must use `github.event.workflow_run.head_sha` to get the actual SHA | GitHub Docs: "Contexts reference" |
| `installation_repositories` `repositories_added` on `selected → all` | Array is empty | GitHub webhook docs: `installation_repositories` payload |
| `gcloud builds submit --file` flag | Does not exist; `--tag` alone fails when Dockerfile is not at workspace root | Live evidence (comment 12963) |
| `GET /healthz` path on Cloud Run | Cloud Run's front end intercepts the path; container never sees it | Live evidence (comment 12963) |
