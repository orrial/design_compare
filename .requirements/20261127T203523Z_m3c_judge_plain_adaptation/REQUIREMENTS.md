# REQUIREMENTS — M3c: judge + plain layer adaptation (DC-14)

Parent: master `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
(R-C2, R-C3, R-F1). Design: `docs/SYSTEM_DESIGN-design-compare.md`,
section "M3c".

**Scope boundaries (sibling tickets, not this one):** the measuring spec
and its collector (DC-13), the convergence status and staleness (DC-15),
report v2 and comment.md (DC-16), the versioned single `fidelity.json`
contract (DC-17), token checks (DC-19), the workflow (DC-21).

## 1. As Is (verified 2026-11-27, `origin/main` 265bda3)

- `engine/` holds `config.py`, `ingest.py`, `version.py` and `samples/`.
  No judge and no plain layer.
- The predecessor judge `e2e/scripts/design_compare.py` reads a schema-1
  map (screens by `id`, `design`/`app` objects per screen), five fixed
  browser project names, a hard-coded set of site hosts
  (`DESIGN_SITE_HOSTS`) and default file paths of the first project.
- The predecessor plain layer `e2e/scripts/design_plain.py` is pure; it
  names three browsers and gates titles to a 40-character alphabet.
- Map schema 2 (`engine/samples/map.json`, contract `check_map` in
  `tests/integration/test_map_schema2_contract.py`) lacks
  `expected_clicks`, `viewport` and `nav_scope`.
- `engine/config.py` fills `default_tolerances` with 8 px / 3.0 and does
  not record whether the file stated them.
- A stale design selector is refused by the measuring spec only; the
  judge words a design-side absence as a `missing` finding.

## 2. To Be

`engine/judge.py` and `engine/plain.py` — copies of the predecessor with
the edits below, stdlib only, no project-specific names or paths. The
predecessor files and suites stay untouched.

Design decisions and their reasons live in the design doc section "M3c";
they are not restated here.

Record shapes are listed in the design doc section "M3c". Config: new
optional `site_hosts` (list of strings, each matching
`[a-z0-9.:-]{1,100}`); new loaded attributes `site_hosts` (tuple, empty
when absent) and `stated_tolerances` (exactly the `default_tolerances`
sub-keys the file states).

### Interpretations flagged for owner review (not silent choices)

1. **Tolerance precedence** (DC-14 comment 12705): the map's `defaults`
   are the only fallback; a stated config value that differs stops the
   run. Alternative: the config overrides the map. Follow-up option:
   retire `default_tolerances` from the config.
2. **`site_hosts`** adds a config field beyond R-F1's list. Alternatives:
   a map key; dropping the rule.
3. **Titles**: one new rule (F8.3) replaces the display alphabet.
4. **Contract tightened** (a change to M3a's contract): `delta_e: null`,
   non-finite tolerances, titles, `never_compared` names and labels.
5. **Carried switch-off reasons** (DC-12 interpretation, due at this
   review): porting a predecessor switch-off whose reason is structural
   still needs a measured number. Nothing in this ticket changes that.
6. **`expected_clicks` carries no measured value or date**: predecessor
   rules, an exception to R-C1's switch-off reasons; owner-only.
7. **The full map contract does not run at run time.** The loader
   refuses the AC2.6 cases; switch-off reasons among others stay
   contract-only. Follow-up recommended.
8. **Master R-F1** does not list `site_hosts` and lists default
   tolerances as a config value; the master text is not edited here.
9. **AC3.2 narrowed after review** (needs owner confirmation): it said
   "after any exit 2"; a mistyped command line also exits 2, before the
   output folder is known, so it now reads "once the arguments are
   accepted".

## 3. Requirements and acceptance criteria

### F1 — The judge lives in the engine and reads schema 2

- AC1.1: `engine/judge.py` loads a schema-2 map; a map, or a measurement,
  with another schema is refused with exit 2.
- AC1.2: the committed sample map loads unchanged.
- AC1.3: a screen without a non-blank string `title` is refused.
- AC1.4: measurements are matched to marked screens by `(title, state)`;
  two states of one title get their own measurement; a marked screen
  without a match gets verdict `error`; a file naming one address twice
  exits 2; a measured entry with a malformed address never crashes.
- AC1.5: results carry `title`, and `state` when the map screen has one.
- AC1.6: `summary.json` `status_counts` counts a screen with
  `no_counterpart` as such; coverage is the lowest and highest across
  screens, two states of one title counted separately.
- AC1.7: navigation uses the screen-level `route`.

### F2 — Carried verdict rules

- AC2.1: a measure over the region tolerance is a finding; one at the
  tolerance is not; region values override the map `defaults`; a `null`
  axis is not compared.
- AC2.2: any number of findings exits 0.
- AC2.3: coverage, blocks, texts, navigation and page heights never
  change a verdict.
- AC2.4: a malformed measurement of one screen is that screen's `error`.
- AC2.5: a screen-level `viewport` drops both page heights.
- AC2.6: the loader refuses (exit 2): an empty screen list; an unknown
  screen or region key (`viewport`, `nav_scope`, `expected_clicks` are
  known); a screen with no or a non-boolean `marked`; a marked screen
  without regions; a repeated address or region name; a region name that
  is not `[a-z][a-z0-9_]{0,63}` or a label outside
  `[A-Za-z0-9][A-Za-z0-9 -]{0,39}`; a title outside F8.3; a default or
  region tolerance that is not a finite number above zero, `null`
  included (only an axis inside a `layout_px` object may be `null`); a
  `layout_px` object with an unknown axis; `colours`, `texts`, `counts`
  or `navigation` other than `false`; `container` that is not a boolean;
  a bad `relative_to`; a bad `never_compared` list (empty or absent is
  legal at the judge); a bad screen-level `nav_scope`.
- AC2.7: one shared table of broken sample maps is refused by both the
  loader and `check_map`; the sample map is accepted by both. The table
  covers the AC2.6 rows that schema 2 can express (not `nav_scope`).

### F3 — A stale design selector fails the run

- AC3.1: an explicit `"box": null` on the design side of any listed
  region of a measured marked screen, in any browser, exits 2; the
  message names every hit by browser, title, state and region. This holds
  when an earlier region of the screen is malformed and when only the
  second browser is stale.
- AC3.2: after any exit 2 once the arguments are accepted (stale map, unusable map, config or
  measurement) the output folder holds no `*.fidelity.json` and no
  `summary.json`, even ones an earlier run wrote.
- AC3.3: a region without a `box` key, on either side, is that screen's
  `error`.
- AC3.4: a region missing on the page side alone is a `missing` finding
  and exits 0.

### F4 — One tolerance source

- AC4.1: a config without `default_tolerances` runs with any map
  `defaults`.
- AC4.2: a stated sub-key equal to the map's value runs.
- AC4.3: a stated sub-key that differs (including `null` or a per-axis
  object) exits 2 naming the key and both values.
- AC4.4: `load_config` reports exactly the stated sub-keys.

### F5 — Site hosts from the config

- AC5.1: a design link to a listed host is judged as the app route of the
  same path; to another host, as another site; with no list, every host
  is another site.
- AC5.2: `load_config` accepts a valid list, gives an empty tuple when
  absent, and refuses a non-list or an entry outside the host pattern,
  naming the field.

### F6 — Expected clicks

- AC6.1: a recorded `(label, side)` line leaves the navigation record.
- AC6.2: the judge loader and `check_map` refuse: an empty or non-list
  value; an entry without exactly `label`, `side`, `reason`; a label not
  in normalised form or over 40 characters; an unknown side; a blank or
  over-200-character reason; a repeated label; entries on an unmarked
  screen, a screen without a counterpart, or one with navigation off.

### F7 — Command line and browsers

- AC7.1: `--config` names the config (default `design-compare.json`); the
  map comes from it; `--measure-dir` and `--out-dir` are required.
- AC7.2: an unusable config exits 2 with the config's message.
- AC7.3: `projects_missing` lists configured browsers with no
  measurement file; a missing measurement folder exits 0 and says so in
  the summary.
- AC7.4: run as a script from any directory, the judge finds its sibling
  config module.

### F8 — The plain layer

- AC8.1: the predecessor's plain suite passes against `engine/plain.py`,
  changed only for F8.2 and F8.3.
- AC8.2: `chromium` is shown as "Chromium"; an unknown name as written.
- AC8.3: a title is a non-blank string of at most 200 characters with
  no character of Unicode category C*, Zl or Zp and no `<` or `>`;
  anything else is refused. The same rule shows destination names in the click check. A
  link outside the shown path alphabet reads "goes to another page of
  the site".
- AC8.4: judge results for the sample map (with its click check and the
  `nav_list` count switched on in the test's copy), covering every finding kind and the blocks, texts and navigation
  records, parse through every matching plain-layer parser.

### F9 — The engine stays clean and covered

- AC9.1: the project-agnostic sweep and the fetch-client ban pass with
  the new modules.
- AC9.2: shared rules are pinned equal: judge vs plain caps; judge host
  pattern vs config host pattern; the title rule in judge, plain layer
  and `check_map`; the region name and label patterns; the region key
  sets are equal and the loader's screen key set equals the contract's
  plus `viewport` and `nav_scope`; every supported browser has a plain
  name.
- AC9.3: every new suite is in `ci.yml` and `CI_TEST_FILES`.

## 4. Testing plan

- L1: `tests/unit/test_engine_judge.py` and `test_engine_plain.py`,
  ported from the predecessor suites. Port method: copy, point at the
  engine module, watch the failures, change only tests the new behaviour
  requires. New behaviour (F3–F6, F8.3) gets new tests written first and
  watched red. `tests/unit/test_engine_config.py` gains F4.4 and F5.2.
- L2: `test_map_schema2_contract.py` gains the `expected_clicks` rows
  and the tightened rules; a new
  `tests/integration/test_engine_judge_contract.py` covers AC1.2, AC2.7,
  AC8.4, AC9.2 and the script run (AC7.4).
- Predecessor tests that read the first project's committed map are not
  ported (that map stays with the predecessor); their generic claim is
  re-proved on the sample map. Title-falls-back-to-id tests are replaced
  by the AC1.3 refusal.
- Hand mutation checks: let a blocks number change the verdict; drop the
  stale-map raise; invert the tolerance comparison with the config. Each
  must turn a test red.
- No L3/L4: no datastore or browser is involved until M3b/M6b.

## 5. Implementation plan

1. Copy the plain layer and its suite; adapt F8. Test: plain suite.
2. Copy the judge and its suite; adapt to schema 2 (F1, F2). Test: judge
   suite.
3. Stale map (F3). Test first.
4. Expected clicks and the contract tightenings in `check_map` (F6,
   F2.6). Tests first.
5. Config `site_hosts` and `stated_tolerances` (F4.4, F5.2). Tests first.
6. Judge wiring: site hosts, tolerance guard, `--config`, browsers
   (F4, F5.1, F7). Tests first.
7. Engine contract suite and CI lists (F9, AC8.4).
8. Step notes, Serena memories.

## 6. External components

None new: Python standard library; pytest, hypothesis and pyyaml are
already used by CI. Kindly Web Search is not available in this session;
no third-party behaviour is assumed beyond what the predecessor already
relies on.
