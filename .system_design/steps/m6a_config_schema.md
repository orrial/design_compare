---
id: m6a_config_schema
depends_on: []
---

# M6a: config schema + project-agnostic sweep + version stamp (DC-20)

Goal: make the engine project-agnostic and versioned (R-F1, R-F2). One
config file (`design-compare.json`, schema version 1) is the whole
per-project surface; the engine carries a version stamp; contracts hold
both properties (banned terms and fetch clients cannot re-enter engine
code unnoticed). The sample project — synthetic, generator-built — runs
the available pipeline stages from the config alone.

Atomic stages (each verifiable on its own):

1. Design doc M6a section (To Be state: config schema and filename,
   path discipline, canvas folders, sweep scope, fetch-client ban,
   version stamp, progressive acceptance). Verify: matches REQUIREMENTS
   §2/§3; no reviewer contradictions.
2. Unit suite `tests/unit/test_engine_config.py`, written first and
   watched red (module absent) — schema cases F1–F6, path discipline,
   canvas enumeration, tolerance shapes, version gate, defaults fill.
   (F7's constant assertion lands in stage 3's L2 suite, beside its
   consumers.)
   Verify: red for the right reason, then green against
   `engine/config.py` + `engine/version.py`.
3. Contract suite
   `tests/integration/test_engine_project_agnostic_contract.py` —
   negative probes first (planted banned term and planted fetch-client
   import in a temp tree, each caught naming file and cause), then the
   repo-scoped sweep/stamp assertions, then the committed sample
   project (`engine/samples/`) loading and running from its config
   alone, with the committed bundle digest-pinned to the generator.
   Verify: probes watched red on planted trees; repo assertions green;
   sample run green.
4. CI lockstep: both suites in `ci.yml`'s explicit list and in the CI
   contract test's `CI_TEST_FILES`. Verify: CI contract suite green.
5. Regenerated step index. Verify: `python
   scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-20 (was blocked by DC-9, Done 2026-11-27; blocks
DC-21 M6b); REQUIREMENTS
`.requirements/20261127T135432Z_m6a_config_schema/REQUIREMENTS.md`;
parent spec §3 F (R-F1, R-F2), §4 ACs, §5 testing plan (M6a rows).

Scope boundaries: no workflow (DC-21), no engine CI/byte parity
(DC-22), `engine/ingest.py` untouched (its explicit-path CLI keeps
serving M1b's dogfood check).

## Implementation notes

- Landed on branch `worktree-carol` (PR #8 to `main`, CI green):
  `engine/config.py`, `engine/version.py`,
  `tests/unit/test_engine_config.py` (45 cases),
  `tests/integration/test_engine_project_agnostic_contract.py` (13),
  `engine/samples/` upgraded to a complete loadable sample project,
  the M6a section in the design doc, and this step file + the task
  REQUIREMENTS under
  `.requirements/20261127T135432Z_m6a_config_schema/`.
- Cross-lane reconciliation: DC-12 (M3a, PR #7) merged mid-flight and
  had committed a three-field `config.json` stub in `engine/samples/`
  before any schema existed; M6a upgraded it to the full schema under
  the pinned filename, followed the rename in the map suite, and
  digest-pinned the committed bundle to the generator.
- Review flow: `system-design-reviewer` two rounds (14 + 2 findings,
  all applied); `code-reviewer` CHANGES-REQUESTED (7 findings) fixed
  with proving tests, then APPROVE. Code-review catches worth noting:
  `json.loads` accepts NaN/Infinity by default (a NaN tolerance would
  silently void judge comparisons) — rejected via a `parse_constant`
  hook; `sorted()` on `Path` objects is platform-dependent (Windows
  case-folds) — canvas sort keys on the plain name.
- Hand mutation checks (per REQUIREMENTS §5): planted `portal` file
  and planted `import urllib.request` / `from urllib import request`
  each fail the repo-scoped contracts naming file and cause.
- Full CI suite list: 1320 passed locally (Python 3.12).
