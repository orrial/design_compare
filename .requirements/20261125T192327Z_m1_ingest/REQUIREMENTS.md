# REQUIREMENTS — M1: ingest — unpack, normalize UUIDs, design digest, refresh check (DC-9)

Task folder: `20261125T192327Z_m1_ingest`. Parent spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(M1 in §6, R-A1..A5 in §3.A **as amended by DC-18**, acceptance §4,
testing plan §5). Ticket: DC-9 (blocked by DC-8, Done; blocks DC-10,
DC-11, DC-12, DC-20). Scope sources beyond the master spec: the two
DC-9 comments (DC-8 handoff, 2026-11-25: per-page `page_order`
contract, M1-side fixture mutations, no lenient unpack; DC-18
amendments, 2026-11-25: ext_resources as normalized provenance pairs,
ds-vars disagreement failure, R-A5 presence shape) and research doc
§8 item 7. Fixture source: `tests/bundle_generator.py` (M0, PR #3).

## 1. As Is

- The repo has **no engine runtime code**. M0 delivered the fixture
  generator plus a lenient reference unpacker (`tests/bundle_generator.py`,
  collected in CI by PR #3's second commit, `dceb1a9`, after PR #4
  rebuilt the workflow) — built for inspecting fixtures,
  explicitly not ingest.
- The bundled-export contract is recorded (research §8, master
  R-A1..A5, DC-8/DC-9 scope notes) but nothing consumes a bundle: no
  strict unpack, no UUID normalization, no design digest, no refresh
  check, no way to run one.
- Digest equality across regenerating UUIDs is proven only at the
  generator level (two builds differ raw, masked markup compares
  equal) — not by an actual digest pipeline.
- **Recorded facts from the two real exports** (read-only probe of
  both files in Downloads, 2026-11-25; scripts stayed in the ignored
  `.claude/tmp/`, nothing committed): 31 pages; outer and per-page
  section sets exactly as recorded (note: the real per-page *file
  order* is `manifest, ext_resources, page_order, template` — the
  per-page contract is a **set** contract, not an order contract; the
  fixture emits a different order and that is fine); outer
  `ext_resources` `[]`; `page_order` equals the manifest keys; outer
  and nested manifest keys all UUIDs; titles unique and each page
  shell's `<title>` equals its markup's `<title>`. Per-page
  `ext_resources`: exactly 2 entries, both cdn.jsdelivr.net
  react/react-dom UMD URLs — **no gstatic entries** (fonts come from
  the inline `@font-face` set) — and **every uuid resolves to a
  same-page nested id**. Compression pins hold on every entry
  (`text/javascript` compressed, `font/woff2` not). Every UUID-shaped
  token in markup is a traversal id (page key or that page's nested
  manifest id; 4 tokens per page, 0 strays) and the outer template's
  UUIDs are all page keys. `{{ }}` holes: 215 distinct contents across
  all pages, **every one an identifier path** — single names (`{{ nav
  }}`, `{{ k }}`) or dot-separated (`{{ item.badge }}`), never an
  expression; the observed `hint-placeholder-*` attributes
  (`-count`, `-val`) carry only `true`/`false`. Exactly one
  `<style data-dc-design-system-vars>` per page; inner text
  byte-identical across all pages of both exports (sha256-12
  `4469aa8ec270`, matching research §8 item 7); no holes or UUIDs
  inside it. **Positional normalization is verified on the real pair**:
  masking page keys by `page_order` position and nested ids by nested
  manifest order yields byte-identical normalized markup, ext pairs
  and resource content hashes across both exports, 31/31 pages.

## 2. To Be

The engine's first runtime module: `engine/ingest.py` — stdlib-only,
loaded by path like every other script in this repo (no package
install). It unpacks a bundle strictly per the recorded contract,
normalizes UUIDs to stable positional placeholders, produces the
design digest, reports the token-source presence, compares a recorded
refresh manifest against a current digest (flag-only), and fails
loudly on everything R-A4 names. A minimal CLI (`digest`, `check`,
`record`) lets M1b's private repo run the two-real-export dogfood
check without engine changes.

**Placement decision — new top-level `engine/` folder.** The docs call
the runtime "the engine" throughout; R-F1 bans uml_tool/portal terms;
the predecessor's `e2e/` machinery stays untouched until its own
milestones port it (M2/M3/M4). Mixing ingest into `e2e/scripts/` would
blur that boundary for one file of convenience. Cost of a later rename:
one `git mv` — the folder holds only `ingest.py` at M1.

**Test-side additions (DC-9 scope note 2 — the DC-8 knob list stays
closed).** A fixture-mutation helper, `tests/mutate_bundle.py`, builds
broken bundles by decode→mutate→re-encode over `build_bundle()` output:
missing per-page `page_order`, injected extra section (outer and
per-page), non-gzip entry (flip `compressed` with plain base64),
disagreeing `data-dc-design-system-vars` blocks (**edits the block's
inner text** — an attribute change is invisible to the inner-text
comparison), absent ds-vars block, dangling ext provenance uuid, stray
unmasked uuid in markup, renamed title (duplicate), deleted shell
`<title>` (missing title), non-UUID manifest key (outer and nested),
a dropped page manifest entry (the removed-page path) and an
injected page under a fresh key **and** a fresh title (the
added-page path — a key-reusing duplicate is impossible and a
title-reusing one trips the duplicate-title failure first), a dotted
hole swapped for a single-segment one (`{{ nav }}` — legal under the
amended grammar, passes), and a one-byte markup flip **placed in a
stable non-title, non-ds-vars spot** (the heading text — a flip inside
the ds-vars block trips the disagreement failure; inside the shell
title it re-keys the page) for the digest sensitivity check. The
code-review round added the loud-failure-path mutations: non-UTF-8
payload, corrupted deflate stream, non-object nested manifest,
duplicated per-page section, missing and duplicated outer sections,
and a second ds-vars block.

**Fixture-shape correction folded in here (deliberate, same
fixture-touching PR):** the generator's page markup carries a Google
css2 stylesheet link, but the recorded real export makes **no css2
request** — its inline `@font-face` set references fonts.gstatic.com
woff2 files directly (master R-B3, research §8 item 7). The fixture's
font fetch is corrected to that shape (inline `@font-face` → gstatic
woff2); the M0 suite pins markup shape elements but not the css2 href,
so it stays green, and M2's renderer allow-list is specified against
the recorded shape — fixing it later would churn the fixture under a
pinned renderer. The generator's per-page section emission is also
reordered to the probed real file order (`manifest`, `ext_resources`,
`page_order`, `template`) so its "exactly the recorded layout" claim
is true; M0's suite pins section *sets*, never file order, so it
stays green.

## 3. Requirements

1. **Strict unpack — outer contract (R-A1, R-A4).** The outer gallery
   carries exactly the sections `manifest`, `ext_resources`, `page_order`,
   `template` (no missing, no extra, no duplicate; file order as
   recorded). Outer manifest entries are exactly `{mime, compressed,
   data}` with `mime == "text/html"`; `page_order` equals the manifest
   keys in order; manifest keys are UUIDs; outer `ext_resources` is
   `[]`; the `template` section is a JSON string. Each violation fails
   (see req 9) naming the section and cause.
2. **Strict unpack — per-page contract (R-A1, R-A4).** Each decoded
   page carries exactly the nested sections `template`, `manifest`,
   `page_order`, `ext_resources` — a **set** contract (the real
   per-page file order differs from the fixture's emission order), all
   four required: a missing `page_order` is R-A4's named breakage, a
   missing nested `template` likewise, and **no lenient fallback**,
   unlike the test unpacker. Per-page `page_order` must be `[]` (the
   recorded shape — a populated one is a structural change and fails
   naming the page). Nested manifest keys must be UUIDs. Markup is the
   JSON-decoded `template`. Nested manifest entries are exactly
   `{mime, compressed, data}` with mime in the recorded set
   `{text/javascript, font/woff2}`; nested `ext_resources` entries are
   exactly `{id, uuid}` with an `https://` id. The page title is the
   page shell's `<title>` content (the stable map key; on the recorded
   real pair it equals the markup's own `<title>` — probe,
   2026-11-25); absent or unparseable fails naming the page. Titles
   must be unique (the map keys).
3. **Encoding contract (R-A4 "encoding change").** Compression is
   pinned per recorded mime: `text/html` and `text/javascript` entries
   `compressed: true`; `font/woff2` entries `compressed: false`; and
   every payload must actually decode (base64 → gzip where pinned →
   utf-8), failures naming the page. *Why pinned per mime:* the DC-9
   scope note's non-gzip mutation (flip `compressed` with plain
   base64) decodes cleanly to identical bytes, so the digest alone
   cannot catch it — only the recorded compression contract does.
   *Why strict:* the alternative (trust the flag) makes a flipped
   entry invisible to every later check.
4. **Provenance resolution (R-A1 as amended).** Every nested
   `ext_resources` `uuid` must equal one of that page's nested
   manifest ids (the recorded contract: a URL→embedded-blob mapping;
   verified to hold on both real exports — probe, 2026-11-25: exactly
   2 entries per page, both cdn.jsdelivr.net, every uuid resolving).
   The generator's fixtures are wired to match: both jsdelivr URLs map
   to the embedded runtime entry (a one-line M1-side fixture change;
   M0's suite stays green — it pins only entry shape and between-build
   difference). *Why validate:* R-B1's renderer maps pinned URLs to
   embedded blobs through exactly this field; a dangling mapping must
   fail at ingest, not in the renderer.
5. **UUID normalization (R-A2).** Placeholders are assigned
   positionally on a canonical traversal: page keys in `page_order`
   order → `dc-page-1`…`dc-page-N`; a page's nested resource ids in
   nested-manifest order → `dc-res-<page>-<k>`. Substitution applies
   to the outer template text, every page's markup text, and the ext
   pairs. After substitution a residual scan over all masked texts
   must find no UUID-shaped token (lowercase 8-4-4-4-12 hex, the
   recorded bundle's shape) — any survivor is a loud failure
   naming where (an unmasked UUID would silently poison the digest;
   verified on the real pair: every markup UUID token is a traversal
   id, probe 2026-11-25).
   Placeholder text (`dc-…`, no braces) cannot collide with markup.
   *Verified premise:* nested-manifest insertion order is stable
   across exports of an unchanged canvas — the positional placeholder
   scheme was run over both real exports and produced byte-identical
   normalized markup, ext pairs and resource hashes for 31/31 pages
   (probe, 2026-11-25); M1b's dogfood check re-proves it as part of
   the recorded flow.
6. **Hole validation (R-A4).** Every `{{ … }}` in page markup must be
   an **identifier path** — one or more dot-separated identifiers
   (`{{ nav }}`, `{{ item.badge }}`; optional inner whitespace) —
   except inside `hint-placeholder-*` attribute values where the
   constants `{{ true }}`/`{{ false }}` are also legal (the bare
   constants are not identifier paths — outside `hint-placeholder-*`
   attributes they fail, preserving R-A4's scoping of the exception).
   Anything else
   (an expression like `{{ a + b }}`, empty braces, stray punctuation)
   fails naming the page and the hole. *Amendment to R-A4's letter,
   evidence-backed:* the master spec says "not a dotted lookup", but
   the recorded real export is full of single-segment lookups (215
   distinct contents across the 31 pages, every one an identifier
   path — probe, 2026-11-25); a dotted-only rule would fail every
   real page and contradict R-A2's own acceptance (the real exports
   must ingest). The intent — reject non-lookup *expressions* — is
   preserved: `{{ a + b }}` still fails. Flagged for owner review
   with the probe evidence.
7. **Token source (R-A5, DC-18 amendment).** Detect
   `<style data-dc-design-system-vars>` per page — presence is
   detected by parsing the tag's attributes (order-insensitive), never
   by a byte-prefix match: a detection miss would silently downgrade
   to "tokens were not compared", the worst failure direction for
   M5's token source. The blocks' inner
   text is canvas-global: any disagreement between pages (including
   present-on-some/absent-on-others) is a loud failure naming the
   disagreeing pages (owner default 2026-11-25, may be overridden in
   review). Absent on all pages is data, not a failure: the unpack
   reports "tokens were not compared" and no A5 outcome affects the
   exit code. (The block sits inside the markup, so the digest already
   covers its content; comparison uses inner text, not the tag's
   attributes — the real blocks are byte-identical across pages,
   research §8 item 7.)
8. **Design digest (R-A3).** Per page: sha256 of the normalized
   markup; per embedded resource, keyed by placeholder: mime + sha256
   of the decoded content bytes; plus the normalized ext pairs
   `(url, resource placeholder)`. The digest is canonical JSON
   (`sort_keys`) plus an overall sha256 over it. Two builds whose
   UUIDs regenerate produce byte-identical digest JSON. The outer
   gallery template is deliberately excluded (viewer chrome — page
   count/order changes already surface as added/removed pages).
9. **Refresh check (R-A3).** A recorded manifest is
   `{schema_version: 1, export_date, digest_sha256, pages: {title:
   {markup_sha256, resources, ext_resources}}}` — `digest_sha256` is
   the whole-digest hash for quick human/CLI comparison of two
   recordings; `compare` deliberately works per page so its report can
   name the changed pages. Comparing manifest vs current digest
   reports per page: unchanged / changed, plus added and removed
   titles; any difference is the "design refreshed — review the
   findings" flag. Flags never fail the run (exit 0; digest
   differences are findings-adjacent, not pipeline failures). `check`
   fails naming the version when a manifest carries a foreign
   `schema_version` (never compares a file it does not understand).
   Writing the manifest is a separate explicit `record` action, part
   of the J1 refresh commit after review — never automatic — and
   `record` refuses to overwrite an existing manifest without an
   explicit `--force` (printing the file's export date when it does),
   so a stray invocation cannot silently replace the reviewed
   artifact staleness visibility depends on (R-D2).
10. **CLI.** `python engine/ingest.py digest <bundle.html>` prints the
    canonical digest JSON; `check <bundle.html> --manifest m.json`
    prints the refresh report (exit 0 on flag or match); `record
    <bundle.html> --manifest m.json --date YYYY-MM-DD` writes the
    manifest. Any ingest failure exits non-zero printing file, page/
    section and cause. (The CLI exists so M1b's dogfood check and the
    J1 refresh flow need no engine code; the module API stays usable
    without it.)
11. **CI collection.** `tests/unit/test_ingest.py` joins `ci.yml`'s
    pytest list and the contract test's `CI_TEST_FILES` in lockstep
    (PR #3's precedent).

## 4. Acceptance criteria

- **AC-1 (req 1, 2, 5, 8)** Two fresh `build_bundle()` calls: raw
  bundles differ; `digest` output is byte-identical; each page's
  normalized markup is identical and contains its `dc-res-N-K`
  placeholders; the normalized outer template contains the
  `dc-page-N` placeholders; titles key the pages.
- **AC-2 (req 8)** Flipping one byte inside a page's markup (mutation
  helper) changes exactly that page's digest entry and no other page's.
- **AC-3 (req 9)** `check` of build B (UUIDs regenerated) against
  build A's manifest: no changes, exit 0. Against the one-byte
  mutation: exactly the changed page flagged, exit 0. With a page
  added/removed (helper): the added/removed title reported, exit 0.
- **AC-4 (req 1–4, 6)** Each named breakage fails ingest naming page/
  section and cause: expression hole (`{{ a + b }}`, the `bad_hole`
  knob's output); bare `{{ true }}`/`{{ false }}` outside
  `hint-placeholder-*` attributes; missing nested template; missing
  per-page `page_order`; extra outer section; extra per-page section;
  unexpected nested mime; flipped compression (encoding change);
  truncated gzip; dangling ext uuid; duplicate title; missing title;
  non-UUID manifest key (outer and nested); stray unmasked uuid in
  markup; populated per-page `page_order`; non-UTF-8 payload; corrupt
  deflate stream; non-object nested manifest; duplicate per-page
  section; missing outer section; duplicate outer section. And the
  legal shapes pass:
  identifier-path holes (single and dotted); `{{ true }}`/`{{ false }}`
  inside `hint-placeholder-*` attributes; the fixture font fetch in
  the recorded shape (inline `@font-face` → gstatic woff2, no css2
  request).
- **AC-5 (req 7)** A bundle without ds-vars blocks reports "tokens
  were not compared", exit code unaffected; pages with disagreeing
  ds-vars blocks fail ingest naming both pages; agreeing blocks pass;
  a second ds-vars block on one page fails naming the page.
- **AC-6 (req 10)** `digest` on two builds prints byte-identical JSON;
  `record` then `check` round-trips; failures exit non-zero with the
  named cause; the flag path exits 0.
- **AC-7 (req 11)** The new suite is collected by `ci.yml` and listed
  in `CI_TEST_FILES` (lockstep); the whole local suite is green; ruff
  0.17.0 — the reference pipeline's pinned version, run locally (this
  repo's CI carries no lint step; it returns with M6c) — is clean on
  the new files.

## 5. Testing plan

L1 unit only — `tests/unit/test_ingest.py`, stdlib + pytest, fixtures
from `tests/bundle_generator.py` + `tests/mutate_bundle.py`. One
behaviour per test; names read as a spec; watch each fail before
implementing it. No property space exists (the bundle shape has no
free parameters; UUID nondeterminism is the specified behaviour,
asserted directly — M0's precedent).

*Why no L2/L3 in M1 (master §5 collapses here):* the refresh flow has
no infrastructure beyond two files — its "end-to-end" is two function
calls over `tmp_path`, so it stays at L1; the only contract to keep in
sync (the CI suite list) is already pinned by the existing contract
suite in lockstep. The real 5.4 MB export stays out of this repo
(R-I1); exercising it is M1b's dogfood check.

Hand mutation checks (after green): drop the residual-UUID scan (the
stray-uuid test must fail); drop a per-mime compression pin (the
encoding test must fail); make ext resolution lenient (the dangling
test must fail); derive page placeholders from the key value instead
of the `page_order` position — value-derived numbering regenerates
with the UUIDs, so the two-build test must fail. (The wording first
drafted — sorted keys — was rejected during the checks: with the
two-fixture bundle it flips order only ~50% of the time per build,
a probabilistic check. And running these checks surfaced a real
property gap: page-key placeholders live only in the gallery
template, which the digest excludes, so the two-build test now pins
the normalized outer template's cross-build equality explicitly —
a page-numbering bug is invisible to the digest by design.)

Windows note: run the full local suite on Python 3.11 via uv (the
render contract suite hits the 32 KiB Windows env cap on 3.12;
standing rule — Windows failures trust CI).

## 6. Implementation plan (smallest sequential changes; test first)

1. Update the To-Be design doc (`docs/SYSTEM_DESIGN-design-compare.md`)
   with the M1 ingest design — placement, strict contract, positional
   normalization, digest composition, refresh semantics, and each
   non-obvious why → verify: the diff only adds the M1 paragraphs.
2. Review this REQUIREMENTS with `system-design-reviewer`; apply
   worthwhile findings.
3. `tests/unit/test_ingest.py`: happy-path unpack + AC-1 two-build
   digest equality (watch fail: `engine/` missing) → implement
   `engine/ingest.py` unpack/normalize/digest minimally → green.
4. R-A4 validation in small TDD groups (holes → outer structure →
   per-page structure → encoding → provenance) → green each group.
5. `tests/mutate_bundle.py` + the mutation-driven tests (AC-2, AC-4's
   mutation cases) → green.
6. Token source (AC-5) → green.
7. Refresh compare + manifest + CLI (AC-3, AC-6) → green.
8. CI lockstep (req 11) → contract suite + new suite green.
9. ruff 0.17.0 + full local suite on Python 3.11 → green.
10. Hand mutation checks (§5) → named tests fail, restore.
11. Review each batch with `code-reviewer` (final pass: every AC
    traced to a passing test); then one PR; Jira + PR comments;
    watch checks.
