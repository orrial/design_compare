import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { chromium, expect, test } from "@playwright/test";
import type { Browser, BrowserContextOptions, Page } from "@playwright/test";
import {
  MAX_TOKEN_CSS,
  MAX_TOKEN_ELEMENTS,
  MAX_TOKEN_ENTRIES,
  MAX_TOKEN_EXAMPLE,
  MAX_TOKEN_RECORD,
  MAX_TOKEN_SOURCE,
  MAX_TOKEN_TEXT,
  readPageStyles,
  readTokens,
  resolveTokenSource,
} from "./tokens";

/**
 * The token reader's browser suite (DC-19, M5): what `engine/tokens.ts`
 * takes from a design export's token block and from a live page. Nothing
 * here judges — whether a value is drift is `engine/tokens.py`'s call.
 * Every token name below is invented on purpose: the reader classifies by
 * value, never by name.
 */

/** The display settings a screen is measured with. */
const SETTINGS: BrowserContextOptions = { viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 };

/** A budget no healthy read comes near. */
const AMPLE = 30_000;

test.describe("tokens", () => {
  let browser: Browser;
  let page: Page;

  test.beforeAll(async () => {
    browser = await chromium.launch();
  });

  test.afterAll(async () => {
    await browser?.close();
  });

  test.beforeEach(async () => {
    page = await browser.newPage(SETTINGS);
  });

  test.afterEach(async () => {
    await page.close();
  });

  test("the source holds colours, families and text styles, classified by value", async () => {
    const source = await resolveTokenSource(
      browser,
      `@layer{:root{
        --zq-one:#F4F4F4; --zq-two:rgba(0,0,0,.1); --zq-three: var(--zq-base); --zq-base: hsl(220 13% 8%);
        --zq-gap: 8px; --zq-shadow: 0 1px 2px rgba(0,0,0,.2); --zq-ease: ease-in; --zq-missing: var(--nowhere);
        --zq-clear: transparent; --zq-inherit: inherit; --zq-sys: caption;
        --zq-face: "Zed Sans", system-ui, sans-serif; --zq-code: ui-monospace, monospace;
        --zq-body: 400 14px/20px var(--zq-face); --zq-head: 600 20px/1.4 "Zed Serif", serif;
      }}`,
      SETTINGS,
    );
    expect(source.colours).toEqual(["rgb(18, 20, 23)", "rgb(244, 244, 244)", "rgba(0, 0, 0, 0.1)"]);
    expect(source.families).toEqual(["Zed Sans", "Zed Serif", "ui-monospace"]);
    expect(source.text_styles).toEqual([
      { family: "Zed Sans", size: "14px", weight: "400", line_height: "20px" },
      { family: "Zed Serif", size: "20px", weight: "600", line_height: "28px" },
    ]);
    expect(source.over_limit).toEqual([]);
  });

  test("a hostile block runs no script and makes no request", async () => {
    const hits: string[] = [];
    const server = createServer((request, response) => {
      hits.push(request.url ?? "");
      response.end("");
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    try {
      const source = await resolveTokenSource(
        browser,
        `@import url(${origin}/import.css); :root{--zq:#010203} body{background:url(${origin}/bg.png)}` +
          `</STYLE><script>fetch("${origin}/script")</script><img src="${origin}/img">`,
        SETTINGS,
      );
      expect(source.colours).toContain("rgb(1, 2, 3)");
      expect(hits).toEqual([]);
    } finally {
      server.close();
    }
  });

  test("a list over its bound is named, and a cut text-style list marks families too", async () => {
    const colours = Array.from({ length: MAX_TOKEN_SOURCE + 1 }, (_, i) => `--c${i}: rgb(${i % 256}, ${Math.floor(i / 256)}, 7);`);
    const first = await resolveTokenSource(browser, `:root{${colours.join("")}}`, SETTINGS);
    expect(first.colours).toHaveLength(MAX_TOKEN_SOURCE);
    expect(first.over_limit).toEqual(["colours"]);

    const styles = Array.from({ length: MAX_TOKEN_SOURCE + 1 }, (_, i) => `--s${i}: 400 ${i + 1}px/2 serif;`);
    const second = await resolveTokenSource(browser, `:root{${styles.join("")}}`, SETTINGS);
    expect(second.over_limit).toEqual(["font_families", "text_styles"]);
  });

  test("text, background and border colours and text styles are read with counts and examples", async () => {
    await page.setContent(
      '<body style="margin:0;font:400 14px/20px \'Zed Sans\', serif">'
        + '<p id="a" class="x y z" style="color: rgb(1, 2, 3); margin: 0">one</p>'
        + '<p style="color: rgb(1, 2, 3); margin: 0">two</p>'
        + '<div style="background: rgb(4, 5, 6); border: 2px solid rgb(7, 8, 9); height: 20px"></div>'
        + "</body>",
    );
    const read = await readPageStyles(page, AMPLE);
    expect(read.colours).toEqual([
      { property: "text", value: "rgb(1, 2, 3)", count: 2, example: "p#a" },
      { property: "background", value: "rgb(4, 5, 6)", count: 1, example: "div" },
      { property: "border", value: "rgb(7, 8, 9)", count: 1, example: "div" },
    ]);
    expect(read.texts).toEqual([
      { family: "Zed Sans", size: "14px", weight: "400", line_height: "20px", count: 2, example: "p#a" },
    ]);
    expect(read.values_left_out).toBe(0);
    expect(read.elements_left_out).toBe(0);
  });

  test("the whole page is read: inner scrollers, buttons, display contents, modern colour notations", async () => {
    await page.setContent(
      "<body style=\"margin:0\">"
        + '<div style="height: 100px; overflow: auto"><div style="height: 2000px"></div>'
        + '<p style="color: rgb(11, 0, 0)">far below the fold</p></div>'
        + '<input type="submit" value="Go" style="color: rgb(12, 0, 0)">'
        + '<span style="display: contents; color: rgb(13, 0, 0); background: rgb(99, 0, 0)">boxless</span>'
        + '<div style="background: oklch(0.62 0.1 250); width: 50px; height: 50px"></div>'
        + "</body>",
    );
    const read = await readPageStyles(page, AMPLE);
    const text = read.colours.filter((use) => use.property === "text").map((use) => use.value);
    expect(text).toEqual(expect.arrayContaining(["rgb(11, 0, 0)", "rgb(12, 0, 0)", "rgb(13, 0, 0)"]));
    const backgrounds = read.colours.filter((use) => use.property === "background").map((use) => use.value);
    expect(backgrounds).toContain("oklch(0.62 0.1 250)");
    expect(backgrounds).not.toContain("rgb(99, 0, 0)");
  });

  test("what nobody sees is not read, and reading changes nothing", async () => {
    await page.setContent(
      "<body style=\"margin:0\">"
        + '<p style="display: none; color: rgb(21, 0, 0)">gone</p>'
        + '<p style="visibility: hidden; color: rgb(22, 0, 0)">hidden</p>'
        + '<div style="opacity: 0"><p style="color: rgb(23, 0, 0)">faded by its parent</p></div>'
        + '<p style="color: transparent">gradient text</p>'
        + '<p style="color: rgb(0 0 0 / 0)">clear in another notation</p>'
        + '<div style="border: 0 solid rgb(24, 0, 0); height: 20px"></div>'
        + '<div style="border: 2px none rgb(25, 0, 0); height: 20px"></div>'
        + '<svg width="40" height="40"><text y="20" style="color: rgb(26, 0, 0)">svg</text></svg>'
        + '<span style="position: absolute; width: 1px; height: 1px; overflow: hidden; color: rgb(27, 0, 0)">reader only</span>'
        + '<p style="position: absolute; left: -9999px; color: rgb(28, 0, 0)">off left</p>'
        + '<input type="hidden" value="x" style="color: rgb(29, 0, 0)">'
        + "</body>",
    );
    const before = await page.content();
    const read = await readPageStyles(page, AMPLE);
    expect(read.colours.filter((use) => /^rgb\(2\d, 0, 0\)$/.test(use.value))).toEqual([]);
    expect(read.colours.filter((use) => /\/ 0\)|, 0\)$/.test(use.value) && use.value.startsWith("rgba"))).toEqual([]);
    // See-through text can still be seen (gradient lettering), so its font counts though its colour does not.
    expect(read.texts.map((use) => use.count)).toEqual([2]);
    expect(await page.content()).toBe(before);
  });

  test("entries, strings and examples are bounded, and what was dropped is counted", async () => {
    const many = Array.from(
      { length: MAX_TOKEN_ENTRIES + 50 },
      (_, i) => `<p style="color: rgb(${i % 256}, ${Math.floor(i / 256)}, 90); margin: 0">x</p>`,
    ).join("");
    const longName = "N".repeat(300);
    await page.setContent(`<body style="margin:0; font-family: '${longName}'"><p id="${longName}">y</p>${many}</body>`);
    const read = await readPageStyles(page, AMPLE);
    expect(read.colours).toHaveLength(MAX_TOKEN_ENTRIES);
    // 250 distinct paragraph colours plus the first paragraph's default black.
    expect(read.values_left_out).toBe(51);
    expect(read.texts[0].family).toHaveLength(MAX_TOKEN_TEXT);
    expect(read.colours[0].example).toHaveLength(MAX_TOKEN_EXAMPLE);
  });

  test("the in-page timer moves while the page's clock is frozen", async () => {
    await page.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
    await page.setContent("<p>x</p>");
    const elapsed = await page.evaluate(() => {
      const start = performance.now();
      let sink = 0;
      for (let i = 0; i < 5_000_000; i += 1) sink += i % 3;
      return sink > 0 ? performance.now() - start : -1;
    });
    expect(elapsed).toBeGreaterThan(0);
  });

  test("no block means no source; an oversized block is not read", async () => {
    await page.setContent("<p>x</p>");
    expect(await readTokens(browser, page, undefined, SETTINGS)).toEqual({ status: "no_source" });
    expect(await readTokens(browser, page, " ".repeat(MAX_TOKEN_CSS + 1), SETTINGS)).toEqual({
      status: "unavailable",
      reason: "block_too_large",
    });
  });

  test("a healthy read carries the source and the page's styles", async () => {
    await page.setContent('<p style="color: rgb(1, 2, 3)">x</p>');
    const read = await readTokens(browser, page, ":root{--zq: rgb(1, 2, 3)}", SETTINGS);
    expect(read.status).toBe("read");
    if (read.status !== "read") return;
    expect(read.source.colours).toEqual(["rgb(1, 2, 3)"]);
    expect(read.colours.map((use) => use.value)).toContain("rgb(1, 2, 3)");
  });

  test("controls that show no text are not read for it; empty text fields are; the page's own root counts", async () => {
    const unread = ["checkbox", "radio", "range", "color", "file", "image"];
    await page.setContent(
      '<html style="background: rgb(65, 0, 0)"><body style="margin:0; background: rgb(60, 0, 0)">'
        + unread.map((type) => `<input type="${type}" style="color: rgb(61, 0, 0)">`).join("")
        + '<textarea style="color: rgb(62, 0, 0)"></textarea>'
        + '<select style="color: rgb(63, 0, 0)"></select>'
        + '<p style="color: oklch(0.5 0.1 200 / 0); background: color(srgb 0 0 0 / 0)">clear in newer notations</p>'
        + '<div style="opacity: 0"><span style="display: contents; color: rgb(64, 0, 0)">faded boxless</span></div>'
        + "</body></html>",
    );
    const read = await readPageStyles(page, AMPLE);
    const text = read.colours.filter((use) => use.property === "text").map((use) => use.value);
    expect(text).toEqual(expect.arrayContaining(["rgb(62, 0, 0)", "rgb(63, 0, 0)"]));
    expect(text).not.toContain("rgb(61, 0, 0)");
    expect(text).not.toContain("rgb(64, 0, 0)");
    expect(read.colours.filter((use) => /\/ 0\)/.test(use.value))).toEqual([]);
    expect(read.colours).toEqual(
      expect.arrayContaining([
        { property: "background", value: "rgb(65, 0, 0)", count: 1, example: "html" },
        { property: "background", value: "rgb(60, 0, 0)", count: 1, example: "body" },
      ]),
    );
  });

  test("content scrolled out of view inside a scrolling area is still read", async () => {
    await page.setContent(
      '<body style="margin:0">'
        + '<div id="down" style="height: 100px; overflow: auto"><p style="color: rgb(42, 0, 0); margin: 0">scrolled up</p><div style="height: 2000px"></div></div>'
        + '<div id="across" style="width: 100px; overflow: auto; white-space: nowrap"><span style="color: rgb(43, 0, 0)">scrolled left</span><span style="display: inline-block; width: 2000px"></span></div>'
        + "</body>",
    );
    await page.evaluate(() => {
      (document.getElementById("down") as HTMLElement).scrollTop = 1_500;
      (document.getElementById("across") as HTMLElement).scrollLeft = 1_500;
    });
    const read = await readPageStyles(page, AMPLE);
    expect(read.colours.map((use) => use.value)).toEqual(expect.arrayContaining(["rgb(42, 0, 0)", "rgb(43, 0, 0)"]));
  });

  test("a form whose field names shadow element properties is read like any other element", async () => {
    const names = ["id", "tagName", "namespaceURI", "childNodes", "parentElement", "getAttribute", "checkVisibility", "getBoundingClientRect"];
    await page.setContent(
      '<form class="signup" style="color: rgb(44, 0, 0)">label'
        + names.map((name) => `<input type="hidden" name="${name}">`).join("")
        + "</form>",
    );
    const read = await readPageStyles(page, AMPLE);
    expect(read.colours).toContainEqual({ property: "text", value: "rgb(44, 0, 0)", count: 1, example: "form.signup" });
  });

  test("a cut never leaves half a character behind", async () => {
    await page.setContent(`<p id="${"a".repeat(MAX_TOKEN_EXAMPLE - 3)}\u{1F600}" style="font-family: '${"N".repeat(MAX_TOKEN_TEXT - 1)}\u{1F600}'">x</p>`);
    const read = await readPageStyles(page, AMPLE);
    const written = [...read.colours.map((use) => use.example), ...read.texts.flatMap((use) => [use.example, use.family])];
    for (const value of written) expect(value).not.toMatch(/\p{Surrogate}/u);
  });

  test("elements past the walk bound and text styles past the entry bound are counted", async () => {
    const sizes = Array.from({ length: MAX_TOKEN_ENTRIES + 50 }, (_, i) => `<p style="font-size: ${10 + i}px">x</p>`).join("");
    await page.setContent(sizes);
    const styled = await readPageStyles(page, AMPLE);
    expect(styled.texts).toHaveLength(MAX_TOKEN_ENTRIES);
    expect(styled.values_left_out).toBe(50);

    const total = await page.evaluate((extra) => {
      document.body.innerHTML = "<i></i>".repeat(extra);
      return document.querySelectorAll("*").length;
    }, MAX_TOKEN_ELEMENTS);
    expect(total).toBeGreaterThan(MAX_TOKEN_ELEMENTS);
    expect((await readPageStyles(page, AMPLE)).elements_left_out).toBe(total - MAX_TOKEN_ELEMENTS);
  });

  test("the walk's own deadline holds while the page's clock is frozen", async () => {
    await page.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
    await page.setContent("<p>a</p><p>b</p>");
    await page.evaluate(() => {
      const real = window.getComputedStyle.bind(window);
      window.getComputedStyle = (element: Element) => {
        const until = performance.now() + 30;
        while (performance.now() < until) {
          /* slow */
        }
        return real(element);
      };
    });
    await expect(readPageStyles(page, 10)).rejects.toThrow(/time budget/);
  });

  test("the block is applied at the screen's own size", async () => {
    const css = "@media (max-width: 500px) { :root { --zq: rgb(9, 9, 9) } }";
    expect((await resolveTokenSource(browser, css, SETTINGS)).colours).toEqual([]);
    const narrow = await resolveTokenSource(browser, css, { ...SETTINGS, viewport: { width: 400, height: 600 } });
    expect(narrow.colours).toEqual(["rgb(9, 9, 9)"]);
  });

  test("a read that was given up on starts nothing further on the page", async () => {
    await page.setContent("<p>x</p>");
    await page.evaluate(() => {
      const real = document.querySelectorAll.bind(document);
      document.querySelectorAll = ((selector: string) => {
        (window as unknown as { walked: boolean }).walked = true;
        return real(selector);
      }) as typeof document.querySelectorAll;
    });
    // A browser that is slow to open the blank page, so the deadline passes first.
    let finished: () => void = () => undefined;
    const blankPageClosed = new Promise<void>((resolve) => (finished = resolve));
    const slow = {
      newContext: async (options: BrowserContextOptions) => {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const context = await browser.newContext(options);
        context.on("close", () => finished());
        return context;
      },
    } as unknown as Browser;
    expect(await readTokens(slow, page, ":root{--zq:#000}", SETTINGS, { budgetMs: 100 })).toEqual({
      status: "unavailable",
      reason: "reader_failed",
    });
    // The abandoned read finishes with its blank page and stops there.
    await blankPageClosed;
    // Nothing to wait on when nothing should happen: allow a would-be walk ample time to start.
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(await page.evaluate(() => (window as unknown as { walked?: boolean }).walked ?? false)).toBe(false);
  });

  test("a page that inflates what the reader returns gets a reason, not an unbounded record", async () => {
    await page.setContent("<p>x</p>");
    await page.evaluate((size) => {
      Map.prototype.values = function () {
        return [{ property: "text", value: "x".repeat(size), count: 1, example: "p" }][Symbol.iterator]() as never;
      };
    }, MAX_TOKEN_RECORD);
    expect(await readTokens(browser, page, ":root{--zq:#000}", SETTINGS)).toEqual({
      status: "unavailable",
      reason: "reader_failed",
    });
  });

  test("a reader that throws, runs out of time or hangs becomes a reason, never an error", async () => {
    const failed = { status: "unavailable", reason: "reader_failed" };
    const css = ":root{--zq:#000}";
    await page.clock.setFixedTime(new Date("2026-01-01T00:00:00Z"));
    await page.setContent("<p>x</p>");
    // The in-page deadline: nothing is left of a zero budget.
    await expect(readPageStyles(page, 0)).rejects.toThrow(/time budget/);

    await page.evaluate(() => {
      window.getComputedStyle = () => {
        throw new Error("planted");
      };
    });
    expect(await readTokens(browser, page, css, SETTINGS)).toEqual(failed);

    // The outside deadline: a page that never yields cannot hold the run.
    await page.setContent("<p>x</p>");
    await page.evaluate(() => {
      document.querySelectorAll = () => {
        const until = performance.now() + 12_000;
        while (performance.now() < until) {
          /* busy */
        }
        return [] as unknown as NodeListOf<Element>;
      };
    });
    // Room for the block to resolve; only the page walk may be the part that is given up on.
    const started = Date.now();
    expect(await readTokens(browser, page, css, SETTINGS, { budgetMs: 5_000 })).toEqual(failed);
    expect(Date.now() - started).toBeLessThan(11_000);
    // Wait for the abandoned walk to end, so nothing of it is still running at teardown.
    await page.evaluate(() => 0);
  });
});
