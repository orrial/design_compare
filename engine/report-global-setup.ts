import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { chromium, firefox, webkit } from "@playwright/test";

/**
 * Build the report the browser check opens (DC-16, M4b): one real sample
 * run, then a second browser's records so the page carries browser tabs.
 * The run is the workflow's own command on the sample project, so the check
 * opens what a run actually produces. The second browser's records are the
 * first browser's, renamed — the check is about the page, not the pipeline,
 * and the predecessor's check ran against a real three-engine report, which
 * v1's single-browser sample cannot produce. The report's path and the
 * installed browsers ride to the spec through the environment.
 */
const ROOT = path.resolve(__dirname, "..");
const SAMPLE = path.join(ROOT, "engine", "samples");

/** Build the report once and hand its path and the installed browsers to the spec. */
export default async function globalSetup(): Promise<void> {
  // A browser whose executable is missing cannot open anything: name the
  // missing ones so the spec can skip them with the stated reason.
  const engines = { chromium, firefox, webkit } as const;
  const available = (Object.keys(engines) as Array<keyof typeof engines>).filter((name) => {
    try {
      return existsSync(engines[name].executablePath());
    } catch {
      return false;
    }
  });
  process.env.DC_REPORT_BROWSERS = available.join(",");
  if (available.length === 0) {
    console.warn(
      "report check: no browser is installed; every project will skip (install with: npx playwright install chromium firefox webkit)",
    );
    return;
  }

  // The sample run: the workflow's exact command, into a temporary folder.
  const work = mkdtempSync(path.join(tmpdir(), "dc-report-"));
  const measure = path.join(work, "measure");
  const out = path.join(work, "report");
  const ran = spawnSync(
    "python",
    [path.join(ROOT, "engine", "run.py"), SAMPLE, "--measure-dir", measure, "--out-dir", out],
    { cwd: ROOT, encoding: "utf-8" },
  );
  if (ran.status !== 0) {
    throw new Error(`the sample run failed (${ran.status}): ${ran.stderr || ran.stdout}`);
  }

  // The second browser: the same measurements under another name, so the
  // judge adds its screen results to fidelity.json and the page grows browser tabs.
  const body = JSON.parse(readFileSync(path.join(measure, "chromium.measure.json"), "utf-8")) as {
    project: string;
    screens: { images: { design: string; app: string } }[];
  };
  body.project = "firefox";
  for (const screen of body.screens) {
    for (const side of ["design", "app"] as const) {
      const name = screen.images[side].replace("chromium", "firefox");
      copyFileSync(path.join(measure, screen.images[side]), path.join(measure, name));
      screen.images[side] = name;
    }
  }
  writeFileSync(path.join(measure, "firefox.measure.json"), JSON.stringify(body, null, 2) + "\n");
  const judged = spawnSync(
    "python",
    [path.join(ROOT, "engine", "judge.py"), "--config", path.join(SAMPLE, "design-compare.json"), "--measure-dir", measure, "--out-dir", out],
    { cwd: ROOT, encoding: "utf-8" },
  );
  if (judged.status !== 0) {
    throw new Error(`the judge's second pass failed (${judged.status}): ${judged.stderr || judged.stdout}`);
  }
  // The page the run built shows one browser; with the second browser's
  // records judged, the report stage builds it again — now with the tabs.
  const rebuilt = spawnSync(
    "python",
    [
      "-c",
      "import sys; sys.path.insert(0, 'engine'); import run; run.build_reports(r'" +
        out.replace(/\\/g, "\\\\").replace(/'/g, "\\'") +
        "', r'" +
        measure.replace(/\\/g, "\\\\").replace(/'/g, "\\'") +
        "')",
    ],
    { cwd: ROOT, encoding: "utf-8" },
  );
  if (rebuilt.status !== 0) {
    throw new Error(`the report stage's second pass failed (${rebuilt.status}): ${rebuilt.stderr || rebuilt.stdout}`);
  }
  process.env.DC_REPORT = path.join(out, "design-report.html");
}
