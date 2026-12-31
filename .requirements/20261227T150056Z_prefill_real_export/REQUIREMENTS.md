# DC-49: the welcome pre-fill reads a real Claude Design export

**Jira:** DC-49 (parent DC-6). Blocks KAN-406. Related: DC-48 (not a prerequisite).
**Design:** `docs/SYSTEM_DESIGN-design-compare.md`, section "DC-49".

## Product context

A customer installs the app and gets a welcome pull request that should already list their screens. design-compare
refuses a map whose titles are not in the design, so wrong titles break the customer's first comparison.

## As Is

Checked on 2026-12-27 against the `orrial/uml_tool` export (31 pages) and the shipped templates:

| Fact | Evidence |
|---|---|
| design-compare reads 31 titles; the pre-fill reads 3 | the 3 come from a hand-added `const STATES` block |
| Without the block the pre-fill reads gallery labels | `_titles_from_bundler_template` reads `<iframe title>` |
| The shipped setup workflow reads titles the same way | `app/templates/design-compare.setup.yml` |
| The receiver reads every `*.dc.html` under `design-export/` at any depth | `Receiver._welcome_repository` |
| The engine reads `design-export/<canvas>/*.html` | `engine/config.py::_enumerate_canvases` |
| The starter config points at `map.json`, the files are written to `design-export/` | engine: `map_path: 'map.json' is not an existing file under the project root` |
| A test reads the live uml_tool file and needs titles, personas, routes | `tests/integration/test_welcome_live_integration.py` |
| `tests/unit/test_map_updater.py` does not run in CI | it is not in the list in `.github/workflows/ci.yml` |

## To Be

The pre-filled titles are the titles design-compare reads. Personas and routes are starter values unless a
`STATES` block says otherwise. The starter config points at the files the welcome pull request writes. No test
depends on another repository.

## Requirements

Confirmed by the owner on 2026-12-27: R3 (starter values) and R6 (config fix is part of this task). The rest follow
from the ticket's text, its acceptance criteria and the design review.

- **R1 Titles.** The receiver's pre-filled titles are the pages' `<title>` texts in page order, decoded once, equal
  to what `engine/ingest.py` reads for every export it accepts whose titles the engine's map allows (at most 200
  characters). They never come from a `STATES` block or a gallery
  label.
- **R2 Files.** The receiver reads `design-export/<canvas>/<name>.html`, exactly one per canvas folder, and no other
  file. Names with spaces or non-ASCII letters are read.
- **R3 Personas and routes.** Without a `STATES` block: `personas.json` is `["active"]`, `routes.json` is `[]`.
  With one: its text `demo` and `screen` values are used. A block that is not valid JSON counts as absent. A block
  never affects titles. Every map entry is `marked: false`, `route: "REPLACE-ME"` (unchanged).
- **R4 Unreadable export.** If any canvas cannot be read (including a folder with two `.html` files), the welcome
  pull request is still opened with the committed starter files and the cause is logged.
- **R5 Untrusted input.** The receiver unpacks at most 64 KiB of each page, reads at most 1,000 pages per canvas and
  unpacks nothing else from the export. It refuses a page list that does not name each page once, and a title over
  200 characters.
- **R6 Config paths.** The starter `design-compare.json` names the files the welcome pull request writes, as
  repository-relative paths. `map_updater.py` run as a script resolves `map_path` the same way.
- **R7 Shipped workflow.** It reads titles and files by the R1 and R2 rules, uses `map_path` as repository-relative
  (also when committing), only adds missing titles, and on an unreadable export fails with a message naming the file
  or folder and leaves the map unchanged.
- **R8 Tests.** No test that runs in this repository's CI depends on a hand-added block in, or the content of,
  another repository's file. The live test and its CI job are removed. The unit tests of the parser and of the
  GitHub session run in CI.

## Acceptance Criteria

| Requirement | Accepted when |
|---|---|
| R1 | For an export whose gallery labels differ from its page titles and hold `&amp;`, `map.json` titles equal ingest's. A `STATES` block with other keys changes no title. A property test over random titles finds no difference from ingest. The engine's map check on the welcome files reports no title problem; all it reports is each screen's route and origin. Run once by hand on the real uml_tool export: 31 titles, equal to ingest's. |
| R2 | A canvas in a folder named with a space and an accented letter is read. A `.html` file directly in `design-export/`, or two folders deep, adds nothing. A canvas file named `*.html` without `.dc` is read. |
| R3 | No block: exactly `["active"]` and `[]`. Block: its values, each route with one leading slash, no duplicates across canvases. Invalid block or non-text value: titles still filled, the value ignored. |
| R4 | With one unreadable canvas among two, the pull request exists and the three files equal the committed templates. |
| R5 | A page that expands to 200 MiB yields its title while peak traced memory stays under 16 MiB. A page list of 1,001, one that repeats a page, and a title of 201 characters are refused. |
| R6 | The welcome pull request's files, with the two `REPLACE-ME` config values filled and `fonts/` and `login-states/active.json` added, load in `engine/config.py`, and the map file is `design-export/map.json`. |
| R7 | The script taken from the YAML, run in such a project, writes exactly ingest's titles; a second run adds nothing; an unreadable export exits non-zero, names it, leaves `map.json` byte-identical; the commit step resolves `design-export/map.json`. |
| R8 | The live test file and job are gone; CI's list holds `tests/unit/test_map_updater.py` and `tests/unit/test_receiver_github.py`; the CI contract test passes. |

## Out of scope

- A new install's first run still needs a `route` and `origin` per screen (DC-48), a `fonts/` folder and
  `login-states/active.json`. Recorded on DC-49 for a separate decision.
- Repairing files already merged into installed repositories.
- Tests for the redirect handling and the large-file read path (planned by the owner as separate work). Removing the
  live test removes the only run that exercised the large-file read against GitHub.
- Memory in proportion to a file's own size (GitHub serves at most 100 MB per file): accepted.
- `tests/integration/test_e2e_design_compare_map_contract.py`, which needs the uml_tool checkout and does not run in
  CI.
- Deploying the receiver. The fix reaches customers only after an image rebuild and deploy.

## Third-party behaviour relied on

Checked with the built-in web search on 2026-12-27 (Kindly Web Search was not connected in this session).

- GitHub expects a webhook answer within 10 seconds and does not redeliver on its own:
  <https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks>.
- Cloud Run does not tell an HTTP/1.1 container that the client left, so the handler keeps running:
  <https://docs.cloud.google.com/run/docs/troubleshooting>.

## Testing Plan

| Layer | File | Cases |
|---|---|---|
| L1 | `tests/unit/test_map_updater.py` | titles, entities, property test against ingest, bounded unpacking, page limit, personas and routes, invalid values, non-bundle raises, `update()` |
| L1 | `tests/unit/test_receiver_github.py` | paths are percent-encoded |
| L2 | `tests/integration/test_receiver_contract.py` | welcome files load in the engine and pass its title check (R1, R6), shipped script against ingest (R7) |
| L2 | `tests/integration/test_design_compare_workflow_contract.py` | the two tests that pinned the bare paths |
| L3 | `tests/integration/test_receiver_subsystem.py` | welcome flow against the fake GitHub: R1 to R4; its old fixtures move into canvas folders |
| Contract | `tests/integration/test_e2e_design_compare_ci_contract.py` | job set and suite list (R8) |

Hermetic only. After the code is green, hand-made mutations (read gallery labels, take titles from STATES, drop the
file-depth filter, drop path encoding, unbounded unpacking, bare config path) must each turn a test red. No mutation
tool: mutmut needs `fork`, which Windows lacks.

## Implementation Plan

| Step | Change | Test first |
|---|---|---|
| 1 | `map_updater.py`: bounded `page_titles`; `STATES` only feeds personas and routes; script-mode map path | L1 |
| 2 | `github.py` path encoding | L1 |
| 3 | `handlers.py` canvas rule | L3 |
| 4 | starter config paths and the tests that pinned the bare names | L2 |
| 5 | setup workflow: title reader, canvas rule, `map_path` | L2 |
| 6 | remove live test and job; add the two unit files to CI | CI contract |
