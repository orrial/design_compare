---
id: dc46_populated_rendering
depends_on: []
---

# DC-46: Add populated rendering functions for map, personas, and routes

## Goal

Add three functions to `app/receiver/rendering.py` that accept
canvas-extracted data and produce ready-to-use design-export file bytes.

## Functions

| Function | Input | Output |
|---|---|---|
| `populated_map_bytes(titles)` | list of screen title strings | `map.json` schema-2 bytes, one stub entry per title |
| `populated_personas_bytes(demos)` | list of demo/persona strings | `personas.json` bytes; falls back to `["active"]` if empty |
| `populated_routes_bytes(screens)` | list of screen slug strings | `routes.json` bytes, each slug prefixed with `/`; falls back to `[]` |

## Design decisions

- **Load base structure from committed template** (`_MAP_PATH`) rather than
  hardcoding the schema-2 shape in Python. This keeps `_comment`, `defaults`,
  and `never_compared` consistent with the scaffold and avoids a second
  source of truth.
- **UTF-8 bytes return type** (not `str`) for consistency with the existing
  `scaffold_*` and `skeleton_bytes()` functions in the same module.
- **`json.dumps` with `indent=2`** for map; compact for personas/routes — the
  map is a human-edited file; personas/routes are small arrays.

## Implementation notes

Implemented 2026-12-23. Added `import json` and three functions to
`app/receiver/rendering.py`. `populated_map_bytes` loads the committed scaffold
template as the base (to inherit `_comment`, `defaults`, `never_compared`), then
overwrites `screens`. `populated_personas_bytes` and `populated_routes_bytes` are
pure data transforms with no file I/O. All three return UTF-8 bytes.
Eight new L1 tests added to `tests/unit/test_receiver_rendering.py`; all 21
tests in that file pass. Pre-existing Hypothesis failure in
`test_receiver_signature.py` is unrelated (Hypothesis 6.168.5 `TreeNode` bug).
