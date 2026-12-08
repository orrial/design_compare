# REQUIREMENTS — DC-39: Execute the publication (DC-31 remainder)

Task folder: `20261208T220000Z_dc39_publication_execution`. Ticket: DC-39.
Scope source: DC-31 requirements, DC-39 Jira description, `docs/publication-scan.md`.
Blocks: DC-25 (staging run). Owner-gated steps are listed but not agent-executable.

---

## 1. As Is (2026-12-08)

- Engine repo `orrial/design_compare` is **private**.
- PR #28 (`c2524ea`) delivered: privacy scan (`docs/publication-scan.md`), draft public README (`docs/publication-readme.md`), publication checklist status.
- **No fresh repository exists.** No external run has fetched the engine. DC-31's acceptance (a run outside the engine repo fetches the pinned engine) is unmet.
- Seven files in the dev repo still pin `orrial/design_compare` and must update to the fresh repo URL once the owner names it.
- `.requirements/` files contain one Jira-domain link in DC-34's requirements file that must be removed before publication.
- `orrial/uml_tool` CI has 4 engine-rule tests in `tests/integration/test_design_compare_engine_contract.py` that are **skipped** because `DESIGN_COMPARE_ENGINE` is not set in that CI job.

## 2. To Be

- The fresh repository is **public**, has clean history (no personal email addresses), and passes R-I1.
- A run from a repository other than the engine's own fetches the pinned engine — proven by dev-test stage 4 (cases 4.1/4.2 in `docs/dev-test-stages-2-4.md`).
- `DESIGN_COMPARE_ENGINE` is set in `orrial/uml_tool` CI and the 4 engine-rule tests run green.

## 3. Requirements

1. **R-1 `.requirements/` sanitizing** Strip Jira-domain links (personal subdomain) from every `.requirements/*.md` file.
2. **R-2 URL migration** After the owner names the fresh repo URL: update `app/manifest.json` and all 7 receiver test constants that pin `orrial/design_compare`.
3. **R-3 uml_tool CI wiring** After the fresh repo is public: in `orrial/uml_tool`'s unit-test CI job, add an engine checkout step, set `DESIGN_COMPARE_ENGINE`, and un-skip the 4 engine-rule tests. Switch any `check_map` probe to `validate_project` from `engine/judge.py` per DC-30.
4. **R-4 Owner: fresh repo creation and flip** Create the fresh repository per the approved concept (`docs/publication-scan.md` §2 and DC-31 comment 12753), apply checklist items 4–7 (Actions history, licence, outsider settings, leftovers), and flip it public — just before the staging run (DC-25).

## 4. Acceptance Criteria

- **AC-1** No `https://olyaromanyuk.atlassian.net` URL remains in any `.requirements/*.md` file.
- **AC-2** `app/manifest.json`'s `"url"` and all pinned engine-repository strings in the receiver tests match the fresh repo URL; `test_app_manifest_contract.py` and all receiver suites pass green.
- **AC-3** In `orrial/uml_tool` CI: the 4 engine-rule tests (config, map rules, font source, design fingerprint) run and pass; they are no longer skipped.
- **AC-4** (Owner) The fresh repository is public, its history carries no personal email addresses, and dev-test stage 4 cases 4.1 and 4.2 pass.

## 5. Testing Plan

**L1 — component (URL migration N/A — same URL retained):**
- `tests/integration/test_app_manifest_contract.py`, `test_receiver_contract.py`, `test_receiver_subsystem.py`, `tests/unit/test_receiver_records.py`, `test_receiver_rendering.py`, `test_receiver_settings.py` — all already pin `orrial/design_compare`; no change needed; pass as-is.

**L4 — acceptance (owner-gated):**
- `docs/dev-test-stages-2-4.md` stage 4, cases 4.1 and 4.2: external run fetches the pinned engine.

## 6. Implementation Plan

| # | Step | Verify | Status |
|---|------|--------|--------|
| 1 | Strip Jira-domain URLs from `.requirements/*.md` | `grep -r 'olyaromanyuk.atlassian' .requirements/` returns nothing | **Done in this PR** |
| 2 | *(Owner)* Decide fresh repo URL | URL confirmed: same `orrial/design_compare` recreated | **Done — owner decided 2026-12-08** |
| 3 | URL migration: update `app/manifest.json` and 7 receiver test constants | **N/A** — same URL; all pinned strings already correct; suites already pass | **N/A** |
| 4 | *(Owner)* Create fresh repo per approved concept; apply checklist items 4–7; flip public | Fresh repo live and public | Pending owner |
| 5 | Wire `orrial/uml_tool` CI: checkout engine, set `DESIGN_COMPARE_ENGINE`, un-skip 4 tests, switch `check_map` → `validate_project` | 4 engine-rule tests green in uml_tool CI | Pending step 4 |
