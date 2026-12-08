import { readFileSync } from "node:fs";
import { chromium, test } from "@playwright/test";
import { runPlan } from "./measure";
import type { Plan } from "./measure";

/**
 * The plan-driven measuring run (DC-13, M3b): one test, one file,
 * all-or-nothing. The engine's Python stage writes the plan and passes
 * its path through DC_MEASURE_PLAN; this test runs the whole plan —
 * every marked screen measured, one `<browser>.measure.json` file
 * written, or the child exits non-zero naming every failed screen.
 * The loop itself is {@link runPlan} in ``engine/measure.ts``, which
 * ``driver.spec.ts`` proves on local pages; this spec is the
 * engine-command's entry point.
 */

/** How long one screen may take (the predecessor's measured budget on a slow box). */
const SCREEN_BUDGET_MS = 105_000;
/** How long the browser and the first page may take to come up. */
const STARTUP_BUDGET_MS = 60_000;

const planPath = process.env.DC_MEASURE_PLAN;

test.skip(!planPath, "no measuring plan: DC_MEASURE_PLAN is not set (only the engine's measuring stage runs this spec)");

test("measure the marked screens", async () => {
  const plan = JSON.parse(readFileSync(planPath!, "utf-8")) as Plan;
  // The plan's screen count decides the budget: one long screen must not
  // starve the screens after it.
  test.setTimeout(SCREEN_BUDGET_MS * Math.max(1, plan.screens.length) + STARTUP_BUDGET_MS);
  const browser = await chromium.launch();
  try {
    await runPlan(browser, plan);
  } finally {
    await browser.close();
  }
});
