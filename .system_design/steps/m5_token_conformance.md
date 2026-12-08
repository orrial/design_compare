---
id: m5_token_conformance
depends_on:
  - m3b_measuring_spec
  - m4b_report_comment
  - m4c_fidelity_contract
---

# M5: token conformance — colours and typography (DC-19)

Goal: every run reports which colours and fonts on the live pages are
not in the design system's tokens, in a "Token conformance" section of
the report and the comment; advisory only (R-E1).

Atomic stages (each verifiable on its own):

1. Design doc M5 section and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. `engine/tokens.spec.ts` first, then `engine/tokens.ts` (resolve the
   token block, collect page styles). Verify: watched red, then green
   in Chromium.
3. Measuring plan `tokens_css`; the driver writes
   `<browser>.tokens.json`. Verify: unit and driver tests.
4. `tests/unit/test_engine_tokens.py` first, then `engine/tokens.py`.
5. Judge writes `tokens`; `docs/fidelity-schema.md`. Verify: judge and
   contract suites.
6. `engine/plain.py` sentences, report section, comment section. Verify:
   plain and report suites.
7. Sample run and CI registration. Verify: contract suites and the full
   local run.

## Implementation notes (2026-12-03)

Built as designed. Code: `engine/tokens.ts` (reader), `engine/tokens.py`
(rules and bounds), wording in `engine/plain.py`, section in
`engine/report.py`; `fidelity.json` gained `tokens` without a version
bump.

What the reviews changed:

- A form's field names shadow element properties (`<input name="id">`),
  so the walk reads through the prototypes.
- Content scrolled off the page inside a scrolled area still counts.
- Each screen's run budget grew from 90 s to 105 s for the 15 s read.
- An empty font family would have ended the comment's code span and let
  an element id ping an account; empty values read `(empty)`.

Verification: L1/L2 in CI. The browser suites (`tokens.spec.ts`,
`driver.spec.ts`) and the token assertions of the sample run ran locally;
CI's Python job has no browser until DC-22. The project runs no
TypeScript type check.

Not built, on purpose or for later: no way to record an accepted token
difference (journey J4 step 3); a blank page whose token resolve hung
would stay open until the browser closes.
