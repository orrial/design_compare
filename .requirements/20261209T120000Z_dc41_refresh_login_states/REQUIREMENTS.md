# DC-41 — Refresh staged login states after app startup

## As Is

`engine/run.py::run()` calls `snapshot_verdict_inputs()` and `measure.prepare()` **before** spawning
the app. Both operations copy the project's `login_storage_state_paths` files into private staging
folders at that moment.

`uml_tool`'s launcher (`e2e/scripts/serve_portal_design_compare.py`) generates a fresh Fernet key and
writes new login state JSON files **at startup** — after the Python process starts but before it
listens. By the time the engine's measuring child reads the staged copies, those copies pre-date the
app's startup and carry the previous run's (or placeholder) cookie values. The app rejects them and
every signed-in screen redirects to `/console/login`, producing "9 of 11 screens failed".

The judge's snapshot copies are unaffected: the judge validates only that the files _exist_; it never
parses or uses their content.

## To Be

After `await_app()` confirms the app is ready (and has therefore already written fresh login states),
`run()` refreshes the staging copies in `Prepared` before the measuring child runs. The judge's
snapshot is unchanged (taken pre-start, as before). The measuring child now reads post-start login
states.

## Requirements

1. **R-1 refresh method** — `measure.Prepared` exposes a `refresh_login_states()` method that
   re-copies each project login state file from its original path on disk to its staged path inside
   the prepared plan's temp folder.

2. **R-2 run() calls refresh** — `run.run()` calls `prepared.refresh_login_states()` after
   `await_app()` returns and before `measure.measure()` is called.

3. **R-3 judge snapshot unchanged** — The judge's snapshot is taken before the app starts (unchanged
   from DC-34). Login states in the snapshot are present for config-load validation only; their
   content is not consulted by the judge.

4. **R-4 no-op when empty** — If `login_storage_state_paths` is empty (no login states configured),
   `refresh_login_states()` completes without error.

## Acceptance Criteria

| # | Requirement | Criterion |
|---|---|---|
| AC-1 | R-1 | `Prepared.refresh_login_states()` overwrites each staged copy with the current content of the original source file. A file modified between `prepare()` and the `refresh_login_states()` call is reflected in the staged copy. |
| AC-2 | R-2 | The measuring child receives staged login state files whose content was written by the app after startup — the pre-start placeholder content is gone. |
| AC-3 | R-3 | An app that modifies the map, design export, routes or personas mid-run still ends green (the snapshot guards those). |
| AC-4 | R-4 | Calling `refresh_login_states()` on a `Prepared` whose `_state_refresh` is empty completes without error. |

## Testing Plan

Layer L1 (component) for the `Prepared` method itself; L1 for the `run()` wiring via the existing
`no_real_measuring` fixture + a login-minting stand-in app.

### Test cases

| ID | File | Function name | Layer | Covers |
|----|------|---------------|-------|--------|
| T-1 | `tests/unit/test_engine_measure.py` | `test_refresh_login_states_copies_current_project_state_files_into_staged_copies` | L1 | AC-1 |
| T-2 | `tests/unit/test_engine_run.py` | `test_the_measuring_child_reads_login_states_refreshed_after_app_started` | L1 | AC-2 |

## Implementation Plan

### Step 1 — Add `_state_refresh` to `Prepared` and implement the method (`engine/measure.py`)

1. Add field `_state_refresh: tuple[tuple[Path, Path], ...]` to `Prepared`.
2. Update the class docstring.
3. Add `refresh_login_states()` method with a Google-style docstring.
4. In `prepare()`, extract `source = cfg.project_root / rel` from the loop and append
   `(source, target)` to a local `state_refresh` list; pass `tuple(state_refresh)` as the third
   positional arg to `Prepared`.

Verify: `test_the_plan_reads_staged_copies_of_the_login_state_and_fonts` still passes.

### Step 2 — Write T-1 (`tests/unit/test_engine_measure.py`)

Insert `test_refresh_login_states_copies_current_project_state_files_into_staged_copies` after the
existing staged-copies test. Run it; watch it fail; then implement Step 1; watch it pass.

### Step 3 — Call `prepared.refresh_login_states()` in `run()` (`engine/run.py`)

Insert the call after `await_app()` and before `measure.measure()`. Add a one-line comment.

Verify: existing `run()` tests still pass (the call is a no-op when states are not rewritten).

### Step 4 — Write T-2 (`tests/unit/test_engine_run.py`)

Add `_LOGIN_MINTING_APP` constant and `_SEEDED_MAP` constant. Insert
`test_the_measuring_child_reads_login_states_refreshed_after_app_started`.

The test: build a project with a seeded screen (persona "owner"), set the app start command to a
stand-in script that overwrites `login-states/owner.json` and writes a PID file, override the
autouse `no_real_measuring` fixture to capture the `Prepared` object, probe via
`_probe_once_app_is_up`, and assert the staged `storage_state` path holds the app-minted content.
