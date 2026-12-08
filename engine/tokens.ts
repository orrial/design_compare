import type { Browser, BrowserContextOptions, Page } from "@playwright/test";

/**
 * The token reader (DC-19, M5): what a design export's token block
 * declares, and what a live page actually uses, both as the browser
 * computes them. Applying each token on a blank page and reading it back
 * gives the same serialisation as a page's computed styles, so the judge
 * compares strings and no second CSS parser exists. Nothing here judges:
 * whether a value is drift is `engine/tokens.py`'s call.
 *
 * Both inputs are the pull request's own (the block from its checkout,
 * the page from its app), so every walk, list and string is bounded and
 * no failure here may fail a screen: it becomes a stated reason. The
 * bounds the judge also relies on are pinned equal to its own by a
 * contract test.
 */

/** The longest token block that is read. */
export const MAX_TOKEN_CSS = 100_000;
/** The most values one source list keeps; a longer list is named in `over_limit`. */
export const MAX_TOKEN_SOURCE = 500;
/** The most elements one page walk reads. */
export const MAX_TOKEN_ELEMENTS = 20_000;
/** The most distinct colour entries, and distinct text entries, one screen keeps. */
export const MAX_TOKEN_ENTRIES = 200;
/** The longest value, family, size, weight or line height written. */
export const MAX_TOKEN_TEXT = 80;
/** The longest element description written. */
export const MAX_TOKEN_EXAMPLE = 60;
/** How long reading one screen's tokens may take. */
export const TOKEN_TIME_BUDGET_MS = 15_000;
/** The most one screen's record may weigh as JSON: far above what the other bounds allow a real page. */
export const MAX_TOKEN_RECORD = 4_000_000;

/** One text style: the four things a `font` shorthand fixes that the check compares. */
export interface TextStyle {
  family: string;
  size: string;
  weight: string;
  line_height: string;
}

/** What a token block declares, resolved. `over_limit` names the kinds whose list was cut. */
export interface TokenSource {
  colours: string[];
  families: string[];
  text_styles: TextStyle[];
  over_limit: string[];
}

/** One distinct colour a page uses. */
export interface ColourUse {
  property: "text" | "background" | "border";
  value: string;
  count: number;
  example: string;
}

/** One distinct text style a page uses. */
export interface TextUse extends TextStyle {
  count: number;
  example: string;
}

/** What a page uses, with what the bounds dropped. */
export interface PageStyles {
  colours: ColourUse[];
  texts: TextUse[];
  /** Distinct values the entry bounds dropped. */
  values_left_out: number;
  /** Elements past the walk bound, never read. */
  elements_left_out: number;
}

/** One screen's token record, as the judge reads it. */
export type TokenRead =
  | ({ status: "read"; source: TokenSource } & PageStyles)
  | { status: "no_source" }
  | { status: "unavailable"; reason: "reader_failed" | "block_too_large" };

/**
 * Apply every custom property of the document to a probe element and
 * classify it by what the browser accepts it as. Runs inside the page, so
 * it must not use anything from this module's scope.
 *
 * Values are classified by what they are, never by name. A family is the
 * one heuristic, because almost any word is a legal family: a value counts
 * when it holds a quoted name, a comma or a generic keyword.
 *
 * Args:
 *   cfg: `cap`, the most values a list keeps; `maxLen`, the longest string written.
 *
 * Returns:
 *   The resolved lists, sorted, and the kinds whose list was cut.
 */
function classifyTokens(cfg: { cap: number; maxLen: number }): TokenSource {
  const wide = new Set(["inherit", "initial", "unset", "revert", "revert-layer"]);
  const systemFonts = new Set(["caption", "icon", "menu", "message-box", "small-caption", "status-bar"]);
  const generic =
    /(^|,)\s*(serif|sans-serif|monospace|cursive|fantasy|system-ui|ui-serif|ui-sans-serif|ui-monospace|ui-rounded|math|emoji|fangsong)\s*(,|$)/i;
  // A cut through a character outside the basic plane leaves half of it, which is replaced.
  const cut = (text: string) => text.slice(0, cfg.maxLen).replace(/\p{Surrogate}/gu, "\uFFFD");
  const firstFamily = (list: string): string => {
    const text = list.trim();
    const quoted = /^(["'])((?:\\.|(?!\1)[^\\])*)\1/.exec(text);
    return cut(quoted ? quoted[2].replace(/\\(.)/g, "$1") : text.split(",")[0].trim());
  };

  const colours = new Set<string>();
  const families = new Set<string>();
  const styles = new Map<string, TextStyle>();
  const root = getComputedStyle(document.documentElement);
  const probe = document.body.appendChild(document.createElement("div"));
  for (const name of Array.from(root)) {
    if (!name.startsWith("--")) continue;
    // The computed value has every `var()` already substituted; an unresolved one is empty.
    const raw = root.getPropertyValue(name).trim();
    const word = raw.toLowerCase();
    if (!raw || wide.has(word)) continue;
    probe.removeAttribute("style");
    if (CSS.supports("color", raw)) {
      if (word === "transparent" || word === "currentcolor") continue;
      probe.style.color = raw;
      colours.add(cut(getComputedStyle(probe).color));
    } else if (CSS.supports("font", raw)) {
      if (systemFonts.has(word)) continue;
      probe.style.font = raw;
      const style = getComputedStyle(probe);
      const found: TextStyle = {
        family: firstFamily(style.fontFamily),
        size: cut(style.fontSize),
        weight: cut(style.fontWeight),
        line_height: cut(style.lineHeight),
      };
      styles.set(JSON.stringify(found), found);
      families.add(found.family);
    } else if (CSS.supports("font-family", raw) && (/["',]/.test(raw) || generic.test(raw))) {
      probe.style.fontFamily = raw;
      families.add(firstFamily(getComputedStyle(probe).fontFamily));
    }
  }
  probe.remove();

  // Sorted, so the same block always gives the same record.
  const ordered = [...styles.keys()].sort().map((key) => styles.get(key) as TextStyle);
  const over: string[] = [];
  if (colours.size > cfg.cap) over.push("colours");
  // Families come partly from the text styles, so a cut style list leaves the families partial too.
  if (families.size > cfg.cap || ordered.length > cfg.cap) over.push("font_families");
  if (ordered.length > cfg.cap) over.push("text_styles");
  return {
    colours: [...colours].sort().slice(0, cfg.cap),
    families: [...families].sort().slice(0, cfg.cap),
    text_styles: ordered.slice(0, cfg.cap),
    over_limit: over,
  };
}

/**
 * Read every visible HTML element's colours and fonts. Runs inside the
 * page, so it must not use anything from this module's scope. It only
 * reads.
 *
 * Visibility is judged for people, not for pictures: content inside an
 * inner scrolling area counts. The deadline is checked against
 * `performance.now()`, which keeps moving while the measured page's wall
 * clock is frozen.
 *
 * Args:
 *   cfg: `elements`, the most elements walked; `entries`, the most distinct
 *     entries per list; `maxLen` and `maxExample`, the longest strings
 *     written; `budgetMs`, the walk's time budget.
 *
 * Returns:
 *   The distinct values in document order with counts and first examples.
 *
 * Throws:
 *   Error: When the walk overruns its time budget.
 */
function walkStyles(cfg: {
  elements: number;
  entries: number;
  maxLen: number;
  maxExample: number;
  budgetMs: number;
}): PageStyles {
  const started = performance.now();
  // A cut through a character outside the basic plane leaves half of it, which is replaced.
  const whole = (text: string, length: number) => text.slice(0, length).replace(/\p{Surrogate}/gu, "\uFFFD");
  const cut = (text: string) => whole(text, cfg.maxLen);
  // A form's field names shadow its own properties (a field named `id` or `tagName` is common),
  // so everything is read through the prototypes.
  const getter = (proto: object, name: string) => {
    const get = Object.getOwnPropertyDescriptor(proto, name)?.get as () => unknown;
    return <T>(node: Node) => get.call(node) as T;
  };
  const tagName = getter(Element.prototype, "tagName");
  const namespace = getter(Element.prototype, "namespaceURI");
  const children = getter(Node.prototype, "childNodes");
  const parentOf = getter(Node.prototype, "parentElement");
  const scrollTop = getter(Element.prototype, "scrollTop");
  const scrollLeft = getter(Element.prototype, "scrollLeft");
  const attribute = (el: Element, name: string) => Element.prototype.getAttribute.call(el, name) ?? "";
  // Alpha zero in any notation: nothing is painted, so nothing is a colour used.
  const clear = (value: string) =>
    value === "transparent" || /^rgba\([^)]*,\s*0(\.0+)?\)$/.test(value) || /\/\s*0(\.0+)?%?\s*\)$/.test(value);
  const firstFamily = (list: string): string => {
    const text = list.trim();
    const quoted = /^(["'])((?:\\.|(?!\1)[^\\])*)\1/.exec(text);
    return cut(quoted ? quoted[2].replace(/\\(.)/g, "$1") : text.split(",")[0].trim());
  };
  const describe = (el: Element): string => {
    const tag = tagName<string>(el).toLowerCase();
    const id = attribute(el, "id");
    const classes = attribute(el, "class").split(/\s+/).filter(Boolean).slice(0, 2);
    const name = id ? `#${id}` : classes.map((item) => `.${item}`).join("");
    return whole(tag + name, cfg.maxExample);
  };
  const shown = (el: Element) =>
    Element.prototype.checkVisibility.call(el, {
      checkOpacity: true,
      checkVisibilityCSS: true,
      opacityProperty: true,
      visibilityProperty: true,
    } as never);
  // Content scrolled out of view inside a scrolling area is still there to be scrolled to.
  const scrolledAway = (el: Element): boolean => {
    for (let at = parentOf<Element | null>(el); at && at !== document.body && at !== document.documentElement; at = parentOf(at)) {
      if (scrollTop<number>(at) !== 0 || scrollLeft<number>(at) !== 0) return true;
    }
    return false;
  };
  const unreadInputs = new Set(["hidden", "checkbox", "radio", "range", "color", "file", "image"]);
  const holdsText = (el: Element): boolean => {
    const tag = tagName<string>(el);
    if (tag === "TEXTAREA" || tag === "SELECT") return true;
    if (tag === "INPUT") return !unreadInputs.has((el as HTMLInputElement).type);
    return Array.from(children<NodeList>(el)).some((node) => node.nodeType === Node.TEXT_NODE && !!node.textContent?.trim());
  };

  const colours = new Map<string, ColourUse>();
  const texts = new Map<string, TextUse>();
  const dropped = new Set<string>();
  const add = <T extends { count: number }>(into: Map<string, T>, key: string, make: () => T) => {
    const found = into.get(key);
    if (found) found.count += 1;
    else if (into.size < cfg.entries) into.set(key, make());
    else dropped.add(key);
  };

  const all = document.querySelectorAll("*");
  const limit = Math.min(all.length, cfg.elements);
  for (let index = 0; index < limit; index += 1) {
    if (performance.now() - started >= cfg.budgetMs) throw new Error("the token walk overran its time budget");
    const el = all[index];
    if (namespace(el) !== "http://www.w3.org/1999/xhtml") continue;
    const style = getComputedStyle(el);
    if (style.visibility !== "visible") continue;
    // A `display: contents` element has no box: it shows when its nearest boxed ancestor does.
    const boxless = style.display === "contents";
    if (boxless) {
      let parent = parentOf<Element | null>(el);
      while (parent && getComputedStyle(parent).display === "contents") parent = parentOf(parent);
      if (!parent || !shown(parent)) continue;
    } else {
      if (!shown(el)) continue;
      const rect = Element.prototype.getBoundingClientRect.call(el);
      if (rect.width <= 1 && rect.height <= 1) continue;
      if ((rect.right + window.scrollX <= 0 || rect.bottom + window.scrollY <= 0) && !scrolledAway(el)) continue;
    }

    // One element counts once for each distinct value, however many sides carry it.
    const used: [ColourUse["property"], string][] = [];
    const text = holdsText(el);
    if (text && !clear(style.color)) used.push(["text", style.color]);
    if (!boxless) {
      if (!clear(style.backgroundColor)) used.push(["background", style.backgroundColor]);
      const sides = style as unknown as Record<string, string>;
      const borders = new Set<string>();
      for (const side of ["Top", "Right", "Bottom", "Left"]) {
        const drawn = parseFloat(sides[`border${side}Width`]) > 0 && !["none", "hidden"].includes(sides[`border${side}Style`]);
        if (drawn && !clear(sides[`border${side}Color`])) borders.add(sides[`border${side}Color`]);
      }
      for (const value of borders) used.push(["border", value]);
    }
    for (const [property, value] of used) {
      add(colours, `${property} ${cut(value)}`, () => ({ property, value: cut(value), count: 1, example: describe(el) }));
    }
    if (text) {
      const found: TextStyle = {
        family: firstFamily(style.fontFamily),
        size: cut(style.fontSize),
        weight: cut(style.fontWeight),
        line_height: cut(style.lineHeight),
      };
      add(texts, JSON.stringify(found), () => ({ ...found, count: 1, example: describe(el) }));
    }
  }
  return {
    colours: [...colours.values()],
    texts: [...texts.values()],
    values_left_out: dropped.size,
    elements_left_out: all.length - limit,
  };
}

/**
 * Resolve a token block on a blank page of its own.
 *
 * The block is set as a stylesheet's text, never as markup, on a page with
 * JavaScript off and every request refused, so nothing in it can run or
 * reach out.
 *
 * Args:
 *   browser: The browser to open the blank page in.
 *   css: The block's inner text.
 *   settings: The screen's viewport and display settings.
 *
 * Returns:
 *   The resolved source.
 */
export async function resolveTokenSource(browser: Browser, css: string, settings: BrowserContextOptions): Promise<TokenSource> {
  const context = await browser.newContext({ ...settings, javaScriptEnabled: false });
  try {
    await context.route("**/*", (route) => route.abort());
    const page = await context.newPage();
    await page.evaluate((text) => {
      const sheet = document.createElement("style");
      sheet.textContent = text;
      document.head.appendChild(sheet);
    }, css);
    return await page.evaluate(classifyTokens, { cap: MAX_TOKEN_SOURCE, maxLen: MAX_TOKEN_TEXT });
  } finally {
    await context.close();
  }
}

/**
 * Read what a page uses.
 *
 * Args:
 *   page: The settled page; it is not changed.
 *   budgetMs: The walk's time budget.
 *
 * Returns:
 *   The distinct colours and text styles, bounded.
 */
export async function readPageStyles(page: Page, budgetMs: number): Promise<PageStyles> {
  return page.evaluate(walkStyles, {
    elements: MAX_TOKEN_ELEMENTS,
    entries: MAX_TOKEN_ENTRIES,
    maxLen: MAX_TOKEN_TEXT,
    maxExample: MAX_TOKEN_EXAMPLE,
    budgetMs,
  });
}

/**
 * Read one screen's token record; never throws.
 *
 * The check is advisory, so a script error or an overrun becomes the
 * screen's reason and the screen is still measured. The deadline is held
 * twice: inside the walk, and from outside for a page that never yields.
 *
 * Args:
 *   browser: The browser to resolve the block in.
 *   page: The measured app page.
 *   css: The canvas's token block, or `undefined` when it has none.
 *   settings: The screen's viewport and display settings.
 *   options: `budgetMs`, the time budget.
 *
 * Returns:
 *   The record: read, no source, or unavailable with its reason code.
 */
export async function readTokens(
  browser: Browser,
  page: Page,
  css: string | undefined,
  settings: BrowserContextOptions,
  options: { budgetMs?: number } = {},
): Promise<TokenRead> {
  if (css === undefined) return { status: "no_source" };
  if (css.length > MAX_TOKEN_CSS) return { status: "unavailable", reason: "block_too_large" };
  const budgetMs = options.budgetMs ?? TOKEN_TIME_BUDGET_MS;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let abandoned = false;
  try {
    const work = (async (): Promise<TokenRead> => {
      const source = await resolveTokenSource(browser, css, settings);
      // Past the deadline the run has moved on; the page must not be walked under it.
      if (abandoned) throw new Error("the token read was given up on");
      const found = await readPageStyles(page, budgetMs);
      // The walk ran among the page's own scripts: keep only the named parts, and hold their size.
      const read: TokenRead = {
        status: "read",
        source,
        colours: found.colours,
        texts: found.texts,
        values_left_out: found.values_left_out,
        elements_left_out: found.elements_left_out,
      };
      if (JSON.stringify(read).length > MAX_TOKEN_RECORD) throw new Error("the token record is larger than its bounds allow");
      return read;
    })();
    // The abandoned read may still fail later; that must not become an unhandled rejection.
    work.catch(() => undefined);
    const overrun = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new Error("the token read overran its time budget")), budgetMs);
    });
    return await Promise.race([work, overrun]);
  } catch (error) {
    console.log(`tokens not read: ${String(error instanceof Error ? error.message : error).split("\n")[0]}`);
    return { status: "unavailable", reason: "reader_failed" };
  } finally {
    abandoned = true;
    clearTimeout(timer);
  }
}
