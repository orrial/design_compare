---
id: dc49_hermetic_prefill_tests
depends_on:
  - dc49_prefill_real_titles
---

# DC-49 (4) — no test depends on another repository

Remove `tests/integration/test_welcome_live_integration.py` and its CI job; run the parser's and the GitHub session's unit tests in CI.
Requirement R8.

Test: `tests/integration/test_e2e_design_compare_ci_contract.py`.

## Implementation notes (2026-12-27)

- Removed `tests/integration/test_welcome_live_integration.py` and the `welcome-prepop-integration` job.
- `test_map_updater.py` and `test_receiver_github.py` were not in CI's list; both are now.
- 17 hand-made faults each turn a test red. The first run found that both two-`.html` tests passed without the
  guard; they now use a valid second export.
