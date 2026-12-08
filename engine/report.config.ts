import { defineConfig, devices } from "@playwright/test";

// The report's real-browser check (DC-16, M4b): the engine-built report,
// opened in Chromium, Firefox and WebKit — the predecessor's carried check
// (KAN-281). A separate config keeps the engine's single-browser measuring
// suites untouched; the three projects here run only this spec. The report
// itself is built once by the global setup (a real sample run), so the check
// opens what a run actually produces, never a stand-in. Where a browser is
// not installed the spec skips with a stated reason; CI's browser job (DC-22)
// installs all three.
export default defineConfig({
  testDir: ".",
  testMatch: ["report.spec.ts"],
  globalSetup: "./report-global-setup.ts",
  workers: 1,
  // A stray test.only would silently shrink the run; CI refuses it (M6c).
  forbidOnly: !!process.env.CI,
  outputDir: "test-results-report",
  timeout: 120_000,
  use: {
    trace: "retain-on-failure",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit", use: { ...devices["Desktop Safari"] } },
  ],
});
