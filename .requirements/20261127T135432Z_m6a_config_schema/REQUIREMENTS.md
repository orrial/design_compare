# REQUIREMENTS — M6a: config schema + project-agnostic sweep + version stamp (DC-20)

Task folder: `20261127T135432Z_m6a_config_schema`. Parent spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(M6a in §6 item 7, R-F1/R-F2 in §3 F, ACs §4, testing plan §5). Ticket:
DC-20 (was blocked by DC-9, **Done** 2026-11-27 — PR #5 merged
`650651d`; blocks DC-21 M6b). Scope sources: the DC-20 description;
`docs/tool-user-journeys.md` Branch 2 ("Per-project surface = exactly
two things: one config file … + the map") and J0 (the installer fills
the config) — note Branch 2/J0 enumerate seven config items, a list
that predates R-C1; R-F1's nine-field list (§3 F) is the authoritative
surface and the journeys are not later "corrected" to match the schema;
the design doc To-Be section (the engine is the `engine/`
folder; the predecessor `e2e/` machinery waits for its own milestones).

**Scope boundaries (sibling tickets, not this one):** DC-21 (M6b) builds
the reusable workflow + caller template; DC-22 (M6c) builds the engine's
own CI + local/CI byte parity. `engine/ingest.py` is **not modified** —
its explicit-path CLI keeps serving M1b's dogfood check.

## 1. As Is (verified 2026-11-27)

- The engine is exactly `engine/ingest.py` (PR #5): stdlib-only, loaded
  by path, CLI `digest`/`check`/`record` taking **explicit paths**. It
  contains no portal/uml_tool/orrial term and no network import (grepped
  2026-11-27) — clean, but nothing *holds* it clean.
- **No config concept exists.** Every stage path is hand-supplied. There
  is no conventional config file name for the M7 receiver to detect
  ("if the config file is present on the default branch" — R-H2 needs a
  stable name), and no schema any installer can fill (J0 step 3).
- **No version stamp.** Nothing in `engine/` identifies the engine
  version; R-F2's on-request-only updates and R-I3's tag-per-release
  flow have no runtime anchor.
- **No agnosticism contract.** A PR adding `portal` (or any first-project
  coupling) to engine code would pass every suite.
- R-F1's "whole pipeline" is, today, ingest only: the renderer (M2),
  map schema 2 (M3a), measure/judge (M3), statuses/readers (M4) and
  token conformance (M5) are unbuilt. The synthetic bundle generator
  (`tests/bundle_generator.py`, M0) can emit valid export fixtures.

## 2. To Be

The engine gains its per-project surface as **one config file** and the
contracts that keep it project-agnostic and versioned:

- `engine/config.py` — the schema, loader and validator for
  `design-compare.json` (schema version 1): exactly R-F1's field list,
  strict (unknown keys rejected, loud `ConfigError` naming field and
  cause, mirroring `IngestError`), all paths validated at load.
- `engine/version.py` — the engine version stamp (`ENGINE_VERSION`,
  SemVer), the single source later milestones and the release flow
  (R-I3) read.
- Contract suites (L2) that make both properties stick: the
  project-agnostic sweep (banned terms, no fetch-client imports) and
  the version stamp, each with negative probes proving the contract
  catches a violation.
- The **sample project**, committed at `engine/samples/` — the
  schema-v1 config, the generator-built export bundle, and the stub
  sources it names — drives the available pipeline from the config
  alone. Reconciliation: M3a (DC-12, merged while this ticket was in
  flight) had committed a three-field `config.json` stub in the same
  folder before any schema existed; M6a upgrades it to the full schema
  under the pinned filename (`design-compare.json`, F7), so the repo
  models exactly one config shape, and a digest pin keeps the
  committed bundle identical to the generator's output (regenerate it
  when the generator changes).

**Progressive acceptance (dispatch-order reading, flagged for owner
review).** DC-20 was dispatched after M1 with only DC-9 as its blocker,
so its "sample project runs end-to-end on config alone" acceptance is
satisfied over the stages that exist: ingest today; each later milestone
(M2–M5) extends the same config-driven run; the full-letter acceptance
re-proves when the last stage lands. Building M2–M5 first would have
contradicted the recorded dispatch; this note makes the reading explicit
rather than silent.

### Design decisions and why

- **JSON, not YAML.** The engine stays stdlib-only (the property
  `engine/ingest.py` established; CI installs pytest/hypothesis/pyyaml
  for *tests*, not for the runtime). YAML would make `pyyaml` a runtime
  dependency of a public engine; the map is already JSON, so installers
  see one format. JSON cannot carry comments, so the "commented config
  skeleton" of R-H1/J0 is carried by the welcome-PR body plus the field
  reference this module's docstrings and the design doc provide —
  recorded now so M7 does not improvise.
- **The file name is pinned: `design-compare.json`, project repo root.**
  R-H2's receiver must detect "the config file is present on the default
  branch" by a stable name; the constant lives here (`CONFIG_FILENAME`)
  as the single source, and M7 consumes it instead of restating it.
- **Paths are project-repo-relative, forward slashes, and must exist.**
  R-G3 records paths repo-relative only; absolute paths leak usernames
  into a file installers commit (R-I1's identifier guard); `..` escapes
  break the pinned-workflow execution model. Load-time existence checks
  give J0's "missing prerequisites fail loudly naming the gap" (R-G2)
  before any stage runs. Drive letters, backslashes, `~`, and absolute
  forms are rejected with the field named.
- **Export folder shape: canvases are immediate subfolders, each holding
  exactly one `*.html` bundle.** The DC-20 description fixes "multiple
  canvases = export-folder subfolders"; one bundle per canvas folder is
  the unambiguous reading, and zero canvases or two bundles in one
  folder fail loudly naming the folder — the export is the pipeline's
  primary input and ambiguity here would surface as a mysterious
  downstream failure instead.
- **Sweep scope is `engine/` only.** The design doc records the engine
  as the `engine/` folder while the predecessor `e2e/` machinery "waits
  for its own milestones"; sweeping `e2e/` now would be work its
  replacement (M2–M5) deletes anyway, and the uml_tool app-side
  couplings belong to the private project repo. Tests are exempt: the
  contract suite itself must contain the banned terms to test the ban.
  Banned terms: `portal`, `uml_tool`, `uml-tool`, `orrial`
  (case-insensitive substrings) — R-F1's letter plus the first
  project's name, which the two-repo split (Q-K) keeps out of engine
  code for the same reason.
- **No-auto-update contract = no fetch clients in engine imports**
  (`urllib.request`, `http.client`, `requests`, `httpx`). R-F2's engine
  half ("no engine code path fetches a newer engine") is best pinned at
  the import level: the engine is offline compute; updates happen only
  when an installer bumps the workflow pin (Q-D). Worded so M2's local
  renderer can still *serve* pages (`http.server` is not a fetch
  client) without weakening the ban.
- **`default_tolerances` is optional; the engine defaults are 8 px /
  ΔE 3.0** — J5's starting values, owner-approved 2026-11-07 (design
  doc, KAN-227 departures). M6a validates the shape (R-C1's: `layout_px`
  number or `{x, y}` or null; `delta_e` number or null) and exposes the
  defaults as constants; M3+ consumes them.
- **`browser_projects` must be a non-empty subset of the engine's
  supported set — `chromium` in v1** (R-B2). The predecessor's
  three-browser matrix belongs to the uml_tool pipeline; a config
  asking for an unsupported project fails naming it rather than
  silently narrowing.
- **Login storage states are committed files in v1** (the
  seeded/fixture-customer model, R-C1). An installer that generates
  storage states at run start must write them before the engine loads
  the config — recorded here as an ordering constraint handed to
  DC-21 (M6b), whose workflow owns the run-start sequencing; load-time
  existence checks would otherwise fail every CI run with no
  documented recovery.
- **`ENGINE_VERSION` is not the digest schema version.** Ingest's
  `MANIFEST_SCHEMA_VERSION` versions the refresh-manifest contract;
  the engine stamp versions releases (R-I3 tags). Conflating them would
  couple release cadence to the bundle contract. The tag-agreement
  check (release tag == `ENGINE_VERSION`, R-I3) lands with DC-22's
  engine CI — no other milestone owns it.

## 3. Requirements

1. **F1 — Config module.** `engine/config.py` loads
   `design-compare.json` (schema version 1) with exactly these fields:
   `schema_version`, `design_export_path`, `map_path`,
   `route_manifest_path`, `persona_list_path`, `app_start_command`,
   `login_storage_state_paths`, `font_source`, `browser_projects`,
   `default_tolerances` (optional). Unknown keys, missing required
   keys, and wrong types fail with `ConfigError` naming the field. The
   config file's own failure modes are module failures too: a file
   that is absent, unreadable, or not valid JSON fails with
   `ConfigError` naming the file and the cause (mirroring
   `load_manifest`'s OSError/JSONDecodeError handling in
   `engine/ingest.py`) — a raw `FileNotFoundError`/`JSONDecodeError`
   never escapes. The file is read UTF-8 with the byte-order mark
   tolerated (`utf-8-sig`), so a Windows-edited config is not rejected
   for its BOM.
2. **F2 — Path discipline.** Every path field is a relative
   forward-slash path (no absolute, drive letter, backslash, `~`, or
   any `.`/`..` segment — escaping or not), resolved against the
   project root (the config file's directory), and validated to exist
   at load time — file fields
   (`map_path`, `route_manifest_path`, `persona_list_path`, each
   `login_storage_state_paths` value) must be files; folder fields
   (`design_export_path`, `font_source`) must be directories. An
   empty-string path value fails naming the field (a silent
   `Path("")` would resolve to the config directory itself). Every
   violation names the field and the offending value.
   `login_storage_state_paths` may be an empty object — a public-only
   project (R-C1's `public` origins) has no login states; a non-empty
   map has every value validated as a file. The parent AC's phrase
   "engine-relative paths" and this ticket's "project-repo-relative"
   are the same rule: the config lives at the project repo root, and
   in the engine's own sample project that root is the engine repo.
3. **F3 — Export folder contract.** `design_export_path` contains at
   least one immediate subfolder (a canvas); each canvas subfolder
   contains exactly one `*.html` file (the bundle). Zero canvases, an
   empty canvas folder, or two-plus bundles in one canvas folder fail
   naming the folder. The loader exposes the resolved canvas list
   (name → bundle path) **sorted lexicographically by folder name** —
   a pure function of names, never of filesystem traversal order
   (DC-22's byte-identical `fidelity.json` depends on it).
4. **F4 — Browser projects.** `browser_projects` is a non-empty array,
   subset of the engine's supported set (`chromium` in v1); anything
   else fails naming the unsupported project.
5. **F5 — Default tolerances.** When present: `layout_px` is a number,
   `{x, y}` object, or null; `delta_e` is a number or null; no other
   keys. When absent, the loader fills the engine defaults
   (`DEFAULT_TOLERANCES` = 8 px / 3.0). Invalid shapes fail naming the
   field.
6. **F6 — Schema version gate.** `schema_version` must be the integer
   `1`. Missing, non-integer, or unknown values fail naming the version
   — an installer whose config is newer than its pinned engine gets a
   loud, named upgrade message (the on-request update path, R-F2),
   never a silent misread.
7. **F7 — Conventional file name.** `CONFIG_FILENAME =
   "design-compare.json"` is the single source M1b (skeleton), the M7
   receiver (detection), and the docs use.
8. **F8 — Version stamp.** `engine/version.py` defines `ENGINE_VERSION`
   as a SemVer string; it is the only version constant in `engine/`
   (the ingest manifest schema version and the config schema version
   excepted, each documented — three distinct version axes: release
   stamp, bundle contract, config schema).
9. **F9 — Project-agnostic sweep contracts.** (a) No banned term
   (`portal`, `uml_tool`, `uml-tool`, `orrial`; case-insensitive) in
   any file under `engine/`; (b) no fetch-client import in any
   `.py` file under `engine/` (both halves recursive) — banned roots:
   `urllib.request`, `http.client`, `requests`, `httpx`, matched at
   the AST level: any `import` or `from … import` whose resolved
   module name equals or starts with a banned root (so
   `from urllib import request` is caught like `import
   urllib.request`). `socket`/`urllib3`-class transports are outside
   the enumerated v1 ban — a recorded scope decision, revisited when a
   milestone needs one. Both contracts ship negative probes: a
   violation planted in a temporary tree is caught, and the failure
   names the file (and term/import).
    *Accepted amendment (DC-11; the owner's merge of PR #11 on 2026-11-29 accepted it):* both scans skip the gitignored top-level
    folders `engine/node_modules`, `engine/test-results` and
    `engine/playwright-report`, and a contract case fails if anything in
    them is ever committed.
10. **F10 — Sample-project run from config alone.** A synthetic project
    (generator-built bundle in an export subfolder; stub map, route
    manifest, personas, login state, font source; `design-compare.json`
    referencing only project-relative paths) loads via
    `load_config` and drives the available pipeline — ingest + digest
    per canvas — without any other input; a config pointing at anything
    missing or invalid fails before any stage runs, naming the gap.

**Out of scope (recorded):** the reusable workflow and caller template
(DC-21 — which inherits the storage-state ordering constraint above),
engine CI and byte parity (DC-22 — which inherits the
tag==`ENGINE_VERSION` check), any renderer/map/measure/judge change,
and `engine/ingest.py` modifications.

## 4. Acceptance criteria

- **F1** A minimal valid config loads, returning every field typed and
  resolved; each of these fails naming the field: an unknown key, a
  missing required key, `app_start_command` as a number,
  `login_storage_state_paths` as a list, an empty
  `browser_projects`. An absent config file fails naming the file; a
  config that is not valid JSON fails naming the file and the JSON
  error; a BOM-prefixed config loads; a config carrying a `NaN` or
  `Infinity` literal fails naming the non-finite token (not valid
  config JSON per RFC 8259).
- **F2** Each of these fails naming the field:
  `/etc/design`, `C:\\design`, `..\\design`, `../design`,
  `design/../map`, `design/./map`, `.`, `~/design`, `design\\export`,
  and the empty
  string; a config whose `map_path` names a missing file
  fails naming `map_path` and the path; a `font_source` pointing at a
  file (not a directory) fails; a `login_storage_state_paths` value
  pointing at a directory fails; an empty `login_storage_state_paths`
  object loads (public-only project).
- **F3** The sample project's export folder (one canvas, one bundle)
  loads and the canvas list exposes the bundle path; a two-canvas
  export folder exposes them in lexicographic name order; an empty
  export folder, a canvas folder with zero `*.html`, and one with two
  fail naming the folder.
- **F4** `["chromium"]` passes; `[]`, `["firefox"]`, and
  `["chromium", "chromium"]` (duplicate) each fail naming the project
  or the shape.
- **F5** `{"layout_px": 8}` and `{"layout_px": {"x": 2, "y": 4},
  "delta_e": null}` pass; `{"layout_px": null}` passes (the axis is
  switched off, R-C1); `{"layout_px": "8"}`, `{"delta_e": [1]}`,
  and `{"unknown": 1}` fail naming `default_tolerances`; an absent
  field loads with the engine defaults filled.
- **F6** `1` passes; `"1"`, `2`, and absent each fail, and the `2`
  failure's message names both the config's version and the engine's
  supported version.
- **F7** The constant equals `design-compare.json`; the sample project
  and its tests use it (no literal path restated in tests).
- **F8** `ENGINE_VERSION` matches SemVer (MAJOR.MINOR.PATCH); removing
  `engine/version.py` fails the stamp contract test.
- **F9** Both contracts pass on the repository as committed; the
  repo-scoped sweep first asserts the scanned set includes the known
  engine modules (`ingest.py`, `config.py`, `version.py`), so a scan
  that walks zero files cannot pass vacuously; planting
  `portal` in a temp engine file fails (a) naming the file and the
  term; planting `import urllib.request` **and** planting
  `from urllib import request` in temp engine files each fail
  (b) naming the file and the import. The planted-tree probes run
  against a temporary copy, never the real tree.
- **F10** The committed sample project loads from config alone and the
  available pipeline runs on it (config loaded, ingest + digest per
  canvas); the committed bundle is digest-equal to a fresh generator
  build; a config naming a missing source (mutation) fails the load
  naming the field before any ingest runs.

## 5. Testing plan

| Layer | What | Notes |
| --- | --- | --- |
| L1 unit (`tests/unit/test_engine_config.py`) | schema cases for F1–F6: valid minimal config, per-field failure cases, tolerance shapes, version gate, canvas enumeration, defaults fill | pytest, stdlib config module loaded by path (repo pattern); one Hypothesis property: every generated illegal path shape (absolute, drive, backslash, `~`, forward-slash `..` traversal) is rejected naming the field |
| L2 contract (`tests/integration/test_engine_project_agnostic_contract.py`) | F8 stamp, F9 sweep + no-fetch bans with negative probes on a temp tree, F10 sample-project run from config alone, F7 constant | integration because it wires generator → export tree → config → ingest across modules; negative probes prove the contracts can fail |
| CI lockstep | both suites added to `ci.yml`'s explicit list **and** the CI contract test's `CI_TEST_FILES` | per the established pattern; python 3.12, deps unchanged (stdlib config needs nothing new) |
| mutation checks (hand) | remove `schema_version`; plant an absolute path; plant `portal` in a temp engine file; plant `import urllib.request` and `from urllib import request` | each must make the named test fail with the field/file in the message |

Layer note: the parent §5 row places "engine config schema" at L2; per
the parent's own smallest-layer rule, pure schema validation sits at
L1 here, and only the cross-module wiring (generator → export tree →
config → ingest, plus the repo-scoped contracts) is L2. F7 is asserted
in the L2 suite, beside its consumers.

Not re-proven here (recorded, not silent): the predecessor's judge/plain
suites, the ingest suite, and the CI/render contract suites are
untouched and must stay green — this ticket adds contracts, it does not
move behaviour.

## 6. Implementation plan (smallest sequential changes; test first)

1. **Design record.** M6a section in
   `docs/SYSTEM_DESIGN-design-compare.md` (this file's §2, condensed to
   the To-Be decisions); step file
   `.system_design/steps/m6a_config_schema.md`; regenerate the index
   (`python scripts/regenerate_step_index.py`, exit 0). Verify: doc
   section matches this REQUIREMENTS; index valid.
2. **Config module, TDD.** Write `tests/unit/test_engine_config.py`
   (red — module missing), then `engine/config.py` +
   `engine/version.py` (green). Verify: the suite passes; every
   failure-case test was watched red before its guard existed
   (per-case: assert the module/API absent first, then implement).
3. **Sweep + stamp + sample contracts, TDD.** Write
   `tests/integration/test_engine_project_agnostic_contract.py`:
   negative probes first (plant violations in a temp tree, watch the
   contract functions fail), then the repo-scoped assertions (green on
   the clean tree), then the sample-project run. Verify: suite green;
   each probe watched red against a planted tree.
4. **CI lockstep.** Add both suites to `ci.yml` and to
   `CI_TEST_FILES` in the CI contract test. Verify: CI contract suite
   green locally; nothing else in it drifted.
5. **Full verification.** All suites in the CI list run locally (note:
   the Windows-main-checkout CRLF quirk means CI is authoritative for
   runtime-JS content comparisons); ruff 0.17.0 clean on every new
   file (line length 120). Verify: full suite list run recorded in the
   PR.
6. **Review + land.** `code-reviewer` after each code step (spec
   trace: this REQUIREMENTS + parent §3 F); converge to APPROVE; PR
   from `worktree-carol` to `main`; Jira DC-20 implementation comment;
   watch checks; **do not merge** (owner merges).
