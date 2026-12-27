---
id: dc49_starter_config_paths
depends_on: []
---

# DC-49 (2) — the starter config names the files the welcome PR writes

`map_path`, `route_manifest_path` and `persona_list_path` become repository-relative, which is how the engine
resolves them. Requirement R6.

Test: the welcome PR's files load in `engine/config.py`.

## Implementation notes (2026-12-27)

- Three paths in `app/templates/design-compare.json` now start with `design-export/`.
- Three tests had pinned the bare names and were changed with them.
