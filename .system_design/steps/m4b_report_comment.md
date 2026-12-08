---
id: m4b_report_comment
depends_on:
  - m3b_measuring_spec
  - m3c_judge_plain_adaptation
  - m4a_status_staleness
  - m6b_reusable_workflow
  - m7b_receiver_service
---

# M4b: report v2 + comment.md with the machine marker (DC-16)

Goal: the engine renders what people read — `design-report.html`
(R-D3, predecessor's shape, pictures included) and `comment.md`
(R-D4, same plain layer, capped under GitHub's body limit, opening
with the machine marker the receiver updates in place). The measuring
stage captures both sides of every measured screen; the M4a records
are worded (convergence statuses, staleness lines verbatim, changed
pages attached to screens); J1 names the refresh-manifest convention.

Atomic stages (each verifiable on its own):

1. Design doc M4b section and the task REQUIREMENTS. Verify:
   `system-design-reviewer` has no open finding.
2. Marker + body-limit constants in the new engine module, pinned to
   the receiver's by contract tests. Verify: contract tests watched
   red, then green; receiver suite green.
3. Capture in the measuring stage (recipe, `images` in the record,
   PNG cleanup). Verify: planted-engine TS tests watched red; engine
   TS + Python measure suites green.
4. `engine/report.py` parse/model + HTML render, predecessor suite
   ported and adapted. Verify: ported tests watched red on the
   missing module; suite green; ci.yml + `CI_TEST_FILES` registered
   in the same change.
5. The judge records each staleness line verbatim (additive `line`
   field of `fidelity.json`, no version bump). Verify: judge tests watched red; dry-run
   pin unchanged.
6. comment.md builder (screen set, per-section block, fold, floor,
   footer, link sentence, Markdown escapes). Verify: tests watched
   red per rule.
7. run.py wiring (pair cleared at run start, stage after the judge,
   env variants, silent success). Verify: run tests green; sample
   exact-output pin unchanged. (Correction recorded: the run command's
   failure exit is 1 — the code's own convention — not the 2 first
   written in the REQUIREMENTS; fixed there.)
8. Workflow env (`DC_VERDICT_*` on the engine step, pinned
   literally). Verify: contract test additions watched red on the old
   file; suite green; pinned mutations still fail.
9. J1 runbook wording. Verify: grep finds the convention path.
10. `engine/report.spec.ts` browser check (adapted copy; `e2e/`
    byte-untouched), fed by the sample run's report. Verify: runs
    where the toolchain exists; skips stated otherwise.
11. Full suite on Python 3.12; hand mutation checks; regenerated step
    index. Verify: green (standing rule "Windows failures trust CI");
    `python scripts/regenerate_step_index.py` exits 0.

Owner decisions (2026-11-30): marker values reach the engine via
`DC_VERDICT_*` env on the workflow's engine step, local runs omit the
marker; the comment links the Actions run URL (the artifact id is
unknowable at render time) and names the report file; artifact name
stays `design-compare-report`, flat zip layout recorded as a DC-32
hand-off. Out of scope: token subsection (DC-19), uploads (DC-32),
`fidelity.json` (DC-17), predecessor files.

Traceability: Jira DC-16 (blocked by DC-13 and DC-14, both Done;
blocks DC-32); REQUIREMENTS
`.requirements/20261130T211834Z_m4b_report_comment/REQUIREMENTS.md`
(F1–F8); parent spec §3 D (R-D3, R-D4), §4 ACs; Jira comments
12716, 12723, 12767, 12776, 12784; design doc section "M4b".

## Implementation notes (2026-12-03)

- DC-17 merged while this step was in progress: the report reads the single
  `fidelity.json` and refuses an unknown `schema_version`. The staleness `line`
  field is documented in `docs/fidelity-schema.md` (an addition, no bump).
- A map screen's `state` is a list of steps, not a word. Capture names hash its
  JSON; both outputs word it (`Billing (select "Empty")`).
- A backslash does not stop a GitHub mention: composed lines put a zero-width
  space after `@`, and quoted staleness lines sit in code spans.
- The 50-screen cap takes differing screens first; the comment folds over all.
- The comment states the largest blocks, texts and clicks figure of any browser.
- The predecessor's report suite was not ported test by test; the suite here is
  written against the requirements. Stages 4 and 6 had code before tests; later
  fixes were watched failing first, and hand mutations were checked.
- TypeScript is not type-checked: the repo carries no `tsc`.
