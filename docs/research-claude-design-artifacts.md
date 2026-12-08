# Research report: Claude Design deprecation and the design artifact format

Prepared 2026-11-24 in worktree `dave`. Research task: how the deprecation of
standalone Claude Design impacted the format of design artifacts, and what that
means for building a tool that converges Claude design artifacts with the
implemented web site.

Decisions recorded from the owner on 2026-11-24 (this report follows them):

1. The report lives in `docs/` (this file).
2. The tool's goal is **(a)** extending the design-compare approach (render the
   design, measure named regions, judge against the implemented site, advisory
   report) **and** (b) token-level conformance against the design system.
3. The tool supports the **new artifact format only** — no old-format support.
4. The Orrial designs **keep being refreshed in Claude** — fresh exports in the
   new format are expected, and the tool must consume them.

Where a rationale was not given, none is invented: decisions 3 and 4 are
recorded as owner choices of 2026-11-24.

---

## 1. TL;DR

- Standalone Claude Design (claude.ai/design) **closed to new work and closes
  for good on 2026-12-14** ([support article, 2026-10-23](https://support.claude.com/en/articles/17440474-move-from-standalone-claude-design-to-claude)).
  Designs now live in Claude **as artifacts**. This repo's design source (the
  Orrial project "UI mockups request") was already moved to claude.ai on
  2026-11-05, per `docs/SYSTEM_DESIGN-design-compare.md` — the migration
  happened upstream of this repo before this tool was extracted.
- The **page authoring format survives almost intact**: an exported page is
  still one `.dc.html` with `<x-dc>`, `<helmet>`, `<sc-for>`/`<sc-if>`, inline
  styles, no ids/classes, and a `<script type="text/x-dc" data-dc-script>`
  block with `class Component extends DCLogic`. The committed exports in
  `design/console/` already use this exact authoring model. **The structural
  selectors and the measure/judge split of design-compare survive unchanged.**
- What changed is the **delivery model**: from "one page + committed
  `support.js` that fetches React/ReactDOM/Babel from unpkg.com" to
  "a `canvas.json` index plus one `.dc.html` per artboard, the runtime
  injected by the host, assets as `/_blob/<id>` uploads, and **no network**
  except Google Fonts". The offline renderer's unpkg/integrity machinery
  targets a contract that no longer exists in new exports.
- Design systems become a **separate, machine-readable artifact**
  (`tokens.json`, `tokens.css`, component bundles) — the file source the
  token-conformance half of the new tool needs. *(For the owner's
  bundled export, v1's actual token source is the inline
  `data-dc-design-system-vars` block on each page — §8 item 7.)*

## 2. The deprecation: what happens and when

Source of record: ["Move from standalone Claude Design to Claude"](https://support.claude.com/en/articles/17440474-move-from-standalone-claude-design-to-claude)
(published 2026-10-23).

| Date | Event |
| --- | --- |
| Until **2026-12-14** | Standalone site usable; projects and design systems move to Claude; "Move everything" for org owners; bulk download (zip, files only) rolling out. |
| **2026-12-14** | Standalone site closes: everything read-only, no new projects, public project links stop working. |
| Some time after | Originals deleted per Anthropic's data-retention practices. |

Key mechanics that matter to tooling:

- **New designs, design systems and slide decks in Claude are artifacts**
  (multi-file pages at `claude.ai/artifact/` URLs). "Claude Design in Claude
  depends on artifacts": if artifacts are off for an organization, no designs
  and no moves. Zero-data-retention organizations cannot enable artifacts, so
  they cannot move at all — download is their only path.
- **A moved design system keeps its files as they were** and is not directly
  editable on its page; changes go through Claude. Design systems appear in
  Claude's design-system menu and can be set as organization default.
- **Chats and comments never move**; they stay in the standalone copy until it
  closes and are then deleted. Public links die at closure. Sharing carries
  over only where Claude supports it.
- **Bulk download** gives a `.zip` of every project's *files* (no chats or
  comments), free, not counted against usage limits.
- Owners of moved artifacts get programmatic access paths (this environment
  exposes a design-sync integration whose docs record that a moved design
  system surfaces a `movedTo` artifact URL and that claude.ai normalizes some
  file names on storage — e.g. drops `#`/`?`, flattens curly quotes — so
  tooling must compare against *stored* names, not disk names).

Relevance to this repo: `docs/SYSTEM_DESIGN-design-compare.md` records the
export source as the Claude Design project "UI mockups request" (version
`1795103716-2808`), "**moved to claude.ai on 2026-11-05**". The three
committed files in `design/console/` are therefore a snapshot of the old
world, and every future export/refresh comes out of the artifact pipeline.

## 3. The old format, as committed in this repo

Evidence: `design/console/console.dc.html` (81,321 B), `login.dc.html`
(26,714 B), `support.js` (71,061 B ≈ 69 KiB), `e2e/helpers/design_render.ts`,
and `docs/SYSTEM_DESIGN-design-compare.md` L40–134.

A page export is **exactly three files**: the page `.dc.html`, plus the shared
runtime `support.js` loaded by a relative path (`<script
src="./support.js"></script>` in `<head>`). Nothing else is exported; the
owner declined the alternative "standalone bundled" single-file export
(~400 KB, self-contained) on 2026-11-07 in favour of the *editable page*
export — an agent could refresh it straight from the Claude Design project,
and a change is a readable diff.

Page anatomy:

- Body is wrapped in `<x-dc>`; global styles and font links sit in a
  `<helmet data-dc-atomics>` element (Google Fonts `css2` link for
  Schibsted Grotesk 400/500/600 + IBM Plex Mono 400/500, base CSS).
- All styling is **inline `style="…"`**; the markup has **no ids or classes**
  — which is why the comparison map uses structural selectors.
- Control-flow directives: `<sc-for list="{{ … }}" as="item"
  hint-placeholder-count="6">`, `<sc-if value="{{ … }}"
  hint-placeholder-val="{{ … }}">`; behavioural attributes like
  `onClick="{{ item.go }}"`, `style-hover="…"`, `key="{{ stateId }}"`,
  `onChange="{{ setState }}"`.
- One file carries **a whole page's screens behind a state switcher**
  (`console.dc.html` renders every `/console` screen, switched by a `<select>`
  bound to `{{ stateId }}`).
- Behaviour lives in a `<script type="text/x-dc" data-dc-script
  data-props='{…}'>` block: `class Component extends DCLogic` with
  `renderVals()` returning the `{{ … }}` values; `data-props` declares
  editor-tweakable knobs (enum/boolean editors with sections).

The runtime (`support.js`) is generated code — its header reads "GENERATED
from dc-runtime/src/*.ts — do not edit. Rebuild with `cd dc-runtime && bun run
build`" — committed unchanged and replaced whole on refresh. It parses the
page's own markup (`script[data-dc-script]`, `data-props`) and **fetches
React 18.3.1, ReactDOM 18.3.1 and @babel/standalone 7.29.0 from
`unpkg.com`**, each with a Subresource-Integrity hash. This is the fact the
whole offline renderer is built around.

Also recorded in the old world: the standalone design system carried a
`design-system.json` (it contains the owner's given name, which is why this
repo's export allow-list refuses it and pins the folder to exactly the three
files).

## 4. The new format: the Design artifact

Evidence tiers: (1) official — the support article and the
[artifacts help-center article](https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them);
(2) first-hand — the committed exports above and this session's own Claude
integration documentation for the Design artifact type; (3) a strong
secondary source — the [open-source Design Canvas
implementation](https://augmentclaude.com/s/design-jimliu) (Apache-2.0,
imported 2026-11-21), whose file contract matches both (1) and the committed
exports in every observed detail; (4) a hands-on write-up from November 2026
([coSlash](https://coslash.io/write-agent-handoff)). Tier-3/4 details are
marked *to verify* in §8 where they shape the tool's ingestion contract.

### 4.1 Where designs live

A design is now an **artifact**: a folder of files behind a `claude.ai/artifact/`
URL. The layout is `project/canvas.json` (the index) plus **one `.dc.html`
file per artboard** under `project/`. The index places each artboard on an
infinite canvas — a frame rectangle (`x`, `y`, `w`, `h` in CSS px), optional
`title`, page membership, `expand: "fill"` for full pages, `is_interactive`
for working controls, `print`/`paper` for PDF exports — plus an `order` list
(back-to-front = reading order, first artboard conventionally
`Main.dc.html`), up to 40 named pages, sticky notes/titles, and installed
design-system records. The index stays under 1 MiB; a canvas holds up to 512
files / 256 MB; artifact files are capped around 20 MB (2 MB for SVG).

### 4.2 The artboard file: what stayed the same

The artboard is the same authoring model as the committed exports:

- Same skeleton: `<head>` with `<meta charset>` and the literal line
  `<script src="./support.js"></script>`, `<body>` wrapping everything in
  `<x-dc>`, page basics in `<helmet>` (font link, `@font-face`, `body{margin:0}`,
  link colours), inline styles, fixed root for device/print artboards and
  fluid root for pages.
- Same directives and script block: `<sc-for>`, `<sc-if>`, `<dc-import>`,
  `{{ hole }}` interpolation, `<script type="text/x-dc" data-dc-script
  data-props='{…}'>` with `class Component extends DCLogic` / `renderVals()`.
- Same accessibility-and-markup conventions: real `<button>`/`<a>`/`<input>`
  elements, inline stroke SVG icons, no `<iframe>`/`<object>`/`<embed>`.

### 4.3 What changed

1. **The runtime is host-provided.** The `<script src="./support.js">` head
   line is kept *exactly* as a slot, but the editor/host puts its runtime
   there — authors "never write a `support.js`". There is no 69 KB runtime
   file to commit, and no npm/unpkg version story for the author.
2. **No network except Google Fonts and host uploads.** Every asset file
   (images, fonts, css, js, json) becomes an **upload** served at
   `/_blob/<id>` (same bytes → same URL); `data:` URIs are forbidden.
   The old exports' unpkg dependency is impossible in the new format.
3. **`{{ }}` holes are lookups only, never expressions** — computed values
   belong in `renderVals()` (the committed exports already follow this).
4. **Multi-artboard replaces the one-file state switcher.** A screen is its
   own `.dc.html` artboard; navigation between artboards is plain
   `<a href="Other.dc.html">` links that cannot pass state or hashes; each
   artboard keeps its own state; interactive artboards get Play controls.
   Per-artboard preview size is declared in a `$preview` prop.
5. **Design systems are a separate artifact type** (§4.4) and are *installed*
   into a canvas as a copy under `project/ds/<folder>/` with a record in
   `canvas.json` (`{title, namespace, artifact, version, copiedAt}`); a
   `ds-sync` command compares the copy byte-for-byte against the source.
   The old per-project `design-system.json` is gone.
6. **Getting files out.** From an artifact's Share → Export: **HTML — the
   whole canvas** produces one zip with every artboard, the project's files
   and uploads, **the runtime each folder needs**, an index and a README
   (unzip into one folder and open per the README); single-artboard or
   all-artboards HTML for Figma capture; PNG at chosen widths (1×/2×); PDF
   (letter/A4, paginated); standalone HTML; and the help center lists
   `.zip`/PDF/PowerPoint/standalone-HTML as the design export set. The
   standalone site additionally had project-level "download all" as zip.

### 4.4 Design systems as artifacts

A design-system artifact is a folder with `project/README.md` (the
integration contract), `project/tokens.json` (named by the README when
present), and files such as `tokens.css`,
`components/bundle.css`, `components/bundle.js`. Preview cards are indexed
from a first-line `<!-- @dsCard group="…" -->` comment in each preview HTML,
compiled into a `_ds_manifest.json`. Consumers (a canvas, or a codebase via
sync tooling) mount the system's *real* components and tokens rather than
recreating them. This is the machine-readable token source for the
conformance half of the new tool — the analogue of `design/orrial/tokens.json`
in the old repo. *(Superseded for v1 by §8 item 7: the bundled export
carries no ds copy — the inline ds-vars block is the token source.)*

## 5. Old vs new, side by side

| Aspect | Old (standalone export; `design/console/`) | New (Design artifact) |
| --- | --- | --- |
| Unit of export | One `.dc.html` per page + shared `support.js` (3 files total) | `project/canvas.json` + one `.dc.html` per artboard (+ uploads) |
| Runtime | `support.js` committed (69 KB), fetches React 18.3.1 / ReactDOM 18.3.1 / Babel 7.29.0 from unpkg with integrity hashes | No runtime file; host injects it into the `./support.js` head slot; export zips bundle a runtime |
| Network at render time | unpkg.com + Google Fonts | Google Fonts `css2` + `/_blob/<id>` uploads only; no `data:` URIs |
| Screens | One file, state switcher (`{{ stateId }}` select) | One artboard per screen; `<a href="X.dc.html">` links; per-artboard state |
| Interpolation | `{{ … }}` (values computed in `renderVals()`) | `{{ hole }}` dotted lookups only; `data-props` tweaks *(letter superseded by the probe / PR #5: identifier paths incl. single-segment, constants only inside `hint-placeholder-*` — see master §3.A R-A4 as amended)* |
| Design system | Per-project `design-system.json` (refused by this repo's allow-list) | Separate artifact: `tokens.json`, `tokens.css`, component bundles, `@dsCard` cards; installed as a copy under `project/ds/` |
| Refresh path | Re-fetch the 3 files from the Claude Design project (sha256-pinned) | Re-export from the artifact (zip / files); stored file names may be normalized by claude.ai |
| Authoring conventions | Inline styles, no ids/classes, `sc-for`/`sc-if`, `DCLogic` | Same |

## 6. Impact on this repo, component by component

**Survives unchanged.** The measurement and judgement architecture:
structural selectors (markup still has no ids/classes), computed-style
colour capture, box geometry, CIEDE2000 tolerances, the "TypeScript measures,
Python judges" split, the plain-language layer, the advisory-only verdicts,
and the offline-rendering *principle* (answer every outside request from
disk; fail loudly on anything unexpected).

**Must change.**

1. `e2e/helpers/design_render.ts` — its core contract is the old runtime: it
   serves `./support.js` from `design/console/` and answers exactly three
   unpkg URLs (react@18.3.1, react-dom@18.3.1, @babel/standalone@7.29.0,
   integrity-checked against `support.js`'s pins) plus the Google Fonts
   request, aborting everything else. New exports never touch unpkg. The
   renderer must instead answer whatever a new-format export references:
   the bundled runtime file, `/_blob/<id>` asset URLs, `ds/<folder>/…`
   design-system links, and Google Fonts (the recorded bundled export
   produces none of the `ds/` links and serves its runtime and assets as
   embedded blobs — §8 item 7) (the font-substitution path —
   serving the portal's own `@font-face` files — still applies and is still
   needed, since the helmet still asks Google Fonts).
2. `e2e/design_compare/screens.json` (map schema 1) — it addresses design
   screens as *one file + a state* (`console.dc.html` + state switcher
   `prepare`). New exports present a screen as its own artboard file. The
   map needs a schema bump: design side becomes a file path in the exported
   tree (plus, where one artboard still carries multiple states, a state
   dimension).
3. `e2e/package.json` runtime pins and the render contract test that pins
   the URL ↔ font-family pairing — the npm/unpkg pins become obsolete; the
   contract becomes "the export's referenced files are the ones we serve".
4. The export contract expectations (exact three-file list; "each page names
   no source except `./support.js`") — a new export's file list is
   canvas.json + artboards + uploads + runtime + index + README, and pages
   legitimately reference uploads and design-system links. The allow-list
   that refused `design-system.json` needs a new shape (a design-system
   export is now *expected*, and is the token source).
5. The refresh pipeline — "re-fetch all three files together, check recorded
   sha256s" was a standalone-site workflow. The new refresh is a re-export
   from the artifact; the tool keeps the sha256 discipline on the exported
   files (owner decision 2026-11-24, §8), with the pinned set scoped down to
   `canvas.json` + artboards if cosmetic churn shows up between exports.

**New capability this unlocks.** Token-level conformance (owner decision 2b):
the design-system artifact ships `tokens.json`/`tokens.css`, a stable,
machine-readable counterpart for checking the implemented site's tokens —
the role `design/orrial/tokens.json` played in the old repo, now coming from
the same source as the page designs instead of a hand-maintained copy.

**Standalone Claude Design as a system ceases to exist 2026-12-14**; the
committed `design/console/` files keep rendering under the current renderer
indefinitely (they are frozen files), but per owner decision 3 the tool
targets the new format only, and per decision 4 fresh exports are expected —
so the committed snapshots should be replaced by a first new-format export
during the tool's first milestone, not kept as a running path.

## 7. Direction for the convergence tool (not yet a design)

Following the owner's decisions — extend design-compare **and** add
token-level conformance, new format only, fresh exports — the shape that
falls out of this research:

```
design-system export (v1: the inline ds-vars block, §8 item 7)
        │                                design artifact export (zip)
        ▼                                        ▼
  token checks                        e2e/helpers/design_render.ts (v2)
  (implemented site's                    renders the canvas offline:
   stylesheets/computed                  answers the bundled runtime,
   tokens vs design tokens)              /_blob assets, ds/ links and
        │                                Google Fonts from disk
        │                                        ▼
        │                          e2e/tests/design_compare.spec.ts
        │                            measures named regions of BOTH sides
        │                                        ▼
        └──────────────►  judge + plain-language layer  ◄────── (unchanged role)
                          → fidelity findings (advisory)
                          → token-conformance findings (advisory)
                          → design-report.html + PR comment section
```

Deliberately kept from the existing subsystem: the map is the contract
(selectors, tolerances, per-region switch-offs, owner `marked` flags, stale
selector = pipeline failure, never a finding); advisory-only verdicts; one
wording layer for the report and the PR comment; offline rendering with
loud failures on unexpected requests. This report does not pick the
ingestion mechanics (zip watcher vs. checked-in export folder) — that is a
design decision for the next step, informed by §8.

## 8. §8 questions — asked and resolved (2026-11-24)

All six were put to the owner on 2026-11-24; item 7 records a later
hands-on verification (2026-11-25). Outcomes:

1. **The export layout — inspected 2026-11-25** ("Orrial console screens.html",
   5.4 MB single file). *(Parts of this item are superseded by item 7,
   verified 2026-11-25: the `ext_resources` entries are provenance
   mappings, not a network list; the token source is inline per page;
   and the "3 JS ≈197 KB DC runtime" is actually DC runtime 55 KB +
   react 11 KB + react-dom 132 KB — read item 7 for the settled facts.)* The owner's export is the **bundled single-file
   export**, not the whole-canvas zip: an outer gallery shell (a
   `__bundler/template` viewer, a `page_order` list, and a `manifest` of
   **31 pages**, each UUID-keyed as gzip+base64 full HTML) where **each
   page is itself a nested bundle** — its own template (the real DC markup:
   `<x-dc>`, `<helmet>`, `sc-for`/`sc-if`, `data-dc-script`/`DCLogic`,
   `data-props` — intact, no ids/classes), a nested manifest embedding the
   DC runtime (3 JS files, ≈197 KB) and the Schibsted Grotesk woff2, and an
   `ext_resources` list still fetched from the network: **react@18.3.1 and
   react-dom@18.3.1 from cdn.jsdelivr.net** (unpkg → jsdelivr switch) and
   the IBM Plex Mono woff2 files from fonts.gstatic.com. The boot script
   reassembles each page into an iframe via postMessage and injects the
   `window.__resources` seam. Stable per-screen titles ("Orrial Console —
   Overview", "— quota reached", …, "Orrial — Sign-in — signed out") give
   31 map-addressable screens covering every old design screen and state.
   *Ingestion consequence*: unpack at ingest (template + embedded files →
   per-page offline trees; deterministic, sha256-pinnable), and the offline
   renderer answers the pages' requests from disk (superseded by item 7:
   embedded-blob ids + fonts.gstatic.com URLs — the original jsdelivr
   reading was a misread of the provenance mappings). **The bundled single-file export is the ingestion contract**
   (owner decision 2026-11-25 — "for the time being"): one checked-in
   file, fully decoded, deterministic under UUID normalization. The
   whole-canvas zip variant is deliberately left unexamined; it is
   revisited only if a need appears (e.g. per-artboard files wanted
   directly).
2. **Byte stability of re-exports — settled 2026-11-25** by diffing two
   exports of the unchanged canvas ("Orrial console screens.html" vs
   "… screens 1.html"): the raw file **always differs** — every export
   regenerates all UUIDs (page keys, nested resource ids; outer template,
   page order and all 31 pages carry fresh ids). But after masking UUIDs,
   the export is **fully deterministic**: all 31 pages' markup byte-identical
   (31/31 masked, 0/31 raw), nested resources (DC runtime JS ×3, Schibsted
   woff2) content-identical, `ext_resources` identical, outer gallery
   template identical; gzip output itself is deterministic (no MTIME noise).
   *Consequence for the pinning decision*: sha256 pinning applies to the
   **normalized unpack** — the per-page decoded markup with UUIDs masked,
   plus the nested resources' content hashes: a small "design digest"
   written at each refresh. A re-export whose digest matches is unchanged;
   any digest difference is a real design change, flagged for review. The
   raw bundled file cannot be pinned itself. (Prototype: `scratch/
   diff_exports2.py`.)
3. **Moved-project exports** — resolved: the moved Orrial project **opens in
   Claude as a design canvas**, so exports come straight from it; no
   re-authoring of the screens is required.
4. **Old-expression compatibility** — resolved by repo inspection: every
   `{{ }}` hole in both committed pages is a dotted lookup (the only
   operator-bearing matches are error-message strings inside `support.js`),
   so the old exports already comply with the lookups-only rule. Decision:
   the tool **enforces the rule at ingest** — a non-lookup hole fails the
   run naming the file and hole, same philosophy as the stale-selector rule
   (constants `true`/`false` inside `hint-placeholder-*` attributes are
   allowed — the committed exports use them).
5. **Design-system availability for Orrial** — *(delivery superseded by
   item 7, owner decision 2026-11-25: the bundled export carries no
   `project/ds/` copy — the tokens arrive inline per page; v1 therefore
   reads the inline block and never checks staleness, and uml_tool's own
   weekly tokens job — a separate repo's mechanism — is unaffected)* — decision: the owner maintains
   an **Orrial design-system artifact in Claude** as the token source. The
   tool reads tokens from the canvas's installed design-system copy in the
   export (`project/ds/<folder>/`) and reports when that copy is behind the
   design system's source — replacing uml_tool's weekly tokens staleness
   job with an in-run check.
6. **Claude.ai file-name normalization** — moot by decision: the tool is
   **exports-only** (checked-in export zips, fully offline pipeline, no
   claude.ai API dependency), so stored-name normalization never enters the
   pipeline.
7. **R-E2 — token source and integrity attributes in the bundled export
   (DC-18, verified by hand 2026-11-25 on both recorded exports; all
   31 pages of each).** This settles the two format facts M5 depends on.

   **(a) Token source — present, but inline, not as files.** No
   `tokens.json`/`tokens.css`, no `project/ds/` container, no
   `_ds_manifest`, no design-system records anywhere in the bundle (the
   `project/ds/` container belongs to the canvas/zip layout only, as the
   2026-11-25 file inspection assumed). Instead **every one of the 31
   pages embeds one identical `<style data-dc-design-system-vars>`
   block** in its head: `@layer{:root{…}}` with **93 CSS custom
   properties, byte-identical across all 31 pages** (sha256-12
   `4469aa8ec270`; 2,433 chars). Contents cover R-E1's v1 scope fully:
   ~52 colours (surfaces, lines, the ink scale, brass/sage/amber/rust
   accents, banners, charts, marks), spacing (`--space-2…28`), radii
   (`--radius-*`), layout widths (`--layout-*`), font families
   (`--font-sans` Schibsted Grotesk, `--font-mono` IBM Plex Mono,
   `--font-serif` Newsreader) and a 19-entry typography scale
   (`--text-*` weight/size/line-height/family shorthands). The bundle
   carries **no design-system metadata** (version, namespace,
   `copiedAt`, staleness), so freshness of this copy against the
   design-system source artifact is not verifiable from the bundle
   alone.

   **(b) Integrity attributes — none exist that a renderer must
   preserve.** Every page's script tags are bare (`<script
   src="<uuid>">` — no `integrity`, no `crossorigin`; the only
   `crossorigin` in markup is the `fonts.gstatic.com` preconnect link).
   The `sha384-` SRI hashes and the three jsdelivr URLs (react@18.3.1,
   react-dom@18.3.1, @babel/standalone@7.29.0) exist **only inside the
   embedded DC runtime JS**, in a dormant network-fallback loader that
   applies `integrity` + `crossOrigin="anonymous"` when it actually
   fetches from the network; the outer shell actively *strips*
   integrity/crossorigin for same-origin and blob resources.

   **Corrections to item 1's recording** (this inspection supersedes
   them): the per-page `ext_resources` entries are **URL→embedded-blob
   provenance mappings, not a network list** — each maps a jsdelivr URL
   to the UUID of a blob *embedded in that page's nested manifest*
   (react + react-dom on every page, 62 mappings total; the uuid keys
   match the manifest keys, so the render-time React bytes are in the
   bundle, not on the CDN). And the "3 JS files (DC runtime ≈197 KB)"
   are actually **DC runtime 55 KB + react 11 KB + react-dom 132 KB**.
   Observed render-time network dependency: **fonts.gstatic.com only**
   (IBM Plex Mono woff2 ×12 in the inline `@font-face` set; Schibsted
   Grotesk is embedded as a woff2 blob, its gstatic URL also present in
   the faces). `@babel/standalone` is neither embedded nor mapped — a
   fallback constant only — an open observation for R-B1's renderer, not
   a fact this decision rests on.

   **Decision (owner, 2026-11-25):** the inline `ds-vars` block is the
   **v1 token source** for M5 — token checks read it from the normalized
   unpack; staleness against the design-system source is reported as
   *unknown* in v1 (R-E1's "when known" clause); the whole-canvas zip
   variant stays unexamined. The pages' ds-vars blocks are compared at
   ingest; any disagreement between pages is a loud ingest failure
   naming the pages (R-A4's philosophy — default chosen 2026-11-25,
   owner may override in review). Consequence for R-B1: pages carry **no
   integrity attributes to preserve**, and the renderer answers
   react/react-dom from the bundle's embedded blobs rather than CDN
   pins. (Probe scripts from the verification session are throwaway,
   `.claude/tmp/`, not committed; the facts above were re-derived on
   both exports.)

## 9. Sources

- [Move from standalone Claude Design to Claude — Claude Help Center](https://support.claude.com/en/articles/17440474-move-from-standalone-claude-design-to-claude) (2026-10-23) — the deprecation of record.
- [What are artifacts and how do I use them? — Claude Help Center](https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them) — artifact types, design export set and file limits.
- [Design Canvas (open implementation of the Design type) — AugmentClaude/JimLiu](https://augmentclaude.com/s/design-jimliu) (imported 2026-11-21) — the detailed `.dc.html`/`canvas.json` format contract.
- [How to write a handoff.md for your next coding agent — coSlash](https://coslash.io/write-agent-handoff) (Nov 2026) — hands-on account of a design-canvas artifact: `canvas.json` v3, `x-dc`/`helmet`/`DCLogic`, `.dc.html` links, publish/share flow.
- [How to share a Claude Design outside your workspace — stacktr.ee](https://stacktr.ee/share-claude-designs) (Nov 2026) — Export → standalone HTML / zip flows.
- [How to Download and Export Claude Artifacts for Sharing — hummingdeck](https://hummingdeck.com/blog/export-claude-artifacts) (Oct 2026) — artifact Export → HTML flow referencing `.dc.html`.
- [Deploy Your Claude Artifacts or Design to Netlify](https://www.netlify.com/knowledge-base/deploy-your-claude-artifacts-to-netlify) (Jul 2026) — artifact download button.
- Repo evidence: `design/console/*` (the old export), `e2e/helpers/design_render.ts` (the unpkg/integrity contract), `docs/SYSTEM_DESIGN-design-compare.md` L40–134 (owner decisions, refresh and export rules, the 2026-11-05 move to claude.ai).
