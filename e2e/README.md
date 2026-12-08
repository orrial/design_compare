# Orrial e2e — Playwright TypeScript suite

Browser-level tests for the Orrial portal. Scaffolded by KAN-202 on the
automated frontend testing epic (KAN-198), after the owner approved the
testing defaults in KAN-201.

## Approved testing defaults (decision KAN-201, 2026-10-12)

1. **Framework:** TypeScript Playwright, package rooted at `e2e/`. The app
   stays Python; Node tooling is scoped to this package.
2. **Browser/device matrix — 5 projects:** Chromium, Firefox, WebKit at
   desktop viewport, plus one iPhone profile and one Pixel profile.
3. **Visual source of truth:** the Orrial design system in Claude Design,
   committed as `design/orrial/` (KAN-198 H6; KAN-214 made it the token
   source). Conformance is enforced by the design-token checks (KAN-198
   A11/A12), **not** a per-page pixel script. Full-page comparison applies
   only to pages with a design export (optional H8/A15).

### Descriptor choice (delegated to this ticket by KAN-201)

`Desktop Chrome`, `Desktop Firefox`, `Desktop Safari` (all pin the
1280×720 desktop viewport), `iPhone 14`, `Pixel 7`. Chosen as the stable
mid-line descriptors — recognisable, not bleeding-edge, and the same
profiles the later screenshot baseline (KAN-206) will freeze.

## What runs where

- **CI (every PR except documents-only ones):** the `e2e-playwright` job in
  `.github/workflows/ci.yml` is skipped when every changed file is under
  `docs/`, `.system_design/`, `.requirements/` or `eval/`, or is a root-level `.md`
  file (KAN-264, decided by `scripts/ci_browser_scope.py`; anything else, and
  any doubt, runs it; a skipped job reports success). Otherwise it runs inside the official pinned image
  `mcr.microsoft.com/playwright:v1.64.0-resolute` (Ubuntu 26.04, pinned by digest — the
  image ships both the browsers and Node, so one digest pins the whole
  runtime). Steps: `npm ci`, then `npx playwright test`; the portal boots
  automatically via the Playwright `webServer` (see below). Single worker
  under CI. Between `npm ci` and the tests, one step proves the Playwright
  agents' MCP launch line (`.mcp.json`) still resolves (KAN-208).
- **Locally:** `npm ci`, then `npx playwright test`. Node 20+ required
  (1.64.0's engine floor). Browsers are NOT installed by `npm ci` — run
  `npx playwright install chromium firefox webkit` once. Editors that
  typecheck may want `npm i -D @types/node` (not committed; the suite
  itself never typechecks — Playwright transpiles).

### The app under test

The `webServer` in `playwright.config.ts` boots the **real portal** —
`create_app()`, the production boot path — on the in-memory store backend
(`ENTITLEMENT_STORE_BACKEND=memory`), via
`e2e/scripts/serve_portal.py`. The launcher exists because the portal's
import closure spans workspace members (a fact the root `conftest.py`
records for pytest that `uv run` does not reproduce); its mount list is
kept set-equal to the root conftest's by
`tests/integration/test_e2e_scaffold_contract.py`.

The server env also sets `PORTAL_COMPONENT_GALLERY=true` (KAN-207), which
registers the non-production component gallery at `/dev/components` — every
shared macro in every state, each in a `gallery-<macro>-<state>` wrapper.
Scope selectors by wrapper (the bare frame's header renders its own
`o-logo`). Locally, `reuseExistingServer` is on: a stale server on port 8931
started without the switch serves a 404 there — stop it and rerun.

The server env uses dummy OAuth credentials and a fresh, never-committed
Fernet session key per run. This server (port 8931) only serves public pages;
signed-in pages are driven on the second, seeded portal (port 8932, below).

## First run in a fresh worktree (KAN-255)

The first `npx playwright test` in a new worktree has no `.venv`, so the `webServer`'s `uv run` first builds
the environment (46 packages, including the local portal package) **inside** the 120-second `webServer`
window. Measured on the Windows development box, with both portals starting together: 21-41 s when uv's
download cache is warm, 71-93 s when it is cold. A cold or busy machine can therefore run out of window.
The first run in a brand-new worktree timed out once, on 2026-10-21; that exact cause was not reproduced.
Nothing is hung and nothing is wrong with the portal: with the environment built, a boot takes 6-9 s.

**On a cold first run, build the environment once before Playwright**, from the repo root, in the same
shell you will run the tests from:

```
uv run --package uml-service-portal python e2e/scripts/dump_routes.py --check
```

This is the line CI runs before the browser step (and it checks the route manifest as a bonus). Use this
form, not `uv sync`: `uv sync` is exact where `uv run` is not, so it is a different call and need not
build what the run uses. The same step covers the billing-live suite, which uses the same `uv run
--package` prefix. If the shell sets `UV_PYTHON`, `UV_PROJECT_ENVIRONMENT` or `VIRTUAL_ENV`, set the same
values for the pre-warm and the run.

What a slow but healthy boot looks like: uv prints its own lines first (`Creating virtual environment`,
`Installed 46 packages`), then each launcher prints one line when its Python side is up. Playwright
shows it with a `[WebServer]` prefix, for example (the seconds vary)
`serve_portal: app built in 0.7s, starting to listen on http://127.0.0.1:8931`, and the matching
`serve_portal_seeded: ...` line for 8932. Its seconds cover building the app only, not imports or uv.
If uv's lines have finished and the launcher line has not appeared, the Python side is still importing
or has crashed: start the launcher by hand (the `webServer` command from the repo root) to see why.
Please do not raise the `webServer` timeout to get past a cold run: the 120 s value is CI's budget and
is pinned by tests; the pre-warm is the fix.

**Python 3.14.** A worktree may end up on 3.14 (it did on the box measured). That works:
the portal boots on Python 3.14.6 (cold and warm) and `tests/smoke.spec.ts` passes on it. Python 3.13
measured the same speed. CI uses its own interpreter (3.11) and `requires-python` is `>=3.11`, so no pin is
needed. Not measured: the one-time cost of uv downloading an interpreter that is not installed yet.

## Signed-in fixtures: the seeded portal (KAN-205)

Signed-in console pages need a customer, repositories and a quota state. A
**second portal** (`scripts/serve_portal_seeded.py`, port **8932**, loopback
only) is still `create_app()` with its injection seams filled: pre-seeded
in-memory stores, an offline GitHub repository directory, an offline billing
bundle that refuses to reach Stripe, a fixed clock (2026-01-01 12:00 UTC) and
its own throwaway session key. Data lives in `scripts/seed_fixtures.py`;
identities in `fixtures/personas.json`.

| Customer | Plan | What it shows |
| --- | --- | --- |
| `active` | Individual (paid) | three repositories: one analysed, one re-analysing (freshness **and** progress line), one unsupported language; a live and a revoked token; some usage |
| `quota` | Free, at the commit cap | quota banner, Usage at 60 of 60, a paused repository |
| `fresh` | Free, nothing connected | GitHub lists a Python repository (connectable) and a Rust-only one (unsupported-language failure) |

**Per-project copies (KAN-277).** Every Playwright project sends its own name
as the `x-e2e-lane` header on every request (project-level `extraHTTPHeaders`
in `playwright.config.ts`), and the seeded portal keeps FIVE sealed copies of
the same fixture data — one per project — routing each request by that header
(`scripts/serve_portal_seeded.py`: known lane → its copy; unknown lane → 400;
no header → a readable 200, which is what the readiness probe and a plain
`curl` receive). A journey that writes state in one project is therefore
invisible to the others. The per-persona login files are unchanged and valid on
every lane. Mutating journeys that use this live in
`tests/console/deferred-repo-actions-active.spec.ts` and assume `workers: 1`
(the CI default): locally, run the suite single-worker or accept that a
mutating lane may be read concurrently. A failed local run on a reused server
can leave that lane mutated; the Disconnect test's arrange step reconnects a
leftover disconnected row on the next run, or just restart 8932.

**Signing in.** There is no test-login route anywhere. When the seeded portal
starts it seals one session cookie per customer with the portal's own codec
and writes it to `e2e/.auth/<customer>.json` (git-ignored). A spec signs in
with Playwright's own `storageState`:

```ts
import { SEEDED_URL, authFile } from "../helpers/login";

test.describe("as the active customer", () => {
  test.use({ baseURL: SEEDED_URL, storageState: authFile("active") });
  // ...
});
```

The Node side holds no key and no cryptography; the cookie in each file is
bound to `127.0.0.1` and `/console`. **Local and CI only**: signing in on
staging is deliberately not supported (it needs a staging session key as a CI
secret; KAN-223 decides that on its own). Nothing here ships: `e2e/` is never
copied into an image, and a unit-job contract test fails if any Dockerfile,
infra file, workflow or shipped source names these files, or if shipped code
gains another place that builds a session.

Things to know before building on it:

- **Read-only specs only.** All five projects share one in-memory server and
  may run in parallel, so a spec must not change server state (connect, mint,
  disconnect). Mutating journeys need a per-project customer set or a reset;
  that is deliberately not designed yet (A8/A9).
- **The Overview is not quiescent** while a repository is ingesting (4 s poll,
  see the screenshot helper notes above).
- **The seeded boot is not the production boot**: billing is configured
  (offline), the quota gate is on, a signing key exists, the clock is fixed.
  The production boot path stays covered by the 8931 server.
- The seeded server drops the `Secure` flag from its own cookies. It speaks
  plain HTTP on loopback, and WebKit stores a Secure cookie it receives there
  but will not send it back, which logged WebKit browsers out after the
  Overview (diagnosed in KAN-205).
- Locally, `reuseExistingServer` also applies to 8932. The login files are
  sealed with a seven-day lifetime so a reused server survives a night, but a
  reused server is stale if you changed the fixtures, and its login files can
  be missing or mismatched if something else owns the port or `e2e/.auth/` was
  cleaned while it ran: stop it and rerun. The launcher binds its port before
  writing any file, so a second launch fails without touching them. Make sure
  ports 8931 **and** 8932 are quiet before a local run.
- `npx playwright test --list` works with no server running and no login files:
  spec files only compute the file path while loading; the existence check
  (`requireLoginFile`) runs when the specs run.
- The CI failure artifact `e2e/test-results/` may contain sealed session
  cookies. They are sealed with a key that exists only for that run.
- The Playwright agents' rule 2 allows `authFile` on this seeded portal since
  KAN-239, read-only and with one named customer per plan (see "Playwright
  agents" below).

## The screenshot helper (KAN-206)

`e2e/helpers/screenshot.ts` is the suite's **one** capture primitive —
import `stableScreenshot` and call it instead of `page.screenshot`:

```ts
import { stableScreenshot } from "../helpers/screenshot";

const png = await stableScreenshot(page, {
  mask: [page.locator(".some-dynamic-thing")], // extra masks; optional
  fullPage: true, // the default
});
```

One call freezes the clock (a committed constant epoch), disables
animations, waits until `document.fonts.status` is `"loaded"`, masks the
portal's dynamic text (`td[data-label="Freshness"] .o-table__note` — the
analysis freshness line with its commit SHA and UTC timestamp, plus the
progress line; scoped to the Freshness column because the bare note class
also marks static size and billing text), and **fails the capture** if
any font was fetched from a non-same-origin host (D10: fonts stay
self-hosted; if the portal regresses to a Google Fonts link, the e2e job
goes red). Captures are byte-stable: the landing captured twice per
project in `tests/screenshot_helper.spec.ts` is the standing proof (the
ticket's "Done when"), and `tests/integration/
test_e2e_scaffold_contract.py` pins the helper ⇄ spec coupling and the
mask ⇄ markup coupling so neither can be silently gutted.

What it does **not** promise (read before building on it — KAN-208,
KAN-217):

- Only `Date` is frozen. Timers and rAF keep running, so a polling page
  can still change between two captures; such pages may need a quiescence
  wait or a per-spec `clock.install`.
- Everything you capture sees 2026-01-01 as "now" (`FROZEN_CLOCK`).
  Design date-conditional flows (billing states, expiry) against it.
- The font audit is a heuristic over a bounded (~250 entry) buffer; a font
  fetched after it runs is not caught. The portal's CSP is the hard
  enforcement.
- The landing proof shows the mechanism, not that every page is stable.
  Byte-stability across machines comes from the digest-pinned CI image,
  not from the helper — a local run on another OS will not match CI.
- The default mask is pinned to its markup by a unit test and, since
  KAN-205, exercised in a real browser on the seeded portal
  (`tests/analysis_mask.spec.ts`). A page with an ingesting repository polls
  `/console/repos/analysis` every 4 s and swaps the language, freshness and status parts of each row back, so any
  capture of such a page must answer that route with an empty body first.

Two behaviours worth knowing before extending it:

- The self-hosted-fonts audit reads `performance` resource entries and
  therefore runs **before** the clock freeze — `page.clock.setFixedTime`
  resets the performance timeline, so an audit placed after it would read
  an empty timeline and pass everything.
- `page.evaluate` callbacks are serialized into the page: they cannot
  reference this module's scope, and `document.fonts.ready` must not be
  returned from one (it hung on firefox-desktop in rehearsal) — use the
  polled `document.fonts.status` check the helper ships.

## Playwright agents (KAN-208)

Playwright ships three AI authoring agents, installed here by
`npx playwright init-agents --loop=claude` (Playwright 1.64.0):

- **Planner** explores a page and saves a Markdown test plan under `specs/`.
- **Generator** turns a plan item into a Playwright test under `tests/`.
- **Healer** runs a failing test, finds out why, and repairs it.

They live in `.claude/agents/`, use the MCP server in `.mcp.json`, and start
from `tests/seed.spec.ts` (signed out: opens `/`, waits for the h1) or, for a
signed-in plan, from a customer's seed (below). Each agent file is
upstream's text unchanged plus one **Orrial project rules** block at the
end, identical in all three: locate by role and test id, screenshots only
through `stableScreenshot`, secrets only from `process.env`, signed-out
public pages plus the seeded portal (read-only, one named customer per plan,
KAN-239), no sleeps or `networkidle`, never silence a red. The block
says that where it conflicts with upstream text, the block wins.

**Run them from `e2e/`.** Claude Code finds project agents by walking up from
the folder you start in, and the MCP server resolves `node_modules` and
`playwright.config.ts` relative to it. From the repo root, or from
`e2e/tests`, the agents are not found or the server does not start.

```sh
cd e2e
npm ci && npx playwright install chromium   # once
claude --agent playwright-test-planner      # interactive: each tool call asks first
```

Before a run: ports 8931 and 8932 must be quiet (the MCP server starts the config's
`webServer` entries; a killed session, or another worktree's run, can leave a stale
portal behind), and `node` must be on `PATH`. A headless (`claude -p`) run skips a
project MCP server that `claude mcp list` shows as "Pending approval" for this
checkout (KAN-240): add `--mcp-config .mcp.json --strict-mcp-config` to load it.
Pass a narrow `--allowedTools` list that
leaves out `mcp__playwright-test__browser_run_code_unsafe` (runs arbitrary
code in the developer's shell context). The KAN-208 trial run did exactly
that; its output is `specs/public/landing-page.md`. Plans for the public and
signed-out surface (KAN-239) are in `specs/public/`.

**Planning signed-in pages (KAN-240).** The Planner gets a signed-in page from
a seed, not from the login files: one seed per customer,
`tests/seed_signed_in_active.spec.ts`, `..._quota.spec.ts` and
`..._fresh.spec.ts`. Tell the Planner which customer the plan is for; it calls
`planner_setup_page` with `seedFile` set to that file (always pass `seedFile`,
and omit `project`) and the test runner signs in. One setup call per run. Its
first snapshot must show the Overview and the login name `e2e-<customer>`. The
plans are in `specs/console/`, one customer each; billing, tokens and account
deletion are KAN-241's. Local runs need ports 8931 and 8932 quiet: another
worktree's server on 8932 holds login files that do not match yours, and the
seeds fail on purpose with "redirected to the login screen".

**The rules are prompt-level guidance.** The unit job pins that the block is
present, identical, carries the load-bearing token of each main rule, and is
in step with the Playwright version; nothing checks that an agent obeys it. Obedience is checked where the output lands:
PR review, the e2e job that runs whatever an agent wrote, and, since KAN-245,
the check below.

**Regenerating** (after a Playwright upgrade, which the version pin in
`tests/integration/test_e2e_scaffold_contract.py` forces you to notice):
`npx playwright init-agents --loop=claude` **overwrites** the three agent
files, `.mcp.json`, `tests/seed.spec.ts` and `specs/README.md`. Then: restore
`.mcp.json` and the seed from git (the generated `.mcp.json` is Windows-only
`cmd /c npx`; ours runs `node` directly so it starts on every OS), append the
rules block from any old agent file to each new one, update the version in
its "generated with @playwright/test" sentence, and review the diff.

## Generated tests: folders, the check, screenshot checkpoints (KAN-245)

Generated tests go in one folder per slice: `tests/public/`, `tests/console/`,
`tests/billing/` (each has a README). Playwright searches `testDir` recursively,
so the folders need no config entry. Hand-written proofs of the suite itself
(the seed, the screenshot helper, the token check) stay directly in `tests/`.

```sh
python e2e/scripts/check_generated_tests.py   # from the repository root
```

The check reads every test file under `tests/` and `specs/` and exits 1 on:
`waitForTimeout`, `setTimeout` or `page.pause`; `networkidle`; any `.screenshot(`
call or `toHaveScreenshot`; `.first()`, `.last()`, `.nth()` and `nth=` or
`:nth-child`-style selectors; a CSS-class or XPath selector given as a string to
`.locator`, `frameLocator`, `page.click` and the like; `test.only`; and
`test.skip` or `test.fixme` with no comment on the same line or the line above.
It also exits 1 on text it could not read to the end (an unclosed string,
template or comment), and 2 when it finds no test file. It runs in the e2e job
before the browsers, and its unit tests run in the unit job. It is a text scan,
not a TypeScript parser: a selector held in a variable is not seen, and a banned word
inside a string (a test title) is reported, so reword it. The one
allow-list entry (`vision_fixture.spec.ts` finds the hero by its CSS classes,
because that is what the spec wrecks) is in the script, with the reason.

**Screenshot checkpoints.** A test that asks for a regression checkpoint writes
`expect(await stableScreenshot(page)).toMatchSnapshot("<name>.png")`: the helper
makes the capture, Playwright stores and compares the baseline (one per project
and platform, compared strictly: no pixel may differ). Since KAN-212 the
comparison is **always on**: the 95 baselines (19 checkpoints x 5 projects) sit
next to their specs, and the gate (`ignoreSnapshots` / `E2E_COMPARE_BASELINES`)
is gone — the compare is not switchable any more. Baselines are never created
by hand or by an agent: dispatch the **e2e-baselines** workflow on your branch
(Actions tab); it regenerates them inside the digest-pinned image and commits
the diff. A second dispatch must change nothing — if it does, the render is not
byte-stable and the strict numbers need attention. On Windows a local run finds
no `-win32` baselines: it writes them and fails; delete the written
`-win32` files afterwards.

## The generated suites (KAN-246, KAN-247, KAN-248; integrated by KAN-210)

Three slices ran the Generator over the plans and committed what it wrote;
`npx playwright test` with no folder argument runs all of them together with
the infra specs above — 38 spec files (the deterministic check scans 39,
counting the Tab helper), 1442 test slots on the five projects. A full local
run with ports quiet, one worker, should end **1430 passed, 12 skipped, 0
failed**; count skips separately from failures when you judge a run.

| Folder | From plans in | Files | Tests (per project) | Designed skips |
| --- | --- | --- | --- | --- |
| `tests/public/` | `specs/public/` (KAN-239) | 8 | 77 on `chromium-desktop`, 35 on the other four → 217 slots | 2 WebKit Tab tests (landing 1.4, 4.5) skip **off CI only** — this Windows WebKit build never Tabs to links; CI's Linux image decides. Since KAN-250, `signed-out-rejection.spec.ts` and `legacy-aliases.spec.ts` run only on `chromium-desktop` (owner decision, option a′): their checks are engine-independent — a raw redirect at `maxRedirects: 0` and, for 23 of the 42, a follow onto the same static login screen — and running them once cut the job's cost by ~94s and its rate-limit POSTs from 5 to 1 per limited route. `testIgnore` is allowed only in that one form (see the config comment and the scaffold contract). |
| `tests/console/` | `specs/console/` (KAN-240) | 13 | 63 → 315 slots | none — phone projects assert the phone layout instead of skipping |
| `tests/billing/` | `specs/billing/` (KAN-241) | 5 | 31 → 155 slots | four "Desktop projects only" scenarios skip `iphone` and `pixel` (sidebar navigation hidden below 720 px) |

**Running the whole suite.** Same rules as everywhere above, and three more
because the slices share two servers: (1) make sure ports 8931 **and** 8932
are quiet first — a stale seeded server from another worktree serves login
files that do not match yours and the seeds fail on purpose; (2) one run at a
time, also across worktrees — the ports are fixed; (3) the public slice's
signed-out refusal tests send cookie-less POSTs to `/console/connect`,
`/console/tokens` and `/console/billing/checkout`, which share one
rate-limit bucket (30 per route per 5 minutes) across all five projects —
1 POST per route per run since KAN-250 (the refusal files run only on
`chromium-desktop`), so rerun loops are unlikely to hit `429`; if one does,
wait five minutes or restart the server before changing a test. The whole suite is read-only against the seeded portal; a
generated test that mutated state would break the other projects mid-run.

**Reading and regenerating.** Every generated spec starts with a
`// spec:` comment naming its plan; the plan is the spec's contract, and the
lint for that is per slice: `tests/unit/test_e2e_public_tests_cover_plans.py`,
`tests/integration/test_e2e_generated_console_contract.py` and
`tests/integration/test_e2e_billing_tests_contract.py` — three focused
guards, not one, because each pins its slice's own contracts. To regenerate a
slice, re-run the Generator per plan (recipes and the hand edits to redo are
in `.system_design/steps/e2e_generate_*.md`); never hand-edit a generated
assertion looser. Eleven plan units produce **no test** on purpose — two
public documentation rows (`POST /console/login`, `POST /webhooks/stripe`),
three console plans (the journeys that need per-project customers or are
forbidden by rule 2: connect + Back journey, disconnect, reconnect, resync;
logout, account switch), and six billing scenarios (mint, revoke, revoke
all; change-plan checkout; both account deletions). The authoritative list,
with reasons, lives in the KAN-210 pull request and the step file
`.system_design/steps/e2e_generate_tests.md`.

## Route manifest

`routes.json` is the portal's route inventory: one row per declared
`(path, method)` with an `auth_required` flag, sorted and without timestamps.
`scripts/dump_routes.py` writes it by booting the real portal and sending one
cookie-less request per route, so `auth_required` is true when a signed-out
browser is refused (a `302` to `/console/login?...`, or the `401` JSON of
`GET /console/billing/status`). Regenerate it after any route change with
`uv run --package uml-service-portal python e2e/scripts/dump_routes.py`; CI
runs the same script with `--check` and fails on drift. Read rows by name,
because fields may be added. `auth_required: false` is **not** a
safe-to-drive list: it includes POST routes and the 15 legacy redirect aliases
(`/login`, `POST /connect`, `/tokens/...`), which forward into gated routes.
A unit test requires every row to be named by a plan in `specs/public/`, so a
route change fails the unit job until the plans follow. The signed-out
refusal plans send cookie-less POSTs to `/console/connect`, `/console/tokens`
and `/console/billing/checkout`, which the portal rate-limits (30 per route per
5 minutes); many local reruns against a reused server can answer `429`: wait
five minutes or restart the server. Design reasons:
`SYSTEM_DESIGN.md` section 14, "Route discovery" and "Public and signed-out
plans".

## The design token check (KAN-217)

`tests/token_check.spec.ts` (helper: `helpers/token_check.ts`) visits every
`GET` row of `routes.json` signed out, in all five projects, and compares each
page's computed colours and fonts with `design/tokens.json`. It asks the browser
what every `color` and `font` token computes to and compares computed to
computed; it never parses the stylesheet. A route with a value outside the
tokens (and outside the exception list) **fails its test**, naming the route,
CSS property, computed value and element.

- **Report.** Each project writes `e2e/token-report/<project>.json` (gitignored;
  CI uploads the folder as `design-token-reports` on every run). It lists every
  route as `checked` or `skipped` with the reason (`redirected to …`,
  `not HTML (…)`), the findings per route, how many tokens of each type were
  *not* enforced (`size`, `spacing`, `radius`: the stylesheet uses literals for
  them), the exception list, and the blind spots. Gated pages (`/console/…`) are
  skipped because CI has no account; the component gallery
  (`/dev/components`) stands in for their components, and findings inside it
  name the `gallery-<macro>-<state>` wrapper.
- **Exceptions** live in `EXCEPTIONS` in the helper, each with a reason:
  transparent colours; elements with no box (`head`, `script`, `style`,
  `template`, `noscript`, `input[type=hidden]`); and `html`/`body` text colour
  and font when no text sits directly in them. Other user-agent defaults (link
  blue, form-control colours) are deliberately not listed: an unstyled control
  should be reported. Adding an entry is a decision for H7 (KAN-219), made in
  the helper *and* its tests.
- **Skipping is audited.** The file's last test fails if a route left no record,
  if a redirect's target was itself not checked, or if one of the eleven pages in
  `MUST_BE_CHECKED` (landing, pricing, docs, login, the auth-outcome pages, the
  gallery, the legal pages) was skipped or did not answer 200 — so a public page
  that starts redirecting to login cannot quietly leave the check. The records
  are written per test into Playwright's output directory, which is why the
  config must not set `retries`, `fullyParallel` or `preserveOutput` (a unit-job
  pin keeps that). When the check goes red on something new: fix the
  stylesheet, or — for a user-agent default that is acceptable — add a global
  exception with a reason (H7's call); there is no per-route waiver.
- **A new route** appears in `routes.json` (CI-checked) and so in this check.
  A new templated route (`/x/{id}`) fails with a message until its sample values
  are added to `ROUTE_SAMPLES`.
- **Blind spots.** The manifest derives from the design system export
  (`design/orrial/tokens.json`), not from the pages it judges: an off-palette
  token can only enter through the committed design copy, the generator, or
  `design/local_tokens.json` — an off-palette local colour added with a
  regeneration passes by construction, and the pinned test listing every
  local token with its reason is that gap's guard. The remaining control is
  diff review of those files, and a sync that drops a token the stylesheet
  still uses fails the rename contract test
  (`tests/integration/test_design_token_rename_contract.py`). Resting state
  only (no hover, focus or open menus). The sabotage tests prove the check
  catches a bad colour and a bad font served through the stylesheet.
- **Running it alone:** `npx playwright test tests/token_check.spec.ts`. Run the
  whole file: its last test audits that every route left a record.
  `tests/token_check_collector.spec.ts` proves the scan itself on tiny synthetic
  pages and needs no portal state.

## The advisory vision reviewer (KAN-218, reworked by KAN-220)

For a page the suite has flagged, `scripts/vision_review.py` asks Claude to judge
the screenshot against `vision/design_rules.md` and writes a Markdown note.
**Advisory only**: a person decides; nothing the model says fails a build. It
runs on the **Claude subscription** through headless Claude Code (`claude -p`):
no API key, no SDK, standard library only.

- **What flags a page.** Two producers write the same record,
  `{route, project, screenshot, reasons[]}` (see `vision/golden/` for one): the
  design token check (a route with findings; `token-report/<project>.flags.json`,
  screenshots in `token-report/<project>-screenshots/`) and the screenshot-change
  collector (a failed baseline comparison; `pr-feedback-flags/`, see "PR
  feedback" below). Point the reviewer at folders from **one full run**: a
  partial local run leaves other projects' older files in place.
- **Run it.** It needs the `claude` command on `PATH` (version 2.1.293 or newer,
  the first that knows Haiku 5.5), signed in with your subscription, or
  `CLAUDE_CODE_OAUTH_TOKEN` set:
  `python e2e/scripts/vision_review.py --flags-dir e2e/token-report --flags-dir e2e/pr-feedback-flags --out e2e/vision-review`
  `--flags-dir` repeats. `--projects chromium-desktop` reviews only the named
  projects and lists the rest as "not reviewed"; `--max-pages 10` stops after ten
  `claude` runs (a reused page costs none); `--cache-file PATH` reuses the replies
  of earlier clean reviews (CI passes it; locally it is off unless you name a file).
  The first two default to no limit locally; CI passes them. Flags are ordered by
  project, then by the order of the `--flags-dir` arguments, so name the folder you
  care about first: the cap is spent in that order. Default model
  `claude-haiku-5-5` (`--model` overrides). Exit 0 reviewed or nothing to review;
  1 flagged but nothing could be reviewed (an expired or missing sign-in looks
  like this: every page says why); 2 could not start (no `claude`, a malformed
  flag file, a missing rules file). `--out` gets one note per page plus
  `index.md`; a page that could not be reviewed says why, and the others still run.
- **What the model may touch.** Each page's screenshot is copied into an empty
  temporary folder and Claude Code runs there with only the Read tool: no shell,
  no write, no web, no MCP server, and none of the repository's own settings (so
  a pull request cannot add a hook or a tool). Checked live on 2026-10-21: told to
  read a repository file and then its own config file, the model tried both and
  the CLI refused both. Never `--bare`: Claude Code does not read the subscription
  token in bare mode. On Windows, run a native `claude.exe` (the native
  installer); a `.cmd` shim may not pass the multi-line prompt intact (not tested
  here).
- **Cost.** Subscription allowance, not dollars: the CLI's own estimate was about
  0.002 USD at API rates per page at low effort. CI reviews one project
  (chromium-desktop) and at most 10 pages per run.
- **The proof input.** `npx playwright test tests/vision_fixture.spec.ts` writes a
  deliberately wrecked landing page and its flag record to `vision-fixture/`;
  review it with `--flags-dir e2e/vision-fixture`. **Live proof done on
  2026-10-21:** all five projects came back "Broken", and each note names the hero
  headline lying over the intro text and the buttons, although the flag reason is
  neutral on purpose ("visual review requested").
- **The rules come from** the design system (KAN-214 made its export the
  token source): `vision/design_rules.md` speaks the design's token names,
  and the committed `design/orrial/tokens.json` is the checked-in stand-in
  for the original design brief (not in the repository).
- **Limits.** A second opinion with the usual vision limits (approximate
  positions, small text). Our own guard refuses a screenshot above 8000 px on a
  side or 7 MB (page "not reviewed"); above 2576 px on the long edge the note
  warns that small text may be unreadable. Re-checked through this route on
  2026-10-21: a 1280x7900 image was read and its one thin band located correctly.
  The component gallery is 1280x6178 on desktop and 390x6330 on mobile, so it is
  reviewable, but only coarsely. Slicing tall pages is not built.

## PR feedback: the design checks speak up on the pull request (KAN-220)

When the design safety net trips, the person reviewing the pull request should
find out in the pull request, not from a red X.

- **What trips it.** An off-token colour or font fails the e2e job (the gate,
  kept on by the owner in KAN-219). A changed screenshot also fails it (the
  baseline comparison, KAN-212). Both were already true; this adds the message.
- **What happens next.** `scripts/collect_pr_feedback.py` turns each failed
  screenshot comparison, and each checkpoint with no baseline yet, into a flag
  record with its before, after and difference images (`pr-feedback-flags/`, an
  artifact of the run). Then two more jobs of `ci.yml` run, **only for pull
  requests from this repository** (a fork gets neither secret nor write token):
  **`e2e-pr-feedback-review`** holds the subscription secret and can write
  nothing; it runs the reviewer over both producers (chromium-desktop, at most 10
  pages). **`e2e-pr-feedback-comment`** holds the pull-request write token and no
  secret; it posts the comment. The split is deliberate: the job that runs a
  model over pictures can write nothing, and the job that writes runs no model.
- **The comment.** One per pull request, updated in place by later pushes (it
  finds its own comment by a hidden marker and never edits anyone else's). A
  table lists every flagged page with its kind, why it was flagged, whether it was
  reviewed and where its images are (as `<artifact>/<path>`; the same change seen
  in other browser projects folds into one row); each reviewed page also has the
  reviewer's note, collapsed and posted as written. If the CLI refused any tool
  call during a page's review (it may read one screenshot and nothing else, so a
  refusal means something tried to steer the model), the page's Review cell ends
  with `denied N tool call(s): <tools>`; pages with none say nothing extra, and a
  run that timed out shows no marker. It is information only: it never fails a
  check. When a later run is clean, the comment is rewritten as resolved. If an artifact was lost, the comment says it
  may be incomplete (and a run with no flags and a lost folder leaves the comment
  alone, since that cannot be told from a clean run). A re-run of an older run
  posts nothing: the poster checks that the run's commit is still the pull
  request's head. (A re-run also cancels a newer in-progress run, because of the
  workflow's standing `cancel-in-progress`; push a new commit instead of
  re-running an old run.) Only screenshot changes fold across browser projects;
  a token finding keeps its row in each. The image links expire with the
  artifacts after 14 days; the comment stays. Preview one without posting:
  `python e2e/scripts/pr_feedback.py --changes-dir ... --tokens-dir ... --notes-dir ... --repo owner/name --pr 1 --sha <sha> --run-url <url> --e2e-result failure --dry-run`.
- **Images are links, not inline.** The comment links to the run's
  `pr-feedback-flags` artifact for the before, after and difference pictures
  instead of embedding them. GitHub documents no way for automation to attach an
  image to a comment; an undocumented upload endpoint exists, but reports conflict
  on whether a workflow token can use it, and `raw.githubusercontent.com` links
  fail in a private repository. Showing the pictures inline would need a new host
  and a new secret, or that undocumented endpoint: the owner's call.
- **Failure modes.** A missing or expired subscription token does not turn the
  pull request red: every page reads "not reviewed: claude exited 1: ..." in the
  comment, and the table still lists the page and its images. A reviewer that
  cannot start (no `claude`, a malformed flag file), one that crashed (the job
  notices that `vision-review/index.md`, which the script writes last, is
  missing), or a refused comment does turn the job red, because silence there
  would be a false green. The comment jobs are advisory: never make them required
  checks.
- **Cost per push.** Every push to a failing pull request reviews up to 10 pages
  (about 0.02 USD at API rates, from the same Pro allowance as your own use), and a
  newer push can cancel a run mid-review. A page whose inputs have not changed is
  **not sent again** (KAN-257, next bullet). The screenshot-change folder is named
  first, so the 10-page cap goes to layout changes before token pages.
- **Reusing unchanged pages (KAN-257).** The reviewer keeps the replies of its clean
  reviews in one file (`--cache-file`), and the review job carries that file between
  pushes of the same pull request in the GitHub Actions cache (key
  `vision-review-<CLI release>-pr<N>-<run>-<attempt>`, restored by prefix). A page
  is reused only when everything the model was shown and allowed to do is the same:
  the screenshot's bytes, route, project, flag reasons, the design rules, the
  prompt and the whole command line (model, effort, tool flags). Its note then has
  the header line "Reused: unchanged since the last push" and the comment row reads
  "Reviewed (unchanged since the last push)". Not stored, so retried or judged
  afresh on the next push: any page that was not reviewed (usage limit, timeout,
  refused image, page cap) and any review during which the CLI refused a tool call.
  The file keeps the 200 most recently used reviews and is written after every page,
  so a run that a newer push cancels keeps the pages it finished. A missing,
  corrupt, oversized or unwritable store only means a normal review. The job
  summary line reads `N reviewed (R reused)`: a run that should have reused pages
  and shows `0 reused` means the cache did not restore (check the "Restore the
  earlier reviews" step). **To make the reviewer forget everything:** delete the
  `vision-review-...` entries under the repository's Actions caches, or raise
  `CACHE_SCHEMA` in `vision_review.py`. Not proven locally: the cache round trip on a
  real pull request, and that Playwright's PNG bytes repeat between runs for an
  unchanged page.
- **The CLI pin.** `ci.yml` installs Claude Code at one exact release (2.1.306
  on 2026-10-21; it must stay at or above 2.1.293) with the **native installer**,
  not `npm install -g`: on a real runner the npm route left a placeholder script
  instead of the binary ("Exec format error" on every page, job still green). A
  check step runs `claude --version` and fails the job unless it prints the pinned
  release, and the reviewer step sets `DISABLE_UPDATES` and `DISABLE_AUTOUPDATER`,
  because Claude Code otherwise updates itself in the background. Upgrade it on
  purpose, in its own commit; the contract test checks the pin, the floor, the
  check step and both switches.
- **Token.** The same `CLAUDE_CODE_OAUTH_TOKEN` secret and expiry as the smoke
  test (about 2027-10-19, renewal above); it is handed to exactly one step.

## The Claude Code Action smoke test (KAN-199)

`.github/workflows/claude-smoke.yml` proves that the Claude GitHub app and the
subscription token work in CI. It is manual on purpose, so it never spends the
subscription allowance on ordinary PRs.

- **Run it:** `gh workflow run claude-smoke.yml --repo orrial/uml_tool --ref master`,
  or add the label `claude-smoke` to a PR.
- **A green run is not enough.** If the workflow file on the run's branch
  differs from `master`, the action prints "Workflow validation failed" and
  "Skipping action", then still exits green without calling Claude. Open the
  log and look for `Claude Code initialized` and `"is_error": false`. For the
  same reason, never change the workflow file in the PR you test with.
- **Token expiry.** The repo secret `CLAUDE_CODE_OAUTH_TOKEN` comes from
  `claude setup-token` (created 2026-10-19, valid one year). Re-run the smoke
  test before about 2027-10-19. To renew: run `claude setup-token` again, then
  `gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo orrial/uml_tool`.

## The PR test-update agent (KAN-221)

`.github/workflows/claude-pr-tests.yml` runs Claude Code on a pull request that
changes a portal template or `e2e/routes.json`. The agent reads the diff, finds
the browser tests that cover the changed pages, edits them (or adds a file in
`e2e/tests/agent/`), runs `check_generated_tests.py` until it passes, and pushes
the commit to the PR branch. If the tests already cover the change it pushes
nothing and says why in the run's summary. Why it is built this way:
`SYSTEM_DESIGN.md` section 14, "PR test updates".

- **Who gets it.** Pull requests from branches of this repository, not drafts,
  started or updated by a person. Fork PRs and bot actors (dependency bots, and
  the agent's own push) are **skipped**, shown grey, not red.
- **What it may touch.** Only `e2e/tests/`. It has no browser, no web access and
  no general shell: the tool list in the workflow is pinned by
  `tests/integration/test_e2e_pr_test_agent_contract.py`. It never adds a
  screenshot checkpoint or a baseline.
- **Review its commit like any other.** It is a draft from a model. The normal
  checks, including the e2e job, run on the commit it pushes; a red job there is
  the author's signal to fix or revert it. The agent also cannot run the slice
  guards (`tests/unit/test_e2e_public_tests_cover_plans.py` and friends), so it is
  told to keep test titles unchanged. Files in `e2e/tests/agent/` have no plan
  yet; fold them into the plans, or delete them, during the KAN-225 review.
- **Cost.** It draws on the owner's Claude Pro allowance (shared with the owner's
  own use). Limits: only template and route PRs, one run per PR at a time (a new
  push cancels the older run), 40 turns, 20 minutes. Measure after the first week:
  `gh run list --workflow claude-pr-tests.yml --limit 100` for runs per week, and
  look for failures on usage limits; the run's result line also carries turns,
  cost and permission denials. If limits bite: move to Max, narrow the `paths`
  filter, or swap the input to an API key. The check is advisory — never make it a
  required status (it is path-filtered and would sit pending on other PRs).
- **Off switch and pull-before-push.** `gh workflow disable claude-pr-tests.yml`
  stops the agent cold. When it has pushed a commit, `git pull` before your next
  push — your push is rejected otherwise.
- **Token.** Same secret and expiry as the smoke test (about 2027-10-19, renewal
  above). A missing secret fails the first step with a readable error; an expired
  one fails the action step. Neither is a silent skip.
- **A false green.** The action skips itself, and exits green, on a PR that edits
  `claude-pr-tests.yml`. The last step then prints a warning annotation. Never
  judge the workflow on the PR that changes it.
- **The runner sandbox (KAN-252).** The credential scrub makes Claude Code refuse
  to start without `bubblewrap`, and the Ubuntu 24.04 and 26.04 runners have neither it nor
  permission to create its user namespace. A step just before the agent installs
  `bubblewrap` and `socat`, sets `kernel.apparmor_restrict_unprivileged_userns=0`
  on the throwaway runner and runs `bwrap` once. That step is for GitHub-hosted
  runners only: on a machine that stays, the setting would persist. If the action's
  log says "bubblewrap is required", that step is missing or the runner image
  changed. **A green run with the notice "changed no tests ... or it did not run"
  can also mean the agent could not run any command**: without `socat` the sandbox
  fails to start and every shell command errors (KAN-253); the last step now turns
  that into an error. The action prints "full output hidden for security", so to
  see the real tool messages run the CLI directly on a scratch branch (push-triggered
  workflow, same preparation step, `--output-format stream-json --verbose`; recipe in
  `.system_design/steps/e2e_pr_agent_socat.md`). Reasons and the rejected
  alternatives: `SYSTEM_DESIGN.md` section 14, "PR test updates", choice (i).
- **Command forms (KAN-253).** The agent may run only commands that match its tool
  list (each rule fixes a prefix; only the push rule is fully exact; a command with
  extra parts needs a rule for every part): `git commit -q -m ...`, or a pipe to
  `tail`, `2>&1`, `$?` or `cd` in a command, is refused, and its work then stays
  uncommitted or unpushed. The prompt therefore lists six forms, forbids anything
  added, and tells it to stop and say so on a refusal (with no commit, a refusal in
  the execution record gives a warning annotation; the verdicts that can have a
  command-level cause also list the record's last error lines in a log group, since
  the action hides tool output);
  if you edit the tool list in `claude-pr-tests.yml`, edit that paragraph with it (a
  test checks that every form the prompt lists is allowed and not denied). The last step reports left-over edits or an unpushed commit
  as an error. Reasons: `SYSTEM_DESIGN.md` section 14, choice (i) item (5).
- **The checkout must not keep credentials (KAN-253).** The agent's push is made
  with the App token the action puts in the remote URL. If the checkout step saves
  its own read-only token (`persist-credentials` left at its default), git sends
  that one instead and every push fails with "Write access to repository not
  granted" (403), because the action's cleanup does not remove the checkout's
  credential layout. `claude-pr-tests.yml` sets `persist-credentials: false` and a
  test pins it. Do not "fix" a refused push by granting the workflow
  `contents: write`: the commit would then carry the workflow's identity and start
  no CI. Reasons: `SYSTEM_DESIGN.md` section 14, choice (i) item (7).
- **Prove it on a demo PR (after the workflow is on `master`).** Status (KAN-253):
  shown once, on 2026-10-23, demo PR 209, run 40006654828: the agent pushed commit
  87946d5 (author `claude[bot]`, one new file under `e2e/tests/agent/`) and CI
  started on it (`SYSTEM_DESIGN.md` §14 choice (i) item (8), with the limits). It
  took three hidden faults (`socat`, the saved checkout token, and a loud one,
  bubblewrap) and a prompt change for the command forms. To repeat
  it after a change to this workflow, make a new push by a person to the demo branch
  (a "Re-run" would reuse the old workflow). Branch from `master`, make a small
  visible change to a template that no existing test asserts (for example a new
  section with its own test id in
  `services/portal/src/portal/templates/site/home.html`), open a normal PR.
  Within about 20 minutes expect: a commit from `claude[bot]` under `e2e/tests/`,
  and the PR's checks starting on that new commit (the behaviour shown on
  2026-10-23, which can only be shown once the workflow is on `master`; if the checks do not start, see
  the fallback note in `SYSTEM_DESIGN.md` §14 choice (b)). `"is_error": false` is
  **not** a success signal: the two false-green runs had it. A run with no commit
  is not a proof either. Its notice says "after N tool calls (F failed)" when the
  agent did work; an error ("sandbox failed to start" or "every one of the agent's
  tool calls failed") or a "no tool calls" warning means the agent could not work.
  Close the PR unmerged and delete the branch.

## The weekly Healer (KAN-222)

`.github/workflows/e2e-weekly-healer.yml` runs every Monday (and by hand) against
the default branch: the whole suite, then the Playwright Healer agent on the
functional failures, a re-run of the touched files in the pinned CI image, one
pull request with what really passes, and one issue per test that stayed red.
A green suite logs "Nothing to heal". Design and reasons: `SYSTEM_DESIGN.md`
section 14, "Weekly Healer".

- **Prerequisites.** The repo secret `CLAUDE_CODE_OAUTH_TOKEN` (see the smoke
  test above), and ONE of: Settings → Actions → General → "Allow GitHub Actions
  to create and approve pull requests" (it also lets any workflow approve PRs),
  or a fine-grained token with Contents, Pull requests and Issues write stored
  as the secret `E2E_HEAL_TOKEN` — preferred, because a pull request it opens
  also starts the normal CI. Without either, a run that heals something fails
  at the pull-request step, removes its branch (the patch stays in the run's
  `heal-final-patch` artifact) and still files the issues.
- **Run it by hand:** `gh workflow run e2e-weekly-healer.yml --repo
  orrial/uml_tool --ref master`.
- **Reading a run.** Jobs: `gate` (an earlier heal PR still open → this run
  skips) → `detect` (suite; the report must exist or the job fails) → `heal`
  (Claude; a missing/empty token or a skipped action fails here, and `publish`
  still files every issue plus one "weekly Healer run failed" issue) →
  `verify` (read-only, runs the patched tests in the pinned image; a patched
  file is kept only if every test in it passes and nothing was skipped, deleted
  or weakened) → `publish` (PR + issues; never runs test code).
- **A failed run mails the person who last edited the cron line** — keep that
  a human, not a bot. The "weekly Healer run failed" issue is the notification
  that does not depend on one person.
- Screenshot differences are never healed: baselines are regenerated only by
  the `e2e-baselines` workflow, after a human decides the page change is
  intended (see the baselines section above).

## The exploratory agent (KAN-223)

`.github/workflows/e2e-nightly-explorer.yml` sends a Claude agent through the
STAGING site as the machine account `orrial-e2e`, with a short goal list
(`e2e/explore/goals.json`). It looks for problems a customer would meet that no
scripted test checks: console errors, failed requests, broken layouts, dead
links. Each problem it can show becomes one Jira Task in KAN under KAN-198
(label `e2e-explore`, summary `[E2E explore] ...`) with a link to the run's
`explore-evidence` artifact on GitHub (screenshots and a cleaned browser trace,
kept 14 days). A run with
nothing to report says so in its summary. Design and reasons: `SYSTEM_DESIGN.md`
section 14, "Exploratory agent".

- **Cadence.** Weekly (Wednesday 03:17 UTC) for now, by owner decision, so a
  week of allowance use is measured first; the run summary prints turns, cost
  and tokens. To go nightly, change the cron line to `17 3 * * *`.
- **Prerequisites.** The repo secret `CLAUDE_CODE_OAUTH_TOKEN` (one-year token
  issued 2026-10-19: renew before 2027-10-19), and the GitHub Environment
  `e2e-staging-signin` from KAN-244 (secrets `E2E_TEST_GITHUB_PASSWORD` and
  `E2E_TEST_GITHUB_TOTP_SEED`, variable `E2E_TEST_GITHUB_LOGIN`). The
  Environment must have no required reviewers, or each scheduled run waits.
  For the Jira Tasks, a second Environment, `e2e-explorer-jira` (deployment
  branches: `master` only; no required reviewers), with the secrets
  `JIRA_BASE_URL` (`https://<your site>`), `JIRA_EMAIL` and `JIRA_API_TOKEN`.
  Use a dedicated Jira account that can only browse, create, link and comment in
  KAN; the token expires, so write its expiry date where you keep the secret.
- **Working a Task.** Every Task starts with a warning that its text came from web
  pages; treat it as data. Move it to Done once fixed. If the bug comes back more
  than a week later, a new Task is filed and linked to the old one. There is no way
  to say "never file this again": a declined bug is filed again a week after its Task
  is Done. Removing the `explore-fp-...` label makes the bug look new. The `publish` job
  checks the Jira token on every run, so an expired token turns the run red.
- **The first real run is yours.** The Claude Code Action refuses `push` events
  and skips itself when the workflow file differs from the default branch, so
  the agent cannot be proven on a branch. After merge, dispatch it once: `gh
  workflow run e2e-nightly-explorer.yml --repo orrial/uml_tool --ref master`,
  and read the `explore` job summary and the Tasks it filed.
- **Reading a run.** `explore` signs in with a script (the model never sees a
  credential), runs the agent, then checks the run really happened (tools used,
  every goal visited, signed-in frame seen) and uploads only a cleaned folder.
  `publish` re-checks the report and files the Tasks; if `explore` failed it
  files or extends one "run failed" Task (an expired token, a GitHub sign-in
  challenge, a usage limit and a broken rule are the usual causes).
- **Opening a trace.** Download `explore-evidence`, then drop the `.zip` from
  `traces/` onto trace.playwright.dev. It runs in the browser; nothing is sent.
- **Three Claude Code quirks the explorer works around** (found on the second dispatch). The
  Write permission rule must be spelled `Edit(explore-out/findings.json)`; `Write(path)` never
  matches. The sandbox leaves empty `.env`, `package.json`, `.npmrc` ... stubs at the checkout
  root; the tripwire tolerates exactly those names when new and empty. Screenshot names start at
  the repository folder (`explore-out/evidence/<name>.png`).
- **Refused attempts are a note, not a failure.** If the agent asks for a tool it does not have
  (say `browser_evaluate`) and the permission rules refuse it, the run summary names it and the run
  stays green. A call counts as refused only if its result is an error and its id is in the final
  result's `permission_denials`; anything else outside the allow-list fails the run.
- **The sandbox step.** The scrub switch needs `bubblewrap` and `socat`, and an AppArmor
  setting on Ubuntu 24.04 and 26.04. The step before the agent installs them and runs `bwrap` once, so a
  broken runner fails there (the first dispatch died in the action's install without it).
- **A failed run mails the person who last edited the cron line** — keep that a
  human, not a bot.

## Billing-live suite (KAN-224)

`e2e/tests/billing-live/` runs the four money journeys against **real Stripe
test mode** from its own config and workflow — never from the default
hermetic run (the default config ignores `**/billing-live/**`):

```sh
E2E_STRIPE_TEST_SECRET_KEY=sk_test_... E2E_STRIPE_PRICE_ID_TEST=price_... \
  npx playwright test --config=playwright.billing.config.ts
```

- **Runs in a dedicated Stripe sandbox**, not the account staging's webhook
  listens on (a shared account would feed the throwaway customers' events to
  staging). A fresh sandbox lacks the price `config/plans.toml` names, so the
  repo **variable** `E2E_STRIPE_PRICE_ID_TEST` (not a secret) swaps that one id;
  unset means the committed price. One-time setup, in your own terminal:
  `gh secret set E2E_STRIPE_TEST_SECRET_KEY --repo orrial/uml_tool` (paste at
  the hidden prompt) and
  `gh variable set E2E_STRIPE_PRICE_ID_TEST --repo orrial/uml_tool --body "price_..."`.
  The sandbox needs the product (10.00 PLN, monthly, per unit) and saved
  customer-portal settings. Before anything starts, the wrapper checks the
  price exists for the key and matches the catalog, and says what is wrong.
- **The restricted key's permissions** (Stripe Dashboard, in the sandbox).
  Write: Customers, Checkout Sessions, Customer portal, Subscriptions, Invoice
  items, PaymentMethods, and **Debugging tools** (`stripecli_session_write`:
  `stripe listen` fails without it — the first live run's "Permission denied").
  Read: Prices, Products. Everything else None. A missing permission shows up in
  the run log as Stripe's own message naming it.
- Runs queue: the workflow has one fixed concurrency group, so two runs never
  share the sandbox at once, and a run in progress is never cancelled (that
  would skip the customer teardown).
- One run at a time on the shared Stripe test account, also across parallel
  worktree sessions: concurrent `stripe listen` sessions cross-deliver each
  other's events and every portal **verifies and processes** them (each CLI
  signs with its own secret), so a stranger's persona state can appear in
  your run. Serialize; don't debug ghosts.
- The wrapper (`e2e/scripts/serve_portal_billing_live.py`) spawns the Stripe
  CLI, mints the run's throwaway personas into `e2e/.auth/billing/`, and on
  shutdown deletes the run's Stripe customers (SIGKILL skips that; if you
  must clean up by hand, the Dashboard's customer *list* shows only `cus_…`
  ids — filter test mode by the `github_account_id` metadata value or by the
  run's creation date, never by name).
- The Stripe customer portal UI is never driven: hand-offs are asserted, the
  acts go through the API. Only the hosted checkout page is driven (no API
  completes a Checkout Session).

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

## Deliberate trade-offs

- The smoke asserts the **structure** of the landing hero
  (`h1.o-hero__title` visible, non-empty text), not the marketing copy — a
  copy edit must not be the most likely false-red in CI.
- `reuseExistingServer: !process.env.CI` reuses a server already on port
  8931 (and 8932, the seeded portal) for local iteration. **Make sure both
  ports are quiet before a local run**, or you may test against a stale
  process. Two concurrent local runs (e.g. two worktrees) contend for them.
- Playwright starts every `webServer` before any test, so a boot fault in the
  seeded portal also reds the public smoke.
- Version pins are exact on purpose: `@playwright/test` (package.json), the
  image digest (ci.yml), and their equality are guarded by
  `tests/integration/test_e2e_scaffold_contract.py` — a floating pin here
  would be the KAN-229 floating-ruff incident waiting to happen.

## Related tickets

- Epic: KAN-198 (automated frontend testing)
- Design comparison: KAN-227 (blocked by KAN-226 export, KAN-220 comment); readable report KAN-278
- Decision: KAN-201 (approved testing defaults)
- This scaffold: KAN-202 · Blocks: KAN-206 (screenshot helper), KAN-208
  (Playwright agents)
- Screenshot helper: KAN-206 · Blocks: KAN-208 (agents), KAN-217 (token
  check)
- Fixtures and signed-in login: KAN-205 · Blocks: KAN-239/240/241 (Planner
  runs), KAN-223 (nightly exploratory agent)
- Generated suites: KAN-245 (foundation), KAN-246 (public), KAN-247
  (console), KAN-248 (billing) · integrated by KAN-210 · Blocks: KAN-211
  (owner review), KAN-212 (baselines)
- Baselines + gate: KAN-212 — the comparison is always on; the
  **e2e-baselines** workflow regenerates the baselines in the pinned image
