import { createHash } from "node:crypto";
import type { Page } from "@playwright/test";

/**
 * Region measurement for the design comparison (KAN-227, A15).
 *
 * One function measures a named region the same way on the design tab and on the
 * real page, so the judge (`e2e/scripts/design_compare.py`) compares like with
 * like: the box in CSS pixels, the effective background colour and the border
 * colour. Colours are read from computed styles, not sampled from screenshot
 * pixels: anti-aliasing and the design's sample text make a pixel sample noisy,
 * while the computed colour is exact (SYSTEM_DESIGN, "Design comparison for
 * exported pages"). Gradients and background images are ignored.
 */

/** A box in CSS pixels, in page coordinates. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** One measured region as the judge reads it. */
export interface MeasuredRegion {
  box: Box | null;
  /** The ancestors' backgrounds composited into one `rgb(r, g, b)`, or `null` when nothing paints. */
  bg: string | null;
  /** The first painted border side's colour over the background, or `null` when there is no border. */
  border: string | null;
  /** KAN-283: how many visible direct children the region holds; written for a container region only. */
  children?: number;
}

/** A region as the screen map names it. */
export interface RegionSpec {
  name: string;
  design: string;
  app: string;
  /** KAN-283: the map marks the region as holding repeated children, which are counted. */
  container?: boolean;
}

// KAN-283: a child counts when it renders a box of at least this many CSS pixels in both directions. Below every real
// list item and above a screen-reader-only helper (1 px). Its own constant, not the 40 px block threshold below: that
// one is pinned to its Python twin and keeps whole blocks apart, this one keeps list items in.
export const MIN_CHILD_PX = 8;

/**
 * Measure one element. Runs inside the page, so it must not use anything from
 * this module's scope.
 *
 * Args:
 *   el: The element.
 *
 * Returns:
 *   Its box, effective background and border colour. A colour the browser
 *   reports in a form this cannot read is returned as the raw string, so the
 *   judge reports an unreadable colour instead of a wrong one.
 */
function measureElement(el: Element): MeasuredRegion {
  const round = (n: number) => Math.round(n * 100) / 100;
  const rect = el.getBoundingClientRect();
  const box = { x: round(rect.x + window.scrollX), y: round(rect.y + window.scrollY), w: round(rect.width), h: round(rect.height) };

  const parse = (text: string): number[] | null => {
    const match = /^rgba?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)$/.exec(text.trim());
    if (!match) return null;
    let alpha = 1;
    if (match[4] !== undefined) alpha = match[4].endsWith("%") ? parseFloat(match[4]) / 100 : parseFloat(match[4]);
    return [Number(match[1]), Number(match[2]), Number(match[3]), alpha];
  };
  // Paint `top` over an opaque `base`.
  const over = (top: number[], base: number[]) => [0, 1, 2].map((i) => top[i] * top[3] + base[i] * (1 - top[3]));
  const text = (rgb: number[]) => `rgb(${rgb.map((c) => Math.round(c)).join(", ")})`;
  const WHITE = [255, 255, 255];

  // Background: walk up to the first opaque layer, then paint the translucent ones over it.
  const layers: number[][] = [];
  for (let node: Element | null = el; node; node = node.parentElement) {
    const raw = getComputedStyle(node).backgroundColor;
    const colour = parse(raw);
    if (colour === null) {
      return { box, bg: raw, border: null };
    }
    if (colour[3] > 0) {
      layers.push(colour);
      if (colour[3] === 1) break;
    }
  }
  let bgRgb: number[] | null = null;
  if (layers.length > 0) {
    const last = layers[layers.length - 1];
    let acc = last[3] === 1 ? last.slice(0, 3) : over(last, WHITE);
    for (let i = layers.length - 2; i >= 0; i--) acc = over(layers[i], acc);
    bgRgb = acc;
  }

  // Border: the first side that has a width, painted over the background.
  const style = getComputedStyle(el) as unknown as Record<string, string>;
  let border: string | null = null;
  for (const side of ["Top", "Right", "Bottom", "Left"]) {
    if (parseFloat(style[`border${side}Width`]) > 0) {
      const raw = style[`border${side}Color`];
      const colour = parse(raw);
      border = colour === null ? raw : colour[3] === 0 ? null : text(over(colour, bgRgb ?? WHITE));
      break;
    }
  }
  return { box, bg: bgRgb === null ? null : text(bgRgb), border };
}

/**
 * Count the visible direct children of one element. Runs inside the page, so it must not use
 * anything from this module's scope.
 *
 * A child counts when it is not `visibility: hidden` and is at least `min` by `min` CSS pixels.
 * `display: none` and `display: contents` children paint no box, so their measured size is 0 by 0
 * and the size test already leaves them out (a separate client-rects test was tried and proved
 * redundant by mutation).
 * Grandchildren never count: the container is the element the map lists, so a wrapper is either
 * that element or not counted at all.
 *
 * Args:
 *   el: The container element.
 *   min: The pixel threshold.
 *
 * Returns:
 *   The number of children that count.
 */
function countChildren(el: Element, min: number): number {
  let counted = 0;
  for (const child of el.children) {
    if (getComputedStyle(child).visibility === "hidden") continue;
    const rect = child.getBoundingClientRect();
    // Phone emulation scales the page, so a box of exactly `min` can measure 7.9999995: allow a hundredth of a pixel.
    if (rect.width + 0.01 >= min && rect.height + 0.01 >= min) counted += 1;
  }
  return counted;
}

/**
 * Measure the named regions of one page.
 *
 * Design side: a selector must match exactly one element; anything else is a stale
 * map (the design is under our control), so the run fails naming the region.
 * App side: no match is a real gap and is recorded as absent; several matches fail
 * the run.
 *
 * Args:
 *   page: The design tab or the real page.
 *   regions: The screen map's regions.
 *   side: Which selector to use, and which absence rule applies.
 *
 * Returns:
 *   The measurement of every region, by name; a container region that was found also carries
 *   `children` (KAN-283).
 *
 * Throws:
 *   Error: Naming the region and selector, for a selector that matches too many
 *     elements or (design side) none.
 */
export async function measureRegions(
  page: Page,
  regions: readonly RegionSpec[],
  side: "design" | "app",
): Promise<Record<string, MeasuredRegion>> {
  const out: Record<string, MeasuredRegion> = {};
  for (const region of regions) {
    const selector = region[side];
    const locator = page.locator(selector);
    const count = await locator.count();
    if (count > 1 || (count === 0 && side === "design")) {
      throw new Error(
        `Region "${region.name}": the ${side} selector ${JSON.stringify(selector)} matched ${count} elements, expected exactly one` +
          (side === "design" ? " (the design export may have changed: refresh the map)." : "."),
      );
    }
    if (count === 0) {
      out[region.name] = { box: null, bg: null, border: null };
      continue;
    }
    const measured = await locator.evaluate(measureElement);
    // KAN-283: only a container is counted; a region that matched nothing has no count, as it has no box.
    if (region.container) measured.children = await locator.evaluate(countChildren, MIN_CHILD_PX);
    out[region.name] = measured;
  }
  return out;
}

// KAN-282: the large visible blocks a side paints besides the listed regions. The judge classifies which of
// them the listed regions already cover; these numbers are what it reads. The thresholds live here (one
// source of truth) and are passed into the page, because a function handed to evaluate cannot close over
// this module's scope. The judge's MAX_BLOCKS and design_plain's MAX_BLOCK_BOXES are pinned to MAX_BLOCKS
// by a contract test.
export const MIN_BLOCK_PX = 40;
export const MAX_BLOCKS = 200;

/** The document's scroll box, what the coverage share is taken against. */
export interface PageBox {
  w: number;
  h: number;
}

/** One side's collected blocks, as the judge reads them. */
export interface SideBlocks {
  blocks: Box[];
  page_box: PageBox;
  /** How many qualifying blocks the cap dropped, in document order. */
  truncated: number;
}

/**
 * Collect the large visible blocks of one page. Runs inside the page, so it must not
 * use anything from this module's scope.
 *
 * A block is a rendered element at least `min` by `min` CSS pixels that paints its own
 * background (computed colour with alpha above zero) or border (a side with width above
 * zero), or is a direct child of a listed region element. `html` and `body` are the
 * canvas, never a block on it. Hidden (zero client rects, `visibility: hidden`,
 * `display: none`), zero-size and off-screen (entirely outside the document scroll box)
 * elements are ignored. A gradient or background image with no colour and no border is
 * invisible here, the same stated limit as the colour check.
 *
 * Args:
 *   cfg: `listed`, the elements the region selectors matched; `min`, the pixel threshold;
 *     `cap`, how many blocks to keep at most.
 *
 * Returns:
 *   The blocks in document order, the document's scroll box, and how many the cap dropped.
 */
function collectElements(cfg: { listed: Element[]; min: number; cap: number }): SideBlocks {
  const round = (n: number) => Math.round(n * 100) / 100;
  const parseAlpha = (text: string): number => {
    const match = /^rgba?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)$/.exec(
      text.trim(),
    );
    if (!match) return 0;
    if (match[4] === undefined) return 1;
    return match[4].endsWith("%") ? parseFloat(match[4]) / 100 : parseFloat(match[4]);
  };

  // The direct children of a listed container are collected even without their own paint.
  const listedChildren = new Set<Element>();
  for (const el of cfg.listed) {
    for (const child of el.children) listedChildren.add(child);
  }
  const doc = document.documentElement;
  const docW = doc.scrollWidth;
  const docH = doc.scrollHeight;

  const blocks: Box[] = [];
  let seen = 0;
  for (const el of document.querySelectorAll("*")) {
    if (el === doc || el === document.body) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < cfg.min || rect.height < cfg.min) continue;
    if (el.getClientRects().length === 0) continue;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none") continue;
    // Off-screen entirely: outside the document's scroll box, so no screenshot ever shows it.
    if (rect.right <= 0 || rect.bottom <= 0 || rect.left >= docW || rect.top >= docH) continue;
    let paints = parseAlpha(style.backgroundColor) > 0;
    if (!paints) {
      const borders = style as unknown as Record<string, string>;
      for (const sideName of ["Top", "Right", "Bottom", "Left"]) {
        if (parseFloat(borders[`border${sideName}Width`]) > 0) {
          paints = true;
          break;
        }
      }
    }
    if (!paints && !listedChildren.has(el.parentElement)) continue;
    seen += 1;
    if (blocks.length < cfg.cap) {
      blocks.push({
        x: round(rect.x + window.scrollX),
        y: round(rect.y + window.scrollY),
        w: round(rect.width),
        h: round(rect.height),
      });
    }
  }
  return { blocks, page_box: { w: docW, h: docH }, truncated: Math.max(0, seen - blocks.length) };
}

/**
 * Collect one side's large visible blocks.
 *
 * Args:
 *   page: The design tab or the real page, already measured (the region selectors have
 *     passed `measureRegions`' checks).
 *   regions: The screen map's regions.
 *   side: Which selector names the listed containers.
 *
 * Returns:
 *   The side's blocks, its page box and the truncation count.
 */
export async function collectBlocks(
  page: Page,
  regions: readonly RegionSpec[],
  side: "design" | "app",
): Promise<SideBlocks> {
  const handles: object[] = [];
  for (const region of regions) {
    const locator = page.locator(region[side]);
    if ((await locator.count()) === 1) {
      const handle = await locator.elementHandle();
      if (handle) handles.push(handle);
    }
  }
  // Playwright serialises each handle into its element inside the page; the cast bridges the type systems.
  return page.evaluate(collectElements, { listed: handles as unknown as Element[], min: MIN_BLOCK_PX, cap: MAX_BLOCKS });
}

// KAN-284: the visible text of headings, buttons and labels, collected per side for the one-sided text check.
// The judge (design_compare.py) does the comparing and the gating; the collector only has to collect honestly.
// The caps live here (one source of truth) and are passed into the page, because a function handed to evaluate
// cannot close over this module's scope; the judge's MAX_TEXTS is pinned to MAX_TEXTS by a contract test, and
// MAX_TEXT_LEN to the judge's own limit and the plain layer's DISPLAY cap.
export const MAX_TEXT_LEN = 40;
export const MAX_TEXTS = 200;

/** One collected string with its nearest listed region ancestor, as the judge reads it. */
export interface CollectedText {
  text: string;
  /** The map name of the nearest listed region the string sits in, or null outside every listed region. */
  region: string | null;
}

/** One side's collected texts, as the judge reads them. */
export interface SideTexts {
  /** The collected strings in document order, duplicates included (the judge deduplicates). */
  screen: CollectedText[];
  /** How many qualifying strings the cap dropped, in document order. */
  truncated: number;
}

/**
 * Collect the visible text of headings, buttons and labels. Runs inside the page, so it must not use
 * anything from this module's scope.
 *
 * A string is normalised in this order: lower case, digits removed, internal whitespace collapsed to single
 * spaces, trimmed — so "3 repositories" and "repositories" are the same string and a date of digits and dots
 * normalises to punctuation (what is then *shown* is the judge's decision, not the collector's). Hidden
 * (`display: none`, `visibility: hidden`) and empty elements collect nothing; `innerText` is the rendered
 * text, so a hidden element's own text never survives both checks. Each string carries the nearest listed
 * region that contains it, or null: one pass gives the screen-level list and the per-region attribution.
 *
 * Args:
 *   cfg: `listed`, the region name and element the selectors matched; `cap`, how many strings to keep at
 *     most; `maxLen`, the longest normalised string to keep; `root`, the product area to read inside (or
 *     null for the whole page).
 *
 * Returns:
 *   The strings in document order with their regions, and how many the cap dropped.
 */
function collectTextElements(cfg: {
  listed: { name: string; el: Element }[];
  cap: number;
  maxLen: number;
  root: Element | null;
}): SideTexts {
  const listed = new Map<Element, string>();
  for (const { name, el } of cfg.listed) listed.set(el, name);
  const normalise = (raw: string) =>
    raw
      .toLowerCase()
      .replace(/[0-9]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  const out: SideTexts = { screen: [], truncated: 0 };
  for (const el of (cfg.root ?? document).querySelectorAll("h1, h2, h3, h4, h5, h6, button, label, a.o-btn, .o-console__nav a")) {
    if (el.getClientRects().length === 0) continue;
    const text = normalise(el.innerText ?? "");
    if (!text || text.length > cfg.maxLen) continue;
    if (out.screen.length >= cfg.cap) {
      out.truncated += 1;
      continue;
    }
    let region: string | null = null;
    for (let node: Element | null = el.parentElement; node; node = node.parentElement) {
      const name = listed.get(node);
      if (name !== undefined) {
        region = name;
        break;
      }
    }
    out.screen.push({ text, region });
  }
  return out;
}

/**
 * Collect one side's headings, buttons and labels.
 *
 * Args:
 *   page: The design tab or the real page.
 *   regions: The screen map's regions; a region that matched nothing on this side names nothing (its
 *     absence never blocks the side's collection).
 *   side: Which selector names the listed regions.
 *   scope: The product area's selector (KAN-300): only text inside it is collected, so a design's prototype
 *     controls outside it are never one-sided. It must match exactly one element; omitted, the whole page.
 *
 * Returns:
 *   The side's collected texts, in document order, and the truncation count.
 */
export async function collectTexts(
  page: Page,
  regions: readonly RegionSpec[],
  side: "design" | "app",
  scope?: string,
): Promise<SideTexts> {
  let root: object | null = null;
  if (scope !== undefined) {
    const area = page.locator(scope);
    const count = await area.count();
    if (count !== 1) throw new Error(`The text scope ${JSON.stringify(scope)} matches ${count} elements; it must match exactly one.`);
    root = await area.elementHandle();
  }
  const listed: { name: string; el: object }[] = [];
  for (const region of regions) {
    const locator = page.locator(region[side]);
    if ((await locator.count()) === 1) {
      const handle = await locator.elementHandle();
      if (handle) listed.push({ name: region.name, el: handle });
    }
  }
  return page.evaluate(collectTextElements, {
    listed: listed as unknown as { name: string; el: Element }[],
    cap: MAX_TEXTS,
    maxLen: MAX_TEXT_LEN,
    root: root as Element | null,
  });
}

// KAN-279: where the clicks lead. The page side is READ (an address per link, never a click); the design side is
// CLICKED (offline, one item at a time) and the screen it lands on is recognised by a fingerprint of its text. The
// judge (design_compare.py) does the comparing. The caps live here and are passed into the page; the judge's
// MAX_NAV_ITEMS is pinned to MAX_NAV_ITEMS by a contract test, and a label has the texts' MAX_TEXT_LEN.
export const MAX_NAV_ITEMS = 60;

/** How long one design click may wait for its control, and how long the landing may take to settle. */
const CLICK_TIMEOUT_MS = 5_000;
const SETTLE_STEP_MS = 150;
const SETTLE_MAX_MS = 2_000;
/** The design's own root, and the length of a fingerprint (the judge's pattern is 16 hex digits). */
const DEFAULT_SCOPE = "#dc-root";
const FINGERPRINT_LENGTH = 16;

/** Thrown when the design cannot be clicked through reliably; the spec then records no navigation for the screen. */
export class NavigationUnavailable extends Error {}

/** One clickable item of the real page, as the judge reads it. */
export interface PageNavItem {
  label: string;
  kind: "link" | "button";
  /** A link to the portal: path and query. */
  route: string | null;
  /** A link to another site: its host. */
  external: string | null;
}

/** The real page's items. */
export interface SidePageNavigation {
  items: PageNavItem[];
  /** How many unique items the cap dropped. */
  truncated: number;
}

/**
 * One item of the design, as the judge reads it: a clicked item carries `landing`; a link to another address is
 * read, never clicked, and carries `host` and `path` instead (KAN-336).
 */
export interface DesignNavItem {
  label: string;
  kind: "link" | "button";
  /** The fingerprint of the design after the click. */
  landing?: string;
  /** A read link's host (lower case) and its path with the query. */
  host?: string;
  path?: string;
}

/** The design side's result. */
export interface SideDesignNavigation {
  /** The fingerprint of the screen before any click. */
  here: string;
  items: DesignNavItem[];
  truncated: number;
}

/**
 * Read the visible links, buttons and disclosure toggles (`summary`, listed as buttons) of the real page.
 * Runs inside the page, so it must not use anything from
 * this module's scope. Nothing is clicked, submitted or navigated: it only reads attributes and text.
 *
 * A link whose address differs from the page's own only by its fragment (the skip link `#main`, `#connect`) is a
 * jump inside the page: listed as a button (an action), with no route; a link to the page's own address without a
 * fragment is kept as a link (the current menu item). `javascript:` and `mailto:` links are not listed. A label is normalised like the texts (lower case, digits removed, whitespace
 * collapsed), taken from the visible text, else `aria-label`; items are unique by label, kind and destination.
 *
 * Args:
 *   cfg: `cap`, how many unique items to keep; `maxLen`, the longest normalised label to keep.
 *
 * Returns:
 *   The items in document order and how many the cap dropped.
 */
function collectPageItems(cfg: { cap: number; maxLen: number }): SidePageNavigation {
  const normalise = (raw: string) =>
    raw
      .toLowerCase()
      .replace(/[0-9]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  const here = new URL(location.href);
  const seen = new Set<string>();
  const out: SidePageNavigation = { items: [], truncated: 0 };
  // A <summary> is the toggle of a <details> (the portal's Disconnect, KAN-299): an action, never a destination.
  for (const el of document.querySelectorAll("a[href], button, summary, input[type=submit], input[type=button]")) {
    if (el.getClientRects().length === 0 || getComputedStyle(el).visibility === "hidden") continue;
    const raw = el instanceof HTMLInputElement ? el.value : (el as HTMLElement).innerText;
    const label = normalise(raw || el.getAttribute("aria-label") || "");
    if (!label || label.length > cfg.maxLen) continue;
    let kind: "link" | "button" = "button";
    let route: string | null = null;
    let external: string | null = null;
    if (el instanceof HTMLAnchorElement) {
      let url: URL;
      try {
        url = new URL(el.href);
      } catch {
        continue;
      }
      if (url.protocol !== "http:" && url.protocol !== "https:") continue;
      // A jump inside the same page (`#connect`, the skip link) is an action, not a destination: a button (KAN-299).
      const jump =
        (el.getAttribute("href") ?? "").startsWith("#") ||
        (url.hash !== "" && url.origin === here.origin && url.pathname === here.pathname && url.search === here.search);
      kind = jump ? "button" : "link";
      if (!jump && url.origin === here.origin) {
        // A very long query is dropped before the path is, so one long link never turns the screen into an error.
        route = url.pathname + url.search;
        if (route.length > 200) route = url.pathname;
        if (route.length > 200) continue;
      } else if (!jump) {
        // Only a host the judge accepts is kept: one odd link (IPv6 brackets, an underscore) must not fault the screen.
        external = url.host.toLowerCase();
        if (!/^[a-z0-9.:-]{1,100}$/.test(external)) continue;
      }
    }
    const key = JSON.stringify([label, kind, route, external]);
    if (seen.has(key)) continue;
    seen.add(key);
    if (out.items.length >= cfg.cap) {
      out.truncated += 1;
      continue;
    }
    out.items.push({ label, kind, route, external });
  }
  return out;
}

/**
 * Read the real page's links and buttons without touching them.
 *
 * Args:
 *   page: The real page, already loaded.
 *
 * Returns:
 *   The items in document order and the truncation count.
 */
export async function collectPageNavigation(page: Page): Promise<SidePageNavigation> {
  return page.evaluate(collectPageItems, { cap: MAX_NAV_ITEMS, maxLen: MAX_TEXT_LEN });
}

/**
 * Fingerprint what the design shows: a short hash of the visible text of its product area. Two screens that say
 * the same thing have one fingerprint, which is how a click's landing is recognised (the design has no addresses).
 *
 * Args:
 *   page: The design tab.
 *   scope: The product area's selector; it must match exactly one element.
 *
 * Returns:
 *   The first 16 hex digits of the SHA-256 of the whitespace-collapsed text.
 *
 * Throws:
 *   Error: Naming the selector when it matches other than one element (a stale map).
 */
export async function fingerprintDesign(page: Page, scope: string = DEFAULT_SCOPE): Promise<string> {
  const area = page.locator(scope);
  const count = await area.count();
  if (count !== 1) {
    throw new Error(`The design's navigation scope ${JSON.stringify(scope)} matches ${count} elements; it must match exactly one. Update "nav_scope" in the screen map.`);
  }
  const text = await area.evaluate((el) => (el as HTMLElement).innerText);
  return createHash("sha256").update(text.replace(/\s+/g, " ").trim()).digest("hex").slice(0, FINGERPRINT_LENGTH);
}

/**
 * Read where a design link to another address goes, without following it (KAN-336).
 *
 * Args:
 *   href: The link's `href` attribute, not a fragment.
 *   base: The design tab's own address, which a relative `href` resolves against.
 *
 * Returns:
 *   The lower-case host and the path with the query, or `null` when the address is not http(s), is on the design's
 *   own origin (a relative link means nothing in an exported prototype), or would fail the judge's host or path rule.
 */
export function readDesignAddress(href: string, base: string): { host: string; path: string } | null {
  let url: URL;
  try {
    url = new URL(href, base);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  let own: string | null = null;
  try {
    own = new URL(base).origin;
  } catch {
    own = null;
  }
  if (own !== null && own !== "null" && url.origin === own) return null;
  const host = url.host.toLowerCase();
  if (!/^[a-z0-9.:-]{1,100}$/.test(host)) return null;
  // A very long query is dropped before the path is, as on the page side.
  let path = url.pathname + url.search;
  if (path.length > 200) path = url.pathname;
  if (path.length > 200 || /[\s\x00-\x1f]/.test(path)) return null;
  return { host, path };
}

/** Read the fingerprint until two reads one step apart agree, or the settle limit passes. */
async function settledFingerprint(page: Page, scope: string): Promise<string> {
  const deadline = Date.now() + SETTLE_MAX_MS;
  let last = await fingerprintDesign(page, scope);
  while (Date.now() < deadline) {
    await page.waitForTimeout(SETTLE_STEP_MS);
    const next = await fingerprintDesign(page, scope);
    if (next === last) return next;
    last = next;
  }
  return last;
}

/**
 * Click each clickable item of the design once and record where it lands (KAN-279).
 *
 * The items are the visible `button`s, and the `a`s whose address is absent or a fragment, inside the product
 * area, unique by label (the first of a label stands for it). A visible `a` that goes to another address is read,
 * never clicked, and recorded with its host and path (KAN-336). A control that is disabled cannot move the design,
 * so it is recorded as staying put without being clicked. After a click that moved the design the screen is
 * restored with `restore` and must read as it did before; anything else that goes wrong stops the run.
 *
 * Args:
 *   page: The design tab, already at the screen and settled.
 *   options: `scope`, the product area's selector (the whole design by default); `restore`, which brings the
 *     design back to the screen through the same open-and-wait path the measurement used; `clickTimeoutMs`,
 *     how long a click may wait for its control (5 s by default).
 *
 * Returns:
 *   The screen's own fingerprint, the clicked items in document order and the truncation count.
 *
 * Throws:
 *   NavigationUnavailable: When a click fails, the design cannot be read or restored after a click, or a restore
 *     does not reproduce the screen; the screen then carries no navigation data, never a judgement on a dirty state.
 *   Error: Naming the selector when the scope matches other than one element before any click (a stale map).
 */
export async function collectDesignNavigation(
  page: Page,
  options: { scope?: string; restore: () => Promise<void>; clickTimeoutMs?: number },
): Promise<SideDesignNavigation> {
  const scope = options.scope ?? DEFAULT_SCOPE;
  const here = await fingerprintDesign(page, scope);
  const controls = () => page.locator(scope).locator("button, a").filter({ visible: true });
  const total = await controls().count();
  const found: { index: number; label: string; kind: "link" | "button"; disabled: boolean; host?: string; path?: string }[] = [];
  const seen = new Set<string>();
  let truncated = 0;
  for (let index = 0; index < total; index += 1) {
    const info = await controls().nth(index).evaluate((el) => ({
      text: (el as HTMLElement).innerText,
      aria: el.getAttribute("aria-label"),
      isLink: el instanceof HTMLAnchorElement,
      href: el.getAttribute("href"),
      disabled: (el as HTMLButtonElement).disabled === true || el.getAttribute("aria-disabled") === "true",
    }));
    // A link to another address would open a tab the offline renderer does not route, so it is read, never clicked
    // (KAN-336): only an absolute http(s) address on another origin with a host and path the judge accepts is kept.
    let address: { host: string; path: string } | null = null;
    if (info.isLink && info.href !== null && !info.href.startsWith("#")) {
      address = readDesignAddress(info.href, page.url());
      if (address === null) continue;
    }
    const label = (info.text || info.aria || "").toLowerCase().replace(/[0-9]/g, "").replace(/\s+/g, " ").trim();
    if (!label || label.length > MAX_TEXT_LEN || seen.has(label)) continue;
    seen.add(label);
    if (found.length >= MAX_NAV_ITEMS) {
      truncated += 1;
      continue;
    }
    found.push({ index, label, kind: info.isLink ? "link" : "button", disabled: info.disabled, ...(address ?? {}) });
  }

  const items: DesignNavItem[] = [];
  for (const item of found) {
    if (item.host !== undefined && item.path !== undefined) {
      items.push({ label: item.label, kind: "link", host: item.host, path: item.path });
      continue;
    }
    if (item.disabled) {
      items.push({ label: item.label, kind: item.kind, landing: here });
      continue;
    }
    try {
      await controls().nth(item.index).click({ timeout: options.clickTimeoutMs ?? CLICK_TIMEOUT_MS });
    } catch (error) {
      throw new NavigationUnavailable(`clicking ${JSON.stringify(item.label)} failed: ${String(error).split("\n")[0]}`);
    }
    // Anything that goes wrong after a click (the design re-rendered its root, a restore timed out) is "no data", not
    // a stale map: only the first read, before any click, may blame the scope.
    try {
      const landing = await settledFingerprint(page, scope);
      items.push({ label: item.label, kind: item.kind, landing });
      if (landing !== here) {
        await options.restore();
        if ((await fingerprintDesign(page, scope)) !== here) {
          throw new NavigationUnavailable(`after ${JSON.stringify(item.label)} the design did not return to the screen it started from`);
        }
      }
    } catch (error) {
      if (error instanceof NavigationUnavailable) throw error;
      throw new NavigationUnavailable(`after ${JSON.stringify(item.label)}: ${String(error).split("\n")[0]}`);
    }
  }
  return { here, items, truncated };
}
