import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import type { BrowserContext, Page } from "@playwright/test";
import { FROZEN_CLOCK } from "./screenshot";

/**
 * Offline renderer for the Claude Design page exports (KAN-227, A15).
 *
 * The exported pages (`design/console/*.dc.html`) cannot run in a sandboxed CI
 * browser as they are: their runtime (`support.js`) fetches React, ReactDOM and
 * Babel from `unpkg.com` (each checked against an integrity hash) and the pages
 * ask Google Fonts for their fonts. This file loads a page from a fake HTTPS
 * origin that Playwright answers from disk, answers exactly those outside
 * requests from local files, and aborts everything else. An aborted request is
 * recorded, and {@link assertNoBlocked} fails the run naming it, so a design
 * refresh that adds a new outside URL cannot pass quietly. See SYSTEM_DESIGN,
 * "Design comparison for exported pages (KAN-227, A15)", for why each choice.
 */

/** The fake origin the design page is served from (never contacted). */
export const DESIGN_ORIGIN = "https://design.test";

const E2E_DIR = path.join(__dirname, "..");
const REPO_DIR = path.join(E2E_DIR, "..");

/** Where the exported design pages live. */
export const DESIGN_DIR = path.join(REPO_DIR, "design", "console");

/** The portal's own static files: its stylesheet and self-hosted fonts. */
export const PORTAL_STATIC_DIR = path.join(REPO_DIR, "services", "portal", "src", "portal", "static");

/**
 * The one Google Fonts stylesheet both design pages ask for. Matched in full, not by prefix, so a design
 * refresh that asks for another family is refused and named instead of being answered with the portal's
 * fonts (kept equal to the design files; the version-pin suite lives in the full uml_tool checkout).
 */
export const FONT_STYLESHEET_URL =
  "https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap";

/**
 * The three runtime files `support.js` asks `unpkg.com` for, and where the same
 * bytes sit in `e2e/node_modules`. The URLs must equal the ones in `support.js`
 * (kept in sync with the design files; the version-pin suite lives in the full
 * uml_tool checkout); the browser's own integrity check proves the installed
 * files are the right ones.
 */
export const RUNTIME_FILES: Readonly<Record<string, string>> = {
  "https://unpkg.com/react@18.3.1/umd/react.production.min.js": "react/umd/react.production.min.js",
  "https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js": "react-dom/umd/react-dom.production.min.js",
  "https://unpkg.com/@babel/standalone@7.29.0/babel.min.js": "@babel/standalone/babel.min.js",
};

const CONTENT_TYPES: Readonly<Record<string, string>> = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".woff2": "font/woff2",
};

// Every fulfilled response carries this: the integrity-checked scripts and the font files are fetched
// cross-origin from the page's point of view.
const CORS = { "access-control-allow-origin": "*" };

// A plain file name: no separators, no dots at the start, so a request can never leave its folder.
const PLAIN_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

/** Options for {@link openDesign}. */
export interface OpenDesignOptions {
  /** The design window's size; the project's own viewport when omitted. */
  viewport?: { width: number; height: number };
  /** Where the font files are served from; the portal's own folder by default. Tests point it elsewhere. */
  fontDir?: string;
}

/**
 * Build the `@font-face` rules the design page's Google Fonts request is
 * answered with.
 *
 * The rules are the portal's own (`orrial.css`), with the font URLs moved to the
 * fake origin, so the design renders in exactly the fonts the console ships.
 *
 * Returns:
 *   The CSS text.
 *
 * Throws:
 *   Error: When `orrial.css` holds no `@font-face` rule (the source moved).
 */
export function fontStylesheet(): string {
  const css = readFileSync(path.join(PORTAL_STATIC_DIR, "orrial.css"), "utf-8");
  const rules = css.match(/@font-face\s*\{[^}]*\}/g);
  if (!rules || rules.length === 0) {
    throw new Error("orrial.css holds no @font-face rule; the design renderer cannot supply the portal's fonts.");
  }
  return rules.map((rule) => rule.replace(/url\((['"]?)\/static\/fonts\//g, `url($1${DESIGN_ORIGIN}/static/fonts/`)).join("\n");
}

/**
 * Answer one request of the design page.
 *
 * Args:
 *   url: The requested URL.
 *   fontDir: Where font files are served from.
 *
 * Returns:
 *   A response description, or `null` when the request must be refused.
 */
export function answer(url: string, fontDir: string): { body: Buffer | string; contentType: string; status?: number } | null {
  const runtime = RUNTIME_FILES[url];
  if (runtime !== undefined) {
    return { body: readFileSync(path.join(E2E_DIR, "node_modules", runtime)), contentType: CONTENT_TYPES[".js"] };
  }
  if (url === FONT_STYLESHEET_URL) {
    return { body: fontStylesheet(), contentType: "text/css; charset=utf-8" };
  }
  const parsed = new URL(url);
  if (parsed.origin !== DESIGN_ORIGIN) return null;
  const fontPrefix = "/static/fonts/";
  const inFonts = parsed.pathname.startsWith(fontPrefix);
  const name = inFonts ? parsed.pathname.slice(fontPrefix.length) : parsed.pathname.slice(1);
  if (!PLAIN_NAME.test(name)) return { body: "not found", contentType: "text/plain", status: 404 };
  const file = path.join(inFonts ? fontDir : DESIGN_DIR, name);
  if (!existsSync(file)) return { body: "not found", contentType: "text/plain", status: 404 };
  return { body: readFileSync(file), contentType: CONTENT_TYPES[path.extname(name)] ?? "application/octet-stream" };
}

/**
 * Open a design page offline in a new tab of the given browser context.
 *
 * Args:
 *   context: The browser context to open the tab in.
 *   file: The design file name, for example `console.dc.html`.
 *   options: Window size and font folder.
 *
 * Returns:
 *   The tab and the list that collects every refused request.
 */
export async function openDesign(
  context: BrowserContext,
  file: string,
  options: OpenDesignOptions = {},
): Promise<{ page: Page; blocked: string[] }> {
  const fontDir = options.fontDir ?? path.join(PORTAL_STATIC_DIR, "fonts");
  const blocked: string[] = [];
  const page = await context.newPage();
  if (options.viewport) await page.setViewportSize(options.viewport);
  // The same fixed clock the app side uses, so wall-clock text cannot differ between runs.
  await page.clock.setFixedTime(FROZEN_CLOCK);
  await page.route("**/*", async (route) => {
    const url = route.request().url();
    // data: and blob: URLs never leave the browser.
    if (url.startsWith("data:") || url.startsWith("blob:")) return route.continue();
    const response = answer(url, fontDir);
    if (response === null) {
      blocked.push(url);
      return route.abort();
    }
    return route.fulfill({ status: response.status ?? 200, body: response.body, contentType: response.contentType, headers: CORS });
  });
  await page.goto(`${DESIGN_ORIGIN}/${file}`);
  return { page, blocked };
}

/**
 * Fail when the design page asked for anything outside the allowed set.
 *
 * Args:
 *   blocked: The list {@link openDesign} returned.
 *
 * Throws:
 *   Error: Naming every refused URL.
 */
export function assertNoBlocked(blocked: readonly string[]): void {
  if (blocked.length > 0) {
    throw new Error(
      `The design page asked for ${blocked.length} outside URL(s) the renderer does not answer: ${blocked.join(", ")}. ` +
        "A design refresh may have added one: answer it from a pinned local file or remove it.",
    );
  }
}

/**
 * Wait until the design has rendered, then hold it still.
 *
 * Waits for the page's own ready selector, switches CSS animations and
 * transitions off (the design has an infinite pulse), and waits until the layout
 * is unchanged across two animation frames.
 *
 * Args:
 *   page: The design tab.
 *   ready: A selector that is visible once the design has rendered.
 *   options: `timeoutMs`, how long to wait for it; `hide`, selectors of the
 *     design's own chrome (a sample-data banner, prototype controls) to remove
 *     from the layout before it is measured; `blocked`, the list
 *     {@link openDesign} returned, so a runtime that failed to start because a
 *     request was refused names that request instead of a bare timeout.
 *
 * Throws:
 *   Error: When the ready selector never appears or the layout never settles.
 */
export async function waitForDesign(
  page: Page,
  ready: string,
  options: { timeoutMs?: number; hide?: readonly string[]; blocked?: readonly string[] } = {},
): Promise<void> {
  try {
    await page.locator(ready).first().waitFor({ state: "visible", timeout: options.timeoutMs ?? 30_000 });
  } catch (error) {
    const refused = options.blocked?.length ? ` Refused outside request(s): ${options.blocked.join(", ")}.` : "";
    throw new Error(
      `The design page never showed its ready selector ${JSON.stringify(ready)}; its runtime may have failed to start.${refused} ${String(error)}`,
    );
  }
  // A chrome selector that has gone stale would be ignored by the stylesheet and leave the banner in the
  // layout, shifting every block: fail loud, naming it, like a stale region selector does.
  for (const selector of options.hide ?? []) {
    if ((await page.locator(selector).count()) === 0) {
      throw new Error(
        `The design's chrome selector ${JSON.stringify(selector)} matches nothing; the design may have been refreshed. Update "prepare" in the screen map.`,
      );
    }
  }
  const hidden = (options.hide ?? []).map((selector) => `${selector}{display:none !important}`).join("\n");
  await page.addStyleTag({
    content: `*,*::before,*::after{animation:none !important;transition:none !important}\n${hidden}`,
  });
  await settleLayout(page);
}

/** One move in the design's prototype controls: press a button by its text, or choose a state by its label. */
export type DesignStep = { click: string } | { select: string };

/**
 * Perform the steps that reach one state of a design page (KAN-280).
 *
 * The design is a prototype that opens on Overview. A screen map entry lists the
 * moves that reach another screen or state: pressing a menu button, or choosing
 * a state in the State menu. A move whose control cannot be found exactly once
 * fails the run naming the label (the design was refreshed and the map is
 * stale), never a finding about the portal.
 *
 * Args:
 *   page: The design tab, just opened.
 *   steps: The moves, in order.
 *   ready: The screen's ready selector. It must be false before the steps run,
 *     or it could not tell this screen from the one the design opens on.
 *   options: `timeoutMs`, how long to wait for each control; `blocked`, the list
 *     {@link openDesign} returned, so a runtime that failed to start because a
 *     request was refused names that request instead of blaming the map.
 *
 * Throws:
 *   Error: Naming the label when a control is missing or ambiguous (only
 *     visible controls count), naming the selector when `ready` is already
 *     visible before the first move, and naming the label when a State menu has
 *     no option with it. Any other browser error is passed on unchanged.
 */
export async function runDesignSteps(
  page: Page,
  steps: readonly DesignStep[],
  ready: string,
  options: { timeoutMs?: number; blocked?: readonly string[] } = {},
): Promise<void> {
  const timeout = options.timeoutMs ?? 30_000;
  const stale = 'The design may have been refreshed; update "steps" in the screen map.';
  // The design's infinite pulse would keep its layout moving, so it is switched off before the layout is awaited.
  await page.addStyleTag({ content: "*,*::before,*::after{animation:none !important;transition:none !important}" });
  let beforeFirst = true;
  for (const step of steps) {
    const isClick = "click" in step;
    const label = isClick ? step.click : step.select;
    const what = `The design step ${isClick ? "click" : "select"} ${JSON.stringify(label)}`;
    // The control is looked up afresh each time (the design re-creates its State menu on every state change), and only visible ones count.
    const control = (isClick ? page.locator("button", { has: page.getByText(label, { exact: true }) }) : page.locator("select")).filter({
      visible: true,
    });
    // The runtime compiles in the browser, so the control is awaited before it is counted: a slow start must not read as a stale label.
    try {
      await control.first().waitFor({ state: "visible", timeout });
    } catch (error) {
      const refused = options.blocked?.length ? ` Refused outside request(s): ${options.blocked.join(", ")}.` : "";
      throw new Error(
        `${what} matches nothing: no visible ${isClick ? "button holds that exact text" : "State menu"}. ${stale}${refused} ${String(error)}`,
      );
    }
    const count = await control.count();
    if (count !== 1) {
      throw new Error(`${what} matches ${count} ${isClick ? "buttons" : "menus"}; a step must name exactly one. ${stale}`);
    }
    // The first control is on screen, so the runtime has rendered: only now can "already visible" mean something.
    if (beforeFirst) {
      beforeFirst = false;
      if (await page.locator(ready).first().isVisible()) {
        throw new Error(
          `The ready selector ${JSON.stringify(ready)} is already visible before the steps ran, so it cannot tell this screen from the one ` +
            "the design opens on; make it name something only this screen draws.",
        );
      }
    }
    if (isClick) {
      await control.click({ timeout });
    } else {
      try {
        await control.selectOption({ label }, { timeout });
      } catch (error) {
        // Only a timeout means the label is missing; a closed page or a detached menu must keep its own message.
        if (!(error instanceof Error) || error.name !== "TimeoutError") throw error;
        throw new Error(`${what} found no option with that label in the State menu. ${stale} ${String(error)}`);
      }
    }
    // A click leaves the mouse over the control, and the design paints a hovered control in its hover colour; moving away shows it at rest.
    await page.mouse.move(0, 0);
    await settleLayout(page);
  }
}

/**
 * Wait until the design's layout is unchanged across two animation frames.
 *
 * Called once the page has rendered, and again after its fonts are proven loaded,
 * because a font arriving can move text and everything below it.
 *
 * Args:
 *   page: The design tab.
 *
 * Throws:
 *   Error: When the layout keeps changing for ten consecutive snapshots.
 */
export async function settleLayout(page: Page): Promise<void> {
  const snapshot = () =>
    page.evaluate(
      () =>
        new Promise<string>((resolve) =>
          requestAnimationFrame(() =>
            requestAnimationFrame(() =>
              resolve(
                JSON.stringify(
                  Array.from(document.querySelectorAll("#dc-root *"))
                    .slice(0, 3000)
                    .map((element) => {
                      const box = element.getBoundingClientRect();
                      return [box.x, box.y, box.width, box.height];
                    }),
                ),
              ),
            ),
          ),
        ),
    );
  let previous = await snapshot();
  for (let attempt = 0; attempt < 10; attempt++) {
    const current = await snapshot();
    if (current === previous) return;
    previous = current;
  }
  throw new Error("The design layout kept changing across animation frames and never settled.");
}

/**
 * Fail unless every needed font face of the design page is loaded.
 *
 * Uses `document.fonts.load()` per face: it forces the lazy load, returns no face
 * for a family that has no `@font-face` (the silent fallback this check exists
 * to catch) and rejects when the file cannot be fetched. It does not use
 * `document.fonts.ready` (hangs Firefox, see the screenshot helper) or
 * `document.fonts.check()` (answers true for a family with no face).
 *
 * Args:
 *   page: The design tab.
 *   faces: CSS font shorthands, for example `500 12px "IBM Plex Mono"`.
 *   timeoutMs: How long to wait for one face.
 *
 * Throws:
 *   Error: Naming every face that did not load and why.
 */
export async function assertFontsLoaded(page: Page, faces: readonly string[], timeoutMs = 15_000): Promise<void> {
  const results = await page.evaluate(
    async ({ faces: wanted, timeoutMs: limit }) => {
      const check = async (face: string) => {
        let state: string;
        try {
          const loaded = await Promise.race([
            document.fonts.load(face),
            new Promise<"timeout">((resolve) => setTimeout(() => resolve("timeout"), limit)),
          ]);
          if (loaded === "timeout") state = "timed out";
          else if (loaded.length === 0) state = "no @font-face matches";
          else state = loaded.every((font) => font.status === "loaded") ? "loaded" : "not loaded";
        } catch {
          state = "file could not be fetched";
        }
        return { face, state };
      };
      return Promise.all(wanted.map(check));
    },
    { faces, timeoutMs },
  );
  const bad = results.filter((result) => result.state !== "loaded");
  if (bad.length > 0) {
    throw new Error(
      `Design fonts are not loaded, so the design would be measured in fallback fonts: ${bad
        .map((result) => `${result.face} (${result.state})`)
        .join("; ")}.`,
    );
  }
}

/**
 * Save a full-page PNG of the design tab at CSS scale.
 *
 * The report (KAN-278) places red outlines in percent of each picture's CSS size, so a picture
 * at another pixel density would put them in the wrong place: WebKit's came out at twice the
 * size before `scale: "css"` was set (the page picture already uses it, see `screenshot.ts`).
 * The width of the saved PNG is read back and compared with the page's CSS width, so a
 * regression fails the spec instead of silently misplacing every outline.
 *
 * Args:
 *   page: The design tab.
 *   file: Where to write the PNG.
 */
export async function captureDesign(page: Page, file: string): Promise<void> {
  await page.screenshot({ path: file, fullPage: true, animations: "disabled", caret: "hide", scale: "css" });
  const cssWidth = await page.evaluate(() => Math.max(window.innerWidth, document.documentElement.scrollWidth));
  // A PNG stores its width as a big-endian 32-bit number at byte 16 (after the signature and the IHDR header).
  const pngWidth = readFileSync(file).readUInt32BE(16);
  if (pngWidth !== cssWidth) {
    throw new Error(`the design picture ${path.basename(file)} is ${pngWidth} px wide but the page is ${cssWidth} CSS px wide`);
  }
}
