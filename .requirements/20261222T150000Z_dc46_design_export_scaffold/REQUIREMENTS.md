# DC-46: Include design-export scaffold in the welcome PR

## As Is

The welcome PR created by the GitHub App on installation adds two files:

- `.github/workflows/design-compare-caller.yml` — the pinned caller workflow
- `design-compare.json` — the config skeleton with REPLACE-ME placeholders

After merging the welcome PR the installer still has to manually create
`design-export/map.json`, `design-export/routes.json`, and
`design-export/personas.json` before the engine can run.  There is no
guidance or starting point; the installer must know the JSON schema by
reading external docs.

## To Be

The welcome PR adds five files instead of two. The three additional files
are verbatim scaffold templates committed from `app/templates/design-export/`:

- `design-export/map.json` — schema-2 skeleton, empty `screens` array,
  default tolerances, and a guiding comment
- `design-export/routes.json` — empty JSON array `[]`
- `design-export/personas.json` — single-entry default `["active"]`

The installer still manually provides the HTML canvas files and fills in the
`screens` list in `map.json`, but the structure and schema are in place and the
engine can be invoked as soon as the first canvas is added.

## Requirements

1. Three scaffold template files exist under `app/templates/design-export/`.
2. `rendering.py` exposes `scaffold_map_bytes()`, `scaffold_routes_bytes()`,
   and `scaffold_personas_bytes()` — each returning the committed bytes of its
   template, unchanged (same pattern as `skeleton_bytes()`).
3. `contract.py` exports `MAP_PATH`, `ROUTES_PATH`, and `PERSONAS_PATH`
   string constants whose values are `"design-export/map.json"`,
   `"design-export/routes.json"`, and `"design-export/personas.json"`.
4. `_welcome_repository` writes all five files (caller, config, map, routes,
   personas) to the welcome branch before opening the PR.
5. The scaffold `map.json` is valid JSON with `"schema": 2`, a `"defaults"`
   object, and a `"screens"` key.
6. The scaffold `routes.json` and `personas.json` are valid JSON arrays.
7. The scaffold paths match the fields in `app/templates/design-compare.json`:
   `design_export_path/map_path`, `design_export_path/route_manifest_path`,
   `design_export_path/persona_list_path`.
8. The welcome-once guard is unchanged: it still keys on `CALLER_PATH` and
   `CONFIG_FILENAME` only.

## Acceptance Criteria

- AC1 (R1): `app/templates/design-export/map.json`,
  `app/templates/design-export/routes.json`, and
  `app/templates/design-export/personas.json` exist and are non-empty.
- AC2 (R2): `rendering.scaffold_map_bytes()` returns the exact bytes of
  `app/templates/design-export/map.json`.
- AC3 (R2): `rendering.scaffold_routes_bytes()` returns the exact bytes of
  `app/templates/design-export/routes.json`.
- AC4 (R2): `rendering.scaffold_personas_bytes()` returns the exact bytes of
  `app/templates/design-compare/personas.json`.
- AC5 (R3): `contract.MAP_PATH == "design-export/map.json"`,
  `contract.ROUTES_PATH == "design-export/routes.json"`,
  `contract.PERSONAS_PATH == "design-export/personas.json"`.
- AC6 (R4): A fresh welcome flow writes five files to the welcome branch.
- AC7 (R5): `json.loads(scaffold_map_bytes())["schema"] == 2`.
- AC8 (R5): `json.loads(scaffold_map_bytes())` has `"defaults"` and
  `"screens"` keys.
- AC9 (R6): `json.loads(scaffold_routes_bytes())` is a list.
- AC10 (R6): `json.loads(scaffold_personas_bytes())` is a list.
- AC11 (R7): `contract.MAP_PATH ==
  config["design_export_path"] + "/" + config["map_path"]` where `config`
  is the parsed `app/templates/design-compare.json`.
- AC12 (R8): The welcome-once guard still returns early when only
  `CALLER_PATH` and `CONFIG_FILENAME` exist on the default branch.

## Testing Plan

All tests at the lowest applicable layer.

**L1 (unit) — `tests/unit/test_receiver_rendering.py`**

- `test_scaffold_map_travels_byte_for_byte` — AC2
- `test_scaffold_routes_travels_byte_for_byte` — AC3
- `test_scaffold_personas_travels_byte_for_byte` — AC4
- `test_scaffold_map_is_valid_json_with_schema_2` — AC7, AC8
- `test_scaffold_routes_is_a_json_array` — AC9
- `test_scaffold_personas_is_a_json_array` — AC10

**L2 (contract) — `tests/integration/test_receiver_contract.py`**

- `test_scaffold_paths_match_config_template` — AC11; asserts the three
  `contract.*_PATH` values equal `design_export_path/field_path` from the
  parsed config template.

**L3 (subsystem) — `tests/integration/test_receiver_subsystem.py`**

- Extend the existing welcome flow subsystem test to assert all five paths
  appear in the commit made to the welcome branch — AC6.

## Implementation Plan

1. Create `app/templates/design-export/map.json` — verify: valid JSON, schema 2.
   → test: `test_scaffold_map_is_valid_json_with_schema_2`
2. Create `app/templates/design-export/routes.json` — verify: `[]`.
   → test: `test_scaffold_routes_is_a_json_array`
3. Create `app/templates/design-export/personas.json` — verify: `["active"]`.
   → test: `test_scaffold_personas_is_a_json_array`
4. Add `MAP_PATH`, `ROUTES_PATH`, `PERSONAS_PATH` constants to `contract.py`.
   → test: `test_scaffold_paths_match_config_template` (L2)
5. Add `scaffold_map_bytes()`, `scaffold_routes_bytes()`,
   `scaffold_personas_bytes()` to `rendering.py`.
   → tests: byte-for-byte L1 tests
6. Add three `_write_welcome_file` calls in `handlers.py`.
   → test: extend subsystem test (L3)
