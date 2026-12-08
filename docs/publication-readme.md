# design-compare

**Compare a live web page against a Claude Design export and report
where they differ.**

The tool measures named regions on both the design and the real page,
then judges each region: position, size, background colour, border
colour, item count, visible text, and where clicks lead. Every verdict
is **advisory** — a difference is a finding in a report, never a failed
build. Only a broken pipeline (design does not render, required font
missing, an outside request was made, a selector stopped matching) fails
the run.

---

## How it works

```
Claude Design export (*.dc.html)       the real page (any site)
        │                                      │
        ▼                                      ▼
engine/render.ts                       Playwright
  renders the design offline:          measures the same regions
  answers CDN requests from disk,              │
  aborts every other request                   │
        │                                      │
        └──────────────┬───────────────────────┘
                       ▼
              engine/measure.ts
        region boxes, colours, texts, clicks
                       ▼
              engine/judge.py
        reads map.json  →  fidelity.json + comment.md
```

A project has one config file (`design-compare.json`) and one map
(`map.json`). The map lists each screen, its route, its design page, and
per-region selectors on both sides. That is the entire per-project
surface; the engine is project-agnostic.

**The engine runs as a reusable GitHub Actions workflow.** A project's
CI calls it with the pinned engine commit SHA and the config file; the
workflow uploads `fidelity.json` and `comment.md` as a correlation
artifact; the receiver reads those artifacts and posts the bot comment
on the pull request.

---

## Key properties

- **The map is the contract.** `map.json` names every screen and every
  region. A design selector that stops matching fails the run as a
  *stale map*, never silently passes.
- **Measuring and judging are split.** The Playwright spec only
  measures; the Python judge never opens a browser. Each is testable in
  isolation.
- **The design renders offline.** The renderer answers CDN requests
  (React/ReactDOM, Google Fonts) from disk and aborts everything else,
  so a design refresh cannot quietly add a network dependency.
- **One wording, two readers.** The HTML report and the GitHub PR
  comment both draw their sentences from the plain-language layer, so
  they cannot disagree.
- **Byte-stable output.** `fidelity.json` is byte-identical across
  platforms for the same run, so a CI cache check is reliable.

---

## Folder layout

| Folder / file | Role |
|---|---|
| `engine/` | The measuring spec (`measure.ts`), renderer (`render.ts`), collector (`collector.spec.ts`), judge (`judge.py`), plain layer (`plain.py`), report builder (`report.py`), and config/run scripts |
| `engine/samples/` | A minimal two-screen sample project (synthetic export + map + config) |
| `app/` | The receiver service (Cloud Run): webhook handler, dispatch, and PR-comment poster |
| `app/templates/` | The reusable workflow and the caller template a project adopts |
| `.github/workflows/ci.yml` | Engine CI: unit + contract + campaign tests |
| `.github/workflows/design-compare.yml` | The reusable measuring workflow |
| `tests/` | Unit tests, L2 contract tests, and the L4 campaign suite |
| `docs/` | Design narrative (`SYSTEM_DESIGN-design-compare.md`), schema reference, dev-test plan and results |

---

## Running the sample project

```sh
# Prerequisites: Python ≥ 3.12, Node 22+, Playwright browsers
npm --prefix engine install
npx --prefix engine playwright install chromium --with-deps

python engine/run.py \
    --project engine/samples \
    --out /tmp/sample-run
```

The sample measures two synthetic screens and writes `fidelity.json`
(zero findings, no errors) to `/tmp/sample-run`.

---

## Running the tests

```sh
pip install pytest hypothesis
py.test tests/unit/ tests/campaign/ -x
```

The integration and contract suites require additional setup (see
`docs/SYSTEM_DESIGN-design-compare.md`). The campaign suite
(`tests/campaign/`) runs the full engine and requires
`DC_REQUIRE_TOOLCHAIN=1`.

---

## Configuration

A project needs two files at its root:

**`design-compare.json`** — runtime config:

```json
{
  "app_origin": "http://127.0.0.1:3000",
  "app_start_command": "npm start",
  "design_file": "path/to/design.dc.html"
}
```

**`map.json`** — screen map (one entry per screen to compare):

```json
{
  "screens": [
    {
      "title": "Home",
      "route": "/",
      "design_page": "Home",
      "regions": [
        {
          "label": "Hero",
          "app": "#hero",
          "design": "h1",
          "marked": true
        }
      ]
    }
  ]
}
```

Full map schema: `docs/SYSTEM_DESIGN-design-compare.md`.

---

## Reusable workflow (GitHub Actions)

Add to your project's CI:

```yaml
jobs:
  design-compare:
    uses: <engine-repo>/.github/workflows/design-compare.yml@<sha>
    with:
      design_compare_config: path/to/design-compare.json
```

The receiver (`app/`) posts the result as a bot comment on the pull
request. No secret is stored in your repository (R-H5).
