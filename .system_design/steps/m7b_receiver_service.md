---
id: m7b_receiver_service
depends_on:
  - m6b_reusable_workflow
  - m7a_app_registration
  - m7a_workflows_permission
---

# M7b: the receiver service (DC-24)

Goal: build and test the thin, stateless webhook receiver (R-H1..H8)
that becomes the app's webhook URL: signature gate → three flows
(welcome pull request per installed repo; dispatch of the
default-branch caller for configured non-fork pull requests; verbatim
verdict comment or constant failure line on `workflow_run`
`completed`), with the write guard around every mutating call. Deploy
itself is M7c (DC-25); live semantics verification is DC-26; recorded
webhooks and the dev-app cases are DC-33.

Atomic stages (each verifiable on its own):

1. Task REQUIREMENTS (owner decisions recorded: staged build; GitHub
   documented payloads vs a fake GitHub API; Python; caller file name
   `design-compare-caller.yml`; `issues: write` approved) +
   system-design review until convergence → this file + design doc
   M7b section + regenerated index. Verify: `python
   scripts/regenerate_step_index.py` exits 0; reviewer passes clean.
2. `app/receiver/contract.py` constants + L1 signature-gate test
   (red: module absent) → verification code (green). Verify: R1 rows.
3. L1 routing test (red) → event routing (green). Verify: R2 rows.
4. L1 marker + correlation-record validation tests (red) →
   implementations (green).
5. L1 verdict decision table (origin × conclusion × staleness ×
   artifact presence; red) → decision function (green).
6. L1 welcome rendering + startup config validation tests (red) →
   implementations (green).
7. L1 app-JWT test with a real RSA key (red) → JWT minting (green).
8. L2 contract suite: constants pinned with named mutations; reused
   checkers (`check_manifest`/`CANONICAL`, m6b `check_caller` /
   `render_caller` / `check_correlation_record`); no-`GITHUB_TOKEN`
   grep; config-name sync with `engine/config.py` (red → green).
9. L3 subsystem: fake GitHub API (documented-payload fixtures) + the
   real receiver over loopback; one AC at a time, red → green; the
   R-H8 sweep across the whole matrix; mutation checks (weakened
   signature, unpinned caller, edited comment text each fail a named
   test).
10. CI wiring (`ci.yml` pytest list, CI contract `CI_TEST_FILES`,
    `cryptography` in install + `DEPS`); manifest gains `issues:
    write` (+ `CANONICAL`, master R-H4, runbook — owner-approved
    2026-11-30). Verify: CI contract green; full suite green locally
    (Windows failures trust CI).
11. One PR (Product-Owner Context section); Jira hand-offs (DC-24
    disposition; DC-32 + DC-16 contracts; dev-test-plan caller-name
    and fork lines); watch checks and review comments; do not merge.

Traceability: Jira DC-24 (parent DC-6); master REQUIREMENTS
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
§3 H + §4; task REQUIREMENTS
`.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md`; M6b
hand-off (`20261127T194324Z_m6b_reusable_workflow/REQUIREMENTS.md` §8);
design doc section "M7b — the receiver service (DC-24)".

## Implementation notes

- Landed 2026-11-30 on branch `dc-24-m7b-receiver` (commits `45f136b`,
  `739139b`, `050e904`; PR to `main`, not merged by the agent): the
  receiver under `app/receiver/` (signature, events, contract,
  records, verdict, rendering, settings, jwt, github, handlers,
  main), 11 suites (149 tests), CI wiring with `cryptography` as the
  one runtime dependency.
- Review convergence: system-design pass (14 + 4 findings, all
  applied — origin gate, run.id-only binding, marker-bearing failure
  lines, welcome-once healing, three-source resolution, permission
  equality minus metadata); code pass 1 (REQUEST CHANGES: artifact
  split per R5, non-ASCII signature headers, welcome constants,
  config empty-vs-missing, schema_version bool/float, rendering
  order — all applied; marker match now also requires the
  receiver's own author, closing the pasted-marker hole); code
  pass 2 over the flows batch (see the PR for its outcome).
- `issues: write` was added to the manifest, `CANONICAL`, master
  R-H4 and `app/REGISTRATION.md` (owner-approved 2026-11-30); PR
  conversation comments are issue comments, so without it every
  verdict post would 403 live.
- Deviation worth recording: the receiver's deployment-config module
  is `settings.py`, not `config.py` — the m6b suite loads
  `engine/run.py`, whose bare `import config` caches the ENGINE's
  config module in `sys.modules`, so a same-named receiver module
  broke every combined-suite run. The rename removes the only
  flat-module name collision between the two layouts.
- Hand mutation checks all kill named tests: weakened signature gate
  (5 failures), unpinned engine SHA in the rendered caller (3),
  edited comment text in the receiver (1). The L3 matrix proved the
  edge, both blockers' behaviors live (401/no-API-call; origin gate
  silence), redeliveries as no-ops, and the R-H8 sweep across every
  delivery.
- Local Windows note: the full CI-list run here shows 10 errors, all
  in the pre-existing `test_e2e_design_compare_render_contract.py`
  suite (giant parametrized IDs vs the 32,767-char env-var limit;
  standing rule "Windows failures trust CI"). Every receiver suite
  is green locally and in the combined runs.
- Owner-facing hand-offs delivered with the PR: DC-32 (comment
  artifact name `design-compare-comment` / `comment.md`), DC-16
  (marker format + render rule + author expectation), DC-26 (five
  parked facts), dev-test-plan caller-name + fork-line updates;
  recorded asymmetry: records.py validates lowercase 40-hex head
  SHAs while DC-21's writer accepts uppercase input and echoes what
  it received — a future uppercase-tolerant writer must normalize.
