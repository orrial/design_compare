import { defineConfig, devices } from "@playwright/test";

// Design-report browser check (KAN-281, A15e): opens the generated report
// (e2e/design-compare/report/design-report.html) in a real engine and proves
// its one script still works. It runs from its own config because CI builds the
// report AFTER the default run (the judge and the builder read that run's
// output), and because the default config is pinned by contract tests that
// forbid a new ignore rule. There is no web server: the page is a file.
//
// outputDir is its own on purpose: Playwright empties it at the start of a run,
// and the default run keeps its failure traces in e2e/test-results/ for the
// failures-only upload. Pins are guarded by
// tests/integration/test_e2e_design_compare_ci_contract.py — edit both together.
export default defineConfig({
  testDir: "./report_tests",
  outputDir: "./report-test-results",
  workers: process.env.CI ? 1 : undefined,
  // The page is one file of several megabytes (every picture is embedded) and
  // the mode check walks every screen, so the default 30 s is tight for the
  // slower engines.
  timeout: 90_000,
  use: {
    trace: "retain-on-failure",
  },
  // The three desktop engines, not only Chromium: the page is static, so an
  // engine costs seconds, and a blend mode is the kind of feature engines differ on.
  projects: [
    { name: "chromium-desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox-desktop", use: { ...devices["Desktop Firefox"] } },
    { name: "webkit-desktop", use: { ...devices["Desktop Safari"] } },
  ],
});
