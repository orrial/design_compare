# REQUIREMENTS — M6b: reusable workflow + caller template (DC-21)

Task folder: `20261127T194324Z_m6b_reusable_workflow`. Parent spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(M6 in §6 item 7, R-G1/R-G2 in §3 G, R-F2's AC in §4, R-H1/R-H2/R-H7
consumed in §3 H, ACs §4, testing plan §5 L2 row). Ticket: DC-21
(**unblocked** 2026-11-27 — its only blocker DC-20 merged as PR #8
`265bda3`; moved To Do → In Progress the same day; blocks DC-22 M6c
and DC-24 M7b). Scope sources: the DC-21 description; comment 12702
(the owner-facing release condition written while DC-21 was blocked);
comment 12707 (scope addition handed over from DC-20); the design doc
To-Be section and its M6a decisions; J0 and J2 in
`docs/tool-user-journeys.md`.

**Scope boundaries (sibling tickets, not this one):** DC-22 (M6c)
owns the engine's own CI rebuild and local/CI byte parity of
`fidelity.json`; DC-24 (M7b) owns the receiver that renders the caller
template and reads the correlation artifact; DC-11/13/14 (M2/M3) own
rendering, the app address and measuring; DC-16/DC-17 (M4) own the
report, `comment.md` and `fidelity.json` producers.

**Review log.** Design-review round 1 (2026-11-27): 16 findings — 4
blockers, 9 concerns, 3 suggestions. Every one is applied or recorded
below; §9 lists the disposition of each. Round 2 (same day): 6
blockers, 4 concerns, 2 suggestions; §10 lists their disposition.
Round 3 (2026-11-28, with the judge stage): 1 blocker, 4 concerns, 2
suggestions, all applied (§13).

## 1. As Is (verified 2026-11-27)

- The engine is `engine/ingest.py` + `engine/config.py` +
  `engine/version.py`: stdlib-only, loaded by path, no module imports
  another. There is **no way to run the engine from a config file** —
  ingest's CLI takes explicit paths; `load_config` only loads. The
  only "config-driven run" is a test loop
  (`test_engine_project_agnostic_contract.py`, F10) that ingests each
  canvas itself.
- **No workflow exists** that runs the engine. `.github/workflows/ci.yml`
  runs the test suites only; its own action references are floating
  tags (`actions/checkout@v7` and two more).
- **No caller template, no config skeleton artifact, no correlation
  artifact.** DC-24's receiver has nothing to install into an
  installer's repo and nothing to read back from a run.
- The sample project (`engine/samples/`) loads and digests, but its
  `app_start_command` (`npm run dev`) **cannot run** — the sample has no
  `package.json` — and nothing proves that any route the sample map
  names is served. So "starts the project's app", "app does not start"
  and "the app shows the mapped screens" are unprovable against it.
- Login storage states are committed files validated at config load
  (M6a); no workflow generates them today.
- Tooling note: Kindly Web Search was **not available in the main
  session**. The GitHub Actions facts this design rests on were
  verified against GitHub's official documentation and the pinned
  actions' own `action.yml` files (WebFetch), re-verified by the design
  reviewer against the live docs, the actions' `action.yml` at the
  pinned commits and the runner's function registry, and are listed in
  §7.

## 2. To Be

A project's pull request gets the pinned engine run against it without
the project holding any engine code or secret:

- **`.github/workflows/design-compare.yml`** — the reusable workflow:
  writes and uploads the correlation record as its first two steps,
  then checks out the engine at its pinned commit and the project at
  the PR head, starts the project's app, runs the engine.
- **`engine/run.py`** — the engine's config-driven command:
  `python engine/run.py [PROJECT_DIR] --measure-dir DIR --out-dir DIR`
  loads `design-compare.json`, starts the app, runs the stages that
  exist, stops the app, judges; every missing prerequisite fails loudly
  naming the gap.
- **`app/templates/design-compare.caller.yml`** and
  **`app/templates/design-compare.json`** — the caller workflow template
  and the config skeleton the receiver installs with the welcome PR
  (R-H1), pinned by contract tests the receiver will reuse.
- **A real dry run in this repo's CI** — every pull request calls the
  reusable workflow from the same repository against the sample
  project, so the *same-repository* wiring (call syntax, input passing,
  the self-checkout contexts, the correlation upload, the engine run)
  is proven by GitHub itself on each PR; plus a hermetic test that the
  workflow's engine command reproduces the pinned sample result.

**Progressive acceptance (dispatch-order reading, flagged for owner
review — the same reading M6a recorded and the owner's comment 12702
anticipated).** DC-21 was unblocked with only M6a merged; measuring and
reporting with their artifacts (report zip, `comment.md`, the published
`fidelity.json`) did not exist, and the judge arrived mid-task (§11).
This ticket therefore builds everything that is fully buildable now and everything
DC-24 waits on — the call path, the PR-head and pinned-engine checkouts,
the app start, the loud prerequisite failures, the correlation artifact,
the pins/permissions/concurrency safeguards and the contract suite —
and leaves named seams where an unbuilt stage plugs in. R-G1's
full-letter acceptance (a dry run producing the report zip,
`comment.md` and `fidelity.json`) re-proves when the last producer
lands; it cannot be met today without building four other milestones
inside this ticket.

**What the dry run does not prove (stated, not implied).** A
same-repository call takes the called workflow "from the same commit as
the caller" — on a pull request, the merge commit — so in the dry run
`job.workflow_sha` is a merge commit, not a release pin, and the
workflow file is itself pull-request code (acceptable: the run is
read-only and holds no secret). The cross-repository call, a
public-engine checkout with an installer's token and a real release pin
are first exercised together at staging (DC-25, §8 hand-offs).

**When no correlation artifact exists.** The record is the first thing
the run does, but runs can still complete without it — at least: (1) the
parent workflow's `startup_failure` — an invalid caller workflow runs no
step (R-H7 names this); (2) a run cancelled while *pending* in the
concurrency group — a pending run runs no step; (3) the record step
itself failing before it writes (the runner has no `python3`, the disk
is full), or the upload step failing. What the receiver says about such a
run is governed by R-H7 (a failure line, never silence); see the
hand-off to DC-24 in §8. To let it identify a run that left no artifact,
the caller names each run after the PR number and head SHA (`run-name`);
whether that name is evaluated for a `startup_failure` run is unverified
(M7).

### Design decisions and why

- **One pin, not two.** The engine is checked out at
  `job.workflow_repository` / `job.workflow_sha` — the repository and
  commit of the workflow file the caller's `uses:` line pinned. The
  installer's file therefore holds exactly one literal pin (AC R-F2:
  "the workflow's engine ref is a literal pin in the installer's file"),
  and the workflow YAML and the engine code can never come from
  different commits. A separate `engine_ref` input was rejected: two
  pins drift, and a caller could point the engine somewhere other than
  the workflow it just called.
- **The pin is a full commit SHA, and R-I3's tag wording needs the
  owner's ruling (§8).** R-G2 and R-F2 say SHA; AC R-I3 says "the sample
  workflow's pin references a tag". GitHub documents a concrete reason
  for the SHA: when a reusable workflow is referenced by anything other
  than a SHA, "re-running all jobs" uses the current reference while
  "re-running failed jobs" uses the first attempt's SHA — two attempts
  of one run could execute different engines, and `engine.sha` in the
  correlation record would differ between them. This ticket follows
  R-G2/R-F2; the parent text should be reconciled by its owner.
- **The correlation record is written before any checkout, by an inline
  script, not by the engine.** R-H7 needs the record precisely when a
  run fails — and a failed checkout (engine unreadable, PR head gone)
  is a failure in which no engine code ever ran. The writer is a
  stdlib-only Python heredoc run by the runner's own `python3`, so it
  depends on nothing the run downloads. Every value reaches the script
  through `env:`; no `${{ }}` expression appears inside any `run:`
  block (GitHub's script-injection guidance).
- **"Always-running first step" is two steps: write, then upload.** An
  upload needs a file. Both carry `if: always()` and both precede every
  other step, which is the literal intent of R-G1 (whose sentence lists
  the artifact first and the checkouts after it).
- **The record is written before its inputs are validated.** A run that
  fails validation must still be correlatable, or its pull request gets
  no verdict at all. The step therefore writes the record first, then
  checks the dispatch inputs and exits non-zero naming the input; the
  upload that follows is `if: always()`, so the artifact exists either
  way.
- **The record is small, versioned and self-identifying.** R-G1 asks
  for "installation, repo, PR, dispatch inputs". The four dispatch
  inputs appear twice on purpose: as top-level keys (what the receiver
  correlates on) and as a verbatim `inputs` echo (what M7 compares
  against the `workflow_run` payload — "dispatch inputs verified at
  M7"). `engine.repository`/`engine.sha` say which engine produced the
  run; `run.id`/`run.attempt` let the receiver confirm the artifact
  came from the run it is holding, including after a re-run.
  `schema_version` follows the repo's rule that a contract read by an
  independently deployed party is versioned (R-D5's discipline).
- **All inputs are `type: string`.** GitHub requires that "the data type
  of the input value must match the type specified in the called
  workflow", so the receiver's dispatch call, the caller's forwarding
  and the called workflow's declaration share one type and the record
  echoes the dispatch inputs verbatim. GitHub's expression language has
  no `toString()`; the CI dry run turns the event's numeric PR number
  into text with `format('{0}', …)`.
- **`project_path` input (default `.`)** — the folder inside the
  checked-out project that holds the config. Installers never see it;
  it exists because the sample project lives at `engine/samples`, not
  at a repository root, and without it this repo could not dry-run the
  workflow against its own sample.
- **Concurrency is declared on the called workflow's job, keyed by the
  PR alone.** GitHub's warning about a called workflow is written on
  `jobs.<job_id>.concurrency.group`: the same value in the caller and
  the called workflow cancels the workflow that is already running. The
  job-level form is the one the docs name, so it is the one used; a
  top-level `concurrency` in the called workflow is reported by the
  contract as a misplaced block. The group is defined in exactly one
  place — the engine's file, where no installer can forget or weaken it
  — and contains only the PR number: a run id, attempt or SHA in it
  would defeat R-G2's "two concurrent runs on one PR share the
  concurrency group". `cancel-in-progress: true` keeps one verdict per
  PR head: a new push supersedes the run of the old head. Recorded
  limit: the group does not know which head is newer — re-running an old
  run, or a late dispatch of an old head, cancels the newer head's run
  (hand-off to DC-24).
- **`permissions: contents: read` on both sides, and no secret in
  either file.** GitHub documents that a calling job with no
  `permissions` passes the repository's *default* token permissions to
  the called workflow. The caller's calling job therefore declares
  `contents: read` (what is passed) and the called workflow declares it
  at top level. A job-level block overrides the top-level one and can
  widen it up to what the caller grants, so the called workflow's job
  carries none. Either side alone leaves a hole: caller-only means an
  engine edit could widen what a wider caller passes; called-only relies
  on inheritance the docs do not promise. Neither file may touch a
  secret — no `secrets` key (`secrets: inherit` would hand every caller
  secret to the engine), no expression naming the `secrets` context or
  `github.token`: a `workflow_dispatch` workflow *can* read repository
  secrets, so R-H5 ("installer repos hold no secrets") is guaranteed by
  the file's content, pinned by the contract.
- **`cache-mode: none` on both sides.** The receiver dispatches the
  default-branch workflow, and that run executes the PR's app. By
  default a `workflow_dispatch` run may create or overwrite caches in
  the default branch's scope (KS-14), so PR code could plant a cache a
  more privileged workflow later restores; `contents: read` does not
  limit this. Nothing here uses a cache. The caller's calling job sets
  it (that caps the called workflow) and the called workflow sets it at
  top level. It ships in the first template because installers take
  updates only on request.
- **"Third-party actions" is read as "every action this repository
  does not control", `actions/*` included.** GitHub's hardening
  guidance makes no first-party exception ("pin references to actions
  to a commit SHA"), and tags can be moved. Every `uses:` in both
  workflow files is pinned to a full 40-character SHA with a version
  comment. `ci.yml`'s existing floating refs are **left alone** — they
  predate this ticket and the CI rebuild is DC-22's; the dry-run job
  added to `ci.yml` has no `uses:` of its own beyond the workflow call.
- **The system under test is separated from the engine.** Neither
  checkout keeps its credentials (`persist-credentials: false`): the
  token would otherwise sit in the project checkout's git config, where
  the app's start command — code from the PR — could read it. The
  engine is checked out under `design-compare-engine/` and the project
  under `project/`. Recorded limit (not solved here): the app runs as
  the same OS user as the engine, with write access to the engine's
  code, the correlation record and any later output. Moving files does
  not stop tampering: **everything this run uploads must be treated as
  controllable by the PR's code**. Real isolation needs a separate job
  or user (DC-16/DC-17's decision); the receiver's rule is in §8.
- **The contract pins what actually runs.** Engine checkout in
  `design-compare-engine/`, then project checkout in `project/` (two
  sibling folders: a checkout cleans its own target, so neither may
  contain the other), and the engine step runs the pinned checkout's
  `engine/run.py` with the working directory `project/<project_path>`.
  The recommended install path of the caller in an installer is
  `.github/workflows/design-compare.yml` — DC-24 dispatches it by name
  and owns the final choice.
- **The engine's run is one command, not workflow shell steps.** The
  same `engine/run.py` serves CI (R-G1) and a developer's terminal
  (R-G3: "the engine runs locally without CI — same config, same
  outputs"), and it is testable at L1 with real processes. Backgrounding
  an app from workflow shell steps was rejected: untestable, and shell
  backgrounding differs between steps.
- **The engine runs on the same interpreter version as the tests.** The
  workflow sets up Python `"3.12"` — the version `ci.yml` pins for the
  suites — before the engine step, so the dry run and the suites that
  test it agree. The first step (the record) deliberately runs on the
  runner image's own `python3` before anything is downloaded; it writes
  plain JSON. `ubuntu-latest` is kept to match `ci.yml` and is a
  floating image: recorded, not overlooked — DC-22 owns parity.
- **"The app started" means "did not exit within a short startup
  window" (5 s).** The config schema is a closed key set (M6a) with no
  app address, so an HTTP readiness check has nothing to probe; the
  address is M3b's decision (DC-13). This catches the failures the
  journeys name — an app that exits at launch (missing dependency, port
  taken) — and reports it as soon as it exits, naming the command, its
  exit code and its last output. The run checks once more after the
  stages, before stopping: an app that exited meanwhile fails the run
  (a slow dependency install that fails after the window must not end
  green). Today's stages take well under a second, so this proves
  little more than the window does until M3's measuring stage talks to
  the app. *Seam:* when the app address lands, a readiness check
  replaces the window behind the same failure; it must respect M6a's fetch-client ban (`urllib.request`
  and `http.client` are banned imports under `engine/`; `socket` is
  not) — either a raw-`socket` loopback request or an explicit
  amendment of the ban is DC-13's decision (§8).
- **The app's output goes to a temporary file, never a pipe.** A pipe
  nobody drains hangs an app after roughly 64 KB of output — it would
  still be "alive", pass the window and run against a frozen server.
  The file is what the start failure quotes.
- **The run order is fixed: config → app → stages → stop → judge.**
  Loading the config first means a missing map or export fails before
  anything is started ("fails at load, before any stage", M6a). Ingest +
  design digest per canvas run while the app is up, where measuring
  (M3b) will join them; the judge (M3c) reads only files, so it runs
  after the app is stopped.
- **The judge is a stage of the same run** (scope addition, DC-14 ticket
  comment 12717, after DC-14 merged on 2026-11-28 as PR #9). `run.py`
  takes `--measure-dir` and `--out-dir`, both required and without
  defaults (M3c: "the workflow owns the run layout"); the workflow
  passes `$RUNNER_TEMP/design-compare/measure` and `.../report`, outside
  `project/`. It is a stage of `run.py` and not a workflow step so that a
  local run produces the same outputs (R-G3). The judge keeps its own
  contract: differences exit 0, a broken pipeline (unusable input,
  tolerance conflict, stale map) exits 2 and fails the run, quoting the
  judge's message. Until measuring exists the judge finds no
  measurements and says so (`measure_dir_found: false`, the browsers
  listed as missing) — it still refuses a broken map or a tolerance
  conflict, which is what it adds today. Because a green run then
  compares nothing, `run.py` adds one line after the judge's saying that
  nothing was measured and the design was not checked. Its output files
  are not
  uploaded yet: the report contract is M4's. Earlier judge output in
  `--out-dir` is removed before anything else, so a failed run leaves
  nothing old to read. *Hand-off:* the measuring step must fail the run
  when it fails (DC-13).
- **The app is stopped as a whole process tree, in a `finally`, and a
  failed stop is a failure.** A dev server started through a shell is a
  grandchild; killing only the shell leaves it running — on a
  developer's machine that is a port held until reboot and a "did not
  start" on the next run. POSIX: a new session per app, killed as a
  group, after which the stop waits (up to 5 s) until the group is
  empty: a kill is not instant, and on Linux the server — the shell's
  child — still held its port when the stop returned (found by this
  PR's first CI run). Running out of that time is not a failure: a dead
  process that nobody collects keeps its group alive (a container
  without an init process). The wait cannot tell that from a process
  still alive after 5 s, which is therefore not reported either. macOS
  answers "not permitted" while only dead processes are left: the wait
  goes on and fails only if that lasts, and a refused kill is tolerated
  when the shell has already exited (not tried on a Mac). Windows: `taskkill /T /F`. A stop that
  fails — an OS error, or
  a tree kill that reports failure while the app is still running — is
  not swallowed: it becomes the failure line (replacing an earlier
  failure of the same run, if any). The command must run the app in the
  foreground. Recorded limits: on Windows a command that starts its
  server in the background and then exits leaves that server running —
  the tree of a root that is gone cannot be walked (POSIX ends it with
  the group); and an engine process killed by a signal (`SIGTERM`,
  `SIGHUP`) skips the stop, leaving the app running on a developer's
  machine (a CI runner is discarded; Ctrl+C does stop it).
- **The sample project gets a runnable app that serves the mapped
  screens.** `app_start_command` becomes
  `python -m http.server 8765 --bind 127.0.0.1 --directory app`,
  serving static pages from `engine/samples/app/`. A static server
  resolves a route to a folder's `index.html` and drops the query
  string, so the pages live at `app/alpha/index.html` and
  `app/beta/index.html` — a file named `alpha.html` would never be
  served at `/alpha`. A route without a trailing slash is answered with
  a redirect to the folder (`/alpha` → 301 → `/alpha/`, then 200;
  recorded for DC-13, which decides how measuring treats redirects). The
  pages carry every app-side selector of their screen — the regions'
  `app` selectors; `ready` and `prepare` address the *design* page.
  `--bind 127.0.0.1` keeps a local run off the network. Recorded limit:
  on Windows this server can bind a port that is already taken, so a
  leftover server there is not reported (the test checks the port is
  free first).
  Stdlib only, no Node install: the dry run starts a real app and the
  "app does not start" failure is provable against a copy. `python`
  rather than `python3`: the interpreter that runs the engine is the
  one on PATH (setup-python in CI, a venv locally), and `python3` is
  absent from Windows venvs and — on this owner's machine — a store
  alias rather than an interpreter. No existing test asserts the
  sample's start command.
- **The dry run has two halves.** *Hermetic:* a test runs the workflow's
  engine command on the committed sample and compares the result with
  **constants pinned in the test** — comparing it with a digest the
  same test computes would pass on every platform even where the two
  platforms differ, which is the drift R-G1/R-G3 care about (the
  digest is verified independent of the checkout's line endings).
  *Real:* a `ci.yml` job calls the reusable workflow from the same
  repository on every pull request — the only thing that can prove
  GitHub's own behaviour (call syntax, input passing, the
  self-checkout contexts, the upload). `act` was not used: it does not
  emulate reusable-workflow calls faithfully and adds a dependency this
  stdlib-only repo does not carry.
- **The caller template and the config skeleton are committed artifacts
  under `app/templates/`** — not under `.github/workflows/` (an
  unparsable placeholder file there raises workflow-file errors) and
  not under `.github/workflow-templates/` (a GitHub-managed folder with
  its own semantics). The caller carries two placeholders,
  `__ENGINE_REPOSITORY__` and `__ENGINE_SHA__`, that the receiver
  substitutes; the contract test renders the template and applies the
  same rules as to any real caller, so a forgotten substitution fails.
- **The config skeleton is a real `design-compare.json` with a typical
  project's values** (file name per scope note 12707 and M6a: the
  receiver detects "configured" by `CONFIG_FILENAME`). JSON carries no
  comments, so — as M6a recorded — the "commented" part is the welcome
  PR body. Its values: conventional paths (`design-export`,
  `map.json`, `routes.json`, `personas.json`, `login-states/owner.json`,
  `fonts`), `chromium`, and a start command that is an explicit
  placeholder. J0 step 3 has the installer fill the config *then*
  merge; an installer who merges it unfilled gets M6a's load failure
  naming the first missing path on every pull request — the loud
  behaviour R-G2 asks for, flagged to the owner in §8.
- **The caller has no `concurrency` block** (see above) and is
  triggered by `workflow_dispatch` only: the receiver dispatches the
  default-branch copy (R-H2), and the PR head is checked out only as
  the system under test.
- **Bounded run: `timeout-minutes: 30` on the job.** The default is
  360 — a hung app would hold a runner for six hours on the installer's
  minutes. Not made configurable: nothing asks for it yet.

### Storage-state sequencing (scope note 12707)

M6a made login storage states committed files that the config loader
checks at load time. This workflow generates none, so there is nothing
to sequence today; the constraint is nevertheless made structural: the
engine step is the **last** step and the config load is the **first**
thing `engine/run.py` does. A future run-start generator therefore
belongs between the checkouts and the engine step — pinned by the
contract rule "the engine step is last", recorded in the design doc.

## 3. Requirements

1. **G1 — Reusable workflow.** `.github/workflows/design-compare.yml`
   triggers on `workflow_call` only (never on this repository's own
   pushes or pull requests), defines one job `compare` on
   `ubuntu-latest` with `timeout-minutes: 30`, and takes exactly five
   `type: string` inputs: `installation_id`, `repository`,
   `pull_request_number`, `pull_request_head_sha` (each required) and
   `project_path` (default `.`). A `setup-python` step pins `"3.12"`
   ahead of the engine step.
2. **G2 — Correlation artifact first and always.** The job's first two
   steps — ahead of every checkout — write the correlation record and
   upload it as the artifact `design-compare-correlation` (file
   `correlation.json`); both run under `if: always()`. The upload fails
   when the file is absent (`if-no-files-found: error`) and replaces
   the artifact on a re-run (`overwrite: true`). The record's fields:

   | Key | JSON type | Content |
   | --- | --- | --- |
   | `schema_version` | number | `1` |
   | `installation_id` | string | the input, verbatim |
   | `repository` | string | the input, verbatim (`owner/repo`) |
   | `pull_request_number` | string | the input, verbatim — decimal digits |
   | `pull_request_head_sha` | string | the input, verbatim — 40 hex characters |
   | `inputs` | object | the five inputs by name, verbatim (strings) |
   | `engine.repository` | string | `job.workflow_repository` |
   | `engine.sha` | string | `job.workflow_sha` |
   | `run.id` | number | `github.run_id` |
   | `run.attempt` | number | `github.run_attempt` |

   After writing, the step validates the dispatch inputs — the four
   non-empty, the head SHA 40 hex characters, the PR number digits —
   and exits non-zero naming the input and what it got; the record
   stays on disk.
3. **G3 — Checkouts and engine step.** First the engine is checked out
   from `job.workflow_repository` at `job.workflow_sha` (the workflow's
   own commit — one pin) into `design-compare-engine/`; then the project
   from `inputs.repository` at `inputs.pull_request_head_sha` into
   `project/`. Neither checkout persists credentials. The engine step is
   the last step of the job; it runs
   `design-compare-engine/engine/run.py` with the working directory
   `project/<inputs.project_path>`, passing `--measure-dir` and
   `--out-dir` under `$RUNNER_TEMP/design-compare/` (outside `project/`).
4. **G4 — Engine run command.** `engine/run.py [PROJECT_DIR]
   --measure-dir DIR --out-dir DIR` (project default: the working
   directory; the two folders required) first removes the judge's earlier
   output from `--out-dir`, loads `PROJECT_DIR/design-compare.json`,
   starts the app with the config's `app_start_command` in
   `PROJECT_DIR`, runs the stages that exist (ingest + design digest
   per canvas), stops the app, and runs the judge with the project's
   config and the two folders. When the judge read no measurement, one
   further line says nothing was measured and names the folder. On POSIX
   the stop returns once the app's process group is empty (bounded).
   Success: exit 0, one line per canvas,
   `NAME design digest SHA256`, in canvas order, then the judge's
   summary line. A judge that exits non-zero fails the run with its
   message. Failure: exit 1 and one line on stderr,
   `design-compare run failed: CAUSE`, where
   CAUSE names the gap for each case — absent config (file named),
   missing map (field and path named), missing export folder (field and
   path named), app that exits during startup (`the app did not start: …`
   with the command, the exit code, and the app's last 20 output lines
   each cut to 200 characters and joined with ` | `, or `(no output)`),
   an app that has exited by the time the stages end
   (`the app did not stay up: …`, same content), a stage that fails
   (canvas named), an app that cannot be stopped (the reason's text).
   The app's output goes to a temporary file.
   The startup window (5 s) is injectable in length and in the wait it
   uses, so no test's outcome depends on how long the window takes. The app is stopped on every
   path, success or failure. The module is stdlib-only, imports no
   fetch client, and carries no banned term.
5. **G5 — Least privilege, no secrets, no cache.** The called workflow
   declares top-level `permissions: contents: read` and no job-level
   block; the caller's calling job declares `permissions: contents:
   read`. Nothing wider, on either side. Neither file has a `secrets`
   key or names the `secrets` context or `github.token`. The called
   workflow declares top-level `cache-mode: none` with no job-level
   override; the caller's calling job declares `cache-mode: none`.
6. **G6 — Per-PR concurrency.** The called workflow's `compare` job
   declares `concurrency` with the group `design-compare-pr-` plus the
   PR number and `cancel-in-progress: true`; it references no other
   run-specific value. The called workflow has no top-level
   `concurrency`; the caller defines none.
7. **G7 — Pins.** Every `uses:` in the reusable workflow and in a
   rendered caller is pinned to a full 40-character commit SHA. The
   caller's `uses:` is
   `{owner}/{repo}/.github/workflows/design-compare.yml@{40-hex}`.
   There is no engine-ref input.
8. **G8 — Caller template and config skeleton.**
   `app/templates/design-compare.caller.yml`: triggered by
   `workflow_dispatch` only; four required `type: string` inputs (the
   dispatch inputs of G1); one job that calls the reusable workflow,
   forwarding all four inputs; a `run-name` carrying the PR number and
   head SHA inputs; the two placeholders `__ENGINE_REPOSITORY__`
   and `__ENGINE_SHA__` each appear exactly once.
   `app/templates/design-compare.json`: file name equals
   `CONFIG_FILENAME`; same shape (keys and value types, recursively)
   and same `schema_version` as `engine/samples/design-compare.json`.
9. **G9 — Workflow contract suite.**
   `tests/integration/test_design_compare_workflow_contract.py` holds
   the rules above: the committed reusable workflow and the rendered
   caller template have no problems, and **every rule fails on its own
   mutation** — including the two R-G2's acceptance names (an unpinned
   action; a removed `permissions:` block) — plus: the correlation step
   executed with known values writes exactly the record of G2; a run on
   the same PR evaluates to the same concurrency group and a run on
   another PR to a different one; the CI dry-run job's wiring. The keys
   of each workflow, job and step are closed sets, so a key that would
   disarm a rule (`shell`, `defaults`, `if`, `continue-on-error`) is
   itself reported.
10. **G10 — Dry run.** *Hermetic:* `engine/run.py` on the committed
    sample prints exactly the pinned digest line of the sample canvas,
    which equals what a direct run of the stages computes, followed by
    the pinned judge line and the nothing-measured notice, and writes
    `summary.json`. *Real:*
    `ci.yml` gains a job `design-compare-dry-run` that runs on
    `pull_request` only, after `unit-and-contract-tests`, with job-level
    `permissions: contents: read` and `cache-mode: none`, and calls
    `$/.github/workflows/design-compare.yml` with `installation_id`
    `ci-dry-run`, the current repository, the event's PR number turned
    into text with `format('{0}', …)`, the **PR head SHA**, and
    `project_path` `engine/samples`.
11. **G11 — Runnable sample app.** The sample project's
    `app_start_command` starts a real app with no dependencies
    (`python -m http.server 8765 --bind 127.0.0.1 --directory app`)
    that answers every route the sample map names with an HTML page
    (following the server's folder redirect), and each page matches
    every app-side selector (`regions[].app`) of the screens mapped to
    that route.
12. **G12 — CI lockstep.** The two new suites are in `ci.yml`'s pytest
    list and in `CI_TEST_FILES`; `engine/run.py` joins
    `KNOWN_ENGINE_MODULES` so the project-agnostic sweep is pinned to
    keep scanning it.

## 4. Acceptance criteria

- **G1** The parsed workflow's `'on'` is exactly `{"workflow_call": …}`;
  the inputs are exactly the five named, all `type: string`, the four
  dispatch inputs `required: true`, `project_path` defaulting to `.`;
  one job, `ubuntu-latest`, `timeout-minutes: 30`, a `setup-python` step
  pinning `3.12`. Each of these mutations is reported: an added `push`
  trigger; a `number`-typed input; a dispatch input made optional; the
  Python pin moved; no timeout.
- **G2** With known values in the step's environment, executing the
  committed step's script writes exactly the G2 record (field set,
  types and values). With an empty required input, a non-hex head SHA
  or a non-numeric PR number the script exits non-zero naming the
  input, and the record is still written. Each of these mutations of
  the workflow is reported: the record step or the upload losing
  `if: always()`; a checkout placed ahead of them; the upload set to
  tolerate a missing file; `overwrite` turned off; the artifact or
  file renamed; an `${{ }}` expression inside a `run:` block; a record
  input wired to the wrong expression.
- **G3** Each of these mutations is reported: the project checkout
  moved off the PR head; the engine checkout on a branch or
  `github.sha`; either checkout path changed or the two swapped; a
  checkout persisting credentials; the engine step not last, removed,
  running another script, or in another working directory.
- **G4** On a valid temporary project: exit 0, one digest line per
  canvas, each equal to the stage's own digest, then the judge's line
  and, when it read no measurement, the notice naming the folder (never
  when it read one); `summary.json` in `--out-dir`; the app process is
  gone afterwards. On POSIX a server that is the shell's child has closed
  its port when the stop returns; the wait for the group is bounded; a
  group that stays refused fails the stop. A
  map the judge refuses and a measurement file it cannot use (proving
  `--measure-dir` reaches it) each exit 1 with `judge: …` on the one
  line. A run that fails before the judge leaves no earlier
  `summary.json`. Without either folder flag the command refuses to run. With a missing map, a missing export folder, and no
  config file: exit 1, the message names the field/path or file, and
  the app start command was **never run**. With an app command that
  exits (code 3, printing a reason): exit 1, the message names the
  command, the code and the reason. With an app that exits after the
  startup window but before the stages end: exit 1, "did not stay up".
  With a corrupt canvas bundle: exit
  1, the message names the canvas, and the app is gone. The workflow's
  exact command (the engine step's own `run` line, folders filled in)
  succeeds through a real interpreter. "App gone" is proven on POSIX runners and on
  Windows for an app that runs in the foreground (the background
  limit above is recorded, not tested). The sweep contracts pass with
  the new module in the scanned set.
- **G5** Both files' permissions are exactly `{"contents": "read"}`
  and their `cache-mode` is `none`. Reported, on either side: a removed
  or widened permissions block; a job-level block in the called
  workflow; `cache-mode` removed or widened (including a job-level
  override); `secrets: inherit`; a `secrets` context reference in any
  spelling (`secrets.X`, `secrets['X']`, `toJSON(secrets)`);
  `github.token`.
- **G6** Two runs on PR 12 (different run id, attempt and SHA) evaluate
  to one group; a run on PR 13 to another. Removing the block, moving
  it to the workflow's top level, keying it on the run id, or turning
  `cancel-in-progress` off is reported; a `concurrency` block in the
  caller is reported.
- **G7** Every `uses:` in both files matches `@` + 40 hex. Replacing
  one pin with `@v7` or `@v7.0.1`, or a caller pin that is not a SHA
  (a tag, or an unrendered placeholder), is reported.
- **G8** The rendered template passes the caller rules (a missing
  `run-name`, or one without the PR number or head SHA, is reported);
  the skeleton's
  name equals `CONFIG_FILENAME` and its shape equals the sample's. A
  skeleton missing a field, carrying an extra field, or with a retyped
  value fails the shape comparison (proved on copies).
- **G9** `check_reusable` / `check_caller` / `check_dry_run` /
  `check_correlation_record` return `[]` on the committed files and a
  non-empty list for every mutation (the mutation lists are the rule
  inventory; ids name the rule).
- **G10** The hermetic dry-run test passes on the committed sample; the
  real job exists in `ci.yml` with the G10 wiring (mutations: job
  removed; runs on push; permissions removed or widened; an input
  dropped; `cache-mode` removed or widened; the PR number passed as a raw number; the head SHA replaced
  by `github.sha`; another `uses:` target; another `project_path`;
  `needs` removed) — and is **green on this ticket's
  own pull request**.
- **G11** A test checks the port is free, then starts the sample's app
  with the config's own start command; every route in the sample map
  ends in 200 through it; every `regions[].app` selector of the screens
  mapped to a route matches at least one element of the page served
  there. A page that drops a mapped selector, a route with no page, or a
  selector form the test's matcher does not support, fails the test.
- **G12** The CI contract suite passes with both new suites listed;
  `test_sweep_actually_scans_the_known_engine_modules` passes with
  `run.py` in the set.

## 5. Testing plan

| Layer | What | Notes |
| --- | --- | --- |
| L1 unit (`tests/unit/test_engine_run.py`) | G4: the start gate (an app that exited fails naming command, code and output; the failure is single-line with long output cut); `stop_app` ends the whole process tree, returns only when the server's port is closed, bounds that wait, handles refused signals and queries, and tolerates an app that already exited; the nothing-measured notice appears only when no measurement was read; `main` on temporary projects — valid run (two canvases, in order), default directory, missing config / map / export (app never started), app exits, app gone before the stages end, stage fails, failed stop, app gone after success and after a failing stage; the real command line through a real interpreter | stdlib module loaded by path; real child processes only where the claim is about processes; the startup window is injected (short for a live app; the wait itself is replaced by "return once the stand-in app has reported its process id") so no test depends on timing |
| L2 contract (`tests/integration/test_design_compare_workflow_contract.py`) | G1–G3, G5–G10: `check_reusable`, `check_caller` (rendered template), `check_dry_run`, `check_correlation_record` — each real file clean, each rule's mutation reported; the correlation script executed through the interpreter (the heredoc wrapper is pinned as text); concurrency group evaluated; skeleton shape; hermetic dry run against pinned constants | the house real/mutations pattern (`check_x(parsed) -> list[str]`); pyyaml for the test only |
| L2 contract, real local server (same suite) | G11: the sample app started by the engine's own launcher; each mapped route fetched over loopback and its selectors matched against the served HTML | a real process and a real socket on 127.0.0.1:8765 (the port the config names); waits on a condition with a timeout, never on a sleep |
| CI (real dry run) | G10's real half: the `design-compare-dry-run` job on this PR | proves GitHub's behaviour on github.com: call syntax, typed inputs, `job.workflow_*`, the upload — and that the runner image has `python3` |
| CI lockstep | both suites added to `ci.yml` and `CI_TEST_FILES` | the established pattern |
| mutation checks (hand) | unpin one action; delete `permissions:`; move the concurrency block to the top level; put a checkout first; move the project checkout to `github.sha`; pass the raw PR number; add a `secrets.` reference; delete a sample page's `nav` | each must make a named test fail with the rule in the message |

Layer note: process start/stop and the config-driven sequence are L1
(each claim is about one unit with real processes); the two workflow
files are contracts between this repository and GitHub/the receiver,
hence L2; the sample-app check is a contract between three committed
files (config, map, pages) that only a running server can prove. No
L3/L4 test is added: the staging J0 run (L4) is DC-25's and is the
first place a real installer, a real dispatch and the receiver's read
of the correlation artifact are exercised together.

Not re-proven here (recorded, not silent): config schema validation
(M6a's suite), ingest/digest (M1's suite), and the existing CI
contract's rules — untouched and must stay green.

## 6. Implementation plan (smallest sequential changes; test first)

1. **Design record.** This file → `system-design-reviewer` rounds.
   Then the M6b section in `docs/SYSTEM_DESIGN-design-compare.md`,
   the step file `.system_design/steps/m6b_reusable_workflow.md`,
   regenerated index (`python scripts/regenerate_step_index.py`, exit
   0). Verify: section matches this REQUIREMENTS; reviewer has no open
   finding.
2. **Engine run command, TDD.** Write `tests/unit/test_engine_run.py`
   (red — module missing), then `engine/run.py` (green); add `run.py`
   to `KNOWN_ENGINE_MODULES`. Verify: each failure-case test watched
   red for the right reason; suite green locally (on CI from step 5).
3. **Runnable sample app.** Add `engine/samples/app/` pages and switch
   the sample's `app_start_command`. Verify: the served-route test;
   `engine/run.py engine/samples` with the two folder flags exits 0
   locally.
4. **Workflow contract suite, TDD.** Write
   `tests/integration/test_design_compare_workflow_contract.py` (red —
   files missing), then the reusable workflow, the caller template and
   the skeleton. Verify: real-file tests green; every mutation still
   reported; the correlation record test passes against the committed
   script.
5. **Dry run + CI lockstep.** Add the `design-compare-dry-run` job and
   both suites to `ci.yml` and `CI_TEST_FILES`. Verify: CI contract
   suite green locally; on the PR, both jobs green — the real dry run
   included.
6. **Full verification.** Every suite in the CI list locally where this
   Windows checkout allows (standing rule: Windows failures trust CI);
   `ruff==0.17.0` clean on every new/changed Python file.
7. **Review + land.** `code-reviewer` after each code step (spec trace:
   this REQUIREMENTS + parent §3 G); converge to APPROVE; one PR from
   `worktree-dave` to `main` with a Product-Owner Context section;
   Jira DC-21 implementation comment + hand-off comments on the
   affected tickets; watch checks and reviewer comments; **do not
   merge** (owner merges).

## 7. Third-party facts this design rests on

Sources: GitHub Docs ("Workflow syntax for GitHub Actions", "Reuse
workflows", "Reusing workflow configurations", "Security hardening for
GitHub Actions", "Contexts", "Expressions", "Sharing actions and
workflows from your private repository") and the three actions'
`action.yml` at their pinned commits, read and re-verified
2026-11-27. Kindly Web Search was unavailable in the main session; the
design reviewer re-verified each fact against the live docs.

| # | Fact | Source | State |
| --- | --- | --- | --- |
| KS-1 | A same-repository caller writes `./.github/workflows/{filename}` or `$/.github/workflows/{filename}` — "`$/` … is the recommended syntax", takes no `@{ref}`, and is not available on GitHub Enterprise Server; either way "the called workflow is from the same commit as the caller workflow". A cross-repo caller uses `{owner}/{repo}/.github/workflows/{filename}@{ref}`, `{ref}` being "a SHA, a release tag, or a branch name" | Reuse workflows | corrected (round 1) |
| KS-2 | `job.workflow_repository` / `job.workflow_sha` are the owner/repo and the commit SHA of the workflow file that defines the current job; the docs show a reusable workflow checking out its own source with exactly these two contexts. Not available on GitHub Enterprise Server (round-2 reviewer) | Contexts | confirmed |
| KS-3 | "If `jobs.<job_id>.permissions` is not specified in the calling job, the called workflow will have the default permissions for the `GITHUB_TOKEN`"; permissions passed from the caller "can be only downgraded (not elevated)" | Reusing workflow configurations; Reuse workflows | confirmed |
| KS-4 | A workflow-level concurrency expression "can only use `github`, `inputs` and `vars` contexts" (a job-level one, the form used here, may also use `needs`, `strategy` and `matrix`); by default a pending run in the group is cancelled, and `cancel-in-progress: true` also cancels the running one (`queue: max` would keep up to 100 pending but cannot be combined with it). GitHub's caller/called warning is phrased on `jobs.<job_id>.concurrency.group`: the same value in both "will cause the workflow that's already running to be cancelled" | Workflow syntax; Reusing workflow configurations | corrected (round 1) |
| KS-5 | "Pin references to actions to a commit SHA"; verify the SHA belongs to the action's repository; for untrusted input in an inline script, pass it through an environment variable | Security hardening | confirmed |
| KS-6 | `on.workflow_call.inputs.<input_id>.type` must be `boolean`, `number` or `string`, and "the data type of the input value must match the type specified in the called workflow". The expression functions are exactly `contains`, `startsWith`, `endsWith`, `format`, `join`, `toJSON`, `fromJSON`, `hashFiles`, `case` — there is **no `toString()`**; a number reaches a string input through `format('{0}', …)` | Workflow syntax; Reuse workflows; Expressions | corrected (round 1 — the earlier `toString()` claim was wrong) |
| KS-7 | `timeout-minutes` default is 360 | Workflow syntax | confirmed |
| KS-8 | `actions/checkout` v7 inputs `repository`, `ref`, `path`, `persist-credentials` (default `true`); `actions/upload-artifact` v7 inputs `name`, `path`, `if-no-files-found` (`warn`/`error`/`ignore`, default `warn`), `overwrite` (default `false`) | the actions' `action.yml` | confirmed |
| KS-9 | Pin SHAs: `actions/checkout` v7.0.1 `3d3c42e5aac5ba805825da76410c181273ba90b1`; `actions/setup-python` v7.1.0 `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`; `actions/upload-artifact` v7.0.2 `cf430e030ddbb5b0abf93d22962f4752f3646cd9` (all three `node24`) | GitHub's tag refs; each `action.yml` | confirmed |
| KS-10 | `upload-artifact` `overwrite`: "If true, an artifact with a matching name will be deleted before a new one is uploaded. If false, the action will fail if an artifact for the given name already exists." That a re-run keeps the earlier attempt's artifacts, so that `overwrite: true` is what lets the re-run upload, is **unverified** | `actions/upload-artifact` `action.yml` at the pin | confirmed |
| KS-11 | For a reusable workflow referenced by anything other than a SHA: "Re-running all jobs in a workflow will use the reusable workflow from the specified reference", while re-running failed jobs or one job uses it "from the same commit SHA of the first attempt" | Reusing workflow configurations | added (round 1) |
| KS-12 | A private repository's actions and workflows can be shared through its Actions access policy; "GitHub passes a scoped installation token to the runner" **to download them**. That token is not the job's: `GITHUB_TOKEN` is limited to the caller's repository, so sharing lets a workflow *call* resolve but does not let `actions/checkout` read another private repository (inferred from the two documented limits; not tried live) | Sharing actions and workflows from your private repository; Automatic token authentication | corrected (round 2) |
| KS-14 | `cache-mode` (`read`, `write`, `write-only`, `none`) may be set at workflow top level, on a job, and on a job calling a reusable workflow; the caller's value limits what the called workflow may request (asking for more is a validation error). When omitted, trusted triggers get `write`, and `workflow_dispatch` is one of the triggers that "can create or overwrite caches in the default branch's scope". `run-name` may reference the `github` and `inputs` contexts. The dry run proves `cache-mode` on the called workflow and on a calling job; `run-name` and the caller template are first exercised at staging (DC-25) | Dependency caching; Workflow syntax | added (round 2) |
| KS-13 | `python3` exists on the `ubuntu-latest` runner image — **not looked up**: an assumption the first step of the workflow rests on, proven or disproven by the dry run on this ticket's own PR | — | to be proven by the dry run |

## 8. Open points for the owner, and hand-offs

### Owner decisions (flagged; none blocks this ticket)

1. **Progressive acceptance** (§2): this ticket's acceptance covers the
   stages that exist; R-G1's full-letter acceptance re-proves at M4/M5.
2. **Who installs and provisions the app?** The config schema has no
   install field, so a fresh checkout has no `node_modules` and
   `npm run dev` fails at launch. Today the start command must carry
   the install (`npm ci && npm run dev`), and the workflow provides no
   runtime (Node version, browsers) beyond Python 3.12: the command must
   provide its own. With an install inside the command, the 5 s start
   gate proves little. The alternative — install/provision fields in the
   schema — is an M6a change and the owner's call.
3. **Private engine before it goes public — decide before DC-25 is
   scheduled.** With this design (R-G1's "pinned engine checkout"), a
   run in any repository other than the engine's own cannot check out a
   private engine without a token in the installer, which contradicts
   R-H5 (KS-12). So staging needs the engine public first (M8's flip,
   pulled forward). The unverified alternative, if private staging
   matters: load the engine as an action shipped beside the workflow
   (`uses: $/…`) instead of checking it out — a change to G3/G7 and to
   R-G1's wording, to be tried live before it is promised. The
   same-repository dry run is unaffected.
4. **SHA pin vs R-I3** ("the sample workflow's pin references a tag"):
   this ticket pins to a full SHA per R-G2 and R-F2, and GitHub's
   re-run behaviour (KS-11) is a further reason. The parent text needs
   its owner's reconciliation: AC R-I3, and R-G1's ordering (it lists
   the checkouts before the "always-running first step"; this ticket
   implements the artifact first, the only consistent reading). Neither
   parent line is edited here.
5. **The skeleton gates by its file name.** Per scope note 12707 and
   M6a it is a real `design-compare.json`, so once the welcome PR is
   merged the receiver treats the repo as configured (R-H2). J0 step 3
   expects the installer to fill it before merging; one who merges it
   unfilled gets a loud failure comment on every PR until the config
   loads. If a softer start is wanted, the alternative is a
   non-gating name (`design-compare.json.example`) and a rename step in
   J0 — the owner's call; this ticket follows the scope note.

### Hand-offs to sibling tickets (recorded; no reply needed)

- **DC-24 (receiver reads the artifact)** — the record's field table
  (G2). Treat **all artifact content as attacker-controllable**: take
  installation and repository only from the signed webhook and check the
  PR number and head SHA against that repository. R-H7 governs runs
  without an artifact (the list in §2 is not complete): post the failure
  line. A `cancelled` conclusion is silent only when the run's head SHA
  is no longer the PR's head (a timed-out or manually cancelled run is
  also `cancelled`; an old head's re-run can cancel the newer run).
  Whatever the conclusion, post nothing for a run whose head SHA is no
  longer the PR's head: that old re-run completes and must not overwrite
  the newer head's result. The
  caller's `run-name` carries PR number and head SHA. The receiver's
  dispatch carries four inputs while the record echoes five
  (`project_path` defaults), so a comparison matches on the four shared
  keys. The templates live in `app/templates/` and render by replacing
  the two placeholders; recommended install path
  `.github/workflows/design-compare.yml`.
- **DC-13 (app address / measuring)** — the start gate is a time window
  until an address exists; a readiness probe must respect M6a's
  fetch-client ban (raw `socket`, or amend the ban explicitly); today an
  app that dies is noticed only by the two checks (window, end of
  stages); the sample server answers `/alpha` with a redirect to
  `/alpha/`. Measuring joins `run.py` while the app is up: its failure,
  including a child process that exits non-zero, must fail the run;
  earlier `*.measure.json` files must be removed before it measures
  (only the judge's outputs are cleared today); and DC-13 decides
  whether a configured browser without a measurement fails the run.
- **DC-16 / DC-17 (report, `comment.md`, `fidelity.json`, uploads)** —
  upload named files only, written outside `project/`; neither measure
  stops the PR's app (same OS user) from altering them — decide whether
  the verdict needs a separate job or user. Upload steps join after the
  engine step, so "the engine step is last" becomes "run-start
  generators come before it".
- **DC-25 (staging J0)** — needs open point 3 decided first (as built, a
  public engine); first real exercise of: the cross-repository call,
  `job.workflow_repository` resolving to another owner, the engine
  checkout with the installer's token, and a release pin (the dry run's
  `job.workflow_sha` is a merge commit). Also first exercised there:
  the caller template itself, including its `run-name`.
- **DC-22 (engine CI, parity)** — `ci.yml`'s floating `@v7` refs; the
  floating `ubuntu-latest` image; R-I3 vs the SHA pin.
- **DC-26 (semantics verification)** — removed from its list: the
  concurrency assumption of the first draft is gone (job-level
  concurrency is the documented form).

## 9. Design-review round 1 — disposition

| # | Finding | Disposition |
| --- | --- | --- |
| 1 | `toString()` is not an expression function | Applied — `format('{0}', …)` (G10), KS-6 corrected, mutation added |
| 2 | Concurrency placed where the docs do not promise it | Applied — `jobs.compare.concurrency` (G6), assumption withdrawn |
| 3 | Readiness seam vs M6a's fetch-client ban | Recorded — seam text; hand-off to DC-13 |
| 4 | Trust boundary stated one way; no "no secrets" rule | Applied in part — `secrets.` rule (G5); outputs-outside-`project/` recorded as a hand-off to DC-16/17 |
| 5 | Record fields untyped; validation undefined | Applied — field table, validation after writing (G2), mutations |
| 6 | `cancelled` runs and other no-artifact cases | Applied — §2 lists them; hand-off to DC-24 |
| 7 | G11 proved files, not served routes | Applied — served-route test, `index.html` layout, `--bind 127.0.0.1` |
| 8 | Engine interpreter unspecified | Applied — `setup-python` `"3.12"` (G1); `ubuntu-latest` trade-off recorded |
| 9 | Dry run over-claimed | Applied — "same-repository wiring"; DC-25 hand-off |
| 10 | G4 silent on output stream, message shape, stop failure | Applied — temp file, single-line rule, loud stop failure, "not detected until M3" |
| 11 | Skeleton at `CONFIG_FILENAME` gates from the first merge | Recorded — values stated; owner open point 5 |
| 12 | Private-engine staging mis-filed; access policy missing | Applied — KS-12; owner open point 3 |
| 13 | Hermetic dry run blind to platform drift | Applied — pinned digest constant (G10) |
| 14 | Windows orphan on a daemonising command | Recorded — G4 limit |
| 15 | Parent-spec contradictions (R-I3, R-G1 ordering) | Recorded — §2 and owner open point 4 |
| 16 | Small inconsistencies | Recorded — pin-rule scope; DC-24 hand-off; open point 2; `$/` adopted |

## 10. Design-review round 2 — disposition

| # | Finding | Disposition |
| --- | --- | --- |
| B1 | A dispatched run lets PR code write default-branch caches | Applied — `cache-mode: none` on both sides (G5, KS-14; the key verified against GitHub's docs) |
| B2 | G11 treated design-side selectors as app-side | Applied — `regions[].app` only |
| B3 | The sample server redirects mapped routes; busy port undetected on Windows | Applied as wording, a free-port check in the test and a DC-13 hand-off; a custom sample server was not added (no stage depends on the final URL yet) |
| B4 | A private engine cannot be checked out cross-repository | Applied — option removed, KS-12 corrected, open point 3 rewritten |
| B5 | DC-24 hand-off contradicted R-H7 | Applied — hand-off rewritten; `run-name` added (G8); concurrency ordering limit recorded |
| B6 | Run artifacts are untrusted and the design did not say so | Applied — limit rewritten, DC-24 and DC-16/17 hand-offs. **Not** adopted: failing unless `inputs.repository` equals `github.repository` — whoever can dispatch the caller can also upload any artifact from their own repository, so the check would protect nothing; the signed webhook does |
| C1 | The secrets/permissions rules could pass with the protection gone | Applied — G5 |
| C2 | The start gate can report success for a dead app | Applied — second check after the stages (G4) |
| C3 | Stop contract wording; signals; two failures | Applied — wording; signal and one-line limits recorded |
| C4 | The contract did not pin what runs | Applied — G3, G10 mutations; caller install path recommended to DC-24 |
| S1–S3 | Fact-table corrections; three wording conflicts | Applied |

## 11. Scope addition (2026-11-28): the judge stage

Ticket comment 12717 (from DC-14, merged as PR #9 after this document's
review rounds) places three obligations on this workflow: keep a failed
measuring step red; run the judge with explicit `--measure-dir` and
`--out-dir`; treat exit 2 as a broken pipeline. G1, G3, G4 and G10 cover
them as described in §2. The first obligation has no code today (no
measuring step exists). The contract forbids `continue-on-error` on
workflow steps and jobs, which cannot cover a stage inside `run.py`; that
duty is in the DC-13 hand-off (§8). The G3 engine step therefore also passes the two
folders, pinned by the workflow contract.

## 12. Code review: dispositions

*Run command* (three CHANGES REQUESTED points over two rounds, then
APPROVE): tracebacks on undecodable input, kill and stage-order claims
that no test could fail, and folder names starting with `-` — all fixed.
Left as they are: a NUL character in the start command still ends in a
traceback; a POSIX stop failure lacks the "cannot stop the app" prefix;
the app log is not closed if the launch itself raises and is read whole
on a start failure; `run.py` calls the judge's private
`_clear_outputs`.

*Workflow contract suite:* open key sets let `shell`, `defaults`, a job
`if` or `continue-on-error` disarm the rules (now closed sets); rules
without their own mutation; a mapped route with no page still passing;
`check_correlation_record` missing; the secret rule case-sensitive; a
hardcoded caller pin and a second heredoc undetected; the hermetic dry
run building its own command — all fixed. The real dry run is only
provable on the pull request and gates the merge.

## 13. Design-review round 3 and the first CI run (2026-11-28)

| Finding | Disposition |
| --- | --- |
| Design doc placed the judge while the app is up | Applied — data flow corrected |
| A green run did not say nothing was measured | Applied — notice line (G4) |
| Measuring hand-off incomplete | Applied — DC-13 bullet, §11 sentence |
| Dry run claimed to prove `run-name` and the caller | Applied — the dry-run job sets `cache-mode: none` (checked); `run-name` and the template are staging's (DC-25) |
| Design doc lacked storage-state order and the concurrency limit | Applied — M6b section |
| An old head's completed run could overwrite the newer result | Applied — DC-24 hand-off |
| CI: sample app's port still taken after the stop | Fixed with a reproducing test — the stop waits for the process group (G4) |
| Round 4: stop wait could fail a good run on macOS; KS-14; acceptance text behind; wait's limit too narrow | Applied — refusals handled and tested with stand-ins; documents updated |
