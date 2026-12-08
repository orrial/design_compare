# The convergence tool: user journeys and the design tree

Grilled and settled 2026-11-25, worktree `dave`. This document is the
decision record of the grilling session plus the journeys it produced. It
feeds the `SYSTEM_DESIGN` update and the tool's `REQUIREMENTS.md`. Format
research: `docs/research-claude-design-artifacts.md` (the old export vs the
new artifact format; §8 resolutions).

---

## 1. The design tree (settled 2026-11-25)

**Root:** design-compare — a public, installable convergence tool (GitHub
App) that compares Claude design artifacts against the implemented web
site. Advisory findings; one wording layer; pipeline failures fail loudly;
the map is the contract.

### Branch 1 — Distribution and operation

| Decision | Settled |
| --- | --- |
| Two repos | **Public engine repo** (tool code, sanitized sample fixtures, personal-identifier-free) + **private first-project repo** (Orrial: config, `screens.json`, `design/` exports, personas, fonts). The Orrial repo is the app's first real installer — dogfood. *(Q-K)* |
| Engine visibility sequencing | Engine repo **starts private while testing, flips public before the app publishes**. The Orrial repo stays private forever. |
| Distribution | **Public GitHub App** — installable via its install URL first; **marketplace listing once proven** (listing needs a public app with webhooks, publisher contact info, a pricing plan; free is fine; review ≈ 2–4 weeks). *(Q-B, Q-G)* |
| The app's topology | **Thin, stateless webhook receiver** you operate, on **Google Cloud Run**: `installation.created` → open **welcome PR** (caller workflow + config skeleton); `pull_request` → read the project's config → **dispatch the workflow**; `workflow_run.completed` → download the fidelity artifact → **post the bot comment verbatim** (`comment.md`, rendered by the workflow — the receiver stays dumb: no Python, no state, no wording decisions). *(Q-H, Q-H2, Q-I)* |
| Where compute runs | **The installer's Actions**: their browsers, their app servers, their minutes; engine fetched by the workflow at a **pinned SHA** from the engine repo; no secrets in installer repos — the receiver holds the app key and mints 1-hour installation tokens per event. *(Q1a, marketplace model)* |
| Updates | **On-request only**: the installer bumps the pinned ref; lands as a reviewable one-line commit; no auto-update mechanism. *(Q-D)* |
| Unconfigured PRs | **Silent** — the app never comments without being configured; the welcome PR and docs carry setup. *(Q-J)* |
| Monetization | **Free in v1, adoption first.** A paid tier can be layered later as receiver-side metering (per-installation run counts) with no architecture change; paid marketplace plans need an organization with a verified domain — deliberately not built now. |
| Operator duties (accepted) | Deploy and monitor the receiver, key custody, installations, public issue triage, publishing steps. |

### Branch 2 — Comparison engine (invariants carried over)

- **The map is the contract**: `screens.json` per project; stale design
  selector fails the run; owner decisions are owner-only (`marked`,
  tolerances, switch-offs, `never_compared`); selectors and display labels
  may be written by developer or agent, guarded by contract tests. *(Q8-R1)*
- **Advisory verdicts**: findings never fail a build; only a broken pipeline
  fails (design does not render, missing font, unexpected outside request,
  stale selector, broken ingest).
- **One wording layer**: the plain layer renders report and comment text;
  in the app model, the workflow renders `comment.md` and the receiver
  posts it verbatim.
- **Coverage-first wording**: a clean screen reads "no differences in the
  measured part", never "matches"; every run carries the `Measured:`
  sentence; **per-screen converged status** (differs / no differences in
  the measured part / not measured) in `fidelity.json` — advisory, never a
  gate. *(Q4-R1)*
- **Visible staleness**: export age and changed-artboard flags on every
  run, advisory, no hard limit. *(Q5-R1)*
- **Arbitration**: the design wins by default; the implementation wins only
  via an owner-recorded accepted difference; agents and developers propose,
  never record. *(Q6-R1)*
- **Lookups-only enforcement at ingest**: a non-lookup `{{ }}` hole fails
  the run naming file and hole (constants `true`/`false` inside
  `hint-placeholder-*` attributes are allowed). *(Q4-§8)*
- **Desktop-only v1**; phones a later J5 extension. *(Q9-R1)*
- **Per-project surface = exactly two things**: one config file (app start
  command, login storage states, fonts source, browser projects, default
  tolerances, map path, export folder; multiple canvases as subfolders) +
  the map. The engine is project-agnostic and swept of portal terms.
- **Token conformance (v1)**: colors + typography, read from the canvas's
  installed design-system copy in the export; **own "Token conformance"
  subsection**, same plain layer; goes live once an Orrial design-system
  artifact exists; in-run staleness report replaces the weekly staleness
  job. *(Q4/Q5-R2, Q7-R1)*
- **Agent interface**: the machine-readable output (fidelity JSON, converged
  status, staleness flags, token drift, coverage) is a **versioned stable
  contract**; owner-only map fields are protected by convention and review,
  not technical enforcement. *(Q3-R2)*

### Branch 3 — v1 non-goals

Token-only/no-server app mode *(superseded by the marketplace model)* ·
hard staleness limit · trend dashboards · phones · marketplace listing
until the app is proven · technical enforcement of owner map fields ·
spacing/radii/shadow token checks · no-app fallback CI mode ·
auto-update of engine pins · monetization/metering.

### Superseded decisions (kept so the log stays honest)

1. *"Token-only, no-server app"* → **thin hosted receiver** (the
   marketplace direction; the receiver is what makes bot comments possible
   for installers).
2. *"Hard-fail on missing CI app credentials"* → **voided**: installer
   repos hold no credentials; loud failures live in the workflow's
   prerequisites and the receiver's handling.
3. *"Tool repo + configured projects"* → refined into the **two-repo
   split** (public engine / private project).
4. Old J7 *"adaptation path"* → replaced by the **J0 install journey**.

---

## 2. Actors

| Actor | Who | Controls | Never touches |
| --- | --- | --- | --- |
| Owner | design authority (you) | Claude canvas + design-system artifact; exports; `marked` flags; tolerances; switch-offs; acceptance of differences | judge verdict logic |
| Developer / Reviewer | roles any human or agent fills (Q1-R1: roles, not people) | the implemented site's code; merge decisions; selector correctness | design exports; owner-only map fields |
| Agent | Claude sessions, first-class implementers (J6) | page code; running the comparison; reading the JSON contract | marking screens; tolerances; recording acceptances |
| CI / workflow | the dispatched reusable workflow in the installer's Actions | measure → judge → render `comment.md` + report → upload artifacts | posting (the receiver posts); marking |
| The app (receiver) | thin Cloud Run function | welcome PRs; dispatching; downloading artifacts; posting `comment.md` verbatim as the bot | running comparisons; editing any text it posts |
| Operator | you, wearing the operator hat | the receiver deployment, the app key, installations, publishing steps | installer repos' content |

---

## 3. The journeys

### J0 — Install the tool on a project (the primary journey)

**Trigger:** a project wants design-vs-implementation comparison.

1. Installer clicks **Install** on the app's page and selects repos.
2. The receiver's `installation.created` handler opens a **welcome PR**
   adding the caller workflow (engine pinned to the current engine SHA)
   and a commented config skeleton.
3. Installer fills the config: the start command for *their* app (web
   server), their login story (storage states), their fonts source, the
   map path, the design export folder — then merges. The start command
   runs as a separate unprivileged user (DC-34), so it must need no
   privilege and nothing outside the project's checkout: an unprivileged
   port, project-relative paths.
4. First PR run: the workflow checks out the pinned engine, starts their
   app, renders the design offline, measures both sides, judges, uploads
   the report artifact and `comment.md`; the receiver posts the bot
   comment. Missing prerequisites (no map, design folder absent, app does
   not start) fail loudly naming the gap.

**Guarantees:** total installer effort = install app → merge one PR →
fill config; zero secrets in their repo; nothing runs on operator
infrastructure.

### J1 — Refresh the design (owner)

**Trigger:** the design changed in Claude, or a run's staleness line
reminds the owner the export is old.

1. Owner opens the canvas in Claude and exports Share → Export → HTML →
   **the whole canvas** (zip) — a human UI action, done by hand.
2. Agent (on request) or owner (per runbook) replaces the checked-in
   export in the project repo and runs ingest validation: file-list
   contract, lookups-only holes, sha256 pins vs recorded, installed
   design-system copy staleness (**reported, not fatal**). The refresh
   commit records the new digest manifest and export date once the owner
   accepts the changed-pages report — the manifest lives at
   `refresh-manifests/<canvas>.json`, at the project root, one file per
   canvas — until accepted, later runs keep
   flagging.
3. Re-run: screens whose artboard bytes changed are flagged "design
   refreshed — review the findings", so a redesign never masquerades as a
   page regression.

### J2 — Converge a page (developer / agent)

**Trigger:** a ticket rebuilds or changes a real page against its design
screen.

1. Implement locally; run one browser project locally
   (`--workers=1`): measure → judge → report.
2. Read the report: side-by-side / slider / difference view, red numbered
   outlines, plain sentences, the `Measured:` sentence, per-screen
   converged status.
3. Close each finding: fix the page, or propose an accepted difference
   (owner records it), or fix the map if the finding is a stale selector
   (pipeline failure — J5).
4. Loop until only accepted differences remain. Exit wording: **"no
   differences in the measured part"** — never "matches".
5. PR: CI dispatches the comparison; the receiver posts/updates the one
   "Design fidelity" comment as the bot. PRs from forks get no run
   (v1 limitation).

### J3 — Review with coverage first (reviewer)

**Trigger:** a PR carries the bot comment.

1. Read the per-screen verdicts **and the `Measured:` coverage sub-lines
   first** — a screen whose regions cover a quarter of the page is mostly
   unverified whatever its verdict.
2. Open the report artifact; look at the PNGs / difference view before
   believing any clean verdict ("zero findings is not a match" is a rule).
3. Accept with the recorded reasons, or send back to J2; accepted
   differences live in the map's switch-off table with measured values
   and dates.

### J4 — Keep tokens true (owner + developer; gated)

**Goes live once an Orrial design-system artifact exists** (owner
prerequisite, not tool code).

1. Tokens change in Claude → refresh the export. v1 cannot tell whether
   the export's tokens are behind the design system, and the report says
   their freshness is unknown.
2. Token check (every run): the colors and typography of the implemented
   site's pages vs the token block each design page carries
   (`data-dc-design-system-vars`) → values outside the tokens as advisory
   lines in the "Token conformance" subsection.
3. Fix the drift, or the owner records the accepted difference.

### J5 — Bring a new screen under comparison (owner + developer)

1. Owner marks the screen in the map (route, counterpart origin/persona,
   regions: structural design selector + app selector, tolerances 8 px /
   ΔE 3.0 as starting values, `fonts_required`).
2. Contract tests validate on commit (routes, personas, marked ⇔ regions,
   switch-off reasons with measured values and dates).
3. First run read like J3: coverage first. Artboards address screens
   directly; the state dimension only where an artboard still carries
   several states.

### J6 — Agent-driven convergence (first-class)

1. The agent implements the page from the artboard markup and runs J2
   steps 1–4 itself; the JSON contract (fidelity, converged status,
   staleness, coverage) is its feedback — no prose parsing.
2. The agent may fix code; it may **not** mark screens, tune tolerances,
   or record acceptances — it proposes and stops (convention + review).
3. The PR carries the same comment, so human review sees what the agent
   saw.

### J7 — Operate the app (operator)

**Trigger:** ongoing duty, plus events (new install, engine release,
publishing step).

1. Receiver runs on Cloud Run; monitor it; key custody stays operator-side
   forever. Missed webhook events are recovered by manual redelivery from
   the app's settings (no auto-retry in v1).
2. Engine updates: cut a release, bump the sample project's pin; installers
   bump theirs on request (J0's welcome PR pins the then-current SHA).
3. Publish sequence: test with the engine repo **private** → flip engine
   public → make the app installable via URL → later, submit the free
   marketplace listing.
4. Public issues: triage; the docs answer setup questions; the two-repo
   split keeps installer projects out of the engine's history.

---

## 4. Still open (not decisions — facts pending)

1. ~~Export zip inspection~~ — **done 2026-11-25**: the contract is the
   **bundled single-file export** (owner decision), fully decoded;
   byte-stability settled (pin the UUID-masked unpack digest). Full record:
   `research-claude-design-artifacts.md` §8.
2. Concrete repo/app names and the engine repo's account location —
   recorded at creation, not decided here.
3. Receiver implementation details (signature verification, artifact
   download size limits, comment size limits) — design work for
   REQUIREMENTS.md, settled by the GitHub API facts then.
