import { execFileSync } from "node:child_process";
import { createSocket } from "node:dgram";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { chromium, expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";
import {
  DESIGN_ORIGIN,
  FROZEN_CLOCK,
  answerFor,
  assertFontsLoaded,
  assertNoBlocked,
  loadFontSource,
  openPage,
  settleLayout,
} from "./render";
import type { FontSource, RenderManifest } from "./render";

/**
 * The L3 subsystem suite (DC-11, R-B1..B3): recorded-network renders of
 * the fixture bundle in Chromium.
 *
 * The bundle and the page manifest come from the shared Python tooling in
 * one spawn (`tests/build_render_fixture.py` — probe bundle + render
 * manifests), so the fixture source of truth stays single and the unpack
 * authority stays `engine/ingest.py`. The font source is the sample
 * project's committed one (`engine/samples/fonts`), the same folder the
 * L2 contract suite judges. Every refusal contract is proven here at the
 * browser level — the jsdelivr tripwire, unknown outside URLs, unpinned
 * Google-Fonts URLs, a missing pin file, and the requests that slip past
 * interception into the network sink — and the fonts happy path is
 * real: the font source serves a valid woff2 that Chromium actually
 * parses. The router and the font-source parser are also checked
 * directly, the parser on the case table the Python half runs. Runs
 * locally (and with the engine CI from M6c on): `npm test` in `engine/`.
 */

/** The pinned Google-Fonts URL the fixture pages reference (the generator's recorded shape). */
const FONT_PINNED_URL = "https://fonts.gstatic.com/s/schibstedgrotesk/v1/example-Regular.woff2";

/** The CSS font shorthand of the fixture face. */
const FONT_FACE = '16px "Schibsted Grotesk"';

const REPO_DIR = path.join(__dirname, "..");

/** The folder of the sample project's committed font source. */
const FONT_SOURCE_DIR = path.join(__dirname, "samples", "fonts");

/** The project's font source, as a real project carries it, read in place. */
const FONT_SOURCE: FontSource = loadFontSource(FONT_SOURCE_DIR);

/**
 * How long a refusal may take to be recorded before a test gives up (DC-22, Q1).
 *
 * Refusals arrive from the browser's network threads, so on a loaded machine one can come later than
 * Playwright's default five seconds. A late record is not a failure; a record that never comes still is,
 * just thirty seconds later (still inside the test's sixty).
 */
const RECORD_POLL = { timeout: 30_000 };

/** The parser and file-name cases both halves run (the Python half in L1). */
const PIN_CASES = JSON.parse(readFileSync(path.join(REPO_DIR, "tests", "fixtures", "font_pin_cases.json"), "utf-8")) as {
  css: { name: string; text: string; pins: { url: string; family: string }[] }[];
  plain_names: string[];
  refused_names: string[];
};

/** The spec's fixtures: one page manifest, and the temp root removed in `afterAll`. */
interface Fixtures {
  /** The rendered page's manifest. */
  manifest: RenderManifest;
  /** The temp root the fixtures were written to (removed in `afterAll`). */
  root: string;
}

/** Build the fixtures: one Python spawn for the bundle and its page manifests. */
function buildFixtures(): Fixtures {
  const root = mkdtempSync(path.join(tmpdir(), "dc-render-spec-"));
  const python = process.env.RENDER_PYTHON ?? "python";
  const stdout = execFileSync(
    python,
    [
      path.join(REPO_DIR, "tests", "build_render_fixture.py"),
      path.join(root, "bundle.html"),
      path.join(root, "manifests"),
    ],
    { cwd: REPO_DIR, encoding: "utf-8" },
  );
  const built = JSON.parse(stdout) as { manifests: Record<string, string> };
  const manifest = JSON.parse(readFileSync(built.manifests["Alpha screen"], "utf-8")) as RenderManifest;
  return { manifest, root };
}

/**
 * Copy the sample font source without its woff2: the broken-pin case.
 *
 * Args:
 *   root: The temp root to write the copy under.
 *
 * Returns:
 *   The parsed copy: the same pin, an empty `files/` folder.
 */
function brokenFontSource(root: string): FontSource {
  const dir = path.join(root, "fontsource-broken");
  mkdirSync(path.join(dir, "files"), { recursive: true });
  copyFileSync(path.join(FONT_SOURCE_DIR, "fonts.css"), path.join(dir, "fonts.css"));
  return loadFontSource(dir);
}

/**
 * Start a worker running the given code inside the design page.
 *
 * Args:
 *   page: The design tab.
 *   kind: `Worker` or `SharedWorker`.
 *   code: The worker's script.
 */
async function startWorker(page: Page, kind: string, code: string): Promise<void> {
  await page.evaluate(
    ({ constructorName, script }) => {
      const url = URL.createObjectURL(new Blob([script], { type: "text/javascript" }));
      const scope = window as unknown as Record<string, new (source: string) => unknown>;
      new scope[constructorName](url);
    },
    { constructorName: kind, script: code },
  );
}

test.describe("offline renderer", () => {
  let browser: Browser;
  let fixtures: Fixtures;

  test.beforeAll(async () => {
    fixtures = buildFixtures();
    browser = await chromium.launch();
  });

  test.afterAll(async () => {
    await browser?.close();
    if (fixtures?.root) rmSync(fixtures.root, { recursive: true, force: true });
  });

  test("a recorded render answers only the embedded uuids and the pinned font", async () => {
    const { context, page, answered, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);

    await page.waitForSelector("h1");
    await settleLayout(page, "body");
    await assertFontsLoaded(page, [FONT_FACE]);
    assertNoBlocked(blocked);
    await settleLayout(page, "body");

    // The recorded network is exactly the page document, the two probe
    // fetches (runtime + font UUIDs) and the pinned gstatic URL.
    expect([...answered].sort()).toEqual(
      [
        `${DESIGN_ORIGIN}/`,
        `${DESIGN_ORIGIN}/${fixtures.manifest.resources[0].uuid}`,
        `${DESIGN_ORIGIN}/${fixtures.manifest.resources[1].uuid}`,
        FONT_PINNED_URL,
      ].sort(),
    );
    // The render runs under the frozen clock, as the page sees it.
    expect(await page.evaluate(() => Date.now())).toBe(FROZEN_CLOCK);
    // Each uuid arrives with its entry's mime and exact bytes, whatever
    // the method. Asked after the answered-set check, which pins the
    // page's own requests.
    const served = await page.evaluate(async (uuids: string[]) => {
      const answers: { type: string | null; body: string }[] = [];
      for (const uuid of uuids) {
        for (const method of ["GET", "POST"]) {
          const response = await fetch("/" + uuid, { method });
          const bytes = new Uint8Array(await response.arrayBuffer());
          answers.push({ type: response.headers.get("content-type"), body: btoa(String.fromCharCode(...bytes)) });
        }
      }
      return answers;
    }, fixtures.manifest.resources.map((resource) => resource.uuid));
    const [runtime, font] = fixtures.manifest.resources;
    const script = { type: "text/javascript; charset=utf-8", body: runtime.content_base64 };
    const woff2 = { type: "font/woff2", body: font.content_base64 };
    expect(served).toEqual([script, script, woff2, woff2]);
    // A same-origin path naming nothing is a plain 404, not a refusal.
    expect(await page.evaluate(async () => (await fetch("/nothing-here")).status)).toBe(404);
    assertNoBlocked(blocked);
    await context.close();
  });

  test("the design window takes the given viewport", async () => {
    const viewport = { width: 700, height: 500 };
    const { context, page } = await openPage(browser, fixtures.manifest, FONT_SOURCE, { viewport });
    expect(await page.evaluate(() => ({ width: innerWidth, height: innerHeight }))).toEqual(viewport);
    await context.close();
  });

  test("a layout settle on a selector matching nothing fails naming it", async () => {
    const { context, page } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    await expect(settleLayout(page, "#no-such-root")).rejects.toThrow(/#no-such-root/);
    await context.close();
  });

  test("a layout that empties while settling fails rather than passing as settled", async () => {
    // Scripted snapshots: content at first, then a root cleared for good.
    const snapshots = ["[[0,0,1,1]]"];
    const page = { evaluate: async () => snapshots.shift() ?? "[]" } as unknown as Page;
    await expect(settleLayout(page, "#cleared-root")).rejects.toThrow(/No element sits under '#cleared-root'/);
  });

  test("a jsdelivr fallback request fails the run naming the URL", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    // The page itself never fetches these (the probe fetches prove the
    // embedded serving works); this probe simulates the runtime's
    // dormant fallback path so the refusal is recorded.
    await page.evaluate((cdnUrl) => fetch(cdnUrl).catch(() => "failed"), fixtures.manifest.cdn_urls[0]);
    expect(() => assertNoBlocked(blocked)).toThrow(/cdn\.jsdelivr\.net/);
    expect(() => assertNoBlocked(blocked)).toThrow(/embedded-blob serving broke/);
    await context.close();
  });

  test("an unknown outside URL fails the run naming the URL", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    await page.evaluate(() => fetch("https://example.invalid/tracker.js").catch(() => "failed"));
    expect(() => assertNoBlocked(blocked)).toThrow(/example\.invalid\/tracker\.js/);
    await context.close();
  });

  test("an unpinned Google-Fonts URL fails the run naming the URL", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    const stranger = "https://fonts.gstatic.com/s/someotherfamily/v9/stranger-Regular.woff2";
    await page.evaluate((url) => fetch(url).catch(() => "failed"), stranger);
    expect(() => assertNoBlocked(blocked)).toThrow(/stranger-Regular\.woff2 \(no font pin answers/);
    await context.close();
  });

  test("a popup to an outside URL is refused naming it", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    const popup = context.waitForEvent("page");
    await page.evaluate(() => void window.open("https://example.invalid/popup"));
    await popup;
    await expect.poll(() => blocked.map((refusal) => refusal.url), RECORD_POLL).toContain("https://example.invalid/popup");
    await context.close();
  });

  test("a WebSocket is refused naming it", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    await page.evaluate(
      () =>
        new Promise<void>((resolve) => {
          const socket = new WebSocket("wss://example.invalid/socket");
          socket.onclose = () => resolve();
          socket.onerror = () => resolve();
        }),
    );
    expect(() => assertNoBlocked(blocked)).toThrow(/wss:\/\/example\.invalid\/socket \(.*no WebSocket/);
    await context.close();
  });

  // Each of these passes request interception: only the network sink,
  // the context's proxy, stands between it and the real network.
  const PAST_INTERCEPTION = [
    {
      name: "a worker's WebSocket",
      worker: "Worker",
      code: 'new WebSocket("wss://worker-socket.invalid/s")',
      target: "worker-socket.invalid:443",
    },
    {
      name: "a shared worker's fetch",
      worker: "SharedWorker",
      code: 'fetch("https://shared-fetch.invalid/x").catch(() => 0)',
      target: "shared-fetch.invalid:443",
    },
  ];

  for (const { name, worker, code, target } of PAST_INTERCEPTION) {
    test(`${name} is stopped at the sink and fails the run`, async () => {
      const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
      await page.waitForSelector("h1");
      await startWorker(page, worker, code);
      await expect.poll(() => blocked.map((refusal) => refusal.url), RECORD_POLL).toContain(target);
      expect(() => assertNoBlocked(blocked)).toThrow(/passed request interception/);
      await context.close();
    });
  }

  test("a loopback request from a worker never reaches the local server", async () => {
    const reached: string[] = [];
    const server = createServer((request, response) => {
      reached.push(request.url ?? "");
      response.end("reached");
    });
    server.on("upgrade", (request, socket) => {
      reached.push(request.url ?? "");
      socket.destroy();
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const { port } = server.address() as AddressInfo;
    try {
      const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
      await page.waitForSelector("h1");
      await startWorker(page, "Worker", `new WebSocket("ws://127.0.0.1:${port}/socket")`);
      await startWorker(page, "SharedWorker", `fetch("http://127.0.0.1:${port}/fetch").catch(() => 0)`);
      await expect
        .poll(() => blocked.map((refusal) => refusal.url).sort(), RECORD_POLL)
        .toEqual([`127.0.0.1:${port}`, `http://127.0.0.1:${port}/fetch`]);
      expect(reached).toEqual([]);
      await context.close();
    } finally {
      server.close();
    }
  });

  test("a WebRTC attempt is refused, recorded, and sends no datagram", async () => {
    let datagrams = 0;
    const stun = createSocket("udp4");
    stun.on("message", () => datagrams++);
    await new Promise<void>((resolve) => stun.bind(0, "127.0.0.1", resolve));
    const { port } = stun.address();
    try {
      const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
      await page.waitForSelector("h1");
      // The page and a blank frame it reaches into: both must be refused.
      const outcomes = await page.evaluate((stunPort) => {
        const frame = document.createElement("iframe");
        document.body.appendChild(frame);
        return [window, frame.contentWindow as Window].map((scope) => {
          try {
            const Peer = (scope as unknown as { RTCPeerConnection: typeof RTCPeerConnection }).RTCPeerConnection;
            const peer = new Peer({ iceServers: [{ urls: `stun:127.0.0.1:${stunPort}` }] });
            peer.createDataChannel("probe");
            void peer.createOffer().then((offer) => peer.setLocalDescription(offer));
            return "connected";
          } catch {
            return "refused";
          }
        });
      }, port);
      // A STUN request leaves within milliseconds when the API works.
      await page.waitForTimeout(2_000);
      expect({ datagrams, outcomes }).toEqual({ datagrams: 0, outcomes: ["refused", "refused"] });
      expect(blocked.map((refusal) => refusal.url)).toEqual(["RTCPeerConnection", "RTCPeerConnection"]);
      expect(() => assertNoBlocked(blocked)).toThrow(/cannot be intercepted/);
      await context.close();
    } finally {
      stun.close();
    }
  });

  test("a WebTransport attempt is refused and recorded with its URL", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    // From the page, and from a blank frame it reaches into.
    await page.evaluate(() => {
      const frame = document.createElement("iframe");
      document.body.appendChild(frame);
      for (const [scope, url] of [
        [window, "https://transport.invalid/page"],
        [frame.contentWindow as Window, "https://transport.invalid/frame"],
      ] as const) {
        try {
          new (scope as unknown as { WebTransport: new (target: string) => unknown }).WebTransport(url);
        } catch {
          // The refusal is the point; the record is what is asserted.
        }
      }
    });
    await expect
      .poll(() => blocked.map((refusal) => refusal.url).sort(), RECORD_POLL)
      .toEqual(["https://transport.invalid/frame", "https://transport.invalid/page"]);
    await context.close();
  });

  test("an outside favicon.ico, which interception never sees, is recorded", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    await page.evaluate(() => {
      const image = new Image();
      image.src = "https://icons.invalid/favicon.ico";
      document.body.appendChild(image);
      const frame = document.createElement("iframe");
      frame.srcdoc = '<img src="https://framed.invalid/favicon.ico">';
      document.body.appendChild(frame);
      // The design origin's own favicon probe is not a refusal.
      return fetch("/favicon.ico").catch(() => "aborted");
    });
    // The browser may ask for the framed icon a second time a few milliseconds to half a second after the
    // first, so the claim is which icons were recorded, never how many records there are (DC-22, Q1).
    await expect
      .poll(() => [...new Set(blocked.map((refusal) => refusal.url))].sort(), RECORD_POLL)
      .toEqual(["https://framed.invalid/favicon.ico", "https://icons.invalid/favicon.ico"]);
    await context.close();
  });

  test("an outside favicon.ico asked for twice is recorded each time", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    await page.waitForSelector("h1");
    await page.evaluate(async () => {
      // Two requests to one address, one after the other: the repeat the browser sometimes makes on its own.
      for (let ask = 0; ask < 2; ask++) {
        await fetch("https://repeat.invalid/favicon.ico", { cache: "no-store" }).catch(() => "aborted");
      }
    });
    await expect
      .poll(() => blocked.map((refusal) => refusal.url).filter((url) => url.endsWith("/favicon.ico")), RECORD_POLL)
      .toEqual(["https://repeat.invalid/favicon.ico", "https://repeat.invalid/favicon.ico"]);
    await context.close();
  });

  test("the design context takes the caller's display settings", async () => {
    const { context, page } = await openPage(browser, fixtures.manifest, FONT_SOURCE, {
      deviceScaleFactor: 2,
      locale: "de-DE",
      timezoneId: "Asia/Tokyo",
      colorScheme: "dark",
    });
    expect(
      await page.evaluate(() => ({
        scale: devicePixelRatio,
        locale: navigator.language,
        zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        dark: matchMedia("(prefers-color-scheme: dark)").matches,
      })),
    ).toEqual({ scale: 2, locale: "de-DE", zone: "Asia/Tokyo", dark: true });
    await context.close();
  });

  test("the sink's listener closes with the context, and when opening fails", async () => {
    const listeners = () => process.getActiveResourcesInfo().filter((kind) => kind === "TCPServerWrap").length;
    const before = listeners();
    const contexts = browser.contexts().length;
    const { context } = await openPage(browser, fixtures.manifest, FONT_SOURCE);
    expect(listeners()).toBe(before + 1);
    await context.close();
    await expect.poll(listeners).toBe(before);
    await expect(
      openPage(browser, fixtures.manifest, FONT_SOURCE, { timezoneId: "Not/AZone" }),
    ).rejects.toThrow(/Not\/AZone/);
    await expect.poll(listeners).toBe(before);
    // A setting the browser rejects outright: no context ever exists to close.
    await expect(
      openPage(browser, fixtures.manifest, FONT_SOURCE, { deviceScaleFactor: "wide" as unknown as number }),
    ).rejects.toThrow(/deviceScaleFactor/);
    await expect.poll(listeners).toBe(before);
    expect(browser.contexts()).toHaveLength(contexts);
  });

  test("a broken font pin fails the render naming the face", async () => {
    const { context, page, blocked } = await openPage(browser, fixtures.manifest, brokenFontSource(fixtures.root));
    await page.waitForSelector("h1");
    let message = "";
    try {
      await assertFontsLoaded(page, [FONT_FACE]);
    } catch (error) {
      message = String(error);
    }
    expect(message).toContain("Schibsted Grotesk");
    expect(message).toContain("file could not be fetched");
    // The refusal names the URL and the missing file (the serve-time arm of the file rule).
    expect(() => assertNoBlocked(blocked)).toThrow(/example-Regular\.woff2 is missing/);
    await context.close();
  });

  test("the router serves each resource's exact bytes", () => {
    for (const resource of fixtures.manifest.resources) {
      const answer = answerFor(fixtures.manifest, FONT_SOURCE, `${DESIGN_ORIGIN}/${resource.uuid}`);
      expect(answer.kind === "fulfilled" && answer.response.body).toEqual(
        Buffer.from(resource.content_base64, "base64"),
      );
    }
  });

  test("the router refuses every CDN and unpinned URL with its reason", () => {
    const cases: [string, RegExp][] = [
      [fixtures.manifest.cdn_urls[0], /embedded-blob serving broke/],
      ["https://cdn.jsdelivr.net/npm/unlisted@1.0.0/index.js", /does not answer/],
      ["https://unpkg.com/react@18.3.1/umd/react.production.min.js", /does not answer/],
      ["https://unpkg.com/@babel/standalone@7.29.0/babel.min.js", /does not answer/],
      ["https://fonts.gstatic.com/s/other/v1/other.woff2", /no font pin answers/],
      ["https://fonts.googleapis.com/css2?family=Other", /no font pin answers/],
    ];
    for (const [url, reason] of cases) {
      const answer = answerFor(fixtures.manifest, FONT_SOURCE, url);
      expect(answer.kind === "refused" ? answer.refusal.reason : "fulfilled", url).toMatch(reason);
    }
  });

  test("the router accepts and refuses file names as the shared cases say", () => {
    const filesDir = path.join(fixtures.root, "names");
    mkdirSync(filesDir, { recursive: true });
    const route = (name: string) => {
      const url = `https://fonts.gstatic.com/s/a/v1/${name}`;
      return answerFor(fixtures.manifest, { pins: [{ url, family: "A" }], filesDir }, url);
    };
    for (const name of PIN_CASES.plain_names) {
      writeFileSync(path.join(filesDir, name), "bytes");
      expect(route(name).kind, name).toBe("fulfilled");
    }
    for (const name of PIN_CASES.refused_names) {
      const answer = route(name);
      expect(answer.kind === "refused" ? answer.refusal.reason : "fulfilled", name).toMatch(/is not a plain name/);
    }
  });

  test("a font source whose URLs share a file name is refused naming both", () => {
    const dir = path.join(fixtures.root, "shared-name");
    mkdirSync(dir, { recursive: true });
    const urls = ["a", "b"].map((family) => `https://fonts.gstatic.com/s/${family}/v1/font.woff2`);
    writeFileSync(
      path.join(dir, "fonts.css"),
      urls.map((url) => `@font-face { font-family: 'F'; src: url(${url}); }`).join("\n"),
    );
    expect(() => loadFontSource(dir)).toThrow(/a\/v1\/font\.woff2 and .*b\/v1\/font\.woff2 share the file name/);
  });

  for (const [index, { name, text, pins }] of PIN_CASES.css.entries()) {
    test(`the font source parses as the shared cases say: ${name}`, () => {
      const dir = path.join(fixtures.root, `css-${index}`);
      mkdirSync(dir, { recursive: true });
      writeFileSync(path.join(dir, "fonts.css"), text);
      if (pins.length === 0) expect(() => loadFontSource(dir)).toThrow(/holds no Google-Fonts/);
      else expect(loadFontSource(dir).pins).toEqual(pins);
    });
  }
});
