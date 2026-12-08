# REQUIREMENTS — sync master R-A4 with the merged identifier-path hole grammar (DC-29)

Task folder: `20261127T135259Z_ra4_grammar_sync`. Inputs: Jira DC-29,
the merged ingest contract (DC-9 / PR #5, merge commit 650651d — task
spec `.requirements/20261125T192327Z_m1_ingest/REQUIREMENTS.md` req 6 +
AC-4), and the enforced grammar in `engine/ingest.py` (`HOLE`,
`IDENT_PATH`, `HINT_ATTR`, `BARE_CONSTANT`, `_check_holes`).

## 1. As Is

Master REQUIREMENTS §3.A R-A4
(`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`,
lines 84–86) still reads:

> a `{{ }}` hole in page markup that is not a **dotted lookup**
> (constants `true`/`false` in `hint-placeholder-*` attributes allowed)

The merged engine enforces the amended **identifier-path** grammar
(DC-9 req 6, flagged for owner review with probe evidence and merged
via PR #5): outside `hint-placeholder-*` attribute values, a hole must
be an identifier path — one or more dot-separated identifiers,
including single-segment `{{ nav }}`, `{{ k }}`; inside them, only the
bare constants `{{ true }}`/`{{ false }}` are legal (a non-constant
hole in a hint attribute fails). Anything else (an expression like
`{{ a + b }}`, empty braces, stray punctuation) fails loudly naming
page and hole.

The §4 acceptance bullet (lines 322–324) matches the old letter too:
it exercises the failure shape and the hint-constant pass but never
states the legal passing shapes, so a spec-only reader would rebuild
the dotted-only rule.

The amendment is evidence-backed, not a relaxation: a read-only probe
of both real exports (2026-11-25) found 215 distinct hole contents
across the 31 pages, every one an identifier path. A dotted-only rule
would fail every real page and contradict R-A2's own acceptance (the
real exports must ingest cleanly).

## 2. To Be

Master §3.A R-A4's hole clause and the matching §4 acceptance bullet
read "identifier path" per the merged grammar, with the amendment
note (probe evidence + PR #5 reference + owner acceptance via DC-29)
recorded inline in §3.A so a future reader cannot mistake the change
for an accident. No code
changes — `engine/ingest.py` already implements this grammar; its
merged test suite is the acceptance proof.

## 3. Requirements

1. §3.A R-A4's hole clause states the identifier-path grammar with its
   carve-out, exactly as enforced: outside `hint-placeholder-*`
   attributes a hole must be an identifier path (one or more
   dot-separated identifiers); inside them only the bare constants
   `true`/`false` are legal — a non-constant hole in a hint attribute
   fails, and a bare constant outside one fails. Anything else fails
   the run naming the file and the hole.
2. The matching §4 R-A4 acceptance bullet exercises the same shapes:
   an expression hole (`{{ a + b }}`) fails naming the file and hole;
   identifier paths (single-segment and dotted) pass; bare
   `{{ true }}`/`{{ false }}` outside `hint-placeholder-*` fail;
   `hint-placeholder-val="{{ true }}"` passes; a page missing its
   nested template fails naming the page.
3. The amendment note (probe 2026-11-25: 215 distinct contents across
   the 31 pages, every one an identifier path; dotted-only would fail
   every real page and contradict R-A2; enforced by PR #5;
   owner-accepted via DC-29) is recorded inline in §3.A. The note names
   the fate of the superseded letters: the research doc's §5
   Interpolation row is annotated in place (the doc's own supersession
   convention), while the M0 generator spec's "dotted" fixture wording
   stays untouched (the generator emits only dotted lookups, a valid
   subset of the amended grammar).
4. No code changes and no test changes: the engine's existing suite
   (merged in PR #5) is the acceptance proof, and CI stays green.

## 4. Acceptance criteria

- **AC-1** The master spec carries no contract-bearing "dotted lookup"
  requirement for holes; §3.A R-A4's wording matches the enforced
  grammar (`engine/ingest.py` `IDENT_PATH` + `_check_holes`).
- **AC-2** The §4 R-A4 bullet exercises the shapes of M1 AC-4 relevant
  to holes (expression fails; single and dotted paths pass; bare
  constants outside `hint-placeholder-*` fail; hint constants pass)
  and keeps the missing-nested-template clause.
- **AC-3** The amendment note with probe evidence, the PR #5
  reference, and the owner acceptance (via DC-29) is present in §3.A.
- **AC-4** The diff touches only the master REQUIREMENTS.md, the
  research doc's §5 Interpolation row annotation, and this task folder;
  the existing test suite passes unchanged, and full CI is green on
  the PR.

## 5. Testing plan

Docs-only change; the existing merged suite is the proof (DC-29 req 4).

- Red (spec contradiction exists): before the edit, grep the master
  spec for "dotted lookup" and confirm the contract-bearing wording at
  §3.A R-A4 is present.
- Green (sync complete): after the edit, the master spec contains no
  contract-bearing "dotted lookup" requirement for holes (the amendment
  note may quote the old letter), and the new wording is checked
  line-by-line against `engine/ingest.py` lines 51–57 and 286–310
  (`IDENT_PATH`, `HINT_ATTR`, `BARE_CONSTANT`, `_check_holes`),
  including the hint-attribute carve-out.
- Engine acceptance proof: run the existing ingest unit suite
  (`tests/unit/test_ingest.py`, 48 tests) unchanged and confirm it
  passes — the ticket names the engine's tests as the acceptance
  proof. Local run under Python 3.11 via uv (Windows env-cap caveat,
  see Serena memory `repo_ci_baseline`).
- Full CI green on the PR (docs-only; the CI contract test pinning the
  suite list is untouched).

## 6. Implementation plan (smallest sequential changes)

1. Edit master §3.A R-A4's hole clause (lines 84–86) to the
   identifier-path grammar with the hint-attribute carve-out and append
   the amendment note inline. Verify: re-read the clause; grep the file
   for the contract-bearing phrase `not a dotted lookup` (expect gone;
   the note may quote the old letter).
2. Edit the §4 R-A4 bullet (lines 322–324) to exercise the same
   shapes, and annotate the research doc's §5 Interpolation row in
   place (the doc's supersession convention). Verify: diff review
   against AC-2; the row carries the annotation.
3. Run `tests/unit/test_ingest.py` under Python 3.11 (unchanged suite,
   expect 48 passed). Verify: green run.
4. Commit, push, open PR referencing DC-29; watch CI and review
   feedback. Verify: PR checks green; no merge by this agent.
