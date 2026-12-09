# M7b: the receiver service (DC-24)

Ticket: DC-24 (parent DC-6, blocks DC-25/DC-26/DC-33). Branch:
`dc-24-m7b-receiver`. Owner decisions 2026-11-29 (Jira comment 12759):

1. **Build now, in stages** — DC-32 (result files) and DC-16 (comment
   rendering + marker) have not landed. DC-24 fixes the two small
   cross-ticket contracts itself — the comment artifact's name and the
   machine marker's exact format — and leaves hand-off comments on
   DC-32 and DC-16 to match. Staged acceptance as DC-21 used it.
2. **Test inputs = GitHub's documented payloads** run against a fake
   GitHub API (no recorded webhooks exist; real deliveries are recorded
   by DC-33, live semantics checked by DC-26).
3. **Language = Python.** The design's "receiver runs no engine code"
   stands; it was never a language ban.
4. **Caller file name = `.github/workflows/design-compare-caller.yml`**
   for all customers (resolves the clash, comment 12742).
5. **Permissions addition, owner-approved 2026-11-30:** the manifest
   requests `issues: "write"` — PR conversation comments are issue
   comments, and creating/updating them requires the Issues permission
   (verified 2026-11-30 against GitHub's docs; the four-permission
   manifest would 403 on every verdict post). The manifest,
   `CANONICAL`, master R-H4 and the runbook gain the permission
   together in this PR, the same path the Workflows permission took
   (owner "approve A", 2026-11-29); the registered app needs the
   permission re-approved by each installation when it lands.

Scope sources: DC-24 description; master REQUIREMENTS §3 H (R-H1..R-H8)
and §4 ACs in
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`;
the DC-21 hand-off (comment 12721; m6b REQUIREMENTS §8); the design
document section "M6b"; `docs/dev-test-plan.md` stages 2–3; comments
12742/12746/12747/12750/12752 on DC-24.

## 1. As Is

- On `main` (CI green at `b392786`): the engine, the reusable
  workflow, the caller + skeleton templates, the app manifest with the
  four write permissions, and the registration runbook all exist
  (DC-9/11/12/14/20/21/23 merged). No receiver code exists; `app/`
  holds only manifest, runbook and templates.
- The caller file's install path was open: `.github/workflows/`
  `design-compare.yml` clashes with the engine's own reusable workflow
  (comment 12742). Decided here: `design-compare-caller.yml`.
- The correlation artifact contract is fixed by DC-21
  (`design-compare-correlation`, file `correlation.json`, ten-field
  record); the four dispatch inputs are fixed. The receiver reads them.
- The comment artifact's name and the marker's exact format were to be
  DC-32/DC-16 output; nothing uploads `comment.md` today (DC-32) and
  nothing renders it (DC-16). The receiver defines both contracts now
  and hands them back.
- No GitHub App is registered/installed yet; the webhook URL is the
  `placeholder.invalid` placeholder until the staging deploy (DC-25).

## 2. To Be

A thin, stateless Python service behind the app's webhook URL
(deployed to Cloud Run by DC-25; this ticket builds and tests the
service, not the deployment). One HTTP endpoint receives every
delivery; every delivery is signature-checked first; three flows:

- **installation** `created` / `installation_repositories` `added` →
  one welcome pull request per repository (R-H1, R-H8).
- **pull_request** `opened|reopened|synchronize` → if the project's
  config is on the default branch, dispatch the default-branch caller
  for the PR head; otherwise stay silent (R-H2).
- **workflow_run** `completed` → correlate the run to its pull request
  via the correlation record, download the comment artifact, post it
  **verbatim** as the app bot, updating the existing comment in place;
  or post the fixed failure line (R-H3, R-H7).

No fallback comment identity (R-H6), no state between requests (R-H5),
every `.github/workflows/` write guarded (R-H8). The receiver acts only
on runs it dispatched: the dispatch-origin gate in R5 (the design
document's settled rule; a manual `workflow_dispatch` of the caller by
a repo writer must not mint a bot comment).

All constants the sibling tickets must match live in one module:
`app/receiver/contract.py`.

## 3. Requirements

**R1 Signature gate (R-H4).** Every delivery is verified before any
processing: `x-hub-signature-256` must equal `sha256=` + the HMAC-SHA256
hex digest of the raw request body keyed by the webhook secret,
compared with `hmac.compare_digest`. A missing, malformed or wrong
signature → HTTP 401, no parsing of the payload, no API call.

**R2 Event routing.** Only these are processed: `installation` action
`created`; `installation_repositories` action `added`;
`pull_request` actions `opened`, `reopened`, `synchronize`;
`workflow_run` action `completed`. Every other event or action —
including `installation` `deleted`/`suspend` (v1 leaves merged
artifacts alone), `pull_request` `closed`/label/comment actions,
`workflow_run` `requested`/`in_progress` — is acknowledged with 2XX
and causes no API call. Routing reads only headers (after R1) and the
payload's `action`.

**R3 Welcome pull request (R-H1, R-H8).** For each repository named in
the delivery (the `repositories` array of `installation.created`; the
`repositories_added` array of `installation_repositories`), processed
sequentially in payload order: resolve the repository's default branch
and its HEAD (a repo GET — one deterministic source, not payload
inference); skip entirely when both files already exist on the default
branch (welcome-once semantics: their bytes are deliberately not
compared — an installer's pin bump or the operator's SHA bump between
merge and a redelivery must not be clobbered by an auto-reopened
welcome PR, J7's on-request update model — the redelivery is a no-op,
never an error loop); otherwise create branch
`design-compare-welcome` from that HEAD (reuse an existing branch by
updating it to the current default HEAD when no open PR exists — this
also heals the closed-unmerged-PR case); write exactly two files
**on that branch only** — the rendered caller (deployment-config engine
repository and engine SHA substituted into the two placeholders) at
`.github/workflows/design-compare-caller.yml`, and the committed
skeleton's bytes at the config path; open a pull request
`design-compare-welcome` → default branch with the constant title and
body. If an open pull request from that branch already exists, change
nothing (redelivery is a no-op). The receiver never merges the pull
request and never writes the default branch. A large installation can
exceed GitHub's 10-second response window (≈9 API calls per repo);
the delivery is then marked failed and manual redelivery recovers it —
every per-repo step above is redelivery-safe.

**R4 Dispatch (R-H2).** On the routed `pull_request` actions, for a
non-fork PR in the delivery's repository: read the config **on the
default branch** (contents GET with `ref=<default branch>`); absent →
silent (no dispatch, no comment). Present → list the repository's
workflow runs for the PR's head SHA; a run of the caller path for that
head already exists → skip (redelivery is a no-op); none → dispatch the
caller **by file name**, `ref` = the default branch name, the four
inputs as strings. Any dispatch failure (including the renamed/missing
workflow file) → the failure line on that PR naming the workflow file.
`head.repo.fork` PRs dispatch nothing and comment nothing. The skip
check considers runs in any status (queued and in_progress included —
the list endpoint returns them by default), not only completed ones.

**R5 Verdict posting (R-H3, R-H7).** On `workflow_run` `completed`:
act only if the run's `path` is the caller path in the delivery's
repository — any other workflow (the CI dry run, a PR's own workflow
reusing artifact names) is ignored outright — **and only if the run was
dispatched by the app** (the design's "act only on runs it dispatched"
rule): the delivery's `sender.login` — or the run's triggering actor
where surfaced — must equal the configured app bot login
(`{slug}[bot]`); anyone with Actions write can dispatch the caller by
hand with attacker-chosen inputs, which would otherwise mint bot
comments on any PR. The exact `sender`/triggering-actor value for
app-dispatched runs is verified live at DC-26 before staging; until
then the gate fails closed (an unverifiable origin posts nothing), and
`sender` documented as occasionally `ghost` is handled the same way. A
manual re-run of the app's own run by a writer is likewise not the
app's dispatch and posts nothing (a fresh verdict comes from the next
receiver dispatch). Correlate: download the correlation artifact;
validate the record against the DC-21 field table **and** against the
signed delivery (`installation_id`, `repository` must match; `run.id`
must match the event's run — attempt equality is deliberately not
required: GitHub's "re-run failed jobs" does not re-execute the record
step, so the surviving record keeps attempt 1 while the completion
reports attempt 2; artifact retention across attempts is verified at
DC-26) and against the repository (GET the PR: it exists and the
record's `pull_request_head_sha` matches the PR's head). Staleness:
whatever the conclusion, a run whose head SHA is not the PR's current
head posts **nothing** (covers the old-head re-run cancelling the newer
run; `cancelled` on an old head is silent like any other conclusion).
On the current head: success with the comment artifact → post its
`comment.md` bytes verbatim, UTF-8-decoded, as the comment body; a body
over 65,536 characters or an undecodable file → the fixed fallback line
pointing at the artifact; **every** other outcome — conclusion
`failure`, `cancelled` (current head), `timed_out`, `action_required`,
`stale`, `skipped`, `neutral`, `startup_failure`, missing artifacts,
download failure, malformed zip, a correlation record that fails
validation — posts the fixed failure line naming the Actions run. The
PR is resolved through three sources in order — the correlation
record; the dispatch inputs surfaced in the payload (master hedge,
verified at DC-26); the caller's `run-name` (PR number and head SHA,
per the M6b hand-off; whether GitHub renders it for a `startup_failure`
run is verified at DC-26) — and a PR that cannot be resolved from any
of them is logged with nothing posted (dev case 3.12: nothing on any
other PR). Comment identity: scan the PR's comments for the receiver's
own marker (installation + repository + PR number), following
pagination until found or exhausted; found → PATCH that comment in
place; not found → create. No marker in the artifact means DC-16 broke
its contract; the receiver posts verbatim anyway and never appends
anything (R-H3 verbatim outranks in-place updates).

**R6 Identity and statelessness (R-H5, R-H6).** Every API call is made
with an installation access token minted per delivery: the app JWT is
RS256 (`iss` = the app's client ID or numeric ID, `iat` 60 seconds in
the past, `exp` at most 10 minutes out, header
`{"typ": "JWT", "alg": "RS256"}`), signed with the app's PEM key from
the platform's secret store; `POST /app/installations/{id}/access_tokens`
returns the 1-hour token. No code path names `GITHUB_TOKEN` (grep
contract) and no comment is posted by any identity but the app. The
service holds no state between requests: all derived state comes from
the API per delivery; no module-level caches; a fresh instance handles
any delivery at any point in a flow (dev case 3.9, redeploy mid-run).
Configuration is validated at startup and fails loudly naming the
missing value, never printing values; format rules beyond presence:
the engine SHA must be 40 hex characters, the engine repository
`owner/repo`, the app bot login non-empty (it gates R5's origin check).

**R7 Contracts and configuration (staged fixes).** `app/receiver/`
`contract.py` pins: the caller path
`.github/workflows/design-compare-caller.yml`; the welcome branch name
and the welcome title/body; the correlation artifact/file names from
DC-21; the **comment artifact name** `design-compare-comment` (file
`comment.md`) — handed to DC-32; the exact **marker** line
`<!-- design-compare verdict: installation={id} repository={owner/repo}
pull_request={number} -->` — handed to DC-16 with the rule that every
comment it renders carries it; the failure-line and fallback-line
wording (constants, the failure line naming the Actions run URL and the
missing-workflow variant naming the caller path), **each embedding the
same marker triple** built from the delivery and the resolved PR, so a
failure line is updated in place by the later success the same way a
verdict is (master R-H7); the required-permission set — contents
read/write, actions write, pull_requests write, workflows write,
**issues write** (PR conversation comments are issue comments; the
manifest gains it with owner approval), metadata read — equal to the
manifest's `default_permissions` after excluding metadata (auto-granted
to every app, not requestable in a manifest); the 65,536-character
body limit; the config file name (equal to the engine's
`CONFIG_FILENAME`, kept in sync by a contract test, not copied).
Deployment configuration arrives as environment (Cloud Run): app
client/app ID, webhook secret, PEM key, engine repository, engine SHA
(what the welcome PR pins — the "then-current SHA"), the app bot login
(R5's origin gate), API base URL, port. Why the engine pin is
deployment config, not an engine-repo read: a customer's installation
token cannot read a private engine repository, the service stays
stateless, and J7's update model is on-request — the operator bumps
the configured SHA at release time. This reading departs from master
R-H1's "current engine SHA" words (the current SHA silently becomes
"what the operator last set"); it is flagged to the owner in the
ticket's disposition comment together with the release-runbook rule —
bump the configured SHA at each engine release — mirroring how M6b
flagged R-I3.

**R8 The write guard (R-H8).** Every mutating API call goes through one
guard that refuses: any write under `.github/workflows/` that is not the
caller file being created/updated on the welcome branch; any delete
under `.github/workflows/`; any branch creation other than the welcome
branch. The client has no merge call at all. The L3 suite proves, across
every case including malformed and hostile inputs, that the only
`.github/workflows/` write ever issued is the caller file on the
welcome branch, and no merge is ever issued.

**R9 Processing model.** Flows run synchronously inside the request and
respond with 2XX within GitHub's 10-second window (the verdict flow is
3–8 API calls; the welcome flow is up to ~9 per repository, R3; the
queue the docs recommend is deliberately not built in v1 — a missed
delivery is recovered by manual redelivery, R-H7). Handlers are
idempotent under **sequential** redelivery (welcome-skip, merged-skip,
dispatch-skip, comment-updated-in-place; GitHub reuses the delivery
GUID on redelivery, though the receiver does not key on it);
concurrently duplicated deliveries are not atomic — they converge via
the caller's per-PR concurrency group and the marker-based comment
update instead of a receiver-side lock. `GET /healthz` answers 200 for
deploy probes. Unexpected errors are logged to stdout and answered
with 5XX; v1 retries nothing.

## 4. Acceptance criteria

Each row is proven at the lowest layer that can prove it (section 5);
"documented payload" replaces the master's "recorded webhook" per the
owner decision. Master ACs in §4 of the convergence REQUIREMENTS map
1:1 where wording is unchanged.

| Req | Accepted when |
| --- | --- |
| R1 | A correctly signed delivery is processed; a wrong, missing or malformed signature gets 401 and the fake GitHub API records **no** request |
| R2 | Each routed event/action reaches its flow; every ignored action (incl. `installation` deleted, `pull_request` closed, `workflow_run` requested) causes no API call |
| R3 | A documented `installation.created` yields exactly one PR whose branch holds the rendered caller (pinned engine repo+SHA, valid YAML passing the m6b `check_caller`) and the skeleton at the config path, targeted at the default branch; the same delivery again changes nothing; a repo in `repositories_added` gets the same welcome PR; a delivery replayed after the welcome PR was merged changes nothing (both files already present on the default branch); a stale branch with a closed PR is refetched from the current default HEAD before reuse; the default branch is never written and no merge is issued |
| R4 | A PR delivery with the config on the default branch dispatches the default-branch caller once with the four string inputs; the same delivery again does not dispatch a second run; without config, no dispatch and no comment; a fork PR dispatches nothing; a setup PR that adds the config (not yet on the default branch) dispatches nothing; a PR that edits the caller or the pin still gets the default-branch dispatch; a dispatch failure (workflow renamed) posts the failure line naming the workflow file |
| R5 | A successful completed run posts the artifact's `comment.md` byte for byte; a second app-dispatched run for the same PR updates the same comment in place (a manual re-run of any run posts nothing); an oversized or undecodable file posts the fallback line; a failed run, a cancelled-on-current-head run, a `startup_failure` run (resolved via inputs or run name), a missing artifact, a download failure and a malformed zip each post the failure line naming the run; any run on an old head posts nothing; a run of any other workflow path posts nothing; a run whose sender is not the app bot (a writer's manual dispatch, a `ghost` sender) posts nothing; a forged correlation record posts nothing and touches no other comment; a comment whose marker names a different installation/repo/PR is never updated; a record from attempt 1 against an attempt-2 completion of the same run id validates |
| R6 | Every API call in every case carries the minted installation token; the RS256 JWT verifies against the test key with the documented claims; no source file under `app/receiver/` matches `GITHUB_TOKEN`; two fresh receiver instances complete one PR's flow across a simulated redeploy; a missing configuration value fails startup naming it; an engine SHA that is not 40 hex or an engine repository that is not `owner/repo` fails startup naming the format rule |
| R7 | Every constant above is pinned by a named test (and a contract test fails if the config name drifts from the engine's `CONFIG_FILENAME`); the failure line and the fallback line embed the marker triple; the rendered caller passes the m6b suite's `check_caller` and each placeholder appears exactly once; the receiver's required permissions equal the manifest's `default_permissions` after excluding metadata (reusing `check_manifest`/`CANONICAL`) with `issues` write among them |
| R8 | Across the whole L3 matrix, the only `.github/workflows/` write is the caller file on the welcome branch; no delete or merge is issued; a guard-unit mutation (drop the branch check) fails a named test |
| R9 | Every flow responds 2XX; the unexpected-error path answers 5XX and logs; `GET /healthz` answers 200 |

Explicitly **not** accepted by this ticket (staged; owner-approved):
the staging J0 run (DC-25); live verification of dispatch-input
surfacing, `installation_repositories` semantics and `startup_failure`
(DC-26); real recorded webhooks and the dev-app cases 3.1–3.17
(DC-33); the upload of report/comment/fidelity artifacts (DC-32); the
rendering of `comment.md` (DC-16).

## 5. Testing plan

Layers per the test-development skill; every behaviour at the lowest
layer that can prove it. Determinism throughout: fixed injected clock,
no sleeps (all flows are synchronous request/response), loopback-only
network, RSA test keys generated in-process.

- **L1 unit** (`tests/unit/test_receiver_*.py`): signature gate;
  routing table; marker build/scan (own triple matched, other triples
  rejected, forged content ignored); correlation-record validation
  (field table + webhook/repository/run checks, forged record
  rejected); the verdict decision table (origin × conclusion × staleness ×
  artifact presence → verdict / failure line / fallback / silence);
  welcome rendering (placeholders, pinned `@40-hex` SHA, `check_caller`
  compliance, skeleton bytes); app JWT (RS256 verified with the public
  key, documented claims); deployment config validation; write-guard
  rules.
- **L2 contract** (`tests/integration/test_receiver_contract.py`),
  reusing the existing suites' exported checkers (design-doc rule:
  M7b consumes their contracts rather than duplicating them):
  `check_manifest`/`CANONICAL` for the permission set; `check_caller`
  and the placeholder-count test for the rendered caller;
  `check_correlation_record` for the record's shape; the no-`GITHUB_TOKEN`
  grep over `app/receiver/`; every `contract.py` constant pinned with
  named mutations (wording changed, name renamed, marker reshaped);
  config-name sync with `engine/config.py`.
- **L3 subsystem**
  (`tests/integration/test_receiver_subsystem.py`): a fake GitHub API —
  an in-process stdlib HTTP server implementing the documented endpoint
  subset (installation tokens, repo, refs, contents GET/PUT, pulls,
  dispatches, runs, artifacts incl. the 302 zip redirect, issue
  comments, PR GET), recording every request — plus the **real**
  receiver server over loopback HTTP. Inputs are documented payloads
  (fixtures under `tests/fixtures/webhooks/` with a README citing the
  docs page each shape comes from; DC-33 later swaps in real
  recordings). The matrix covers every AC in section 4, including
  redelivery, two PRs at once, the two-instance redeploy continuity,
  and the R-H8 sweep over every case.
- **Hand mutation checks** (master REQUIREMENTS §5): weaken the
  signature check → R1 tests fail; unpin the engine SHA in the
  rendered caller → the caller contract fails; edit the posted comment
  text in the receiver → the verbatim byte-for-byte L3 case fails.
- **CI**: the new suites join `ci.yml`'s pytest list and the CI
  contract's `CI_TEST_FILES`; `cryptography` joins the pinned install
  and `DEPS` (the receiver's single third-party dependency: RS256 for
  the app JWT; everything else is stdlib).

## 6. Implementation plan

Each step is tests-first, watched red for the named reason, then green;
the code reviewer passes on each test and each code change before the
next step.

1. This REQUIREMENTS.md → verify: system-design-reviewer finds no new
   findings.
2. Design doc M7b section + step file + `python
   scripts/regenerate_step_index.py` exits 0 → verify: reviewer clean.
3. `contract.py` + the L1 signature test (red: module absent) →
   signature verification (green) → verify: the R1 rows pass.
4. L1 routing table test (red) → `events.py` routing (green) → verify:
   the R2 rows pass.
5. L1 marker + record-validation tests (red) → `contract.py` marker
   build/scan + `records.py` validation (green).
6. L1 verdict-table test (red) → the decision function (green).
7. L1 welcome-rendering + config tests (red) → rendering + `config.py`
   (green).
8. L1 JWT test with a real RSA key (red: no `cryptography` install
   yet) → `jwt.py` (green) → verify: token verified end to end.
9. L2 contract suite (red) → aligns constants, reuses the m6b/M7a
   checkers (green) → verify: every constant mutation is reported.
10. The fake GitHub API + the L3 matrix one case at a time (each red:
    the handler or client piece it exercises is absent) → `github.py`
    client with the write guard, `handlers.py`, `main.py` (green) →
    verify: the section-4 matrix passes, including the R-H8 sweep.
11. CI wiring (`ci.yml`, `CI_TEST_FILES`, `DEPS`) (red: lists out of
    sync) → verify: the CI contract passes; full suite green locally
    (Windows caveat: local failures on ported suites trust CI).
12. One PR (Context section for the Product Owner), the Jira
    hand-off comments (DC-24 disposition; DC-32 + DC-16 contracts; the
    dev-test-plan updates: the caller-name clash line resolved **and**
    the fork cross-reference corrected — DC-24 covers the fork case in
    its fake-API matrix per this spec, not "recorded-webhook tests"),
    watch checks and reviews, do not merge.

## Third-party facts (verified 2026-11-29, official docs)

| Fact | Source |
| --- | --- |
| `x-hub-signature-256` = `sha256=` + HMAC-SHA256 hex of the raw body with the webhook secret; constant-time comparison; stdlib `hmac`/`hashlib` in GitHub's own Python example | [Validating webhook deliveries](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) |
| Delivery headers `X-GitHub-Event`, `X-GitHub-Delivery`; redelivery reuses the same delivery GUID | [Webhook events and payloads](https://docs.github.com/en/webhooks/webhook-events-and-payloads), [Best practices](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks) |
| A delivery must get 2XX within 10 seconds or it is marked failed; the docs suggest a queue; recovery is manual redelivery | [Best practices](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks) |
| App JWT: RS256, header `{"typ": "JWT", "alg": "RS256"}`, `iss` = client ID or app ID, `iat` 60s in the past recommended, `exp` ≤ 10 minutes, PEM key, `Authorization: Bearer` | [Generating a JWT](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-json-web-token-jwt-for-a-github-app) |
| Installation token: `POST /app/installations/{id}/access_tokens` with the app JWT; expires after 1 hour; scoped to the installation's repositories | [Installation access tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) |
| Contents PUT: `message` + base64 `content` required, `branch` optional **defaulting to the default branch** (so the receiver must always pass the branch — R-H8), `sha` required when updating; the workflows permission is what allows `.github/workflows` writes; GET takes `ref` | [Repository contents](https://docs.github.com/en/rest/repos/contents) |
| Branch creation: `POST /repos/{o}/{r}/git/refs` `{ref: "refs/heads/…", sha}`; ref must start with `refs` and have two slashes; `GET /repos/{o}/{r}/git/ref/heads/{branch}` returns `object.sha` | [Git references](https://docs.github.com/en/rest/git/refs) |
| Pulls: create needs `title`+`head`+`base` (plain branch name same-repo); list supports `head=owner:branch` and `state`; PR object: `number`, `head.sha`, `head.repo.fork` | [Pulls](https://docs.github.com/en/rest/pulls/pulls) |
| Dispatch: `workflow_id` accepts the workflow **file name**; `ref` required (branch or tag); inputs are string-valued, max 25 | [Actions workflows](https://docs.github.com/en/rest/actions/workflows) |
| Workflow run object: `id`, `name`, `path`, `run_number`, `status`, `conclusion`, `workflow_id`, `run_attempt`, `head_branch`, `head_sha`, `artifacts_url`, `html_url`; the webhook event's activity types are `requested`/`in_progress`/`completed`; conclusion values are not formally enumerated in one place — so the receiver treats "not `success`" as the failure path and DC-26 verifies live | [Webhook events and payloads](https://docs.github.com/en/webhooks/webhook-events-and-payloads), [Workflow runs](https://docs.github.com/en/rest/actions/workflow-runs) |
| Artifacts: `GET /repos/{o}/{r}/actions/runs/{run_id}/artifacts` (fields `id`, `name`, `size_in_bytes`, `expired`); download `GET /repos/{o}/{r}/actions/artifacts/{id}/zip` → 302 to a URL valid for 1 minute | [Artifacts](https://docs.github.com/en/rest/actions/artifacts) |
| Comments: create `POST /repos/{o}/{r}/issues/{n}/comments` `{body}`; list with `per_page`/`page`; update `PATCH /repos/{o}/{r}/issues/comments/{id}`; creating/updating requires the **Issues repository permission (write)** — PR conversation comments are issue comments, so the manifest must request `issues: write` (R7) | [Issue comments](https://docs.github.com/en/rest/issues/comments) |
| Webhook payloads include `sender` — "a GitHub user" — for most payloads, identifying the user who triggered the event, occasionally the `ghost` placeholder; handlers must not assume it always names the cause | [Webhook events and payloads](https://docs.github.com/en/webhooks/webhook-events-and-payloads) |

**Facts verified at DC-26 (2026-12-09):**

- **`sender.login` for app-dispatched runs** = `design-compare[bot]`.
  The origin gate works as written; the "fail closed" caveat is lifted.
- **`inputs` in `workflow_run` payload** = NOT present (GitHub REST API
  schema). The second PR-resolution source is a silent no-op.
- **`head_sha` for app-dispatched runs** = default branch tip, NOT PR
  head SHA. `list_runs_for_head(full_name, pr_head_sha)` never finds
  app-dispatched runs; the concurrency group is the safety net.
- **`installation_repositories` `selected → all`** = `repositories_added`
  is empty; receiver skips such deliveries (R3 empty-array guard).
- **Redelivery GUID reuse** = confirmed, non-load-bearing (R9).

**Facts pending live evidence:**

- **`run-name` for `startup_failure`** — expected rendered; needs live
  evidence (trigger `startup_failure`, inspect `workflow_run.name`).
- **Artifact retention across re-run attempts** — expected retained;
  needs live evidence. Already handled in code.

Redelivery's GUID reuse is documented but not load-bearing (R9).

## Out of scope

Deploying to Cloud Run and the staging J0 run (DC-25); live
verification of the hedged semantics (DC-26); real recorded webhooks
and the development-app cases (DC-33); producing/uploading the report,
`comment.md` and `fidelity.json` artifacts (DC-32); rendering
`comment.md` and its marker (DC-16); an `installation` `selected`
→ `all` selection mode (repositories arrive in the delivery today; the
`all`-selection semantics are DC-26's); queueing, auto-retry, and
anything the marketplace later needs (M8).
