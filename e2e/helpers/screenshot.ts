import type { Locator, Page } from "@playwright/test";

/**
 * Deterministic screenshot capture for the Orrial e2e suite (KAN-206).
 *
 * One primitive — `stableScreenshot` — so every spec (and every later
 * consumer: the agent rules KAN-208, the token check KAN-217, any
 * full-page baseline) captures through the same determinism recipe:
 * frozen clock, no animations, settled self-hosted fonts, dynamic data
 * masked. A capture through this helper is byte-stable across repeated
 * calls; a page captured twice in CI yields pixel-identical PNGs.
 */

/**
 * The committed epoch every capture freezes the clock to (2026-01-01
 * 00:00:00 UTC). A constant — not "now" — so baseline diffs stay
 * comparable across runs and machines; nothing on today's public pages
 * renders client `Date`, this is the contract for the pages later
 * tickets bring.
 */
export const FROZEN_CLOCK = Date.UTC(2026, 0, 1);

/**
 * Selectors masked on every capture.
 *
 * The dynamic text is the analysis freshness line (`{ref} @ {sha7} ·
 * YYYY-MM-DD HH:MM UTC` — commit SHA + UTC time, `overview.py`'s
 * `freshness_line`) and the run-in-flight progress line (`since HH:MM
 * UTC`). Both render as `<span class="o-table__note">` inside the
 * **Freshness** column of the Overview's single repositories table
 * (KAN-303): `main.py`'s `_row_part` (the page and the poll fragment share
 * it), and every table cell goes through `_td`, which stamps `data-label`
 * with the column header. The bare class is
 * deliberately NOT the hook — `.o-table__note` also marks static repo
 * size text and billing copy, which must stay visible to comparisons.
 * Empty matches are a silent no-op, so the default is harmless on pages
 * without the column (all public pages today). A Python contract test
 * pins this selector to the markup that emits it, because no CI page
 * renders the column (it needs a signed-in session).
 */
export const DEFAULT_MASK_SELECTORS: readonly string[] = [
  'td[data-label="Freshness"] .o-table__note',
];

// Explicit pin of Playwright's documented default mask color — the
// capture must not change meaning if the upstream default ever moves.
const MASK_COLOR = "#FF00FF";

/** Options for {@link stableScreenshot}. */
export interface StableScreenshotOptions {
  /** Extra elements to mask, by locator or selector; defaults stay on. */
  mask?: Array<Locator | string>;
  /** Save the PNG to this path in addition to returning the buffer. */
  path?: string;
  /**
   * Capture the full scrollable page (the baseline-compare shape) rather
   * than the viewport. Defaults to `true`.
   */
  fullPage?: boolean;
}

/**
 * Capture a deterministic PNG of the page through one shared recipe.
 *
 * Freezes the clock ({@link FROZEN_CLOCK}), waits for the page's fonts
 * to settle, enforces self-hosted fonts (KAN-130's D10: any font fetched
 * from a non-same-origin host fails the capture with a readable error),
 * then screenshots with animations disabled, the caret hidden, dynamic
 * data masked ({@link DEFAULT_MASK_SELECTORS} plus caller masks), and
 * CSS-pixel scaling. Safe to call repeatedly on the same page; every
 * call re-establishes the full recipe.
 *
 * What it does not promise (consumers, read this): only `Date` is frozen,
 * so timers and rAF keep running and a polling page can still change
 * between captures — such pages may need a quiescence wait or a per-spec
 * `clock.install`; consumers see {@link FROZEN_CLOCK} as "now", so
 * date-conditional UI must be designed against it; the font audit is a
 * heuristic over a bounded (~250 entry) buffer and misses a font fetched
 * after it runs — the portal's CSP is the hard enforcement; and
 * byte-stability across machines comes from the digest-pinned CI image,
 * not from this helper (a local run on another OS will not match CI).
 *
 * Args:
 *   page: The Playwright page to capture (already navigated).
 *   options: Extra masks, an optional save path, and the full-page flag.
 *
 * Returns:
 *   The captured PNG as a buffer.
 *
 * Raises:
 *   Error: When the page loaded any font from a non-same-origin host —
 *       the error names every offending URL.
 */
export async function stableScreenshot(
  page: Page,
  options: StableScreenshotOptions = {},
): Promise<Buffer> {
  // D10 audit FIRST, before anything touches the clock: setFixedTime
  // implicitly installs the fake clock, and the fake clock RESETS the
  // performance timeline (rehearsal probe 2026-10-12: 5 resource entries
  // before, 0 after; timeOrigin becomes the frozen epoch) — an audit
  // placed after the freeze would read an empty timeline and silently
  // pass every violation. The entries cover the page's whole lifetime —
  // fonts load during navigation, before this helper runs, so a request
  // listener would race its own attachment; the entries cannot.
  const pageOrigin = new URL(page.url()).origin;
  // The suffix list is declared INSIDE the callback on purpose:
  // page.evaluate serializes the function into the page, where this
  // module's scope does not exist (a module-level const reference is a
  // ReferenceError at capture time, not a typecheck error — the suite is
  // transpiled, never typechecked).
  const externalFonts = await page.evaluate(
    (origin) => {
      const fontSuffixes = [".woff2", ".woff", ".ttf", ".otf"];
      return performance
        .getEntriesByType("resource")
        .map((entry) => entry.name)
        .filter((name) => {
          // Font CDNs commonly serve "font.woff2?v=1": test the path only.
          const path = name.split(/[?#]/)[0].toLowerCase();
          return fontSuffixes.some((suffix) => path.endsWith(suffix)) && !name.startsWith(origin);
        });
    },
    pageOrigin,
  );
  if (externalFonts.length > 0) {
    throw new Error(
      "self-hosted-fonts violated: page loaded font(s) from another origin "
        + "(KAN-130 D10 — visitor IPs must not default to third-party font hosts): "
        + externalFonts.join(", "),
    );
  }

  // Freeze the clock: setFixedTime fixes only Date (timers keep running
  // — deliberately, so HTMX polling and normal page mechanics are
  // untouched) and is safe after load; clock.install would fake
  // rAF/performance and wants pre-navigation installation.
  await page.clock.setFixedTime(FROZEN_CLOCK);

  // Wait for a settled FontFaceSet so first-paint fallback glyphs can
  // never be captured. Bounded by design: document.fonts.ready returned
  // from page.evaluate hung reproducibly on firefox-desktop in
  // rehearsal (2026-10-12), so the wait is a polled status check.
  await page.waitForFunction(() => document.fonts.status === "loaded");

  // Defaults always on; callers only add. Non-matching selectors are a
  // silent no-op (verified in rehearsal), so public pages tolerate them.
  const masks = [...DEFAULT_MASK_SELECTORS, ...(options.mask ?? [])].map((selector) =>
    typeof selector === "string" ? page.locator(selector) : selector,
  );

  // scale: "css" is pinned because page.screenshot defaults to "device",
  // which would 3x-size the iPhone profile's output.
  return page.screenshot({
    fullPage: options.fullPage ?? true,
    animations: "disabled",
    caret: "hide",
    scale: "css",
    maskColor: MASK_COLOR,
    type: "png",
    mask: masks,
    path: options.path,
  });
}
