---
id: m8_publish_runbook
depends_on: []
---

# M8 — Publish runbook: enable install-URL and docs (DC-27)

**Goal:** execute the M8 publish sequence as deliberate operator actions (R-I2):
make the GitHub App publicly installable, protect the default branch, tag the
first release, document the per-release maintenance procedure.

**Scope (after owner scope change, 2026-11-29):** "making the engine public"
moved to DC-31/DC-39. This step covers the install-URL flip, the branch-
protection and release-tagging checklist, and the deployment runbook.

## Code changes

| File | Change |
|------|--------|
| `app/manifest.json` | `"public": false` → `"public": true` |
| `tests/integration/test_app_manifest_contract.py` | `CANONICAL["public"]` → `True`; mutation renamed `"app-made-private"` |
| `app/DEPLOY.md` (new) | Staging J0 checklist, M8 publish runbook, per-release checklist, runner retirement standing item |
| `app/REGISTRATION.md` | Remove "keep private until M8" instruction |
| `docs/SYSTEM_DESIGN-design-compare.md` | Record M8 public-install decision |

## Decisions

- **Why `manifest.json` reflects the live app setting**: the manifest is the
  canonical registration input and the source of truth for the contract test.
  Keeping it at `false` after the app is made public would mean the pinned
  registration artifact contradicts the live app — a future re-registration
  would create a private app by mistake.

- **Why the mutation flips from `app-made-public` to `app-made-private`**: the
  contract test proves every field is as required. Once `public: true` is the
  required value, `public: false` is the violation to catch.

- **Why DEPLOY.md, not a section in REGISTRATION.md**: REGISTRATION.md covers
  the one-time registration flow; DEPLOY.md covers ongoing operations. Mixing
  them would make both harder to follow.

## Implementation notes (2026-12-09)

- All 17 manifest contract tests pass after the two-file change.
- DEPLOY.md covers all four scope items from Jira comments 12875, 12877, 12937:
  Staging J0 (Issues permission), M8 runbook (branch protection, v0.1.0 tag),
  per-release (`DC_ENGINE_SHA` bump), runner retirement.
- The step index regeneration was run after adding this file.
