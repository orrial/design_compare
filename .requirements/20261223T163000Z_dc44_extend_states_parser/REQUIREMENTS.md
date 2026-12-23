# DC-44: Extend STATES parser to return personas and route slugs

**Jira:** DC-44 (sub-task 1 of DC-43)

---

## As Is

`app/scripts/map_updater.py` exposes two internal helpers and one public entry
point:

| Function | Returns |
|---|---|
| `_titles_from_xdc(html)` | `list[str]` — STATES keys from `text/x-dc` format |
| `_titles_from_bundler_template(html)` | `list[str]` — iframe titles from legacy format |
| `_extract_titles(html)` | `list[str]` — calls xdc, falls back to bundler |
| `update(export_dir, map_path)` | `list[str]` — upserted titles |

No function today returns persona variants (`s.demo`) or route slugs
(`s.screen`) from the STATES block.

---

## To Be

Add a new public function `extract_states_data(html)` that parses the
`text/x-dc` STATES block and returns all three data types in a single call.
`_extract_titles` and all callers remain unchanged.

---

## Requirements

1. **R1** — `extract_states_data(html)` returns a 3-tuple
   `(titles, demos, screens)` where:
   - `titles` is the list of STATES top-level keys (same as `_extract_titles`
     for the xdc format).
   - `demos` is a **deduplication-ordered** list of unique `s.demo` values
     found across all state entries.
   - `screens` is a **deduplication-ordered** list of unique `s.screen` values,
     each prefixed with `/`.

2. **R2** — Entries that have no `s.demo` key are silently skipped for `demos`;
   entries that have no `s.screen` key are silently skipped for `screens`.
   The function never raises for missing keys.

3. **R3** — When no `s.demo` or `s.screen` appears anywhere in the HTML, the
   returned `demos` and `screens` are empty lists (not errors).

4. **R4** — For the legacy `__bundler/template` format, `extract_states_data`
   returns `(titles_from_bundler, [], [])` — titles still work, demos and
   screens are empty.

5. **R5** — When the HTML contains no recognized block at all, all three lists
   are empty.

6. **R6** — `_extract_titles` continues to work exactly as before; no existing
   tests break.

---

## Acceptance Criteria

| # | Criterion |
|---|---|
| AC-1 | Given xdc HTML with `s.demo` and `s.screen` on some entries, `extract_states_data` returns the expected titles, deduplicated demos, and `/`-prefixed screens. |
| AC-2 | Given xdc HTML where some entries lack `s.demo` or `s.screen`, those entries are skipped without raising. |
| AC-3 | Given xdc HTML where no entry has `s.demo` or `s.screen`, demos and screens are `[]`. |
| AC-4 | Given legacy bundler-template HTML, demos and screens are `[]` and titles match the iframe titles. |
| AC-5 | Given HTML with no recognised block, all three lists are `[]`. |
| AC-6 | All 9 pre-existing tests still pass. |

---

## Testing Plan

**Layer:** L1 Component — pure function, no I/O, no filesystem. All tests in
`tests/unit/test_map_updater.py`.

| Test name | AC | Assertion |
|---|---|---|
| `test_extract_states_data_full` | AC-1 | Full xdc HTML with two entries each having `s.demo` and `s.screen`. Asserts exact titles, demos, screens. |
| `test_extract_states_data_skips_missing_demo_and_screen` | AC-2 | xdc HTML where one entry has `s.demo`+`s.screen` and another has neither. Only the first entry's demo/screen appear. |
| `test_extract_states_data_no_demo_no_screen` | AC-3 | xdc HTML where `s` is `{}` on all entries. demos=[], screens=[]. |
| `test_extract_states_data_bundler_format` | AC-4 | Legacy bundler HTML. Titles match iframes; demos=[], screens=[]. |
| `test_extract_states_data_no_block` | AC-5 | HTML with no recognised block. All three lists empty. |
| `test_extract_states_data_deduplicates` | AC-1 | Two entries share the same `s.demo` value. That value appears once in demos. |

---

## Implementation Plan

1. **Add `extract_states_data` to `app/scripts/map_updater.py`** after
   `_extract_titles`.
   - Parse STATES JSON the same way as `_titles_from_xdc` (reuse the
     brace-walking logic or call it internally).
   - Walk state values to collect unique demos and screens.
   - For bundler / no-block inputs, delegate to `_extract_titles` for titles
     and return `(titles, [], [])`.
   - Verify: run new failing tests, then make them pass.

2. **Write tests first** in `tests/unit/test_map_updater.py` before the
   implementation exists (TDD red phase).

3. **Run full test suite** (`python -m pytest tests/unit/test_map_updater.py`)
   after implementation; all tests including the 9 pre-existing ones must pass.
