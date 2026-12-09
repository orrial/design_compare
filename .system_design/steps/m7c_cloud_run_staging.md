---
id: m7c_cloud_run_staging
depends_on:
  - m7b_receiver_service
  - m6b_reusable_workflow
  - m6a_config_schema
---

# M7c: Cloud Run staging deploy + staging J0 run (DC-25)

Goal: everything the first real end-to-end install (J0) needs — the
receiver's container image (`app/Dockerfile`), the operator runbook
(`app/DEPLOY.md`: Artifact Registry build, Cloud Run deploy with
Secret Manager env vars, the placeholder → real webhook URL swap, the
J0 checklist) — plus the two workflow fixes the first project exposed:
`uv` installed in the reusable workflow and dry-run check (the first
project's `app_start_command` is `uv run …`, `uv` is absent on
`ubuntu-26.04`), and `app_start_seconds` in the project config (the
60 s readiness default cannot cover a 70–90 s cold build). The
operator runs the deploy and J0 from the runbook; the code changes are
verifiable in CI.

Atomic stages (each verifiable on its own):

1. Task REQUIREMENTS + system-design review until convergence → this
   file + design doc M7c section + regenerated index. Verify: `python
   scripts/regenerate_step_index.py` exits 0; reviewer passes clean.
2. `app_start_seconds` in `engine/config.py` (optional positive
   integer ≥ 1, `_ALL_FIELDS` gains it, schema version stays 1): unit
   tests red → implementation green. Verify: `pytest
   tests/unit/test_engine_config.py -k app_start_seconds`.
3. `engine/run.py` uses `cfg.app_start_seconds` when set (caller
   default otherwise): unit tests red → implementation green.
   Verify: `pytest tests/unit/test_engine_run.py -k app_start_seconds`.
4. `astral-sh/setup-uv` (SHA-pinned, `enable-cache: false`) between
   browser and app-user steps in `design-compare.yml` and the CI
   dry-run check; workflow contract `_STEP_KEYS`/`_CHECK_STEP_KEYS`
   grow one entry, uv expectations and mutations added. Verify:
   `pytest tests/integration/test_design_compare_workflow_contract.py`
   (full mutation set green).
5. `app/Dockerfile` + smoke check that the receiver's entry point
   resolves its imports by file path (config error, not ImportError).
6. `app/DEPLOY.md` runbook (build, deploy, secrets, webhook handoff,
   J0 checklist, engine-pin bump rule).

## Implementation notes (2026-12-08)

- Stages 1–6 implemented in one PR. Schema version stayed 1
  (additive-optional precedent: `site_hosts`, `viewport`).
- uv pinned to `astral-sh/setup-uv@2a39bcff78b189a5800d31cfcf0205c7a3e8381e`
  (v10.4.1, SHA confirmed on the release page); cache disabled in both
  workflows to honour `cache-mode: none`.
- Workflow contract updated: 14 reusable steps / 13 check steps; uv
  parity check (check job's uv step must equal the reusable
  workflow's); 6 new mutations (uv step removed / not pinned / cache
  enabled / moved in each job).
- The deploy itself and the J0 checklist are operator actions
  (DEPLOY.md); the webhook URL swap lands as its own PR with
  `app/manifest.json` + its contract test (REGISTRATION.md rule).
