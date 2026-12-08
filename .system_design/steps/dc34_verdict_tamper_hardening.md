---
id: dc34_verdict_tamper_hardening
depends_on:
  - dc30_map_contract_at_run_time
---

# DC-34 — verdict tamper hardening

The pull request's app could rewrite everything the verdict is built
from: it runs on the same runner user as the engine (the runner holds
passwordless sudo, so effectively root) and the judge re-reads the map,
the lists, the bundles and the refresh manifests after the app has run.
Two walls close this, in one PR:

1. **Snapshot.** The engine copies the verdict inputs — config, map,
   route manifest, persona list, design export, refresh manifests, and
   the measurement inputs the judge's config load validates (fonts,
   login states) — into a `0700` temp folder laid out like the project,
   before the app starts. The design digests and the judge read only the
   copy; a second `config.load_config` from the snapshot drives both.
   Green outputs stay byte-identical (fidelity records keep
   project-relative paths); failure lines quote the copy's temp paths
   (accepted, recorded).
2. **User separation.** The reusable workflow creates `dcapp`
   (`useradd -m`, no sudo), hands it the project checkout, and passes
   `DC_APP_USER`; the engine starts the app as
   `sudo -n -u dcapp -H -- env PATH=… sh -c <command>` (argv list, no
   engine-side shell), stops it with `sudo kill` on its group and proves
   the group empty with `sudo pgrep -g` inside the 5 s budget — a
   surviving process fails the run (recorded deviation from the same-uid
   stop's tolerant wait). `DC_APP_USER` is refused where the wall would
   be theater: off POSIX, on a root engine, or naming the engine's own
   user. The engine makes its measure/report/snapshot folders `0700`
   and `measure.prepare` stages copies of the login states and fonts.
3. **Proven on every PR.** The dry-run-check job gets the same wiring,
   so the hardened path runs on every pull request; POSIX-gated unit
   tests exercise the real sudo path with `nobody`.

Why user separation rather than file permissions: same-uid tricks are
advisory against code that can run the engine's own interpreter, and the
runner user is one `sudo` from root. Why not a config field for
`DC_APP_USER`: the customer must not choose its own guard's strength.

Requirements: `.requirements/20261208T142900Z_dc34_verdict_tamper_hardening/REQUIREMENTS.md`

## Implementation notes

2026-12-08 (bob worktree): implemented in one PR. Engine:
`snapshot_verdict_inputs` + `run()` wiring (snapshot → second config
load → digests pre-app + `run_judge`'s config; snapshot removed on every
path), `app_user_command` + `_app_user` refusals + sudo spawn +
escalated stop (`_app_group_members`, `_await_group_exit_escalated`,
`_stop_app_escalated`; `App.app_user`), 0700 run dirs,
`measure.prepare` staging. Workflow: `Prepare the app's user` step +
`DC_APP_USER` in both the reusable workflow and the dry-run-check job;
contract suite grew to thirteen workflow steps / twelve check-job steps
with mutations for the new step, its command, and `DC_APP_USER` in both
env mappings. design review: three passes; the third folded the M6b
stop-bullet rewrite into R8 (doc⇄code sync) and the zombie/reap-lag
note into R1. Code review: APPROVED pass 1; folded the R1 seam
(`main` reads `DC_APP_USER`, `run`/`spawn_app` take `app_user`),
stop-failure-branch tests, the test-side sudo emptiness confirmation
with a backgrounded child, the unknown-user exit path, the
host-naming refusal message, chmod-only-when-created, and the
tool-user-journeys start-command line; the storage-state/font tamper
variant was deliberately not added (the judge never reads those
files; the measuring child's staged copies are proven at the unit
layer). A latent inconsistency surfaced by the suite runs: the
engine's pre-created measure dir flipped the judge's
`measure_dir_found`; the flag now answers "measurement files found"
(doc-synced). A hostile-app end-to-end test (app as `nobody` rewriting
the project mid-run, verdict still green) runs only on POSIX CI —
not runnable on the Windows dev box, as are the three real-sudo tests and
the POSIX mode tests; the toolchain-gated parity tests (pinned sample
output, byte-parity) also prove on CI only. Local lesson: pytest
sessions must not run in parallel on this box — concurrent suites
manufacture failures in hypothesis property tests and the real-child
tests (contamination, not bugs).
