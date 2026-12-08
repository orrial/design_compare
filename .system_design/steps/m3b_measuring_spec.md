---
id: m3b_measuring_spec
depends_on:
  - m2_offline_renderer
  - m3a_map_schema2
  - m3c_judge_plain_adaptation
  - m6a_config_schema
  - m6b_reusable_workflow
---

# The measuring spec: TypeScript measures while the app runs (DC-13, M3b)

## Goal

One atomic, testable stage of the convergence tool: for every marked
screen in the schema-2 map, open the design offline (M2's renderer) and
the real app page at the same viewport while the app is up, measure
boxes, computed background/border colours, container child counts,
large blocks, one-sided texts, where clicks lead and page heights, and
write one `<browser>.measure.json` per configured browser in the shape
the judge (M3c) already reads. TypeScript measures; nothing judges in
the browser; differences stay advisory findings. A measuring failure —
stale selector, unrenderable design, missing font, blocked outside
request, wrong redirect, non-zero child, a browser with no file — fails
the run. Requirements and acceptance criteria:
`.requirements/20261129T215540Z_m3b_measuring_spec/REQUIREMENTS.md`.
Design and the why: `docs/SYSTEM_DESIGN-design-compare.md`, "M3b".

## Atomic stages

1. Map schema 2 gains screen-level `viewport` and `nav_scope` with
   contract cases; the judge contract re-pins `SCREEN_KEYS` exactly.
   Verify: map + judge contract suites.
2. Config gains the required `app_origin` and the optional `viewport`;
   skeleton and sample follow; the sample login state re-keys to its
   persona. Verify: config suite + skeleton shape contract.
3. The generator's render probe mounts under `#dc-root` and draws the
   sample banner; the committed sample becomes the probe build; the
   sample map's `card` design selector is fixed. Verify: generator +
   ingest + map suites; the digest pin is unchanged.
4. `engine/measure.ts` ports the collector project-agnostically;
   `engine/measure.spec.ts` runs the plan-driven measuring (one test,
   per-screen aggregation, all-or-nothing file); a collector self-test
   spec proves the carried behaviours. Verify: `npm test` in `engine/`.
5. `engine/measure.py` builds the plan (unique titles, render
   manifests, storage states, viewport), removes old measurements,
   spawns the Node child and verifies one file per browser.
   Verify: `tests/unit/test_engine_measure.py`.
6. `engine/run.py` calls the stage while the app is up and replaces the
   5-second startup window with a TCP readiness check on `app_origin`
   (same failure for a quitting app). Verify: `tests/unit/test_engine_run.py`.
7. The reusable workflow sets up Node and Playwright's Chromium before
   the engine step; the workflow, CI and project-agnostic contracts
   move with it. Verify: contract suites; the dry run on the PR.
8. The sample runs end to end: digest line + a judge line that compared
   the marked screen, pinned. Verify: the toolchain-gated engine-command
   test, twice (determinism).

## Traceability

Master REQUIREMENTS R-C2 (the measuring carry) plus the R-F config and
R-G workflow surfaces; DC-12 comment 12684, DC-14 comment 12715, DC-21
comments 12722 + 12731, DC-11 comment 12738. Owner decisions approved
2026-11-29: REQUIREMENTS §2.7.

## Scope boundaries

No judging, no report, no comment rendering (M3c/M4/DC-16/DC-32); no
phone projects (v1 is Chromium); no PNG captures, external-font audit,
mask selectors, part-file merge or project-specific selectors (dropped,
REQUIREMENTS §2.6); no browser suite in the Python unit job (DC-22);
the canvas-in-address question stays open until a real project shares
a title.

## Implementation notes (2026-11-30)

Implemented in one PR over stages 1–8 of the REQUIREMENTS plan, each
test-first. Facts a maintainer needs:

- The contract's `check_map` lives in the contract test module (M3a's
  pattern); `_check_viewport` sits beside it, and the judge's
  `SCREEN_KEYS` pin became exact equality.
- The measuring child runs `node node_modules/@playwright/test/cli.js
  test measure.spec.ts --project=<browser>` with `cwd` = the engine
  folder; the plan travels by `DC_MEASURE_PLAN`. The plan-driven loop
  is `runPlan` (exported), so `driver.spec.ts` can prove the
  aggregation, the redirect trio, non-GET withholding and the
  stepped-screen restore on local pages; `measure.spec.ts` is the thin
  env-var entry point that skips without a plan.
- `run.py` resolves the project root, measure dir and out dir to
  absolute paths — the workflow's own `python run.py` with the default
  project dir hands a relative root, and the child's working directory
  is the engine folder (found on Windows, not by reading code).
- Toolchain-gated tests (`test_run_script_runs_a_valid_project_to_success`,
  the workflow contract's pinned-sample test) probe for Node and
  `engine/node_modules`, skip without, and were run once locally with
  Node on PATH — the pinned sample output is
  `judge: 1 projects, 1 screens compared, 8 findings, 0 errors;
  regions cover 10.1% to 10.1% of each screen`, byte-identical across
  two runs. The dry-run job proves them on every PR.
- The predecessor's unpainted-block check read the grandchild of a
  listed region against its own documented direct-child rule; the port
  keeps the documented rule, flagged in the PR for the owner.
- Two local-only caveats: the engine's Playwright sink tests
  (`render.spec.ts`) flaked once each under the heavier suite and pass
  standalone (DC-22's known intermittent-favicon family); Windows
  `python` output read by a strict-UTF-8 harness needs
  `errors="replace"` (cp1252 `›` rides in engine stderr tails), which
  both gated tests now do.
