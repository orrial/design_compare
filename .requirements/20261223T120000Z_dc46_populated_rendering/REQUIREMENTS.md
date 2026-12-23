# DC-46: Add populated rendering functions for map, personas, and routes

## As Is

`rendering.py` exposes three scaffold functions that return the committed
template bytes verbatim (`scaffold_map_bytes`, `scaffold_routes_bytes`,
`scaffold_personas_bytes`). These produce the same empty-skeleton files
regardless of what the canvas contains. When the setup action
(`design-compare.setup.yml`, DC-47) auto-populates `map.json` from canvas HTML
files, it must write a map with real entries — not an empty scaffold. No
function exists that takes extracted canvas data and produces a populated file.

## To Be

`rendering.py` exposes three additional functions that accept canvas-extracted
data and produce ready-to-use files:

- `populated_map_bytes(titles: list[str]) -> bytes` — returns `map.json`
  schema-2 JSON with one stub entry per title (`marked: false`,
  `route: "REPLACE-ME"`); empty input produces `{"schema": 2, "screens": []}`.
- `populated_personas_bytes(demos: list[str]) -> bytes` — returns
  `personas.json` as a JSON array of the given demo strings; empty input falls
  back to `["active"]`.
- `populated_routes_bytes(screens: list[str]) -> bytes` — returns `routes.json`
  as a JSON array of the given screen slugs each prefixed with `/`; empty input
  returns `[]`.

These functions are the building block DC-48's setup action uses to write
pre-populated files onto the welcome branch when the canvas is already present.

## Requirements

1. `rendering.populated_map_bytes(titles)` returns valid JSON bytes representing
   a schema-2 map object with one entry per title.
2. `rendering.populated_map_bytes([])` produces a JSON object with
   `"schema": 2` and `"screens": []`.
3. Each entry in the `screens` array has keys `title`, `marked` (`false`), and
   `route` (`"REPLACE-ME"`).
4. `rendering.populated_personas_bytes(demos)` returns a JSON array of the
   given demo strings.
5. `rendering.populated_personas_bytes([])` returns `["active"]`.
6. `rendering.populated_routes_bytes(screens)` returns a JSON array of each
   slug prefixed with `/`.
7. `rendering.populated_routes_bytes([])` returns `[]`.
8. All three functions return `bytes` encoded as UTF-8.

## Acceptance Criteria

- AC1 (R1): `json.loads(populated_map_bytes(["A", "B"]))` is a dict.
- AC2 (R2): `json.loads(populated_map_bytes([]))["schema"] == 2` and
  `json.loads(populated_map_bytes([]))["screens"] == []`.
- AC3 (R3): `json.loads(populated_map_bytes(["Home"]))["screens"][0]` equals
  `{"title": "Home", "marked": False, "route": "REPLACE-ME"}`.
- AC4 (R4): `json.loads(populated_personas_bytes(["light", "dark"]))` equals
  `["light", "dark"]`.
- AC5 (R5): `json.loads(populated_personas_bytes([]))` equals `["active"]`.
- AC6 (R6): `json.loads(populated_routes_bytes(["home", "settings"]))` equals
  `["/home", "/settings"]`.
- AC7 (R7): `json.loads(populated_routes_bytes([]))` equals `[]`.
- AC8 (R8): All three functions return `bytes`; `json.loads` accepts them
  directly.

## Testing Plan

All tests at L1 (component/unit), appended to
`tests/unit/test_receiver_rendering.py`.

| Test name | AC |
|---|---|
| `test_populated_map_bytes_produces_valid_json` | AC1 |
| `test_populated_map_bytes_empty_produces_schema2_empty_screens` | AC2 |
| `test_populated_map_bytes_produces_one_stub_per_title` | AC3 |
| `test_populated_map_bytes_round_trip` | AC2, AC3 |
| `test_populated_personas_bytes_passthrough` | AC4 |
| `test_populated_personas_bytes_empty_falls_back_to_active` | AC5 |
| `test_populated_routes_bytes_prefixes_slash` | AC6 |
| `test_populated_routes_bytes_empty_returns_empty_array` | AC7 |

## Implementation Plan

1. Append eight failing tests to `tests/unit/test_receiver_rendering.py`.
   → verify: `pytest` reports 8 failures (AttributeError — functions absent).
2. Add `populated_map_bytes`, `populated_personas_bytes`, `populated_routes_bytes`
   to `app/receiver/rendering.py`.
   → verify: all 8 new tests pass, 13 existing tests still pass.
