import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { chromium, expect, test } from "@playwright/test";
import type { Browser } from "@playwright/test";
import { loadFontSource } from "./render";
import { runPlan } from "./measure";
import type { Plan, PlanScreen } from "./measure";

/**
 * The measuring driver's plan-shaped suite (DC-13): the whole
 * {@link runPlan} loop — one good plan writes its file; one bad screen
 * fails the plan naming it and leaves no file; the redirect trio
 * (folder redirect accepted, other redirect failed, error status
 * failed); a page that changes something leaves no navigation data;
 * and a stepped screen's click-through survives its restore because the
 * steps are re-run. The app side is a local ``node:http`` server; the
 * design side is a minimal render manifest the suite writes, so the
 * offline renderer boots it like a real page.
 */

/** The app page the plain screens are measured against. */
const APP_BODY = '<main><h1>Alpha</h1><p>Body</p></main>';

/** The design shell for the plain screens: the product area only. */
const PLAIN_SHELL =
  '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="margin: 0">'
  + '<div id="dc-root"><main><h1>Alpha</h1><p>Body</p></main></div></body></html>';

/** The design shell for the stepped screen: the ready selector appears only after the step, and a second control moves the screen. */
const STEPPED_SHELL =
  '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="margin: 0">'
  + '<div id="dc-root"><button id="menu">Menu</button><button id="swap">Swap</button><h1 id="target" style="display: none">Alpha</h1><p id="detail">Body</p></div>'
  + "<script>document.getElementById('menu').onclick = () => { document.getElementById('target').style.display = 'block'; };"
  + "document.getElementById('swap').onclick = () => { document.getElementById('detail').textContent = 'Changed'; };</script>"
  + "</body></html>";

/** The page that changes something behind the engine's back (a POST), so its navigation is withheld. */
const POSTY_BODY =
  '<main><h1>Posty</h1><p>Body</p></main>'
  + "<script>fetch('/sink', { method: 'POST' });</script>";

/** The font source folder the sample project commits (the manifest carries no faces; the source must parse). */
const FONT_SOURCE_DIR = path.join(__dirname, "samples", "fonts");

/** One plan screen naming the plain design shell and the given route. */
function plainScreen(title: string, route: string, manifestPath: string): PlanScreen {
  return {
    title,
    route,
    origin: "public",
    ready: "#dc-root main h1",
    prepare: [],
    fonts_required: [],
    regions: [{ name: "heading", design: "#dc-root h1", app: "main h1" }],
    manifest: manifestPath,
  };
}

test.describe("measuring driver", () => {
  let browser: Browser;
  let root: string;
  let manifestPath: string;
  let steppedManifestPath: string;
  let server: ReturnType<typeof createServer>;
  let appOrigin: string;
  let outDir: string;

  test.beforeAll(async () => {
    browser = await chromium.launch();
    root = mkdtempSync(path.join(tmpdir(), "dc-driver-"));
    outDir = path.join(root, "measure");

    // Two render manifests: the plain product area, and the stepped one.
    manifestPath = path.join(root, "manifest.json");
    steppedManifestPath = path.join(root, "manifest-stepped.json");
    writeFileSync(
      manifestPath,
      JSON.stringify({ schema_version: 1, title: "Alpha screen", shell_html: PLAIN_SHELL, resources: [], cdn_urls: [] }),
    );
    writeFileSync(
      steppedManifestPath,
      JSON.stringify({ schema_version: 1, title: "Alpha screen", shell_html: STEPPED_SHELL, resources: [], cdn_urls: [] }),
    );

    server = createServer((request, response) => {
      const route = request.url?.split("?")[0] ?? "/";
      if (route === "/alpha" && request.method === "GET") {
        // The stock static server's folder redirect: the same page, one slash later.
        response.writeHead(302, { location: "/alpha/" });
        response.end();
      } else if (route === "/alpha/" || (route === "/posty" && request.method === "GET")) {
        response.writeHead(200, { "content-type": "text/html; charset=utf-8" });
        response.end(route === "/posty" ? POSTY_BODY : APP_BODY);
      } else if (route === "/boobytrap") {
        response.writeHead(200, { "content-type": "text/html; charset=utf-8" });
        response.end(APP_BODY + "<script>Element.prototype.checkVisibility = () => { throw new Error('planted'); };</script>");
      } else if (route === "/secure") {
        // A bounce to a sign-in page: the wrong page, never measured as the screen.
        response.writeHead(302, { location: "/login" });
        response.end();
      } else if (route === "/login") {
        response.writeHead(200, { "content-type": "text/html; charset=utf-8" });
        response.end("<main><h1>Sign in</h1></main>");
      } else {
        response.writeHead(500, { "content-type": "text/plain" });
        response.end("broken");
      }
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    appOrigin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  });

  test.afterAll(async () => {
    await browser?.close();
    server?.close();
    if (root) rmSync(root, { recursive: true, force: true });
  });

  /** Build a plan for the given screens against the running local app. */
  function plan(screens: PlanScreen[]): Plan {
    // Each test starts with no earlier file: a stale file must never stand in for the assertion.
    rmSync(outDir, { recursive: true, force: true });
    return {
      schema_version: 1,
      browser: "chromium",
      app_origin: appOrigin,
      viewport: { width: 1280, height: 720 },
      font_source: FONT_SOURCE_DIR,
      out_dir: outDir,
      screens,
    };
  }

  test("a green plan writes one file with every screen measured", async () => {
    await runPlan(browser, plan([plainScreen("Alpha screen", "/alpha", manifestPath)]));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      schema: number;
      project: string;
      screens: { title: string; status: string; design: { regions: Record<string, { box: unknown }> } }[];
    };
    expect(written.schema).toBe(2);
    expect(written.project).toBe("chromium");
    expect(written.screens).toHaveLength(1);
    expect(written.screens[0].status).toBe("measured");
    expect(written.screens[0].design.regions.heading.box).not.toBeNull();
  });

  test("a green plan captures both sides and names them in the record", async () => {
    await runPlan(browser, plan([plainScreen("Alpha screen", "/alpha", manifestPath)]));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: {
        design: { page_box: { w: number; h: number } };
        app: { page_box: { w: number; h: number } };
        images: { design: string; app: string };
      }[];
    };
    // The names are the report-side safe pattern: the report checks them again, but the
    // producer never writes a name a reader must refuse.
    const safe = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png$/;
    const [record] = written.screens;
    expect(record.images.design).toMatch(safe);
    expect(record.images.app).toMatch(safe);
    expect(record.images.design).not.toBe(record.images.app);
    // A real PNG, at the geometry the regions were measured on: the outlines
    // sit on these pictures as percentages of exactly this page box.
    const png = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    for (const [side, name] of [
      ["design", record.images.design],
      ["app", record.images.app],
    ] as const) {
      const raw = readFileSync(path.join(outDir, name));
      expect(raw.subarray(0, 8)).toEqual(png);
      expect({ w: raw.readUInt32BE(16), h: raw.readUInt32BE(20) }).toEqual(record[side].page_box);
    }
  });

  test("capture names stay safe and unique for hostile titles and repeated screens", async () => {
    const screens = [
      plainScreen("Alpha screen", "/alpha", manifestPath),
      { ...plainScreen("Alpha: screen — Übung/2", "/alpha/", manifestPath), ready: "#dc-root main h1" },
    ];
    await runPlan(browser, plan(screens));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: { images: { design: string; app: string } }[];
    };
    const names = written.screens.flatMap((screen) => [screen.images.design, screen.images.app]);
    const safe = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png$/;
    for (const name of names) expect(name).toMatch(safe);
    expect(new Set(names).size).toBe(names.length);
  });

  test("two states of one title keep their own pictures", async () => {
    // A state is a list of steps, so the capture name must come from the steps themselves. The two states
    // have the same number of steps: only what they click differs.
    const shell =
      '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="margin: 0"><div id="dc-root">'
      + '<button id="one">One</button><button id="two">Two</button><h1 style="display: none">One</h1><h2 style="display: none">Two</h2>'
      + "</div><script>document.getElementById('one').onclick = () => { document.querySelector('h1').style.display = 'block'; };"
      + "document.getElementById('two').onclick = () => { document.querySelector('h2').style.display = 'block'; };</script></body></html>";
    const manifest = path.join(root, "manifest-two-states.json");
    writeFileSync(manifest, JSON.stringify({ schema_version: 1, title: "Alpha screen", shell_html: shell, resources: [], cdn_urls: [] }));
    const stepped = (click: string, drawn: string): PlanScreen => ({
      ...plainScreen("Alpha screen", "/alpha/", manifest),
      ready: drawn,
      regions: [{ name: "heading", design: drawn, app: "main h1" }],
      state: [{ click }],
    });
    await runPlan(browser, plan([stepped("One", "#dc-root h1"), stepped("Two", "#dc-root h2")]));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: { images: { design: string; app: string } }[];
    };
    const names = written.screens.flatMap((screen) => [screen.images.design, screen.images.app]);
    expect(new Set(names).size).toBe(4);
    // The token records name each screen the same way, state steps included.
    expect(tokenRecords().screens.map((screen) => [screen.title, screen.state])).toEqual([
      ["Alpha screen", [{ click: "One" }]],
      ["Alpha screen", [{ click: "Two" }]],
    ]);
  });

  test("a failed capture fails the screen naming the screen and the side", async () => {
    const screens = [plainScreen("Alpha screen", "/alpha", manifestPath)];
    await runPlan(browser, plan(screens));
    const [first] = (
      JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
        screens: { images: { design: string; app: string } }[];
      }
    ).screens;
    for (const [side, name] of Object.entries(first.images)) {
      // A directory where the picture belongs makes that one side's write fail.
      const next = plan(screens);
      mkdirSync(path.join(outDir, name), { recursive: true });
      const broken = runPlan(browser, next);
      await expect(broken).rejects.toThrow(/Alpha screen/);
      await expect(broken).rejects.toThrow(new RegExp(`the ${side} side's picture failed`));
      expect(() => readFileSync(path.join(outDir, "chromium.measure.json"))).toThrow();
    }
  });

  test("one bad screen fails the plan naming it and leaves no file", async () => {
    const broken = runPlan(
      browser,
      plan([plainScreen("Alpha screen", "/alpha", manifestPath), plainScreen("Broken screen", "/gone", manifestPath)]),
    );
    await expect(broken).rejects.toThrow(/Broken screen/);
    await expect(broken).rejects.toThrow(/1 of 2 screens failed/);
    expect(() => readFileSync(path.join(outDir, "chromium.measure.json"))).toThrow();
  });

  test("a redirect to another page fails the screen", async () => {
    const bounced = runPlan(browser, plan([plainScreen("Secure screen", "/secure", manifestPath)]));
    await expect(bounced).rejects.toThrow(/ended on \/login instead of \/secure/);
    expect(() => readFileSync(path.join(outDir, "chromium.measure.json"))).toThrow();
  });

  test("an error status fails the screen", async () => {
    const broken = runPlan(browser, plan([plainScreen("Broken screen", "/gone", manifestPath)]));
    await expect(broken).rejects.toThrow(/answered 500/);
  });

  test("a page that changes something leaves no navigation data and the run stays green", async () => {
    const screen = { ...plainScreen("Posty screen", "/posty", manifestPath) };
    delete (screen as Partial<PlanScreen>).regions;
    screen.regions = [{ name: "heading", design: "#dc-root h1", app: "main h1" }];
    await runPlan(browser, plan([screen]));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: { navigation?: unknown }[];
    };
    expect(written.screens[0].navigation).toBeUndefined();
  });

  /** Read the token records the last plan wrote. */
  function tokenRecords(): { schema: number; project: string; screens: Record<string, unknown>[] } {
    return JSON.parse(readFileSync(path.join(outDir, "chromium.tokens.json"), "utf-8"));
  }

  test("a green plan writes the token records beside the measurement, one per screen", async () => {
    const withTokens = { ...plainScreen("Alpha screen", "/alpha", manifestPath), tokens_css: ":root{--zq: rgb(0, 0, 0)}" };
    const without = plainScreen("Other screen", "/alpha/", manifestPath);
    await runPlan(browser, plan([withTokens, without]));
    const written = tokenRecords();
    expect(written.schema).toBe(1);
    expect(written.project).toBe("chromium");
    expect(written.screens[0]).toMatchObject({
      title: "Alpha screen",
      status: "read",
      source: { colours: ["rgb(0, 0, 0)"] },
      values_left_out: 0,
    });
    // The app page's unstyled text really was read.
    expect(written.screens[0].texts).toEqual(expect.arrayContaining([expect.objectContaining({ example: "h1" })]));
    expect(written.screens[1]).toEqual({ title: "Other screen", status: "no_source" });
    // The measurement record itself carries no token data: its readers and its size limit are untouched.
    const measured = readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8");
    expect(measured).not.toContain("tokens");
    expect(measured).not.toContain("elements_left_out");
  });

  test("a token reader failure leaves the screen measured and states the reason", async () => {
    // `/boobytrap` breaks only what the token walk uses.
    const screen = { ...plainScreen("Trapped screen", "/boobytrap", manifestPath), tokens_css: ":root{--zq: #000}" };
    await runPlan(browser, plan([screen]));
    const measured = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: { status: string }[];
    };
    expect(measured.screens[0].status).toBe("measured");
    expect(tokenRecords().screens[0]).toEqual({ title: "Trapped screen", status: "unavailable", reason: "reader_failed" });
  });

  test("a failed plan writes no token records either", async () => {
    const broken = runPlan(browser, plan([plainScreen("Broken screen", "/gone", manifestPath)]));
    await expect(broken).rejects.toThrow(/Broken screen/);
    expect(() => tokenRecords()).toThrow();
  });

  test("the state steps are re-run when the click-through restores the screen", async () => {
    const stepped: PlanScreen = {
      ...plainScreen("Alpha screen", "/alpha/", steppedManifestPath),
      ready: "#dc-root h1",
      state: [{ click: "Menu" }],
      regions: [{ name: "heading", design: "#dc-root h1", app: "main h1" }],
    };
    await runPlan(browser, plan([stepped]));
    const written = JSON.parse(readFileSync(path.join(outDir, "chromium.measure.json"), "utf-8")) as {
      screens: { title: string; navigation?: { design: { here: string; items: { label: string; landing?: string }[] } } }[];
    };
    // The restore re-ran the steps: the screen came back, and the click's
    // landing was recorded. `menu` is the step's own button (its click is a
    // no-op once the screen is reached); `swap` is the one that moves it.
    const [record] = written.screens;
    expect(record.title).toBe("Alpha screen");
    expect(record.navigation).toBeDefined();
    const swap = record.navigation!.design.items.find((item) => item.label === "swap");
    expect(swap && "landing" in swap ? swap.landing : "").not.toBe(record.navigation!.design.here);
  });
});
