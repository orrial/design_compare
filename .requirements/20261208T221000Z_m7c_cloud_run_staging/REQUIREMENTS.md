# DC-25 M7c — Cloud Run staging deploy + staging J0 run

## As Is

The receiver service (`app/receiver/main.py`) is built and tested (DC-24, Done),
but it has never been deployed. The GitHub App's webhook URL remains
`https://placeholder.invalid/webhook` and the app itself has not been
registered (REGISTRATION.md completion checklist unfilled). No Cloud Run service
exists. The reusable workflow does not install `uv`, which is required by the
first project's (Orrial console) `app_start_command`. The app start timeout is
60 s hardcoded; the console's cold `uv` build takes 70–90 s.

## To Be

A Cloud Run staging service runs the receiver, the GitHub App is registered and
pointed at it, and the first end-to-end J0 install runs: install app → welcome PR
→ merge → fill config → first PR → bot comment. The service is stateless and
redeploy-mid-flow safe. Two workflow limitations are fixed so J0 can succeed:
`uv` is available on the runner, and projects can configure a longer app start
timeout.

## Requirements

**R-1 (Dockerfile).** A `app/Dockerfile` builds the receiver service as a
container suitable for Cloud Run. It copies only the receiver code
(`app/receiver/`), installs its one non-stdlib dependency (`cryptography`), and
runs `python main.py` as the entrypoint. The image uses Python 3.12 slim.

**R-2 (Deployment runbook).** `app/DEPLOY.md` is a step-by-step operator runbook
for the Cloud Run staging deploy: image build, push to Artifact Registry, Cloud
Run service create/update, secrets from Secret Manager, the app registration
prerequisite, the webhook URL handoff, and the J0 staging checklist.

**R-3 (Configurable app start timeout).** The engine's project config
(`design-compare.json`) gains an optional `app_start_seconds` integer field (≥ 1,
no maximum enforced, default 60 — the current hard-coded value). When set, the
engine uses it as the readiness window instead of the hard-coded constant. This
is an additive change; `CONFIG_SCHEMA_VERSION` stays 1 since no engine has been
released.

**R-4 (uv in the reusable workflow).** The reusable workflow
(`.github/workflows/design-compare.yml`) installs `uv` via
`astral-sh/setup-uv@<SHA>` between the browser-install step and the app-user
step. The same step appears in `design-compare-dry-run-check` in `ci.yml` to
maintain parity. All workflow contracts are updated.

**R-5 (System design M7c section).** `docs/SYSTEM_DESIGN-design-compare.md`
gains an M7c section recording the Cloud Run shape, the two workflow changes, the
operator steps, and the why behind each decision.

**R-6 (Step file).** `.system_design/steps/m7c_cloud_run_staging.md` is created.

## Acceptance Criteria

**R-1:**
- AC-R1.1: `app/Dockerfile` exists and contains a `FROM python:3.12-slim` base.
- AC-R1.2: The image COPY covers `app/receiver/` files only (no engine, no
  tests, no other app files).
- AC-R1.3: The entrypoint runs `python /app/receiver/main.py` (the
  absolute file path; `main.py` puts its own folder on `sys.path`).
- AC-R1.4: `cryptography` is installed; no other non-stdlib package is added.
- AC-R1.5: The image listens on port 8080 (the receiver's default DC_PORT).

**R-2:**
- AC-R2.1: `app/DEPLOY.md` documents image build and push to Artifact Registry.
- AC-R2.2: It documents Cloud Run service creation with all required `DC_*`
  secret environment variables.
- AC-R2.3: It documents the webhook URL handoff (update `app/manifest.json` and
  `tests/integration/test_app_manifest_contract.py` in one PR after the URL is
  known).
- AC-R2.4: It includes a J0 staging checklist.
- AC-R2.5: It references the REGISTRATION.md prerequisite.

**R-3:**
- AC-R3.1: A config with `"app_start_seconds": 120` loads successfully.
- AC-R3.2: A config omitting `app_start_seconds` loads successfully with the
  60 s default.
- AC-R3.3: A config with `"app_start_seconds": 0` fails with a ConfigError
  naming the field.
- AC-R3.4: A config with `"app_start_seconds": -1` fails with a ConfigError
  naming the field.
- AC-R3.5: A config with `"app_start_seconds": "120"` (string) fails with a
  ConfigError naming the field.
- AC-R3.6: A config with `"app_start_seconds": 1.5` (float) fails with a
  ConfigError naming the field.
- AC-R3.7: When `app_start_seconds` is set, `run()` passes its value (as float)
  to `await_app()` as `ready_seconds`.
- AC-R3.8: The `_ALL_FIELDS` set in `config.py` includes `app_start_seconds`;
  an unknown key still fails.
- AC-R3.9: The sample config (`engine/samples/design-compare.json`) does NOT
  include `app_start_seconds` (it uses the default; sample stays minimal).

**R-4:**
- AC-R4.1: The reusable workflow's step 9 (between browser and app-user) uses
  `astral-sh/setup-uv@<40-hex-SHA>`.
- AC-R4.2: The same step appears at the matching position in `design-compare-dry-run-check`.
- AC-R4.3: The workflow contract test (`test_design_compare_workflow_contract.py`)
  verifies the action's prefix (`astral-sh/setup-uv`) and that it is pinned to a
  full SHA.
- AC-R4.4: A workflow whose uv step enables caching (`enable-cache:
  true`) fails a named check (the cache-mode-none rule).
- AC-R4.5: A workflow with the uv step removed, unpinned, or moved
  after the engine step fails a named check; the check job's uv step
  must equal the reusable workflow's (action and settings).
- AC-R4.6: The reusable workflow still has no secret references and
  no `${{` inside a `run:` block.

**R-5:**
- AC-R5.1: M7c section exists in the system design document.

**R-6:**
- AC-R6.1: `.system_design/steps/m7c_cloud_run_staging.md` exists with frontmatter.

## Testing Plan

**Unit tests** (`tests/unit/test_engine_config.py`):
- T-1: `app_start_seconds` missing → loads, attribute is `None`.
- T-2: `app_start_seconds: 120` → loads, attribute is `120`.
- T-3: `app_start_seconds: 1` → loads (minimum valid).
- T-4: `app_start_seconds: 0` → ConfigError.
- T-5: `app_start_seconds: -1` → ConfigError.
- T-6: `app_start_seconds: "120"` → ConfigError.
- T-7: `app_start_seconds: 1.5` → ConfigError.
- T-8: `app_start_seconds: true` → ConfigError (bool is not int).

**Unit tests** (`tests/unit/test_engine_run.py`):
- T-9: When config has `app_start_seconds: 90`, `run()` calls `await_app` with
  `ready_seconds=90.0`.
- T-10: When config omits `app_start_seconds`, `run()` calls `await_app` with
  the caller-supplied budget unchanged (the test passes 42.0 explicitly —
  stronger than pinning the 60.0 default, which the existing
  `RUN.READY_SECONDS == 60.0` assertion already covers).

**Integration tests** (`tests/integration/test_design_compare_workflow_contract.py`):
- T-11: The committed reusable workflow has fourteen steps (not thirteen).
- T-12: Step 9 uses `astral-sh/setup-uv` pinned to a full SHA.
- T-13: A workflow missing the uv step has thirteen steps and fails the count
  check.
- T-14: The check job has thirteen steps (was twelve).
- T-15: A check job missing the uv step fails the count check.

## Implementation Plan

1. **`engine/config.py`**: Add `app_start_seconds: int | None` to `Config`;
   add `"app_start_seconds"` to `_ALL_FIELDS`; validate in `load_config` (must
   be a positive integer when present). **Verify:** T-1 through T-8.

2. **`engine/run.py`**: In `run()`, after loading the config, compute
   `effective_ready = float(cfg.app_start_seconds) if cfg.app_start_seconds is
   not None else ready_seconds` and pass it to `await_app()`. **Verify:** T-9,
   T-10.

3. **`tests/unit/test_engine_config.py`**: Add T-1 through T-8.
   Run `pytest tests/unit/test_engine_config.py`.

4. **`tests/unit/test_engine_run.py`**: Add T-9, T-10.
   Run `pytest tests/unit/test_engine_run.py`.

5. **`.github/workflows/design-compare.yml`**: Insert `astral-sh/setup-uv`
   step (position 9). **Verify:** manually confirmed step count.

6. **`.github/workflows/ci.yml`**: Insert `astral-sh/setup-uv` step in
   `design-compare-dry-run-check` between browser and app-user.

7. **`tests/integration/test_design_compare_workflow_contract.py`**: Update
   `_STEP_KEYS` (14 entries), `_CHECK_STEP_KEYS` (13 entries), unpacking, and
   the uv step check. **Verify:** T-11 through T-15, all existing mutations.
   Run `pytest tests/integration/test_design_compare_workflow_contract.py`.

8. **`app/Dockerfile`**: Write Cloud Run image (R-1).

9. **`app/DEPLOY.md`**: Write deployment runbook (R-2).

10. **`docs/SYSTEM_DESIGN-design-compare.md`**: Add M7c section (R-5).

11. **`.system_design/steps/m7c_cloud_run_staging.md`**: Create step file (R-6).

12. Run the full contract suite to confirm no regressions.
