# REQUIREMENTS — M0: synthetic bundle generator + corruption knobs (DC-8)

Task folder: `20261125T165033Z_m0_bundle_generator`. Parent spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(M0 in §6, R-A1..A5 in §3.A, testing plan §5). Ticket: DC-8 (blocks
DC-9). Normalization prototype: `scratch/diff_exports2.py` (untracked
worktree record; its parsing regexes are the proven reference).

## 1. As Is

- The repo has no engine code and no fixture source. The predecessor
  suites (`tests/unit|integration`) cover the old three-file export
  (`design/console/`), not the bundled single-file format.
- The bundled export contract is recorded (research doc + worktree
  memory `orrial-export-bundle-format`) but no tool can produce a bundle
  for tests, so M1 (ingest) has nothing to test against without the real
  personal export — which must never enter this repo (R-I1).

## 2. To Be

A test-side generator, `tests/bundle_generator.py`, that builds a valid
minimal **two-page** bundle in exactly the recorded layout, plus
corruption knobs for each ingest-failure contract, and a reference
unpacker the tests use to inspect what was built. Every build
regenerates all UUIDs, so M1's digest-equality property is provable in
CI on fixtures alone. No engine runtime code ships in M0. M1's
remaining validation fixtures (a missing `page_order` section, an
injected extra section, a non-gzip entry) are small mutations of the
generator's output on the M1 side; the knob list stays closed per
DC-8.

## 3. Requirements

1. **Layout fidelity** — the generated bundle matches the decoded real
   export's shape: outer gallery sections `template` (JSON string),
   `page_order` (UUID array), `manifest` (UUID → `{mime: "text/html",
   compressed: true, data: base64(gzip(page))}`), `ext_resources` (`[]`);
   each page, once decoded, carries nested `template` (JSON string of DC
   markup), nested `manifest` (UUID → runtime JS `text/javascript` and
   font `font/woff2` entries), nested `ext_resources` (network URL list
   with `id` + `uuid` fields), and a per-page `page_order` — present in
   every real page as an **empty array** (found by probing the real
   export on 2026-11-25; DC-8's text omits it). Page markup references
   its nested manifest UUIDs, as the real markup does.
   Probed facts the generator reproduces (verified against the real
   export, 2026-11-25): outer sections in file order `manifest`,
   `ext_resources`, `page_order`, `template`; outer entries
   `{mime, compressed, data}`, all `text/html` + `compressed: true`; 31
   pages, order equals the manifest keys; outer `ext_resources` is `[]`;
   the outer template embeds one UUID per page; per-page section set
   `{template, manifest, page_order, ext_resources}`; nested entries
   `{mime, compressed, data}` with mimes `text/javascript` (compressed
   true) and `font/woff2` (compressed false) — 4 entries per page in the
   real export, the generator emits the minimal 2 (the shape, not the
   count, is the contract); nested `ext_resources` entries are exactly
   `{id, uuid}` and page one lists the two cdn.jsdelivr.net react URLs
   the renderer will pin (the font pins come from the markup's own
   helmet links, not ext_resources).
2. **Realistic markup** — page markup is real DC markup shape: `<x-dc>`,
   `<helmet data-dc-atomics>`, `sc-if`/`sc-for` with `hint-placeholder-*`
   attributes carrying `{{ true }}`/`{{ false }}` constants, dotted
   `{{ }}` lookups, `<script type="text/x-dc" data-dc-script
   data-props>` with a `DCLogic` subclass and `state`, and a `<title>`
   element whose text is stable, UUID-free and per-page distinct (the
   map key).
3. **UUID regeneration** — every `build_bundle()` call produces fresh
   UUIDs everywhere they appear (page keys, page_order, nested resource
   ids, template/markup references — the outer gallery shell embeds each
   page key, so masked-template equality is non-vacuous); two builds
   differ byte-for-byte but compare equal after UUID masking.
4. **Corruption knobs** (each opt-in via keyword, applied to the first
   page): `bad_hole` (a `{{ a + b }}` non-lookup hole in page markup,
   placed in plain text — never inside a `hint-placeholder-*` attribute,
   where a constant would be legal), `missing_nested_template` (page 1
   loses its nested `template` section), `unexpected_mime` (a nested
   manifest entry outside the recorded mime set), `truncated_gzip`
   (page 1's outer manifest `data` cut mid-stream to a multiple of 4
   base64 characters, so base64 still decodes and gzip decompression
   raises — never a base64 error). Markup knobs mutate the decoded page
   before gzip+base64; truncation mutates the encoded entry after.
5. **Reference unpacker** — `unpack_bundle()` parses a bundle the same
   way the prototype did (section regexes, gzip+base64 decode), for
   tests only; M1 replaces it with the real ingest module.

## 4. Acceptance criteria

- AC-1 (req 1) A built bundle unpacks: 2 pages by title; outer section
  set is exactly the four recorded sections; each page's section set is
  exactly `template`/`manifest`/`page_order`/`ext_resources` with
  `page_order` empty; outer `ext_resources` is `[]`; `page_order` equals
  the manifest keys in order; manifest entries decode to the pages in
  `page_order` order.
- AC-2 (req 2) Decoded markup contains `x-dc`, `helmet data-dc-atomics`,
  a `hint-placeholder-*="{{ false }}"` constant (constants legal only
  inside `hint-placeholder-*` attributes), a dotted lookup, and a
  `text/x-dc` `DCLogic` script; no `{{ }}` hole that is not a dotted
  lookup or an allowed constant.
- AC-3 (req 3) Two builds: raw strings differ; every UUID differs;
  UUID-masked markup of each page and the masked outer template compare
  equal (the CI digest-equality property).
- AC-4 (req 4) Each knob produces its named breakage: markup holds
  `{{ a + b }}`; page 1 has no nested `template` section (page 2
  intact); a nested mime outside `{text/html, text/javascript,
  font/woff2}` exists; decompressing page 1's entry raises a
  gzip-family error (`BadGzipFile` or `EOFError`), never a base64
  error.
- AC-5 (empirical) The reference unpacker parses the recorded real
  export (run locally from Downloads, never committed) and finds the
  recorded 31-page shape — layout fidelity checked against reality, not
  only against the generator's own output.

## 5. Testing plan

L1 unit only (lowest layer that can prove each claim; no property
space exists — the generator has no free parameters beyond the knobs,
and UUID nondeterminism is the specified behaviour, asserted directly):
`tests/unit/test_bundle_generator.py`, stdlib + pytest, one behaviour
per test, names read as a spec. Watch each fail before implementing.
Mutation check (hand, after green): remove the UUID masking from the
comparison — AC-3's test must fail; weaken a knob — its test must fail.
Existing suites must stay green (nothing they load changes).
CI note: amended 2026-11-25 — main's inherited workflow was rebuilt by
PR #4 (worktree-carol) to run only the suites this standalone repo can
prove (one `unit-and-contract-tests` job, explicit suite list pinned by
`tests/integration/test_e2e_design_compare_ci_contract.py`). This
branch collects `tests/unit/test_bundle_generator.py` in that job and
extends the contract test's pin in lockstep, so the "provable in CI"
acceptance is met on this PR. The browser e2e/lint machinery still
returns with M6's engine CI (DC-22), per the workflow's own comment.

## 6. Implementation plan

1. Copy the approved design record into the branch (To-Be doc section,
   master REQUIREMENTS, journeys + research docs) → verify: doc diff is
   the recorded insert + the generator paragraph.
2. Write `tests/unit/test_bundle_generator.py` (AC-1..AC-4) → verify:
   collection fails (module missing), then each test fails for its named
   reason against a stub.
3. Implement `tests/bundle_generator.py` → verify: suite green; ruff
   at the CI pin (0.17.0) clean on the new files; Google-style
   docstrings on every function and module.
4. AC-5 empirical check against the real export → verify: 31 pages,
   recorded section sets, then delete nothing (the export was only read).
5. Hand mutation checks → verify: named tests fail, restore.
6. Review with `code-reviewer` (traces AC-1..AC-4 to tests), then PR.
