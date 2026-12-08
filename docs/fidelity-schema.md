# The `fidelity.json` schema

`fidelity.json` is the design-compare engine's single machine-readable
contract (R-D5): one file an agent can consume without prose parsing.
The judge writes it into the run's report folder (`--out-dir`) on
every successful run — with or without measurements — and it carries
the whole rollup plus, under `screens`, one list of screen results per
measured browser. The current version is **3**; the version history is
at the end of this document. A contract suite
(`tests/integration/test_fidelity_json_contract.py`) keeps this
document and the written file equal: a field removed, renamed or
listed on one side only fails the suite, and a breaking change must
bump `schema_version` and be recorded in the history.

Invariants, stated once here:

- **Advisory.** Findings, convergence statuses, staleness and coverage
  never change an exit code. A difference is data, never a failure.
- **Exit 2 writes nothing.** A broken pipeline (an unusable map,
  config or measurement input, a tolerance the config states against
  the map, a stale design selector, a design bundle that cannot be
  unpacked) exits 2, writes no `fidelity.json` and clears the folder
  of the judge's earlier output, so no old file can be read as a
  result. An unusable *refresh manifest* is not on that list: it reads
  `unusable` with a `problem` and the run stays green (staleness is
  advisory).
- **Paths are project-relative.** No field carries an absolute path,
  so two runs of one commit on one machine produce byte-identical
  bytes for the parts that do not depend on the day (R-G3; `as_of` and
  `age_days` change with the run's date by design).
- **Untrusted text.** Titles, labels and text entries come from the
  design export and the real page. A consumer that renders them must
  escape them.

Every table below is the field's home: the field name in backticks is
the first column of its row, exactly as the judge writes it. A field
marked *conditional* appears only under the stated condition; every
other field is always present.

## Top level

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | integer | The contract version this file speaks; `3` today. A consumer refuses a version it does not know. |
| `as_of` | string | The run's date, UTC, `YYYY-MM-DD`. |
| `measure_dir_found` | boolean | Whether any measurement file was found; `false` means the measuring stage never ran. (The engine creates the folder itself since DC-34, so folder existence no longer tells the two apart.) |
| `projects` | list of strings | The browsers that left a measurement file, sorted. |
| `projects_missing` | list of strings | The configured browsers that left none, in config order. |
| `status_counts` | object | The map's screens by status: see [status_counts](#status_counts). |
| `convergence` | list of objects | One convergence status per map screen, in map order: see [convergence](#convergence). |
| `staleness` | list of objects | One record per design canvas, in canvas order: see [staleness](#staleness). |
| `compared` | integer | Screens compared (verdict `match` or `differs`) across all browsers. |
| `not_compared` | integer | Screens with verdict `not_compared` across all browsers. |
| `errors` | integer | Screens with verdict `error` across all browsers. |
| `findings` | integer | The total number of findings across all browsers and screens. |
| `coverage` | object or null | `{"lowest", "highest"}` — the range over screens of the lowest side's region coverage, or `null` when nothing was compared. See [coverage](#coverage). |
| `tokens` | object | Token conformance (R-E1): the colours and fonts on the live pages that the design system's tokens do not list. Kept apart from everything above: it adds to no verdict, status, count or coverage figure. See [tokens](#tokens). |
| `screens` | object | Keyed by measured browser (same order as `projects`); each value is that browser's list of screen results: see [screens](#screensbrowser-screen-results). |

## `convergence[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | string | The map screen's title. |
| `state` | string | The map screen's state, when it has one. *Conditional.* |
| `status` | string | `differs`, `no differences in the measured part` or `not measured` — the screen's verdicts folded across browsers; `not measured` covers unmarked, counterpart-less, skipped, errored and unmeasured screens. Advisory (R-D1). |

## `staleness[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `canvas` | string | The canvas's name (its export folder's name). |
| `refresh_manifest_path` | string | Where the record convention keeps the manifest, project-relative (`refresh-manifests/<canvas>.json`). |
| `refresh_manifest` | string | `missing`, `unusable` or `recorded`. |
| `problem` | string | Why the manifest is unusable (not JSON, unknown `schema_version`, a bad `pages` mapping, a missing or non-`YYYY-MM-DD` `export_date`). *Conditional:* when `refresh_manifest` is `unusable`. |
| `export_date` | string | The recorded export's date, echoed verbatim, `YYYY-MM-DD`. *Conditional:* when `refresh_manifest` is `recorded`. |
| `age_days` | integer | Whole days between `export_date` and `as_of`; never clamped, so it can be negative. *Conditional:* when `refresh_manifest` is `recorded`. |
| `design_refreshed` | boolean | Whether the bundle on disk no longer matches the recorded digest. *Conditional:* when `refresh_manifest` is `recorded`. |
| `changed` | list of strings | Page titles whose digest changed, sorted. *Conditional:* when `refresh_manifest` is `recorded`. |
| `added` | list of strings | Page titles the bundle gained, sorted. *Conditional:* when `refresh_manifest` is `recorded`. |
| `removed` | list of strings | Page titles the bundle lost, sorted. *Conditional:* when `refresh_manifest` is `recorded`. |
| `line` | string | The sentence the run printed for this canvas, verbatim (control characters shown replaced). The report and the comment quote it rather than recompose it. |

## `status_counts`

| Field | Type | Meaning |
| --- | --- | --- |
| `marked` | integer | Map screens marked for comparison. |
| `not_marked` | integer | Map screens not marked. |
| `no_counterpart` | integer | Map screens with no real page to compare. |

## `coverage`

`null` when no screen was compared in any browser. Otherwise:

| Field | Type | Meaning |
| --- | --- | --- |
| `lowest` | number | The smallest per-screen coverage over screens and browsers, in percent. |
| `highest` | number | The largest, in percent. |

## `screens.<browser>` — screen results

Each element is one marked map screen judged in this browser:

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | string | The map screen's title. |
| `state` | string | The map screen's state, when it has one. *Conditional.* |
| `verdict` | string | `match`, `differs`, `not_compared` or `error`. |
| `findings` | list of objects | The screen's findings; empty unless `verdict` is `differs`. See [findings](#findings). |
| `regions` | list of objects | Every region the screen compares, so a reader can list the ones that match: see [regions](#regions). |
| `reason` | string | Why the screen was not compared (`not_compared`) or could not be judged (`error`). *Conditional:* when `verdict` is `not_compared` or `error`. |
| `blocks` | object | The blocks no listed region covers (KAN-282). *Conditional:* when the measurement carried block data on both sides. See [blocks](#blocks). |
| `texts` | object | The strings found on one side only (KAN-284). *Conditional:* when there is something to state and the measurement carried texts on both sides. See [texts](#texts). |
| `navigation` | object | Where the clicks lead (KAN-279). *Conditional:* when the screen's navigation is not switched off, the measurement carried it on both sides, and there is something to state. See [navigation](#navigation). |

## `findings`

One element per difference, tagged by `kind`. `region` and `label`
name the map region in every kind; `text` is the plain sentence.

| Field | Type | Meaning |
| --- | --- | --- |
| `kind` | string | `layout`, `missing`, `colour`, `colour_missing` or `count`. |
| `region` | string | The region's map name. |
| `label` | string | The region's display label. |
| `axis` | string | `x`, `y`, `w` or `h`. *Conditional:* `kind` `layout`. |
| `property` | string | `bg` (background) or `border`. *Conditional:* `kind` `colour` or `colour_missing`. |
| `design` | number or string | The design's value: a box axis in px (`layout`, `count`), a CSS colour string (`colour`, `colour_missing`). |
| `app` | number or string | The page's value, as `design`. |
| `delta` | number | `app − design`, rounded to 2 decimals, px. *Conditional:* `kind` `layout`. |
| `delta_e` | number | The CIEDE2000 distance, rounded to 2 decimals. *Conditional:* `kind` `colour`. |
| `tolerance` | number | The tolerance the finding breached (px, or ΔE). *Conditional:* `kind` `layout` or `colour`. |
| `side` | string | `design`, `app` or `both` — where the region was not found; the side that lacks the colour. *Conditional:* `kind` `missing` or `colour_missing`. |
| `relative_to` | string | The anchor region's name when the position is relative to it. *Conditional:* `kind` `layout`, axis `x`/`y`, relative position. |
| `text` | string | The plain sentence for the difference. |

## `regions[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The region's map name. |
| `label` | string | The region's display label. |
| `checked` | list of strings | What the judge compares for the region: `left edge`, `top edge`, `width`, `height` and/or `colour`. |

## `blocks`

`{"design": …, "app": …}` — one record per side:

| Field | Type | Meaning |
| --- | --- | --- |
| `design` | object | The design side's record: the fields below. |
| `app` | object | The page side's record: the fields below. |
| `coverage` | number | How much of the page the listed regions cover, in percent (KAN-332: against the page box). |
| `unlisted` | list of boxes | The measured blocks no listed region covers, as `[x, y, w, h]`, capped. |
| `truncated` | integer | How many blocks the collection cap dropped before judging. |
| `page_height` | number | The side's document height in px. *Conditional:* absent on both sides when the map screen sets a `viewport` (the design draws in its own window). |

## `texts`

| Field | Type | Meaning |
| --- | --- | --- |
| `design` | list of objects | The design's one-sided strings, shown entries only: `{"text", "region"}` (`region` is the region name or `null`), capped. |
| `app` | list of objects | The page's one-sided strings, same shape, capped. |
| `design_hidden` | integer | Design strings the show rule hid. |
| `app_hidden` | integer | Page strings the show rule hid. |
| `design_truncated` | integer | Design strings the collection cap dropped. |
| `app_truncated` | integer | Page strings the collection cap dropped. |

## `navigation`

| Field | Type | Meaning |
| --- | --- | --- |
| `items` | list of objects | One entry per label, differences first, capped: see below. |
| `more` | integer | Entries the cap dropped. |
| `design_truncated` | integer | Design items the collection cap dropped. |
| `app_truncated` | integer | Page items the collection cap dropped. |

Each `items[]` entry:

| Field | Type | Meaning |
| --- | --- | --- |
| `label` | string | The item's label, matched exactly across sides. |
| `result` | string | `same`, `differs`, `only_design`, `only_page` or `unmapped` — `unmapped` when a side's items disagree or a destination is not a listed screen. |
| `design` | object or null | Where the design click went — the destination fields below; `null` when the design has no clickable item of the label. |
| `page` | object or null | Where the page item points — the destination fields below; `null` when the page has none. |

A destination, on either side:

| Field | Type | Meaning |
| --- | --- | --- |
| `to` | string | The design side: `screen`, `route`, `external`, `stays` (an action) or `unmapped`. The page side: `route`, `external` or `action` (a button). |
| `name` | string or null | The landing screen's title (`to` `screen`) or the other site's host (`to` `external`); `null` otherwise. |
| `route` | string or null | The app route's path when the destination is one; `null` otherwise. |

## `tokens`

Drift means a value on a live page that the screen's own canvas does
not list in its design system token block. The match is exact. The
object is held to 1 MiB as written.

| Field | Type | Meaning |
| --- | --- | --- |
| `freshness` | string | `unknown`: the export says nothing about whether its tokens are current in the design system. |
| `compared` | object | How many screens each kind was checked on: see [tokens.compared](#tokenscompared). |
| `not_compared` | list of objects | What was not checked and why, in map order: see [tokens.not_compared](#tokensnot_compared). |
| `drift` | list of objects | One entry per kind and value, ordered by kind, then count (largest first), then value: see [tokens.drift](#tokensdrift). |
| `drift_left_out` | integer | Entries dropped to keep the bounds, taken from each kind in turn. |
| `not_compared_left_out` | integer | `not_compared` records dropped to keep the size bound. |
| `values_left_out` | integer | Distinct page values the per-screen entry limits dropped, summed over screens. |
| `elements_left_out` | integer | Page elements past the walk limit, never read, summed over screens. |

## `tokens.compared`

| Field | Type | Meaning |
| --- | --- | --- |
| `colours` | integer | Screens whose text, background and border colours were checked. |
| `font_families` | integer | Screens whose font families were checked. |
| `text_styles` | integer | Screens whose family, size, weight and line height combinations were checked. |

## `tokens.not_compared[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | string | The map screen's title. |
| `state` | string | The map screen's state, when it has one. *Conditional.* |
| `kinds` | list of strings | The kinds this reason covers, named as in `compared`. |
| `reason` | string | The sentence saying why. Not a failure. |

## `tokens.drift[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `kind` | string | `text_colour`, `background_colour`, `border_colour`, `font_family` or `text_style`. An element with an unlisted family is not also reported for its text style. |
| `value` | string | The colour or family as the browser computed it. *Conditional:* every kind but `text_style`. |
| `family` | string | The text style's first font family. *Conditional:* `kind` `text_style`. |
| `size` | string | Its computed font size. *Conditional:* `kind` `text_style`. |
| `weight` | string | Its computed font weight. *Conditional:* `kind` `text_style`. |
| `line_height` | string | Its computed line height. *Conditional:* `kind` `text_style`. |
| `count` | integer | Elements using it, summed over screens; per screen the largest figure over the browsers. |
| `screens` | list of objects | The first screens using it, in map order: see [tokens.drift screens](#tokensdriftscreens). |
| `screens_left_out` | integer | Further screens using it. |

## `tokens.drift[].screens[]`

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | string | The map screen's title. |
| `state` | string | The map screen's state, when it has one. *Conditional.* |
| `count` | integer | Elements on this screen using the value. |
| `example` | string | The first such element, as `tag`, `tag#id` or `tag.class`. |

## Version history

Breaking changes bump `schema_version` and are recorded here. A new
field is an addition, not a breaking change: it lands without a bump
(this is how M5's `tokens` object arrived, DC-19).

| Version | Change | When |
| --- | --- | --- |
| 3 | The single `fidelity.json`: the rollup and the per-browser screen results merged into one file under `screens`, the version field named `schema_version`. **Breaking:** `summary.json` and the per-browser `<browser>.fidelity.json` files are retired; their contents moved (screens keyed by browser, the rollup fields unchanged in content). | 2026-11-30, DC-17 |
| 2 | The judge's output as separate files: one `<browser>.fidelity.json` per browser (`schema`, `project`, `screens`) plus a `summary.json` rollup (`schema`, `as_of`, `measure_dir_found`, `projects`, `projects_missing`, `status_counts`, `convergence`, `staleness`, `compared`, `not_compared`, `errors`, `findings`, `coverage`). M3c wrote the files; M4a added the three rollup fields. | 2026-11-28 / 2026-11-30, DC-14 / DC-15 |
