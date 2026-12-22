# DC-47: Auto-populate map.json from canvas HTML files via GitHub Action

## As Is

The welcome PR adds `design-export/map.json` as an empty skeleton.
The installer must manually add every screen entry — title, route, regions —
after committing their canvas HTML files. The map format is non-obvious
and requires reading the engine documentation.

## To Be

The welcome PR also adds `.github/workflows/design-compare-setup.yml`.
When the installer commits any `design-export/**/*.html` file, this
action fires, parses the canvas HTML to extract screen titles from the
bundler template, and upserts a stub entry in `map.json` for each title
not already present. The installer only needs to fill in the `route`
field for each entry — everything else has a sensible default.

## Canvas HTML structure

Each bundle has a `<script type="__bundler/template">` whose value is a
JSON-encoded HTML string. That string contains one `<iframe title="TITLE">`
per design screen. These titles must match the `title` fields in `map.json`.

Example:
```
<script type="__bundler/template">"...<iframe title=\"Alpha screen\">..."</script>
```

## Requirements

1. A Python module `app/scripts/map_updater.py` accepts `export_dir` and
   `map_path` and returns a list of titles added, writing the updated map
   to `map_path`. It is pure logic with no GitHub/git side-effects.
2. The module reads every `*.html` file in each immediate subdirectory of
   `export_dir` (exactly one per canvas, as the engine requires), parses
   the `__bundler/template` JSON string, and extracts iframe titles via
   regex.
3. For each title not already in `map.json`, the module appends a stub
   entry: `{"title": T, "marked": false, "route": "REPLACE-ME"}`.
4. Existing entries (by title) are never modified or removed.
5. If no new titles are found, `map_path` is not written.
6. A template `app/templates/design-compare.setup.yml` is added; it is
   the GitHub Actions workflow committed verbatim by the welcome flow.
7. The workflow triggers on `push` with path filter
   `design-export/**/*.html`. Committing only `map.json` does not
   re-trigger it (no circular loop).
8. The workflow runs `app/scripts/map_updater.py` inline (no external
   action), commits the updated `map.json` only when changed, and pushes
   with `git push`.
9. `contract.py` exports `SETUP_WORKFLOW_PATH` =
   `".github/workflows/design-compare-setup.yml"`.
10. `rendering.py` exposes `setup_workflow_bytes()` returning the
    committed template bytes verbatim.
11. `_welcome_repository` writes the setup workflow as a sixth file on
    the welcome branch.

## Acceptance Criteria

- AC1 (R1-R5): `map_updater.update(export_dir, map_path)` adds stub entries
  for new titles, skips existing, leaves map unchanged when nothing new.
- AC2 (R2): titles are extracted from `<iframe title="...">` inside the
  `__bundler/template` JSON string.
- AC3 (R3): stub entry shape is `{"title": T, "marked": false, "route": "REPLACE-ME"}`.
- AC4 (R5): map file is not written when no new titles found.
- AC5 (R7): the workflow's `on.push.paths` filter is
  `['design-export/**/*.html']` only — `map.json` is excluded.
- AC6 (R9): `contract.SETUP_WORKFLOW_PATH ==
  ".github/workflows/design-compare-setup.yml"`.
- AC7 (R10): `rendering.setup_workflow_bytes()` equals the committed
  template bytes.
- AC8 (R11): subsystem test confirms six files land on the welcome branch.

## Testing Plan

**L1 — `tests/unit/test_map_updater.py`** (new file)
- `test_adds_titles_from_a_single_canvas`
- `test_adds_titles_from_multiple_canvases`
- `test_skips_titles_already_in_map`
- `test_does_not_write_when_nothing_new`
- `test_existing_entries_are_not_modified`
- `test_canvas_with_no_bundler_template_is_skipped`

**L1 — `tests/unit/test_receiver_rendering.py`** (extend)
- `test_setup_workflow_travels_byte_for_byte`

**L2 — `tests/integration/test_receiver_contract.py`** (extend)
- `test_setup_workflow_path_constant`

**L3 — `tests/integration/test_receiver_subsystem.py`** (extend)
- extend `test_a_welcome_delivery_opens_one_pull_request` to assert six files

## Implementation Plan

1. Create `app/scripts/__init__.py` and `app/scripts/map_updater.py` with
   `update(export_dir, map_path)`.
   → verify: L1 unit tests pass
2. Create `app/templates/design-compare.setup.yml` workflow template.
   → verify: valid YAML, path filter correct, no circular trigger
3. Add `SETUP_WORKFLOW_PATH` to `contract.py`.
   → verify: L2 contract test
4. Add `setup_workflow_bytes()` to `rendering.py`.
   → verify: byte-for-byte L1 test
5. Add sixth `_write_welcome_file` call in `handlers.py`.
   → verify: extended L3 subsystem test
