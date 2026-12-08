# REQUIREMENTS — DC-31: Let a customer's run fetch the engine (going public)

Task folder: `20261208T200000Z_dc31_going_public`. Parent spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(R-I1/R-I2 in §3 I, ACs §4). Ticket: DC-31
(**unblocked** 2026-12-08 — final blocker DC-33 merged as PR #25
`5d4c225`). Scope sources: DC-31 Jira description and comments 12735,
12736, 12740, 12744, 12749, 12751, 12753, 12885; design record
`docs/SYSTEM_DESIGN-design-compare.md` section "Going public (DC-31)".

**Scope boundaries (sibling tickets, not this one):** DC-25 (M7c) owns
the Cloud Run staging deploy + staging J0 run; DC-27 (M8) owns the
install-URL and marketplace listing. This ticket owns the go-public step
that blocks those: privacy scan, fresh-repo migration, and the flip.
DC-26 owns GitHub semantics verification (staged separately; needs dev
app registration). The uml_tool engine-rule CI wiring folded in from
DC-10 (comment 12885) is owned here but executed after the fresh repo
is live (§6, step 5).

---

## 1. As Is (verified 2026-12-08)

- Engine repo `orrial/design_compare` is **private** (visibility: internal
  since before 2026-11-24).
- **Git history carries personal email addresses:** `<personal-email>`
  (and a typo variant) appear in commit author fields throughout history.
- **Tracked files name the source project** (uml_tool, orrial, portal, KAN-):
  - `README.md` — entire file describes extraction from uml_tool at commit
    `a0848e1`, references KAN-310 and "Orrial's console pages".
  - `reference/` — entire folder is source-project material: original
    `SYSTEM_DESIGN.md`, `ci.yml`, KAN-ticket memory notes, the two
    original REQUIREMENTS files, five original step files, vision-review
    code from the portal.
  - `design/console/` — Orrial's proprietary console and login
    design-export HTML files plus `support.js` (third-party-generated).
  - `e2e/` — portal-specific harness: `login.ts` authenticates against
    portal servers (8931/8932); `playwright.config.ts` starts those
    servers; `screens.json` is the original portal screen map; `design/`
    subfolder holds a portal-specific render font source. The generic
    engine helpers in this folder (measure, render, judge, plain, report)
    are product-generic but live alongside the portal coupling.
  - `docs/SYSTEM_DESIGN-design-compare.md` — references uml_tool
    decisions and KAN- tickets throughout.
  - `docs/ci-design-compare-job.md`, `docs/e2e-readme-design-compare.md`
    — reference portal CI and uml_tool paths.
  - `.requirements/` — several REQUIREMENTS.md files mention
    `olyaromanyuk.atlassian.net` (Jira domain, a personal identifier) and
    `orrial/uml_tool`.
  - `docs/dev-test-results.md` — has the rehearsal CI run link
    (`github.com/orrial/design_compare/actions/runs/48084133827`) and
    "Orrial console project" case 1.11 details; the final run rewrites
    this file.
- **Tracked files hold the current repo URL** (must change for the fresh
  repo if the URL changes):
  - `app/manifest.json` — `"url": "https://github.com/orrial/design_compare"`.
  - `tests/integration/test_app_manifest_contract.py` — pins the same URL.
  - `tests/integration/test_receiver_contract.py` — `_ENGINE_REPOSITORY =
    "orrial/design_compare"`.
  - `tests/integration/test_receiver_subsystem.py` — four occurrences.
  - `tests/unit/test_receiver_records.py`, `test_receiver_rendering.py`,
    `test_receiver_settings.py` — pin `"orrial/design_compare"`.
- **Webhook fixtures** name `orrial` as the account and
  `orrial-design-compare[bot]` as the bot login — these are synthetic
  fixture data (no personal identifier), but the account name must match
  the fresh repo owner if the owner changes.
- **Stage 1 campaign** is Done (84+1 green, Windows and Linux, 2026-12-08).
  Stages 2–4 are prepared run sheets; they need GitHub setup the owner
  provides.
- **uml_tool CI** has 4 engine-rule tests that are SKIPPED because
  `DESIGN_COMPARE_ENGINE` is not set; they test selectors and map rules
  against the engine's own contract.
- **No licence file** in the repo.

## 2. To Be

The engine repository is public, R-I1 passes, and a run from a
repository other than the engine's own can fetch the pinned engine.

### Fresh repository

A new repository with clean history (no personal emails in author
fields, no source-project material that cannot be published) is created
by the owner. The current dev repo stays private and holds the full
history for the campaign stages 2–4 run. The fresh repo is published
with the files determined by this ticket's scan (§3 R-1) and after R-I1
passes (§4 AC-I1).

### File changes in the fresh repo vs. the current repo

Excluded from the fresh repo:
- `reference/` — entire folder.
- `design/console/` — Orrial's proprietary design exports.
- Portal-specific e2e harness files (`e2e/login.ts`,
  `e2e/playwright.config.ts`, `e2e/helpers/login.ts`,
  `e2e/design_compare/screens.json` and any portal-specific test
  fixtures).
- `docs/dev-test-results.md` — the rehearsal copy (the final run on the
  published commit rewrites this; the rehearsal copy is not published).

Included with changes:
- `README.md` — rewritten for the public repo (no uml_tool references,
  no personal commit ids, no KAN- tickets; describes the product).
- `app/manifest.json` — `"url"` updated to the fresh repo URL.
- Receiver test contracts (`test_app_manifest_contract.py`,
  `test_receiver_contract.py`, `test_receiver_subsystem.py`,
  `test_receiver_records.py`, `test_receiver_rendering.py`,
  `test_receiver_settings.py`) — engine repository string updated.
- `.requirements/` — Jira-domain links (`olyaromanyuk.atlassian.net`)
  are either removed or redacted from published requirements docs.
- `docs/SYSTEM_DESIGN-design-compare.md` — KAN- references in comments
  are either removed or annotated as internal references.

### uml_tool CI wiring (from DC-10, comment 12885)

After the fresh repo is live and the engine URL is known, give the
product's (`orrial/uml_tool`) unit-test job the pinned engine checkout
and set `DESIGN_COMPARE_ENGINE` so the 4 currently-skipped engine-rule
tests run in CI. The probe imports `check_map` from the engine's test
suite; DC-30 moved map rules to the engine's own validator, so the probe
can be switched to `validate_project` from `engine/judge.py`.

## 3. Requirements (numbered)

1. **R-1 Privacy scan** Run a comprehensive scan of all tracked files
   and git commit history. Document every occurrence of personal
   identifiers (names, email addresses), source-project references
   (uml_tool, orrial, portal, KAN-), and third-party files that require
   a redistribution right. Record findings in a scan document.

2. **R-2 Fresh-repo file manifest** Determine which tracked files go
   into the fresh repository and which are excluded. Record the
   per-category decision (include as-is, include with changes, exclude)
   in the scan document.

3. **R-3 Public README** Write a README for the fresh repository that
   describes the product without naming the source project, the personal
   account, or any internal ticket. Covers: what the tool does, how it
   works, the map/measurement/judgement architecture, how to run it.

4. **R-4 URL migration** Update `app/manifest.json` and all receiver
   test constants that pin `"orrial/design_compare"` to the fresh repo
   URL. (This step executes after the owner names the fresh repo; it is
   not blocked by any owner action other than the URL decision.)

5. **R-5 uml_tool CI wiring** In `orrial/uml_tool`, configure the
   unit-test CI job to check out the pinned engine commit, set
   `DESIGN_COMPARE_ENGINE`, and un-skip the 4 engine-rule tests. Switch
   the probe from `check_map` to `validate_project` per DC-30. (Executes
   after the fresh repo is public and the URL is confirmed.)

6. **R-6 Design doc update** Update `docs/SYSTEM_DESIGN-design-compare.md`
   section "Going public (DC-31)" to record the current checklist status
   (DC-33 Done, scan complete, decisions recorded).

## 4. Acceptance criteria

- **AC-I1** The scan document exists, covers every tracked file category
  and git history, and finds: no personal email addresses in tracked
  file content; personal emails are only in git commit author fields
  (addressed by the fresh repo's clean history); no personal Jira
  domain in published files; no real design exports in the fresh repo.
- **AC-I2** The public README describes the product without naming
  uml_tool, orrial (as a person/org), KAN- tickets, or personal commit
  ids. It covers what the tool does, the architecture, and how to run it.
- **AC-I3** `app/manifest.json`'s `"url"` and all pinned engine
  repository strings in the receiver tests are updated to the fresh repo
  URL; the app-manifest contract and receiver contract suites pass green
  after the update.
- **AC-I4** In uml_tool's CI, the 4 engine-rule tests (config, map
  rules, font source, design fingerprint) run and pass; they are no
  longer marked skipped.
- **AC-I5** The design doc "Going public" section records: (a) DC-33
  Done date; (b) scan complete; (c) which files are excluded from the
  fresh repo.
- **AC-I6** (Owner, non-agent) The fresh repository is public, its
  history carries no personal email addresses, and a run in a repository
  other than the engine's own fetches the pinned engine without a secret
  in that repository.

## 5. Testing plan

**L1 — component (agent-executable now):**
- `tests/integration/test_app_manifest_contract.py` — the URL pin; will
  go red with the old URL if `manifest.json` changes (self-testing).
- `tests/integration/test_receiver_contract.py` — engine repository
  constant; will go red if constants diverge from the manifest contract.

**L4 — acceptance (owner-gated):**
- Stage 4 of the dev test plan (`docs/dev-test-stages-2-4.md`, case 4.1
  and 4.2): a run from another repository fetches the engine. Case 4.2
  is expected to fail when engine is still private (confirming the
  assumption), and case 4.1 passes after the flip.

## 6. Implementation plan

| # | Step | Verify |
|---|------|--------|
| 1 | Write privacy scan document `docs/publication-scan.md` | Covers all tracked file categories and git history; no category missed |
| 2 | Write public README `docs/publication-readme.md` (draft for owner review) | No uml_tool/orrial/KAN- references; describes the product end-to-end |
| 3 | Update design doc "Going public" section to record current checklist status | Section reads current; DC-33 Done recorded; files-to-exclude recorded |
| 4 | *(After owner names fresh repo URL)* Update `app/manifest.json` and receiver test constants | `test_app_manifest_contract.py` and receiver suite pass green |
| 5 | *(After fresh repo is public and URL is confirmed)* Wire uml_tool CI for the 4 engine-rule tests | The 4 tests run and pass in uml_tool CI; `DESIGN_COMPARE_ENGINE` set to pinned SHA |
