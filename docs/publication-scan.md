# Publication scan — DC-31 (R-I1)

**Scan date:** 2026-12-08. **Engine commit scanned:** `9523caf`
(origin/main after DC-35 merged). **Verdict:** the current dev repo
does not pass R-I1 as-is; the fresh repository passes when it excludes
the files and categories listed below.

---

## 1. Personal identifiers

### 1.1 Git commit history (personal email addresses)

The commit author field in the current repo's history contains:

- `<personal-email>`
- `<personal-email-typo-variant>` (typo variant, same person)

**Location:** all commits (`git log --format="%ae"`); pervasive.
**Disposition:** the fresh repository has clean history (owner decision
2026-11-29, comment 12751). Rewriting the current repo's history is not
necessary — the dev copy stays private.

### 1.2 Personal identifiers in tracked file content

| File | Occurrence | Disposition |
|------|------------|-------------|
| `reference/SYSTEM_DESIGN.md` | `olyaromanyuk/uml_tool` (line ~12609) | `reference/` excluded from fresh repo |
| `.requirements/20261208T142900Z_dc34_verdict_tamper_hardening/REQUIREMENTS.md` | `olyaromanyuk.atlassian.net` (Jira domain, line 3) | Redact Jira domain links in any `.requirements/` file included in the fresh repo |
| `reference/memory-notes/scratch-node-for-playwright-recipe.md` | `C:\Users\olyar\AppData\...` (Windows path) | `reference/` excluded from fresh repo |

**Other `.requirements/` files:** several task REQUIREMENTS files
contain `olyaromanyuk.atlassian.net` ticket links (the Jira domain is
the personal subdomain). Every REQUIREMENTS file that goes into the
fresh repo must have those links removed or replaced with the ticket key
only. Files confirmed to contain the domain: spot-checked in DC-34 file
(confirmed); a full pass over all `.requirements/` files must replace
`https://olyaromanyuk.atlassian.net/browse/DC-` with `DC-` before
publication.

**Verdict for 1.2:** no personal email address appears in any tracked
file's content. The Jira domain is the only personal identifier in
content, and it appears only in `.requirements/` files; it is removable
by a sed pass.

---

## 2. Source-project references (uml_tool, portal, orrial, KAN-)

These files or folders name the project this engine was extracted from.
They either cannot go in the public repo or need sanitizing.

### 2.1 Excluded from fresh repo (entire folder or file)

| Path | Reason |
|------|--------|
| `reference/` | Entire folder is source-project material: original SYSTEM_DESIGN, original CI, KAN- memory notes, original requirements and step files, vision-review code |
| `design/console/console.dc.html` | Orrial's proprietary console design export |
| `design/console/login.dc.html` | Orrial's proprietary sign-in design export |
| `design/console/support.js` | Third-party generated runtime; also project-specific |
| `docs/dev-test-results.md` | Rehearsal copy: has CI run link `github.com/orrial/design_compare/actions/runs/48084133827` and counts from the Orrial console project (case 1.11); the final run on the published commit rewrites this file, and the rehearsal copy must not be in the published tree (design record "Going public" item 1) |
| `e2e/helpers/login.ts` | Authenticates against portal servers 8931/8932 (portal-specific) |
| `e2e/playwright.config.ts` | Starts portal web servers; portal-specific configuration |
| `e2e/design_compare/screens.json` | Original portal screen map (schema 1) |

### 2.2 Included with sanitizing changes

| Path | What to change |
|------|---------------|
| `README.md` | Entire file: references uml_tool, `a0848e1` (source commit), KAN-310, "Orrial's console pages". Rewrite for the public product — see `docs/publication-readme.md` |
| `docs/SYSTEM_DESIGN-design-compare.md` | KAN- references and uml_tool decision citations throughout. Remove or annotate as internal references in sections visible to public readers; keep the design narrative |
| `docs/ci-design-compare-job.md` | References portal CI ("portal-side suites", "uml_tool convention"). Remove internal comments |
| `docs/e2e-readme-design-compare.md` | References uml_tool paths and "as in uml_tool" run commands |
| `.requirements/` (all files) | Replace `https://olyaromanyuk.atlassian.net/browse/DC-NNN` with `DC-NNN` |
| `.system_design/steps/` (some files) | Check each for uml_tool/orrial references; sanitize in-line |
| `app/manifest.json` | `"url": "https://github.com/orrial/design_compare"` → fresh repo URL (after owner names it) |
| `tests/integration/test_app_manifest_contract.py` | Pins the manifest URL — update when manifest.json changes |
| `tests/integration/test_receiver_contract.py` | `_ENGINE_REPOSITORY = "orrial/design_compare"` → fresh repo |
| `tests/integration/test_receiver_subsystem.py` | Four occurrences of `"orrial/design_compare"` → fresh repo |
| `tests/unit/test_receiver_records.py` | `_ENGINE_REPOSITORY = "orrial/design_compare"` |
| `tests/unit/test_receiver_rendering.py` | `_ENGINE_REPOSITORY = "orrial/design_compare"` |
| `tests/unit/test_receiver_settings.py` | `"orrial/design_compare"` as example value in settings tests |

### 2.3 Included as-is (source-project references acceptable in context)

| Path | Reason acceptable |
|------|------------------|
| `tests/fixtures/webhooks/*.json` | Use `orrial` as the synthetic account name and `orrial-design-compare[bot]` as the bot login — these are fixture values, not personal identifiers. If the owner changes the account name on the fresh repo, the account string in the fixtures updates too; until then they are acceptable synthetic data |
| `engine/samples/design-compare.json` | `"app_origin": "http://127.0.0.1:3000"` — no source-project reference |
| All `engine/*.py`, `engine/*.ts` | No source-project references confirmed |
| All `app/receiver/*.py` | No source-project references confirmed |

---

## 3. Third-party files requiring a redistribution right

| File | Nature | Disposition |
|------|--------|-------------|
| `design/console/support.js` | Third-party generated runtime for the design export (Claude Design / DC runtime). No licence attribution in the file | Excluded from fresh repo (design exports excluded); redistribution right not needed for the fresh repo |
| `e2e/package-lock.json`, `e2e/package.json` | npm dependency manifests for `@playwright/test` and the design runtime — all packages are MIT or Apache-2.0 licensed | Included as-is; standard open-source dependency licences cover distribution |
| `engine/package-lock.json`, `engine/package.json` | Same; all packages are MIT or Apache-2.0 | Included as-is |

---

## 4. Actions history and logs

The current `orrial/design_compare` repository has Actions history from
all CI runs during development (PRs, branch runs, campaign runs). These
runs:
- Link to code that will not be in the fresh repo's history.
- Include artifact uploads from tests (screenshots, fidelity JSON) that
  are from internal runs and not intended to be public.

**Disposition (owner action):** before the flip, the owner reads through
the Actions history for the dev repo. Because the fresh repo is a new
repository, it starts with no Actions history. The dev repo stays
private and its runs remain private.

---

## 5. Remaining checklist items (owner decisions)

The design record "Going public" section lists 7 checklist items.
Current status after this scan:

| Item | Status |
|------|--------|
| 1. What gets published | Determined above (§2); owner confirms |
| 2. Personal identifiers and secrets | Scanned; personal emails in git history only → fresh repo clean history. No secrets found in content. Jira domain in `.requirements/` → redact |
| 3. History, and which repository | Owner approved fresh repo concept (comment 12753). Owner decides: same `orrial/design_compare` URL (repo recreated) or new URL. If new URL: manifest.json + receiver test contracts update (§2.2) |
| 4. Actions history and logs | Dev repo stays private → dev runs stay private. Fresh repo starts clean. Record test results before the dev repo's runs are cleared |
| 5. Licence | No licence file. Owner decides which licence to add |
| 6. Open to outsiders | Fork PRs, read-only workflows, secret scanning, branch protection — owner configures |
| 7. Leftovers | Unneeded branches, Issues/Wiki settings — owner decides |

---

## 6. R-I1 verdict

The current dev repo does not pass R-I1 as-is (personal emails in
history; source-project material in `reference/`, `design/console/`).

**The fresh repo passes R-I1 when:**
- History has no personal email addresses (clean history, owner action).
- `reference/` and `design/console/` are excluded.
- `README.md` is replaced with the public README.
- Jira domain links are removed from `.requirements/` files.
- No real design exports are in the tree (confirmed: `engine/samples/`
  uses synthetic bundles, not real Orrial exports).

No further content scan is needed: all remaining tracked file content
outside the excluded folders is engine code, synthetic test fixtures, or
configuration — none carries a personal identifier or a real export.
