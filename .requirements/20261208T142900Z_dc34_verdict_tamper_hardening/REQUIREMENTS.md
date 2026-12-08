# DC-34 — Stop a pull request's own code from altering the verdict before it is uploaded

Jira: DC-34 (Medium, parent epic DC-5 / M6).
Related: DC-32 (the hand-over), DC-30 (comment 12891 routed the map-honesty medium here),
DC-21 hand-off (comment 12723), DC-17 hand-off (comment 12724), dev test case 3.13 (DC-33).
Owner decision recorded in the ticket (2026-12-03, taken during DC-32): accept the risk for
now, harden it in this ticket.

## As Is

The reusable workflow runs the engine and the pull request's app on one machine, as one
user. On a GitHub-hosted Ubuntu runner that user (`runner`) has passwordless `sudo`, so the
pull request's own code — the app the engine starts — can effectively become root. What it
can reach today, and therefore what a malicious pull request with push access could alter:

1. **The three uploaded files** (`design-report.html`, `comment.md`, `fidelity.json` under
   `$RUNNER_TEMP/design-compare/report`): rewritten between their creation and the upload
   steps — including by a background process that outlives `stop_app` (a recorded M6b
   limit: a command that backgrounds its server escapes the process-tree stop).
2. **The verdict inputs the judge reads after the app ran** (`run_judge` runs in-process
   after `stop_app`): the config, map, route manifest, persona list, design bundles and
   `refresh-manifests/`. DC-30's second contract check re-reads these same files — it
   proves the map the judge reads is *valid*, not *honest*: a pull request that rewrites a
   valid map mid-run (e.g. `marked: false` on every screen) changes the verdict and the run
   stays green (the medium DC-30 routed here, comment 12891).
3. **The files the measuring child reads while the app is up**: the login storage states
   and the font source folder are passed as project-rooted paths in the plan
   (`engine/measure.py`, `prepare`), so the pull request can swap the login state (wrong
   page measured) or the fonts (rendering shifted to mask differences).
4. **The measurement files** in the measure dir, written while the app is up.
5. **The engine's own code and toolchain**: the engine checkout (`design-compare-engine/`)
   with its `node_modules` and Playwright browsers is writable by the app's user; the judge
   loads sibling modules by path at judge time, and the measuring child executes the
   checkout's Node packages, so replaced files execute as the engine's user.
6. **The machine**: via the runner user's passwordless `sudo`, root itself.

Today nothing separates these: every dir the engine uses is created by the same uid the
app runs as.

Design record: `docs/SYSTEM_DESIGN-design-compare.md`, M6b "The tamper limit" (owner,
2026-12-03: accepted for now, DC-34 hardens it) and M3d "One function, two callers"
(the second contract check's honest-read gap).

## To Be

A wall between the pull request's code and everything the verdict depends on, built from
two mechanisms the ticket's "direction to examine" names:

1. **The app runs as a separate, low-privilege user** (POSIX, caller-set). The engine
   spawns the start command under a user the caller names, with no `sudo` rights and a
   minimal environment. Everything the engine owns — the engine checkout, its Node
   toolchain, the measure dir, the report dir, the snapshot dir — stays writable only by
   the runner user, so the app (and any background process it leaves behind, which stays
   the app's user) can touch none of it. A separate job alone would not do: measuring
   happens beside the running app, so separation must be at the user boundary on the same
   machine.
2. **The judge reads a copy taken before the app starts.** The engine snapshots the
   verdict inputs (config, map, route manifest, persona list, design export folder,
   `refresh-manifests/`) into a private temp folder before the app starts, mirroring the
   project's relative layout, and points the judge at the copy. DC-30's second contract
   check therefore becomes a check of the copy (the shape comment 12891 suggested). The
   measuring stage likewise stages copies of the login storage states and the font source
   before the app starts, so the measuring child reads nothing from the project folder
   while the app is up.

The workflow creates the app user, hands the app's user the project folder (its own code,
free to modify), and makes `$RUNNER_TEMP/design-compare` private to the runner user.

On an untampered run every output stays byte-identical to today's (the fidelity records
store project-relative paths, so a snapshot-rooted judge produces the same bytes); the
pinned-output suite proves it locally, the dry-run compare proves it in CI, and both the
dry run and the plain run exercise the hardened path on every pull request of this
repository.

Recorded limits (stated, not hidden):

- **Local runs without a caller-set user keep today's behaviour** — same-uid, including
  the runner user's `sudo` reach. The protection is the caller's choice; the reusable
  workflow makes it on every real run. A same-uid local run stays a development
  convenience, not a hardened pipeline.
- **The engine's user-name refusals (`root`, its own name) are a tripwire, not
  enforcement**: the engine cannot portably verify that a third name carries no sudo
  rights. The enforcement point is the workflow's `useradd` (no sudo group, no sudoers
  entry); beyond the two refused names the engine trusts its caller.
- **What a customer's start command may do under the app user** (the ticket's "check what
  this does"): it runs as an ordinary user with its own `HOME` and the runner
  environment's `PATH` (so tools the workflow installs — Python, Node — resolve); the
  project folder is writable by the app user (builds and caches work); it cannot use
  `sudo`, bind ports below 1024, install system packages, or touch anything outside the
  project folder, its `HOME`, and world-writable places. Start commands needing root
  cannot run; the sample's `python -m http.server` start command runs unchanged and both
  CI runs prove it.
- **The app can still rewrite its own project folder** — by design, we hand it its own
  code. That is harmless once every verdict input is a pre-start copy.
- **The receiver's guards stay** (oversize fallback, forged-marker checks, dispatch-origin
  gate): defense in depth, unchanged. After this ticket the workflow no longer documents
  the uploads as app-forgeable; dev test case 3.13's expected observation changes
  accordingly (DC-33's campaign records it).

## Requirements

1. **R1 — App user invocation (engine).** The run command accepts an `app_user` setting
   from its caller (CLI: `main` reads `DC_APP_USER`; `run` takes it as an injectable
   argument, default `None` — env is read only in `main`, so tests stay clock/env-free).
   When set on POSIX, `spawn_app` launches the start command as
   `sudo -u <user> -H -- env PATH=<engine's PATH> sh -c <start command>` (argv list, no
   shell of our own; `-H` gives the app its own `HOME`; the runner's `PATH` is handed over
   because start commands invoke the workflow-installed toolchains). Session, stdin and
   output-file semantics are unchanged. **Stopping escalates, in the same signal and
   budget:** the runner's uid cannot signal another user's processes, so when `app_user` is
   set `stop_app` delivers the same SIGKILL to the same process group through
   `sudo kill -s KILL -- -<pgid>` (root can signal the whole group, the `sudo` monitor
   included; a "no such process" answer means the group was already gone), and the
   group-emptiness wait polls `sudo pgrep -g <pgid>` instead of `os.killpg(group, 0)` —
   found keeps polling within ``_STOP_SECONDS``, none ends the wait, a broken query raises
   naming `sudo pgrep`. **Deviation from today's stop, recorded:** when the budget runs out
   with the group still alive, the escalated stop fails the run loudly naming the surviving
   processes — today's tolerant "cannot tell dead from exiting" leniency exists because the
   signal-0 query has no ground truth; the escalated query does, and a surviving app
   process is exactly what this ticket must refuse to report success on. `pgrep` counts
   unreaped zombies as found; the seconds of init's reap lag between the SIGKILL and the
   empty answer are what the stop budget absorbs, so a match that outlasts it is a
   genuinely live process. Windows paths
   (no `app_user`), log closing, and the failure-on-refusal rule are unchanged. When a
   `sudo` invocation itself fails (for example `kill` denied in sudoers on a hardened
   image), the run fails naming `sudo kill` or `sudo pgrep`. An escaped background process
   — never in the group — stays the app's user and now cannot write anything the verdict
   depends on. When `sudo` itself cannot be started, the failure names it. **Child
   environment contract:** the app gets sudo's default (reset) environment plus `PATH`
   (handed over) and `HOME` (its own, via `-H`); everything else — `GITHUB_*`,
   `RUNNER_TEMP`, `DC_*` — is stripped; a start command needing other variables must set
   them in its own command string.
2. **R2 — Refusal where it cannot work.** When `app_user` is set on a non-POSIX platform,
   the run fails before anything starts, naming `DC_APP_USER` and the platform. The same
   early check refuses `root` and the engine's own user name — an app user equal to a
   privileged or the engine's own user would silently remove the wall. A user that does
   not exist is *not* pre-checked: sudo fails, the app exits, and the existing
   "app that exited instead of answering" failure quotes sudo's stderr naming the unknown
   user. Unset, no behaviour changes anywhere.
3. **R3 — Verdict-input snapshot (engine).** After the pre-start contract check
   (DC-30 call 1) and before `measure.prepare`, the engine copies into one temp folder
   (created `0700`): the config file, the map, the route manifest, the persona list, the
   design export folder, and `refresh-manifests/` when present — preserving each file's
   project-relative path. The font source folder and the login storage states come along
   too: `config.load_config` (and so the judge's own load from the snapshot) validates
   their existence under the config's root, so a snapshot without them cannot be judged
   at all — the copies are read-only against the app either way (the app-user cannot
   write the snapshot, R3's mode `0700` + R6's user separation). The engine loads a
   second config from the snapshot and uses it
   for `run_judge` (so the judge and its own contract check, DC-30 call 2, read only the
   copy) and for `design_digests` (moved before the app starts: it reads the snapshot,
   so the printed digest describes the pre-start bundle by construction); `measure.prepare`
   keeps the project config. The snapshot is removed when the run ends. **Accepted cost,
   recorded:** judge/config *failure* messages quote the copy's paths (the snapshot temp
   folder), not the project's — green outputs are unaffected (the fidelity records keep
   project-relative paths); the failure lines remain legible because the message names the
   file's role and the snapshot folder's name says `verdict-inputs`.
4. **R4 — Measuring inputs staged (engine).** `measure.prepare` copies each login storage
   state file and the whole font source folder into its own pre-start temp plan folder and
   the plan points at the copies; the measuring child reads no project file while the app
   is up.
5. **R5 — Private run folders (engine).** The engine creates the measure dir, the out dir
   and the snapshot dir with mode `0700` when absent.
6. **R6 — Workflow wiring (reusable workflow).** A step before the engine step: create a
   dedicated user (`useradd -m`, no sudo rights), `chown -R` the project checkout to it,
   and `chmod 700` `$RUNNER_TEMP/design-compare` (that folder also holds the correlation
   record; the engine makes its own measure/report/snapshot dirs `0700` per R5); pass
   `DC_APP_USER` to the engine step. The upload steps are unchanged.
7. **R7 — Dry-run parity job (ci.yml).** The `design-compare-dry-run-check` job's plain
   engine run gets the same wiring (user, chown, `DC_APP_USER` — its run dirs live under
   `$RUNNER_TEMP/plain` and are engine-made `0700` per R5, so no chmod is needed there),
   so the hardened path is exercised on every pull request and the compare still proves
   the workflow's uploads equal a plain run's outputs.
8. **R8 — Documentation.** `docs/SYSTEM_DESIGN-design-compare.md`: M6b's "The tamper
   limit" becomes the hardening record (mechanisms, why user separation is the only real
   boundary, the start-command contract, the limits); M6b's app-stop bullets are updated
   to scope the old tolerance ("a group that stays is not an error", the macOS
   PermissionError wait-out) to the same-uid path and to record the escalated stop's loud
   budget-out as the deviation (doc⇄code sync); M3d's "One function, two callers" notes
   the second call now checks the snapshot copy. The workflow file's own comment about
   forgeable uploads is updated. The start-command contract is written where a customer
   reads it (the engine's README or the design doc section it links).

## Acceptance Criteria

- **AC-R1.1** A POSIX test (skipped when `sudo` or a second user is unavailable, hard
  required in CI like the toolchain) starts a real run whose start command prints its uid
  and backgrounds a child; the captured app output shows the app user, not the engine's
  user, and after the run's stop the engine's own emptiness check finds no process of the
  group (the escalated stop really ends the tree, the `sudo` monitor included) — the test
  additionally confirms it from outside the engine.
- **AC-R1.2** The spawn argv is a list (no shell of ours); the existing spawn/stop tests
  pass unchanged with `app_user=None`; a `sudo`-missing `FileNotFoundError` surfaces as a
  one-line run failure naming `sudo`; the escalated stop sends the same SIGKILL to the
  same group, polls with `sudo pgrep -g`, fails the run naming `sudo pgrep` when the query
  breaks or the group survives the budget, and names `sudo kill` when the kill itself is
  refused.
- **AC-R1.3** `DC_APP_USER=root` or the engine's own user name fails the run before the
  app starts, naming the refused user; a nonexistent user surfaces through the existing
  app-exited failure, whose quoted output names the unknown user.
- **AC-R2.1** `DC_APP_USER` set on Windows: the run fails before config validation touches
  the app, with `DC_APP_USER` and the platform named.
- **AC-R3.1** Snapshot contents: exactly the config file, the three lists, the design
  export folder and `refresh-manifests/` (when present), at their project-relative paths;
  nothing else is copied; the folder and its contents are `0700`/private.
- **AC-R3.2** Judge reads the copy: a project whose start command rewrites the map (e.g.
  sets `marked: false` on a screen) while it runs produces the same verdict, fidelity
  records and digest lines as a run of the untouched project.
- **AC-R3.3** The second contract check checks the copy: a project whose start command
  breaks the map's contract mid-run fails with the contract message naming the map (the
  judge still refuses to judge a broken map), while a project that breaks it only in the
  project folder *after* the snapshot keeps the snapshot's verdicts — i.e. a rewritten-
  after-start *valid* map is judged as valid (the honesty fix), a rewritten invalid map
  fails the run on the copy's content, not the rewritten content.
- **AC-R3.4** A failed run leaves no snapshot folder behind (cleanup on every path).
- **AC-R4.1** After `prepare`, the plan's `storage_state` and `font_source` point inside
  the plan's temp folder; rewriting the project's originals mid-run does not change what
  the measuring child reads (covered by the AC-R3.2 hostile run when the start command
  also rewrites a storage state and a font file).
- **AC-R5.1** When the measure dir / out dir do not exist, the engine creates them `0700`
  (POSIX mode test; on Windows the mode is not asserted).
- **AC-R6.1** The workflow contract test pins the new step's script (useradd, chown,
  chmod), the engine step's `DC_APP_USER` env, and that the uploads are untouched.
- **AC-R7.1** The CI contract test pins the dry-run-check job's added wiring.
- **AC-R7.2** The dry-run compare job stays green in CI (uploads vs plain run, byte
  parity modulo `as_of`).
- **AC-R8.1** The design doc records each decision and its why (including *not chosen*:
  a separate upload job alone; file-permission tricks without user separation; making
  `app_user` a project config field — the customer must not choose its own guard's
  strength), and its M6b stop bullets match the shipped code: the old tolerance scoped to
  the same-uid path, the escalated stop's loud budget-out recorded as the deviation.
- **AC-R9.1** (parity, R7's local proof) The pinned fidelity-output suite passes
  byte-unchanged; the sample's digest lines are unchanged.

## Testing Plan

Layers per the test-development standard; every new test watched failing first, for the
right reason, with a readable message.

- **L1 unit** (`tests/unit/test_engine_run.py`, `test_engine_measure.py`): snapshot
  builder — contents, layout, privacy, cleanup; spawn argv composition (pure, injected
  user); non-POSIX refusal (inject the platform marker, no real OS branch); `prepare`
  staging (plan points at temp copies); dir modes.
- **L2 contract** (`tests/integration/`): workflow contract test — new step + env pinned
  literally (the file's existing style); ci contract test — dry-run-check wiring;
  fidelity pinned-output contract — byte parity proves R3/R4 changed nothing observable;
  judge contract suite — unchanged judge, still green.
- **L3 subsystem** (`tests/unit/test_engine_run.py` or a new integration suite): the
  hostile-app run — a real end-to-end run on a synthetic project whose start command
  rewrites map, storage state and fonts mid-run; assert verdict parity with a clean run
  (AC-R3.2/AC-R3.3/AC-R4.1 in one proof, at the layer that can prove it — real processes,
  real files, no mocks). POSIX-only `sudo` user-separation proof (AC-R1.1), skip-gated
  outside CI.
- **L4 acceptance**: the existing dry-run workflow job and its compare job — with R6/R7
  they run the hardened path live on every PR of this repository (dev test case 3.13's
  successor observation is DC-33's to record).
- Mutation spot-checks on the snapshot builder and argv builder: flip a copied-set member
  / a sudo flag and watch the suite catch it.

## Implementation Plan

Smallest sequential changes; each step lands with its tests green (watched failing
first) and a `code-reviewer` pass.

1. **Snapshot (R3, AC-R3.x):** snapshot builder in `engine/run.py` (+ its helper file set
   derived from the loaded config), `run()` wiring (snapshot → second
   `config.load_config` → `run_judge`'s config arg + `design_digests` source + cleanup in
   the existing `finally` paths). Tests: contents, layout, judge-uses-copy, cleanup,
   digest parity.
2. **Measuring staging (R4, AC-R4.1):** `measure.prepare` copies storage states and the
   font folder into the plan temp. Tests: plan paths live in the temp folder; hostile-run
   parity extends here (or lands as one L3 test after step 3).
3. **App user (R1, R2, AC-R1.x, AC-R2.1):** `main` reads `DC_APP_USER`; `run` takes the
   injectable argument; `spawn_app` builds the argv; the escalated `sudo kill` stop path;
   non-POSIX / `root` / own-user refusals; sudo-missing message. Tests: argv unit,
   refusals, POSIX `sudo` proof including the stop-the-tree assertion (skip-gated),
   hostile L3 run extended with the app user where `sudo` is available.
4. **Private dirs (R5, AC-R5.1):** engine creates measure/out/snapshot dirs `0700`.
   Tests: mode assertions (POSIX).
5. **Workflow (R6, R7, AC-R6.1, AC-R7.1):** new step + env in
   `.github/workflows/design-compare.yml`; same wiring in ci.yml's dry-run-check job;
   update both contract tests; update the workflow file's forgeability comment.
6. **Docs (R8, AC-R8.1):** design doc M6b tamper-limit rewrite + M3d note; README
   start-command contract; `.system_design/steps/dc34_verdict_tamper_hardening.md`;
   `python scripts/regenerate_step_index.py`.
7. **Full suite + parity:** local suite compared against the known Windows baseline
   failing *set* (56 failed + 10 env errors on main, per the recorded baseline — sets,
   not counts); CI as the authority for the Windows-local known failures.

Decisions flagged for the owner in the PR description: the `dcapp` username and the
`DC_APP_USER` channel; PATH (and only PATH) handed to the app; the refusal (not silent
skip) on Windows and for `root`/own-user values; the sample start command as the
compatibility proof; local unhardened runs staying a recorded limit. **One PR, not two:**
the reviewer noted R3/R4 (snapshot) and R1/R2/R6/R7 (user wall) could ship separately;
the tasking for DC-34 is one PR, and the hostile L3 run proves the two walls together —
splitting would leave whichever half ships second unproven against a moving main.

## Review outcome (2026-12-08)

Code review pass 1: APPROVED, no blockers; four concerns and four nits. Folded:
the R1 seam (`main` resolves `_app_user()`; `run`/`spawn_app` take `app_user` as a
plain argument, so no caller inherits ambient env); direct tests for the escalated
stop's failure branches (refused kill naming the tool with the argv pinned,
refused kill over an empty group tolerated, broken `sudo pgrep` query raising);
the outside-the-engine emptiness confirmation (the uid test's app backgrounds a
child, the test asks `sudo pgrep -g` itself after the stop); the unknown-user
launch failing through the app's exit path quoting sudo's stderr; the non-POSIX
refusal naming the actual host (`this host is nt`); R5's chmod applied only when
the engine creates the folder (the workflow's hand-over folder arrives 0700);
the start-command contract added to `docs/tool-user-journeys.md` J0 step 3.
Not folded, with the reason: extending the tampering app to rewrite a storage
state or font file mid-run — the judge never reads those files, so such a tamper
cannot move the verdict by construction; their consumer is the measuring child,
whose staged-copy reading is proven by the `measure.prepare` unit test. The
measure_dir_found semantic fix surfaced during the suite runs is recorded in
R3's snapshot section context (the engine pre-creates the measure dir, so the
judge's flag now answers "measurement files found", doc-synced in
`docs/fidelity-schema.md`).
