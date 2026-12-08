# Local development and the parity limit

BLUF: run the engine and its tests on your own machine the way CI does.
CI's Linux result is the authority. A laptop and CI write the **same
`fidelity.json`** only when they share the same fonts and the same browser
build (decision D-1, requirement R-G3).

## What CI uses (and what you need)

| Piece | Version | Where it is pinned |
|---|---|---|
| Runner image | `ubuntu-26.04` | `ci.yml`, `design-compare.yml` (pins the release, not its weekly contents) |
| Python | 3.12 in CI; code targets 3.11 | `ci.yml`; `ruff.toml` (`target-version`) |
| Node | 24 | `ci.yml` |
| Browser tooling | Playwright 1.64.0, TypeScript 7.0.2 | `engine/package.json` + lockfile |
| Linter | ruff 0.17.0 | `ci.yml` (`pip install ruff==0.17.0`), `ruff.toml` |
| GitHub actions | full commit SHA + `# vX.Y.Z` comment | `ci.yml`; the CI contract test checks each one |

On Windows, use Python 3.11 or 3.12. A few suites fail on a Windows
checkout for known local reasons (very long test ids; CRLF line endings). If
CI is green, trust CI.

## Run everything the way CI does

From the repo root:

    python -m pip install pytest hypothesis pyyaml cryptography
    cd engine && npm ci && npx playwright install chromium && cd ..
    set DC_REQUIRE_TOOLCHAIN=1          (PowerShell: $env:DC_REQUIRE_TOOLCHAIN = "1")
    python -m pytest -q <the suite list in .github/workflows/ci.yml>

- `DC_REQUIRE_TOOLCHAIN=1` turns "browser missing, test skipped" into a
  failure. Leave it unset for a quick local run; CI always sets it.
- Browser tests: `cd engine && npm test`. Type check: `npm run typecheck`.
- Report check in three browsers: `npx playwright install chromium firefox webkit`,
  then `npx playwright test --config=report.config.ts`.
- Lint: `ruff check .` (after `pip install ruff==0.17.0`).

## The pinned sample run (the parity proof)

`tests/fixtures/sample-run/fidelity.json` is a real run of the sample project,
committed. Every machine must reproduce it byte for byte. The run date is fixed
at 2026-12-01 so the file does not change from day to day.

When a change moves a number **on purpose** (the sample, the judge, a browser
upgrade):

1. `python scripts/record_sample_run.py`
2. Read the diff of `tests/fixtures/sample-run/`. Every changed number needs a
   reason.
3. Commit the new files with the change that caused them.

If CI disagrees with what your laptop recorded, CI wins. The failing job
uploads the file it actually wrote (artifact `actual-fidelity`). To save the
same file locally, set `DC_ACTUAL_OUTPUT_DIR` to a folder before the test.

## Where parity can break (the stated limit)

- **Fonts.** A different font changes text widths. The planned remedy is to
  ship the fonts with the project's export so every machine draws the same
  text; that remedy is **untested** (recorded, not proven).
- **Browser build.** Playwright's pinned Chromium is the reference. Another
  build can round a pixel differently.
- **Math library.** A result sitting exactly between two roundings could differ
  by platform. None has been seen.
- **The run date.** `fidelity.json` records the run's date (`as_of`) and the
  age of each design refresh (`age_days`). Two runs on different days differ
  unless the date is injected. The sample recorder and the tests inject
  2026-12-01; a real run uses today's UTC date, so only the sample's pinned
  file is expected to be byte-stable across days. The dry-run check forgives
  `as_of` only, never `age_days`.
- **macOS.** Local runs on a Mac are **untested** (decision D-4). There is no
  Mac CI job.
- **Runner image contents.** `ubuntu-26.04` pins the release; GitHub refreshes
  the packages inside it weekly. If CI turns red with no code change, compare the
  uploaded `actual-fidelity` file first.

What never differs by machine: line endings (`fidelity.json` is always written
with LF), the project's location on disk (only repo-relative paths are
recorded), and the order canvases are read in (sorted by folder name).

## Engine releases

Tag a release `v` + the version in `ENGINE_VERSION` (today `v0.1.0`).
The lint job fails a tag that does not match. Installers pin the **commit** that
tag points to, so a pin bump is a one-line, reviewable change.
