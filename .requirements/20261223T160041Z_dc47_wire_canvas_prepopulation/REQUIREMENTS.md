# DC-47 — Wire canvas pre-population into the welcome PR flow

**Parent:** DC-43  
**Depends on:** DC-44 (extract_states_data), DC-45 (list_tree / read_file), DC-46 (populated_*_bytes)

---

## As Is

`_welcome_repository` in `app/receiver/handlers.py` writes three design-export
scaffold files (`map.json`, `routes.json`, `personas.json`) using the committed
template bytes verbatim — the same empty scaffold regardless of whether the
target repo already has canvas (`.dc.html`) files.

## To Be

`_welcome_repository` scans the target repo's default branch for canvas files in
`design-export/` before writing scaffold files. When canvas files are found, it
writes populated scaffold bytes (titles, demos, screen slugs extracted from
those files) instead of empty ones. On any error during the scan, it falls back
silently to empty scaffolds so the welcome PR is never blocked.

---

## Requirements

1. `_welcome_repository` calls `session.list_tree(repo, sha)` on the default
   branch HEAD SHA and filters paths that end in `.dc.html` and start with
   `design-export/`.
2. For each found canvas path, it calls `session.read_file(repo, path, sha)` and
   passes the content to `extract_states_data` (from `app/scripts/map_updater.py`)
   to extract `(titles, demos, screens)`.
3. Titles, demos, and screens are merged across all canvas files
   (order: declaration order within each file, then file order).
4. When at least one canvas file is found, `populated_map_bytes(titles)`,
   `populated_personas_bytes(demos)`, and `populated_routes_bytes(screens_clean)`
   are used instead of the empty scaffolds. `screens_clean` has leading `/`
   stripped from each element, because `extract_states_data` already adds `/`
   while `populated_routes_bytes` adds its own (guard against double-slash).
5. On any exception during the scan (steps 1–4), the flow falls back silently to
   the empty scaffold bytes and continues writing the welcome PR.
6. `list_tree` raises when the GitHub tree response is `truncated: true` (very
   large repos), triggering the fallback in R5 rather than producing a silently
   incomplete scaffold.
7. All existing welcome-PR behaviour (branch creation, caller/skeleton/setup
   workflow files, PR creation, idempotency guards) is unchanged.

---

## Acceptance Criteria

| # | Criterion |
|---|-----------|
| AC1 | A delivery where the target repo tree contains one `design-export/canvas.dc.html` with known STATES data produces a `map.json` with non-empty `screens`, a `personas.json` that is not `["active"]`, and a `routes.json` that is not `[]`. |
| AC2 | A delivery where `list_tree` raises (tree API error or 404) produces an empty scaffold `map.json` (equals template bytes), and the welcome PR is still created. |
| AC3 | A delivery where `list_tree` returns a truncated tree produces the same empty scaffold fallback as AC2. |
| AC4 | Routes in the written `routes.json` carry exactly one leading `/`, never `//slug`. |
| AC5 | All existing welcome-PR tests continue to pass unchanged. |

---

## Watch-point decisions

**Double-slash guard (from DC-46 review):** `extract_states_data` already
prefixes screen slugs with `/` (see `DC-44` implementation:
`seen_screens["/" + s["screen"]] = None`). `populated_routes_bytes` also adds
`/`. To prevent `//slug`, the caller strips leading `/` from screens before
passing them:
```python
screens_clean = [s.lstrip("/") for s in screens]
```
A test (AC4) pins this contract.

**Truncation handling (from DC-45 review):** `list_tree` does not currently
raise on a truncated GitHub tree response. This PR modifies `list_tree` to
detect `data.get("truncated", False)` and raise `ApiError` when true. Rationale:
silently missing canvas files would produce a half-populated scaffold (some
screens present, others absent) with no visible failure signal. An explicit
raise triggers the fallback that writes a fully empty scaffold and lets the
user start from a known-good state.

---

## Testing Plan

**Layer:** L3 subsystem (runs the full receiver HTTP server against `FakeGitHub`).

**New tests in `tests/integration/test_receiver_subsystem.py`:**

| Test | Scenario | Key assertion |
|---|---|---|
| `test_welcome_populates_scaffold_from_canvas_data` | Tree contains one `.dc.html` with STATES having 2 titles, 1 demo, 1 screen | `map.json` screens non-empty; `personas.json` ≠ `["active"]`; `routes.json` ≠ `[]`; routes carry one `/` prefix |
| `test_welcome_falls_back_to_empty_scaffolds_when_tree_raises` | Tree endpoint returns 404 (ApiError) | `map.json` bytes == template; welcome PR created |
| `test_welcome_falls_back_to_empty_scaffolds_when_tree_truncated` | Tree is truncated (truncated: true) | Same fallback as AC2 |

**FakeGitHub additions:**
- `trees: dict[tuple[str, str], list[str]]` — maps `(repo, sha)` to path list.
- `truncated_shas: set[tuple[str, str]]` — shas for which the tree response includes `truncated: true`.
- Handler for `GET /repos/{owner}/{repo}/git/trees/{sha}`: returns tree data when sha in `self.trees`, else 404.

**L1 unit test:** no new unit tests; the double-slash strip guard and truncation
detection are exercised by the L3 tests (the behaviours are wiring logic, not
pure functions).

---

## Implementation Plan

| Step | Change | Verify |
|---|---|---|
| 1 | Add `trees` and `truncated_shas` state to `FakeGitHub`; add tree handler | Existing subsystem tests still pass |
| 2 | Write the three new failing L3 tests | Each fails for the right reason |
| 3 | Modify `Session.list_tree` to raise `ApiError` on `truncated: true` | Truncation test turns green |
| 4 | Add `sys.path` insert for scripts + `from map_updater import extract_states_data` in `handlers.py` | Import resolves; existing tests still pass |
| 5 | Implement canvas scan logic in `_welcome_repository` | Positive test (AC1) turns green |
| 6 | Run full suite | AC2–AC5 confirmed green |
