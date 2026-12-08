import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:net";
import type { AddressInfo, Server } from "node:net";
import path from "node:path";
import type { Browser, BrowserContext, BrowserContextOptions, Page } from "@playwright/test";

/**
 * Offline renderer for the unpacked design pages (DC-11, M2).
 *
 * The bundled export's pages cannot run in a sandboxed CI browser as
 * they are: their DC runtime asks for the page's embedded blobs by the
 * raw UUIDs its own markup carries, and the pages' inline `@font-face`
 * set asks Google Fonts. This file loads a page from a fake HTTPS origin
 * that Playwright answers from the render manifest (`engine/render.py`'s
 * output — the one unpack-authoritative input) and the project's font
 * source, and aborts everything else. The runtime's jsdelivr fallback
 * URLs are NOT served: a request to one fails the run naming the URL,
 * because a live CDN fallback means embedded-blob serving broke. A
 * refused request is recorded, and {@link assertNoBlocked} fails the run
 * naming every refusal, so a design refresh that adds an outside URL
 * cannot pass quietly. Request interception does not see everything, so
 * {@link openPage} seals the design's context a second way, with a
 * network sink as its proxy. See the design doc's "Offline renderer v2"
 * section for why each choice and for the cases that go unrecorded;
 * REQUIREMENTS §3 B (R-B1..B3) is the contract this file carries.
 */

/** The fake origin the design page is served from (never contacted). */
export const DESIGN_ORIGIN = "https://design.test";

/**
 * The fixed clock every render runs under, carried from the predecessor:
 * wall-clock text cannot differ between runs (the same constant
 * `e2e/helpers/screenshot.ts` froze).
 */
export const FROZEN_CLOCK = Date.UTC(2026, 0, 1);

/** The renderer's own `@font-face` regexes: the same shapes the shared Python contract parses. */
const FONT_FACE_BLOCK = /@font-face\s*\{[^}]*\}/g;
const FONT_FAMILY_DECL = /font-family\s*:\s*(?:"([^"]+)"|'([^']+)'|([^;}]+))/;
const FONT_URL_DECL = /url\(\s*(?:"([^"]+)"|'([^']+)'|([^)"'\s]+))\s*\)/g;

/** A quoted string (kept) or a CSS comment (dropped; an unterminated one runs to the end). */
const CSS_STRING_OR_COMMENT = /("(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*')|\/\*[\s\S]*?(?:\*\/|$)/g;

/** A plain file name: no separators, no leading dot, no `..` (the `files/` derivation rule). */
const PLAIN_BASENAME = /^(?!.*\.\.)[A-Za-z0-9_-][A-Za-z0-9._-]*$/;

/** Why a request that reached the network sink fails the run. */
const SINK_REASON = "it passed request interception; the network sink stopped it";

/** Why an attempt to use a removed browser API fails the run. */
const API_REASON = "its traffic cannot be intercepted, so the design page may not use it";

/** Why an outside `favicon.ico` fails the run. */
const FAVICON_REASON = "an outside URL the renderer does not answer (the browser tool drops it unrouted)";

/** The page-side function a refused browser API reports through. */
const REFUSAL_BINDING = "__designRenderRefused";

// Every fulfilled response carries this: the embedded scripts and the
// pinned fonts are fetched cross-origin from the page's point of view.
const CORS = { "access-control-allow-origin": "*" };

/** One resource of the render manifest (decoded bytes travel base64). */
export interface ManifestResource {
  /** The raw manifest UUID the page's own markup references. */
  uuid: string;
  /** The entry's recorded mime type. */
  mime: string;
  /** The decoded payload bytes, base64. */
  content_base64: string;
}

/** One render manifest: `engine/render.py`'s output for one page. */
export interface RenderManifest {
  /** The manifest schema this renderer understands; anything else fails naming it. */
  schema_version: number;
  /** The page title (the stable map key). */
  title: string;
  /** The page's decoded shell HTML, bundler sections embedded. */
  shell_html: string;
  /** The page's embedded resources in nested-manifest order. */
  resources: ManifestResource[];
  /** The ext URLs (the jsdelivr provenance records) this page must never fetch. */
  cdn_urls: string[];
}

/** One pinned URL↔family pair of the project's font source. */
export interface FontPin {
  /** The exact Google-Fonts URL the pages reference. */
  url: string;
  /** The family the `@font-face` rule declares. */
  family: string;
}

/** The project's font source: one `fonts.css` plus a `files/` folder. */
export interface FontSource {
  /** The parsed pins: one per Google-Fonts `url()` of each `@font-face` rule. */
  pins: FontPin[];
  /** The `files/` folder holding the woff2 bytes. */
  filesDir: string;
}

/** One request the renderer refused, with the reason it must not be answered. */
export interface Refusal {
  /** The refused URL. */
  url: string;
  /** Why the renderer refused it (naming the URL is the contract). */
  reason: string;
}

/** One answered request: the bytes, their type, and an optional status. */
interface Fulfilled {
  body: Buffer | string;
  contentType: string;
  status?: number;
}

/** The outcome of routing one request: fulfilled from disk, or refused. */
type Answer = { kind: "fulfilled"; response: Fulfilled } | { kind: "refused"; refusal: Refusal };

/**
 * Options for {@link openPage}: the display settings of the design's
 * context. Omitted ones come from the test runner's configuration when
 * Playwright Test runs the render, else from Playwright's defaults.
 */
export type OpenPageOptions = Pick<
  BrowserContextOptions,
  "viewport" | "deviceScaleFactor" | "locale" | "timezoneId" | "colorScheme"
>;

/**
 * Read the project's font source: parse `fonts.css` and record `files/`.
 *
 * The CSS is the URL↔family record itself — each rule's `src:` names the
 * exact Google-Fonts URL the pages reference — and `files/` holds the
 * woff2 bytes named by each URL's last path segment (the same derivation
 * rules the shared Python contract enforces). Both halves read every
 * `url()` of every rule and ignore CSS comments.
 *
 * Args:
 *   dir: The font source folder holding `fonts.css` and `files/`.
 *
 * Returns:
 *   The parsed font source.
 *
 * Throws:
 *   Error: When `fonts.css` is missing; when no rule names a Google-Fonts
 *     URL (the source moved or was emptied — a loud failure, never a
 *     silent run on fallback fonts); or when two URLs share a file name
 *     (one would be silently answered with the other's bytes).
 */
export function loadFontSource(dir: string): FontSource {
  const cssPath = path.join(dir, "fonts.css");
  const css = readFileSync(cssPath, "utf-8").replace(
    CSS_STRING_OR_COMMENT,
    (_found, quoted: string | undefined) => quoted ?? " ",
  );
  const pins: FontPin[] = [];
  for (const block of css.match(FONT_FACE_BLOCK) ?? []) {
    const family = block.match(FONT_FAMILY_DECL);
    if (!family) continue;
    const familyValue = (family.slice(1).find((group) => group !== undefined) ?? "").trim();
    for (const url of block.matchAll(FONT_URL_DECL)) {
      const urlValue = (url.slice(1).find((group) => group !== undefined) ?? "").trim();
      if (/^https:\/\/fonts\.(?:googleapis|gstatic)\.com\//.test(urlValue)) {
        pins.push({ url: urlValue, family: familyValue });
      }
    }
  }
  if (pins.length === 0) {
    throw new Error(`${cssPath} holds no Google-Fonts @font-face pin; the font source moved or was emptied.`);
  }
  const names = new Map<string, string>();
  for (const { url } of pins) {
    const name = basenameFor(url);
    const other = names.get(name);
    if (other !== undefined && other !== url) {
      throw new Error(`${cssPath}: ${other} and ${url} share the file name '${name}'; one file cannot answer two faces.`);
    }
    names.set(name, url);
  }
  return { pins, filesDir: path.join(dir, "files") };
}

/**
 * Derive the `files/` name a pinned URL is served from.
 *
 * Only the last path segment becomes the name, so mid-URL dots cannot
 * traverse; a non-plain name cannot be resolved at all (the shared
 * contract refuses such a pin before a render ever runs).
 *
 * Args:
 *   url: The pinned URL.
 *
 * Returns:
 *   The file name under the font source's `files/`.
 */
export function basenameFor(url: string): string {
  return url.replace(/\/+$/, "").split("/").pop() ?? "";
}

/**
 * Route one request of the rendered page.
 *
 * Answered, from disk, exactly: the shell at the origin root; `/<uuid>`
 * requests with the matching embedded resource's bytes and the entry's
 * mime; every pinned Google-Fonts URL from the font source. Same-origin
 * paths naming neither the shell nor a resource get a plain 404 (the
 * browser's automatic `/favicon.ico` probe lands there — it is neither
 * answered from data nor a refusal). `data:`/`blob:` URLs never reach
 * this function (the route passes them through). Everything outside the
 * origin is refused naming the URL — the page's own jsdelivr/ext URLs
 * with the embedded-blob-broke message (R-B1: a live CDN fallback means
 * embedded-blob serving broke), every other URL as not answered. The
 * contract is about origins, not verbs: any method gets the same answer.
 *
 * Args:
 *   manifest: The page's render manifest.
 *   fontSource: The project's font source.
 *   url: The requested URL.
 *
 * Returns:
 *   The routing outcome: fulfilled from disk, or refused with its reason.
 */
export function answerFor(manifest: RenderManifest, fontSource: FontSource, url: string): Answer {
  const parsed = new URL(url);
  if (parsed.origin !== DESIGN_ORIGIN) {
    // The jsdelivr provenance URLs are the embedded-blob-serving
    // tripwire: the runtime must find every blob in the page's own
    // manifest, so a live CDN fetch means that serving broke.
    if (manifest.cdn_urls.includes(url)) {
      return {
        kind: "refused",
        refusal: {
          url,
          reason:
            "a live CDN fallback means embedded-blob serving broke — the page's embedded resources must answer these",
        },
      };
    }
    const pin = fontSource.pins.find((candidate) => candidate.url === url);
    if (pin) {
      const name = basenameFor(url);
      if (PLAIN_BASENAME.test(name)) {
        const file = path.join(fontSource.filesDir, name);
        if (existsSync(file)) {
          return { kind: "fulfilled", response: { body: readFileSync(file), contentType: "font/woff2" } };
        }
        return {
          kind: "refused",
          refusal: { url, reason: `the font source pins this URL but files/${name} is missing` },
        };
      }
      return {
        kind: "refused",
        refusal: { url, reason: `the font source pins this URL but its file name '${name}' is not a plain name` },
      };
    }
    if (/^https:\/\/fonts\.(?:googleapis|gstatic)\.com\//.test(url)) {
      return {
        kind: "refused",
        refusal: { url, reason: "no font pin answers this Google-Fonts URL — record it in the font source" },
      };
    }
    return { kind: "refused", refusal: { url, reason: "an outside URL the renderer does not answer" } };
  }
  if (parsed.pathname === "/") {
    return {
      kind: "fulfilled",
      response: { body: manifest.shell_html, contentType: "text/html; charset=utf-8" },
    };
  }
  const resource = manifest.resources.find((candidate) => candidate.uuid === parsed.pathname.slice(1));
  if (resource) {
    const contentType = resource.mime === "text/javascript" ? "text/javascript; charset=utf-8" : resource.mime;
    return {
      kind: "fulfilled",
      response: { body: Buffer.from(resource.content_base64, "base64"), contentType },
    };
  }
  return { kind: "fulfilled", response: { body: "not found", contentType: "text/plain", status: 404 } };
}

/**
 * Start the network sink: a loopback listener that forwards nothing.
 *
 * It is the design context's proxy, so whatever the browser sends past
 * request interception arrives here. The first line of each connection
 * names the target — `CONNECT host:port` for HTTPS and WSS, the full URL
 * for plain HTTP — which is recorded; the connection is then refused. A
 * connection that sends nothing asked for nothing and is not recorded.
 *
 * Args:
 *   blocked: The refusal list the targets are added to.
 *
 * Returns:
 *   The listening server and the proxy address that reaches it.
 */
async function startSink(blocked: Refusal[]): Promise<{ server: Server; url: string }> {
  const server = createServer((socket) => {
    // The browser may drop a refused connection mid-answer; that is no failure.
    socket.on("error", () => {});
    socket.once("data", (head) => {
      const target = head.toString("latin1").split("\r\n")[0].split(" ")[1] ?? "an unreadable request";
      blocked.push({ url: target, reason: SINK_REASON });
      socket.end("HTTP/1.1 403 Forbidden\r\nconnection: close\r\ncontent-length: 0\r\n\r\n");
    });
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  return { server, url: `http://127.0.0.1:${(server.address() as AddressInfo).port}` };
}

/**
 * Remove the browser APIs whose traffic neither seal can hold.
 *
 * WebRTC sends UDP around the proxy, and a WebTransport attempt fails
 * without reaching interception or the sink. Both are replaced, before
 * any page script runs, by a function that reports the attempt and
 * throws. Frames get the replacement; workers do not (a worker's
 * WebTransport cannot connect through the proxy, and goes unrecorded).
 *
 * Args:
 *   context: The design's context, before its first tab.
 *   blocked: The refusal list the attempts are added to.
 */
async function refuseUninterceptable(context: BrowserContext, blocked: Refusal[]): Promise<void> {
  await context.exposeBinding(REFUSAL_BINDING, (_source, target: string) => {
    blocked.push({ url: target, reason: API_REASON });
  });
  await context.addInitScript((binding: string) => {
    const scope = globalThis as unknown as Record<string, unknown>;
    for (const api of ["RTCPeerConnection", "webkitRTCPeerConnection", "WebTransport"]) {
      if (!(api in scope)) continue;
      Object.defineProperty(scope, api, {
        value: function refused(target?: unknown) {
          const report = scope[binding] as ((what: string) => unknown) | undefined;
          void report?.(typeof target === "string" ? target : api);
          throw new Error(`The design renderer refuses ${api}.`);
        },
      });
    }
  }, REFUSAL_BINDING);
}

/**
 * Open a design page offline, in a browser context made for it.
 *
 * The context is created here because its network seals can only be set
 * up with it, and because every request of the context is answered or
 * refused — it cannot be shared with the app side. Two seals: request
 * interception on the whole context (a popup's first request and a
 * WebSocket both pass tab-level routing), and a network sink as the
 * context's proxy for what interception misses (worker sockets,
 * shared-worker fetches and more). Proven on Playwright's default
 * headless Chromium; other browser builds send background requests of
 * their own, which would fail the run.
 *
 * The caller closes the returned context, which also closes the sink.
 * Refusals arrive as the page runs, so call {@link assertNoBlocked} after
 * the last measurement.
 *
 * Args:
 *   browser: The browser to open the design's context in.
 *   manifest: The page's render manifest (what is served and what is refused).
 *   fontSource: The project's font source (what answers the Google-Fonts URLs).
 *   options: Display settings of the context.
 *
 * Returns:
 *   The context, its tab, the answered URLs, and the list that collects
 *   every refusal.
 *
 * Throws:
 *   Error: When the manifest's schema version is unknown, or the context
 *     or page cannot be opened (nothing is left open).
 */
export async function openPage(
  browser: Browser,
  manifest: RenderManifest,
  fontSource: FontSource,
  options: OpenPageOptions = {},
): Promise<{ context: BrowserContext; page: Page; answered: string[]; blocked: Refusal[] }> {
  if (manifest.schema_version !== 1) {
    throw new Error(
      `The render manifest for '${manifest.title}' carries schema_version ${manifest.schema_version}; ` +
        "this renderer understands 1 — regenerate it with this engine's render.py.",
    );
  }
  const answered: string[] = [];
  const blocked: Refusal[] = [];
  const sink = await startSink(blocked);
  let opened: BrowserContext | undefined;
  try {
    // The proxy comes after the caller's options so that none can replace it; loopback is proxied too.
    const context = await browser.newContext({
      ...options,
      proxy: { server: sink.url, bypass: "<-loopback>" },
    });
    opened = context;
    context.once("close", () => sink.server.close());
    await context.route("**/*", async (route) => {
      const url = route.request().url();
      // data: and blob: URLs never leave the browser.
      if (url.startsWith("data:") || url.startsWith("blob:")) return route.continue();
      const answer = answerFor(manifest, fontSource, url);
      if (answer.kind === "refused") {
        blocked.push(answer.refusal);
        return route.abort();
      }
      answered.push(url);
      return route.fulfill({
        status: answer.response.status ?? 200,
        body: answer.response.body,
        contentType: answer.response.contentType,
        headers: CORS,
      });
    });
    // WebSockets never pass request routing; a handled socket that is not connected never leaves the browser.
    await context.routeWebSocket(/.*/, async (socket) => {
      blocked.push({ url: socket.url(), reason: "the renderer answers no WebSocket" });
      await socket.close();
    });
    await refuseUninterceptable(context, blocked);
    const page = await context.newPage();
    // Playwright drops any URL ending in /favicon.ico before routing, so the protocol is watched for it.
    const session = await context.newCDPSession(page);
    session.on("Network.requestWillBeSent", ({ request }) => {
      if (request.url.endsWith("/favicon.ico") && !request.url.startsWith(`${DESIGN_ORIGIN}/`)) {
        blocked.push({ url: request.url, reason: FAVICON_REASON });
      }
    });
    await session.send("Network.enable");
    // The same fixed clock the app side uses, so wall-clock text cannot differ between runs.
    await page.clock.setFixedTime(FROZEN_CLOCK);
    await page.goto(`${DESIGN_ORIGIN}/`);
    return { context, page, answered, blocked };
  } catch (error) {
    if (opened) await opened.close();
    else sink.server.close();
    throw error;
  }
}

/**
 * Fail when the design page asked for anything the renderer refuses.
 *
 * Args:
 *   blocked: The list {@link openPage} returned.
 *
 * Throws:
 *   Error: Naming every refused URL with its reason.
 */
export function assertNoBlocked(blocked: readonly Refusal[]): void {
  if (blocked.length > 0) {
    throw new Error(
      `The design page asked for ${blocked.length} URL(s) the renderer refuses: ` +
        blocked.map((refusal) => `${refusal.url} (${refusal.reason})`).join("; ") +
        ". A design refresh may have added one: pin it in the font source or the render manifest, or it must not be fetched.",
    );
  }
}

/**
 * Fail unless every needed font face of the design page is loaded.
 *
 * Uses `document.fonts.load()` per face: it forces the lazy load, returns no face
 * for a family that has no `@font-face` (the silent fallback this check exists
 * to catch) and rejects when the file cannot be fetched. It does not use
 * `document.fonts.ready` (hangs Firefox, see the predecessor's screenshot
 * helper) or `document.fonts.check()` (answers true for a family with no face).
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
 * Wait until the design's layout is unchanged across two animation frames.
 *
 * Called once the page has rendered, and again after its fonts are proven loaded,
 * because a font arriving can move text and everything below it. The root
 * selector is a parameter: the real DC pages and the fixture probe
 * both mount under `#dc-root` (M3b gave the probe the runtime's mount).
 *
 * Args:
 *   page: The design tab.
 *   rootSelector: The container whose descendants are snapshotted.
 *
 * Throws:
 *   Error: When no element sits under the selector, or the layout keeps
 *     changing for ten consecutive snapshots.
 */
export async function settleLayout(page: Page, rootSelector = "#dc-root"): Promise<void> {
  const snapshot = () =>
    page.evaluate(
      ({ selector }) =>
        new Promise<string>((resolve) =>
          requestAnimationFrame(() =>
            requestAnimationFrame(() =>
              resolve(
                JSON.stringify(
                  Array.from(document.querySelectorAll(`${selector} *`))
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
      { selector: rootSelector },
    );
  let previous = await snapshot();
  for (let attempt = 0; attempt < 10; attempt++) {
    const current = await snapshot();
    // An empty snapshot never changes, so it never counts as settled.
    if (current === previous && current !== "[]") return;
    previous = current;
  }
  if (previous === "[]") {
    throw new Error(`No element sits under '${rootSelector}', so there is no design layout to settle.`);
  }
  throw new Error("The design layout kept changing across animation frames and never settled.");
}
