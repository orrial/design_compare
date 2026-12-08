import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import {
  assertFontsLoaded,
  assertNoBlocked,
  captureDesign,
  openDesign,
  runDesignSteps,
  settleLayout,
  waitForDesign,
  type DesignStep,
} from "../helpers/design_render";
import {
  NavigationUnavailable,
  collectBlocks,
  collectDesignNavigation,
  collectPageNavigation,
  collectTexts,
  measureRegions,
  type MeasuredRegion,
  type RegionSpec,
} from "../helpers/design_measure";
import { SEEDED_URL, authFile, requireLoginFile, type Persona } from "../helpers/login";
import { stableScreenshot } from "../helpers/screenshot";

// KAN-227 (A15): the measuring half of the design comparison. For each screen the owner marked in
// design_compare/screens.json, render the design page offline and the real page, measure the named regions
// of both, and write what was measured. This spec never judges: differences are not failures here, they are
// read later by e2e/scripts/design_compare.py. It fails only when the pipeline itself is broken (the design
// does not render, a font is missing, an outside request, a stale design selector).

type Screen = {
  id: string;
  marked: boolean;
  // KAN-279: `navigation: false` switches the where-clicks-lead check off for the screen.
  navigation?: false;
  design: {
    page: string;
    ready: string;
    prepare: string[];
    steps?: DesignStep[];
    viewport?: { width: number; height: number };
    // KAN-279: the design's product area, so its prototype controls are not clicked.
    nav_scope?: string;
  };
  app: { route: string; origin: "public" | "seeded"; persona: Persona | null };
  fonts_required: string[];
  regions: RegionSpec[];
};

const E2E_DIR = path.join(__dirname, "..");
const MEASURE_DIR = path.join(E2E_DIR, "design-compare", "measure");
const MARKED: Screen[] = JSON.parse(readFileSync(path.join(E2E_DIR, "design_compare", "screens.json"), "utf-8")).screens.filter(
  (screen: Screen) => screen.marked,
);
const PHONE_REASON = "design has no phone layout";
const isPhone = (name: string) => name === "iphone" || name === "pixel";

const partFile = (project: string, id: string) => path.join(MEASURE_DIR, `${project}.${id}.part.json`);
const imageFile = (project: string, id: string, side: string) => path.join(MEASURE_DIR, `${project}.${id}.${side}.png`);
// KAN-279: where the clicks lead is its own test with its own file, so a slow click-through never costs the
// measurement its time or its result; the merge attaches it to the screen's measurement.
const navFile = (project: string, id: string) => path.join(MEASURE_DIR, `${project}.${id}.nav.json`);
const NAV_PROJECT = "chromium-desktop";

/** Combine this project's per-screen parts into the one file the judge reads. */
function mergeParts(project: string) {
  // No test ran (for example the login file was missing): there is nothing to merge, and the real error must show.
  if (!existsSync(MEASURE_DIR)) return;
  const ids = new Set(MARKED.map((screen) => screen.id));
  const screens = readdirSync(MEASURE_DIR)
    .filter((name) => name.startsWith(`${project}.`) && name.endsWith(".part.json"))
    .map((name) => JSON.parse(readFileSync(path.join(MEASURE_DIR, name), "utf-8")))
    .filter((part) => ids.has(part.id))
    .sort((a, b) => (a.id < b.id ? -1 : 1));
  // A measured screen whose click-through finished carries it; otherwise the judge sees no navigation data.
  for (const part of screens) {
    if (part.status === "measured" && existsSync(navFile(project, part.id))) {
      try {
        part.navigation = JSON.parse(readFileSync(navFile(project, part.id), "utf-8"));
      } catch {
        // A file cut short by a timeout is no data for this screen; it must not cost the project its measurement.
      }
    }
  }
  writeFileSync(path.join(MEASURE_DIR, `${project}.measure.json`), JSON.stringify({ schema: 1, project, screens }, null, 2) + "\n");
}

// The poll swaps the language, freshness and status parts every 4 seconds: answer it with an empty body.
async function freezeAnalysis(page: Page) {
  await page.route(/\/console\/repos\/analysis$/, (route) => route.fulfill({ status: 200, body: "" }));
}

// Screens that need the same customer share one describe, because the login file is chosen per describe.
const GROUPS = new Map<string, Screen[]>();
for (const screen of MARKED) {
  const key = `${screen.app.origin}:${screen.app.persona ?? "signed-out"}`;
  GROUPS.set(key, [...(GROUPS.get(key) ?? []), screen]);
}

for (const [key, screens] of GROUPS) {
  const { origin, persona } = screens[0].app;
  test.describe(`Design comparison, ${key}`, () => {
    test.describe.configure({ timeout: 90_000 }); // KAN-282: was 60s; Firefox on a slow box measures 55-58s per screen
    // with the block collection added, so the margin had to grow (the report config has run on 90s since KAN-281).
    if (origin === "seeded" && persona !== null) {
      test.use({ baseURL: SEEDED_URL, storageState: authFile(persona) });
      test.beforeAll(() => requireLoginFile(persona));
    }
    test.afterAll(({}, testInfo) => mergeParts(testInfo.project.name));

    for (const screen of screens) {
      test(`${screen.id}: measure the design and the page`, async ({ page, context }, testInfo) => {
        const project = testInfo.project.name;
        mkdirSync(MEASURE_DIR, { recursive: true });
        // A part left by an earlier run must never stand in for this run's result.
        rmSync(partFile(project, screen.id), { force: true });

        if (isPhone(project)) {
          writeFileSync(partFile(project, screen.id), JSON.stringify({ id: screen.id, status: "skipped", reason: PHONE_REASON }));
          return;
        }

        // The real page, through the suite's one capture recipe.
        await freezeAnalysis(page);
        const response = await page.goto(screen.app.route);
        // An error page or a redirect must never be measured as the screen the map names.
        expect(response?.status(), `${screen.app.route} answered`).toBeLessThan(400);
        // The query counts: without ?trip=login the console shows another sign-in screen (KAN-280).
        const wanted = new URL(screen.app.route, "http://portal.invalid");
        expect(new URL(page.url()).pathname, `${screen.app.route} ended on`).toBe(wanted.pathname);
        expect(new URL(page.url()).search, `${screen.app.route} ended with`).toBe(wanted.search);
        await expect(page.getByRole("main")).toBeVisible();
        await stableScreenshot(page, { path: imageFile(project, screen.id, "app") });
        const app = await measureRegions(page, screen.regions, "app");
        // KAN-282: the large visible blocks, collected on the settled layout the regions were measured on.
        const appBlocks = await collectBlocks(page, screen.regions, "app");
        // KAN-284: the headings, buttons and labels, for the one-sided text the judge lists.
        const appTexts = await collectTexts(page, screen.regions, "app");

        // The design page, offline, with its own chrome hidden and its fonts proven loaded.
        const { page: designTab, blocked } = await openDesign(context, screen.design.page, { viewport: screen.design.viewport });
        // KAN-280: a screen other than the one the design opens on is reached by the map's steps, before ready is awaited.
        if (screen.design.steps?.length) await runDesignSteps(designTab, screen.design.steps, screen.design.ready, { blocked });
        await waitForDesign(designTab, screen.design.ready, { hide: screen.design.prepare, blocked });
        await assertFontsLoaded(designTab, screen.fonts_required);
        // A font arriving can move text, so the layout is held still again before it is measured.
        await settleLayout(designTab);
        await captureDesign(designTab, imageFile(project, screen.id, "design"));
        const design: Record<string, MeasuredRegion> = await measureRegions(designTab, screen.regions, "design");
        const designBlocks = await collectBlocks(designTab, screen.regions, "design");
        const designTexts = await collectTexts(designTab, screen.regions, "design", screen.design.nav_scope);
        assertNoBlocked(blocked);
        await designTab.close();

        writeFileSync(
          partFile(project, screen.id),
          JSON.stringify({
            id: screen.id,
            status: "measured",
            design: { regions: design, ...designBlocks, texts: designTexts },
            app: { regions: app, ...appBlocks, texts: appTexts },
            images: { design: path.basename(imageFile(project, screen.id, "design")), app: path.basename(imageFile(project, screen.id, "app")) },
          }),
        );
      });

      // KAN-279: where the clicks lead. The real page is only READ (never clicked); the design is clicked offline.
      test(`${screen.id}: where the clicks lead`, async ({ page, context }, testInfo) => {
        // Triples the group's 90 s: each moving click is followed by a restore, which takes seconds on a slow engine.
        test.slow();
        const project = testInfo.project.name;
        mkdirSync(MEASURE_DIR, { recursive: true });
        // A file left by an earlier run must never stand in for this run's result.
        rmSync(navFile(project, screen.id), { force: true });
        // Where a click leads comes from the design's script and the page's links, not from the engine, and each extra
        // engine costs minutes of the job's 30: Chromium answers for all. A screen switched off in the map is not clicked.
        if (project !== NAV_PROJECT || screen.navigation === false) return;

        // Anything but a GET from the real page would mean the check changed something: it then judges nothing.
        const nonGet: string[] = [];
        page.on("request", (request) => {
          if (request.method() !== "GET") nonGet.push(`${request.method()} ${request.url()}`);
        });
        await freezeAnalysis(page);
        const response = await page.goto(screen.app.route);
        expect(response?.status(), `${screen.app.route} answered`).toBeLessThan(400);
        const wanted = new URL(screen.app.route, "http://portal.invalid");
        expect(new URL(page.url()).pathname, `${screen.app.route} ended on`).toBe(wanted.pathname);
        expect(new URL(page.url()).search, `${screen.app.route} ended with`).toBe(wanted.search);
        await expect(page.getByRole("main")).toBeVisible();
        const appNavigation = await collectPageNavigation(page);

        const { page: designTab, blocked } = await openDesign(context, screen.design.page, { viewport: screen.design.viewport });
        // One path for the first arrival and every restore: the design keeps state in storage (the sign-in prototype
        // does), so a restore clears it first; the steps and the ready wait then run as for the measurement.
        const reach = async () => {
          if (screen.design.steps?.length) await runDesignSteps(designTab, screen.design.steps, screen.design.ready, { blocked });
          await waitForDesign(designTab, screen.design.ready, { hide: screen.design.prepare, blocked });
        };
        try {
          await reach();
          const designNavigation = await collectDesignNavigation(designTab, {
            scope: screen.design.nav_scope,
            restore: async () => {
              await designTab.evaluate(() => window.localStorage.clear());
              await designTab.reload();
              await reach();
            },
          });
          assertNoBlocked(blocked);
          if (nonGet.length > 0) {
            testInfo.annotations.push({ type: "navigation-withheld", description: `the real page sent ${nonGet.join(", ")}` });
            return;
          }
          writeFileSync(navFile(project, screen.id), JSON.stringify({ design: designNavigation, app: appNavigation }));
        } catch (error) {
          // A design that cannot be clicked through reliably is "no data" for this screen, never a red job (advisory).
          if (!(error instanceof NavigationUnavailable)) throw error;
          testInfo.annotations.push({ type: "navigation-unavailable", description: error.message });
        } finally {
          await designTab.close();
        }
      });
    }
  });
}
