---
id: m7d_semantics_verification
depends_on:
  - m7c_cloud_run_staging
---

# M7d: Semantics verification (DC-26)

Goal: resolve every GitHub semantic the M7b requirements hedged, record
the evidence, update the receiver code and documentation where reality
diverges, and fix three DEPLOY.md issues found during the 2026-12-09
staging deploy.

## Deliverables

- `app/cloudbuild.yaml` — Cloud Build config for the receiver image
  (Dockerfile not at workspace root; `gcloud builds submit --tag` does
  not support `--file` for a non-root Dockerfile).
- `app/DEPLOY.md` — step 4 build command fixed; step 6 smoke test
  replaced with POST /webhook → expect 401; routing propagation
  warning added; J0 checklist first item updated.
- `app/receiver/handlers.py` — inline comments for F5 (inputs not in
  payload) and F8 (head_sha = default branch tip, skip a no-op).
- `.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md` —
  "Facts deliberately not relied on" updated with verified findings;
  F6 and F7 marked pending live evidence.
- `docs/SYSTEM_DESIGN-design-compare.md` — `## M7d` section added.

## Verified facts

| ID | Fact | Finding |
| -- | ---- | ------- |
| F1 | GitHub accepts non-resolvable webhook host | YES (placeholder.invalid accepted in 2026-12-09 registration) |
| F2 | Redirect code expiry | Single-use, 1-hour bound (docs) |
| F3 | Webhook-secret rotation | Settings-page overwrite works blind (docs) |
| F4 | sender.login for app-dispatched runs | design-compare[bot] (GitHub community docs) |
| F5 | inputs in workflow_run payload | NOT present (GitHub REST API schema) |
| F8 | head_sha for app-dispatched runs | Default branch tip (GitHub Docs: GITHUB_SHA for workflow_dispatch) |
| F9 | installation_repositories selected→all | repositories_added empty (GitHub webhook docs) |
| F10 | Redelivery GUID reuse | Confirmed, non-load-bearing |

## Pending live evidence

| ID | Fact | How to verify |
| -- | ---- | ------------- |
| F6 | run-name for startup_failure | Deploy caller with bad engine SHA; inspect workflow_run.name in delivery log |
| F7 | Artifact retention across re-run attempts | Re-run a failed job; GET artifacts for the run |

## Implementation notes (2026-12-09)

Implemented in PR #7, branch `dc26-semantics-verification`.
No receiver logic changes: all confirmed facts match M7b assumptions.
F5 and F8 add explanatory comments only. DEPLOY.md fixes all confirmed
by the 2026-12-09 staging deploy experience (comment 12963 on DC-26).
F6/F7 require owner live verification; documented in REQUIREMENTS.md
as pending live evidence. Not added to J0 checklist (no requirement
demands it; existing checklist items 8/10 cover F7 indirectly).
