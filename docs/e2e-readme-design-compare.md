# Design comparison — e2e README excerpt

Excerpted from the uml_tool repository's `e2e/README.md` (commit a0848e1,
2026-11-24, worktree carol), section "Design comparison for exported pages
(KAN-227, readable report KAN-278)", lines 882-945. The full original is
`e2e/README.md` in this folder; surrounding sections describe the rest of the
e2e suite, which this product does not need.

---

## Design comparison for exported pages (KAN-227, readable report KAN-278)

Claude Design exports of the console and the sign-in page live in `design/console/`. This check puts
each design screen **the owner has marked** next to the real page and reports where they differ: where
a block sits, how big it is, and how far its background and border colours are from the design's (CIEDE2000,
"ΔE"). Text is never compared. It is **advisory**: a difference is a row in the pull-request comment
("Design fidelity"), never a red check. Only a broken pipeline (the design does not render, a font face is
missing, an outside request, a stale design selector) fails the run. Reasoning and the departures from the
ticket: `.system_design/SYSTEM_DESIGN.md`, "Design comparison for exported pages".

- **The map, `e2e/design_compare/screens.json`.** One entry per design screen and state: the real route, the
  origin (`public` or `seeded`) and fixture customer, and a `marked` switch. **Marking a screen is the owner's
  decision**: set `marked` to `true` and give it `regions` (a design selector and an app selector for each block
  to compare). Today only `overview` and `signin` are marked; a screen with no real page yet says why
  (`no_counterpart`). A contract test keeps the map honest (routes exist, customers exist, marked screens
  have regions, unmarked ones have none).
- **Run it locally.** From `e2e/`, measure (the config starts both portals):
  `npx playwright test tests/design_compare.spec.ts --project=chromium-desktop --workers=1`
  (the design pages are heavy: Firefox and WebKit time out on a slow machine with parallel workers). From the repo root, judge:
  `python e2e/scripts/design_compare.py`, then build the readable page with
  `python e2e/scripts/design_compare_report.py`. Measurements land in `e2e/design-compare/measure/` (with a PNG of
  each side), the verdicts in `e2e/design-compare/report/` (`summary.json` and one `<project>.fidelity.json`
  per project) and the page in `e2e/design-compare/report/design-report.html`. Both folders are git-ignored.
  Preview the comment section with
  `python e2e/scripts/pr_feedback.py ... --fidelity-dir e2e/design-compare/report --dry-run` (add
  `--report-url` to see the link wording; without it the sentence names the artifact and links the run).
- **Tolerances.** 8 px for layout and ΔE 3.0 for colour are **starting values**, set per region in the map
  (`layout_px` as a number or per axis, `null` switches an axis off; `delta_e`). The owner approved them as
  starting values on 2026-11-07; expect to tune them after the first real comment. `colours: false` skips the colour check of a
  wrapper that paints nothing in one version; `relative_to` compares a position from another region's corner.
- **The design renders offline.** The design pages fetch React, Babel and fonts from the internet; the helper
  `helpers/design_render.ts` answers exactly those from `e2e/node_modules` and the portal's own font files, and
  fails the run, naming the URL, on any other outside request. When a design refresh changes the runtime
  versions, move the three pins in `e2e/package.json` with it (a contract test fails until they agree).
- **Phones are not compared.** The design has one desktop layout, so the two phone projects record the marked
  screens as "not compared" with that reason.
- **In the comment.** Each screen gets a title, its verdict and up to four plain lines ("Top bar is 10 px
  shorter than in the design", with the browsers that show it); the rest are "and N more in the report". There
  is no table and no raw number. The same difference in three browsers is one line; numbers are whole
  pixels. The section has its own share of GitHub's size limit. One constant, `FIDELITY_CREATES_COMMENT` in
  `pr_feedback.py`, decides whether differences alone create the comment (as built: yes) or only update an
  existing one. CI uploads the folder as the `design-compare-report` artifact (14 days).
- **The readable report (KAN-278).** `report/design-report.html` is one self-contained page: for each screen
  and browser the design and the real page side by side (or one over the other with a slider), red numbered
  outlines on the blocks that differ, the same plain sentences as the comment, and what matches and what was
  checked. It makes no outside request and is advisory like the rest. To read it: open the comment's link
  (the artifact is a zip, so download it, unzip it and open `report/design-report.html`). The words come from
  one place, `e2e/scripts/design_plain.py`, so the page and the comment cannot disagree; the display names
  (`title` per screen, `label` per region, in `screens.json`) are plain wording the owner can edit.
- **The difference view and the report's browser test (KAN-281).** The report has a third button, *Difference*:
  the design and the real page laid over each other so only what differs is bright. It needs no list, so a block
  nobody put in `screens.json` (the third card at the top of the design's Overview, which the page does not have) shows up by itself.
  Dark means the same; text and font smoothing also show as thin bright edges, so look for solid blocks. It finds
  solid blocks, not subtle shades (a light card on white looks nearly black); the numbered list is the precise
  reading. A spec opens the finished page in Chromium, Firefox and WebKit and checks that the page's one script
  works: no Content-Security-Policy violation or script error, the mode buttons and slider change what is shown,
  the browser tabs switch, every picture is shown once. Two canaries break a copy of the page (a wrong script
  hash; a listener removed) and require the checks to fail. It runs after the report is built, from its own
  config, because the default run finishes before the report exists:
  `cd e2e && npx playwright test --config=playwright.report.config.ts` (builds nothing: run
  `python e2e/scripts/design_compare_report.py` first, or point `DESIGN_REPORT` at a page; a relative path is
  taken from `e2e/`). Its results go to `e2e/report-test-results/`. In CI a broken page fails the job; a
  difference between the design and the console never does.

