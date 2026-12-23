---
id: dc47_wire_canvas_prepopulation
depends_on:
  - dc46_populated_rendering
---

# DC-47 — Wire canvas pre-population into the welcome PR flow

## Goal

When the GitHub App sends a welcome pull request to a new installation, pre-populate
the three design-export scaffold files (`map.json`, `routes.json`, `personas.json`)
with data extracted from any canvas (`.dc.html`) files already present in the
target repo's `design-export/` directory, rather than writing blank templates.

## Design decisions

**Where the scan runs.** The canvas scan is embedded inside `_welcome_repository`
in `app/receiver/handlers.py`, immediately after branch creation and before the
write calls. This keeps all welcome-PR logic in one place and uses the already-minted
Session.

**Fallback on any error.** The entire scan (list_tree → read_file → extract_states_data)
is wrapped in `except Exception: pass`. Any failure — API error, JSON parse error,
truncated tree, missing canvas file — produces the same empty scaffold bytes as
before. The welcome PR is never blocked.

**Truncation raises.** `Session.list_tree` is modified to raise `ApiError` when
GitHub reports `truncated: true` on the tree response. Silently using a partial
tree would produce a half-populated scaffold with no failure signal; raising
triggers the fallback which writes a known-good empty scaffold.

**Double-slash guard.** `extract_states_data` returns screen slugs already prefixed
with `/`. `populated_routes_bytes` also adds `/`. The integration code strips
leading `/` from each screen slug before passing it to `populated_routes_bytes`
to prevent `//slug`.

**Import path.** `extract_states_data` lives in `app/scripts/map_updater.py`.
The receiver uses `sys.path.insert` to add sibling directories; the scripts
directory is added the same way.

## Implementation notes (2026-12-23)

- Modified `app/receiver/github.py`: `Session.list_tree` raises `ApiError(206, ...)`
  on a truncated tree response.
- Modified `app/receiver/handlers.py`: added scripts path to `sys.path`, imported
  `extract_states_data`, added canvas scan logic to `_welcome_repository`.
- Modified `tests/integration/test_receiver_subsystem.py`: added `trees` and
  `truncated_shas` state to `FakeGitHub`, added handler for
  `GET /repos/{repo}/git/trees/{sha}`, added three new L3 tests.
- 8/8 welcome-flow subsystem tests pass; all 2803 non-pre-existing tests pass.
