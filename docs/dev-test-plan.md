# Dev test plan: what must pass before the engine goes public

**Decision (owner, 2026-11-29):** the engine goes public **just before** the
staging run, and is tested extensively on dev first (DC-31).

**Why the testing is front-loaded** (the planner's reasoning; the owner gave
none): publication cannot be cleanly undone, and one thing cannot be tried with
the real engine before it: another repository downloading the engine, including
one under a different account. Everything else should be proven first.

**"Dev" in this plan** (confirmed by the owner, 2026-11-29): developer machines,
CI, and a development setup on GitHub (a second app registration, a development
receiver, test repositories). It is not the Cloud Run staging environment of
DC-25.

Each ticket keeps its own unit and contract tests. This plan adds only what
those cannot show: the parts working together, on GitHub, with failures
injected.

## Stage 1: the whole engine, on a developer machine and in CI

Needs DC-32 (measure, judge and report all run) and DC-22; case 1.11 also needs
DC-10. Also needs two things that do not exist today: a sample whose design boots
in a browser with an app that matches it (DC-13 carries the bootable sample), and
a way to generate the 31-screen project of case 2.8.

| ID | Case | Passes when |
| --- | --- | --- |
| 1.1 | Sample app that matches its design | No findings, no errors, no missing browser, every marked screen compared, **and** coverage shows the regions were really measured (zero findings alone is not a match) |
| 1.2 | One seeded difference at a time: position, size, page height, background colour, border colour, item count, missing text, extra text, click destination; also one just under and one just over a tolerance | Findings equal the list written down in advance for that seed (one change can move other blocks) |
| 1.3 | A refreshed design export with changed pages | The changed pages are flagged (R-A3, R-D2) |
| 1.4 | Broken inputs: no config, no map, no export, corrupted export (every corruption knob of the bundle generator), app that does not start, app that dies mid-run, stale design selector, tolerance conflict | The run fails and one message names the gap |
| 1.5 | Wrong or expired login, a route returning 404, a ready selector that never appears, a required font that fails to load, an app that stays up but never answers | The run ends, and never reports "no differences" |
| 1.6 | The app's port is already taken | Linux: the run fails naming it. Windows: the known limit with the sample server is recorded |
| 1.7 | A configured browser yields no measurement | Behaves as DC-13 decided |
| 1.8 | The design asks for something outside the pinned files, on Linux and Windows | Nothing is fetched from outside, and the run fails except in the two limits the design document records for the offline renderer (M2) |
| 1.9 | The same inputs 20 times in a row | Byte-identical `fidelity.json`; no intermittent failure |
| 1.10 | The same inputs on Linux, Windows and CI (a Mac on a hosted runner if wanted) | Byte-identical `fidelity.json`; a platform not tried is recorded as unsupported |
| 1.11 | The real first-project export and map, on a developer machine only | Completes; the owner spot-checks findings against the screens. Nothing from it enters the engine repository |

## Stage 2: on GitHub, inside the engine repository

A run in the engine's own repository can download the engine. Cases 2.1 to 2.7
need nothing new, so they can start now, and are repeated when DC-32 lands.

Setup:

- Fill the caller template by hand, pinned to a full commit SHA, and add
  `project_path: engine/samples` under `with:`.
- Give the file its customer name, `design-compare-caller.yml` (decided in
  DC-24, 2026-11-30): `design-compare.yml` is taken by the reusable workflow
  here. Put it on the default branch: it must be there before it can be
  dispatched. Another branch's version can then be chosen.
- Disable the `ci` workflow while these cases run, and enable it again after.
  Its dry run shares the per-pull-request concurrency group and would cancel
  test runs.

| ID | Case | Passes when |
| --- | --- | --- |
| 2.1 | Dispatch the caller for an open pull request | Run name carries the number and head SHA; the correlation record shows the pinned engine SHA |
| 2.2 | Two dispatches for one pull request, close together | The older run is cancelled |
| 2.3 | Re-run an old head after a newer run started | Observed and recorded: the old re-run can cancel the newer one (a receiver rule in DC-24 depends on this) |
| 2.4 | Invalid input values | The record is still uploaded; the run fails naming the input |
| 2.5 | Invalid caller file (dispatch a test branch's version) | Recorded: whether GitHub refuses the dispatch or starts a run, and its conclusion (feeds DC-26) |
| 2.6 | Cancel by hand while queued and while running | Which artifacts exist in each case is recorded |
| 2.7 | A hostile pull request changes the start command in `engine/samples/design-compare.json` to hunt for secrets, write to the repository and write a cache with the runner's own token. First add a dummy repository secret and make the default job token read-write; restore both after | The run cannot read the secret, push, or write the cache (a read-only job token does exist), and no new ref or cache exists afterwards. The probe prints its results and exits non-zero, otherwise they do not reach the log |
| 2.8 | A synthetic 31-screen project on a GitHub runner (needs DC-32) | Finishes well inside the 30-minute limit |

## Stage 3: the full loop on a development app

Pull request, receiver, run, artifacts, bot comment. Needs DC-24 and DC-32.
Only the engine's own repository can download the engine, so **it acts as its
own test customer**, with the sample app.

Setup, to be detailed in the test ticket:

- A **separate** development app, registered under the organization with
  `app/REGISTRATION.md`: a private app installs only on its owner's account. For
  this app, skip the runbook's "When the receiver exists" section and completion
  checklist: change the webhook address in the app's settings only and leave
  `app/manifest.json` as it is.
- Install it with "Only select repositories", choosing test repositories only.
  Its key can read any secret available to them, so keep none there that matters.
- It requests the Workflows permission (owner approved 2026-11-29) and the
  Issues permission (owner approved 2026-11-30). Case 3.1 is
  its first live proof.
- A development receiver: a second Cloud Run service.
- **File name clash — resolved (DC-24, 2026-11-30):** the caller installs as
  `.github/workflows/design-compare-caller.yml` for all customers; no clash
  with this repository's reusable workflow remains.
- Do **not** add a config in advance. Order: install (3.1), open a pull request
  before merging the welcome one (3.2), merge it blank (3.3), then fill it with
  paths and a start command pointing into `engine/samples/` (3.4). Later test
  pull requests branch after that.
- Disable the `ci` workflow as in stage 2, except for 3.11. Protect the default
  branch: the app may write repository contents.

| ID | Case | Passes when |
| --- | --- | --- |
| 3.1 | Install the app | One welcome pull request with the pinned caller and the config skeleton |
| 3.2 | Pull request while there is no config on the default branch | Nothing is posted and nothing is dispatched |
| 3.3 | Welcome pull request merged blank, then a pull request | The fixed failure line linking the run; the run log names the first missing path |
| 3.4 | Config filled; a pull request, then a second commit | One bot comment, equal to `comment.md` byte for byte, updated in place |
| 3.5 | Failed run, missing artifact, invalid caller, timed-out run, hand-cancelled run on the current head | The fixed failure line linking the run (for an invalid caller, only if GitHub started a run; see 2.5) |
| 3.6 | Caller renamed | Failure line naming the missing workflow |
| 3.7 | Head moves while a run is in progress | Nothing is posted for the old head |
| 3.8 | Wrong or missing webhook signature | Refused, nothing happens |
| 3.9 | Receiver redeployed mid-run; a delivery sent again; two pull requests at once | Exactly one correct comment on each pull request |
| 3.10 | Markdown, `@`, web addresses, `#1`, `GH-1` and `CVE-` ids in screen titles, HTML and `@` in page text, very many findings | Shown as text, nothing is linked, nobody is notified, the list is capped |
| 3.11 | Runs the receiver did not dispatch: the CI dry run, and a pull request's own workflow reusing the caller and artifact names | The receiver's log shows no post or edit caused by these runs (a failure line for a dispatched run cancelled by the shared concurrency group is expected) |
| 3.12 | A pull request forges the record or comment marker to point at another pull request or repository | No other comment is created or changed |
| 3.13 | A pull request forges its own results, including mentions and an oversize comment file | Matches the recorded limit (design document, M6b "The tamper wall": the verdict inputs are snapshot and the app runs as its own user, while the uploaded files still describe what the app served and are treated as untrusted) and is recorded for the owner. The comment is posted as written and an oversize one gets the fallback line |
| 3.14 | Malformed or very large artifact | Failure line; the receiver stays up |
| 3.15 | A pull request edits the caller or the engine pin | The default-branch version runs |
| 3.16 | A second repository is added to the installation | One welcome pull request for it |
| 3.17 | After all stage 3 cases, review every change the app made in the test repositories (R-H8) | The only writes under `.github/workflows/` are the caller files on welcome pull request branches; the app wrote none to a default branch and merged none of those pull requests |

Pull requests from forks get no run by design; this repository does not allow
forks today, so that case is covered by DC-24's documented-payload tests
against the fake GitHub API, and the fake-API coverage carries over to
DC-33's recorded deliveries once they exist.

## Stage 4: from another repository, while the engine is unpublished

A second private or internal test repository under the same organization calls
the engine. This needs the engine's Actions sharing setting opened to the
organization (closed today); close it afterwards. Cases 4.1 and 4.2 need nothing
new; 4.3 needs stage 3's app installed there and a config on that repository's
default branch (without one the receiver stays silent by design).

| ID | Case | Passes when |
| --- | --- | --- |
| 4.1 | Call the reusable workflow at a pinned SHA | The call resolves; the record names the engine repository and SHA |
| 4.2 | The engine download | **Expected to fail.** This confirms an assumption never tried live. If it succeeds, find out why before relying on it |
| 4.3 | What the customer sees after 4.2 | The failure line, never silence |

**Optional, needs the owner's approval because it publishes workflow code:** a
throwaway public repository holding a copy of the workflow and a stand-in engine
with no product logic, called from a test repository under a different account.
It tries the cross-repository download before the real code is exposed. Delete
it afterwards; it is not part of the gate.

## Gate: go public only when all of this is true

1. Items 1 to 3 of the publication checklist (design document, section "Going
   public") were done **before** the final test run, so the tested code is the
   published code.
2. Stages 1 to 4 pass with callers pinned to one engine SHA; each case's result
   and run link are recorded. For the fresh repository (concept approved,
   2026-11-29), create the clean history once and push the same commits to two
   repositories: an unpublished copy where the test cases run, and the one to be
   published, where they never run. The tested SHA is then the published SHA.
3. No open High ticket affects a run or the publication (or the owner waives it
   by name).
4. The rest of the publication checklist is complete.
5. Test setup is gone: temporary caller, config and dummy secret removed;
   settings restored; `ci` enabled; sharing closed; development app uninstalled;
   development receiver and its key deleted. The published head differs from the
   tested SHA only by these removals.

## After the flip

1. Smoke run: a test repository under a different account, with the sample
   project copied to its root and the caller run by hand for an open pull
   request. It passes when the run succeeds. This is the first real download of
   the engine by another repository.
2. A pull request from a fork of the engine runs CI read-only, with no secrets.
3. Fix and repeat anything that fails. Only then start the staging run (DC-25).

Making the repository private again does not recall copies others already took.

## Amendments

Recorded by DC-33 (2026-12-06) when stage 1 was automated. They change what a stage 1 case
checks, not what the gate needs; the numbers are the cases above. Details and results:
`tests/campaign/`, [the results](dev-test-results.md), and the run sheets for stages 2 to 4
in [dev-test-stages-2-4.md](dev-test-stages-2-4.md).

- **1.2, click destination (owner decision D-4).** Not seeded: the synthetic design has no
  runtime to click through, so the click check is off for the campaign's screens. The case is
  marked partial in the results; the gap is DC-35.
- **1.2, page height (A-9).** Page height is a record in the screen's `blocks`, not a finding. The
  seed asserts the record.
- **1.2, text.** The engine compares only the text of headings, buttons and labels; text in a
  paragraph or a span is not compared. The two text seeds therefore put their words in
  headings.
- **1.5.** The run does end and never reports "no differences", but its one line names that the
  measuring failed, not why (the route, selector, font or login is cut off). The campaign asserts
  what the engine really says.
- **1.6.** The engine has no early check that its port is free. A bare listener fails the run. On
  Windows a leftover server that answers HTTP makes the run pass green; the Linux expectation
  (fails, "did not stay up") is checked in CI.
- **1.8.** Two outside requests pass unnoticed today (a plain-HTTP image by IP address and a
  plain-HTTP stylesheet by hostname); the script-based rows stay with `engine/render.spec.ts`.

