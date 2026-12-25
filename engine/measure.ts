import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import type { Browser, Page } from "@playwright/test";
import {
  FROZEN_CLOCK,
  assertFontsLoaded,
  assertNoBlocked,
  loadFontSource,
  openPage,
  settleLayout,
} from "./render";
import type { FontSource, Refusal, RenderManifest } from "./render";
import { readTokens } from "./tokens";
import type { TokenRead } from "./tokens";

/**
 * The measuring collector (DC-13, M3b).
 *
 * For every marked screen of the plan the engine's Python stage writes,
 * one design page is opened offline (``engine/render.ts``) and one app
 * page in its own context, and both are measured the same way: region
 * boxes, effective background and border colours, container child
 * counts, the large visible blocks, the visible texts and where the
 * clicks lead. This file is the predecessor's measuring helper ported
 * project-agnostic — TS measures, nothing judges in the browser; the
 * judge (``engine/judge.py``) reads what is written. Gradients and
 * background images are ignored, the same stated limit as the colour
 * check. The caps below are the judge's own limits; a Python contract
 * suite pins the two together so neither can drift.
 */

/** The screen size a side is measured at when nothing else states one. */
export interface Viewport {
  width: number;
  height: number;
}

/** The measuring plan the Python stage hands over through DC_MEASURE_PLAN. */
export interface Plan {
  schema_version: number;
  /** The configured browser this plan is for (the file's `project` name). */
  browser: string;
  /** The bare origin the app answers on. */
  app_origin: string;
  /** The project's default screen size. */
  viewport: Viewport;
  /** The font source folder (the config's, resolved). */
  font_source: string;
  /** The measure folder the `<browser>.measure.json` file is written to. */
  out_dir: string;
  /** One entry per marked screen, in map order. */
  screens: PlanScreen[];
}

/** One marked screen of the plan: the map's entry plus what Python resolved. */
export interface PlanScreen {
  title: string;
  /** The map's state steps, present when the screen carries one. */
  state?: { click: string }[] | { select: string }[];
  route: string;
  origin: "public" | "seeded";
  persona?: string;
  ready: string;
  prepare: string[];
  fonts_required: string[];
  /** The map's switch-off: present and false switches the click-through off; absent means it runs. */
  navigation?: false;
  /** The design's product area, when the map states one. */
  nav_scope?: string;
  /** The screen's own size; the plan's viewport when absent. */
  viewport?: Viewport;
  regions: RegionSpec[];
  /** The render manifest file Python wrote for this screen's canvas. */
  manifest: string;
  /** The persona's storage-state file; present only for a seeded screen. */
  storage_state?: string;
  /** The canvas's design token block; absent when the export has none. */
  tokens_css?: string;
}

/** One move in the design's prototype controls: press a button by its text, or choose a state by its label. */
export type DesignStep = { click: string } | { select: string };

/** A region as the screen map names it. */
export interface RegionSpec {
  name: string;
  design: string;
  app: string;
  /** The map marks the region as holding repeated children, which are counted. */
  container?: boolean;
}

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
  /** How many visible direct children the region holds; written for a container region only. */
  children?: number;
}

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

/** One clickable item of the app page, as the judge reads it. */
export interface PageNavItem {
  label: string;
  kind: "link" | "button";
  /** A link to the site: path and query. */
  route: string | null;
  /** A link to another site: its host. */
  external: string | null;
}

/** The app page's items. */
export interface SidePageNavigation {
  items: PageNavItem[];
  /** How many unique items the cap dropped. */
  truncated: number;
}

/**
 * One item of the design, as the judge reads it: a clicked item carries `landing`; a link to another address is
 * read, never clicked, and carries `host` and `path`; a link to another file of the export (DC-35) is read, never
 * clicked, and carries `file`.
 */
export interface DesignNavItem {
  label: string;
  kind: "link" | "button";
  /** The fingerprint of the design after the click. */
  landing?: string;
  /** A read link's host (lower case) and its path with the query. */
  host?: string;
  path?: string;
  /** A read link's file of the export: the resolved path's final segment, a flat file name. */
  file?: string;
}

/** The design side's result. */
export interface SideDesignNavigation {
  /** The fingerprint of the screen before any click. */
  here: string;
  items: DesignNavItem[];
  truncated: number;
}

/** One measured screen as the record carries it (the judge's shape, M3c). */
export interface MeasuredScreen {
  title: string;
  state?: PlanScreen["state"];
  status: "measured";
  design: SideRecord;
  app: SideRecord;
  /** The screen's two capture files, by name, in the measure dir (DC-16, M4b). */
  images: { design: string; app: string };
  navigation?: { design: SideDesignNavigation; app: SidePageNavigation };
}

/** One side of a measured screen: regions, blocks, texts. */
export interface SideRecord {
  regions: Record<string, MeasuredRegion>;
  blocks: Box[];
  page_box: PageBox;
  truncated: number;
  texts: SideTexts;
}

/**
 * A child counts when it renders a box of at least this many CSS pixels in both directions. Below every real
 * list item and above a screen-reader-only helper (1 px). Its own constant, not the 40 px block threshold
 * below: that one is pinned to its Python twin and keeps whole blocks apart, this one keeps list items in.
 */
export const MIN_CHILD_PX = 8;

/** The large visible blocks a side paints besides the listed regions; the judge's MAX_BLOCKS pins it. */
export const MIN_BLOCK_PX = 40;
export const MAX_BLOCKS = 200;

/** The visible texts collected per side; the judge's MAX_TEXTS/MAX_TEXT_LEN pin them. */
export const MAX_TEXT_LEN = 40;
export const MAX_TEXTS = 200;

/** The clickable items collected per side; the judge's MAX_NAV_ITEMS pins it. */
export const MAX_NAV_ITEMS = 60;

/** How long one design click may wait for its control, and how long the landing may take to settle. */
const CLICK_TIMEOUT_MS = 5_000;
const SETTLE_STEP_MS = 150;
const SETTLE_MAX_MS = 2_000;
/** How long one screen's waits (ready selector, fonts, landmark) may take before the screen fails. */
const WAIT_TIMEOUT_MS = 30_000;
/** The design's own root, and the length of a fingerprint (the judge's pattern is 16 hex digits). */
const DEFAULT_SCOPE = "#dc-root";
const FINGERPRINT_LENGTH = 16;
/** The display settings the engine fixes on both sides, so a screen measures the same everywhere. */
const DISPLAY_SETTINGS = { deviceScaleFactor: 1, locale: "en-US", timezoneId: "UTC", colorScheme: "light" } as const;

/** The safe name a capture file may carry (the report checks it again; the producer never writes a name a reader must refuse). */
const PICTURE_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png$/;

/**
 * The capture recipe (DC-16, M4b): the predecessor's — full page, CSS
 * pixels, still and caret-free — so every outline sits on the geometry
 * the regions were measured on.
 */
const CAPTURE = { fullPage: true, animations: "disabled", caret: "hide", scale: "css" } as const;

/**
 * Build the capture file's safe name for one side of one screen.
 *
 * Schema 2 has no screen id to name a picture after, so the name is the
 * browser and the screen's address, slugged into the safe pattern, with
 * a digest suffix keeping addresses whose slugs collapse (hostile or
 * non-Latin titles) from sharing a file.
 *
 * Args:
 *   browser: The plan's browser name.
 *   screen: The screen whose address names the file.
 *   side: Which side is captured (`design` or `app`).
 *
 * Returns:
 *   A file name matching {@link PICTURE_NAME}.
 *
 * Throws:
 *   Error: When the composed name somehow leaves the safe pattern; the
 *     screen fails instead of a reader receiving an unsafe name.
 */
function captureName(browser: string, screen: PlanScreen, side: "design" | "app"): string {
  const slug = `${browser} ${screen.title} ${JSON.stringify(screen.state ?? [])}`
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/g, "");
  const digest = createHash("sha256")
    .update(`${browser}\n${screen.title}\n${JSON.stringify(screen.state ?? null)}\n${side}`)
    .digest("hex")
    .slice(0, 8);
  const name = `${slug.length > 0 ? slug : "screen"}-${digest}-${side}.png`;
  if (!PICTURE_NAME.test(name)) throw new Error(`the capture name left the safe pattern: ${name}`);
  return name;
}

/**
 * Take one side's picture.
 *
 * Args:
 *   page: The settled page.
 *   side: Which side is captured (`design` or `app`).
 *   file: Where the PNG goes.
 *
 * Raises:
 *   Error: When the picture cannot be taken or written; the message names the
 *     side, and the caller's screen wrapper names the screen.
 */
async function capture(page: Page, side: "design" | "app", file: string): Promise<void> {
  try {
    await page.screenshot({ ...CAPTURE, path: file });
  } catch (error) {
    throw new Error(`the ${side} side's picture failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

/** Thrown when the design cannot be clicked through reliably; the screen then records no navigation. */
export class NavigationUnavailable extends Error {}

/**
 * Say why a screen carries no navigation data. The notice goes to the
 * driver's output (its tail is quoted on a failure) — advisory, never a
 * failure: the judge reads a screen without navigation as "no data".
 *
 * Args:
 *   screen: The screen the notice is about.
 *   why: What kept the data off.
 */
function noticeNavigation(screen: PlanScreen, why: string): void {
  console.log(`navigation withheld for ${screenAddress(screen)}: ${why}`);
}

/**
 * The screen's address, as the failure list names it.
 *
 * Args:
 *   screen: The plan's screen entry.
 *
 * Returns:
 *   The title, then the JSON of the state steps when the screen carries one —
 *   the same address the judge reads.
 */
export function screenAddress(screen: PlanScreen): string {
  return screen.state ? `${screen.title} ${JSON.stringify(screen.state)}` : screen.title;
}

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
 * and the size test already leaves them out. Grandchildren never count: the container is the
 * element the map lists, so a wrapper is either that element or not counted at all.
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
    // A scaled page can measure a box of exactly `min` as 7.9999995: allow a hundredth of a pixel.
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
 *   page: The design tab or the app page.
 *   regions: The screen map's regions.
 *   side: Which selector to use, and which absence rule applies.
 *
 * Returns:
 *   The measurement of every region, by name; a container region that was found also carries
 *   `children`.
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
    // Only a container is counted; a region that matched nothing has no count, as it has no box.
    if (region.container) measured.children = await locator.evaluate(countChildren, MIN_CHILD_PX);
    out[region.name] = measured;
  }
  return out;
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
    // Off-screen entirely: outside the document's scroll box, so no picture ever shows it.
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
    // The predecessor's check read the grandchild here, against its own
    // documented rule (and this file's docstring): a direct child of a
    // listed region counts. Flagged in the PR for the owner.
    if (!paints && !listedChildren.has(el)) continue;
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
 *   page: The design tab or the app page, already measured (the region selectors have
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
  // Playwright serialises each handle into its element inside the page; the casts bridge the type systems
  // (its argument type maps every DOM object to a plain record, which the page function's parameter is not).
  return page.evaluate(collectElements as (arg: unknown) => SideBlocks, {
    listed: handles as unknown as Element[],
    min: MIN_BLOCK_PX,
    cap: MAX_BLOCKS,
  });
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
  // Links are not collected: the click-destination check covers where they lead.
  for (const el of (cfg.root ?? document).querySelectorAll<HTMLElement>("h1, h2, h3, h4, h5, h6, button, label")) {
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
 *   page: The design tab or the app page.
 *   regions: The screen map's regions; a region that matched nothing on this side names nothing (its
 *     absence never blocks the side's collection).
 *   side: Which selector names the listed regions.
 *   scope: The product area's selector (the map's `nav_scope`): only text inside it is collected, so a
 *     design's prototype controls outside it are never one-sided. It must match exactly one element;
 *     omitted, the whole page.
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
  return page.evaluate(collectTextElements as (arg: unknown) => SideTexts, {
    listed: listed as unknown as { name: string; el: Element }[],
    cap: MAX_TEXTS,
    maxLen: MAX_TEXT_LEN,
    root: root as Element | null,
  });
}

/**
 * Read the visible links, buttons and disclosure toggles (`summary`, listed as buttons) of the app page.
 * Runs inside the page, so it must not use anything from this module's scope. Nothing is clicked,
 * submitted or navigated: it only reads attributes and text.
 *
 * A link whose address differs from the page's own only by its fragment (a skip link) is a jump
 * inside the page: listed as a button (an action), with no route; a link to the page's own address
 * without a fragment is kept as a link (the current menu item). `javascript:` and `mailto:` links are
 * not listed. A label is normalised like the texts (lower case, digits removed, whitespace collapsed),
 * taken from the visible text, else `aria-label`; items are unique by label, kind and destination.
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
  // A <summary> is the toggle of a <details>: an action, never a destination.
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
      // A jump inside the same page is an action, not a destination: a button.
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
 * Read the app page's links and buttons without touching them.
 *
 * Args:
 *   page: The app page, already loaded.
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
 * Read where a design link to another address goes, without following it.
 *
 * Args:
 *   href: The link's `href` attribute, not a fragment.
 *   base: The design tab's own address, which a relative `href` resolves against.
 *
 * Returns:
 *   The lower-case host and the path with the query, or `null` when the address is not http(s), is on the design's
 *   own origin (a file of the export, which `readDesignFile` reads), or would fail the judge's host or path rule.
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
  // A very long query is dropped before the path is, as on the app page side.
  let path = url.pathname + url.search;
  if (path.length > 200) path = url.pathname;
  if (path.length > 200 || /[\s\x00-\x1f]/.test(path)) return null;
  return { host, path };
}

/**
 * Read a design link that opens another file of the export (DC-35).
 *
 * The map declares each screen's design file, so the judge can resolve a file link like a landing; the
 * collector's job is only to name the file. The name is the resolved path's final segment: the design tab sits
 * at the origin root, so `Tokens.dc.html` resolves to `/Tokens.dc.html` and the segment is the file name. A
 * multi-segment path (a link outside the canvas folder) is not a file name the map can declare, and a segment
 * that would fail the judge's file rule is never handed to it — both stay unrecorded, as before. The search is
 * dropped: the file is the path's segment.
 *
 * Args:
 *   href: The link's `href` attribute, as written.
 *   base: The page's URL, which relative hrefs resolve against.
 *
 * Returns:
 *   The plain file name, or `null` when the link is not http(s), is not on the design's own origin, or its
 *   segment is not a plain file name.
 */
export function readDesignFile(href: string, base: string): string | null {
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
  if (own === null || own === "null" || url.origin !== own) return null;
  if (url.pathname.includes("/", 1)) return null;
  const file = url.pathname.slice(1);
  // The plain-name shape mirrors the judge's _FILE rule (full Unicode Cc control class included), so the
  // collector never hands the judge a file item it would have to refuse.
  if (!/^[^\s\x00-\x1f\x7f-\x9f/]{1,200}$/.test(file)) return null;
  return file;
}

/**
 * Read the fingerprint until two reads one step apart agree, or the settle limit passes.
 *
 * A click's re-render can still be settling when the click returns; a poll
 * with a bounded window is the predecessor's proven way to read it. Runs on
 * the design tab only, where the design may animate between states.
 *
 * Args:
 *   page: The design tab.
 *   scope: The product area's selector.
 *
 * Returns:
 *   The fingerprint of the last read inside the settle window.
 */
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
 * Click each clickable item of the design once and record where it lands.
 *
 * The items are the visible `button`s, and the `a`s whose address is absent or a fragment, inside the product
 * area, unique by label (the first of a label stands for it). A visible `a` that goes to another address is read,
 * never clicked, and recorded with its host and path; one that opens another file of the export (DC-35) is read
 * as a file name, never clicked. A control that is disabled cannot move the design,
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
  const found: {
    index: number;
    label: string;
    kind: "link" | "button";
    disabled: boolean;
    host?: string;
    path?: string;
    file?: string;
  }[] = [];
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
    // A link to another address would open a tab the offline renderer does not route, so it is read, never clicked:
    // only an absolute http(s) address on another origin with a host and path the judge accepts is kept. A link on
    // the design's own origin is a file of the export (DC-35): read as its file name, never clicked either.
    let address: { host: string; path: string } | null = null;
    let file: string | null = null;
    if (info.isLink && info.href !== null && !info.href.startsWith("#")) {
      address = readDesignAddress(info.href, page.url());
      if (address === null) file = readDesignFile(info.href, page.url());
      if (address === null && file === null) continue;
    }
    const label = (info.text || info.aria || "").toLowerCase().replace(/[0-9]/g, "").replace(/\s+/g, " ").trim();
    if (!label || label.length > MAX_TEXT_LEN || seen.has(label)) continue;
    seen.add(label);
    if (found.length >= MAX_NAV_ITEMS) {
      truncated += 1;
      continue;
    }
    found.push({
      index,
      label,
      kind: info.isLink ? "link" : "button",
      disabled: info.disabled,
      ...(address ?? (file !== null ? { file } : {})),
    });
  }

  const items: DesignNavItem[] = [];
  for (const item of found) {
    if (item.host !== undefined && item.path !== undefined) {
      items.push({ label: item.label, kind: "link", host: item.host, path: item.path });
      continue;
    }
    if (item.file !== undefined) {
      items.push({ label: item.label, kind: "link", file: item.file });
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
    // Anything that goes wrong after a click (the design re-rendered its root, a restore timed out) is "no data",
    // not a stale map: only the first read, before any click, may blame the scope.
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

/**
 * Perform the steps that reach one state of a design page.
 *
 * The design is a prototype that opens on its first state. A screen map entry lists the moves that reach
 * another screen or state: pressing a menu button, or choosing a state in a menu. A move whose control
 * cannot be found exactly once fails the run naming the label (the design was refreshed and the map is
 * stale), never a finding about the app.
 *
 * Args:
 *   page: The design tab, just opened.
 *   steps: The moves, in order.
 *   ready: The screen's ready selector. It must be false before the steps run,
 *     or it could not tell this screen from the one the design opens on.
 *   options: `timeoutMs`, how long to wait for each control; `blocked`, the list
 *     {@link openPage} returned, so a runtime that failed to start because a
 *     request was refused names that request instead of blaming the map.
 *
 * Throws:
 *   Error: Naming the label when a control is missing or ambiguous (only
 *     visible controls count), naming the selector when `ready` is already
 *     visible before the first move, and naming the label when a select has
 *     no option with it. Any other browser error is passed on unchanged.
 */
export async function runScreenSteps(
  page: Page,
  steps: readonly DesignStep[],
  ready: string,
  options: { timeoutMs?: number; blocked?: readonly Refusal[] } = {},
): Promise<void> {
  const timeout = options.timeoutMs ?? WAIT_TIMEOUT_MS;
  const stale = 'The design may have been refreshed; update "state" in the screen map.';
  // The design's animations would keep its layout moving, so they are switched off before the layout is awaited.
  await page.addStyleTag({ content: "*,*::before,*::after{animation:none !important;transition:none !important}" });
  let beforeFirst = true;
  for (const step of steps) {
    const isClick = "click" in step;
    const label = isClick ? step.click : step.select;
    const what = `The design step ${isClick ? "click" : "select"} ${JSON.stringify(label)}`;
    // The control is looked up afresh each time (the design re-creates its menus on every state change), and only
    // visible ones count.
    const control = (isClick ? page.locator("button", { has: page.getByText(label, { exact: true }) }) : page.locator("select")).filter({
      visible: true,
    });
    // The runtime compiles in the browser, so the control is awaited before it is counted: a slow start must not
    // read as a stale label.
    try {
      await control.first().waitFor({ state: "visible", timeout });
    } catch (error) {
      const refused = options.blocked?.length ? ` Refused outside request(s): ${options.blocked.map((r) => r.url).join(", ")}.` : "";
      throw new Error(
        `${what} matches nothing: no visible ${isClick ? "button holds that exact text" : "select menu"}. ${stale}${refused} ${String(error)}`,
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
        throw new Error(`${what} found no option with that label in the select menu. ${stale} ${String(error)}`);
      }
    }
    // A click leaves the mouse over the control, and the design paints a hovered control in its hover colour;
    // moving away shows it at rest.
    await page.mouse.move(0, 0);
    await settleLayout(page);
  }
}

/**
 * Wait until the design screen has rendered, then hold it still.
 *
 * Waits for the screen's ready selector, checks every `prepare` selector (the design's own chrome to
 * remove from the layout) matches at least one element, switches CSS animations and transitions off,
 * hides the chrome, and waits until the layout is unchanged across two animation frames.
 *
 * Args:
 *   page: The design tab.
 *   ready: A selector that is visible once the design has rendered.
 *   options: `prepare`, the selectors to hide; `timeoutMs`, how long to wait for the ready selector;
 *     `blocked`, the list {@link openPage} returned, so a runtime that failed to start because a
 *     request was refused names that request instead of a bare timeout.
 *
 * Throws:
 *   Error: When the ready selector never appears, a prepare selector matches nothing (a stale map,
 *     like a stale region selector: it would leave the banner in the layout and shift every block),
 *     or the layout never settles.
 */
export async function waitScreenReady(
  page: Page,
  ready: string,
  options: { prepare?: readonly string[]; timeoutMs?: number; blocked?: readonly Refusal[] } = {},
): Promise<void> {
  const timeout = options.timeoutMs ?? WAIT_TIMEOUT_MS;
  try {
    await page.locator(ready).first().waitFor({ state: "visible", timeout });
  } catch (error) {
    const refused = options.blocked?.length ? ` Refused outside request(s): ${options.blocked.map((r) => `${r.url} (${r.reason})`).join(", ")}.` : "";
    throw new Error(
      `The design page never showed its ready selector ${JSON.stringify(ready)}; its runtime may have failed to start.${refused} ${String(error)}`,
    );
  }
  // A chrome selector that has gone stale would be ignored by the stylesheet and leave the banner in the
  // layout, shifting every block: fail loud, naming it, like a stale region selector does.
  for (const selector of options.prepare ?? []) {
    if ((await page.locator(selector).count()) === 0) {
      throw new Error(
        `The design's chrome selector ${JSON.stringify(selector)} matches nothing; the design may have been refreshed. Update "prepare" in the screen map.`,
      );
    }
  }
  const hidden = (options.prepare ?? []).map((selector) => `${selector}{display:none !important}`).join("\n");
  await page.addStyleTag({
    content: `*,*::before,*::after{animation:none !important;transition:none !important}\n${hidden}`,
  });
  await settleLayout(page);
}

/**
 * Wait until the app page's fonts have finished loading, bounded, or fail the screen.
 *
 * Args:
 *   page: The app page, already at the screen.
 *   route: The mapped route, for the message.
 *
 * Throws:
 *   Error: When the page never reaches `document.fonts.status === "loaded"`
 *     within the wait budget; it would be measured in fallback fonts.
 */
async function waitAppFonts(page: Page, route: string): Promise<void> {
  try {
    await page.waitForFunction(() => document.fonts.status === "loaded", undefined, { timeout: WAIT_TIMEOUT_MS });
  } catch (error) {
    throw new Error(`The app page at ${JSON.stringify(route)} never finished loading its fonts; it would be measured in fallback fonts. ${String(error)}`);
  }
}

/**
 * Measure one marked screen: the app page and the design page, at the same
 * viewport, under the same fixed clock and display settings.
 *
 * The app page is watched, never answered: its response must be healthy, it must
 * end on the mapped route (a redirect that only appends the folder's trailing
 * slash is the same page), it must show a `main` landmark, and its fonts must
 * finish loading. The design page runs through the offline renderer with the
 * screen's steps, ready wait, chrome hidden and fonts proven. Navigation is
 * collected last on both sides and is best effort: a click-through that cannot
 * be read reliably, and any non-GET request from the app page, leave the screen
 * without navigation data and a notice — never a failure. The design tokens are
 * read from the app page after everything else about it (DC-19), and are just
 * as unable to fail the screen.
 *
 * Args:
 *   browser: The browser to open both sides in.
 *   fontSource: The project's font source.
 *   plan: The measuring plan.
 *   screen: The marked screen to measure.
 *   onTokens: Receives the screen's token record, which is written apart from the measurement.
 *
 * Returns:
 *   The screen's record, in the judge's shape (M3c).
 *
 * Throws:
 *   Error: When either side cannot be measured; the message names the screen
 *     and the cause. No record is returned on a failure.
 */
export async function measureScreen(
  browser: Browser,
  fontSource: FontSource,
  plan: Plan,
  screen: PlanScreen,
  onTokens: (read: TokenRead) => void = () => undefined,
): Promise<MeasuredScreen> {
  const viewport = screen.viewport ?? plan.viewport;

  // --- the app side -----------------------------------------------------
  const appContext = await browser.newContext({
    ...DISPLAY_SETTINGS,
    viewport,
    ...(screen.storage_state ? { storageState: screen.storage_state } : {}),
  });
  try {
    const appPage = await appContext.newPage();
    // Any request that would change something means the check is no longer read-only: the
    // navigation is then withheld, never collected on a changed page.
    const nonGet: string[] = [];
    appPage.on("request", (request) => {
      if (request.method() !== "GET") nonGet.push(`${request.method()} ${request.url()}`);
    });
    // The same fixed clock the design side uses, so wall-clock text cannot differ between sides.
    await appPage.clock.setFixedTime(FROZEN_CLOCK);
    const response = await appPage.goto(plan.app_origin + screen.route, { timeout: WAIT_TIMEOUT_MS });
    // An error page or a redirect to one must never be measured as the screen the map names.
    if (!response || response.status() >= 400) {
      throw new Error(`${screen.route} answered ${response ? response.status() : "no response"}; the run cannot measure an unhealthy page.`);
    }
    const ended = new URL(appPage.url());
    const wanted = new URL(screen.route, plan.app_origin);
    // The page must end on the mapped route; the one accepted divergence is the sample
    // server's folder redirect (`/alpha` -> `/alpha/`), which is the same page.
    const sameRoute =
      ended.search === wanted.search &&
      (ended.pathname === wanted.pathname || ended.pathname === wanted.pathname + "/");
    if (!sameRoute) {
      throw new Error(
        `${screen.route} ended on ${ended.pathname}${ended.search} instead of ${wanted.pathname}${wanted.search}; ` +
          "a redirect to another page must never be measured as the screen the map names.",
      );
    }
    try {
      await appPage.getByRole("main").waitFor({ state: "visible", timeout: WAIT_TIMEOUT_MS });
    } catch (error) {
      throw new Error(`${screen.route} never showed a main landmark. ${String(error)}`);
    }
    await waitAppFonts(appPage, screen.route);
    // The picture shows the same settled state the regions are measured
    // on: it is taken now, before any measurement touches the page.
    const appPicture = captureName(plan.browser, screen, "app");
    await capture(appPage, "app", path.join(plan.out_dir, appPicture));
    const appRegions = await measureRegions(appPage, screen.regions, "app");
    const appBlocks = await collectBlocks(appPage, screen.regions, "app");
    const appTexts = await collectTexts(appPage, screen.regions, "app");
    const appNavigation = await collectPageNavigation(appPage);
    // Last on the app side: a slow or broken token read can disturb nothing measured before it.
    onTokens(await readTokens(browser, appPage, screen.tokens_css, { ...DISPLAY_SETTINGS, viewport }));

    // --- the design side --------------------------------------------------
    let manifest: RenderManifest;
    try {
      manifest = JSON.parse(readFileSync(screen.manifest, "utf-8")) as RenderManifest;
    } catch (error) {
      const message = String(error instanceof Error ? error.message : error);
      throw new Error(`the render manifest ${screen.manifest} could not be read: ${message}`);
    }
    const opened = await openPage(browser, manifest, fontSource, { ...DISPLAY_SETTINGS, viewport });
    try {
      const designPage = opened.page;
      // One path for the first arrival and every restore: the steps and the
      // ready wait run the same way, so a restore lands on the same screen.
      const reachScreen = async () => {
        if (screen.state?.length) await runScreenSteps(designPage, screen.state, screen.ready, { blocked: opened.blocked });
        await waitScreenReady(designPage, screen.ready, { prepare: screen.prepare, blocked: opened.blocked });
      };
      await reachScreen();
      await assertFontsLoaded(designPage, screen.fonts_required);
      // A font arriving can move text, so the layout is held still again before it is measured.
      await settleLayout(designPage);
      // DC-67 diagnostic: log actual rendered DOM structure
      const _domDiag = await designPage.evaluate(() => {
        const bodyDiv = document.querySelector('body > div');
        if (!bodyDiv) return 'body > div: NOT FOUND';
        const lines = [`body > div: id=${bodyDiv.id} tag=${bodyDiv.tagName} children=${bodyDiv.childElementCount}`];
        for (let i = 0; i < bodyDiv.childElementCount; i++) {
          const c1 = bodyDiv.children[i] as HTMLElement;
          lines.push(`  [${i}] ${c1.tagName} id="${c1.id}" children=${c1.childElementCount} style="${c1.style.cssText.slice(0,80)}"`);
          for (let j = 0; j < c1.childElementCount; j++) {
            const c2 = c1.children[j] as HTMLElement;
            lines.push(`    [${i}.${j}] ${c2.tagName} id="${c2.id}" children=${c2.childElementCount} style="${c2.style.cssText.slice(0,80)}"`);
          }
        }
        return lines.join('\n');
      });
      console.log('[DC-67 DOM]\n' + _domDiag);
      // The same rule as the app side: the picture is taken settled, before
      // the measurements, so it shows exactly what the numbers describe.
      const designPicture = captureName(plan.browser, screen, "design");
      await capture(designPage, "design", path.join(plan.out_dir, designPicture));
      const designRegions = await measureRegions(designPage, screen.regions, "design");
      const designBlocks = await collectBlocks(designPage, screen.regions, "design");
      const designTexts = await collectTexts(designPage, screen.regions, "design", screen.nav_scope);
      // Refusals arrive as the page runs, so the check comes after the last measurement.
      assertNoBlocked(opened.blocked);

      const record: MeasuredScreen = {
        title: screen.title,
        status: "measured",
        design: { regions: designRegions, ...designBlocks, texts: designTexts },
        app: { regions: appRegions, ...appBlocks, texts: appTexts },
        images: { design: designPicture, app: appPicture },
      };
      if (screen.state) record.state = screen.state;

      // --- where the clicks lead (best effort, both sides) -----------------
      if (screen.navigation !== false) {
        if (nonGet.length > 0) {
          noticeNavigation(screen, `the app page sent ${nonGet.join(", ")}`);
        } else {
          try {
            // The design may keep state in storage, so a restore clears it
            // and re-reaches the screen through the same steps and ready wait.
            const designNavigation = await collectDesignNavigation(designPage, {
              scope: screen.nav_scope,
              restore: async () => {
                await designPage.evaluate(() => window.localStorage.clear());
                await designPage.reload();
                await reachScreen();
              },
            });
            record.navigation = { design: designNavigation, app: appNavigation };
          } catch (error) {
            if (!(error instanceof NavigationUnavailable)) throw error;
            noticeNavigation(screen, (error as NavigationUnavailable).message);
          }
        }
      }
      return record;
    } finally {
      await opened.context.close();
    }
  } finally {
    await appContext.close();
  }
}

/**
 * Run the whole plan: measure every screen, then write the file, or fail
 * naming every failed screen and writing nothing.
 *
 * Screens are measured sequentially; each screen's failure is caught and
 * collected, so one run surfaces every stale selector at once. The files are
 * written only when every screen measured — a partial measurement must
 * never stand in for the result. The token records go to a file of their own,
 * `<browser>.tokens.json`, so the measurement record, and the size limit its
 * readers hold it to, stay as they were.
 *
 * Args:
 *   browser: The browser to open both sides of every screen in.
 *   plan: The measuring plan (its `out_dir` receives the file).
 *
 * Throws:
 *   Error: When any screen failed; the message names every failed screen
 *     (title, state, reason), one line each.
 */
export async function runPlan(browser: Browser, plan: Plan): Promise<void> {
  const fontSource = loadFontSource(plan.font_source);
  const screens: MeasuredScreen[] = [];
  const tokens: object[] = [];
  const failures: string[] = [];
  for (const screen of plan.screens) {
    try {
      let read: TokenRead = { status: "no_source" };
      screens.push(await measureScreen(browser, fontSource, plan, screen, (found) => (read = found)));
      tokens.push({ title: screen.title, ...(screen.state ? { state: screen.state } : {}), ...(read as TokenRead) });
    } catch (error) {
      // One line per failed screen: the aggregation is what a person fixes.
      const message = String(error instanceof Error ? error.message : error).split("\n")[0];
      failures.push(`${screenAddress(screen)}: ${message}`);
    }
  }
  if (failures.length > 0) {
    throw new Error(
      `No measurement file was written; ${failures.length} of ${plan.screens.length} screens failed:\n  ${failures.join("\n  ")}`,
    );
  }
  mkdirSync(plan.out_dir, { recursive: true });
  writeFileSync(
    path.join(plan.out_dir, `${plan.browser}.measure.json`),
    JSON.stringify({ schema: 2, project: plan.browser, screens }, null, 2) + "\n",
  );
  writeFileSync(
    path.join(plan.out_dir, `${plan.browser}.tokens.json`),
    JSON.stringify({ schema: 1, project: plan.browser, screens: tokens }) + "\n",
  );
}
