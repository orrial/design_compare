---
id: dc49_setup_workflow_titles
depends_on:
  - dc49_starter_config_paths
---

# DC-49 (3) — the shipped setup workflow applies the same title rule

Inline copy of the title reader, `map_path` used as it stands, loud failure on an unreadable export.
Requirement R7.

Test: the script taken from the YAML runs in a temporary project and is compared with the engine's ingest.

## Implementation notes (2026-12-27)

- The workflow holds a copy of `page_titles`; `tests/integration/test_receiver_contract.py` runs the script taken
  from the YAML and compares the reader with ingest, including random titles.
- Repositories that already have the workflow keep their old copy.
