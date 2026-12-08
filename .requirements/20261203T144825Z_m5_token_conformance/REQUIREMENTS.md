# M5 — token conformance: colours and typography (DC-19)

Source: master REQUIREMENTS R-E1/R-E2 (§3 E) and their ACs; M5 in §6;
research §8 item 7; DC-19 comments 12664, 12706, 12810.

## 1. As Is

- Ingest reads each page's `<style data-dc-design-system-vars>` block
  into `Page.ds_vars`, requires all pages of a canvas to agree, and
  prints `tokens were not compared` when there is none. Nothing else
  reads the block.
- The measuring stage collects region boxes, background and border
  colours, blocks, texts and clicks. It collects no text colour and no
  font data, and nothing outside what those checks need.
- The judge writes `fidelity.json` (`schema_version: 3`) with no token
  field. The report and `comment.md` have no token section.
- The sample bundle's token block lists one colour
  (`--surface: #f4f4f4`), no font family and no text style.

## 2. To Be

Every run also answers: *does the live page use only the design
system's colours and fonts?* The measuring stage reads the token block
of each screen's canvas and the styles of the whole live page; the
judge lists every value the tokens do not contain; the report and the
comment show them in one "Token conformance" section. Advisory only.

Data flow: ingest (`ds_vars`) → measuring plan (`tokens_css`) →
`engine/tokens.ts` (Chromium resolves the tokens and reads the app
page's styles) → `<browser>.tokens.json`, a file of its own →
`engine/tokens.py` (the rules) → `fidelity.json` (`tokens`) →
`engine/plain.py` (wording) → report and comment.

### Owner decisions (2026-12-03)

- **D-1** Drift is any colour or font on the live site that is not one
  of the token values (not a design-versus-site comparison per spot).
  Accepted limit: an approved value used in the wrong place is not
  reported.
- **D-2** The whole live page of each measured screen is checked, not
  only the mapped regions.
- **D-3** "Font" means both the family and the text style (family, size,
  weight and line height together).

### Engineering decisions (for owner review at the PR)

- **E-1** The browser resolves both sides. Token values are applied to a
  blank page and read back as computed styles, so `var()`, hex, `hsl()`
  and the rest arrive in the same form as the live page's styles.
  Verified in Chromium 2026-12-03.
- **E-2** Exact match, no tolerance. The map's `delta_e` and
  `layout_px` do not apply: a token check asks "is it a listed value",
  not "is it close".
- **E-3** Token drift is kept apart: it changes no screen verdict,
  convergence status, `findings` count, coverage figure, console line or
  exit code.
- **E-4** Each canvas's screens are checked against that canvas's
  tokens.
- **E-5** One section per run. Each off-list value appears once, with
  the screens using it, instead of repeating under every screen.
- **E-6** `fidelity.json` gains a field and keeps `schema_version: 3`
  (M4c: additions do not bump).
- **E-7** Whether the tokens are current against the design system is
  reported as unknown (R-E1).
- **E-8** Token data has its own measure-folder file. The measurement
  record and its 4 MiB reader limit stay untouched, so token data can
  never cost the report its pictures or its findings.
- **E-9** No way to record an accepted token difference in v1: neither
  R-E1 nor the ticket asks for one. Journey J4 step 3 mentions it;
  flagged for the owner at the PR.

## 3. Requirements

- **F1 Token source.** From a canvas's token block the engine derives,
  by value and never by token name: *colours* (a value the browser
  accepts as a colour, except `transparent`, `currentcolor` and the
  CSS-wide keywords); *text styles* (a value accepted as a `font`
  shorthand, except the system-font keywords; giving family, size,
  weight, line height); *font families* (the first family of every text
  style, plus the first family of every other value that is a legal
  family list and holds a quoted name, a comma or a generic keyword).
  Other values are ignored. The block is applied as a stylesheet's text
  to a blank page at the screen's size and display settings, with
  JavaScript off and every request blocked. A canvas without a block has
  no source.
- **F2 What is read on the live page.** On the app page of every
  measured screen, every visible HTML element, including `html`, `body`
  and content inside inner scrolling areas:
  - text colour (unless fully transparent), font family and text style,
    where the element has its own non-blank text, or is a `textarea`,
    `select`, or an `input` of a type that shows text (every type except
    hidden, checkbox, radio, range, color, file and image);
  - background colour, unless fully transparent;
  - each border side's colour, where the side has a width, a drawn style
    and a colour that is not fully transparent.
  "Fully transparent" is alpha zero in any colour notation. Invisible
  means not rendered, `visibility: hidden`, or opacity 0 on the element
  or an ancestor; a `display: contents` element is visible when its
  parent is, and only its text is read. Also skipped: elements of 1×1 px
  or less, elements wholly left of or above the page (unless a scrolling
  area they sit in is scrolled, which is what moved them), and SVG
  content.
  Reading happens after the screen's pictures are taken and changes
  nothing on the page.
- **F3 Drift rules.** Each screen is judged against its own canvas's
  source. A colour that is not among the source colours is drift. A font
  family (the first of the computed list, unquoted, compared ignoring
  case) that is not among the source families is drift; that element is
  not also reported for its text style. Otherwise a (family, size,
  weight, line height) combination that is not among the source text
  styles is drift.
- **F4 Not compared is stated.** Per screen and per kind (colours, font
  families, text styles) the result is compared, or not compared with
  one of these reasons: `the screen was not measured`; `the design
  export carries no design system tokens`; `the token block gave no
  values`; `the design system lists no colours` (or `no font families`,
  `no text styles`); `the design system lists too many colours to check`
  (or families, text styles); `the design export's token block is too
  large to read`; `the page's styles could not be read`; `the token
  record is unreadable`. None of these is a failure. A kind whose source
  list is over its bound is not compared at all: judging against part of
  a list would report listed values as drift.
- **F5 Contract.** `fidelity.json` gains the top-level `tokens` object
  of section 3.1, placed before `screens`, listed field by field in
  `docs/fidelity-schema.md`. Output is deterministic for identical
  inputs.
- **F6 Report.** `design-report.html` always has a "Token conformance"
  section: what was compared; what was not, why and on how many screens;
  that freshness against the design system is unknown; that these are
  listed apart from the findings; and one plain sentence per drift entry
  in the file. With no drift it says none was found **in what was
  checked**. Anything left out is counted.
- **F7 Comment.** `comment.md` has the same section with the same
  sentences (equal apart from the code-span marks), at most 10 drift lines
  then "and N more in the report". The 10 are taken from each kind in
  turn, so many colours cannot push every font line out. Its room is
  reserved first: screen sections fold, the token section does not.
- **F8 Advisory and robust.** Nothing about tokens changes an exit code,
  a verdict, a status or a count. A script error, an overrun or an
  oversized block while reading a screen is recorded as that screen's
  reason and the screen is still measured. A missing, oversized or
  malformed token file or record is a stated reason, never a crash.
  Every string from the page or the export is untrusted: in the comment
  it sits in a code span (no mention, link or issue reference), in the
  report it is escaped. An empty value is shown as `(empty)` (nothing
  between two backtick fences is no code span). The report accepts only
  the F4 sentences as reasons, each kind once per record, so a tampered
  file cannot swell the comment.
- **F9 Bounds.** Section 3.2. Whatever is dropped is counted and said.
- **F10 Sample run.** The committed sample runs the token stage end to
  end (R-F1 progressive acceptance, comment 12706): colours compared,
  with drift; families and text styles not compared, since the sample
  tokens list none. The sample bundle, its digest and the run's console
  output are unchanged.
- **F11 Project-agnostic.** No rule in engine code depends on a token
  name, colour or font of any project (R-F1).

### 3.1 Data shapes

Plan screen: `tokens_css` (string), present only when the canvas has a
block.

`<browser>.tokens.json`, written with the measurement file:

```
{"schema": 1, "project": "chromium", "screens": [
  {"title": "...", "state": [...]?,
   "status": "read" | "no_source" | "unavailable",
   "reason": "reader_failed" | "block_too_large",
   "source": {"colours": [str], "families": [str],
              "text_styles": [{"family","size","weight","line_height"}],
              "over_limit": [kind]},
   "colours": [{"property": "text"|"background"|"border",
                "value": str, "count": int, "example": str}],
   "texts": [{"family","size","weight","line_height",
              "count": int, "example": str}],
   "values_left_out": int, "elements_left_out": int}]}
```

`source`, `colours`, `texts` and the two counts are present only for
`read`; `reason` only for `unavailable` (a reader error or overrun is
`reader_failed`). `values_left_out` counts distinct page values the
entry bounds dropped; `elements_left_out` counts elements past the walk
bound. `kind` is `colours`, `font_families` or `text_styles`.

How a record becomes an F4 sentence: no record for an unmeasured screen
→ not measured; a measured screen with no usable record → unreadable;
`no_source` → no tokens in the export; `unavailable` → the sentence for
its `reason`; `read` with all three source lists empty → the block gave
no values; `read` with one list empty or over its bound → that kind's
own sentence. "Over its bound" is checked before "empty". Families come
partly from the text styles, so a cut text-style list marks
`font_families` over its bound too.

`example` is `tag`, `tag#id` or `tag.class1.class2` of the first element
in document order.

`fidelity.json` `tokens`:

```
{"freshness": "unknown",
 "compared": {"colours": int, "font_families": int, "text_styles": int},
 "not_compared": [{"title","state"?, "kinds": [str], "reason": str}],
 "drift": [{"kind": "text_colour"|"background_colour"|"border_colour"
                    |"font_family"|"text_style",
            "value": str,                       # not for text_style
            "family","size","weight","line_height",   # text_style only
            "count": int,
            "screens": [{"title","state"?,"count": int,"example": str}],
            "screens_left_out": int}],
 "drift_left_out": int,
 "not_compared_left_out": int,
 "values_left_out": int,
 "elements_left_out": int}
```

- `compared` counts the screens each kind was checked on.
- An entry is one (kind, value) across canvases; a screen is listed
  under it only when its own canvas does not list the value.
- Counts are elements. Per screen the largest figure over the browsers
  is taken; the entry's `count` sums the screens.
- Order: entries by kind (as listed above), then count descending, then
  value (text styles: family, size, weight, line height); screens and
  `not_compared` in map order.
- When entries must be dropped (the entry bound or the byte bound), they
  are chosen by taking from each kind in turn, so no kind vanishes.

### 3.2 Bounds

| Bound | Limit |
| --- | --- |
| token block read | 100,000 characters (larger: "token block is too large to read") |
| source values per list | 500 |
| elements read per page | 20,000 |
| time to read one screen's tokens | 15 s (each screen's run budget grows by the same) |
| one screen's record as JSON | 4,000,000 characters (larger: reader failure) |
| distinct colour entries / text entries per screen | 200 / 200 |
| any value, family, size, weight, line height | 80 characters |
| example | 60 characters |
| token file the judge reads | 16 MiB |
| drift entries in `fidelity.json` | 200 |
| screens named per entry | 10 |
| bytes of the `tokens` object as written | 1 MiB |

The judge measures `tokens` as it will be written (escaped and
indented) and drops drift entries, then `not_compared` records, counting
both, until it fits 1 MiB. The report's read limit for `fidelity.json`
rises from 4 MiB by exactly that 1 MiB, so any run that was readable
without tokens is still readable with them, whatever the project size.
The 1 MiB is the difference between the written file with and without
`tokens`, counting indentation and a two-byte Windows line end. On the
HTML page the token section is likewise left out of the picture budget,
and the page cap rises by the section's own size, bounded by the entry
limit. Limits shared by two modules are pinned equal by a contract test. The
time limit is checked inside the page with `performance.now()` (the
app page's wall clock is frozen) and again from outside.

## 4. Acceptance Criteria

| Req | Accepted when |
| --- | --- |
| F1 | For a block with hex, `rgba()`, `hsl()`, `var()`, a family list, `font` shorthands, a system-font keyword, spacing and an unresolved `var()`, the source holds exactly the colours, families and text styles. A block holding `</STYLE><script>` runs no script; a `url()` in it makes no request. |
| F2 | A fixture page yields the expected colour and text entries with counts and examples, including content in an inner scroller below the fold, an `input type=submit`, a `display: contents` text and an `oklch()` background; hidden-by-ancestor, transparent text, zero-width border, SVG, 1×1 and off-left content is absent; the page's markup is unchanged. |
| F3 | A listed value never drifts; an unlisted colour, family and combination each give one entry; a wrong family gives no text-style entry; family case is ignored; two canvases are each judged by their own source; input order does not change the result. |
| F4 | No token block → all three kinds not compared with the export reason, exit 0 (master R-E1 AC). Colour-only source → colours compared, the other kinds carry their reasons. No measurement → "the screen was not measured". |
| F5 | The contract suite fails if a `tokens` field is renamed, removed or missing from the schema document; two runs on the same inputs write identical bytes. |
| F6 | With a drifting colour the report holds the heading and a drift sentence (master R-E1 AC); without a source it says tokens were not compared; with screens unchecked or values dropped it says so; it never says "Matches the design". |
| F7 | The comment's drift sentences equal the report's; 25 entries show 10 and "and 15 more in the report"; with a very long screen list the body stays under the limit and the token section is whole. |
| F8 | A reader that throws or overruns (also under the frozen clock) leaves the screen measured, with the reason. A garbage, oversized or missing token file gives exit 0 and stated reasons; verdicts and `findings` are the same with and without token drift. A family of `@team http://x.test #1 <img>` is inert in both outputs. |
| F9 | 250 distinct colours → 200 entries and 50 counted; 250 distinct drifts → 200 entries, `drift_left_out` 50, said in the report; many colour drifts and one font drift still show the font in the comment; a source list over its bound makes that kind not compared; maximum non-ASCII token data keeps `tokens` within 1 MiB, and with a `fidelity.json` already near 4 MiB the run still gives exit 0 and a readable report; a comment under the limit; shared limits are pinned equal; a run near the page cap keeps the same pictures with and without token drift. |
| F10 | The engine run on the sample writes a `fidelity.json` whose colours are compared with at least one drift entry and whose families are not compared; the pinned digest and console lines still hold. |
| F11 | The project-agnostic contract passes; the rule tests use token names no design system uses. |

## 5. Testing Plan

Lowest layer that can prove each claim; tests first, each watched red.

| Layer | Suite | Proves |
| --- | --- | --- |
| L1 | `tests/unit/test_engine_tokens.py` (new; hypothesis for F3's listed-never-drifts and order-independence) | F3, F4, F8 (bad records), F9 (judge side) |
| L1 | `test_engine_judge.py`, `test_engine_measure.py`, `test_engine_plain.py`, `test_engine_report.py` | F5 wiring, E-3, plan `tokens_css`, stale file cleanup, F6, F7, F8 (escaping) |
| L2 | `test_fidelity_json_contract.py`, `test_engine_measure_contract.py`, CI and project-agnostic contracts | F5, shared limits, F11, new suite registered |
| L3 | `engine/tokens.spec.ts` (Chromium), `engine/driver.spec.ts` | F1, F2, file writing, F8 (reader failure) |
| L4 | `test_the_engine_command_reproduces_the_pinned_sample_result` in `test_design_compare_workflow_contract.py` (needs Node) | F10 |

`tokens.spec.ts` must be added to `engine/playwright.config.ts`
(`testMatch`) and, with `tokens.ts`, to `engine/tsconfig.json`.

Hand mutation checks, each must turn a named test red: report a listed
colour as drift; drop the family-before-style rule; let drift add to
`findings`; stop quoting a family name; count a hidden element.

Known gap: CI's Python job has no browser, so the L3 and L4 cases run
locally until DC-22. The workflow dry run executes the stage on Linux
but asserts nothing about its result.

## 6. Implementation Plan

1. Paperwork: this file, design section "M5", step file. Test: design
   review; step index script exits 0.
2. `engine/tokens.ts`: resolve the source, read page styles. Test:
   `tokens.spec.ts` first.
3. Plan `tokens_css`; the driver writes `<browser>.tokens.json`; the
   stage clears old ones. Test: `test_engine_measure.py`,
   `driver.spec.ts`.
4. `engine/tokens.py`: reading and rules. Test: `test_engine_tokens.py`.
5. Judge writes `tokens` (called beside the screen judging, never inside
   it); schema document. Test: judge unit and fidelity contract suites.
6. `plain.py` sentences and the report section. Test: plain and report
   suites.
7. Comment section. Test: report suite.
8. Sample run, CI registration, journey J4 wording (steps 1 and 2: no
   `tokens.json`, no "copy is behind" warning in v1). Test: contract
   suites, full local run.

## 7. Limits (stated, not hidden)

- Not read: SVG fill and stroke, gradients and images, shadows,
  `::before`/`::after` and placeholder text, shadow DOM, frames,
  outlines. Content clipped inside a collapsed area may still be read.
- Browser defaults on unstyled elements count as drift (D-1), and so do
  third-party widgets, on every run (E-9).
- Only `:root` values that apply on a blank page are seen: themes behind
  a class or attribute are not, so a themed page shows drift.
- A single unquoted family name with no comma is not recognised as a
  family unless a text style uses it. Build tools that rename fonts make
  those fonts drift.
- A colour written in another colour space than its token reads as
  different.
- Token sizes in `rem`, `em` or `%` resolve at the browser's default
  root size.
- A looping animation or a late transition is read as it happens to be.
- Browser default styles can differ between operating systems.
- Only measured screens are checked; unmarked screens are not visited.
