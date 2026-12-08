---
id: m7a_workflows_permission
depends_on:
  - m7a_app_registration
---

# M7a follow-up: the Workflows permission and organization registration (DC-24)

Goal: let the welcome pull request add the caller workflow (R-H1), and let the
registered app be installable on the organization's repositories.

Atomic stages (each verifiable on its own):

1. Manifest contract gains `workflows: write` with two breaking cases, watched
   red; then `app/manifest.json`.
2. A unit test ties the registration page's address to the organization named
   in the manifest's `url`, watched red; then `scripts/make_register_page.py`.
3. A contract test holds the runbook's verification table to the manifest,
   watched red; then `app/REGISTRATION.md`.
4. R-H4 wording, design document M7a section, dev test plan.

## Implementation notes

- Registering the app stays an owner action; nothing was registered.
- The permission's need rests on GitHub's documentation. Dev test case 3.1 is
  the first live proof.
