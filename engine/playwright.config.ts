import { defineConfig, devices } from "@playwright/test";

// The offline renderer's L3 suite (DC-11): Chromium only — R-B2 says
// "Chromium in v1", the refusal contracts are browser-level facts, and
// the predecessor's multi-engine matrix returns with the engine CI
// (REQUIREMENTS M6c, R-G2) if it is needed at all.
export default defineConfig({
  testDir: ".",
  testMatch: ["render.spec.ts", "collector.spec.ts", "driver.spec.ts", "measure.spec.ts", "tokens.spec.ts"],
  workers: 1,
  // A stray test.only would silently shrink the run; CI refuses it (M6c).
  forbidOnly: !!process.env.CI,
  outputDir: "test-results",
  timeout: 60_000,
  use: {
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
