# REQUIREMENTS — M4a: convergence status + export staleness (DC-15)

Parent: master `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(R-D1, R-D2). Design: `docs/SYSTEM_DESIGN-design-compare.md`,
section "M4a".

**Scope boundaries (sibling tickets, not this one):** report v2 and
`comment.md` (DC-16); the single versioned `fidelity.json` and retiring
`summary.json` (DC-17); tying a changed page to one screen (DC-16, after
DC-13 settles whether titles are unique across canvases); the measuring
spec (DC-13); CI byte parity (DC-22). `docs/tool-user-journeys.md` is
the owner's decision log and is not edited.

## 1. As Is (verified 2026-11-29, `origin/main` b392786)

- `engine/judge.py` (M3c) judges marked screens per browser. It writes
  one `<browser>.fidelity.json` per browser and a `summary.json`
  (schema 2) holding counts and coverage. No per-screen status across
  browsers; nothing about the design export's age.
- `engine/ingest.py` (M1) records a refresh manifest per bundle
  (`schema_version`, `export_date`, `digest_sha256`, `pages`) and
  compares a bundle against it page by page (`changed`, `added`,
  `removed`). Only its own command line uses it, with an explicit
  `--manifest` path. No rule says where a project keeps the record; the
  committed sample has none. `compare` refuses an unknown
  `schema_version` but crashes when the manifest is not an object.
- `engine/config.py` (M6a) enumerates canvases as
  `Canvas(name, folder, bundle)`. R-F1's config field list has no
  refresh-manifest path.
- `engine/run.py` (M6b) prints one digest line per canvas, then the
  judge's standard error collapsed into one line (plus a "nothing was
  measured" notice).
- Blockers: DC-14 is Done (disposition comment 12719). Every input this
  task needs is on `main`.

## 2. To Be

Every judge run records two things: per screen, how close the page is
to the design; per canvas, how old the checked-in design export is and
which of its pages changed since its record was accepted. Both go into
`summary.json`; the judge prints one staleness line per canvas and the
run command passes those lines through. None of it can fail a run —
only a design bundle that cannot be read at all still does.

Record shapes (additive; `SCHEMA` stays 2, because DC-17 owns the
versioned contract):

    summary.json
      "as_of": "2026-11-29"                  the run's date, UTC
      "convergence": [                       one entry per map screen, in map order
        {"title": "Alpha screen", "status": "no differences in the measured part"},
        {"title": "Alpha screen", "state": [...], "status": "not measured"}]
      "staleness": [                         one record per canvas, in canvas order
        {"canvas": "a", "refresh_manifest_path": "refresh-manifests/a.json",
         "refresh_manifest": "missing"},
        {"canvas": "b", "refresh_manifest_path": "refresh-manifests/b.json",
         "refresh_manifest": "unusable", "problem": "it is not valid JSON"},
        {"canvas": "c", "refresh_manifest_path": "refresh-manifests/c.json",
         "refresh_manifest": "recorded", "export_date": "2026-11-25", "age_days": 4,
         "design_refreshed": false, "changed": [], "added": [], "removed": []}]

Design decisions and their reasons live in the design doc section
"M4a"; they are not restated here.

### Interpretations flagged for owner review (not silent choices)

1. **The record's place is a convention, not a config field** (owner
   decision 1): `refresh-manifests/<canvas>.json` at the project root.
   Alternatives: inside the export folder (lost when a refresh replaces
   that folder); a per-canvas config field (R-F1's field list is
   closed).
2. **An unusable record never blocks a run** (owner decision 2): the
   judge says so and continues. Alternative: exit 2, like a broken map.
3. **The status lives in `summary.json`** until DC-17 moves the rollup
   under the name `fidelity.json`.
4. **`not measured` covers every case that has no verdict**:
   unmarked, `no_counterpart`, no measurement file, skipped, error.
5. **Across browsers a difference outranks a match, and a match
   outranks a non-verdict.** An error in one browser does not hide
   another browser's match. v1 runs one browser, so this shows later.
6. **The age is the recorded export's, in whole UTC days, not
   clamped.** After a refresh the export on disk is newer than the
   record; the record's date is shown beside "design refreshed" until
   the refresh commit re-records it.
7. **The status is recorded, not printed.** DC-16 words it.
8. **Changed pages are listed per canvas, not per screen.** DC-16
   attaches them.
9. **The sample project gets no record**, so the pinned dry-run output
   stays the same from day to day.
10. **`ingest record` and `ingest check` still take the path
    explicitly.**

## 3. Requirements and acceptance criteria

### F1 — Per-screen convergence status (R-D1)

- AC1.1: `summary.json` carries `convergence`: exactly one entry per
  map screen, marked or not, in map order, each `{title, state?,
  status}`.
- AC1.2: a marked screen whose regions agree within tolerance gets
  `no differences in the measured part`.
- AC1.3: a marked screen with one tolerance breach gets `differs`.
- AC1.4: an unmarked screen, and a screen with `no_counterpart`, get
  `not measured`.
- AC1.5: a marked screen that no browser compared — no measurement
  files, a browser that left no file, `skipped`, a broken record
  (`error`) — gets `not measured`.
- AC1.6: across browsers: a `differs` in any browser gives `differs`;
  else a `match` in any browser gives `no differences in the measured
  part`; else `not measured`.
- AC1.7: a `differs` or `not measured` status never changes the exit
  code.
- AC1.8: the status is always one of R-D1's three strings.

### F2 — Each canvas has a fixed place for its recorded manifest

- AC2.1: `load_config` gives each canvas `refresh_manifest_file`, the
  resolved path `<project root>/refresh-manifests/<canvas name>.json`,
  and `refresh_manifest_path`, the string
  `refresh-manifests/<canvas name>.json` — the same pairing as
  `map_file` and `map_path`.
- AC2.2: the file is optional. A project without it loads as before;
  the committed sample config still loads.
- AC2.3: the config's field set is unchanged: no new field, and an
  installer writes nothing new.

### F3 — One staleness record per canvas (R-D2)

- AC3.1: `summary.json` carries `as_of` (the run's date, UTC,
  `YYYY-MM-DD`) and `staleness`: one record per canvas, in canvas
  order.
- AC3.2: no record file gives `refresh_manifest: "missing"` and exit
  0. The bundle is not read for it: a canvas without a record and with
  a bundle that cannot be unpacked still reads `missing` (the run
  command's digest stage refuses such a bundle).
- AC3.3: a record and an unchanged bundle give `refresh_manifest:
  "recorded"`, `export_date` (ISO date), `age_days` (days from
  `export_date` to `as_of`), `design_refreshed: false` and empty
  `changed`, `added`, `removed`.
- AC3.4: a record and a bundle with changed pages give
  `design_refreshed: true`; `changed`, `added` and `removed` name the
  page titles, sorted; exit 0.
- AC3.5: a record that exists but cannot be used gives
  `refresh_manifest: "unusable"` and a `problem` the judge words
  itself (ingest's messages embed the path they were given), so no
  absolute path reaches the record or a line. Covered: unreadable, not
  JSON, not an object, `pages` not a mapping, an unknown
  `schema_version`, `export_date` missing or not exactly `YYYY-MM-DD`
  (deliberately stricter than M1's writer, whose `date.fromisoformat`
  also takes compact and ISO-week forms). The exit code is what the
  rest of the run makes it (0, or 2 when something else is broken).
- AC3.6: a bundle that cannot be unpacked, once a record exists, is
  not an unusable record: the judge exits 2 and names the canvas.
  Every staleness record is computed before the judge writes any
  output, so this run leaves no summary and prints no staleness line.
  Through `run.py` the same bundle fails earlier (the digest stage,
  exit 1), so this case belongs to the judge's own command line.
- AC3.7: `judge.run` with no canvases writes `staleness: []` (unit
  layer only: every config yields at least one canvas).
- AC3.8: `age_days` is counted from the injected date; a record dated
  after the run gives a negative age.

### F4 — Every judge run prints the staleness

- AC4.1: after its `judge:` line the judge prints one line per canvas
  on standard error, in canvas order:

      a: export age unknown: no refresh manifest at refresh-manifests/a.json
      b: export age unknown: the refresh manifest at refresh-manifests/b.json is unusable: it is not valid JSON; record it again
      c: design export dated 2026-11-25, 4 days old; design unchanged
      c: design export dated 2026-11-20, 9 days old; design refreshed — review the findings; changed pages: Alpha screen
      d: design export dated 2026-11-19, 10 days old; design refreshed — review the findings; changed pages: Alpha screen; added pages: Gamma screen; removed pages: Beta screen

  The page lists join in the order changed, added, removed, each only
  when it has entries, in M1's wording.

- AC4.2: after a digest mismatch the line names the changed pages, and
  the added and removed ones.
- AC4.3: a judge run that fails prints only its `judge: <error>` line.
- AC4.4: wiring. `judge.run` gains `canvases` (default `()`, which is
  what makes AC3.7 possible) and `today`; `judge.main` gains `today`
  beside its arguments — no new command-line flag — takes the canvases
  from the loaded config and the date from the clock unless a date is
  passed in; `run_judge`, `run` and `run.main` thread `today` through.
- AC4.5: staleness changes nothing else. For one project, adding a
  record — missing, unusable or recorded — changes no verdict, no
  status count, no coverage figure and no exit code, compared with the
  same files without one.
- AC4.6: a page title carrying a control or line-separator character
  is shown in the line with that character replaced (the alphabet the
  map title rule refuses), so one canvas stays one line; the record
  keeps the raw title.

### F5 — The run command passes the judge's lines through

- AC5.1: `run.py` prints each of the judge's lines on its own line, in
  order: the digest lines, the judge line, the staleness lines, then
  the "nothing was measured" notice.
- AC5.2: a judge failure still fails the run with one line.
- AC5.3: `run_judge`, `run` and `main` accept `today` and it reaches
  the judge; without it the judge uses the clock.

### F6 — The engine stays clean and covered

- AC6.1: the project-agnostic sweep and the fetch-client ban pass.
- AC6.2: no new suite: every test joins a suite CI already runs, so
  `CI_TEST_FILES` is unchanged.
- AC6.3: the pinned hermetic dry run gains exactly one line
  (`sample-canvas: export age unknown: no refresh manifest at
  refresh-manifests/sample-canvas.json`) and stays the same from day
  to day.

## 4. Testing plan

- L1, `tests/unit/test_engine_config.py`: F2 (two tests).
- L1, `tests/unit/test_engine_judge.py`: F1 in a `TestConvergence`
  class through the run fixture (wiring: order, identity, exit code)
  and a table test on the pure fold (AC1.8); F3 and F4 in a
  `TestStaleness` class on real files — a bundle from the bundle
  generator, a record written by `ingest.write_manifest` or the
  `ingest record` command line; missing, recorded, refreshed, unusable
  and the broken bundle (AC3.6) each watched red; an assertion that no
  absolute path appears in any `problem` or line (AC3.5); a title with
  a control character (AC4.6). Every test passes the date; one test
  patches the clock for the default.
- L1, `tests/unit/test_engine_run.py`: F5. The M6b pins change for
  the new line: the expected text gains one "export age unknown" line
  per canvas.
- L2, `tests/integration/test_engine_judge_contract.py`: the refresh
  flow on fixtures — the record `ingest record` writes at the path the
  config names is the one the judge reads; unchanged → refreshed (page
  changed, named) → re-recorded → unchanged (AC2.1 with AC3.3/3.4).
- L2, `tests/integration/test_design_compare_workflow_contract.py`:
  the AC6.3 pin.
- Hand mutation checks (repo practice): let a match outrank a
  differs; drop the state from a status entry; count the age the wrong
  way round; read the record from inside the export folder; skip the
  `schema_version` check; write the summary before the staleness is
  computed (AC3.6 must catch it); collapse the judge's lines back into
  one. Each must turn a named test red.
- No new L3/L4: no browser and no service is involved, and the
  workflow's dry-run pin already covers the command the workflow runs.

## 5. Implementation plan

1. Config: the record's place (F2). Tests first.
2. Judge: `convergence` and `as_of` (F1, AC3.1). Tests first.
3. Judge: `staleness` (F3). Tests first.
4. Judge: the lines, the injected date and the command line (F4).
   Tests first.
5. `run.py`: pass-through and `today`; the M6b pins (F5). Tests first.
6. The dry-run pin and the refresh-flow contract test (AC6.3, L2).
7. Mutation checks, the full CI list on Python 3.12, step notes,
   Serena memories.

## 6. External components

None new: Python standard library only (`datetime`, `json`), used as
M1 and M6b already use it. Kindly Web Search is not available in this
session; no third-party behaviour is assumed.
