import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { expect, test, type Locator, type Page } from "@playwright/test";

// The generated design report, opened in a real engine (DC-16, M4b): the
// builder's own tests read the page as text; none of them runs its one
// script, so a refactor could break the page while they stay green. This
// spec does — the predecessor's carried check (KAN-281), adapted to the
// engine's report: three views, red numbered outlines, the unlisted-block
// dashes, the browser tabs, and the Content-Security-Policy holding. The
// report is built once by the global setup (a real sample run, plus a
// second browser's records so the tabs exist); DC_REPORT names it, and
// DC_REPORT_BROWSERS lists the engines that can open it. Design and the
// why: docs/SYSTEM_DESIGN-design-compare.md, section "M4b"; the
// requirements at .requirements/20261130T211834Z_m4b_report_comment/
// REQUIREMENTS.md (AC-10).
const REPORT = process.env.DC_REPORT ?? "";
const AVAILABLE = (process.env.DC_REPORT_BROWSERS ?? "").split(",");

// What the page collected while it ran: policy violations and uncaught errors.
type Watch = { violations: string[]; errors: string[] };

// A laptop without a browser skips it. Where the toolchain is required (CI sets DC_REQUIRE_TOOLCHAIN=1) it
// does not skip: the test runs, cannot start the browser, and fails, so a lost browser never passes (DC-22).
test.skip(
  ({ browserName }) => process.env.DC_REQUIRE_TOOLCHAIN !== "1" && !AVAILABLE.includes(browserName),
  "the browser is not installed; run `npx playwright install chromium firefox webkit`",
);

// Fails with a message that names the file, not with the browser's own "file not found".
function assertFile(file: string): void {
  if (!existsSync(file)) {
    throw new Error(`The design report is missing: ${file} (the global setup builds it from the sample run)`);
  }
}

/** Read the built report's HTML. */
function readReport(): string {
  assertFile(REPORT);
  return readFileSync(REPORT, "utf8");
}

// The listener is installed before any page script runs, so a violation raised
// while the page loads is seen; the console and uncaught errors are watched too.
async function openReport(page: Page, file: string): Promise<Watch> {
  assertFile(file);
  const watch: Watch = { violations: [], errors: [] };
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __violations: string[] }).__violations = seen;
    document.addEventListener("securitypolicyviolation", (event) => {
      seen.push(`${event.violatedDirective} ${event.blockedURI}`);
    });
  });
  page.on("pageerror", (error) => watch.errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && /content security policy|refused to/i.test(message.text())) {
      watch.violations.push(message.text());
    }
  });
  await page.goto(pathToFileURL(file).href);
  return watch;
}

// The script ran: a blocked script never sets the `js` class, so this is the
// primary signal; the policy events and script errors are extra.
async function checkScriptRan(page: Page, watch: Watch): Promise<void> {
  await expect(page.locator("html")).toHaveClass(/(^|\s)js(\s|$)/);
  expect(watch.errors, "uncaught script errors").toEqual([]);
  const fromPage = await page.evaluate(() => (window as unknown as { __violations: string[] }).__violations);
  expect([...watch.violations, ...fromPage], "Content-Security-Policy violations").toEqual([]);
}

// The one view a screen shows right now: the script hides the others.
function shownView(section: Locator): Locator {
  return section.locator(".view:not([hidden])");
}

// Three screens stand for all: the first, the first that has an outline or an unlisted-block dash (both must
// disappear in the difference view and come back in side by side) and the last. The mode and tab code is one
// piece of script for every view, and walking every screen of a real report took over 90 s in Firefox.
async function sampleScreens(page: Page): Promise<Locator[]> {
  const ids = await page.evaluate(() => {
    const withViews = Array.from(document.querySelectorAll("section.screen")).filter((s) => s.querySelector(".view"));
    const withMark = withViews.find((s) => s.querySelector(".box, .dash"));
    const picked = [withViews[0], withMark, withViews[withViews.length - 1]].filter((s) => s !== undefined);
    return Array.from(new Set(picked.map((s) => s.id)));
  });
  expect(ids.length, "the report has no screen with pictures").toBeGreaterThan(0);
  return ids.map((id) => page.locator(`section#${id}`));
}

// The three modes change the pair's mode, the pressed button, and what is drawn.
async function checkModes(page: Page): Promise<void> {
  let sawDash = false;
  for (const section of await sampleScreens(page)) {
    const view = shownView(section);
    await expect(view).toHaveCount(1);
    const pair = view.locator(".pair");
    const design = pair.locator("figure.pic", { hasText: "Design" });
    const real = pair.locator("figure.pic", { hasText: "Real page" });
    const button = (name: string) => view.getByRole("button", { name, exact: true });

    // A screen that matches its design has no outline anywhere, and the hiding rule would then go unproved.
    // The rule is CSS, so a stand-in built like the builder's own outline (a div.box with a span, positioned by
    // percentages inside the picture's frame) proves the engine applies it. Real outlines are used whenever the
    // report has them, so every sampled view has an outline from here on. The same for a dash: the sample's
    // blocks may all be listed, so a stand-in dash proves the dash rule where the report has none of its own.
    if ((await view.locator(".box").count()) === 0) {
      await design.evaluate((figure) => {
        const box = document.createElement("div");
        box.className = "box";
        box.setAttribute("style", "left:0%;top:0%;width:10%;height:10%");
        box.appendChild(document.createElement("span")).textContent = "stand-in";
        const frame = figure.querySelector(".frame");
        if (!frame) throw new Error("the design figure has no .frame to hold an outline");
        frame.appendChild(box);
      });
    }
    if ((await view.locator(".dash").count()) === 0) {
      await design.evaluate((figure) => {
        const dash = document.createElement("div");
        dash.className = "dash";
        dash.setAttribute("style", "left:40%;top:40%;width:10%;height:10%");
        const frame = figure.querySelector(".frame");
        if (!frame) throw new Error("the design figure has no .frame to hold a dash");
        frame.appendChild(dash);
      });
    }

    await button("Overlay").click();
    await expect(pair).toHaveAttribute("data-mode", "overlay");
    await expect(button("Overlay")).toHaveAttribute("aria-pressed", "true");
    await expect(button("Side by side")).toHaveAttribute("aria-pressed", "false");
    await expect(button("Difference")).toHaveAttribute("aria-pressed", "false");
    await expect(view.locator("p.how")).toBeHidden();
    await view.locator("input.mix").fill("20");
    await expect(real).toHaveCSS("opacity", "0.2");
    await view.locator("input.mix").fill("80");
    await expect(real).toHaveCSS("opacity", "0.8");

    // The blend is a fixed one: the slider, moved in the overlay, must not weaken it.
    await button("Difference").click();
    await expect(pair).toHaveAttribute("data-mode", "difference");
    await expect(button("Difference")).toHaveAttribute("aria-pressed", "true");
    await expect(button("Overlay")).toHaveAttribute("aria-pressed", "false");
    await expect(real).toHaveCSS("mix-blend-mode", "difference");
    await expect(real).toHaveCSS("opacity", "1");
    await expect(design).toHaveCSS("mix-blend-mode", "normal");
    await expect(pair).toHaveCSS("filter", "brightness(3)");
    // Red outlines and the unlisted-block dashes are hidden here; proved only where the view has
    // some (side by side below shows them again, so it was the difference view that hid them).
    const outlines = await view.locator(".box").count();
    const dashes = await view.locator(".dash").count();
    if (dashes > 0) sawDash = true;
    await expect(view.locator(".box:visible")).toHaveCount(0);
    await expect(view.locator(".dash:visible")).toHaveCount(0);
    await expect(view.locator("p.how")).toBeVisible();

    await button("Side by side").click();
    await expect(pair).toHaveAttribute("data-mode", "side");
    await expect(button("Side by side")).toHaveAttribute("aria-pressed", "true");
    await expect(real).toHaveCSS("mix-blend-mode", "normal");
    await expect(pair).toHaveCSS("filter", "none");
    await expect(view.locator("p.how")).toBeHidden();
    if (outlines > 0) {
      await expect(view.locator(".box:visible")).toHaveCount(outlines);
    }
    if (dashes > 0) {
      await expect(view.locator(".dash:visible")).toHaveCount(dashes);
    }
    // Side by side means two places: the design ends where the page begins.
    const left = await design.boundingBox();
    const right = await real.boundingBox();
    expect(left && right && left.x + left.width <= right.x + 1, "side by side: the pictures overlap").toBe(true);
  }
  expect(sawDash, "no sampled view has an unlisted-block dash, so hiding them was not tested").toBe(true);
}

test.describe("the generated design report", () => {
  test("the script runs and the page raises no policy violation or script error", async ({ page }) => {
    const watch = await openReport(page, REPORT);
    await checkScriptRan(page, watch);
  });

  test("the three mode buttons and the slider change what is shown", async ({ page }) => {
    const watch = await openReport(page, REPORT);
    await checkModes(page);
    // Pressing everything must not have raised an error or a violation either.
    await checkScriptRan(page, watch);
  });

  test("the browser tabs switch the visible view and dim what that browser does not show", async ({ page }) => {
    await openReport(page, REPORT);
    const withTabs = await page.locator("section.screen", { has: page.locator(".tabs button") }).all();
    expect(withTabs.length, "no screen has browser tabs (the global setup adds a second browser's records)").toBeGreaterThan(0);
    // The first and the last screen with tabs (see sampleScreens for why not every screen).
    for (const section of withTabs.length > 1 ? [withTabs[0], withTabs[withTabs.length - 1]] : withTabs) {
      const tabs = await section.locator(".tabs button").all();
      for (const tab of tabs) {
        const project = (await tab.getAttribute("data-project")) ?? "";
        await tab.click();
        await expect(tab).toHaveAttribute("aria-pressed", "true");
        await expect(shownView(section)).toHaveCount(1);
        await expect(shownView(section)).toHaveAttribute("data-project", project);
        for (const item of await section.locator(".diffs li").all()) {
          const shown = ((await item.getAttribute("data-in")) ?? "").split(" ").includes(project);
          if (shown) {
            await expect(item).not.toHaveClass(/(^|\s)dim(\s|$)/);
          } else {
            await expect(item).toHaveClass(/(^|\s)dim(\s|$)/);
          }
        }
      }
    }
  });

  test("every picture is shown once, whatever the mode", async ({ page }) => {
    await openReport(page, REPORT);
    // One call per question: the page holds dozens of large pictures, so a call per picture is slow.
    const perView = await page.evaluate(() =>
      Array.from(document.querySelectorAll(".view")).map((view) => view.querySelectorAll("img").length),
    );
    expect(perView.length, "the report has no view").toBeGreaterThan(0);
    expect(perView.every((count) => count === 2), "every view holds exactly two pictures").toBe(true);
    const before = await page.locator("img").count();
    expect(before, "no picture sits outside a view").toBe(perView.length * 2);
    // Decoded: a data URI refused by the policy or a broken picture has no width.
    await expect
      .poll(() => page.evaluate(() => Array.from(document.images).every((img) => img.complete && img.naturalWidth > 0)), {
        timeout: 30_000,
      })
      .toBe(true);
    for (const section of await sampleScreens(page)) {
      const view = shownView(section);
      for (const name of ["Overlay", "Difference", "Side by side"]) {
        await view.getByRole("button", { name, exact: true }).click();
        await expect(page.locator("img")).toHaveCount(before);
      }
    }
  });
});

// Canaries: the checks above are only worth having if they FAIL on a broken
// page. Each canary breaks a copy of the real report in one way and demands that
// the matching check reports it, in every engine, on every run.
test.describe("the checks catch a broken page", () => {
  /** The page's one inline script, or an empty string. */
  function scriptOf(html: string): string {
    const match = /<script>([\s\S]*?)<\/script>/.exec(html);
    expect(match, "the report has no inline script").not.toBeNull();
    return match ? match[1] : "";
  }

  /** The script's hash as the Content-Security-Policy names it. */
  function hashOf(script: string): string {
    return createHash("sha256").update(script, "utf8").digest("base64");
  }

  test("a script that does not match its hash is caught", async ({ page }, testInfo) => {
    const html = readReport();
    // The policy sits in an attribute, so the builder escapes its quotes: the hash is searched without them.
    const good = hashOf(scriptOf(html));
    expect(html.split(`sha256-${good}`).length, "the page names its script by hash, once").toBe(2);
    const wrong = (good.startsWith("A") ? "B" : "A") + good.slice(1);
    const file = testInfo.outputPath("wrong-hash.html");
    // Function replacers: a "$" in a future script or hash must not be read as a replacement pattern.
    writeFileSync(file, html.replace(`sha256-${good}`, () => `sha256-${wrong}`));
    const watch = await openReport(page, file);
    // Named by its message: it must fail because the script did not run, not for some other reason.
    await expect(checkScriptRan(page, watch)).rejects.toThrow(/toHaveClass/);
  });

  test("a script with a listener removed is caught, though its hash is right", async ({ page }, testInfo) => {
    const html = readReport();
    const script = scriptOf(html);
    const listener = "button.addEventListener('click'";
    expect(script.split(listener).length, "the mode listener appears once").toBe(2);
    const broken = script.replace(listener, "button.addEventListener('keyup'");
    const rewritten = html
      .replace(script, () => broken)
      .replace(`sha256-${hashOf(script)}`, () => `sha256-${hashOf(broken)}`);
    const file = testInfo.outputPath("no-mode-listener.html");
    writeFileSync(file, rewritten);
    const watch = await openReport(page, file);
    // The page still runs and the policy is satisfied, so this check passes ...
    await checkScriptRan(page, watch);
    // ... and the one that presses the buttons is the one that notices.
    await expect(checkModes(page)).rejects.toThrow(/data-mode/);
  });
});
