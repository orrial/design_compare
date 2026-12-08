# REQUIREMENTS — M7a: GitHub App registration artifact + minimal permissions (DC-23)

Task-level requirements derived from the project REQUIREMENTS
(`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`, §3 H,
M7a) and Jira DC-23. Requirements of the project are NOT changed here —
this file specifies the in-repo deliverable that makes the registration
exact and checkable.

Third-party facts below were verified against official GitHub Docs on
2026-11-25 (manifest flow, parameter names, permission value enums,
event subscription semantics, webhook secret handling, public flag).
Where common blog knowledge contradicts the docs, the docs won.

## As Is

- No GitHub App exists; the repo carries no registration artifact. The
  app's required capabilities are fixed only as prose in REQUIREMENTS
  §3 H (R-H1..R-H7) and on Jira (DC-23, DC-24): contents read/write,
  actions write, pull_requests write, metadata read; webhook events
  installation / installation_repositories / pull_request / workflow_run.
- Nothing in the repo pins that permission set as a checkable contract,
  so nothing prevents scope creep at registration time and the M7b
  receiver work has no canonical source to contract-check against.
- `docs/SYSTEM_DESIGN-design-compare.md` has no M7a section (design doc
  is partial by convention; M7a is uncovered).
- Board state: DC-23 is To Do; its only link is outbound (blocks DC-24).
  No issue blocks DC-23. The REQUIREMENTS dependency note "M7 depends on
  M6's workflow" attaches to M7b/c/d (dispatch verification, staging J0
  run), not to the registration scope of M7a.

## To Be

- The repo carries `app/manifest.json` — the canonical GitHub App
  manifest for registration via GitHub's manifest web flow — encoding
  exactly the minimal permission set: `default_permissions`
  {"contents": "write", "actions": "write", "pull_requests": "write"}
  (in the manifest format the literal `write` is what the settings UI
  renders as "Read and write"). Metadata read is held by every app
  implicitly and cannot be requested in a manifest, so it is
  deliberately absent; the exchange response adds it itself.
  `default_events` is exactly ["pull_request", "workflow_run"]:
  `installation` and `installation_repositories` are delivered to every
  app and cannot be subscribed manually, so listing them would be dead
  weight. `public` is `false` explicitly (installable only on the
  owner's account until M8). The webhook is active with a
  `placeholder.invalid` URL until the M7c staging deploy; GitHub
  generates the webhook secret itself — the manifest cannot carry one —
  and it exists only in the conversion exchange response.
- `tests/integration/test_app_manifest_contract.py` (L2 contract, the
  repo's real/mutations shape) pins the artifact: the manifest equals
  the canonical registration input key by key. An extra permission, a
  removed permission, a changed value, an added/removed event, a
  flipped public flag, a disabled webhook, a missing key, or any
  unexpected key (a sneaked secret among them) fails. Exact equality,
  not a superset check: R-H4 says "minimal".
- `app/REGISTRATION.md` gives the operator (owner) the exact steps:
  local code capture, the manifest form POST, the one-hour bound, the
  conversions exchange, what to store operator-side immediately (pem,
  webhook secret, client id/secret), what to record here (non-secrets
  only), the permissions-page verification, and the M7c webhook-URL
  handoff. The app display name is typed at GitHub's confirmation page
  (a brand choice) and is deliberately not in the manifest.
- The design doc gains the M7a section: the manifest-as-contract idea,
  permission→event→flow mapping, why the manifest flow (GitHub has no
  API to create apps; a human confirms in a browser), why
  private/undeclared now, metadata implicit, and how M7b consumes the
  artifact.
- The actual GitHub-side registration is an operator action performed by
  the owner from the runbook after this PR lands. The PR delivers the
  artifacts; it cannot click GitHub's button.

## Requirements

1. `app/manifest.json` encodes the minimal permission set exactly, the
   two subscribable events, explicit `public: false`, an active webhook
   with the documented placeholder URL, and no key beyond the canonical
   set.
2. The contract test fails on each of: an extra permission; a removed
   permission; a permission value weakened (`contents`: "read"); an
   extra event; a removed event; `public` flipped to `true`; the
   webhook disabled; a missing canonical key; an unexpected key at any
   level (including a sneaked secret); the webhook URL changed without
   a contract change.
3. `app/REGISTRATION.md` documents every operator step: the local code
   capture and form POST, the one-hour flow bound, the conversions
   exchange and its once-only credentials, the operator-side secret
   store, the permissions-page verification checklist, the completion
   checklist (non-secrets only), and the M7c webhook-URL handoff that
   updates manifest + test together.
4. The design doc's M7a section records the To Be state and the why
   (manifest flow, private/undeclared, metadata implicit, installation
   events implicit) and cross-references REQUIREMENTS §3 H and DC-24's
   consumption of the artifact.
5. `.system_design/steps/` step file for this task exists and
   `scripts/regenerate_step_index.py` validates the graph and writes
   `INDEX.md` (gitignored), exiting 0.

## Acceptance Criteria

- **R1**: `python -m pytest tests/integration/test_app_manifest_contract.py`
  passes on the committed tree; the manifest's permission block is
  exactly {"contents": "write", "actions": "write",
  "pull_requests": "write"}; events are exactly
  ["pull_request", "workflow_run"]; public is false; no key outside the
  canonical set exists.
- **R2**: each parametrized tampered-manifest case fails with a message
  naming the offending path and the contract's expectation.
- **R3**: REGISTRATION.md covers every operator step above and records
  secrets nowhere in the repo.
- **R4**: design doc section exists; the design reviewer finds no
  contradiction between it, REQUIREMENTS §3 H, and the manifest
  artifact.
- **R5**: `python scripts/regenerate_step_index.py` exits 0 and the step
  file's `depends_on` graph validates.

## Testing Plan

- Layer: L2 contract (static contract document; no infra, no network,
  milliseconds). Per the test-development allocation rule no higher
  layer re-proves these claims; the staging J0 run (M7c/DC-25) is the
  product-level proof the registration actually works.
- TDD: write the contract test first against the canonical input,
  watch it fail because the artifact is absent; add the manifest and
  watch the real-file test pass; append the mutation cases and watch
  each fail because the validator is still a stub (empty problem
  list); then implement the validator and watch everything pass.
- Determinism: no clock, no network, no randomness; the test reads the
  file at a fixed repo-relative path.
- Mutation sanity: the canonical-equality validator is two-sided by
  construction (missing and extra keys both fail), and the mutation
  cases prove it per rule; running a mutation tool on a single test
  module would re-prove the same property.

## Implementation Plan

1. This REQUIREMENTS.md → verify: fact-verification pass done; design
   reviewer pass clean.
2. Design doc M7a section → verify: matches R-H* and the verified
   manifest facts; no contradictions.
3. `.system_design/steps/` step file + `scripts/regenerate_step_index.py`
   → verify: script exits 0. (Done.)
4. Contract test, real-file case (red: artifact absent) → verify:
   failure names the missing file.
5. `app/manifest.json` + `app/REGISTRATION.md` → verify: real-file case
   green.
6. Mutation cases appended (red: validator stub) → verify: each fails
   on an empty problem list. Full validator → verify: R1 + R2 green.
7. system-design-reviewer pass (requirements + design doc + manifest
   against verified facts), then code-reviewer pass (requirements
   coverage + quality) → verify: no new findings.
8. Branch `dc-23-app-registration`, commit (only this task's files; the
   worktree's pre-existing uncommitted work stays out), push, PR; Jira
   comment on DC-23 with implementation notes + operator handoff; watch
   checks and review comments; do not merge.
