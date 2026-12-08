# REQUIREMENTS — M6b remainder: the workflow hands over the run's results (DC-32)

Jira: DC-32 (parent DC-5, M6) · Master spec:
`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` §3 G
(R-G1) and §4 · Design doc: sections "M6b", "M4b", "M7b".

Blockers checked 2026-12-03: DC-13, DC-16, DC-17 are Done and merged
(`main` at `4973d9e`, CI green; the last pull request's dry run measured
one screen).

Owner decisions taken 2026-12-03:

- **D-1 Tampering:** upload now, record the limit, harden later
  (**DC-34**). The ticket text asks to "apply the DC-16 decision"; no such
  decision was ever recorded, so this is it.
- **D-2 Links:** the bot comment never carries a clickable link taken
  from a screen title.
- **D-3 "Same as a local run":** same files and findings, proven by a new
  CI check. The comment is equal given the same run values, the data file
  is equal except for the date, screenshots are not compared. Byte parity
  stays with DC-22.
- **D-4 Retention:** the uploaded results are kept 14 days.

## 1. As Is

- `engine/run.py` already writes `design-report.html`, `comment.md` and
  `fidelity.json` into the out-dir
  (`$RUNNER_TEMP/design-compare/report` in the workflow). No engine
  change is needed to produce them.
- The reusable workflow has nine steps; the only upload is the
  correlation record. Nothing uploads the results, so the receiver posts
  its failure line after every successful run.
- The comment text tells the reader to download `design-compare-report`
  and open `design-report.html`. The receiver reads `comment.md` from the
  artifact `design-compare-comment` (`app/receiver/contract.py`).
- A bare web address, a `#1` or a `GH-1` in a screen title becomes a link
  in the posted comment (checked 2026-12-03 with GitHub's own Markdown
  renderer).
- The CI job `design-compare-dry-run` calls the reusable workflow; nothing
  looks at what it produced.

## 2. To Be

Every run of the reusable workflow hands its results to GitHub as three
artifacts, each holding one named file at its root. The receiver can then
post the real verdict, and a reviewer can download the report the comment
names. CI proves on every pull request that what the workflow uploaded is
what a plain run of the engine produces.

| Artifact | File | Reader |
| --- | --- | --- |
| `design-compare-report` | `design-report.html` | the reviewer |
| `design-compare-comment` | `comment.md` | the receiver, which posts it |
| `design-compare-fidelity` | `fidelity.json` | agents |

Out of scope: any change to what the report, the comment or the data file
say (except D-2); byte parity and engine CI (DC-22); hardening against
tampering (DC-34); the receiver; the token section (DC-19).

## 3. Requirements

- **F1 — Three uploads.** After the engine step, the reusable workflow
  uploads the three artifacts in the table above, each from one literal
  file path in the report folder: never a folder or a pattern.
- **F2 — Upload settings.** Each result upload keeps its artifact 14
  days (D-4), overwrites an artifact of the same name (so a re-run does
  not fail on the name), and uses the action pinned to the same full
  commit SHA as the correlation upload.
- **F3 — When they upload.**
  - Engine step succeeded: a missing file fails the run.
  - Engine step failed: whatever files exist are uploaded (a run with bad
    data writes both reader files and then fails), and a missing file adds
    no second error.
  - Engine step never ran (an earlier step failed): nothing to upload, no
    extra error.
  - Run cancelled: nothing more is uploaded.
- **F4 — No clickable link from the project's text (D-2).** In the bot
  comment, text from the project that goes through the comment's Markdown
  escaping (screen titles, state labels, canvas names, page titles) never
  becomes a link: web addresses (`scheme://…`, `www.…`, e-mail), issue
  references (`#1`, `GH-1`) and security advisory ids (`CVE-…`, `GHSA-…`),
  letters in any case. The text reads the same. The run link and the
  machine marker are unchanged. The report page is unchanged. Commit ids
  are the one known exception (§6).
- **F5 — CI proves the hand-over (D-3).** A CI job after the dry run runs
  the engine plainly on the same commits with the same run values, then
  downloads the three artifacts, each into its own folder outside the
  run's folders, and fails unless: each artifact holds exactly its one
  file; `comment.md` is byte-equal; `fidelity.json` is equal, key order
  and value types included, apart from `as_of`; the report is equal apart
  from the base64 payload of its pictures, with at least two pictures
  (design and page) and none empty; and the uploaded `fidelity.json`
  shows at least one compared screen. Only `as_of` is tolerated: the
  sample keeps no refresh manifest, so no output states an age. If one is
  ever added, the age lines would differ across UTC midnight and the
  check must be revisited. A failure prints what differs and the runner
  image version.
- **F5a — The check job is as locked down as the dry run:** read-only
  token, `cache-mode: none`, a time limit, no persisted checkout
  credentials, every action pinned to a full commit SHA, no secret, no
  condition other than the dry run's own, no key that tolerates a failure.
- **F6 — Names agree.** Tests pin the uploaded names and files to the
  receiver's constants, the engine's output file names, and the words in
  the comment that name the report.
- **F7 — Paperwork.** Design doc (artifact names for the receiver, the
  tamper limit and DC-34, the link rule), step file, workflow comments,
  and the dev-test-plan rows that cite a decision that did not exist.

## 4. Acceptance criteria

- **AC-1 (F1, F2)** The workflow contract test pins the three upload steps
  by position, with their exact settings; each of these is reported when
  broken: another artifact name, a folder or wildcard path, another
  retention, no overwrite, another or unpinned action.
- **AC-2 (F3)** The contract test pins each upload's condition and
  missing-file rule and the engine step's `id`; removing or widening any of
  them is reported. On the pull request's real dry run the three uploads
  succeed. The engine-failed path is not exercised live (see §6).
- **AC-3 (F4)** For a title holding each form in F4, in lower and upper
  case, the comment holds no `://`, `www.`, `#<digit>`, `GH-<digit>`,
  `CVE-<digit>` or `GHSA-` in that screen's text, and removing the
  zero-width spaces gives back the text. The run link and marker are
  byte-unchanged.
- **AC-4 (F5)** The comparison script reports each of: a missing or extra
  file in an artifact, a changed comment, a changed finding, key order or
  value type in the data file, a changed report outside its pictures,
  fewer than two pictures or an empty one, zero compared screens. It
  reports nothing when only `as_of` and picture payloads differ. A failing
  comparison also prints the runner image version.
- **AC-5 (F5, F5a)** The workflow contract suite pins the check job (every
  step, its folders, the downloaded names, the engine command, the
  comparison's arguments, the run values derived from the dry run's inputs
  and the engine step's mapping, and F5a), each with a mutation. On the
  pull request the job is green.
- **AC-6 (F6)** A test fails if any one of these drifts alone: an upload
  name or file, a receiver constant, an engine output name, the comment's
  closing sentence.
- **AC-7 (master R-G1)** The dry run produces the same report, comment and
  data file as a plain run (AC-4, AC-5); the correlation record is written
  by the workflow only (a local run writes none); the dry run compares at
  least one screen.

## 5. Testing plan

| Layer | What | Where |
| --- | --- | --- |
| L1 | Link rule: examples per form, plus the existing hostile-title property extended | `tests/unit/test_engine_report.py` |
| L1 | Comparison script: one case per reported difference, one per tolerated difference | `tests/unit/test_compare_dry_run_outputs.py` (new; added to `ci.yml` and the CI contract) |
| L2 | Workflow uploads and the check job, each rule with a mutation that breaks it | `tests/integration/test_design_compare_workflow_contract.py` |
| L2 | Names across workflow, receiver, engine | `tests/integration/test_receiver_contract.py` |
| L3 | Two real runs of the engine on the sample compare equal (toolchain-gated); no `correlation.json` from a local run | workflow contract suite |
| L4 | The real dry run and the check job on the pull request | GitHub |

## 6. Known limits (recorded, not solved here)

- **Everything uploaded can be altered by the pull request's own code**
  (D-1, DC-34). The receiver already treats artifacts as untrusted.
- **The engine-failed upload path** is pinned by the contract test but not
  run live; DC-33 (case 3.5) exercises failed runs.
- **The receiver reading a real uploaded artifact** through GitHub's zip
  download is first proven in DC-33.
- **Re-running a run by hand** replaces the report behind the older
  comment's link (the receiver posts nothing for a manual re-run), and a
  re-run that fails before the engine leaves the first attempt's files on
  the run.
- **Links the comment can still carry from project text:** a commit id,
  full or shortened to 7 or more characters, that matches a real commit; a
  repository's own custom reference patterns; and a region label shaped
  like `GH-1`, `CVE-…` or `GHSA-…` (region labels allow letters, digits,
  spaces and hyphens only, and their sentences must stay word-for-word
  equal to the report's).
- A repository whose maximum retention is below 14 days gets its maximum,
  with a warning.

## 7. Implementation plan

1. Link rule: failing L1 tests, then the change in `engine/report.py`.
2. Uploads: failing contract tests (steps, names across components), then
   `design-compare.yml`.
3. Comparison script: failing unit tests, then
   `scripts/compare_dry_run_outputs.py`; register the suite.
4. Check job: failing contract tests, then the job in `ci.yml`.
5. Toolchain-gated two-run comparison.
6. Paperwork, step index, full CI list locally, PR, watch checks.

## 8. Verified third-party behaviour (2026-12-03)

- `upload-artifact` v7.0.2: a single-file path lands at the artifact root
  (`src/shared/search.ts`); `if-no-files-found` is `warn` by default;
  `overwrite` deletes the same-named artifact first (README); a retention
  above the repository maximum is lowered with a warning
  (`actions/toolkit` `retention.ts`).
- `download-artifact` v8.0.2 =
  `9000827ccba6bdab643e8b6fd33ac0654aef8333`; with `name`, files land
  directly in `path`; same-run downloads need no extra permission (README).
- The `steps` context is available in `jobs.<job_id>.steps.with` (GitHub
  contexts reference).
- GitHub's renderer links `http://`, `www.`, `#1`, `GH-1` (any case),
  `owner/repo#1`, `CVE-…` and `GHSA-…` advisory ids and 7-character commit
  ids; a zero-width space inside each trigger stops it
  (checked with `POST /markdown`, mode `gfm`).
- Kindly Web Search was not available in the session; the above were read
  from official pages and the actions' own source.
