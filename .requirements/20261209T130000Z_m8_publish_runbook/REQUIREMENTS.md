# DC-27 M8 — Publish runbook: enable install-URL and docs

## As Is

- `app/manifest.json` has `"public": false`, restricting GitHub App installation to the
  owner's organisation only. No one outside the `orrial` organisation can install it.
- The contract test (`test_app_manifest_contract.py`) pins `public: False` and treats
  `public: True` as a contract violation (mutation `"app-made-public"`).
- `app/REGISTRATION.md` tells the operator to keep the app private until "the M8 publish
  runbook says otherwise". No M8 runbook exists.
- `app/DEPLOY.md` does not exist. The per-release `DC_ENGINE_SHA` bump rule, the
  branch-protection step, and the Issues-permission confirmation have no written home.
- No `v0.1.0` release tag exists on the engine repo.
- The engine repo is already public (DC-39/DC-31, 2026-12-08).
- DC-25 (M7c staging deploy + J0 run) is Done — the receiver is live.

## To Be

- `app/manifest.json` has `"public": true`, enabling anyone to install the app from the
  GitHub App settings URL.
- The contract test pins `public: True` and treats reverting to `public: False` as a
  contract violation.
- `app/DEPLOY.md` exists and covers: enabling the install-URL in GitHub App settings,
  setting up branch protection with the required status checks, tagging the first
  release (`v0.1.0`), confirming the Issues permission is approved, the per-release
  `DC_ENGINE_SHA` bump checklist, and the runner image retirement standing item.
- `app/REGISTRATION.md` no longer tells the operator to keep the app private.
- The SYSTEM_DESIGN records that the app is publicly installable as of M8.

## Requirements

1. `app/manifest.json` MUST have `"public": true`.
2. `tests/integration/test_app_manifest_contract.py` MUST pin `public: True` in
   `CANONICAL` and MUST treat `public: False` as a contract violation via a mutation.
3. `app/DEPLOY.md` MUST exist and MUST contain:
   a. A **Staging J0 checklist** section — verify the webhook URL is live and the Issues
      permission is approved by the installing user.
   b. An **M8 publish runbook** section — step-by-step operator actions to: (i) set
      `public: true` in GitHub App settings, (ii) enable the install URL, (iii) set up
      branch protection with required status checks, (iv) tag the `v0.1.0` release.
   c. A **Per-release checklist** section — bump `DC_ENGINE_SHA` in the Cloud Run service
      config and tag the new engine release.
   d. A **Runner image retirement** standing-item note.
4. `app/REGISTRATION.md` MUST NOT instruct the operator to keep the app private.
5. `docs/SYSTEM_DESIGN-design-compare.md` MUST record the M8 public-install decision.

## Acceptance Criteria

- AC-1 (R-1): `app/manifest.json` contains `"public": true`.
- AC-2 (R-2): `test_the_committed_manifest_is_the_canonical_registration_input` passes
  with the updated manifest and updated CANONICAL.
- AC-3 (R-2): The mutation table contains a `"app-made-private"` entry (with
  `{"public": False}`) that the contract rejects.
- AC-4 (R-2): The old `"app-made-public"` mutation is removed (it now represents a
  legitimate state, not a violation).
- AC-5 (R-3): `app/DEPLOY.md` exists and contains sections: "Staging J0 checklist",
  "M8 publish runbook", "Per-release checklist", "Runner image retirement".
- AC-6 (R-3c): "Per-release checklist" names `DC_ENGINE_SHA` and the Cloud Run service
  update step.
- AC-7 (R-3c): "Per-release checklist" includes tagging a release with `v` + ENGINE_VERSION.
- AC-8 (R-3b): "M8 publish runbook" lists the required status checks to protect:
  `unit-and-contract-tests`, `lint-and-types`, `engine-browser-tests`,
  `report-browser-check`, `design-compare-dry-run-check`.
- AC-9 (R-4): `app/REGISTRATION.md` does not contain the phrase "until the M8 publish
  runbook says otherwise" (or equivalent private-until-M8 instruction).
- AC-10 (R-5): `docs/SYSTEM_DESIGN-design-compare.md` no longer says `public` is `false`
  for the app without qualification — it records the M8 decision.

## Testing Plan

Layer L2 (contract): the manifest contract test pins the exact registration input.
Only two tests are affected — the equality pin and the mutation table. No new test
files are needed.

Test cases:
1. **T-1 (AC-2)**: Run `pytest tests/integration/test_app_manifest_contract.py -k
   "canonical"` — must pass with the updated CANONICAL and manifest.
2. **T-2 (AC-3, AC-4)**: Run the full manifest contract suite — `app-made-private`
   mutation must fail (correctly caught); no `app-made-public` mutation.
3. **T-3 (smoke)**: Run `pytest tests/integration/test_app_manifest_contract.py` —
   all tests green.

## Implementation Plan

Step 1 — Update the manifest contract test (write the failing test first):
- In `CANONICAL`, change `"public": False` → `"public": True`.
- Replace mutation `("app-made-public", ...)` with `("app-made-private", lambda m: m.update({"public": False}))`.
- Verify: T-2 fails at this point (manifest still has `false`, CANONICAL now says `True`).

Step 2 — Update `app/manifest.json`:
- Change `"public": false` → `"public": true`.
- Verify: T-1, T-2, T-3 all pass.

Step 3 — Create `app/DEPLOY.md`:
- Write the M8 publish runbook with all four required sections.
- No test harness covers this file; correctness verified by reading.

Step 4 — Update `app/REGISTRATION.md`:
- Remove the "Keep the app private until M8" instruction.
- Verify: T-3 still passes (the manifest contract test reads REGISTRATION.md).

Step 5 — Update `docs/SYSTEM_DESIGN-design-compare.md`:
- Update the sentence about `public: false` to record M8's decision.

Step 6 — Create `.system_design/steps/m8_publish_runbook.md`.
