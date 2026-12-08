---
id: m3a_map_schema2
depends_on: []
---

# M3a: Map schema 2 + contract tests (DC-12)

Goal: address the screen map by the design digest's stable bundle page
titles (R-C1) and keep the map honest with an L2 contract test. The
engine repo carries the schema, a synthetic sample (config, map,
route manifest, persona list) and the contract suite; the real
31-screen map, config and personas live in the private Orrial repo
(R-I1), whose dogfood duty is to re-run the same `check_map` against
the real bundle. Depends on M1's digest (DC-9, merged via PR #5
2026-11-26) — satisfied on main, hence an empty `depends_on` here.

Atomic stages (each verifiable on its own):

1. Task REQUIREMENTS with system-design review. Verify: verdict
   APPROVE; every requirement traced to an acceptance case.
2. Sample artifacts `engine/samples/{config,map,routes,personas}.json`
   (three counterpart branches across three map entries; every
   tolerance and switch-off form exercised). Verify: JSON loads;
   contents match the REQUIREMENTS enumeration.
3. Contract suite `tests/integration/test_map_schema2_contract.py`,
   cases written first and watched red (rules unreported), then
   implemented. Verify: suite green; hand mutation checks (weaken the
   measured rule and the digest membership rule — each named case
   fails).
4. CI wiring: the suite joins `.github/workflows/ci.yml` and the CI
   contract test's `CI_TEST_FILES`. Verify: the CI contract suite
   green.
5. Design doc M3a section + this step file + regenerated index.
   Verify: `python scripts/regenerate_step_index.py` exits 0.

Traceability: Jira DC-12 (parent DC-2, was blocked by DC-9 — cleared
2026-11-26, blocks DC-14); master REQUIREMENTS
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
M3a + §3 C (R-C1) + §4 R-C1 acceptance; task REQUIREMENTS
`.requirements/20261127T134915Z_m3a_map_schema2/REQUIREMENTS.md`.
