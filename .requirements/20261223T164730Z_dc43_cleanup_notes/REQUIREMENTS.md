# DC-43 Cleanup Notes — REQUIREMENTS.md

## As Is

Two non-blocking cleanup items were surfaced in the DC-43/DC-47 code review and left in
`DC-43`'s description for the next person who touches these files:

1. **Redundant skip test** — `test_extract_states_data_skips_missing_demo_and_screen` in
   `tests/unit/test_map_updater.py` uses `_CANVAS_XDC_WITH_STATES` and asserts
   `demos == ["admin", "user"]` and `screens == ["/overview", "/dashboard"]`.
   These are the same assertions as `test_extract_states_data_full`, which also uses that
   fixture.  The test adds no mutation coverage — any mutation that breaks it also breaks
   `test_extract_states_data_full`.  The independent-skip coverage gap it was originally
   supposed to fill is now covered by `test_extract_states_data_independent_skips`
   (added in the DC-47 code review).

2. **Duplicated brace-walk logic** — `_titles_from_xdc` and `extract_states_data` in
   `app/scripts/map_updater.py` both contain identical logic to locate and parse the
   `const STATES = { ... }` block: regex search, start-index capture, brace-depth walk,
   `json.loads`, `json.JSONDecodeError` guard.  The only difference is what each does with
   the resulting `dict`.

## To Be

1. `test_extract_states_data_skips_missing_demo_and_screen` is removed.  The coverage it
   provided is a strict subset of `test_extract_states_data_full`; the coverage it was
   *supposed* to provide (independent skips) is now covered by
   `test_extract_states_data_independent_skips`.

2. A private helper `_parse_states_json(html: str) -> dict | None` is extracted in
   `map_updater.py`.  `_titles_from_xdc` and `extract_states_data` call it instead of
   duplicating the brace-walk.  No behaviour change.

## Requirements

1. Remove `test_extract_states_data_skips_missing_demo_and_screen` from
   `tests/unit/test_map_updater.py`.
2. Add `_parse_states_json(html: str) -> dict[str, Any] | None` to
   `app/scripts/map_updater.py`.  Returns the parsed STATES `dict` on success, `None`
   on no match or `json.JSONDecodeError`.
3. Rewrite `_titles_from_xdc` to call `_parse_states_json`; return
   `list(states.keys())` on success, `[]` otherwise.
4. Rewrite `extract_states_data` to call `_parse_states_json`; return `[], [], []` on
   `None`.
5. All existing passing tests (excluding the removed one) continue to pass with no
   assertion changes.

## Acceptance Criteria

- AC-1: Running `pytest tests/unit/test_map_updater.py -v` passes; the test
  `test_extract_states_data_skips_missing_demo_and_screen` is absent from the output.
- AC-2: `_parse_states_json` exists in `map_updater.py` and is called by both
  `_titles_from_xdc` and `extract_states_data`.
- AC-3: `_titles_from_xdc` and `extract_states_data` contain no brace-depth loop.
- AC-4: Full unit suite passes (`pytest tests/unit/ -v`).

## Testing Plan

Layer: **L1 component** — the behaviour under test is a pure function (`_parse_states_json`)
and two callers refactored to use it.  No new scenarios are introduced; the existing tests
(minus the redundant one) provide full regression coverage.

TDD loop:
1. Remove the redundant test.  Run tests → one fewer test, all pass.
2. Write a direct unit test for `_parse_states_json` (valid HTML → dict, bad JSON → None,
   no STATES block → None).
3. Extract `_parse_states_json`; make the new test pass.
4. Refactor `_titles_from_xdc` and `extract_states_data` to use it.
5. Run full unit suite → all pass.

## Implementation Plan

| Step | Change | Verify |
|------|--------|--------|
| 1 | Delete `test_extract_states_data_skips_missing_demo_and_screen` | `pytest tests/unit/test_map_updater.py -v` — test gone, all others pass |
| 2 | Add direct tests for `_parse_states_json` (3 cases) | tests fail (function not yet present) |
| 3 | Add `_parse_states_json` to `map_updater.py` | new tests pass |
| 4 | Refactor `_titles_from_xdc` to call `_parse_states_json` | existing xdc title tests pass |
| 5 | Refactor `extract_states_data` to call `_parse_states_json` | full unit suite passes |
