# Webhook payload fixtures (documented shapes — not real recordings)

Owner decision (DC-24, 2026-11-29): no recorded webhooks exist yet, so
the receiver's tests run against GitHub's **documented payloads** —
hand-built JSON in the shapes the documentation defines — delivered to
the real receiver over loopback HTTP against a fake GitHub API. DC-33
later records real deliveries with the development app and swaps them
in (or adds them); DC-26 verifies the live semantics this only models.

Every file here is a canonical delivery body. Tests mutate copies in
Python (fork PRs, other conclusions, stale heads, forged markers) —
the files stay minimal so each documents one documented shape.

**Modelling choice to settle at DC-26:** the fake GitHub records a
dispatched run's `head_sha` as the PR head the dispatch carried; live
GitHub may record the dispatched ref's (default-branch) tip instead.
The receiver therefore judges staleness by the resolution source's
head SHA (record/inputs/run-name), not the webhook's field — see the
task REQUIREMENTS' parked-facts list.

| File | Event/action | Shape source |
| --- | --- | --- |
| `installation.created.json` | `installation` / `created` | docs.github.com "Webhook events and payloads" → installation (top-level `repositories` array of repository objects; `installation` object) |
| `installation_repositories.added.json` | `installation_repositories` / `added` | same page → installation_repositories (`repositories_added`, `repositories_removed`, `repository_selection`) |
| `pull_request.opened.json` | `pull_request` / `opened` | same page → pull_request; nested `pull_request.head.{sha,ref,repo}` / `repository.default_branch` per the REST "Get a pull request" schema (`fork` boolean on the repo object) |
| `pull_request.synchronize.json` | `pull_request` / `synchronize` | same page → pull_request (`before`/`after` top-level parameters) |
| `workflow_run.completed.json` | `workflow_run` / `completed` | same page → workflow_run (`workflow`, `workflow_run` objects); nested fields per the REST "Workflow run" schema (`path`, `conclusion`, `head_sha`, `run_attempt`, …) |

Common to all: `action`, `repository`, `installation`, `sender`
(docs.github.com same page → "Common webhook payload properties";
`sender` may be `ghost` in live deliveries — the origin gate fails
closed on it, R5). The delivery headers (`x-github-event`,
`x-github-delivery`, `x-hub-signature-256`) are added by the tests;
the signature scheme is docs.github.com "Validating webhook
deliveries".

Shared values so suites stay consistent: installation id `12`,
repository `orrial/project` (default branch `main`), pull request `7`
(head SHA `aaaa…a`, 40 hex), caller run id `1234` attempt `1`, engine
`orrial/design_compare` at `bbbb…b`, app bot login
`orrial-design-compare[bot]`.
