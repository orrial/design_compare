---
id: m7a_app_registration
depends_on: []
---

# M7a: GitHub App registration artifact + minimal permissions (DC-23)

Goal: make the GitHub App registration exact and checkable before the
owner performs it. GitHub offers no API to create an app, so the repo
carries the canonical manifest (used via GitHub's manifest web flow),
an L2 contract test pinning the permission block to exactly the minimal
set (R-H4), and the operator runbook. The registration click-through
itself is an owner action after merge.

Atomic stages (each verifiable on its own):

1. Design doc M7a section (To Be state: manifest-as-contract,
   permission→event→flow mapping, why manifest flow, why
   private/undeclared, metadata implicit). Verify: matches REQUIREMENTS
   §3 H; no reviewer contradictions.
2. Contract test `tests/integration/test_app_manifest_contract.py`,
   written first and watched red (artifact absent). Verify: failure
   names the missing artifact.
3. `app/manifest.json` (minimal permissions as GitHub manifest values —
   contents/actions/pull_requests all `write`, metadata implicit,
   `default_events` ["pull_request", "workflow_run"] with the
   installation events implicit, `public: false`, active webhook with a
   `placeholder.invalid` URL, no key beyond the canonical set — GitHub
   generates the webhook secret itself) + `app/REGISTRATION.md`
   (operator steps, one-hour bound, conversions exchange, key custody,
   secret handling, verification checklist). Verify: contract test
   green; negative (tampered-manifest) cases each fail naming the
   violation.
4. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-23 (parent DC-6, blocks DC-24); REQUIREMENTS
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
M7a + §3 H (R-H1..R-H7); ACs in
`.requirements/20261125T164832Z_github_app_registration/REQUIREMENTS.md`.

## Implementation notes

- Landed 2026-11-25 on branch `dc-23-app-registration` (PR to `main`):
  `app/manifest.json`, `app/REGISTRATION.md`,
  `tests/integration/test_app_manifest_contract.py` (12 contract
  cases), `tests/unit/test_app_register_page.py` (HTML round-trip),
  `scripts/make_register_page.py`, `scripts/regenerate_step_index.py`,
  this step file, and the M7a section in
  `docs/SYSTEM_DESIGN-design-compare.md`.
- GitHub facts verified against official docs 2026-11-25 (manifest
  form-POST flow, `write` value semantics, metadata + installation
  events implicit, webhook secret auto-generated, one-hour bound);
  recorded in the design doc section and the task REQUIREMENTS.
- Review flow: code reviewer REQUEST-CHANGES → fixed (frontmatter
  strictness with a rejection probe, kebab mutation ids, runbook
  loopback binding + PowerShell `curl` warning, `127.0.0.1`
  redirect_url, project REQUIREMENTS committed alongside). Design
  reviewer found a real blocker (raw JSON quotes truncate the hidden
  input's value) → fixed with the committed generator + round-trip
  unit test.
- The registration itself is the owner's operator action from
  `app/REGISTRATION.md`; DC-23 closes when the completion checklist
  there is filled in.
