import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { chromium, expect, test } from "@playwright/test";
import type { Browser } from "@playwright/test";
import {
  collectBlocks,
  collectDesignNavigation,
  collectPageNavigation,
  collectTexts,
  fingerprintDesign,
  measureRegions,
  NavigationUnavailable,
} from "./measure";
import type { RegionSpec } from "./measure";

/**
 * The collector's browser unit suite (DC-13): every carried behaviour of
 * ``engine/measure.ts`` proven on pages this spec builds. The collector is
 * the predecessor's measuring helper ported project-agnostic; these tests
 * are its proof on the engine's terms — regions (box, composited colours,
 * container children), blocks (threshold, cap, truncation, page box),
 * texts (normalisation, attribution, scope), page navigation (read only)
 * and the design click-through (fingerprint landing, restore, read link,
 * disabled stays put). Nothing here judges: the judge is Python's.
 */

/** One region spec whose two sides name the same selector. */
function region(name: string, selector: string, extra: Partial<RegionSpec> = {}): RegionSpec {
  return { name, design: selector, app: selector, ...extra };
}

test.describe("collector", () => {
  let browser: Browser;

  test.beforeAll(async () => {
    browser = await chromium.launch();
  });

  test.afterAll(async () => {
    await browser?.close();
  });

  test("a region is measured with its box, composited background and border", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="wrap" style="background: rgba(255, 0, 0, 0.5)">'
        + '<div id="target" style="position: absolute; top: 10px; left: 20px; width: 100px; height: 50px;'
        + ' background: rgba(0, 0, 255, 0.5); border-top: 2px solid rgb(0, 255, 0);"></div></div>',
    );
    const measured = await measureRegions(page, [region("target", "#target")], "app");
    // The box is the border box: the 2 px top border adds to the 50 px content height.
    expect(measured.target.box).toEqual({ x: 20, y: 10, w: 100, h: 52 });
    // The translucent blue paints over the translucent red, which paints
    // over white: green = 0*0.5 + (0*0.5 + 255*0.5)*0.5 = 63.75 -> 64.
    expect(measured.target.bg).toBe("rgb(128, 64, 191)");
    expect(measured.target.border).toBe("rgb(0, 255, 0)");
    await page.close();
  });

  test("a region that paints nothing carries no colour", async () => {
    const page = await browser.newPage();
    await page.setContent('<div id="target" style="width: 100px; height: 50px"></div>');
    const measured = await measureRegions(page, [region("target", "#target")], "app");
    // The body's default margin puts the box at 8, 8.
    expect(measured.target).toEqual({ box: { x: 8, y: 8, w: 100, h: 50 }, bg: null, border: null });
    await page.close();
  });

  test("a design selector matching nothing fails naming the region", async () => {
    const page = await browser.newPage();
    await page.setContent("<div></div>");
    const measured = measureRegions(page, [{ name: "gone", design: "#nowhere", app: "#nowhere" }], "design");
    await expect(measured).rejects.toThrow(/gone.*#nowhere/);
    await page.close();
  });

  test("a design selector matching several elements fails naming the region", async () => {
    const page = await browser.newPage();
    await page.setContent('<p class="x">1</p><p class="x">2</p>');
    const measured = measureRegions(page, [{ name: "twice", design: ".x", app: ".x" }], "design");
    await expect(measured).rejects.toThrow(/twice.*matched 2/);
    await page.close();
  });

  test("an app selector matching nothing is an absent finding, several fail", async () => {
    const page = await browser.newPage();
    await page.setContent('<p class="x">1</p><p class="x">2</p>');
    const absent = await measureRegions(page, [{ name: "gone", design: "#also-gone", app: "#nowhere" }], "app");
    expect(absent.gone).toEqual({ box: null, bg: null, border: null });
    const twice = measureRegions(page, [{ name: "twice", design: "#also-gone", app: ".x" }], "app");
    await expect(twice).rejects.toThrow(/twice.*matched 2/);
    await page.close();
  });

  test("a container region counts its visible children over the threshold", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="list" style="background: white">'
        + '<div style="width: 100px; height: 50px"></div>'
        + '<div style="width: 100px; height: 50px; visibility: hidden"></div>'
        + '<div style="width: 4px; height: 4px"></div>'
        + "</div>",
    );
    const counted = await measureRegions(page, [region("list", "#list", { container: true })], "app");
    expect(counted.list.children).toBe(1);
    const plain = await measureRegions(page, [region("list", "#list")], "app");
    expect(plain.list.children).toBeUndefined();
    await page.close();
  });

  test("blocks collect painted elements over the threshold, capped, with the page box", async () => {
    const page = await browser.newPage();
    const tiles = Array.from({ length: 205 }, (_, index) => `<div class="t" style="width: 40px; height: 40px; margin: 1px; background: black"></div>`).join("");
    await page.setContent(`<div class="under" style="width: 40px; height: 39px; background: black"></div>${tiles}`);
    const side = await collectBlocks(page, [], "app");
    expect(side.blocks).toHaveLength(200);
    expect(side.truncated).toBe(5);
    // The 39-px tile is under the threshold; `html` and `body` are the canvas, never blocks on it.
    expect(side.blocks.every((box) => box.h >= 40)).toBe(true);
    expect(side.page_box.h).toBeGreaterThan(200);
    await page.close();
  });

  test("an unpainted child of a listed region still counts as a block", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="wrap" style="background: white"><div class="child" style="width: 50px; height: 50px"></div></div>',
    );
    const side = await collectBlocks(page, [region("wrap", "#wrap")], "app");
    expect(side.blocks).toHaveLength(2);
    await page.close();
  });

  test("texts are normalised, attributed to their nearest listed region and scoped", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="card" style="background: white"><h1>Header 42</h1><button>  OK   now </button></div>'
        + '<button id="outside">Outside</button><div>plain</div><a href="#x">a link</a>',
    );
    const listed = [region("card", "#card")];
    const unscoped = await collectTexts(page, listed, "app");
    expect(unscoped.screen).toEqual([
      { text: "header", region: "card" },
      { text: "ok now", region: "card" },
      { text: "outside", region: null },
    ]);
    expect(unscoped.truncated).toBe(0);
    const scoped = await collectTexts(page, listed, "app", "#card");
    expect(scoped.screen).toEqual([
      { text: "header", region: "card" },
      { text: "ok now", region: "card" },
    ]);
    await page.close();
  });

  test("a scope matching other than one element fails naming it", async () => {
    const page = await browser.newPage();
    await page.setContent("<button>1</button><button>2</button>");
    const scoped = collectTexts(page, [], "app", "button");
    await expect(scoped).rejects.toThrow(/button.*matches 2/);
    await page.close();
  });

  test("page navigation is read without touching the page", async () => {
    const server = createServer((_request, response) => {
      response.setHeader("content-type", "text/html");
      response.end(
        '<a href="/alpha">Alpha</a><a href="/alpha">Alpha again</a>'
          + '<a href="https://else.where/x">Out</a><a href="#main">Top</a>'
          + "<button>Go</button><a href=\"mailto:x@y.z\">Mail</a>",
      );
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const { port } = server.address() as AddressInfo;
    const page = await browser.newPage();
    try {
      await page.goto(`http://127.0.0.1:${port}/`);
      const side = await collectPageNavigation(page);
      // "Alpha again" is a different label, so it is its own item; the exact
      // duplicate ("Alpha") is the one the unique-by rule drops.
      expect(side.items).toEqual([
        { label: "alpha", kind: "link", route: "/alpha", external: null },
        { label: "alpha again", kind: "link", route: "/alpha", external: null },
        { label: "out", kind: "link", route: null, external: "else.where" },
        // A jump inside the page is an action, never a destination.
        { label: "top", kind: "button", route: null, external: null },
        { label: "go", kind: "button", route: null, external: null },
      ]);
      expect(side.truncated).toBe(0);
    } finally {
      await page.close();
      server.close();
    }
  });

  test("the design click-through records landings, restores, and reads links", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="dc-root"><h1 id="h">One</h1>'
        + '<button id="move">Move</button><button disabled>Still</button>'
        + '<a href="https://else.where/path">Out</a></div>'
        + "<script>document.getElementById('move').onclick = () => { document.getElementById('h').textContent = 'Two'; };</script>",
    );
    const restore = async () => {
      await page.evaluate(() => {
        document.getElementById("h")!.textContent = "One";
      });
    };
    const side = await collectDesignNavigation(page, { restore });
    expect(side.here).toBe(await fingerprintDesign(page));
    const move = side.items.find((item) => item.label === "move");
    expect(move && "landing" in move && move.landing).toBeTruthy();
    expect(move && "landing" in move ? move.landing : "").not.toBe(side.here);
    const still = side.items.find((item) => item.label === "still");
    expect(still && "landing" in still ? still.landing : "").toBe(side.here);
    const out = side.items.find((item) => item.label === "out");
    expect(out).toEqual({ label: "out", kind: "link", host: "else.where", path: "/path" });
    // The restore brought the screen back: the page reads as it started.
    expect(await fingerprintDesign(page)).toBe(side.here);
    await page.close();
  });

  test("a design file link is recorded as a file name, never clicked", async () => {
    const server = createServer((_request, response) => {
      response.setHeader("content-type", "text/html");
      response.end(
        '<div id="dc-root"><h1>One</h1>'
          + '<a href="Tokens.dc.html">Tokens</a>'
          + '<a href="sub/Deep.dc.html">Deep</a>'
          + '<a href="/">Root</a>'
          + '<a href="Tokens.dc.html?from=menu">Tokens query</a>'
          + '<a href="#main">Top</a>'
          + '<a href="https://else.where/path">Out</a>'
          // A cross-origin address whose host the judge refuses is no file either (the origin check pins).
          + '<a href="https://a_b.com/T.dc.html">Bad host</a>'
          + '<a href="/' + "A".repeat(201) + '">Cap</a>'
          + '<a href="javascript:void(0)">Script</a></div>',
      );
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const { port } = server.address() as AddressInfo;
    const page = await browser.newPage();
    try {
      await page.goto(`http://127.0.0.1:${port}/`);
      const side = await collectDesignNavigation(page, { restore: async () => {} });
      const byLabel = Object.fromEntries(side.items.map((item) => [item.label, item]));
      // The flat file name is the resolved path's final segment; the search is dropped.
      expect(byLabel.tokens).toEqual({ label: "tokens", kind: "link", file: "Tokens.dc.html" });
      expect(byLabel["tokens query"]).toEqual({ label: "tokens query", kind: "link", file: "Tokens.dc.html" });
      // A subfolder path is not a file name the map can declare, and the root has none: dropped, as before.
      expect(byLabel.deep).toBeUndefined();
      expect(byLabel.root).toBeUndefined();
      // Fragment, cross-origin and click behaviours are untouched (KAN-279, KAN-336).
      expect(byLabel.top).toEqual({ label: "top", kind: "link", landing: side.here });
      expect(byLabel.out).toEqual({ label: "out", kind: "link", host: "else.where", path: "/path" });
      // A host the judge refuses, an over-cap segment and a script href are no file: dropped, as before.
      expect(byLabel["bad host"]).toBeUndefined();
      expect(byLabel.cap).toBeUndefined();
      expect(byLabel.script).toBeUndefined();
    } finally {
      await page.close();
      server.close();
    }
  });

  test("a navigation scope matching other than one element fails naming it", async () => {
    const page = await browser.newPage();
    await page.setContent("<div></div><div></div>");
    const scoped = fingerprintDesign(page, "div");
    await expect(scoped).rejects.toThrow(/div.*nav_scope/);
    await page.close();
  });

  test("a click that breaks the page is no data, not a stale map", async () => {
    const page = await browser.newPage();
    await page.setContent(
      '<div id="dc-root"><h1>One</h1><button id="bad">Break</button></div>'
        + "<script>document.getElementById('bad').onclick = () => { document.getElementById('dc-root').remove(); };</script>",
    );
    const broken = collectDesignNavigation(page, { restore: async () => {} });
    await expect(broken).rejects.toThrow(NavigationUnavailable);
    await page.close();
  });
});
