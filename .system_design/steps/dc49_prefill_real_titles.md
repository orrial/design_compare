---
id: dc49_prefill_real_titles
depends_on:
  - dc47_wire_canvas_prepopulation
---

# DC-49 (1) — the receiver pre-fills the titles the engine reads

A small, bounded title reader in `app/scripts/map_updater.py`, held to `engine/ingest.py` by tests; a `STATES`
block only feeds personas and routes. The receiver reads `design-export/<canvas>/<name>.html` only, and the GitHub
session percent-encodes paths. Requirements R1–R5.

Tests: `tests/unit/test_map_updater.py`, `tests/unit/test_receiver_github.py`,
`tests/integration/test_receiver_subsystem.py`.

## Implementation notes (2026-12-27)

- `page_titles` added to `app/scripts/map_updater.py`; the STATES-key and iframe-label readers are removed.
- The design review replaced the first plan (call `engine/ingest.py`) with a bounded reader: exports are untrusted
  input in a shared service. The Dockerfile is unchanged.
- `Session.read_file` percent-encodes the path; a space or accent used to empty the pre-fill silently.
- Code review found two older faults, fixed here: the same route written twice for `home` and `/home`, and a
  `STATES` block with an over-long number or very deep nesting costing all titles.
- Manual R1 check on the uml_tool export (31 pages), as committed and with the `STATES` block removed: ingest,
  receiver and shipped workflow each gave the same 31 titles.
