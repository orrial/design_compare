# Design comparison — SYSTEM_DESIGN excerpt

Excerpted from the uml_tool repository's `.system_design/SYSTEM_DESIGN.md`
(commit a0848e1, 2026-11-24, worktree carol), lines 15005-16180.

This is the authoritative design narrative for the design-comparison
subsystem: the Claude Design page exports (KAN-226), the comparison itself
(KAN-227), the readable report (KAN-278), screens with real pages (KAN-280),
the difference view (KAN-281), uncovered blocks (KAN-282), item counts
(KAN-283), one-sided texts (KAN-284), where clicks lead (KAN-279), and
whole-page coverage (KAN-332). Everything above line 15005 and below 16180 in
the original belongs to other subsystems; the full original is in
`reference/SYSTEM_DESIGN.md`.

## The convergence tool (To Be — designed 2026-11-25)

Everything below this line describes the **predecessor subsystem as it
was** (KAN-226/227 era): the three-file Claude Design export
(`design/console/` + `support.js`), the unpkg-integrity renderer, map
schema 1, and the CI comment poster. That export contract is dead —
standalone Claude Design closed and the designs now live in Claude as
artifacts; the Orrial canvas exports as a bundled single file. The full
research record is `docs/research-claude-design-artifacts.md` (§8 holds
the owner-confirmed resolutions), and the decision tree plus journeys is
`docs/tool-user-journeys.md`. This section records the To-Be at design
level; REQUIREMENTS for the build live in
`.requirements/20261125T*_convergence_tool/`.

**What is being built.** The *design-compare convergence tool*: a public,
installable GitHub App plus a public engine that compares Claude design
artifacts against a project's implemented web site, advisory findings
only, one wording layer, loud pipeline failures, map-is-the-contract —
the predecessor's invariants carried forward unchanged.

**Two repos, on purpose.** The *engine* (this folder's successor) is
public: tool code, sanitized fixtures, no personal identifiers — the
predecessor's own export rules (the `design-system.json` refusal, the
personal-identifier guard) demand it. The *first project repo* (Orrial)
is private: config, `screens.json`, the bundled export, login storage
states, fonts. It is the app's first installer (dogfood). The engine repo
starts private while tested and flips public before the app publishes.

**The ingestion contract is the bundled single-file export** (owner
decision 2026-11-25, "for the time being"): one 5.4 MB HTML whose gallery
manifest carries 31 pages, each a nested bundle of real DC markup
(`x-dc`/`helmet`/`sc-for`/`sc-if`/`data-dc-script`), an embedded runtime,
and embedded fonts — the react@18.3.1 + react-dom@18.3.1 UMDs (the
unpkg → jsdelivr switch) are **embedded per page**, their cdn.jsdelivr.net
URLs appearing in ext_resources only as provenance mappings to those
embedded blobs (DC-18's probe), so the only render-time network fetches left are the Google-Fonts URLs
in the pages' inline `@font-face` set (research §8 item 7 — in the
recorded export, the IBM Plex Mono woff2 files plus the Schibsted
gstatic URL whose bytes sit embedded), which the renderer
answers from the project's font source (R-B3); which URLs actually fire
is a fact DC-10's real-export smoke confirms.
Because every export regenerates all UUIDs (proven by a two-export diff:
bytes never match, masked content always matches), the refresh check pins
the **normalized unpack** — per-page UUID-masked markup plus resource
content hashes, one "design digest" — not the raw file. Screens are
addressed by their stable bundle titles (31 of them, covering every old
screen and state).

**Synthetic fixtures, never the real export (R-I1).** The engine repo
carries no real export and no personal identifiers: its tests build their
bundles with a generator (`tests/bundle_generator.py`) that emits a
minimal valid two-page bundle in exactly the recorded layout — outer
gallery `manifest`/`ext_resources`/`page_order`/`template`, per page
the same four sections nested in the probed real order
(`manifest`/`ext_resources`/`page_order`/`template`), the per-page
`page_order` an empty array in every real
page (DC-8's description omits it — found by probing the real export
2026-11-25) — plus a corruption knob for
each ingest-failure contract (a non-lookup `{{ }}` hole, a missing nested
template, an unexpected mime, a truncated gzip stream). Every build
regenerates all UUIDs, so the digest-equality property (raw bytes never
repeat, normalized content always matches) is provable in CI on fixtures
alone; the two-real-export check stays the private repo's dogfood check.

**Ingest (M1, DC-9) — the recorded contract, enforced strictly.** The
engine's first runtime module, `engine/ingest.py` (stdlib-only, loaded by
path; the engine code lives in a new top-level `engine/` folder — the docs'
own name for the runtime — while the predecessor's `e2e/` machinery waits
for its own milestones), unpacks the bundle and enforces the recorded
contract exactly: outer sections `manifest`/`ext_resources`/`page_order`/
`template` with no missing, extra or duplicate section, outer entries
`{mime, compressed, data}` with `text/html` + compressed, `page_order`
equal to the manifest keys, outer `ext_resources` empty; per page exactly
`template`/`manifest`/`page_order`/`ext_resources` — a **set** contract
(the real pages' file order differs from the fixture's emission order;
probed 2026-11-25) — with the per-page `page_order` pinned to `[]` (always
an empty array in the recorded export), the page title taken from the page
shell's `<title>` as the text a reader sees (HTML entities decoded, DC-10:
see "M1b"), markup the JSON-decoded template, nested mimes only
`text/javascript` (compressed) and `font/woff2` (uncompressed), and nested
`ext_resources` entries `{id, uuid}` whose uuid resolves to an embedded
resource of the same page (the DC-18 amendment: provenance mappings, not a
network list — validated at ingest because R-B1's renderer maps pinned URLs
to embedded blobs through exactly that field; the probe found every real
uuid resolving, jsdelivr-only). Compression is pinned per
mime because the alternative cannot catch the recorded non-gzip breakage:
a flipped entry decodes cleanly to identical bytes and would pass every
later check. Hole validation requires **identifier paths** — single names
or dot-separated — because the recorded real export is full of
single-segment lookups (`{{ nav }}`; 215 distinct contents probed, every
one an identifier path): a dotted-only reading of R-A4 would fail every
real page and contradict R-A2's own acceptance, so the letter is amended
to the intent (reject non-lookup *expressions*, e.g. `{{ a + b }}`;
owner may override in review). Everything outside the contract fails loudly
naming page and
cause; the fixture unpacker's leniency stays fixture-side only. A changed
page count is never an ingest failure — it flows to the digest flag (R-A3);
the owner brings new screens under comparison in J5.

**UUID normalization (M1) — positional placeholders.** Every UUID is
replaced on a canonical traversal: page keys in `page_order` order become
`dc-page-1`…`dc-page-N`, a page's nested resource ids in nested-manifest
order become `dc-res-<page>-<k>`; the substitution covers the outer
template text, every page's markup and the ext pairs, and a residual scan
then proves no UUID-shaped token survived — an unmasked UUID would
silently poison the digest. The assignment is **verified on the real
pair**: run over both exports it produced byte-identical normalized
markup, ext pairs and resource hashes for 31/31 pages (probe,
2026-11-25) — nested-manifest insertion order is stable across exports
of an unchanged canvas, exactly as the positional scheme needs; the
private repo's dogfood check re-proves it as the recorded flow (M1b).

**Design digest and refresh (M1).** Per page the digest carries the sha256
of the normalized markup, per-resource mime + sha256 of the decoded bytes
keyed by placeholder, and the normalized ext pairs `(url, placeholder)`;
canonical JSON with an overall sha256 on top. The outer gallery template is
deliberately excluded — viewer chrome whose page count/order changes
already surface as added/removed pages. The refresh check compares a
recorded manifest (schema version, export date, per-page digests) against
the current digest and flags "design refreshed — review the findings" per
changed/added/removed page, exit 0: digest differences are
findings-adjacent flags, never pipeline failures (Q2-§8, Q5-R1), and
recording the new manifest is an explicit action in the J1 refresh commit,
never automatic; `check` refuses a manifest whose schema version it does
not know, and `record` refuses to overwrite an existing manifest without
an explicit `--force` — a stray invocation must not silently replace the
reviewed artifact staleness visibility depends on (R-D2). The ds-vars token block (§8 item 7) is validated at
ingest: pages whose blocks disagree fail loudly naming the pages
(canvas-global source; owner default 2026-11-25, may be overridden in
review), while a bundle without the block reports "tokens were not
compared" and changes no exit code (R-A5). A minimal CLI
(`digest`/`check`/`record`) exists so the private repo's dogfood check
(M1b) and the J1 refresh flow need no engine code.

**Offline renderer v2 (M2, DC-11) — two halves, one contract.** The
renderer is TypeScript (`engine/render.ts`, Playwright — the carried
predecessor discipline), but it never unpacks: `engine/render.py` maps
a strict unpack and a page title to a small **render manifest** — the
page's shell HTML, its embedded resources with raw UUIDs, mimes and
decoded bytes in nested-manifest order, and its jsdelivr ext ids —
versioned by a render-manifest `schema_version` the TS side refuses on
mismatch, naming it (the ingest refresh manifest's version guard is the
precedent). Why two halves: the unpack contract stays Python-authored (M1's module is
the only unpack authority; a TS re-implementation would be a second
contract waiting to drift), while the browser half stays TypeScript
because the collector port (M3b) measures pages from the same TS
context ("TS measures, Python judges") and must import the renderer,
not re-drive it. Ingest grows two additive fields for this —
`Page.raw_html` (the decoded page shell, bundler sections embedded) and
`Resource.uuid` (the raw manifest key) — because the renderer serves
the page **as it is**: the DC runtime boots from its own
`__bundler/*` sections in the served DOM, so a renderer-synthesized
document would leave the real boot path, and the raw UUID masked out of
every normalized text is exactly the id the page's runtime asks for.
Both fields sit outside the digest; nothing normalized changes.

**Serving contract (R-B1).** The renderer loads the page from the fake
`https://design.test` origin (carried) and answers, from disk, exactly:
the shell at the origin root; `/<uuid>` requests with the matching
embedded resource's bytes and the entry's mime; every Google-Fonts URL
the page references from the project's font source (below).
Same-origin paths naming neither the shell nor a resource get the
predecessor's plain 404, neither answered from data nor a refusal (a
`/favicon.ico` request never gets that far: Playwright drops any such URL
before routing, and the design origin's own one is ignored);
`data:`/`blob:` URLs never leave the browser and pass through
untouched; any HTTP method gets the same answer, because the contract
is about origins, not verbs. Every outside-origin request is aborted
and recorded (except for the cases listed under the shortfalls below): the page's own jsdelivr ext URLs are
refused with the specific message that a live CDN fallback means
embedded-blob serving broke (R-B1's words, DC-18's probe — those URLs
are provenance records, not fetches), and any other outside URL fails
the run naming the URL. `assertNoBlocked` names every refusal in one
failure, so one refresh adding three URLs is one red run that names all
three. Every fulfilled answer carries the predecessor's CORS header
(`access-control-allow-origin: *`) — without it the cross-origin
`@font-face` fetches fail and every font load is lost. The frozen
clock (`Date.UTC(2026, 0, 1)`) and the refused-URL
recording carry verbatim from the predecessor. The viewport is an
option; omitted, Playwright's default viewport applies. (The
predecessor's recorded 1360×1000 was a per-screen override on its two
sign-in screens, not a renderer default.) R-B2's "project's viewport"
has no source yet: the M6a config schema carries no viewport field, and
the map's `viewport` key arrives with M3b, which decides how the two
relate.

**The design render creates its own browser context, with two seals.**
`openPage` takes the browser, not a context: it creates the context,
returns it with the tab, and the caller closes it. Why this departs from
the predecessor, which routed the one design tab inside the context that
also held the real app page: the network promise needs settings that can
only be given when a context is created, and it answers or refuses
*every* request of that context, so a shared app tab would be cut off.
Because the caller no longer builds the context, `openPage` passes on the
display settings it would have set there — viewport, pixel ratio,
locale, time zone, colour scheme. The limit to those five is a type
limit; whatever is passed, the proxy is applied last and cannot be
replaced. Omitted settings come from the test runner's configuration
when Playwright Test runs the render (it adds its `use` options to every
new context), else from Playwright's defaults; which values a project
uses is M3b's decision (the frozen clock does not freeze the time zone).

- **Request routing** (`context.route` plus `context.routeWebSocket`) is
  the first seal: it answers from disk and refuses with a reason that
  names the URL. It sits on the context because tab-level routing was
  measured to miss a popup's first request and every WebSocket.
- **A network sink** is the second: the context's proxy is a listener on
  the loopback interface that belongs to this render, with loopback
  traffic proxied too. It forwards nothing. Routing is not complete —
  Chromium was measured to send past it a dedicated, shared or service
  worker's WebSocket, a shared worker's fetch, a federated-login
  (FedCM) config fetch, an audio-worklet module and a TURN-over-TCP
  connection, all to the real network. Behind the sink each arrives
  there instead, is recorded by its host (the URL, for plain HTTP) and
  fails the run. Why a proxy rather than switching those features off
  one by one: a list of features fails open on the next one a browser
  adds; the sink fails closed for whatever dials through the browser's
  proxy setting. The listener closes with the context, and when opening
  fails. A connection that sends nothing asked for nothing and is not
  recorded.
- **Two APIs are refused outright.** WebRTC sends UDP around the proxy,
  and a WebTransport attempt fails without reaching either seal. Before
  any page script runs, both are replaced by a function that records the
  attempt (the URL, for WebTransport) and throws.
- **`favicon.ico` is watched on the browser protocol.** Playwright drops
  any URL ending in it before routing, so an outside one would vanish
  silently; the design tab's protocol events record it (measured for the
  page and its `srcdoc` and sandboxed frames).

Refusals arrive while the page runs, so `assertNoBlocked` belongs after
the last measurement; that narrows, but cannot close, the window for a
request still in flight. The seals are proven on Playwright 1.64.0's default
headless Chromium, on Windows and (since M6c) on the Linux CI runner: the
full `chromium` channel was seen sending background requests that reach the
sink and would fail every render, and a
second engine must re-measure everything (v1 is Chromium, R-B2). The real
runtime's silence at the sink joins DC-10's smoke.

**Where this still falls short of R-B1's letter** (DC-36 corrected the
master wording; the items below remain open): a request caught only by
the sink is named by host, not URL, for HTTPS and WSS, and loses the
jsdelivr message; an embedded resource asked for past routing (by a
shared worker or an audio-worklet module, say) fails the run instead of
being served; a WebRTC attempt is recorded by the API's name, not a URL,
and fails the run even if it would have contacted nobody; and two attempts
leave no record — a `favicon.ico` asked by a dedicated worker or a popup
(a shared worker's lands in the sink), and WebTransport inside a worker.
In both unrecorded cases nothing reaches the network (a dropped request, a
failed connection), but the run does not go red. The consequence for the
collector port (M3b): the design side comes with its own context, apart
from the app page's.

**The font source (R-B3) is one `fonts.css` plus a `files/` folder.**
The CSS names each pinned URL in exactly one `@font-face` rule, with
`src:` set to the exact Google-Fonts URL the pages reference — the URL↔family record
itself — and `files/` holds the woff2 bytes named by the URL's last path
segment. Both halves read every `url()` of every rule and ignore CSS
comments (in page markup, comments inside `<style>` blocks), and one
shared case table holds the two parsers to the same answers (its
TypeScript half runs in the engine's browser CI job since M6c). Only URL and family are the
record: weight, style and `unicode-range` come from the page's own rules,
so Google's stylesheet, which repeats one URL across weights, must be cut
to one rule per URL (the failure says so; DC-10 is likely to meet it).
The renderer itself refuses two URLs sharing a file name, because that
would answer one with the other's bytes; the remaining rules are the
Python contract's. Why the CSS is the record rather than a JSON manifest: R-B3's
own words pin the shape ("@font-face rules + woff2 files"), it is the
artifact a project repo's owner edits by hand, and both halves — the TS
renderer at serve time, the contract test at gate time — parse the same
file, so the pins cannot drift between the code that serves and the
code that verifies. The parse-and-judge core lives in Python
(`engine/render.py`) so the private repo (M1b) imports the same
contract test the engine runs on its sample project: one shared URL↔family
contract, an edited pin URL or family fails it naming the pin. Three
derivation rules close the loopholes: two pinned URLs sharing a last
path segment fail naming both URLs (one file cannot answer two faces);
a basename that is not a plain name — no separators, no leading dot,
no `?`/`%`/`..` — fails naming the URL (a leading `-` or `_` is plain:
Google serves such names, IBM Plex Mono's all start with `-`, which the
predecessor's first-character rule would refuse); and a pin no page
references is allowed, because the source
is a project artifact that may carry families other screens need. The
folder is the config's `font_source` (M6a checks it exists; M2 owns its
content rules). The engine commits exactly one example, the sample
project's (`engine/samples/fonts`): M6a records that later milestones
extend the same config-driven sample run, so M2 adds its two Python
stages to it — from the one config file, every sample page gets a render
manifest and the font source is judged against the faces those pages
reference — and the Chromium spec serves the same folder rather than a
second copy that could drift. Two limits M3b inherits. The committed
sample bundle is manifest-ready but not yet browser-bootable: it is the
generator's default build, whose template section a browser parser cuts
at the markup's own `</script>`, it mounts nothing, and it has no
`#dc-root` that `engine/samples/map.json`'s selectors expect (only the
probe build boots, into a plain `<div>`). And a render manifest is keyed
by page title within one bundle, while M6a allows several canvases and
the map addresses screens by title alone — M3b must require titles to be
unique across canvases or add the canvas to the key.

**Fonts discipline, carried verbatim (R-B2).** The renderer loads each
required face with `document.fonts.load()` and fails naming the face if
it does not load; it does not use `document.fonts.ready` (hangs Firefox)
or `document.fonts.check()` (answers true for a family with no face) —
the predecessor measured both facts and they still hold. Layout settle
waits for two unchanged animation-frame snapshots (carried), its root
selector now a parameter because the fixture pages have no `#dc-root`;
a selector with no element under it fails, because an empty snapshot
would count as settled.

**@babel/standalone gets no pin and no special case.** The real pages
carry the transpiler neither embedded nor mapped — a dormant fallback
constant only (research §8 item 7; DC-11 comment 12663 asked M2 to
decide the trigger). Decision: if a canvas ever needs a live transpile,
the runtime fetches its CDN URL and the outside-request guard fails the
run naming it. Why not answer it from disk: the engine would have to
embed a transpiler it does not have, faking capability the export
never carried; why not detect "transpile needed" proactively: that
means reaching into DC runtime internals, brittle against runtime
updates. The loud refusal is R-B1's own semantics, and a future canvas
needing babel fails loudly at the owner's desk instead of rendering
silently wrong.

**The fixture grows a render probe, not a new fixture.** Today's
generator page makes no page-driven network request in a browser (the
`data-runtime`/`data-asset` attributes are inert; `@font-face` files
load only on use; Chromium's own automatic `/favicon.ico` probe is the
only other fetch, and Playwright drops it), so a recorded-network
test over it would prove
nothing. An opt-in `render_probe=True` knob injects a small executable
script into both pages' **shells** — it mounts the nested template as
the real runtime does, fetches the page's runtime and font UUIDs
origin-relative, and uses the fixture face on the heading — so the L3
test exercises the real serving paths. It sits in the shell because the
markup travels as a JSON string: a script inside it never runs. The
probe build also escapes every `</` in that string, because a browser
parser would otherwise close the section at the markup's own
`</script>`. Opt-in keeps every ingest fixture byte-stable; the probe
pages still ingest clean. The sample font source serves a tiny **valid**
woff2 (rebuilt by `tests/fixtures/make_font_fixture.py`): Chromium's
font parser rejects invalid bytes, so answering a font request with a
200-and-garbage would make the fonts happy path fiction.

**CI boundary unchanged.** The L2 contract suite pins the renderer's
contract textually (the predecessor pattern: Python regex pins over the
TS source, plus the package↔lockfile pin) and joins the existing CI job
now. The CI contract holds the named pytest step's file list in both
directions: every listed suite is in the step, and every path the step
names is listed. (It reads that one step only; a second pytest
invocation elsewhere in the workflow is outside the rule.) The L3 Chromium
spec runs locally (portable node, the documented recipe) and, since M6c
(DC-22), also in the engine's own browser CI job (`engine-browser-tests`).
Its
gitignored folders under `engine/` (`node_modules`, `test-results`,
`playwright-report`) are installs and run output, so M6a's
project-agnostic sweep and no-fetch-client scan skip exactly those
top-level folders, and a contract case fails if anything in them is ever
committed. The no-fetch-client scan reads Python imports only, so it
does not cover the TypeScript half; M2 adds no ban there, a recorded
gap (the renderer's own text pins forbid outside script hosts, and its
interception refuses what the page asks for). The real-export smoke stays out of this repo entirely
(R-I1): it is DC-10's acceptance item, and the two facts only it can
verify — the exact URL shape the real DC runtime uses to ask for its
embedded blobs, and how the runtime's own catch behaves when its
dormant fallback fetch is refused (the babel decision's one unobserved
premise) — are flagged in the ticket for that smoke to confirm.

**Distribution: the app is the auth and identity layer, not the compute.**
The engine cannot run on operator servers at all (it needs each project's
own app servers, browsers and login state in the loop), so compute runs in
the *installer's* Actions via a reusable workflow that checks the engine
out at a pinned SHA. A thin stateless webhook receiver on Google Cloud Run
— holding the app's key, so installer repos hold zero secrets — opens a
welcome PR on install, dispatches the workflow on PRs, and posts the
workflow's `comment.md` verbatim as the bot. The receiver never edits
text: one wording layer survives intact. `GITHUB_TOKEN` cannot read a
cross-repo private engine and cannot post as a bot, which is why the app
is load-bearing rather than sugar. Free in v1; a paid tier later is
receiver-side metering and nothing else.

**Why these and not the obvious alternatives** (each an owner-confirmed
decision of 2026-11-24/25; rationale recorded only where given):
marked/tolerances/switch-offs stay owner-only while selectors are
developer/agent-writable (split map ownership); "converged" becomes an
explicit advisory per-screen status; export staleness is visible on every
run; the design wins by default and only the owner records an accepted
difference; agents are first-class implementers (J6) but may never mark,
tune, or accept; the token check covers colors + typography, in its own
subsection, gated on an Orrial design-system artifact existing; phones
stay out of v1; the whole canvas export (zip) variant stays unexamined.

**What happens to the predecessor's code.** The generic halves — judge,
plain layer, report builder, measuring spec, report browser check, and
the test suites' structure — are carried forward and adapted. Replaced
whole: `design_render.ts`'s unpkg/integrity contract (jsdelivr + gstatic
answered from disk instead), `screens.json` schema 1 (title-addressed
schema 2), `pr_feedback.py`'s CI comment posting (the receiver posts now;
the fidelity-section *builder* survives as `comment.md` rendering), and
the `design/console/` snapshots (retired once the first bundled-export
ingest lands). The uml_tool app-side couplings (portals, personas'
storage states) belong to the private project repo, not the engine.

## M7a — the app registration is a repo artifact (DC-23)

The GitHub App is registered once, by the owner, from a manifest this
repo pins. GitHub has no API that creates an app: registration runs
through GitHub's **manifest flow** — an HTML form POST of the manifest
to `github.com/organizations/orrial/settings/apps/new`, a person
clicking *Create GitHub App*, a redirect back with a temporary `code`,
and one exchange call
(`POST /app-manifests/{code}/conversions`) that returns the app's
credentials — id, slug, html_url, pem, webhook secret, client
id/secret — within GitHub's one-hour bound for the whole flow.
`app/manifest.json` is therefore the *contract*, and
`app/REGISTRATION.md` walks the operator through it.

The manifest pins exactly the minimal set R-H4 states:
`default_permissions` {"contents": "write", "actions": "write",
"pull_requests": "write", "workflows": "write", "issues": "write"}
— in the manifest format the literal `write` is what the settings UI renders
as "Read and write", so the manifest cannot say "read&write" (no such value
exists; verified against GitHub Docs and the REST schema 2026-11-25). Metadata read is
held by every app implicitly and cannot be requested in a manifest, so
it is deliberately absent — the exchange response adds it itself.
`default_events` is ["pull_request", "workflow_run"] only:
`installation` and `installation_repositories` arrive for every app
and cannot be subscribed manually — R-H1's `installation.created`
welcome-PR trigger listens on that default delivery, so it needs no
manifest entry. `public` was `false` during development — the app was installable only on
the account that owned it; M8 (DC-27) set it to `true`, enabling the
install-URL so anyone can install it. It was registered under the
organization and not a personal account for this reason: a personal-
account app cannot be installed on the organization's repositories when
`public` is `false`. The
webhook URL is a
`placeholder.invalid` URL until the M7c staging deploy gives the
receiver a real one; GitHub generates the webhook secret itself (the
manifest cannot carry one) and it exists only in the exchange
response — the operator captures it then; private key and secret
custody stay operator-side forever (R-H5).

Why a repo artifact for a one-time registration: the receiver work
(M7b, DC-24) must contract-check that the permission block matches
the minimal set exactly, the manifest flow consumes this file
directly, and a permission added "just in case" at registration time
would otherwise be invisible to every later review. The contract test
(`tests/integration/test_app_manifest_contract.py`) follows the
repo's real/mutations contract shape and fails on an extra
permission, a removed permission, a changed value, an event change, a
public flip, a disabled webhook, a missing key, or any unexpected key
at any level — exact equality, not a superset check, because
"minimal" is the requirement. M7b consumes the contract by reusing
the test's `check_manifest`/`CANONICAL` — it does not restate the
set inline, which would let a copy drift.

**The Workflows permission (owner approved 2026-11-29).** The welcome
pull request adds the caller file under `.github/workflows/` (R-H1), and
GitHub documents that an app editing files there needs *Workflows*; not
yet tried live. The alternative, installers adding that file by hand,
asks for less trust but turns a one-merge install into a manual step, so
it was rejected. The cost, recorded so it is not forgotten: one private
key serves every installation. With contents and workflows write,
whoever steals it can change code and workflows in every repository
where the app is installed, including adding a workflow on a new branch
that reads any repository or organization secret available to that
repository, not only those its pipelines already use (secrets in
environments whose protection rules the thief cannot pass are the
exception). Key custody (R-H5) matters accordingly.

**The receiver's write guard (R-H8, owner 2026-11-29).** The receiver
writes under `.github/workflows/` only through the welcome pull request:
a new branch, never the default branch, merged by the installer. Because
GitHub cannot narrow the permission to that, the guard lives in our code
and M7b (DC-24) proves it against the fake GitHub API, covering every
write path (file contents, commits and branch moves). It protects
against our own mistakes only, not against a stolen key.

Requirements: `.requirements/20261125T164832Z_github_app_registration/REQUIREMENTS.md`
and `.requirements/20261129T124430Z_app_workflows_permission/REQUIREMENTS.md`
· Steps: `.system_design/steps/m7a_app_registration.md`,
`.system_design/steps/m7a_workflows_permission.md`

## M3a — the map is still the contract, now digest-addressed (DC-12)

Schema 2 of the screen map is written against the ingest, not the
export: every screen is addressed by its **bundle page title** — the
only stable handle an export offers, since every UUID regenerates per
export while the normalized pages (and their titles) are byte-stable —
plus an optional within-page `state`: a list of `click`/`select`
steps whose labels must occur in the addressed page's markup (the
schema-2 equivalent of the predecessor's check against the design
files). One title can carry several states, and the `(title, state)`
pair is the identity — how one bundle page serves several compared
screens (the predecessor's Overview + quota-reached pattern).

Two decisions move content the predecessor kept outside the map:

- **Switch-off reasons travel with the switch-off.** Every off marker
  (a `false` flag — `colours`, `texts`, `counts`, screen-level
  `navigation` — or an axis `null` in `layout_px`) must carry a
  structured reason `{"measured": <number>, "date": "YYYY-MM-DD",
  "text": …}` in a sibling `reasons` object, in an exact bijection:
  every marker has one reason, and no reason exists for a marker that
  is not off. The predecessor kept these numbers in SYSTEM_DESIGN
  prose tables and held them there with string tests; the map becomes
  the contract, so the justification is machine-checked where the
  switch lives.
- **The key set is closed at every level** (one documented `_comment`
  exception at the top). A typo'd key must never silently disable a
  rule — the same exact-equality stance the app manifest takes. M3b
  and M3c extend the key set (`nav_scope`, `viewport`,
  `expected_clicks` follow their owning tickets) with contract cases
  in those changes, never by reopening this one silently.

`container` is deliberately *not* a switch-off: it is the enabling
opt-in (`true`) for the item-count check, and `counts: false` is the
switch-off, legal only alongside it — schema-1 semantics preserved so
the carried measuring features port unchanged.

The engine repo carries only a **sample** (`engine/samples/`: config,
map, route manifest, persona list — synthetic names throughout,
R-I1); the real 31-screen map, config and personas live in the
private Orrial repo, whose dogfood duty is to re-run the same
`check_map` against the real bundle (the M1b pattern). The config is
consumed minimally — three path fields, resolved relative to the
config file — until M6a (DC-20) freezes the real config schema; if
M6a renames fields or pins another path base, M3a's contract follows
in a small follow-up. The measured-value rule binds switch-off
reasons only, and the port of schema 1's structural switch-offs
(reasons like "the wrapper paints nothing") will need a recorded
number under the master's literal acceptance wording — flagged for
the owner at the DC-13/DC-14 review.

The contract test (`tests/integration/test_map_schema2_contract.py`)
follows the repo's real/mutations shape — the committed sample
passes, and each named breakage fails with its own message — and
builds its digest hermetically from the M0 generator through M1's
strict ingest, so the engine repo never touches a real export.

Requirements: `.requirements/20261127T134915Z_m3a_map_schema2/REQUIREMENTS.md`
· Step: `.system_design/steps/m3a_map_schema2.md`
## M6a — one config file, a swept engine, a version stamp (DC-20)

The engine's whole per-project surface is one JSON config,
`design-compare.json` at the project repo root: `engine/config.py` is
the schema, loader and validator, and its `CONFIG_FILENAME` constant is
the single source the M1b welcome skeleton, the docs and the M7
receiver — which detects "the config is present on the default branch"
by this exact name (R-H2) — consume. Schema version 1 carries exactly
R-F1's field list plus the
`schema_version` stamp itself (M3c later added the optional
`site_hosts`): design export path, map path, route
manifest path,
persona list path, app start command, login storage-state paths (actor
→ storage-state file), font source, browser projects, and default
tolerances (optional). Loading is strict in the ingest style: unknown
keys, wrong types and every path violation fail with `ConfigError`
naming field and cause — the config's failures are pipeline failures,
never findings, and that includes the file itself: absent, unreadable
or non-JSON config files fail as `ConfigError` naming file and cause
(BOM tolerated, `utf-8-sig`).

Decisions recorded so the next reader does not mistake them for
accidents:

- **JSON, not YAML.** The engine stays stdlib-only (the property
  `engine/ingest.py` established; CI installs pyyaml for the *tests*,
  not for the runtime), and the map is already JSON, so an installer
  sees one format. JSON carries no comments, so J0's "commented config
  skeleton" is delivered as the welcome-PR body plus the field
  reference in the module docstrings and here — M7 must not improvise
  a comment format inside the file.
- **Paths are project-repo-relative, forward-slash, and must exist.**
  R-G3 records repo-relative paths only; an absolute path leaks a
  username into a committed file (R-I1's identifier guard); `..`,
  backslashes, drive letters and `~` break the pinned-workflow model.
  Load-time existence checks (file fields are files, folder fields are
  folders) give J0/R-G2 the loud "names the gap" failure before any
  stage runs. Login storage states are committed files in v1; a
  workflow that generates them at run start must write them before
  the engine loads the config — DC-21 owns that sequencing.
- **Canvases are immediate subfolders of the export folder, each with
  exactly one `*.html` bundle** — the DC-20 description's "multiple
  canvases = export-folder subfolders", made unambiguous; zero
  canvases, an empty canvas folder, or two bundles in one folder fail
  naming the folder, and the loader exposes canvases sorted
  lexicographically by folder name — a pure function of names, never
  of filesystem order (DC-22's byte-identical output depends on it).
- **The sweep contract covers `engine/` only, and tests are exempt.**
  The recorded design keeps the predecessor `e2e/` machinery out of
  the engine until its own milestones port it, so sweeping it now
  would polish code M2–M5 replace wholesale; and the contract suite
  itself must write the banned terms down to test the ban. Banned
  terms: `portal`, `uml_tool`, `uml-tool`, `orrial`
  (case-insensitive substrings) — the first project's name joins the
  ban for the same two-repo reason (Q-K) that keeps the app-side
  couplings in the private repo.
- **No fetch client is imported anywhere under `engine/`** (since M2
  both scans skip the gitignored top-level install and run-output
  folders; see "Offline renderer v2")
  (`urllib.request`, `http.client`, `requests`, `httpx`; both halves
  of the sweep scan recursively; matched at the AST level — any
  import whose resolved module name equals or starts with a banned
  root, so `from urllib import request` is caught too): R-F2's engine
  half, pinned at
  the import level because that is where a violation is unmistakable.
  The engine is offline compute; updates reach a project only when the
  installer bumps the workflow pin (Q-D). Serving locally (M2's
  renderer via `http.server`) is not fetching and must not trip the
  contract; `socket`/`urllib3`-class transports stay outside the
  enumerated v1 ban, a recorded scope decision.
- **`schema_version` is the upgrade gate.** A config newer than the
  pinned engine fails naming both versions — the loud, on-request
  upgrade path (R-F2) instead of a silent misread by an older engine.
- **Defaults live in the config module.** Tolerances fall back to the
  owner-approved starting values (8 px / ΔE 3.0, J5/KAN-227; the judge
  reads the map's, see M3c);
  `browser_projects` is a non-empty subset of the engine's supported
  set (`chromium` in v1, R-B2) — an unsupported project is named in
  the failure, never silently narrowed.
- **`ENGINE_VERSION` (`engine/version.py`, SemVer) is the release
  stamp, not the bundle-contract version** — ingest's
  `MANIFEST_SCHEMA_VERSION` keeps versioning the refresh manifest and
  `config.py`'s `CONFIG_SCHEMA_VERSION` the config schema; the three
  are deliberately distinct (release stamp, bundle contract, config
  schema), because conflating any of them would couple release cadence
  to an artifact contract. The release-tag agreement check (tag ==
  `ENGINE_VERSION`, R-I3) landed with DC-22's engine CI (M6c).

Acceptance is progressive by dispatch order (flagged for owner
review): the sample project — committed at `engine/samples/`, its
export bundle generated by the fixture generator (R-I1: no real export
in the engine repo) and digest-pinned to that generator so the two
cannot drift — runs the stages that exist from the config alone
(ingest + digest per canvas at M6a; M2 adds render manifests and the
font-source contract, in its own contract suite over the same loaded
sample config), each later milestone extends the same config-driven
run, and R-F1's full-letter end-to-end acceptance
re-proves when the last stage (M5) lands. M3a had committed a
three-field `config.json` stub in the same folder before any schema
existed; M6a upgrades it to the full schema under the pinned filename
(`design-compare.json`), so the repo models exactly one config shape.

Requirements: `.requirements/20261127T135432Z_m6a_config_schema/REQUIREMENTS.md`
· Step: `.system_design/steps/m6a_config_schema.md`

## M3c — the judge and the plain layer move into the engine (DC-14)

Two stdlib modules join the engine: `engine/judge.py` decides what
differs between the measured design and the measured page, and
`engine/plain.py` turns those findings into the words a person reads.
Data flow: the measuring spec (M3b, DC-13) writes one
`<browser>.measure.json` per browser → the judge reads them with the
config and the map and writes the single versioned `fidelity.json`
contract (M3c wrote per-browser files plus a `summary.json` rollup;
M4c merged them) → the readers (M4) parse those records through the plain
layer. The judge never imports the plain layer; the records are the
seam, pinned by a contract test.

Both modules are **adapted copies** of the predecessor's
`design_compare.py` and `design_plain.py`, not rewrites, and their unit
suites are ported with them: R-C2/R-C3's acceptance is "unchanged in
intent", and a copy keeps every guard the predecessor earned. The
predecessor files stay untouched until the milestones that replace
their other consumers (report, comment poster, spec) land.

Invariants carried: findings are advisory and the judge exits 0 with
any number of them; a measure over its region's tolerance is a finding;
printed numbers (coverage, blocks, texts, clicks) never change a
verdict; exit 2 means the pipeline itself is broken.

Decisions, with the why:

- **A stale design selector fails the run at the judge too.** Before
  anything is judged or written, one pass over every browser, measured
  marked screen and listed region looks for an explicit `"box": null`
  on the design side. Any hit exits 2, naming every hit by browser,
  screen (title and state) and region. The pass runs first so that an
  unrelated malformed region cannot hide a stale one. A region with
  no `box` key at all, on either side, is a broken record: that
  screen's `error`, never a finding. The predecessor enforced staleness only in the
  measuring spec and let the judge word a design-side absence as a
  finding; R-C3 says it is never a finding. An absence on the page side
  alone is still a finding. *Limit:* when the measuring
  spec itself fails on a stale selector it writes no record for that
  screen; keeping that run red is DC-13's and DC-21's duty.
- **A failed run leaves nothing old to read.** Right after reading its
  arguments, before the config, the map or any measurement, the judge
  removes its own earlier `fidelity.json`, any per-browser
  `*fidelity.json` and a `summary.json` an older engine left, from the
  output folder, so every exit 2 from there on leaves none (a mistyped
  command line stops before the folder is known and touches nothing).
  A broken screen record (a box value that is not a finite number
  included, since `NaN` compares as a match) is that screen's `error`
  and never stops the run halfway.
- **Addressing is `(title, state)`.** Schema 2 has no screen id, so a
  measured screen echoes the map's `title` and `state`, results carry
  both, and `title` is required by the loader. Two entries match when
  the JSON of `[title, state]` with sorted keys is equal (absent state
  equals `null`). One measurement file naming an address twice is
  unusable input. A marked screen with no match is that screen's
  `error`. A missing measurement folder still exits 0, as before: the
  summary says `measure_dir_found: false` and lists the missing
  browsers, and the readers state it. M3b must write this address.
- **One schema number, bumped to 2** for the map, the measurement and
  the judge's output: the record addressing changed, so a schema-1 file
  is refused instead of being matched to nothing. The versioned agent
  contract (single `fidelity.json`) stays M4c's.
- **Record shapes.** Measurement file: `schema`, `project` (a browser
  name), `screens`; each screen: `title`, optional `state`, `status`
  (`measured` or `skipped`), `reason` when skipped, `design` and `app`
  (each `regions` by name, optional `blocks`, `page_box`, `truncated`,
  `texts`) and optional `navigation`, all below the address exactly as
  the predecessor wrote them. Screen result: `title`, optional `state`,
  `verdict`, `findings`, `regions`, and optionally `reason`, `blocks`,
  `texts`, `navigation`. Readers must key and label screens by title
  and state (M4b).
- **The map's `defaults` are the judge's only tolerance fallback**
  (flagged for owner review). A config that states a
  `default_tolerances` key must agree with the map's value for that
  key, or the run stops naming both. The map is the contract and the
  owner's file; a config value that silently won would move verdicts,
  and its `null` / per-axis forms could switch checks off without the
  reasons R-C1 demands. A config that omits the field changes nothing,
  which is why the loader records what the file itself states
  (`Config.stated_tolerances`) beside the filled defaults. *Not chosen:*
  removing the config field, because the ticket keeps both letters; it
  stays the recommended follow-up, since today the field can only agree
  or stop the run.
- **`site_hosts` replaces the predecessor's hard-coded site constant**
  (flagged): an optional config list of host names that belong to the
  compared site, so a design link to one of them is judged as the app
  route of the same path. It is a project fact about the design export,
  not about one screen, so it belongs in the config (R-F1); absent, a
  read design link is "another site". Optional and additive, so config
  `schema_version` stays 1: no engine has been released, so there is no
  older engine to tell about a newer version. After the first release a
  new field bumps the version.
- **Expected clicks join schema 2** as the screen key
  `expected_clicks`, with the predecessor's rules (`label`, `side`,
  `reason`; one entry per label; only on a marked screen with
  navigation on). `check_map` (now `judge.check_map_contract`) calls the judge's own check, so the rule
  exists once. The key is the **owner's only**, like the switch-offs:
  it hides lines. It carries no measured value or date (flagged as an
  exception to R-C1's switch-off rule): it names one click line, not a
  measured quantity.
- **What guards the map at run time.** Until M3d, `check_map` (now
  `judge.check_map_contract`) was only a test, and nothing ran it on an
  installer's map. So the loader itself refuses these: no
  screens; an unknown screen or region key (a typo must not loosen a
  check); a missing or non-boolean `marked`; a marked screen without
  regions; a repeated address or region name; a region name that is not
  snake_case or a label outside the readers' label pattern; a tolerance
  that is not a finite number above zero (only an axis inside
  `layout_px` may be `null`); a switch spelled other than its one legal
  value; a title outside the title rule. **Silent gaps before M3d**, enforced by the contract only: switch-off reasons (a switch-off
  without one still removes findings), routes, personas, digest titles,
  a screen that is both marked and `no_counterpart` (judged, and counted
  as having no counterpart) and the shapes of measuring inputs.
  *Closed by M3d (DC-30):* the whole contract now runs on every real run. Every map the contract accepts, the
  judge loads, and one shared table of broken maps shows both refusing
  the same cases. Contract gaps closed on the way: `delta_e: null`,
  non-finite tolerances, unplain titles and unplain or repeated
  `never_compared` names and labels are now contract failures. An empty
  `never_compared` list is legal, as schema 2 requires the key. *Known
  limit:* no gate caps the regions of a screen; the plain layer refuses
  more than 200, loudly.
- **Screen-level `viewport` and `nav_scope`** are DC-13's to add to the
  contract; the judge already reads them at screen level, where M3a
  placed them (a screen with `viewport` records no page height).
- **One title rule, shown as written** (flagged): non-blank, at most
  200 characters, no control, format or line-separator characters and
  no angle brackets (markup never reaches a reader). The judge loader, `check_map` and the plain layer apply it, for screen
  titles and for the destination names in the click check. *Known
  limit:* ingest takes a page title raw, so a design page titled with
  `<` or `>` cannot be listed; renaming the design page is the way out.
  Refusing every format character also refuses the zero-width joiner and
  non-joiner (Persian text, joined emoji) and the soft hyphen, and a
  title that only looks blank passes; relaxing this means changing the
  judge and the plain layer together (`check_map` calls the judge's
  rule). The
  predecessor's 40-character display alphabet gated titles the map
  author typed; schema-2 titles come from the design export and may
  carry other punctuation. They are untrusted text: **every reader must
  escape them** for HTML and Markdown, `@` mentions included (M4b).
- **Expected browsers come from the config** (`browser_projects`);
  measurement `project` names are those browser names. A file naming
  another browser is still judged, and the configured one shows as
  missing: judging what was measured loses nothing, and the summary
  shows the mismatch.

Command line: `python engine/judge.py --config design-compare.json
--measure-dir <dir> --out-dir <dir>`. The two folders have no defaults:
the workflow (M6b) owns the run layout.

Requirements: `.requirements/20261127T203523Z_m3c_judge_plain_adaptation/REQUIREMENTS.md`
· Step: `.system_design/steps/m3c_judge_plain_adaptation.md`

## M6b — the reusable workflow a project's pull request calls (DC-21)

A project holds one small *caller* workflow and one config file. The
receiver (M7) dispatches the caller for a pull request; the caller calls
the engine's reusable workflow at a pinned commit; that run checks the
pull request out, starts the project's app and runs the engine on the
*installer's* Actions minutes. Four artifacts make this:

| File | Role |
| --- | --- |
| `.github/workflows/design-compare.yml` | the reusable workflow (`workflow_call` only) |
| `engine/run.py` | `python engine/run.py [PROJECT_DIR] --measure-dir DIR --out-dir DIR`: config → start app → stages → stop app → judge |
| `app/templates/design-compare.caller.yml` | the caller the receiver installs (R-H1), two placeholders for the pin |
| `app/templates/design-compare.json` | the config skeleton installed beside it |

**Data flow of one run.** (1) The correlation record — installation,
repository, PR number, head SHA, the dispatch inputs verbatim, engine
repository and SHA, run id and attempt, `schema_version` 1 — is written
to `correlation.json` and uploaded as `design-compare-correlation`
*before any checkout*, under `if: always()`; the inputs are validated
only after the record exists. (2) The engine is checked out at the
workflow's own commit into `design-compare-engine/`, the project at the
PR head into `project/`. (3) Python 3.12 runs `engine/run.py` in
`project/<project_path>`. Ingest and the design digest per canvas run
while the app is up, and measuring joins them there. The judge and the
report stage run after the app is stopped. (4) The workflow hands the
three results to GitHub (below).

Decisions recorded so the next reader does not mistake them for
accidents:

- **One pin.** The engine is checked out from
  `job.workflow_repository` / `job.workflow_sha`, so the installer's
  file holds a single literal pin and workflow and engine can never come
  from different commits. No `engine_ref` input. The pin is a full commit
  SHA (R-G2, R-F2): with any other ref, "re-run all jobs" and "re-run
  failed jobs" can execute different engines. R-I3's "pin references a
  tag" wording is flagged to the owner.
- **The record is written by an inline stdlib script, not the engine**,
  because a failed checkout is exactly when the receiver needs it.
  Values reach it through `env:`; no `${{ }}` appears inside a `run:`
  block. Runs that leave no artifact exist (an invalid caller, a run
  cancelled while pending, a failed record or upload step); R-H7 governs
  them, and the caller's `run-name` carries PR number and head SHA so
  they can be identified.
- **The judge is a stage of `run.py`, not a workflow step** (DC-14's
  hand-off on the ticket), so a local run gives the same outputs. The two
  folders have no defaults (M3c). A judge that exits non-zero fails the
  run with its message; earlier reports are removed before anything else.
  With nothing measured the run adds a line saying the design was not
  checked (a bare "0 errors" reads as a pass); a broken map or a
  tolerance conflict fails it. The measuring stage fails the run when it
  fails and removes old measurement files first (DC-13). The results are
  uploaded by the workflow, never by the engine (DC-32).
- **Plain sibling imports.** `run.py` imports `config`, `ingest` and
  `judge` by name because Python puts a script's own folder on the path,
  so the command needs no setup; tests add that folder to load it. It
  calls the judge's private `_clear_outputs` so that "which files are the
  judge's" stays defined in one place; making it public is left to the
  judge's owner.
- **Run-start files go before the engine step** (M6a left this order to
  DC-21). Login states are committed files today, so nothing is generated.
  Anything the config must find at load belongs between the checkouts and
  the engine step; only the three result uploads follow it.
- **"Started" means "did not exit within 5 s", plus a second check when
  the stages end.** The config carries no app address (DC-13 owns it); a
  readiness probe will replace the window behind the same failure and
  must respect M6a's fetch-client ban. The app's output goes to a
  temporary file (an undrained pipe would freeze it) and its last lines
  are quoted in the one-line failure. The app runs in its own session and
  is stopped as a process tree on every path; a failed stop fails the
  run. On POSIX the same-uid stop then waits up to 5 s for the process
  group to empty, because a kill is not instant and the server could
  still hold its port; a group that stays (an uncollected dead process,
  which the wait cannot tell from one still exiting) is not an error,
  and macOS's passing refusal to query a group of dead processes is
  waited out, with only a lasting one failing (untried on a Mac). The
  escalated stop (DC-34, the tamper wall below) deliberately breaks that
  tolerance: its poll has ground truth — `sudo pgrep -g` asked as root —
  so a group still alive at the end of the 5 s budget fails the run
  loudly, naming the survivors; a surviving app process is exactly what
  a verdict run may not shrug off. (Deviation from the tolerance above,
  recorded.) Limits: a command that backgrounds its server escapes on Windows,
  and an engine killed by a signal does not clean up.
- **Least privilege, stated on both sides:** `contents: read`, no secret
  or `github.token` reference, no persisted checkout credentials,
  `cache-mode: none` (a dispatched default-branch run could otherwise
  let PR code write default-branch caches), every action pinned to a
  SHA, concurrency on the called job keyed by the PR alone
  (`cancel-in-progress: true`; declared once, where no installer can
  weaken it). Limit: re-running an old head's run cancels the newer
  head's run, so the receiver treats `cancelled` as silent only for a
  head that is no longer current, and posts nothing for any run of an old
  head.
- **Everything a run uploads is attacker-controllable.** The PR's app
  used to run as the same user as the engine, so nothing it could reach
  was safe from it; DC-34 separates the users and snapshots the verdict
  inputs (the tamper wall below), while the three uploaded files still
  describe what the app itself served. The receiver takes installation
  and repository from the signed webhook only. See the tamper wall below.
- **The sample project is runnable:** `python -m http.server` over
  `engine/samples/app/` serves a page for each mapped route (with a
  redirect to the folder URL), carrying the screens' app-side region
  selectors. `ready` and `prepare` address the design page.
- **Two dry runs.** A `ci.yml` job calls the reusable workflow on every
  pull request (same-repository wiring only: there the workflow comes
  from the merge commit, not a release pin); a hermetic test runs the
  engine on the sample and compares pinned constants. The cross-repository
  call, the caller template and its `run-name` are first exercised on dev
  (`docs/dev-test-plan.md`). The one step that waits for publication is the
  cross-repository engine download: as designed, an installer's token cannot
  check out an unpublished engine (see "Going public").
- **R-G1 is complete since DC-32.** The progressive acceptance DC-21 used
  has ended: the report, the comment and the data file are uploaded.

### The hand-over (DC-32)

Three steps after the engine step upload one named file each from
`$RUNNER_TEMP/design-compare/report`. The names are a contract with their
readers, and tests pin them to the engine and the receiver:

| Artifact | File | Reader |
| --- | --- | --- |
| `design-compare-report` | `design-report.html` | the reviewer (the comment names both) |
| `design-compare-comment` | `comment.md` | the receiver, which posts it (M7b) |
| `design-compare-fidelity` | `fidelity.json` | agents (M4c); the receiver does not read it |

- **One artifact per reader, one literal file each.** A single-file upload
  lands at the artifact's root, which is what the receiver and the
  comment's instruction assume. No folder or pattern: the pull request's
  app can write into that folder, and nothing it adds there may ride along.
- **Kept 14 days** (owner, 2026-12-03): the report can be 12 MB and is
  stored on the installer's account. Cost accepted: an older comment's
  report link stops working. The correlation record keeps the repository's
  default.
- **When a file is missing.** After a successful engine step it fails the
  run, so a green run means the results were handed over. After a failed
  engine step, whatever exists is uploaded (bad data writes the report and
  the comment and then fails the run, so the reader can see the error
  blocks) and a missing file adds no second error on top of the engine's.
  One expression on the engine step's outcome says both. A cancelled run
  uploads nothing more. The receiver posts its failure line for every
  unsuccessful run, whatever was uploaded.
- **`overwrite: true`**, as on the correlation record: a re-run must not
  fail on an artifact name the first attempt took.
- **The tamper wall** (DC-34, replacing the 2026-12-03 tamper limit). The
  pull request's app once ran as the engine's own user — on the GitHub
  runner that meant effective root, since the runner user holds
  passwordless sudo — and could rewrite the verdict inputs, the
  measurement files, the engine's own code and the three uploaded files.
  Two walls now stand between the app and the verdict, both exercised on
  every pull request because the dry-run job runs the hardened path:
  - **The judge reads a snapshot taken before the app starts.** The
    engine copies the config, the map, the route manifest, the persona
    list, the design export, the refresh manifests and the measurement
    inputs (fonts and login states — the judge's config load validates
    their existence under the config's root, so a snapshot without them
    could not be judged) into a `0700` temp folder laid out like the
    project, and the design digests and the judge read only that copy. A
    project whose app breaks its own map mid-run still ends green: the
    verdict describes the project as the engine took it. Failure lines
    quote the copy's temp paths (accepted cost, recorded); green outputs
    are unchanged because the fidelity records keep project-relative
    paths.
  - **The app runs as its own user.** The workflow creates `dcapp`
    (`useradd -m`, no sudo rights), hands it the project checkout, and
    passes it as `DC_APP_USER`; the engine then starts the command as
    `sudo -n -u dcapp -H -- env PATH=… sh -c <command>`. The engine's
    side executes an argv list, so no engine-controlled quoting decides
    what the app may run; `-H` gives the user its own HOME; `-n` refuses
    to prompt, so a sudo that wants a password fails loudly instead of
    hanging the run. The stop is escalated too: `sudo kill` ends the
    app's group and `sudo pgrep -g` proves it empty within the 5 s
    budget — a group that survives fails the run (the recorded deviation
    from the same-uid stop's tolerance). The engine refuses `DC_APP_USER`
    where the wall would be theater: off POSIX, on a root engine, or
    naming the engine's own user; an unknown user fails through the
    app's own exit path. The engine also makes its measure, report and
    snapshot folders `0700`, and `measure.prepare` stages copies of the
    login states and fonts, so the measuring child reads no project file
    while the app is up.
  - **Why user separation, not file permissions.** Same-uid ownership or
    mode tricks are advisory against an app that can run the engine's
    own interpreter, and on this runner the user is one `sudo` away from
    root. Only a separate user makes the engine's files genuinely
    unreachable. *Not chosen:* a separate upload job alone (measuring
    happens beside the running app — the verdict inputs are written
    mid-run); making `DC_APP_USER` a project config field (the customer
    must not choose its own guard's strength).
  - **The start-command contract, extended.** The command must keep the
    app running in the foreground and answer at `app_origin` (M3b); run
    as `dcapp` it must also need no privilege and nothing outside the
    project's checkout (an unprivileged port, project-relative paths).
  - **Limits, accepted.** The app still shapes what it served: the three
    uploaded files are readings of the app's own behavior, so their
    readers keep treating them as untrusted (the hand-over above).
    `sudo` itself remains trusted infrastructure. A user name that does
    not exist in an environment changes which wall holds; the dry-run
    job exercises the real one on every pull request.
- **CI proves the hand-over** (`design-compare-dry-run-check`). R-G1 asks
  for the same outputs as a local run. After the dry run, the job runs the
  engine plainly on the same two commits with the same run values, then
  downloads the artifacts, one folder each, apart from the run's folders
  (a shared folder would compare a file with itself), and compares
  (`scripts/compare_dry_run_outputs.py`): the comment byte for byte; the
  data file with key order and types, apart from `as_of`; the report apart
  from picture payloads, with at least two non-empty pictures; and at
  least one screen compared. Only `as_of` is tolerated because the sample
  keeps no refresh manifest; adding one would make age lines differ across
  UTC midnight. The job is locked down like the dry run and the contract
  pins every step. "Same" means files and findings (owner, 2026-12-03);
  byte parity across machines is M6c's (DC-22). The correlation record is the
  workflow's alone: a local run writes none.
- **Re-runs, a limit.** A manual re-run posts nothing (M7b) but replaces
  the report behind the older comment's link, and one that fails before
  the engine leaves the first attempt's files on the run (whether those
  stay listed is a DC-26 fact).

Requirements: `.requirements/20261203T145014Z_m6b_workflow_uploads/REQUIREMENTS.md`
· Step: `.system_design/steps/m6b_workflow_uploads.md`

**Resolved (DC-24, 2026-11-30):** the caller installs as
`.github/workflows/design-compare-caller.yml` (owner decision) — no clash
with the reusable workflow — and the receiver acts only on runs it
dispatched: the dispatch-origin gate in M7b below.

Requirements: `.requirements/20261127T194324Z_m6b_reusable_workflow/REQUIREMENTS.md`
· Step: `.system_design/steps/m6b_reusable_workflow.md`

## M4a — a status per screen and the export's age on every run (DC-15)

The judge now answers two questions a reader asks of every run. *How
close is each screen to the design?* Every map screen gets a
convergence status — `differs`, `no differences in the measured part`
or `not measured` (R-D1). *How old is the design we compare against?*
Every canvas gets its export's age, from the recorded refresh
manifest, and, when the bundle no longer matches that record, the
pages that changed (R-D2). Both are advisory: no status, age or changed
page changes an exit code. Both are recorded in the single
`fidelity.json` (M4a first recorded them in the `summary.json` rollup
M4c replaced) and the
staleness is printed on every run as well, because J1's trigger is "a
run's staleness line reminds the owner the export is old".

| Record | Fields |
| --- | --- |
| `convergence[]` | `title`, `state` when the map screen has one, `status` — one entry per map screen, in map order |
| `staleness[]` | `canvas`, `refresh_manifest_path`, `refresh_manifest` (`missing`, `unusable` or `recorded`); `problem` when unusable; `export_date`, `age_days`, `design_refreshed`, `changed`, `added`, `removed` when recorded — one record per canvas, in canvas order |
| `as_of` | the run's date, UTC |

The status folds a screen's verdicts across browsers. The staleness
pairs each canvas's bundle with the manifest M1 already records and
compares (`ingest record`, `ingest check`).

Decisions recorded so the next reader does not mistake them for
accidents:

- **A canvas's refresh manifest lives at `refresh-manifests/<canvas>.json`,
  at the project root** (flagged for owner review). The journeys fix
  no place for it and R-F1's config field list is closed, so the place
  is a convention the engine derives, as it derives a canvas from its
  folder. Not inside the export folder: J1 step 2 replaces the
  checked-in export, and a record replaced with it would turn the one
  run that most needs "which pages changed" into "export age unknown".
  Not a config field: there is exactly one record per canvas and its
  path follows from the canvas name, so a field would be one more thing
  an installer can get wrong. The file is optional and the config's
  field set is unchanged.
- **A missing record is a fact, not a failure.** The record reads
  `missing`, the line names the file that is absent, and the exit code
  is unchanged: a project has no record until its first accepted
  refresh (R-A3) and R-G2's list of loud prerequisites does not include
  one. Without a record the bundle is not read for staleness, so a
  project that never records one runs exactly as before.
- **An unusable record is reported, never fatal** (flagged for owner
  review). A record that is not JSON, is not an object, carries an
  unknown `schema_version`, a `pages` that is not a mapping or an
  `export_date` that is missing or not exactly `YYYY-MM-DD` reads `unusable` with a
  `problem`, and the line says so on every run until the record is
  made again. Staleness is advisory (journeys, Branch 2: "no hard
  limit"), no verdict depends on it, and a record written by a newer
  engine must not redden every pull request of a project pinned to an
  older one. Not chosen: exit 2 as for a broken map — a broken map
  changes the verdicts, a broken record only hides an age. A design
  bundle that cannot be unpacked is still exit 2, as in the digest
  stage, because every stage after it depends on it.
- **The judge computes both, not the run command.** R-D1 names the
  judge, one module writes the report folder, and the judge's own
  command line then shows the same lines as a full run. The cost is a
  second unpack of each canvas that has a record. `judge.py` loads
  `ingest` by path, as it loads `config`, because its tests load it
  without the engine folder on the path.
- **The age is the recorded export's.** A manifest records a date, not
  a time, so the age is the whole days between that date and the run's
  date (UTC), never clamped. After a refresh the bundle on disk is
  newer than the record; until the refresh commit re-records it, the
  line shows the old date beside "design refreshed — review the
  findings" (R-A3: later runs keep flagging). A record dated after the
  run gives a negative age rather than a hidden one.
- **`not measured` is every screen without a verdict**: unmarked,
  without a counterpart, skipped, a broken record, or no measurement
  at all. R-D1 has three words, so the predecessor's "could not be
  compared" is not a fourth; DC-16 words the per-browser reasons from
  the verdicts it already has.
- **An error in one browser does not hide another browser's match** (v1
  runs one browser, so this is for later). Ranking an error above a
  match would turn a screen that one browser measured clean into
  "not measured".
- **The status is recorded and not printed.** The line the journeys ask
  for is the staleness one; wording a status is the plain layer's job
  (DC-16).
- **Changed pages are listed per canvas.** A page is tied to a screen
  by its title alone, and whether titles are unique across canvases is
  the limit M3b inherits from M2 (DC-13); until it is answered the
  record lists titles under their canvas and DC-16 attaches them.
- **The line reuses M1's words.** The judge prints what
  `ingest.compare` says for the same fact ("design unchanged";
  "design refreshed — review the findings; changed pages: …") after
  the date and the age. The line and the record name the record by its
  project-relative path only: the report folder's files are uploaded
  (DC-32) and these lines reach the pull request comment (DC-16).
- **The date is injected.** `judge.run`, `judge.main`, `run.run_judge`,
  `run` and `main` take `today`, as the run command takes
  `startup_seconds`; without it the judge reads the UTC clock once per
  run.
- **The run command passes the judge's lines through.** M6b collapsed
  the judge's standard error into one line; it now prints one line per
  line the judge said and still one line for a failure. Order: the
  digest lines, the judge line, the staleness lines, the "nothing was
  measured" notice.
- **`SCHEMA` stays 2.** The three fields are additive and nothing is
  renamed; the versioned contract, its test and the retirement of
  `summary.json` are M4c's (DC-17).
- **The sample project has no record.** The dry-run pin must be the
  same bytes on any day and an age changes daily; its output gains one
  "export age unknown" line, which is also what a new installer sees
  first.
- **`ingest record` and `ingest check` are unchanged.** Their
  `--manifest` stays explicit; the runbook names the path. Defaulting
  it to the convention is a possible follow-up, not needed for R-D2.

- **The two names of a canvas's record mirror `map_path` and
  `map_file`.** The canvas carries `refresh_manifest_path` (the
  project-relative string) and `refresh_manifest_file` (resolved); the
  staleness record's `refresh_manifest` field is that manifest's
  three-word state (`missing`, `unusable`, `recorded`) — the shared
  word is deliberate: one thing, two sides.
- **Staleness is computed before anything is written or printed.** A
  bundle that cannot be unpacked at all still fails the run (exit 2,
  the canvas named) having written no summary and printed no staleness
  line — the M3c rule that a failed run leaves nothing readable holds.
  Such a bundle fails a `run.py` run earlier still, in its digest
  stage (exit 1), so the judge's own exit 2 is reachable from the
  judge's command line alone.
- **The recorded date is read strictly.** M1's writer accepts any
  `date.fromisoformat` form, which on Python 3.12 includes compact
  (`20261125`) and ISO-week dates; the judge accepts only
  `YYYY-MM-DD` and treats anything else as an unusable record,
  echoing the recorded string verbatim. Tightening the reader, not
  the writer, is deliberate: a manifest is written once by hand and
  read on every run.
- **Page titles are safe to print.** Ingest refuses invisible
  characters in the titles it reads (M1b), but a removed page's title
  comes from the recorded manifest, so the staleness line still replaces
  control and line-separator characters (the alphabet the map title rule
  refuses) — one canvas stays one line; the record keeps the titles as
  they were, which JSON escapes.
- **The judge words `problem` itself.** Ingest's error strings embed
  the path they were given; the judge re-words them, so no absolute
  path reaches the record or a line.
- **Why two canvases cannot share a record.** Canvas names come from
  export subfolders (M6a's enumeration), and the derived name only
  appends `.json`, so a shared record would need two equal folder
  names, which enumeration never allows; case-only pairs cannot
  coexist on a case-insensitive volume and need no guard on a
  case-sensitive one.
- **The convention advertises itself.** Until a record exists, every
  run's "export age unknown: no refresh manifest at
  refresh-manifests/a.json" line names the path — that line is the
  installer-facing surface. The convention's written home is the
  private repo's refresh runbook, updated when the owner accepts a
  first refresh (a hand-off for DC-16's wording and the owner).

**Hand-offs.** DC-17 carries `as_of`, `convergence` and `staleness`
into `fidelity.json` unchanged (its comment 12724). DC-16 words the
status per screen, treats page titles as untrusted text and attaches
changed pages to screens once DC-13 answers the title question (its
comment 12716); its wording also gives the record convention its
written home in the owner's refresh runbook. M6c's byte parity injects the date in its tests and ignores it in the dry-run check:
`as_of` and `age_days` differ between runs of one commit on different
days by design. DC-13: a skipped or failed measurement makes its
screen `not measured`. The board has no "blocked by DC-15" link for
DC-16 or DC-17 although both read these records.

Requirements: `.requirements/20261129T152306Z_m4a_status_staleness/REQUIREMENTS.md`
· Step: `.system_design/steps/m4a_status_staleness.md`

## M4b — the report and the comment a person reads (DC-16)

The engine grows its two reader-facing outputs. `engine/report.py`
(adapted copies of the predecessor's report builder and comment
renderer, one module) parses the run's records — the measure files
through `engine/plain.py`'s parsers and the judge's single `fidelity.json`
(M4c; a version it does not know is refused) — and writes `design-report.html` and
`comment.md` into the out-dir. The measuring stage captures the
pictures. Data flow: the judge writes its records unchanged in
meaning (one additive field, below) → the report stage reads them and
the measure dir → both files land in the out-dir; `run.py` clears a
stale pair at run start, so a failed run leaves nothing old to read.

Decisions recorded so the next reader does not mistake them for
accidents:

- **The pictures come home, on the measuring stage's terms.** The
  driver captures both sides of every measured screen (app side after
  the route/landmark asserts, design side after ready/fonts/settle,
  both before regions are measured), full page, CSS-pixel scale,
  animations disabled, caret hidden — the predecessor's recipe, which
  keeps every outline's arithmetic over the same geometry the regions
  were measured on. The record names the files (`images`; the record
  schema stays 2 — additive, the M4a precedent). Names are
  engine-generated (browser + address, slugged, digest suffix):
  schema 2 has no screen id to name them after. A failed capture
  fails the screen — the stage's all-or-nothing rule unchanged —
  because a silently picture-less report is a worse fault than a red
  run. The capture geometry is pinned against the record's `page_box`
  by the measure-record contract test, and a picture whose geometry
  disagrees is vetted out at render with the visible note, like an
  unreadable one: no outline may ever sit on a picture of a different
  size or scale.
- **One module renders both outputs, through the plain layer.**
  R-D4's "the report and the comment cannot disagree" is a parse-time
  fact, not a review-time hope: one parse, one model, two renderers,
  sentences built by `engine/plain.py` only. The predecessor's caps,
  budget, CSP-with-one-hashed-script, escape-everything trust model
  and picture vetting carry; its 12 MiB file cap and its
  add-pictures-until-the-cap budget carry with them. Its
  project-specific prose ("Claude Design", "the console") does not:
  the copies are re-worded project-agnostic (R-F1), and the
  project-agnostic contract keeps hunting the old strings.
- **The marker's values ride env on the workflow's engine step**
  (owner decision D-1). The M6b precedent already moves values by
  env, the workflow's inputs already carry the triple, and the
  contract test pins the four mappings literally — including the run
  URL, spelled `${{ github.server_url }}/${{ github.repository
  }}/actions/runs/${{ github.run_id }}`, so the comment's link cannot
  drift from the receiver's lines. Locally (no env, or an empty
  value, which counts as missing) `comment.md` is written without
  the marker: no placeholder triple is ever invented, because a
  made-up installation could collide with a real PR's marker if a
  local file were ever pasted by hand; the receiver only ever posts
  workflow artifacts, which always carry the real triple.
- **The run URL replaces the v1 artifact link** (owner decision
  D-2). The engine renders `comment.md` before any upload exists, so
  the artifact id is unknowable at render time; the run URL is the
  only stable link, and the receiver's own failure and fallback
  lines already speak in run URLs. The workflow-assembled URL is
  trusted context; a locally planted value lands only in a local
  file nobody posts.
- **The comment lists every map screen, differing screens first** —
  the predecessor's set. Marked-only would hide an unmarked screen's
  `not measured` status, and R-D1's three words are meant to be
  read. The fold rule is the predecessor's: whole sections dropped
  from the differing-first order (matching screens dropped first),
  room reserved for the footer and the closing sentence, the
  remainder counted in an "and N more screens in the report" line
  before the footer. A section's difference lines are capped at four. The page
  lists live inside the quoted staleness lines: those may use the room
  the sections leave (and always up to half), and a line that still
  does not fit is cut with a visible note. A map screen no browser
  has a result for is listed from the convergence records, and every
  screen is labelled by title and state; a state is a list of steps, so
  it is worded (`select "Empty"`) and capture names hash its JSON.
  The page's 50-screen cap takes differing screens first (map order
  kept), so a late difference is never the one left out; the comment
  folds over every screen. Blocks, texts and clicks in the comment are
  the largest figure any compared browser saw, per side (the
  predecessor's rule), and a browser with no verdict is named.
- **The staleness line has one composer.** M4a's lines are composed
  at print time from record fields; a reader that re-composed them
  could drift from what the run said. The judge now records each
  canvas's printed line verbatim as an additive field of its
  `fidelity.json` staleness record (no version bump), and both outputs
  quote it — the L2 pin holds
  comment line == printed line because they are the same string,
  not two renderings of one record. In the comment each quoted line sits in a code
  span, byte-equal inside it: the line holds raw page titles, and a
  code span stops mentions, links and markup without recomposing it.
  Titles for attachment come from the records (raw), never from
  printed lines, and staleness page titles are escaped for HTML and
  Markdown like any other untrusted string: a removed page's title never
  passed the title rule, and the export is checked out at
  the PR head, so a PR can plant a hostile title that reaches a
  bot-posted comment.
- **A planted `@` gets a zero-width space, not a backslash.** GitHub
  looks for mentions after Markdown has removed backslashes, so `\@name`
  still notifies (checked 2026-12-03; third-party reports, no official
  GitHub page). A zero-width space after every `@` stops it and renders
  the same. Square brackets, backticks and backslashes are escaped so a
  title cannot plant a link.
- **Nothing in the project's text becomes a link** (DC-32, owner
  2026-12-03). GitHub links a bare web address and an issue reference by
  itself, so a title could put a link under the bot's name. A zero-width
  space inside each trigger (`://`, `www.`, `#1`, `GH-1`, `CVE-1`,
  `GHSA-`, letters in any case) stops it and reads the same (checked with
  GitHub's own renderer, 2026-12-03). The report page needs no change: its
  escaped text is never auto-linked. Limits: a commit id (7 or more
  characters matching a real commit; breaking hex-looking words was not
  judged worth it, the link can only reach a commit), a repository's own
  custom reference patterns, and a region label shaped like a reference
  (region sentences must stay word for word equal to the report's).
- **A changed page attaches to its screen by title; the canvas list
  stays.** DC-13 settled the question M4a deferred: a marked
  screen's title resolves to exactly one canvas or the run fails, so
  the attachment is unambiguous. A screen whose page is in its
  canvas's `changed` list reads "design refreshed — review the
  findings" with the page named (J1 step 3's wording); pages with no
  matching screen remain listed under their canvas.
- **The run stays silent about the report.** The sample run's
  console output is pinned byte-for-byte; the report stage adds no
  line on success and one line on failure (exit 1, the run command's
  failure code).
- **The browser check lives in the engine.** `engine/report.spec.ts`
  is an adapted copy of the predecessor's report spec, run against
  the sample run's report in Chromium, Firefox and WebKit plus the
  canaries; locally toolchain-gated, and a required check in CI's `report-browser-check` job since M6c. The
  predecessor's spec and every other `e2e/` file stays byte-untouched
  — the CI contract pins them where they are.
- **A new suite joins CI the pinned way.** `ci.yml` pins its suite
  list and the CI contract test pins it both ways, so
  `tests/unit/test_engine_report.py` is registered in both files in
  the change that adds it — a suite absent from either silently
  never runs.

**Hand-offs.** DC-32 (done) uploads both files flat — each at its
artifact's root: `design-report.html` in `design-compare-report`,
`comment.md` in `design-compare-comment` (the member the receiver reads
by name); the closing sentence's instruction assumes that layout. M6c moved
the report browser check into CI. DC-19 completes the master R-D3 AC
with the token subsection; master R-D4's "ends with" is implemented
here as "ends its per-screen section with" (footer and closing
sentence follow — the predecessor's shape), flagged for the master
spec's owner.

Requirements: `.requirements/20261130T211834Z_m4b_report_comment/REQUIREMENTS.md`
· Step: `.system_design/steps/m4b_report_comment.md`

## M3b — the measuring spec: TypeScript measures while the app runs (DC-13)

The engine grows its tape measure. `engine/measure.py` (Python, the
stage) hands `engine/measure.ts` (TypeScript, the collector and
Playwright Test driver) a plan JSON through `DC_MEASURE_PLAN`: the
config's app origin, the resolved viewport, the font source, and every
marked map screen with its own render manifest (M2) and, when seeded,
its persona's storage-state file. The driver opens each design offline
with `openPage` and each app page in its own context, measures regions
(boxes, composited colours, container children), blocks, texts, page
heights, coverage inputs and where clicks lead, and writes one
`<browser>.measure.json` per configured browser in exactly the M3c
record shape. `run.py` calls the stage between the digests and the
still-up check; the judge's place is unchanged. All nine owner
decisions were approved 2026-11-29 (REQUIREMENTS §2.7).

Data flow: config → map pre-flight (personas must have login-state
files, or the run stops **before the app starts**) → spawn app →
readiness → digests → plan (titles unique across canvases) → Node
child → stop app → judge.

Decisions, with the why:

- **A TCP readiness check replaces the 5-second window** (the seam M6b
  recorded). "Started" now means the app answers a plain
  `socket.create_connection` on `app_origin`'s host and port within
  60 s, while a quitting app keeps today's failure. Why TCP and not an
  HTTP request: the engine's fetch-client ban (`urllib.request`,
  `http.client` and friends banned under `engine/`) exists so engine
  code never talks to the internet; a loopback TCP connect is a liveness
  probe, and `socket` is deliberately outside the ban — no amendment
  needed. Why a config address at all: without one the stage could only
  guess where the app answers, and "still running after 5 s" was never
  "ready".
- **A browser with no measurement fails the run** (DC-21's open
  question, decided here). Before DC-13 the judge ended a
  nothing-measured run green with a note, which is right when nothing
  writes measurements; now the stage itself is a required part of every
  run, so a configured browser without its file means the stage broke,
  not that the project is incomparable. A map with zero marked screens
  still writes empty files: the stage ran; the judge says 0 screens.
- **One test, one file, all-or-nothing.** The spec is a single
  Playwright test that loops over the plan's screens, catching each
  screen's failure, and writes the file only when every screen
  measured; the aggregated error names every failed screen (title,
  state, reason) so one run surfaces every stale selector at once. The
  timeout scales with the plan's screen count. Why not the
  predecessor's per-screen part files and merge: with measuring a
  required stage, a partial file must never exist (a failed run must
  leave nothing old to read), and the merge existed to protect the
  measurement from a slow click-through — navigation is best effort
  (`NavigationUnavailable` and non-GET requests leave no navigation
  data, never a red run) and so no longer needs its own file.
- **Nothing is "skipped".** The predecessor recorded phone projects as
  skipped; v1 configures only `chromium`, and a screen that cannot be
  measured fails the run instead (R-C3: a stale design selector is a
  stale map, never a finding). The `skipped` status stays legal in the
  record shape for future producers.
- **The plan is a file, not argv.** Python writes the plan and the
  render manifests into a temporary directory and passes its path by
  environment variable; the child command stays short and
  Windows-quoting-proof, and the manifests (one JSON per screen) never
  cross a command line. The child runs under a screen-scaled time
  budget; an overrun is killed and fails the run with its output tail,
  so a hung browser cannot hang a run (the job's own timeout would
  otherwise be the only stop).
- **Viewports resolve once, in Python.** The config's optional
  `viewport` (default 1280×720) is the project default; a screen's map
  `viewport` overrides it; both sides of one screen always measure at
  the same size, with `deviceScaleFactor 1`, `en-US`, `UTC` and `light`
  fixed by the engine (the frozen clock does not freeze the time zone).
  `viewport` and `nav_scope` join map schema 2 as marked-screen keys —
  they parameterize measuring, which is why M3a deferred them here.
- **Titles must be unique across canvases** (DC-11's question, decided
  here). A marked screen's title resolves to exactly one canvas or the
  run fails naming both; the alternative (a canvas field in the
  address) is machinery no real project has asked for yet, and the
  render manifest is already keyed by title within one bundle.
- **Login state by persona.** A seeded screen opens the app through the
  storage-state file keyed by its persona in
  `login_storage_state_paths` — the map names the persona, the config
  names the file, and a persona without a file fails before the app
  starts (config-relative validation, like every other path). The
  sample re-keys `owner` → `active`: a login state that no persona can
  reach was a fixture gap, not a design.
- **The app page is watched, never answered.** The engine routes
  nothing on the app side (the predecessor answered one portal poll —
  project-specific, dropped). It freezes the clock before `goto`,
  requires status < 400, the `main` landmark, and that the page ends on
  the mapped route — with one approved exception: a redirect that only
  appends the folder's trailing slash (`/alpha` → `/alpha/`, the sample
  server's own redirect) is the same page. Any other redirect (a login
  bounce, an error page) fails the screen, because measuring the wrong
  page silently would poison every finding.
- **The collector is the predecessor's, minus the project.** Boxes,
  composited background and border colours, child counts, blocks, texts
  (h1–h6, button, label — the project's own link selectors are dropped;
  links are covered by the click-destination check), read-only page
  navigation, click-through design navigation with fingerprint landings
  and restores: all carried with their caps pinned to the judge's by a
  contract test. Dropped: PNG captures and width checks (the report's
  pictures are DC-16/DC-32's call), the external-font audit, mask
  selectors, the phone skip, and the part/nav file machinery.
- **The sample becomes measurable.** The committed bundle is the
  generator's probe build, now mounting under `#dc-root` (as the real
  runtime does) and drawing the `.sample-banner` the map's `prepare`
  hides — both shell-level, so the pinned digest is unchanged and every
  ingest fixture stays byte-stable. One sample-map selector is fixed
  (`card`'s design side names the `<p>` inside `<sc-if>`); the config
  gains `app_origin`. The engine command on the sample now prints the
  digest line plus the measured judge line — `1 project, 1 screen
  compared, 8 findings`, coverage 10.1% — pinned and proven
  byte-identical across runs.
- **The run is resolved before anything is handed to the child.**
  `run.py` resolves the project root and both run folders to absolute
  paths: the measuring child runs with the engine folder as its working
  directory, so a relative `project_dir` (the workflow's own `.`) or a
  relative `--measure-dir` would otherwise point the child at the wrong
  tree. Found by running the workflow's exact command on Windows, not
  by reading code.
- **The collector fixes one predecessor bug, flagged.** The
  predecessor's unpainted-block check read the grandchild of a listed
  region against its own documented rule ("the direct children of a
  listed container are collected even without their own paint", in the
  docstring and the inline comment alike). The port keeps the
  documented rule — direct children count — and the owner reviews the
  deviation at the PR. The judge's printed numbers shift with it
  (more blocks classified as covered); verdicts do not.
- **Withheld navigation is repeated on green runs.** The stage prints
  the child's `navigation withheld` lines even when the run is green,
  so a screen with no click data says which screen and why where
  people read the run.
- **The workflow carries the toolchain.** The reusable workflow gains
  `actions/setup-node` (SHA-pinned, `node-version: "24"`, no cache —
  the workflow's cache-mode is none), `npm ci` in `engine/` and
  Playwright's Chromium between Python and the engine step — the
  engine's product fact: running it needs Node ≥ 20 and a browser, and
  installers get both from the workflow. `ci.yml`'s Python unit job
  runs the Python suites only (M6c's `engine-browser-tests` and
  `report-browser-check` jobs hold the TypeScript browser tests, and the unit job
  installs Node and Chromium so the Python suites that drive the real engine run);
  those suites probe for the toolchain and skip with a stated reason where
  it is absent — except in CI, where `DC_REQUIRE_TOOLCHAIN=1` turns that
  skip into a failure. The dry-run job was the measuring stage's first Linux
  run; the renderer's network seal is now also proven by the browser suite on Linux.

Limits (stated, not hidden): the app side is not layout-settled the way
the design side is (a page that animates forever would fail a strict
settle; fonts are waited to loaded instead); the exact-output pin for
the sample engine command runs where the toolchain exists — locally and
in the dry run's pipeline success — and is fully pinned in CI since
M6c; a real project that shares one title across canvases will
force the canvas into the address (a deliberate future schema change,
not a silent one).

Requirements: `.requirements/20261129T215540Z_m3b_measuring_spec/REQUIREMENTS.md`
· Step: `.system_design/steps/m3b_measuring_spec.md`
## M7b — the receiver service (DC-24)

A thin, stateless Python service behind the app's webhook URL (deployed
to Cloud Run by M7c; this ticket builds and tests the service). One
endpoint takes every delivery; every delivery is signature-gated
(`x-hub-signature-256`, constant-time; anything else → 401 before any
parsing or API call). Three flows: **installation** `created` /
`installation_repositories` `added` → one welcome pull request per
repository (the rendered caller at
`.github/workflows/design-compare-caller.yml` + the skeleton at the
config path, on a new branch only); **pull_request**
`opened|reopened|synchronize` → config on the default branch → dispatch
the default-branch caller by file name (fork PRs and unconfigured repos
stay silent); **workflow_run** `completed` → resolve the PR, post the
comment artifact verbatim, or the failure line. Constants live in one
module (`app/receiver/contract.py`): caller path, welcome branch/title,
correlation names, the comment artifact name `design-compare-comment`,
the machine-marker format, the failure/fallback wordings, the
permission set, the body limit.

Decisions recorded so the next reader does not mistake them for
accidents:

- **The receiver acts only on runs it dispatched.** The caller's path
  alone does not identify the receiver's runs: anyone with Actions
  write can hand-dispatch the caller with attacker-chosen inputs and a
  hostile `comment.md`, which would mint bot comments on any pull
  request. The completed run's origin (the delivery's `sender`, or the
  run's triggering actor where surfaced) must equal the configured app
  bot login; unverifiable origin fails closed. The exact live value for
  an app-dispatched run is verified at DC-26 before staging — until
  then the gate suppresses every live verdict post, the accepted staged
  cost of failing closed. Manual re-runs (by anyone) post nothing; a
  fresh verdict comes from the next receiver dispatch.
- **The correlation record binds to the run id, not the attempt.**
  GitHub's "re-run failed jobs" re-runs no successful step, so the
  surviving record keeps attempt 1 while the completion reports
  attempt 2; attempt equality would turn that success into a failure
  line on the current head, permanently. Whether attempt-1 artifacts
  stay listed for attempt 2 is a DC-26 fact.
- **Failure and fallback lines carry the same machine marker as
  verdicts**, built from the signed delivery and the resolved PR, so
  the later success the master AC promises replaces the failure line in
  place — a bot never leaves two comments on one pull request.
- **The welcome PR is welcome-once, and its branch is healed.** On a
  redelivery after the welcome PR was merged, the receiver skips when
  both files exist on the default branch — existence, not bytes: an
  installer's pin edit or the operator's SHA bump between merge and
  redelivery must not be clobbered by an auto-reopened welcome PR (J7's
  on-request update model). A reused branch is refetched from the
  current default HEAD, which also heals the closed-unmerged case.
  Repositories of one delivery are processed sequentially in payload
  order; a large installation can exceed GitHub's 10-second window, the
  delivery is marked failed, and manual redelivery recovers it — every
  per-repo step is redelivery-safe.
- **PR resolution has three sources** — the correlation record, the
  dispatch inputs if they surface in the payload, the caller's
  `run-name` — because runs without artifacts (invalid caller,
  cancelled pending, failed record step, `startup_failure`) must still
  get the failure line. Unresolvable ⇒ logged, nothing posted (a forged
  record must not move any other pull request's comment). Comment
  identity: the PR's comment list is scanned, pagination included, for
  the receiver's marker triple; found → PATCH in place, else create.
- **PR conversation comments are issue comments**, so the app requests
  the Issues permission (owner-approved 2026-11-30; the manifest, its
  contract, master R-H4 and the runbook move together, as the
  Workflows permission did). The receiver's required set equals the
  manifest's `default_permissions` minus metadata (auto-granted, not
  requestable).
- **The engine pin the welcome PR carries is deployment configuration**
  (operator-set repository + SHA), not an engine-repo read: a
  customer's installation token cannot read the private engine
  repository, the service stays stateless, and J7 makes updates
  on-request. This reads master R-H1's "current engine SHA" as "what
  the operator last deployed" — flagged to the owner with the
  release-runbook rule: bump the configured SHA at each engine release.
  (Replaced by DC-50: the SHA now moves with every receiver deploy.)
- **Synchronous, no queue (v1).** Flows are 3–9 API calls inside the
  10-second window; a missed delivery is recovered by manual
  redelivery (R-H7), every handler is idempotent under sequential
  redelivery, and concurrently duplicated deliveries converge via the
  caller's per-PR concurrency group and the marker-based comment
  update. Identity: app JWT (RS256, ≤10 min) → 1-hour installation
  token per delivery; no `GITHUB_TOKEN` anywhere (grep contract).
  The write guard (R-H8) wraps every mutating call: only the caller
  file on the welcome branch under `.github/workflows/`, no deletes,
  no merges, no other branch creations.

Hand-offs: DC-32 (done) uploads the comment artifact under the pinned name
(`design-compare-comment` / `comment.md`; all three names are in M6b, "The
hand-over"); DC-16 renders the pinned
marker into every comment it renders; DC-26 verifies the five parked
facts; DC-33 swaps documented payloads for real recordings and runs the
live cases; DC-25 deploys.

Requirements: `.requirements/20261129T220531Z_m7b_receiver/REQUIREMENTS.md`
· Step: `.system_design/steps/m7b_receiver_service.md`

## M7c — Cloud Run staging deploy + staging J0 run (DC-25)

The receiver service goes from "built and tested" to "deployed": a
container image (`app/Dockerfile`), an operator runbook
(`app/DEPLOY.md`) for the one-time staging deploy, and the two
workflow fixes the first real project exposed. The J0 install journey
(install → welcome PR → merge → config → first PR → verdict comment)
is the operator's, executed from the runbook's checklist — this ticket
ships everything the journey needs and nothing it does not.

Decisions recorded so the next reader does not mistake them for
accidents:

- **The image copies only `app/receiver/` and pip-installs only
  `cryptography`.** The receiver's every other import is stdlib, so a
  requirements file would pin a single package — the Dockerfile's
  `RUN pip install` is that file, one line, where the reader of the
  image can see it. `cryptography` is unpinned, matching CI's own
  install (the repo keeps no lockfile), and the receiver contract
  suite exercises the JWT path against the version CI installs, so a
  breaking release surfaces there before any rebuild deploys. The
  entry point is `python /app/receiver/main.py`
  by absolute path: `main.py` puts its own directory on `sys.path`,
  so its flat sibling imports resolve from any working directory.
- **uv joins the reusable workflow, not the project's setup.** The
  first project's `app_start_command` is `uv run …`, and `uv` is not
  pre-installed on `ubuntu-26.04`. The engine already runs arbitrary
  start commands; what was missing is a tool on the runner's PATH, a
  workflow concern, so `astral-sh/setup-uv` (SHA-pinned, cache off to
  honour `cache-mode: none`) sits between the browser install and the
  app-user preparation in both the reusable workflow and the dry-run
  check — the check's parity rule now covers it, so the two cannot
  drift.
- **`app_start_seconds` in the project config.** A 60-second
  readiness budget is the engine's constant; the first project's cold
  `uv` build needs 70–90 s, and no constant can serve both a warm
  dev server and a cold build. The config already carries
  project-specific facts (`app_start_command`, `app_origin`), so the
  readiness window joins them: optional integer ≥ 1, absent ⇒ the
  60 s default, the run's caller-level override still wins when the
  config says nothing. `CONFIG_SCHEMA_VERSION` stays 1 — additive
  optional fields have never bumped it (`site_hosts`, `viewport`
  set the precedent), and no engine release exists to be
  incompatible with.
- **The Dockerfile exists in this PR; the deploy does not.** The
  webhook URL the app registration must carry is only knowable after
  the operator runs the deploy, and the runbook (not the repo)
  records the operator's project, region and secret values. The
  hand-off is explicit: DEPLOY.md step 6 is the placeholder → real
  URL swap REGISTRATION.md promised, with
  `app/manifest.json` and its contract test updated in the same PR.

Hand-offs: DC-26's parked facts gate the live verdict posts inside J0;
DC-33's campaign re-proves them against the real service. The engine
pin (`DC_ENGINE_REPOSITORY` / `DC_ENGINE_SHA`) is bumped per engine
release per DEPLOY.md's update rule. (Replaced by DC-50: it moves with every
receiver deploy.)

Requirements: `.requirements/20261208T221000Z_m7c_cloud_run_staging/REQUIREMENTS.md`
· Step: `.system_design/steps/m7c_cloud_run_staging.md`

## M7d — semantics verification (DC-26)

The six facts M7b hedged are resolved against the live app. Three
manifest-flow facts from DC-23 are added in comment 12668; three DEPLOY.md
issues found during the 2026-12-09 staging deploy are folded into scope
(comment 12963).

**Registration-flow facts (confirmed).**

- **GitHub accepts a non-resolvable webhook host** at registration time:
  `https://placeholder.invalid/webhook` was accepted in the 2026-12-09
  registration — the RFC 6761 `.invalid` TLD guarantee is honoured.
- **Redirect `code` semantics**: single-use, expires within the
  one-hour flow bound (GitHub Docs). No live verification required.
- **Webhook-secret rotation**: settings-page overwrite works blind —
  an operator procedure, not load-bearing for the receiver.

**Receiver-semantic facts (confirmed from docs/community).**

- **`sender.login` for app-dispatched runs** = `<slug>[bot]` =
  `design-compare[bot]`. GitHub community documentation confirms all of
  `sender.login`, `github.actor`, `github.triggering_actor`,
  `workflow_run.actor`, and `workflow_run.triggering_actor` show the app
  installation bot identity when the app dispatches a workflow via an
  installation token. The origin gate (`sender == config.app_bot_login`)
  works as written; the "fail closed until verified" caveat in M7b is
  lifted.

- **`inputs` in `workflow_run` payload** = NOT present. The GitHub REST
  API schema for the workflow run object contains no `inputs` field (confirmed
  against the `2022-11-28` stable API). `run.get("inputs") or {}` returns
  `{}` in every delivery; the second PR-resolution source is a silent no-op.
  Code handles this gracefully already.

- **`head_sha` for app-dispatched runs** = the dispatched ref's tip (default
  branch HEAD), NOT the PR head SHA. GitHub Docs: "For `workflow_dispatch`,
  `GITHUB_SHA` is the last commit on `GITHUB_REF`", and the receiver
  dispatches with `ref = default_branch`. Consequence: `list_runs_for_head(
  full_name, pr_head_sha)` never finds app-dispatched runs, so the R4 dispatch
  skip is a no-op for redeliveries. The concurrency group (`cancel-in-progress:
  true`) in the reusable workflow provides the safety net: a re-dispatch
  cancels the current run and starts fresh with the same inputs, producing the
  same result. No code change; comments updated in `dispatch()`.

- **`installation_repositories` `selected → all`** = `repositories_added` is
  empty when the selection mode changes from `selected` to `all` (GitHub
  webhook docs). Receiver skips such deliveries (empty array guard in R3).

- **Redelivery GUID reuse** = confirmed, documented, non-load-bearing (R9).

**Facts pending live evidence (scope not closed).**

- **`run-name` for `startup_failure`**: expected to be rendered, because the
  typical `startup_failure` scenario (invalid `uses:` path — wrong engine SHA
  in the welcome PR's caller) produces a workflow run from syntactically valid
  YAML with fully supplied inputs. GitHub would evaluate `run-name` before
  attempting to load the reusable workflow. If confirmed, the third
  PR-resolution source (`_RUN_NAME` regex) is the only fallback for such runs.
  Live evidence required: trigger a `startup_failure` by deploying a caller
  that pins a non-existent engine SHA and inspect `workflow_run.name` in the
  webhook delivery log.

- **Artifact retention across re-run attempts**: expected that
  `GET /repos/{r}/actions/runs/{id}/artifacts` still lists attempt-1 artifacts
  for an attempt-2 completion (supporting the M7b design decision not to
  require attempt equality). Live evidence required: re-run a failed job and
  confirm the artifact list.

**DEPLOY.md fixes (folded from comment 12963).**

Three issues found during the 2026-12-09 staging deploy:

1. **Step 4 build command.** `gcloud builds submit --tag <tag> --file
   app/Dockerfile .` fails: `--file` is not a recognized flag of `gcloud builds
   submit`, and a bare `--tag` only works when the Dockerfile is at the workspace
   root. Fix: a new `app/cloudbuild.yaml` with a Docker build step sets `--file
   app/Dockerfile` explicitly; step 4 updated to `--config app/cloudbuild.yaml
   --substitutions _IMAGE=<tag>`.

2. **GET /healthz intercepted.** Cloud Run's front end intercepts `GET /healthz`
   and returns a 1568-byte HTML 404 before the container. The correct smoke test
   is `POST /webhook` with an empty JSON body → `401` (unsigned request rejected;
   container reachable). The receiver's `/healthz` handler is kept for local use.

3. **Routing propagation delay.** A fresh GCP project's Cloud Run front end can
   take 5–30 minutes to propagate routing. During that window every request
   returns a Google HTML 404, indistinguishable from a broken deploy. A warning
   with the `gcloud run services describe` readiness check now precedes step 6.

Requirements: `.requirements/20261209T183015Z_dc26_semantics_verification/REQUIREMENTS.md`
· Step: `.system_design/steps/m7d_semantics_verification.md`

## M4c — one versioned agent contract, `fidelity.json` (DC-17)

The report folder held N+1 files: a `<browser>.fidelity.json` per
measured browser and a `summary.json` rollup — two names for one
output, inherited from the predecessor whose comment poster read the
per-project files. The machine-readable output is now a single file,
`fidelity.json`, the versioned agent contract (R-D5, J6): an agent —
or the workflow's artifact upload (R-G1) or the byte-parity check
(R-G3) — reads one stable file instead of parsing a folder. It carries
the whole rollup and, under `screens`, the per-browser screen results
the separate files used to hold, so nothing the readers consumed was
dropped; `summary.json` and the per-browser files are retired. The
field list lives in `docs/fidelity-schema.md`, the schema document;
this section records the decisions.

| Part | Fields |
| --- | --- |
| top level | `schema_version`, `as_of`, `measure_dir_found`, `projects`, `projects_missing`, `status_counts`, `convergence[]`, `staleness[]`, `compared`, `not_compared`, `errors`, `findings`, `coverage`, `screens` |
| `convergence[]` | unchanged from M4a: `title`, `state?`, `status`, one per map screen, map order |
| `staleness[]` | unchanged from M4a: `canvas`, `refresh_manifest_path`, `refresh_manifest`, `problem?`, and when recorded `export_date`, `age_days`, `design_refreshed`, `changed`, `added`, `removed`, one per canvas, canvas order |
| `screens` | object keyed by measured browser, same order as `projects`; each value is the list of screen results the per-browser file carried, unchanged: `title`, `state?`, `verdict`, `findings`, `regions`, and optionally `reason`, `blocks`, `texts`, `navigation` |

Every field, with type, meaning and presence conditions, is listed in
`docs/fidelity-schema.md`; a contract suite keeps that document and
the written file equal (below).

Decisions recorded so the next reader does not mistake them for
accidents:

- **One file, one name** (owner decision, 2026-11-30). R-D5 says the
  machine-readable output *is* a single file; a rollup that still
  pointed at per-browser detail files would leave the output N+1
  files and the "single" in the requirement decoration. The per-browser
  split existed for the predecessor's reader, which the engine has not
  grown yet; M4b's readers parse the merged lists through the same
  plain-layer records, so the seam does not move. Not chosen: renaming
  only `summary.json` — smaller, but it keeps a folder contract where
  a file contract was specified, and it spreads the version question
  over two files.
- **`schema_version: 3`, the field named `schema_version`** (owner
  decision, 2026-11-30). The judge's output keeps its own lineage: v2
  was the per-browser files plus `summary.json`, v3 is the single
  file — so the bump itself records the breaking change, and an agent
  that parsed a schema-2 output sees the number move. The field name
  follows the repo's stamp convention (`config`, the refresh manifest,
  the render manifest all say `schema_version`). Map and measurement
  files keep `schema: 2`: their shapes did not change. The split
  departs from M3c's "one schema number" bullet (above): that rule
  bound three files whose shapes changed together in M3c; they no
  longer do. The output now changes alone, so it versions alone —
  forcing unchanged maps to rewrite their version would be a breaking
  change with no reader.
- **Breaking changes bump the version; additions do not.** R-D5's
  rule, restated so the next field lands quietly: M5's token drift
  (R-E1) will add a field to this file, list it in the schema
  document, and bump nothing. v3 reserves no `tokens: null` placeholder
  — a null an agent must ignore until M5 is a field without a meaning;
  the additive rule is the reservation.
- **`screens` is an object keyed by browser.** A list of
  `{project, screens}` records would have renamed `projects`, which
  agents already read as the flat list of measured browsers; keying by
  browser keeps that field and makes "browser X's screens" one lookup.
  Keys are in the same sorted order as `projects`, and the key order
  of the file puts the rollup first and `screens` last, so an agent
  reading the summary never wades through detail.
- **The screen results are unchanged records.** Verdict, findings,
  regions, blocks, texts, navigation move over byte-for-byte in shape
  — the plain layer (DC-16's seam, "the judge never imports it")
  parses exactly what it parsed, and the per-browser file's `schema`
  and `project` headers become redundant: the file's `schema_version`
  is the one version and the key is the one project name.
- **The retirement cleans up after older engines.** `_clear_outputs`
  removes `fidelity.json`, any legacy `*fidelity.json` and a legacy
  `summary.json` — the "failed run leaves nothing old to read" rule
  (M3c) keeps its meaning for the new file, and a `summary.json` left
  by a pre-upgrade run is deleted too: nothing reads it, but a stale
  rollup beside the contract would lie to a human. The glob pattern
  deliberately widens from `*.fidelity.json` to `*fidelity.json`
  because the per-browser pattern does not match a file named
  `fidelity.json`.
- **The contract is pinned against a real run, and the doc is pinned
  to the file.** The new suite (`test_fidelity_json_contract.py`) runs
  the judge over a fixture matrix — the measured pins call `run()`,
  the writer the command line delegates to, and the sample run is the
  script itself — covering the presence states a single
  run cannot all contain: staleness `missing` / `unusable` /
  `recorded`, verdicts `match` / `differs` / `not_compared` /
  `error`, the optional records, and the sample project's
  no-measurement run for the empty shapes. It compares the written
  files' field sets, at every level and presence state, against
  tables in the test — so a removed or renamed field fails while
  `schema_version` is 3, which is R-D5's acceptance, and the
  top-level key order is pinned too, because the byte-parity check
  (R-G3) compares file bytes. The same suite parses
  `docs/fidelity-schema.md`'s field tables and fails when a listed
  field does not exist or an existing field is not listed (the
  repo's established doc⇄code pattern: the `never_compared` and
  expected-clicks tables are kept equal the same way), and fails when
  the doc's current version is not `FIDELITY_SCHEMA_VERSION`. A bump
  without the doc, or a doc change without the constant, is
  unreachable. Known limit: a reviewed rename that updates the pin
  tables and the doc but skips the bump passes every automated check
  — review guards that case.
- **The schema document is the agents' documentation, not a second
  design doc.** `docs/fidelity-schema.md` lists every field with type,
  meaning and presence conditions, states the advisory invariant
  (findings and statuses never change an exit code) and the exit-2
  rule (a failed run writes nothing and clears the old), and carries
  the version history with the 2→3 breaking change recorded. The
  design doc records why; the schema document records what — one home
  per fact.

**Hand-offs.** DC-16's readers (report v2, `comment.md`) parse
`screens` through the plain layer as they would have parsed the
per-browser files, and escape every title they render. DC-32 uploads
this file as the `design-compare-fidelity` artifact; its consumers treat it as
controllable by the pull request's own code (comment 12724), which
the receiver already does for every artifact it reads. DC-22's byte
parity compares this one file, injecting or ignoring `as_of` and
`age_days` (M4a's hand-off stands). DC-13's measuring stage is
unaffected: the measurement files keep `schema: 2`.

Requirements: `.requirements/20261130T210832Z_m4c_fidelity_contract/REQUIREMENTS.md`
· Step: `.system_design/steps/m4c_fidelity_contract.md`

## M1b — the first project, and what its real export taught (DC-10)

**Where the first project lives** (owner, 2026-12-04, replacing "create a
private first-project repo"): inside the product's own private repository,
not a new one. The engine runs the project's start command in the project's
checkout and a workflow run holds no secret, so a repository without the
application's code could never start it. The two-repository split (Q-K)
stands: a public engine, a private project. The project's files, launcher
and map decisions are recorded in that repository's design document.

**Page titles are decoded.** A shell `<title>` is HTML text: the real export
names a page `… Usage &amp; quota`. Ingest decodes entities once, so the
title in the digest, the map, the report and the comment is what a reader
sees. Because decoding can produce characters the raw text could not carry,
ingest refuses a title holding any Unicode category C character, a line or
paragraph separator, `<` or `>` (the judge's title character rule, held to it
by a shared case list): a title is printed by `ingest check` and the readers
before the judge's own check sees it. Why ingest does not import the judge's
rule: ingest is the bottom module and imports no other engine module. A
non-breaking space stays as it is; a map that types a plain space instead
fails the map check by name. A `<title>` written over several lines holds a
line break and is refused. A numeric reference to a code point HTML itself
discards (such as `&#1;`) disappears in decoding rather than failing;
nothing invisible is left to print. A recorded refresh manifest made before this
change would flag a renamed page once; none existed.

**What the first real export showed** (renderer smoke, 31 of 31 pages,
Chromium on Windows):

- A normal render asks for **no** embedded file over the network: the page
  unpacks its own `__bundler` sections in the browser and loads them from
  `blob:` URLs. The renderer's raw-id answer is a fallback, used when the
  page's own copy of its runtime script is missing. R-B1 originally said
  "served by their normalized ids"; the master wording was corrected by
  DC-36 to reflect the blob: URL normal path and the UUID fallback.
- Nothing was refused and nothing reached the proxy sink.
- With the embedded React or ReactDOM removed, the runtime asks jsdelivr,
  the request is refused with the message that blob serving broke, and
  nothing mounts. `@babel/standalone` was not requested.
- The project font source passes with one `@font-face` rule per URL.

**One screen size per screen, seen in practice.** The old comparison drew
one design wider than its page. The engine measures both sides at one size
(M3b); the new export's fixed-width pages fit that, so nothing changed. A
design that needs a different size from its page would be the trigger to
revisit it.

**Limits found.** The reusable workflow installs Python, Node and the
engine's browser but nothing for the project, so a project whose start
command needs a tool the runner lacks cannot start there; and the app has
60 s to answer, dependencies included. Both matter first at staging (DC-25).

Two more limits came from the first real runs. The measuring stage's
failure message quotes only the last lines of the browser tool's output, which
cuts off the list of failed screens (the full list needed a throwaway wrapper
around the child process). And one engine checkout cannot run two comparisons
at once: the browser tool empties its `test-results` folder at the start of a
run, so an overlapping run deletes the first one's working files (seen as
`ENOENT` on copied trace files; 5 solo runs passed, 2 overlapping runs failed).
Separate checkouts, as CI jobs have, are unaffected. Neither is fixed here.

The first real run also showed the click check cannot read this export: the
design's menu entries are links to other files of the export (`Tokens.dc.html`),
the engine drops a link on the design's own origin, and the export carries no
file-to-page lookup. On every console screen the five menu entries read as
"only on the page" and a carried expected click can silently match nothing.
It is the project owner's call whether the engine learns to read them (a
follow-up) or the project accepts the noise meanwhile.

Requirements: the project repository (DC-10)
· Step: `.system_design/steps/m1b_first_project.md`

## M5 — token conformance: are the colours and fonts the design system's? (DC-19)

The comparison so far asks "does the page look like the design here?".
This stage asks a second, independent question: "does the page use only
the design system's colours and fonts?". The token source is the
`data-dc-design-system-vars` block each design page carries (R-E2,
settled; research §8 item 7).

Data flow: ingest's `Page.ds_vars` → the measuring plan carries it per
screen as `tokens_css` → `engine/tokens.ts` resolves it on a blank page
and reads the styles of the whole app page → a file of its own,
`<browser>.tokens.json` → `engine/tokens.py` applies the rules →
`fidelity.json`'s top-level `tokens` → `engine/plain.py` words it → the
"Token conformance" section of the report and the comment.

Decisions, with the why:

- **Membership, not pairing** (owner, 2026-12-03): drift is any value on
  the live site that the tokens do not list. Rejected: comparing each
  spot with the value the design uses there. Membership needs no
  element pairing and is what R-E1's wording says; it will not report an
  approved value used in the wrong place. The design-versus-page check
  covers part of that for background and border colours in mapped
  regions.
- **The whole page, not the mapped regions** (owner, 2026-12-03). The
  regions cover a fraction of a screen (10% on the sample); a token rule
  applies to the site, so the check reads every visible element of each
  measured screen. It will also report third-party widgets and unstyled
  browser defaults. That is accepted, not a bug.
- **A font is a family and a text style** (owner, 2026-12-03). The token
  source holds a type scale, so size, weight and line height are checked
  as one combination. A wrong family is reported once, not a second time
  as a wrong style.
- **The browser resolves both sides.** Tokens are `var()` chains, hex,
  `hsl()` and `font` shorthands; the live page reports computed styles.
  Applying each token on a blank page and reading it back yields the
  same serialisation as the page's, so Python compares strings and needs
  no CSS parser. Not chosen: parsing the block in Python — a second CSS
  engine that would drift from the browser's. "TS measures, Python
  judges" holds: `tokens.ts` reports values, `tokens.py` decides.
- **Values are classified by what they are, never by name.** A colour is
  what the browser accepts as a colour, a text style what it accepts as
  `font`. Name conventions such as `--text-*` belong to one design
  system (R-F1). Families are the one heuristic, because almost any word
  is a legal family: a value counts when it holds a quoted name, a comma
  or a generic keyword.
- **Exact match.** No `delta_e` or pixel tolerance: the question is "is
  it a listed value", and a tolerance would let near-miss hard-coded
  colours pass, which is the drift this check exists to find.
- **Kept apart from the comparison.** Token drift changes no verdict,
  convergence status, `findings` count, coverage, console line or exit
  code. Mixing them would make "differs" mean two things and would break
  the pinned status and count contract.
- **One section per run, each value once.** A wrong button colour on
  thirty screens is one fix; listing it per screen would bury the list.
- **Per canvas.** A screen is checked against its own canvas's tokens;
  a canvas without a block leaves its screens "not checked", stated.
- **Untrusted both ways.** The token block comes from the pull request's
  checkout and the styles from the pull request's app. The block is
  applied as stylesheet text on a page with JavaScript off and every
  request blocked; the judge validates every record; in the comment each
  value sits in a code span, so it cannot mention or link. A code span is
  never left empty (an empty font family is shown as `(empty)`): two bare
  backticks would pair with a later run and let the page's own text out.
  The report admits only the judge's own reason sentences, which keeps
  the section's size predictable for the comment's room reservation.
- **Tokens can never cost the comparison anything.** The check is
  advisory, so no token input may turn a run red or damage the main
  report. Three rules carry that: token data has its own measure-folder
  file (the report reads measurement files only up to 4 MiB and drops
  pictures above it); every string, list and element walk is capped, with
  the dropped amount counted and said; and a reader error or overrun
  becomes that screen's stated reason while the screen is still measured.
  `fidelity.json` is the one shared file, so the judge holds the written
  `tokens` object to 1 MiB and the report's read limit rises by the same
  1 MiB: a run readable without tokens stays readable with them. The
  HTML page's picture budget ignores the token section the same way.
- **No kind is crowded out.** Where entries must be cut, they are taken
  from each kind in turn; browser defaults produce many colour entries,
  and a cut from the end would silently drop every font.
- **Never judge against part of a list.** A token list over its bound
  leaves that kind not compared, with that reason.
- **Visibility is judged for people, not for pictures.** Content in an
  inner scrolling area counts, unlike the block collector's page-box
  rule, because "the whole page" is the owner's scope. That includes
  content a scrolled area has moved off the page (a chat or log pane
  opened at its end).
- **The walk does not trust the page's element properties.** A form's
  field names shadow them (a field called `id` is common), so the reader
  goes through the prototypes; what it returns is rebuilt from named
  parts and size-checked, since it ran among the page's own scripts.
- **The time it takes is budgeted.** Each screen's run budget grew by the
  15 s the read may use, and a read given up on starts nothing further on
  the page, so it cannot disturb what is measured next.
- **No accepted-difference record in v1.** Neither R-E1 nor the ticket
  asks for one, so third-party widgets are reported on every run. Journey
  J4's "owner records the accepted difference" stays unbuilt, flagged.
- **Additive in `fidelity.json`** (M4c's rule): no version bump.
  Freshness of the tokens against the design system stays "unknown" —
  the export carries no design-system metadata.

Limits: the full list is section 7 of the task requirements (among them:
SVG paint, gradients, shadows and pseudo-elements are not read; themes
behind a class are not seen; a colour in another colour space than its
token reads as different; unmarked screens are not visited). Spacing and
radii are out of v1. The browser half runs locally, in the dry run, and
(since M6c) in the engine's browser CI job.

Requirements: `.requirements/20261203T144825Z_m5_token_conformance/REQUIREMENTS.md`
· Step: `.system_design/steps/m5_token_conformance.md`

## M6c — the engine's own CI, and one verdict file on every machine (DC-22)

Two promises were left open by the milestones before it. **R-G3**: a
developer's run and CI's run of the same project give the same
`fidelity.json`, byte for byte. And the engine's *own* checks should all
run in CI: until now the browser tests, the report's three-browser check
and the tests that need Node were only ever run on someone's laptop, so a
change could break them and still merge green. M6c closes both.

**What "the same bytes" needs.** `fidelity.json` is the judge's pure
function of the project's files, the browser's measurements and one date.
Three things could make two machines disagree, and each has its own answer:

| Cause | Answer |
| --- | --- |
| Line endings: Python's text mode writes CRLF on Windows | The judge writes the file with `newline="\n"`, like the report and the comment already do (P1) |
| Where the project sits, and how git checked it out (CRLF vs LF) | Proven independent by a test over one fixture from several places; the file records repo-relative paths only (P2) |
| The measured numbers themselves (fonts, browser build, image contents) | A pinned expected file for the sample, reproduced by a real run on a laptop and in CI (P3); the limit is written down (below) |
| The C library's maths (colour distance) | Rounded to two decimals, which hides last-bit differences; a near-tie could still flip. Not observed, not provable here (recorded) |

The date is the fourth cause and is handled by *not* chasing it: tests
inject it, the dry-run check ignores `as_of`, and the engine gains no
switch to set it (A-1).

Decisions recorded so the next reader does not mistake them for accidents:

- **Parity promises "same inputs, same bytes" — with a limit** (owner,
  2026-12-06). Pixel measurements depend on the fonts a machine has. A
  customer page that falls back to a system font can measure differently
  on Windows, macOS and Ubuntu, and nothing in the engine can change
  that. The sample agrees across Windows and Ubuntu today, most likely
  because Ubuntu's Liberation Serif is metric-compatible with Windows'
  Times New Roman (an inference, not a tested fact), and the pinned file
  makes any change in that visible instead of hidden. Not chosen: running
  every local run in one fixed container. It would make the promise
  unconditional but needs Docker on every laptop and changes the
  customer's workflow; the owner judged that too large for this ticket.
  The recommended remedy for an affected page is to ship its fonts (the
  engine already fails a run whose fonts do not load) — **but that remedy
  is untested**: the sample puts no web font on its page, and Chromium's
  Linux text settings differ from Windows' even for one font file. A
  sample screen with a bundled font would close the gap; it is left out
  of this ticket on purpose (it changes every pinned sample output).
- **CI is Linux only, so the Windows half is proved two ways.** The
  line-ending regression (the one proven cause of a Windows/Linux
  difference) is kept out of `main` by a test that simulates Windows' text
  mode on any machine. The measured numbers are proved on Windows only by
  a developer running the same pinned-file test on their laptop — observed
  once for this ticket, by hand. A Windows CI job would turn that into a
  per-pull-request fact at about twice the Linux minute price; it was not
  asked for and is noted for the owner.
- **The proof is a committed file, not a second run.** Comparing a CI run
  with another CI run (the dry-run check) can never show that a *laptop*
  agrees. A file in the repository that both a laptop and the runner must
  reproduce can. If a runner image or a browser build shifts the numbers,
  the test goes red with a readable difference: a visible event instead of
  silent drift. The file is held LF by `.gitattributes` because a Windows
  checkout would otherwise turn it into CRLF and the comparison into noise.
- **The date is injected, never faked in the engine** (A-1). A `--today`
  option or an environment variable would be product surface that exists
  for tests alone, and one an installer could set to hide staleness.
  `run.main` already takes `today`; the golden test drives it through a
  small `python -c` that calls it, in a child process, so the run is the
  workflow's own code path apart from that one argument.
- **Everything the unit job needs is installed, and "cannot run" is a
  failure in CI.** The toolchain tests used to skip when Node was absent,
  which is right on a laptop and wrong in CI: a skipped test is a green
  light with nothing behind it (the DC-32 and DC-19 follow-ups were this
  exact blind spot). `DC_REQUIRE_TOOLCHAIN=1`, set only by the workflow,
  turns the skip into a failure. Why a variable and not "fail on any
  skip": some tests skip on Linux for good reasons (a Windows-only tree
  kill), so a skip count cannot be the rule.
- **Four new jobs rather than one long one.** Lint and types are quick and
  fail loud; the engine's browser tests and the report check each need
  their own browser installs. Separate jobs run in parallel, name the
  failing area, and keep the unit job's explicit suite list as it was.
  Cost: three more browser installs per run, on Linux minutes.
- **The lint set is narrow on purpose** (A-2). `E4, E7, E9, F, B` are
  mistakes (undefined names, unused imports, bugbear's likely bugs); the
  three extra rules (`RUF015`, `SIM102`, `UP012`) are the ones the ticket's
  comments named. Ruff 0.17.0's default set (118 findings here) is mostly
  taste, and a gate that fails on taste gets switched off. `B905` (`zip`
  without `strict=`) is ignored because the call sites are deliberate
  pairs of equal-length lists; adding `strict=True` would change failure
  behaviour for no defect. Ruff is pinned to 0.17.0 because a newer
  default set is exactly what changed under us once. The set can grow, one
  rule per change.
- **TypeScript's `types` is spelled out.** TypeScript 7 does not load
  `@types` packages on its own; without `"types": ["node"]` the project
  shows 53 errors, with it 4 real ones. The checker is a locked dev
  dependency, not an `npx` download, so CI and a laptop check with the
  same version.
- **Actions and the image are pinned** (A-3). A floating tag or image can
  change what a check does without any change in this repository.
  `ubuntu-latest` already moved from 24.04 to 26.04 in October 2026; CI's
  fonts and Chromium dependencies come with the image, so the image *is*
  part of the measurement. The pin is `ubuntu-26.04`, the release the
  parity was verified on. It pins the release, **not the contents**:
  GitHub rebuilds the image weekly and the browser install fetches
  whatever fonts the archive holds, so the pinned file can go red on
  `main` with no commit; its failure message prints the image version and
  the browser builds, and the first triage step is to read them. The
  reusable workflow gets the same pin so a customer's run and ours measure
  on one image. **The trade-off for customers:** a job pinned to a retired
  label waits for a runner that never comes, and the job's time limit does
  not start until a runner takes it. Against that, a floating label would
  change a customer's measurements with no change in their pinned engine —
  which breaks the point of R-F2 (updates only on request). Chosen: pin,
  and make the image's retirement date a standing item of the publish
  runbook (DC-27). Pins move by hand — about ten action SHAs, the image
  label, ruff, TypeScript, Playwright; there is no update bot, one more
  source of unreviewed change — and the local-development guide lists
  where each one lives. Branch protection (which checks are *required*)
  lives outside the repository; the pull request names the checks to
  require.
- **Release tags are `v` + `ENGINE_VERSION`** (A-4), checked by a script CI
  runs only on a tag. `ci.yml` has to trigger on `v*` tags for that (a
  branch filter never matches a tag push). The check is detective, not
  preventive: the tag exists before CI looks, so a wrong tag shows red and
  its author deletes and redoes it; nothing publishes from CI, so nothing
  wrong ships. R-I3 said the sample's pin references a tag; the
  workflow pins a commit (R-G2, R-F2: with any other ref, "re-run all jobs"
  and "re-run failed jobs" can execute different engines). Both hold: a
  customer's file pins a commit; the repository also tags releases so a
  pin bump is a reviewable one-line commit with a human name next to it,
  and the check keeps the name honest. The master text is updated (D-3).
- **Mac is untested, said so** (D-4). The stop-the-app wait for a process
  group was tested with simulated answers only. A real Mac runner costs
  ten times a Linux minute and the product's first customers run on
  Ubuntu; the docs say so rather than imply support.

Flaky tests and unmeasured checks the earlier tickets left here are worked
as experiments, not patched: each failure gets a hypothesis list, a way to
falsify each, and a recorded cause (the debugging rule of this repository);
the notes in the step file hold the results.

Limits: browser-reported error text can carry timings and addresses, so the
pinned file holds a clean run only; a sample with a refresh manifest would
make `age_days` differ across UTC midnight in the dry-run check; the report
page's pictures stay outside the byte comparison (DC-32).

Requirements: `.requirements/20261206T063224Z_m6c_engine_ci_parity/REQUIREMENTS.md`
· Step: `.system_design/steps/m6c_engine_ci_parity.md`

## M3d — the whole map contract on every real run (DC-30)

M3c left a gap on purpose: the rules that keep a screen map honest were a
test, and a test only reads the committed sample. A project, or a coding
agent working in one, could switch a check off with no reason, point a
screen at a route nobody serves, or name a page the design does not
contain, and the run still ended green. M3d closes it: before anything is
measured or judged, the engine runs the **whole** contract on the project's
own map, route manifest, persona list and design bundles, and a broken map
fails the run, giving the count of its problems and the first 20. Advisory stays advisory: nothing about a
*difference* between the app and the design changes; only a broken map
stops a run.

**Data flow.** `design-compare.json` names the map, the route manifest and
the persona list; the design export holds the bundles. `validate_project`
reads those four kinds of file (one ingest per canvas gives page titles and
each page's markup), hands them to `check_map_contract`, and raises
`InputError` with every problem when there is one.

| Piece | Where | Role |
| --- | --- | --- |
| `check_map_contract` | `engine/judge.py` | the rules (moved from the contract test; their wording kept, each screen's problems now start with the screen) |
| `validate_project` | `engine/judge.py` | reads the project's files, runs the rules |
| call 1 | `engine/run.py`, after the config loads | fails before the app starts |
| call 2 | `judge.main`, after the config loads | the judge's own command line cannot judge a broken map |

Decisions recorded so the next reader does not mistake them for accidents:

- **One function, two callers.** `run.py` calls it so a broken map costs
  no app start and no browser run (the measuring stage consumes the same
  routes, personas and state steps); the judge calls it because the judge
  is the stage that turns the map into verdicts. *Not chosen:* the judge
  alone (a browser run is spent first) or `run.py` alone (the judge's
  command line, and any caller that skips `run.py`, would judge a broken
  map). *Accepted cost:* a full run validates twice (`run_judge` calls
  `judge.main`) and reads the bundles once more; the second call is not a
  cheap repeat: the app runs with the project as its working directory and is
  the pull request's own code, so it can rewrite the map, the lists and the
  bundles, and the judge's call checks what the judge actually reads —
  since DC-34, from the snapshot copy the app cannot reach.
  Skipping it would need an off switch on the judge (see the last decision
  below). *Reverses one M4a line:* "no
  record, no bundle read" held for the staleness step; the judge's command
  line now always reads the bundles, because the contract needs their page
  titles.
- **The rules live in `engine/judge.py`, not a new module** (departs from
  the habit of one concern per file; flagged). The contract needs the
  judge's own title rule, click-list rule, key sets and `InputError`. The
  judge loads its siblings by path and imports none of them flat, because
  its tests load it by path without the engine folder on the import path.
  A new module that imports the judge back cannot be called from
  `judge.main` without a circular import or a second copy of `InputError`
  (an `except judge.InputError` would miss the copy's errors). The price is
  a judge file about 450 lines longer. A separate module is possible (the
  token rules, `tokens.py`, import nothing back from the judge and are
  handed what they need), but this one would need the judge's title and
  click rules handed over or taken from it: a trade of cost, not an
  impossibility. *Not chosen:* `engine/mapcheck.py`.
- **The rules exist once, between the test and the engine.** The contract
  test no longer carries the rules; it calls `judge.check_map_contract`,
  and one more table applies the same breakages to a copy of the sample
  **project** and runs them through `validate_project`, so what the test
  proves is what a real run enforces. The contract reuses the judge's own
  key sets and patterns; `test_engine_judge_contract.py` keeps literal
  copies of them (`_SNAKE`, `_DISPLAY`, `_REGION_KEYS`, `_SCREEN_KEYS`, and
  the contract's own top-level key set) on purpose, as outside pins on the
  judge's constants. What
  stays twice is the loader's cheap checks (`load_map`) and the contract's
  fuller ones; the shared table (every map the contract accepts, the loader
  accepts) keeps them in step, and a change to `load_map` must keep what it
  accepts a subset of what the contract accepts.
- **Exit codes keep each command's convention.** The judge's command line
  exits 2 (broken input, as in M3c). The run command has one failure code,
  1 (M4b), and keeps it; its message names the problems. DC-30's "a real run
  exits 2" is read as "fails like every other broken input" (flagged for
  the owner). A second failure code for the run command would be a larger
  design change: the workflow and the receiver read the result as pass or
  fail only.
- **Every problem, one bounded message.** The first problem is rarely the
  only one, and each fix is a round trip through a pull request, so the
  message gives the count of all of them and lists the first 20:
  `screen map <path> breaks the contract (N problems): ...`, problems joined
  by `; `, then "and M more". A
  problem on a screen starts `screen N (<title>):`, so on a map of dozens of
  screens a person can find it. Each problem is made safe for one printed
  line first (the judge's `_shown_title`, collapsed whitespace, at most 300
  characters): titles, routes and names are text from the pull request, and
  the judge prints the message as it stands.
- **The measuring inputs' element types are part of the contract.** Each
  entry of `prepare` and `fonts_required` must be a non-empty string (the
  measuring child types both as `string[]`; `prepare: [1]` would otherwise
  fail inside the browser run, after the app started). Selectors are not
  syntax-checked; one that matches nothing is found by the measuring stage.
- **Compatibility.** A stricter engine can turn a green run red. No engine
  has been released and `ENGINE_VERSION` stays `0.1.0`; installers pin a
  commit, so the check reaches a project only when it moves its pin. After
  the first release, a new rule is a version bump with a note.
- **`load_map`, `judge.run` and `measure.prepare` do not change.** They are
  called by many tests with synthetic maps and no config; the full
  contract needs the config's other files, so it is a project-level check.
  `load_map` stays the cheap guard it was.
- **Several canvases: the digest is the union.** A screen title is accepted
  when any canvas has a page of that title; a state-step label is accepted
  when it occurs in the markup of a page of that title on any canvas. That a
  *marked* title sits on exactly one canvas stays `measure.prepare`'s rule.
- **A bad input file is an `InputError`, not a traceback.** A route
  manifest or persona list that is not a list of strings, a file that is not
  JSON and a bundle that cannot be ingested each name the file.
- **No new switch to turn the check off.** A guard that a project can
  disable is the gap again.

*Known limits.* The contract is the map's; it does not compare the map with
the app (a route the manifest lists but the app no longer serves is found
by the measuring stage), and it does not cap the number of regions (the
plain layer refuses more than 200, loudly).

Requirements: `.requirements/20261206T145835Z_dc30_map_contract_at_run_time/REQUIREMENTS.md`
· Step: `.system_design/steps/dc30_map_contract_at_run_time.md`

## M3e — the click check follows the design's file links (DC-35)

M1b left the click check deaf to the first real export: the design's
menu entries and footer links are links to other files of the export
(`Tokens.dc.html`), the collector dropped every link on the design's
own origin, and the judge then reported the page's five menu entries as
"only on the page" on every console screen — noise that could hide real
click differences. The bundle records no file-to-page lookup (page keys
are UUIDs, and the file names do not derive from the page titles:
`Usage.dc.html` opens "Usage & quota", `MCP-setup.dc.html` opens
"MCP setup"), so the engine cannot derive the mapping from the export.

**Decision (owner, 2026-12-08): the map declares the design file.** A
screen may carry `design_file` — the plain file name of the design page
the screen compares (`"Tokens.dc.html"`). The alternatives were
rejected on the record: scraping the design tool's component code for
its id-to-file tables rests on shapes the bundle contract never
recorded, so a design-tool update could break or twist the mapping
silently; and matching file stems to titles is wrong by construction
(above). The mapping is design knowledge the owner already holds, and
the map is where the project's design knowledge lives.

**The click is a real navigation, probed, not assumed** (2026-12-08, on
the real export): the rendered menu entries are plain anchors, nothing
in the design runtime intercepts their clicks, and the offline renderer
answers a sibling path with its plain 404 — following a link for real
would land the design tab on the 404 body, break the restore, and cost
the screen its whole navigation record. Serving the whole export to the
renderer (so a click could genuinely navigate) was considered and not
chosen: it would multiply the plan's payload by the page count and add
a second page's manifest to every screen's routing, to reach the same
comparison the declared mapping gives without touching the renderer.

**Data flow.** The map's screen entry carries `design_file`; the map
contract shapes it (non-empty, at most 200 characters, no whitespace,
control character or slash — a flat file name of one canvas folder;
only a marked screen may carry it — a marked screen always has a route,
which the counterpart rule already requires). A file may be declared by
several screens: the honest shape is the design's state screens of one
page, which share the file and, normally, the route (the predecessor
export was literally "one file with a state switcher" for every
`/console` screen). The measuring plan carries it to the child inside
the screen entry, which the TypeScript ignores — the mapping is
consumed by the judge, not the browser. The collector records a
same-origin, non-fragment, http(s) design link as a read link naming
its file — the resolved path's final segment: the design tab sits at
the origin root, so `href="Tokens.dc.html"` resolves to
`/Tokens.dc.html`, and the segment is the file name. A multi-segment
path is not a file name the map can declare, and the search is dropped;
a segment that cannot satisfy the plain-name shape (empty — a link to
the root —, longer than 200 characters, whitespace or a control
character) stays unrecorded, as before, so the judge is never handed a
file item it would have to refuse. Cross-origin links keep
KAN-336's host and path, and links that are not http(s), malformed or
too long are still dropped as before. Nothing is clicked that would
navigate: a file link is read, like every read link.

The judge's navigation context gains `design_files`, built from the
map's marked screens — declared file to (route, title) — regardless of
whether the screen measured this run or whether its own click check is
switched on: the declaration is map knowledge, not measurement
knowledge, unlike the `landings` table which a screen only joins when
measured with navigation on. A file two screens name with different
routes names nothing — the same ambiguity rule the `routes` table
applies, and the title follows it verbatim too: one entry when the
declaring screens agree, the title `None` (display-only) when their
titles differ on one route. One file shared by the state screens of one
route is one entry that serves them all; routes that differ only by a
query (`/x` against `/x?ref=docs`) are different routes by this rule,
so their file names nothing and those lines read `unmapped`, advisory.
A design file item resolves to the **screen** destination:
`same` when the page link's route is the screen's route, `differs`
otherwise, `unmapped` when the file names no declared screen. That is
the same comparison a fingerprint landing gets, and unmapped stays
advisory — never a difference. The screen's own menu entry (the design
links to the current page's file) resolves to the screen's own route
and reads as `same` against the page's link to itself — previously the
one-sided "only on the page" line that made this ticket. This table is
the run-wide one: the single-screen fallback context a `judge_screen`
caller can build carries only its own screen's declaration, so
cross-screen knowledge needs the table from `navigation_context` over
the run.

**Compatibility.** The fidelity record's destination shapes are
unchanged (`screen` and `unmapped` already exist; the plain layer's
`_NAV_DESIGN_TO` already accepts both), so `FIDELITY_SCHEMA_VERSION`
stays 3 — per the M4c rule, a new field does not bump the schema. The
measured record's design items gain a third shape (`file`, exactly one
of landing, host+path or file), and the judge's item validation and the
label-ambiguity tuple (landing, host, path → + file) follow. Across
engine versions the map contract is the boundary: an engine from
before this change judging a map that declares `design_file` reports
`unknown key(s) on a screen` and stops before measuring — the
pin-per-commit rule M3d records; after the first release, a new rule is
a version bump with a note. The `expected_clicks` entries are
unchanged: their (label, side) pins filter lines by result kind, and an
unmapped line's side is `both`, as before — but a declaration can move
a line's side: what read `only_page` yesterday can read `same` or
`unmapped` once the file resolves, so a `(label, page)` pin for it
stops filtering and the line reappears in the report. That is loud,
not silent: the owner re-pins the line or drops the pin when the
declaration lands. The predecessor helper (`e2e/helpers/design_measure.ts`,
KAN-227) is out of scope: it predates the engine pipeline and is not
the production collector.

*Known limits.* A design refresh that renames a file turns the affected
screen's resolved lines back into one-sided noise until the map's
declaration follows — loud (the lines reappear), never silent. A link
to a page the map does not list reads as `unmapped`, the same advisory
line a click onto an unlisted screen already produced.

· Step: `.system_design/steps/dc35_design_file_links.md`

## DC-33 — the dev test campaign (stage 1 built; stages 2–4 prepared)

**What and why.** Publication cannot be cleanly undone, so the product is
proven on dev first (`docs/dev-test-plan.md`). Stage 1 of that plan (the whole
engine on a developer machine and in CI) is now an executable suite; stages 2
to 4 (GitHub, the development app, a second repository) are prepared as run
sheets because they change real repository settings and need an app and a
receiver only the owner can register (owner choice, 2026-12-06). The results
are a **rehearsal**: the gate needs a final run on the exact published commit
after the publication clean-up (checklist items 1 to 3), so DC-33 stays open.

**Shape.** `tests/campaign/` holds fixture tooling and the L4 tests. One
builder (`project_builder.py`) writes a synthetic project: a design export of
probe-booting pages with plain static markup, matching app pages, config, map,
lists, login state and fonts. A screen has two looks, one for the design and
one for the page; equal looks make a match and one differing setting makes a
seed. A small server (`app_server.py`) adds named failure modes (login
required, hang, die on one route). The engine is driven for real: `run.py`, real
Chromium, a real app. Runs that need the date use the in-process driver with a
fixed date, as the sample recorder does (the command line has no date switch,
DC-22 A-1).

**Why this shape (and not the obvious one).**

- *Static markup, not the probe's template holes.* The committed sample prints
  `{{ … }}` as text, so no app can honestly match it. Editing the sample would
  move DC-22's pinned parity file.
- *One run, one screen per seed.* Cost: measured 2026-12-06, a screen takes
  about 7 to 12 s, so twelve screens are one run of 90 to 150 s instead of
  twelve runs of a minute or more. Independence is by construction because each
  screen is a separate design page and page. The price is that the measuring
  stage is all-or-nothing: one broken screen hides the rest, so the seed table
  is checked seed by seed once before it is relied on. Runs are **serial**: the
  measuring stage writes to `engine/test-results`, shared by every run in one
  checkout (two at once corrupted each other's trace files).
- *Layout does not depend on font metrics.* Sizes, margins and line heights are pixels, regions are
  siblings with no `relative_to`, a shift uses `left`; both sides paint a
  background and a border, otherwise a colour seed would report
  `colour_missing`. DC-22 D-1: parity holds only with the same fonts.
- *Expected results are written first* (requirements §4) and compared as
  `(region, kind, axis or property, design → page, delta)` plus the screen's
  `blocks` and `texts` records. Page height and one-sided text are **records,
  not findings** in the judge, so those seeds assert the records.
- *Text is read from headings, buttons and labels only* (`engine/measure.ts`,
  `collectTextElements`), so the two text seeds put their strings in headings;
  text in a paragraph or a span is not compared at all. The first seeded run
  found this (the seeds had used a paragraph); it is the engine's documented
  behaviour, recorded in the results as a limit of what the product checks.
- *No click-destination seed* (owner, 2026-12-06): the synthetic design has no
  runtime to click through; the same gap DC-35 names for real designs.
- *Corruptions run on a generator bundle.* The mutators anchor on the
  generator's own markup text; on static markup they would change nothing and
  the run would pass for the wrong reason. A table says per public function
  whether ingest fails or still accepts it; a new function without a row fails.
- *Port taken.* The engine has no early port-in-use check (`await_app` connects
  once and a listener already there answers), but a late one: after measuring,
  `check_app_still_up` finds that the app itself died on the bind and fails with
  "did not stay up" (Linux). A bare squatter is therefore expected to fail the
  run after a full measurement; a squatter that answers HTTP is declared
  "expected to fail", and a pass is a finding for the owner, not something to
  hide. On Windows a second bind can succeed, so that case is repeated and its
  spread recorded.
- *A design's markup can ask only for files.* The probe mounts markup as text
  (`innerHTML`), so scripts never run: the outside-fetch rows are plain-HTTP and
  HTTPS images and stylesheets. The rows that need script are covered by
  `engine/render.spec.ts`, and the results file says so.
- *Login has a positive control.* A refused login only means something if the
  same server with a valid cookie goes green; an expired cookie is a third row.
- *Own workflow, not per pull request.* About 40 minutes against a 15-minute
  per-PR cap (limit 60). It runs on `workflow_dispatch`; a dispatched workflow
  must be on the default branch, so a temporary `push` trigger, allowed by the
  contract check only with a `branches` filter naming the task branch, obtains
  the first CI run and is removed in the last commit, which adds the test that
  no `push` trigger remains. Repeatability (case 1.9) runs a four-screen
  project, one screen of each finding kind, because twenty runs of the twelve
  screens would take half an hour.
- *Pinned seeded file* (`tests/fixtures/campaign-run/`, recorded from CI's Linux
  bytes) so a run **with differences** is proven byte-stable on every platform,
  where DC-22's pin proves one clean sample. No refresh manifest exists in the
  project, so `age_days` never enters the file.

**Limits recorded, not solved.** The click check (D-4); macOS (DC-22 D-4);
shipped-fonts parity (DC-22 D-1) is not exercised because the synthetic fonts
are placeholders; the case-1.11 run against the real project stays on the
developer machine and only counts reach Jira (R-I1).

**What the campaign found** is recorded in `docs/dev-test-results.md`, one row
per case and platform; an engine defect it finds is a ticket and a result, never
a silent patch in the campaign's pull request.

Requirements: `.requirements/20261206T151156Z_dc33_dev_test_campaign_stage1/REQUIREMENTS.md`
· Steps: `.system_design/steps/dc33_*.md`

## Going public — just before staging, after testing on dev (DC-31)

**Owner decision, 2026-11-29.** The engine repository stays unpublished until
staging and goes public just before the staging run (DC-25), after extensive
tests on dev: `docs/dev-test-plan.md`. No reason was given with the decision.
The trade-off it was chosen from: going public carries little technical risk
but exposes the code and its history and cannot be cleanly undone; staying
unpublished through staging needed an untried way of loading the engine that
could never serve customers outside the owner's organization or enterprise.
(Today the repository's visibility is *internal*, not private.)

**What this changes.** The flip moves from the publish runbook (M8, DC-27) to
before staging (DC-31). R-I2's order (unpublished while tested, then public)
holds only if "tested" means the dev plan; R-I2 and the M7/M8 order in the
parent requirements still need that wording. Install-URL and marketplace stay
in M8.

**Publication checklist** (open items found 2026-11-29; each needs a recorded
answer before the flip). Items 1 to 3 change what is published, so they are
done before the final dev test run.

1. **What gets published.** The README names the repository this was extracted
   from; `reference/`, `design/` and `e2e/` hold that project's documents,
   design pages and harness, and CI tests still depend on `e2e/`;
   `.requirements/`, `.system_design/`, `docs/` and `tests/` name that project
   too (R-I1, R-F1). Third-party or generated files (for example
   `design/console/support.js`) need a right to redistribute.
   `docs/dev-test-results.md` (DC-33) holds internal run links and commit ids of
   the rehearsal: the final run rewrites it, and the rehearsal copy is not in the
   published tree.
2. **Personal identifiers and secrets.** Commit authorship carries a personal
   email address; at least one tracked file names a personal account; pull
   request text needs the same scan. Scan all branches, pull request refs and
   history for secrets.
3. **History, and which repository.** Rewriting history does not remove what
   pull requests still reference (only GitHub Support can). Publishing a
   **fresh repository** with clean history avoids that. The dev test cases then
   run in a separate unpublished copy holding the same commits, so their pull
   requests, forged comments and logs are never published. The cost is the old
   history, new commit SHAs for every pin (no customer pin exists yet), redone
   repository settings and a new address in `app/manifest.json`. **Owner,
   2026-11-29:** the concept is approved: publish a fresh repository with clean
   history. The move itself comes later, no later than the final test run. Which
   files go into it is still open (items 1 and 2).
4. **Actions history and logs become public** with the repository; read or
   delete them, and the stored artifacts, first. Record test results before
   deleting runs, because their links stop working.
5. **Licence:** the repository has none.
6. **Open to outsiders:** review the settings for pull requests from forks (CI
   runs on every pull request), keep workflows read-only with no secrets, turn
   on secret scanning with push protection, and protect the default branch.
7. **Leftovers:** delete unneeded branches; review or disable Issues and Wiki.

**Checklist status, 2026-12-08 (DC-31 In Progress).**

- **DC-33 Done** (2026-12-08, PR #25 `5d4c225`): stage 1 of the dev
  test plan is complete (84+1 green on Windows and Linux). Stages 2–4
  are prepared run sheets in `docs/dev-test-stages-2-4.md`.
- **Privacy scan complete** (R-I1): `docs/publication-scan.md` records
  every personal identifier and source-project reference. Result: no
  personal email address in tracked file content; personal emails are
  only in git commit author fields (addressed by the fresh repo's clean
  history); Jira domain links in `.requirements/` files are removable
  with a sed pass; `reference/` and `design/console/` are excluded.
- **Item 1 (what gets published):** per `docs/publication-scan.md` §2.
  Excluded: `reference/`, `design/console/`, portal-specific e2e files,
  rehearsal `docs/dev-test-results.md`. Included with sanitizing:
  `README.md` (see `docs/publication-readme.md` for the draft public
  README), `docs/SYSTEM_DESIGN-design-compare.md`, `.requirements/`
  (Jira links stripped). Included as-is: engine code, app receiver,
  tests, `engine/samples/`.
- **Item 2 (personal identifiers):** scan complete; see above.
- **Item 3 (history, which repository):** fresh-repo concept approved
  (owner, 2026-11-29). **Open: owner decides the fresh repo's URL**
  (same `orrial/design_compare` recreated, or a new URL). Once decided:
  `app/manifest.json` and receiver test constants update to the new URL
  (`docs/publication-scan.md` §2.2 lists all files).
- **Items 4–7 (Actions history, licence, settings, leftovers):** owner
  actions, not yet taken.

---

---

**Trust boundaries — two browser suites, on purpose.** The CI e2e job
drives **unauthenticated public pages on the production-boot-path portal
(8931)** (the placeholder smoke asserts
the landing hero's *structure*, not copy — a copy edit must not be the most
likely false-red), needs no human, and runs on every PR. Since KAN-205 the
same job also drives **signed-in console pages**, but only on the seeded
portal on loopback with a throwaway session key (above) — fixtures standing
in for a customer, never a real GitHub account or a deployed environment. Since
KAN-239 the public portal also receives cookie-less, bodyless signed-out
refusal checks, including POSTs to gated routes and legacy aliases (above).
The authenticated
customer journey (sign-in → connect → analyze → mint → real client call)
remains `scripts/portal_full_journey_e2e.py` (§10): operator-run against
live environments, deliberately outside CI, its Playwright-as-operator-
install decision (KAN-181 D1) unchanged — CI has no GitHub account, and an
agent must not mark its own launch gate green. Design conformance is
**not** a per-page pixel script: Claude Design is the visual source of
truth (imported by KAN-198 H6), enforced later by the design-token checks
(A11/A12), with full-page comparison against a design export reserved for pages
that have one (optional H8/A15). Regression checkpoints on our own pages
(baselines of what the portal rendered last, A9/A10) are a different check; see
"Generator foundation (KAN-245, A9a)".

**Page design exports (KAN-226, H8).** `design/console/` holds the console
screens the owner chose to export from the Claude Design project "UI mockups
request" (version `1795103716-2808` since KAN-302; moved to claude.ai on 2026-11-05):
`console.dc.html` (the Orrial Console, every screen under `/console`, one file
with a state switcher), `login.dc.html` (the sign-in prototype, `/console/login`)
and `support.js`, the runtime both pages load by relative path. Nothing else is
exported. The design system (`design/orrial/`) stays the visual reference for
every other page, and only a new or redesigned page gets a page export, which
keeps Claude Design usage low. The sign-in outcomes sheet is left out because the
prototype already shows those outcomes; the written journeys document is left out
because it is prose that carries a ticket key, not a screen design. Requirements:
`.requirements/20261107T151939Z_design_console_export/REQUIREMENTS.md`; step
[`steps/design_console_export.md`](./steps/design_console_export.md).
**Why editable pages, not standalone files.** Claude Design can also bundle each
page into one self-contained HTML file (about 400 KB). The owner chose the
editable page (2026-11-07): an agent can refresh it straight from the project
without the owner re-bundling it, and a change is a readable diff. The accepted
cost is that the page is built to run inside Claude Design, so opening it in a
plain browser is checked by hand, once, and not by CI.
**Departures stated so they are not mistaken for accidents.** (1) The pages ask
Google Fonts for their fonts, where the console self-hosts its own; this is
allowed only because the portal never serves these files and nothing here ships
to users. It also means a browser without internet shows fallback fonts, which
the optional comparison (A15, KAN-227) must supply from the portal's own files. (2) `login.dc.html` shows
the fake GitHub login `olya-work`, a first name. The export allow-list refuses
`design-system.json` because it carries the owner's given name; here the owner
chose to keep the sample name (2026-11-07). The personal-identifier guard does
not match it (it matches the owner's GitHub handle and absolute Windows dev paths), so no
test protects or forbids it. (3) `support.js` (69 KB) is the design tool's own
runtime, committed unchanged and not reviewed as code; the export carries no
licence text for it. It is replaced whole, never edited.
**Refresh and control.** A refresh re-fetches all three files together, because
the pages and the runtime are version-coupled, then checks the sha256 recorded in
the step file and the file list. Nothing automates this: CI never contacts
Claude, and the weekly staleness job covers `design/orrial/tokens.json` only, so a
page copy can go stale unnoticed (page staleness would be a separate ticket).
The generator and the token check never read `design/console/`, so tokens and
the stylesheet are unaffected. Two cases in the export contract test
(`tests/integration/test_design_system_export_contract.py`) pin the folder: its
exact file list, so a refresh that drops `design-system.json` or a bundle into
it fails the unit job, and that each page names no source except `./support.js`.
The design-system allow-list in that file still covers `design/orrial/` only. `.gitattributes` pins the files to LF so a Windows
checkout cannot change the bytes the recorded hashes describe.

**Design comparison for exported pages (KAN-227, A15).** A pull request run
compares each design screen the owner has *marked as redesigned* with the real page
and puts the result in the PR feedback comment as an advisory section ("Design
fidelity"). It checks two things per named region: where the block sits and how big
it is (layout), and how far its background and border colours are from the design's
(CIEDE2000, "ΔE"). It never compares text. Nothing blocks on it. The first marked
screens are the console Overview (`/console`, fixture customer `active`) and the
sign-in screen (`/console/login`, signed out), on the three desktop browser
projects (KAN-280 later marks nine more; see its section below). Requirements:
`.requirements/20261107T162500Z_e2e_design_compare/REQUIREMENTS.md`; steps
`steps/e2e_design_compare_*.md`.
*Four parts, one direction of data.* (1) **Screen map**
`e2e/design_compare/screens.json`: every design screen and state, the real route,
origin (`public` or `seeded`) and fixture customer it corresponds to (or a stated
reason it has none yet), a `marked` flag the owner controls, and for marked screens
what to hide in the design (`prepare`), the font faces that must load, a ready
selector, and the regions with a selector for each side. It lives beside the tests,
not in `design/console/`, because that folder is pinned to the three exported files.
A contract test keeps it honest: every route exists in `e2e/routes.json`, every
customer in `personas.json`, every marked screen has regions, no unmarked screen has
any. (2) **Offline renderer** `e2e/helpers/design_render.ts`. (3) **Measuring spec**
`e2e/tests/design_compare.spec.ts`: renders both sides at the project's viewport and
writes boxes and effective colours to `e2e/design-compare/measure/`, plus a PNG per
side. (4) **Judge** `e2e/scripts/design_compare.py`: standard library only; reads the
measurements and the map, writes `summary.json` and one `<project>.fidelity.json`
per project to `e2e/design-compare/report/`; `pr_feedback.py` turns those into the
comment section. TypeScript measures, Python judges.
**Why the renderer exists.** The design page runtime (`support.js`) fetches React,
ReactDOM and Babel from `unpkg.com`, each with an integrity hash, and the pages ask
Google Fonts for their fonts. Left alone, a sandboxed CI browser would show an empty
page or fallback fonts, and every box would differ for a reason that is not real
(KAN-227's "fonts" point). The renderer loads the page from a fake HTTPS origin that
Playwright answers from `design/console/` (measured 2026-11-07 on Chromium, Firefox
and WebKit: no `file://`, because the `null` origin breaks the integrity-checked
script loads and the runtime's own source fetch), answers exactly the runtime and
font requests from local files and aborts every other outside request, and **an
aborted request fails the spec**, so a design refresh that adds a new outside URL is
caught. The three runtime files come from npm packages pinned to the versions
`support.js` names (the npm files hash to the very integrity values `support.js`
pins, so the browser's own check still runs and passes; the runtime's
`window.__resources` seam is deliberately not used because it would skip that
check). The fonts are the portal's own `.woff2` files under `static/fonts/` with
`@font-face` rules that mirror `orrial.css`. A test fails when the npm pins and
`support.js` disagree, so a design refresh that moves the runtime must move the pins
in the same change. Before measuring, the renderer loads each font face the screen
needs with `document.fonts.load()` and fails the spec, naming the face, if none
matches or one is not loaded: a loud failure, never a silent run on fallback fonts.
It does not use `document.fonts.ready` (hangs Firefox) or `document.fonts.check()`
(says true for a family with no face), and it requires the faces each screen lists in
`fonts_required` (kept by hand).
**Reading the design.** The exported markup has no class names or ids, so design-side
selectors are text or structure based and brittle by nature. That is accepted, and
made safe: a design selector that matches nothing, or more than one element, fails the
spec naming the region (a stale map after a design refresh), instead of turning into
a "missing region" finding that would look like a real portal gap. Only an app-side
absence is a finding. The design's own chrome is hidden before measuring (the
"Sample data" banner, which would shift every block, and the prototype controls), and
positions can be taken relative to a named region (`relative_to`): the sign-in
design draws the real screen inside a mock browser window, so its card is compared
for size, and its heading and button for where they sit inside the card.
**Departures stated so they are not mistaken for accidents.** (1) *Colours are read
from computed styles, not sampled from screenshot pixels.* The ticket says "pixel
(ΔE)"; anti-aliasing, font rendering and the design's sample text make a pixel
sample noisy, while the effective computed colour (the ancestors' backgrounds
composited, alpha included; border colour only when the border width is above zero;
gradients and images ignored) is exact and gives the same distance measure.
Screenshots are still saved for people. (2) *Judge in Python, measurement in
TypeScript.* Everything that feeds the PR comment is already Python with pytest and
hand mutation checks; the maths and the comment text are easiest to pin there.
(3) *npm packages, not vendored copies.* Babel alone is about 3 MB; the packages are
lock-file hashed and installed by the existing `npm ci`. Cost: three more dev
dependencies plus the three small ones they pull in (`loose-envify`, `js-tokens`,
`scheduler`) in `e2e/`. (4) *Desktop projects only.* The console design has one
layout; at phone width the comparison would only say a desktop design is not a phone
design. The two phone projects record the marked screens as "not compared" with that
reason, so the gap is visible. (5) *Advisory, with starting tolerances.* 8 px for
layout and ΔE 3.0 for colour are starting values per region in the map; about 2.3 is
one just-noticeable difference, so 3.0 flags what a careful eye sees; 8 px absorbs
font and sample-data differences without hiding a misplaced block. They are agent
choices, expected to be tuned after the first PR comment; the owner approved them as
starting values on 2026-11-07. A gate would be red on day one, because the designs predate much of
the console (the journeys document that describes the console is dated 2026-09-24).
**What it does to the comment, and an open decision.** One more optional section in
the existing marker comment; without `--fidelity-dir` the comment is unchanged. The
reports are produced by the pull request's own code and the comment job holds the
write token, so the loader validates every record (schema, verdicts, colour strings,
finite numbers, bounded counts, lengths), reports a malformed one (the rest of the
feedback is still posted, then the run exits 2), rebuilds the text from parsed fields
(the one exception is an error verdict's reason, a short free-text string shown after
`_clean` and a 200-character cut) and passes every shown string through `_clean`, as the
other producers do.
The same finding in three engines is one row listing the projects (numbers are shown in
whole pixels, so a hundredth of a pixel between engines does not split a row; **superseded
by KAN-278: folded within 1 px, and the comment is no longer a table**); the
section has its own cap of 12,000 characters and 60 rows, so it is cut before the
screenshot and token rows are, and it names the artifact below.
*Decided by the owner on 2026-11-07:* as built, fidelity findings alone create the
comment, which is what "a page with an export gets a fidelity result on its PR" asks for; because the
designs predate the console, nearly every PR then carries the comment until the
differences are fixed or the tolerances tuned (one comment per PR, updated in place).
The alternative, to update an existing comment only, was declined for now; one constant,
`FIDELITY_CREATES_COMMENT`, switches it if the noise proves too much. A clean fidelity result alone never creates
a comment but does rewrite an old one, and a missing fidelity folder is reported as
incomplete, never as clean. A difference never turns a job red; a pipeline fault
(design does not render, a font face missing, an outside request, a stale design
selector, unreadable measurement) does, as with the other producers. In CI the judge
runs after the suite even when the suite is red; a missing measurement folder (the
spec did not run) is an empty result, not a second red job. Its folder and the
screenshots are uploaded as the `design-compare-report` artifact (14 days); the
comment job downloads it.

*Decisions made after the first design and code reviews (KAN-227).* **Marking
is the owner's, with no count pinned:** a test that fixed the marked set at
Overview and Sign-in was removed because the first thing the owner does is mark
another screen, and that would have turned the unit job red; the map contract
test still checks every marked screen is sound. **Known differences are silenced
in the map, openly:** the map switches some axes and colours off, each for a
stated reason; the owner reviewed and accepted them on 2026-11-07. `repos_table` position and
height were off because the design's topbar was 10 px
taller than the portal's (until KAN-293) and its sample content has other row counts, so one real
difference would cascade into every block under it. Since KAN-296 the `meter_first` top edge is
compared (measured 2026-11-15 on the three engines: 0, 2 and 8 px off, inside the 8 px tolerance); the
`meter_first` height is off (owner decision 2026-11-15; the design lacked an at-limit state, operator task KAN-302) and the
`repos_table` top edge stays off because the strip is 19.5 px taller than the design's on the
seeded Overview (that account is at its plan limit, so the Repositories cell carries the limit
note the design's sample does not), measured +20.5, +22.5 and +12.5 px; *KAN-333 (2026-11-17):* the per-row controls now
share one line (the design's layout) and the table is 277 px against the design's 283 on Chromium — three rows against
four, so height stays off as sample content; the top-edge numbers above are unchanged (the strip above did not move);
*owner decision 2026-11-17:* the controls and the connect button stay as working product. *KAN-302 (2026-11-19):* the design
now has an "At plan limit" state (State menu; 5 of 5 repositories, the Repositories cell with the page's limit note), but
Overview is still measured in the design's default state, so `meter_first` height and the `repos_table` top edge stay off for
now: measuring Overview in the at-limit state would change its fingerprint (the design's visible text), and every screen's
"Overview" menu link, which lands on the default Overview, would then read as a new click difference. Which way to measure the
at-limit strip is the owner's call (a separate map screen, or a seeded account below its limit). `sidebar` height is off because
it follows the whole page's height, which depends on sample content (an inference
from the map). `logo`,
`repos_table` and `page` colours are off because the wrapper paints nothing in one
of the two versions. `page` position and height are off because the sign-in design
draws the real screen inside a mock browser window. *Final (KAN-336, 2026-11-18):* the window stays in
the design, because its address bar is what shows the sign-in round trip (the console, GitHub's
consent screen, back to the console); so these switch-offs, and the same three on Sign-in cancelled,
are permanent, not waiting for a design change. The app side uses
`>> nth=0` for the first meter and the first table because the console shows
several and the design shows one; the map is data, not generated test code, so the
positional rule for generated tests does not apply, and "first" is written out.
There is no waiver list: a known difference stays a row in the comment until it is
fixed or its tolerance is tuned, which is why creating the comment is the owner's
open decision above. **Sign-in is rendered at 1360 by 1000** (`design.viewport`)
because the design needs that window to draw at scale 1 (measured); the app side
uses the project's own viewport, and the first run showed no finding on the page or
header width from the difference. The sign-in design logs a runtime error of its own
(`reading 'vp'`) and still renders; it is the design's, not ours, so it is not
treated as a failure. **Fonts:** the renderer matches the one Google Fonts URL both
design files use in full (a test pins it to the files), so a refresh that asks for
another family is refused and named; `fonts_required` is kept by hand per screen, so a
face a page draws but the list omits is not caught; faces are loaded side by side,
and the layout is held still a second time after they load, because a font arriving
can move text. The `prepare` selectors (the sample-data banner) must each match
something or the spec fails naming them, so a stale one cannot silently leave the
banner in the layout. A refused request is named in the error when the design page
fails to start. **A result that could pass for clean is not clean:** a summary of a
run that measured nothing (no measure folder, no projects, zero screen checks) is
treated as unavailable, the judge names the expected browser projects that left no
measurement file (`projects_missing`, pinned equal to the Playwright config), the
comment says which, and CI requires the default run to list the measuring spec. A
malformed fidelity report no longer silences the screenshot and token feedback: the
rest is posted with an "Incomplete" note and the job then ends red, so the fault is
seen. When only design differences are shown and the e2e job failed, the comment
says so, because the red job may be the comparison's own spec. Numbers are shown in
whole pixels and counts are bounded.
**Other workflows:** the weekly Healer and the baselines workflow run the whole
default suite, so a pipeline fault in the three design specs can reach the Healer,
which proposes a pull request that a person reviews; that is accepted and revisited
if it is noisy. Differences between engines are folded only when the rebuilt text is
identical (**superseded by KAN-278**; a computed-style finding is still a per-engine measurement, as in the
PR-feedback section above; here the text carries the numbers, so equal text is the
same fact).

**A report a person can read (KAN-278, A15c).** The owner's first look at the
KAN-227 comment: a table of measurements under internal names ("height is 64 in
the design, 54 on the page") cannot be read at a glance. The goal is that a person
opens one page and *sees* what differs. Requirements:
`.requirements/20261108T132345Z_e2e_design_readable_report/REQUIREMENTS.md`; steps
`steps/e2e_design_report_*.md`. Nothing new is measured (one exception, below); the report
is a new way to show data the comparison already holds, and the comment becomes a short
summary of it. This section **supersedes** two KAN-227 statements above: "the same finding
in three engines is one row ... 60 rows" and "differences between engines are folded only
when the rebuilt text is identical"; the comment is no longer a table.
*One plain-language layer, two readers.* A new standard-library module,
`e2e/scripts/design_plain.py`, with no I/O, is the only place that (1) validates a finding
and the display text that came with it, (2) turns it into a sentence in plain words ("Top
bar is 10 px shorter than in the design", "Sign-in card sits 62 px higher than in the
design"), (3) folds the same difference seen in several browsers into one, and (4) orders
differences by how large they are. The finding validators move there from `pr_feedback.py`
(`_clean`, the Markdown guard, stays in `pr_feedback.py`; the report uses `html.escape`).
Both readers import it: the PR comment and the report builder
(`e2e/scripts/design_compare_report.py`). *Why one module and not two copies of the
wording:* the comment and the report must never describe the same difference in two
ways, and the folding rule is exactly the part the first CI comment got wrong. The
builder must not import `pr_feedback.py` (it pulls in the vision reviewer).
*Friendly names, checked again at read time.* The screen map gains a display `title` per
marked screen and a display `label` per region (letters, digits, spaces, hyphens, at most
40 characters). A map contract test fails a marked screen or region without one, saying
which key to add. The judge copies them into its reports, and lists every region a screen
compares with what is actually *checked* on it (`left edge`, `top edge`, `width`,
`height`, `colour`; derived from the map's switched-off axes and colours). *Why the readers
validate the same pattern again:* the comment job holds a write token and reads files the
pull request's own code wrote; before this change the only free text it rebuilt a
sentence from was a plain id, and now a display label would be. The contract test checks
the committed map, not what a run wrote. The honest limit: a pull-request author can edit
the scripts and the workflow anyway (KAN-227 accepted this), so the validation protects
against a buggy or steered producer, such as an agent-written pull request, not against a
malicious author.
*Folding.* Findings of one screen are one difference when they share region, kind, axis or
property, side (for the kinds that have one) and direction, and their size differs by at
most 1 (px for layout, ΔE for colour) from the cluster's smallest value. Sizes are
compared in whole hundredths (floating-point subtraction puts 190.6 - 189.6 above 1).
Sorted by size, a value more than 1 from the cluster's start opens a new difference: no
chaining, so a run of 1 px steps cannot melt into a 10 px blur. The difference lists
every browser that shows it and its sentence follows its largest value. *Why not just
round, as KAN-227 did:* rounding splits a pair at the boundary (190.4 and 190.6 round
apart); the first CI comment had half its 16 rows as one difference split across
engines. A browser that stayed just under the tolerance is not listed; on such a difference the
report says "the other browsers are within the allowed difference" only for browsers whose verdict
for that screen is `match` or `differs`, and "not measured" or "could not be compared" for the
others, because a missing finding alone cannot tell those apart. The sums are `round(x * 100)`, not
truncation (189.6 * 100 is 18959.999...).
*Order: "how large".* Layout and colour have no common unit, so size is the **multiple of
the allowed tolerance**: a 66 px height gap with an 8 px tolerance is 8.3, a ΔE of 3.2
with a tolerance of 3.0 is 1.1, both capped at 99; a border on one side only counts as
2.0 and a missing region as 100 (it is the largest thing there is, and nothing else can
tie it). A tolerance of zero or below is a malformed record, not a divide by zero. Ties:
label, then sentence. *Why this and not "pixels first, colours after":* it puts a barely
over-tolerance layout gap below a glaring colour change, and needs no second ranking
rule. The weights and the colour wording ("slightly" below 2 times the tolerance,
"clearly" from there) are agent choices, open to tuning like the tolerances.
*Pictures at one scale: fixed at the source.* The page picture is taken at CSS scale
(`scale: "css"`, `helpers/screenshot.ts`); the design picture was not (`captureDesign`), which is why
the WebKit design picture is 2560 wide. Step 3 gives `captureDesign` the same
`scale: "css"`. That is the one change to the measuring side and it changes no measured
box (boxes were always CSS pixels). The capture then fails the spec if the PNG is not the page's
CSS width, in CI on all three browsers, and a contract test pins `scale: "css"`; the builder's own
note about boxes past a picture only catches pictures that are too small, never a regression to
2x. The builder reads each picture's width and height from
its PNG header, which are then CSS pixels, and sets the two pictures of a browser side by
side with widths in proportion to those CSS widths: one scale. Outlines are positioned in
percent of the picture's own size and clipped to it, so they stay put when the page is
resized. The pictures need not be the same size (page 1280 by 909, design 1280 by 720;
sign-in page 1280 by 720, design 1360 by 1000), and a box that reaches more than 2 px past
its picture gets a visible note instead of a silently wrong outline.
*The report.* One self-contained HTML file, `report/design-report.html`, written by
`design_compare_report.py` into the folder the existing `design-compare-report`
artifact already uploads (14 days). Per marked screen: a heading with the verdict, the
worst across the measured browsers (could not be compared, then differs, then matches),
naming the browsers behind it ("Matches the design in Chromium, Firefox and WebKit"; **superseded by KAN-332**: a screen with
no differences now reads "No differences in the measured part in Chromium, Firefox and WebKit");
browsers the judge could not find or that are not compared (the phones) appear once in a
note and never as a pass; a browser switcher when several browsers have pictures; the
design and the page side by side; an overlay of the page over the design with an opacity
slider; every region that differs outlined in red on both pictures with a number; the
numbered list of plain sentences, largest first, each naming its browsers; and the
regions that match, each with what was checked (so a table whose position checks are
switched off is not reported as matching in position). *One overlay, one picture:* the
side-by-side and overlay views are the same two `<img>` elements laid out two ways (a CSS
grid cell for the overlay), so no picture is embedded twice. The sign-in overlay will not
line up, because the design draws that screen inside a mock browser window; the report
says so.
*Outline model.* One outline per region and side, carrying the numbers of every difference on
that region ("1, 3"). A region missing on one side is outlined where it exists. In a browser
view the numbers count only the differences that browser shows, and the others are dimmed in
the list. Numbers are fixed per screen (a region can read "1, 3" in one browser and "1" in another); the tooltip
holds every sentence of the region. A position measured relative to another region (the sign-in
heading inside the card) says "(measured inside Sign-in card)" in its sentence; the finding carries
only the anchor's plain name (`relative_to`), and the reader looks up its label among the screen's
validated regions, so no new free text crosses the trust boundary. *Why numbered outlines with the
sentence below, rather than the sentence written on the picture:* three or four long
sentences laid over a 1,280 px screenshot hide what they point at. Each outline carries its
number and the sentence as a tooltip.
*Trust and caps.* The report is built from files that pull-request code wrote and is opened by
people. Every string passes `html.escape`; ids in markup are generated or match a plain-name
pattern; the page carries a Content-Security-Policy as the first element of `<head>`:
`default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-<hash>';
base-uri 'none'; form-action 'none'`, with one inline script (event listeners added from the
script, never inline handlers) named by its hash, so an escaping slip still cannot call out;
the page has no outside link, font, script or request. Caps: 50 screens, 20 browsers, 200
differences a screen, a picture of 2 MiB and 8,000 pixels a side (the header is read; a tiny
file can declare a huge size and the reader's browser would decode it), each JSON input 4 MiB
(it is read whole, and pull-request code wrote it), the file 12 MiB (a parameter). Only the
differences that are listed carry outline numbers, and a screen no browser compared lists no
"Matches the design" regions (an error or a phone says nothing about a region). A picture that is not a PNG, is too big or unreadable is **left out with a
visible note** and the run still exits 0, because a legitimately long future screen must not
turn an advisory job red; when the pictures together would pass the file cap the later
browsers' pictures are left out and the page says so, while the list of differences stays
complete. Only bad *data* (unreadable JSON, wrong schema, an invalid text field, a non-finite
or huge box, a non-positive tolerance) makes that browser or screen an error block in the report
(everything else is still shown) and the run exit 2, which ends the CI step red (a pipeline fault, as
with the judge). No `summary.json` or no report folder means the spec never ran: no report, exit 0,
like the judge's missing measurement folder; the step runs under the judge's own condition. The map
contract test and the judge's `load_map` refuse a zero or negative `layout_px` or `delta_e`, so an
owner's "be strict" edit cannot redden the job later. Picture area is capped too (12 megapixels), and
without scripts every browser's view is shown, stacked. *Accepted
gap:* no CI test opens the report in a browser, so a refactor that kills the slider is caught
only by the hash and parse tests; the real-browser check is done once by hand for this change
and recorded in the step notes.
*The comment.* Per marked screen: a bold title with the verdict, up to 4 plain lines
(largest first, each naming its browsers) and "and N more in the report", or "matches the
design"; then, once, one sentence with the link. The heading names only the browsers whose
verdict is "differs" (the report's heading does the same), and when the section is too long
the matching screens are dropped before the differing ones. The poster treats a `match` verdict
with findings, a `differs` verdict without any, and a repeated screen id as producer faults
(exit 2): the old table showed rows whatever the verdict said, and a contradiction must not
read as "clean". The raw table and the "(+160 px)" numbers
are gone from the comment. Kept from KAN-227: the footer with the counts, the note naming
browsers with no measurement, the "e2e job failed" note, the 12,000 character cap, the rule
that differences alone create the comment, and the "Incomplete" handling. The link is the
upload step's `artifact-url` output, carried by a job output to the comment job (the
screenshot images use the same pattern). The poster accepts it only when it is
`https://github.com/<repo>/actions/runs/<digits>/artifacts/<digits>` (ASCII digits, full match) for the
repository it was given (it goes into Markdown; another host falls back); otherwise it acts as if empty and the sentence names the
artifact and gives the run link. GitHub documents that URL as a download for logged-in
people, so the sentence says "download, unzip, open `report/design-report.html`". The artifact
is overwritten on a re-run, so an old comment's link can lead to a gone artifact; the run link
beside it still works. GitHub gives automation no way to attach pictures to a comment (the
KAN-220 decision), which is why the comment links to the report instead of showing images.
*Departure stated so it is not mistaken for an accident:* the artifact is a zip, so the report
needs a download and an unzip. Uploading the HTML alone with `archive: false` would be one
click shorter, but GitHub then names the artifact after the file (renaming
`design-compare-report`, which the comment job downloads by name), and its documentation does
not say that the file opens in the browser from the artifact page; the owner asked to extend
the existing artifact. A second, single-file artifact can follow if the unzip proves annoying.

**Every screen with a real page is compared (KAN-280, A15d).** KAN-227 marked two screens
(Overview, Sign-in); this change marks nine more, so the comparison covers every console screen that a
browser can open: Tokens, Usage, MCP setup, Billing, Change plan, Cancel plan, Overview with the quota
reached, Overview with no repositories, and the cancelled sign-in. Eleven marked in all. Requirements:
`.requirements/20261108T161938Z_e2e_design_mark_all_screens/REQUIREMENTS.md`; steps
`steps/e2e_design_screens_*.md`. No new judging, report or comment code: those take any number of
screens (KAN-278). What is new is data in the screen map, one capability in the measuring spec, and two
contract rules.
*The design side had no way to reach a second screen.* The map has recorded `design.steps` since KAN-227
(click a menu item, or choose a state in the design's State menu), but only the contract test read them,
to check the label occurs in the design file. The spec measured whatever the design showed first,
Overview. `runDesignSteps` (`helpers/design_render.ts`) performs them: after the runtime has started and
before the screen's own `ready` is awaited. *Runtime start:* before each step it waits for the step's control
to be visible, and only then counts matches, because the runtime compiles in the browser and a count taken
too early would read as a stale label (worst on WebKit and in CI); it waits for the layout to settle after
each step, and looks the control up afresh each time (the design re-creates its `select` on every state
change). *The mouse is moved out of the way after each step:* a click leaves the pointer on the control, and
the design paints a hovered control in its hover colour, so the clicked menu item would be measured in a colour
no visitor sees at rest. *`ready` must say which screen:* it must be false before the steps run, and the spec fails, naming
the screen, when it is not, because a `ready` that the opening Overview already satisfies would measure the
wrong state with no error. So a console screen's `ready` is its own title in the top bar, or a block only
that state draws. A `click` finds the one `button` that has a descendant whose whole text equals the
label (not the button's accessible name: the menu buttons carry a badge, so "Tokens" is not their whole
name; measured, the exact-name match found none); a `select`
chooses the option with that label in the design's one `select`. *The contract test cannot prove a label is a
button:* it checks the label occurs in the design file (labels live in the prototype's script, not in markup),
so a stale label is caught by the spec run. The spec also asserts that the real page answered below 400
and ended on the mapped path. *Why a miss fails the spec and is not a
finding:* same rule as a stale design selector (KAN-227): a label that matches nothing or two things
means the design was refreshed and the map is stale, and that must not look like a portal gap. *Why the
labels stay words and not selectors:* they are the names a person sees in the design, they are checked
against the design file by the contract test, and a prototype's own control layout is its to change.
*Connect is not markable, and the contract test could not say so.* The map pointed `connect` at
`/console/connect`, but the real console lists repositories as a section of Overview and serves that path
only for the form post (`e2e/routes.json`: POST; a visit answers 405). The contract test checked that the
path exists in the manifest, not that it serves a page. New rule: **a mapped route must have a GET entry
in the manifest.** `connect` is unmarked with `app: null` and a reason, like `unsupported_language`; the
owner confirmed that on 2026-11-08, which makes the count **11 marked, 5 unmarked** and not the ticket's 12 and
4. If the owner later wants the design's Connect screen compared, the real counterpart is the Overview
repository list, which is a mapping and tolerance decision of its own. *The cancelled sign-in had the
wrong page.* `/console/auth/cancelled` without `?trip=login` renders screen 2a ("Login could not be verified");
only `?trip=login` renders screen 1, the one the design's "1 Cancelled" draws (`main.py` `auth_cancelled`).
The map's route now carries the query and the contract test accepts a query on a served path.
*What is compared on the new screens, and what is not.* Each screen compares the current menu item (so a
wrong highlight or menu order shows: the design lists Tokens before Usage, and the console too
since KAN-293, which found it listing Usage before Tokens) and one to three content blocks that have a clear counterpart on both sides. The
side menu and the top bar are not repeated on every screen: they are one shared layout, Overview checks
them, and repeating a 10 px top-bar difference eleven times would bury the report. A design block with no
counterpart (the design's Plans cards on Usage) was not listed; KAN-282 reports such blocks (**superseded by KAN-332 for
the Plans block**: the page has had one since KAN-300 and Usage now lists it as the `plans` region). Block pairs
are chosen by heading text on the page side (`h2:text-is("...") + div`), because the page's markup has
test ids only on a few blocks and heading text is what a person sees.
*Tolerances.* The defaults stay 8 px and ΔE 3.0. Two kinds of switch-off, both from the KAN-227
precedent: `y` was off for every block below the top bar (the design's bar was 10 px taller, so one real
difference would otherwise appear on every block). Since KAN-293 the bars are equal and `y` is on wherever the block
matches on all three engines (**KAN-332** makes one named exception, the Usage screen's Repository sizes top edge, which is
on although it differs, so that the difference shows); it stays off where the page's layout still differs from the design's (the table says
which, see section 4.7.1). `h` is off for blocks whose height follows sample
content (rows, paragraphs). The list of every switch-off, by screen and region, with the reason, is in
the table below (one row per region that has a switch-off; a contract test keeps the
table equal to the map, so neither can change alone); the owner confirms it. Nothing is widened to hide a difference a person would call real, with one named exception: the width of
Sign-in's GitHub button (KAN-298, section 4.7.1), a label difference that goes when the label matches.

| Screen | Region | Switched off | Reason |
|---|---|---|---|
| Tokens | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Tokens | Token list | top edge, height | Top edge: above its list the design draws an intro sentence (two lines) and the one-time panel "New token - shown once" (the token value with Reveal and Copy, 999 x 143 px at y 160.4), then 28 px of margin: 160.4 + 143 + 28 = 331.4, exactly the design's list top. The page shows a token once, on the page that answers the create request, and never stores it, so its list page has no such panel and its list starts at 126 px, 205 px higher (Chromium, 2026-11-17; the CI run of that day had the three engines within 2 px). The 205 is about 68 (intro sentence and its margin) + 171 (panel and its margin) - 34 (the page's own heading "Your API tokens" and its margin). The page's create form is already below the list, as in the design, so there is nothing to move (owner decision 2026-11-18, KAN-334 bullet in section 4.7.1). Left off for as long as the design always draws its sample panel; since KAN-293 the frame itself adds no offset. Height: follows the sample rows (295 px for the design's four rows against 184 px for the account's two real tokens). |
| Usage and quota | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Usage and quota | Repository sizes | height | Height: the row count is sample data (Chromium, 2026-11-17: 243.3 px in the design with three rows, 181 px on the page with three rows too: the persona connects three repositories). The top edge is compared since KAN-332 (it was 12.54 px lower on the page; KAN-331 removed that gap, so it now matches: section 4.7.1, "The Usage and quota page matches the design"); since KAN-294 the block is in the right column (left edge and width match). The Usage card height and the Plans block are compared since KAN-332 as well. KAN-331 (2026-11-19, Chromium): 263.42 px on the page against 243.28 in the design (+20.14), because the page's closing note also carries the agent-query count (owner decision); the height stays off and is not widened. |
| MCP setup | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| MCP setup | Configuration card | height | Height: 655.8 px in the design, 773.3 on the page (+117.5; Chromium, 2026-11-18, Firefox 762.9). Taken apart: +182.7 above the first card (the page's two paragraphs and its "Mint a token" button against the design's one sentence: the first card starts 268.5 px below the column top against 85.8), -77.2 in the three command cards (456.8 px against 534: 102.4, 252 and 102.4 against 138.4, 277 and 118.6), -4 between the cards (16 px gaps against 18) and +16 below the last card; 182.7 - 77.2 - 4 + 16 = 117.5. *Owner decision 2026-11-18, KAN-335:* the paragraphs and the button stay (a token is shown once and never stored, so the page cannot say "paste as-is"; shortening them is new customer wording that needs the owner's exact text), so the check stays off. The top edge is compared since KAN-293 (matches on all three engines). |
| MCP setup | Agent tools list | height | Height: 605.3 px in the design, 702.6 on the page (+97.3; Chromium, 2026-11-18, Firefox 699.9 against 605.3). Since KAN-335 the four tool-group rows are the design's (102, 103, 135 and 103 px against 103, 103, 135 and 103); what is left is three page-only things in the column the region measures (heading, intro, card): the page's own, longer intro sentence (the card starts 188.4 px down against 156.9, +31.5), the fold-out "What each tool does" that the owner chose on 2026-11-18 (41 px) and the page's own closing sentence about diagram data, longer than the design's (120.2 px against 94.4, +25.8; its wording is pinned by tests); 31.5 + 41 + 25.8 less 1 px (the first group row has no hairline above it) is 97.3. Switching the check on would need a wider tolerance or removing what the owner chose, so it stays off (fallback agreed before measuring, KAN-335 bullet in section 4.7.1). The right column is compared (the design's region is the column), so the top edge is compared since KAN-294 (matches on all three engines). |
| Billing | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Billing | Manage links | top edge, height, colour | Top edge: the design puts its buttons directly under the four figure rows inside the plan card; the page keeps its usage meters above the figure rows (KAN-300 kept them; the design's Billing screen has no meters at all), so the button row starts 380 px lower (Chromium, 2026-11-16). Where the 380 px comes from (block positions of the Chromium run of 2026-11-17; the 241 px block in that run is the four figure rows, not the meters): about 162 px of the page's own plan lines above the meters, about 243.5 px for the two meters with their margin (124.5 + 16 + 75 + 28), the figure rows 241 px against the design's 283, and 18 px between the rows and the buttons. Owner decision 2026-11-18 (KAN-337): the meters stay on Billing, so the top edge and the height checks stay off and the tolerance is not widened. Moving the meters alone would not make them match (about 137 px would remain), so before switching either check on, the plan lines and the rows need a decision too, and the three engines need a fresh measurement. Height follows the content (Chromium, 2026-11-17: 72 px in the design, 42 on the page; top edge 412 against 792.4). Colour: the page's buttons are the page's own button styles, so only the left edge and the width are compared. |
| Change plan | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Change plan | Plan cards | height | Height: 251 px in the design, 305.4 on the page (+54.4; Chromium, block positions of 2026-11-17, persona `active`, where the current plan's card sets the height). Taken apart: the page's footer slot under each card's limits (a 14 px gap and a 40 px line or button) +54, the page's sentence bullets (102.4 px) against the design's three label and value rows (81 px) +21.4, and the design's extra price line above its rows -21; 54 + 21.4 - 21 = 54.4. There are no extra rows: the Free and Individual cards draw the same three limits (the Enterprise card differs on purpose, see the KAN-338 bullet in section 4.7.1). *Owner decision 2026-11-18, KAN-338:* the cards stay (the footer slot holds the status line or button of the account's state, "This is your current plan.", "Cancel your plan" or "Manage in Stripe", which are working product), so the check stays off and the tolerance is not widened. The top edge is compared since KAN-300 and matches since KAN-338: the page's intro paragraph is followed by 20 px, the design's gap, where it was 16, so the cards start at 158.4 px as in the design (the 4 px was hidden under the 8 px tolerance on Chromium, and by inference on Firefox, and showed on WebKit, whose design is 8 px lower, as 12 px). |
| Change plan | What changes table | top edge, height | Top edge: 487.7 px in the design, 513.8 on the page (+26.1; Chromium, 2026-11-17, before KAN-338's 4 px, which makes it +30.1): the cards' bottom edge is 50.4 px lower (54.4 taller, starting 4 px higher; the Plan cards row), less 24.3 px because the gap from the cards to the table is 54 px on the page and 78.3 in the design (the design draws a two-line billing sentence there; the page shows none for a paying account and puts the heading "What changes" above the table, where the design's heading is the table's own head band). Height: 297.3 px in the design, 314 on the page (+16.7): the page's rows are +75.5 (61, 61, 61 and 76.5 px against 46 each, because its table has one column per plan (Compare, Individual (current), Free, Enterprise) where the design's has a "from -> to" pair per row, so its labels wrap), its head band is +11.5 (52.5 against 41), and the design's closing note under the rows ("Caps raise the moment Stripe confirms payment ...") that the page does not have is -70.3; 75.5 + 11.5 - 70.3 = 16.7, so fixing the wrapping alone would not close it. *Owner decision 2026-11-18, KAN-338:* the cards stay, so the checks stay off and the tolerance is not widened; neither matches, so neither is switched on. Width and left edge match since KAN-295 (the table is in the left column). |
| Cancel plan | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Cancel plan | What you lose list | top edge, height | Top edge: the page has the design's headline since KAN-300 (its sentence under the headline differs, see the KAN-339 bullet), yet its card starts 12.54 px lower (188.38 against 175.84; Chromium, 2026-11-17), over the 8 px tolerance. The cause is spacing, not content: the page's section title leaves 14 px under it where the design's headline leaves 6 (8 px), and the page's sentence lines are about 2.27 px taller each (the left chooser starts 10.27 px lower, 165.19 against 154.92, with one line; the lose card 12.54 with two). No owner decision covers the top edge: removing the 8 px would leave about 4.5 px, under the tolerance, but `.o-section-title` is shared by every console page, so it is left to KAN-292 and the check stays off. Height: the design's three rows each have a title and an explanation, the page's two rows are single sentences (280.56 px in the design, 130 on the page, 150.56 less). *Owner decision 2026-11-19, KAN-339:* the single sentences stay, because writing two-part rows means new billing copy and the design's claims are not all true of the product (SYSTEM_DESIGN 4.7.1, the KAN-339 bullet), so the height check stays off and the tolerance is not widened. Width, left edge and border colour match since KAN-295. |
| Cancel plan | What you keep list | top edge, height | Top edge, measured from the lose card: the design's lose card is 150.56 px taller than the page's (three rows with a title and an explanation, against two single sentences), so the keep card starts 138.03 px higher on the page (334.38 against 472.41; Chromium, 2026-11-17), which is those 150.56 px less the lose card's own 12.54 px offset. Height follows the list length: 226.61 px in the design (three rows of 68.84, 47.92 and 68.84), 236 on the page (four single sentences), 9.39 more. *Owner decision 2026-11-19, KAN-339:* the page's single sentences stay (they say only what the code does; SYSTEM_DESIGN 4.7.1, the KAN-339 bullet), so both checks stay off and the tolerance is not widened. The order (lose, then keep) is the design's since KAN-295. Left edge and width match since KAN-295. |
| Overview with quota reached | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Overview with quota reached | Quota banner | height | Height follows the banner's text: the page's copy is longer than the design's two lines, so the banner is 123 to 124 px high against 84 to 85 (measured on the three engines, 2026-11-15, after KAN-297); the copy is KAN-300's. Position, width and both colours match since KAN-297 (left edge 225 and width 1055 on all three; background rgb(22, 25, 28) and border rgb(35, 39, 43) equal). The top edge is compared since KAN-297: 0, 2 and 8 px off on Chromium, Firefox and WebKit, inside the 8 px tolerance (WebKit sits exactly on it because the design's own top bar is 8 px taller there).  *KAN-300:* the banner copy is now the design's, but its height was not re-measured on the three engines, so the check stays off. *KAN-332 re-examination (Chromium, 2026-11-17):* the height is now equal (84 px in the design and on the page), so the "copy is longer" reason above no longer holds on Chromium; the check stays off only because Firefox and WebKit were not re-measured, and it is the first one to switch on for this screen. |
| Overview with quota reached | Usage cards | top edge, colour | Top edge: the page's strip starts 31 to 41 px lower than the design's (measured on the three engines, 2026-11-15, after KAN-297 made the banner flush and full width), because the quota banner above it is about 39 px taller than the design's (123 to 124 px against 84 to 85); that is the banner's copy, left to KAN-300, so the check switches on when KAN-300 has aligned it (*KAN-332 re-examination, Chromium, 2026-11-17:* the top edge is now equal, 176 px in the design and on the page, so only Firefox and WebKit are unmeasured since KAN-300). Height is compared again since KAN-302 (2026-11-19): the page's strip was 47.5 px taller because at the limits it adds the limit notes under the figures, which the design's sample did not show; the design's "Quota reached" state now shows the commit-cap note in the page's words and style (the commits cell, with its bars, is the strip's tallest on both sides). Colour: the wrapper's own colour stays uncompared (KAN-227); since KAN-296 the page's strip draws its dividers as the 1 px gaps of a line-coloured background. |
| Overview with quota reached | Repositories table | height, colour, texts | Top edge, compared again since KAN-302 (2026-11-19): it followed the banner and the usage strip above it, so the page's table starts 79.5 to 89.5 px lower (measured on the three engines, 2026-11-15, after KAN-297): about 39 px from the banner's copy (KAN-300) and 47.5 px from the strip's limit notes (the design has no at-limit state, KAN-302); it switches on when both are done (*KAN-332 re-examination, Chromium, 2026-11-17:* the table now starts 48.5 px lower, 479 against 430.5, which is the strip's limit notes alone: the banner no longer adds anything; *owner decision 2026-11-17, KAN-333:* the strip's at-limit notes stay; the design's "Quota reached" strip now shows the same note, so nothing is left to explain the gap). Height follows the row count (139 px on the page against 283 in the design, Chromium 2026-11-17: the Free-plan account has one repository, the design sample four; *owner decision 2026-11-17, KAN-333:* the seeded accounts stay as they are, so this stays sample data); colour as on Overview: the wrapper paints nothing in one of the two versions (KAN-227); texts: the design's sample repository names sit against the seeded customer's real ones and would read as one-sided (KAN-284). |
| Overview with no repositories | Current menu item | colour | Colour only: the colour is compared once, on Overview (until KAN-293 the console's highlight differed from the design's on every screen); here the item's position and the menu order are still compared. |
| Sign-in cancelled | Page background | left edge, top edge, height, colour | As on Sign-in (KAN-227): the design draws this screen inside a mock browser window (KAN-332 re-examination, Chromium, 2026-11-17: left edge 41 px in the design and 0 on the page, top edge 158 against 0, height 756 against 720). The window stays (KAN-336, 2026-11-18: its address bar shows the round trip), so this is final. |

*Departure stated so it is not mistaken for an accident:* the first run is expected to be red with
differences (the designs predate much of the console); this change adds them to the comment on purpose,
which the owner chose in KAN-227 ("differences alone create the comment").

**A "difference" view, and a real-browser test of the report (KAN-281, A15e).** The report only points at what
someone listed by hand in the screen map. Overview shows it: the design has three cards at the top (commits, repositories,
agent queries), the real page two meters, and nothing says so. (The ticket text says the reverse, three on the page and two in
the design; the report's own pictures, looked at on 2026-11-08, show the design with three. The view works for a box missing on
either side.) A person looking at the pictures can see it; the report never points at it. This change adds a
third view that needs no list, and the missing test that guards the page's one script. Requirements:
`.requirements/20261108T212552Z_e2e_design_difference_view/REQUIREMENTS.md`; steps `steps/e2e_report_*.md`. It
**supersedes the "accepted gap" sentence of KAN-278 above** ("no CI test opens the report in a browser"). The judge, the
screen map, the spec and the comment are untouched.
*The view.* A third mode button, `Difference`, beside `Side by side` and `Overlay`, in every browser view of every
screen. It lays the two pictures over each other, as the overlay does, and blends the page picture onto the design
picture with the CSS blend mode `difference`: a pixel that is the same in both goes dark, a pixel that differs goes
bright, and a box that exists on one side only lights up by itself. *Same two `<img>` elements, no new data:* the
mode only changes `data-mode` on the pair (the script already does that for any button), so **the script text, and
therefore its hash in the Content-Security-Policy, do not change**, no picture is embedded again, and the allow-lists of
tags and attributes stay as they are. Without scripts the page shows the side by side view, as before (the mode buttons
are script-only). *The outlines are hidden in this view:* the blend would invert them (a red outline on both pictures
cancels out where the boxes coincide) and they would read as differences of their own. *The slider does nothing in
this view,* as it does nothing in side by side today; the view is a fixed blend, not a mix. *Isolated, and the stacking rules are shared with the overlay but not its opacity.* The pair is an isolated stacking
context (`isolation: isolate`), so the blend meets only the design picture and never the card colour behind the pair
(which is light or dark with the reader's colour scheme and would be subtracted too). The overlay's
`opacity: var(--mix)` rule stays under `data-mode="overlay"` alone, so a slider moved in the overlay cannot weaken the
blend afterwards; a browser test asserts it. *Pictures of different sizes* (page 909 high, design 720 high): the part
of the taller picture that the shorter one does not cover has nothing to subtract against, so it is shown **as it is**,
not as a difference; the reading line says so. *Brightened threefold, decided by looking at the real Overview:* the
console is a dark interface, so two dark pictures subtract to near black and the first look (hand check, Chromium) showed
only faint ghosts. One CSS declaration on the isolated pair, `filter: brightness(3)`, made text, edges and the grey
panels where the layouts diverge stand out, and still leaves identical pixels black. It is on the pair, so it affects
only this view and never touches the script. The factor was chosen by comparing the Overview at 1 and at 3 (5 was also
rendered); it is an agent choice, open to tuning like the colour wording above. *Known limits, stated so they are not
read as defects:* a difference between two near colours (a light card on white, or one dark grey on another) is a few
levels of 255 and stays dim even brightened; and, until KAN-293, the design's top bar was 10 px taller than the console's, so every block
below it carried a thin ghost edge of that offset (the judge switched the top-edge check off for the same reason; since KAN-293 the offset is gone and that check is on again where blocks match). On
Overview the view shows *doubled text and extra edges* where the two layouts disagree, and the missing third box as the
design's card dividers with nothing under them; it points at where to look, it does not outline the box. The numbered
list stays the precise reading. *The reading line.* One line under the pictures, shown only in this view: "Dark means the
same, bright means different. Doubled text or an extra edge means something sits in another place, or on one side only;
font smoothing alone shows as thin edges. Where one picture is taller, the extra part is shown as it is." Written next
to the pictures and not in the page header because the reader meets it at the moment they need it. *Why not
`difference` as the overlay's default:* the overlay with a slider is the way to *compare*; the difference view is the
way to *find*; one mode must not hide the other.
*Why not compute the difference in Python or in the script:* it would need the picture bytes decoded (the builder is
standard library only, with no image decoder) or a canvas in the page (the policy has no script for pictures and the
reader would trust a second script). The blend mode is the browser doing it for free, with no new surface.
*The browser test.* `e2e/report_tests/design_report.spec.ts`, run by its own config `e2e/playwright.report.config.ts`
(Chromium, Firefox and WebKit; no web server; the page is opened as a file). It opens the generated
`e2e/design-compare/report/design-report.html` (or the file named by the `DESIGN_REPORT` variable; a relative path is
taken from `e2e/`) and checks: the script ran (the `js` class is on the page, which a blocked script never sets; **this
is the primary signal**), the page raised no Content-Security-Policy violation (a `securitypolicyviolation` listener
installed before the page loads, and the console; extra signals, because engines report policy violations
differently) and no uncaught script error (`pageerror`; a script that throws after setting `js` would pass the first
check), the three mode buttons
change what is shown (the pair's mode, the pressed button, and in the difference view the blend mode of the page
picture), the slider changes the page picture's opacity in the overlay, the browser tabs switch the visible view and dim
the list entries, and every picture is shown once (each view holds exactly two images, each image decodes, and
switching modes adds none), and in the difference view no outline is visible and the page picture's opacity is 1 even
after the slider was moved in the overlay. A report with no screen, or with no screen that has browser tabs, fails
with a message naming what is missing (the e2e job always compares three desktop engines, so a single-browser report
is itself a fault). *Three screens stand for all, not every screen:* the first, the first that has an outline (it must
vanish in the difference view) and the last (its pictures have other sizes); *since KAN-298, a console that matches its design
has no outline anywhere, so a view without one gets a stand-in built like the builder's own (a `div.box` with a `span`), which
exercises the same CSS hiding rule; real outlines are used whenever the report has them, and a copy of the report without the
rule still fails the test;* for the tabs, the first and the last
screen that has them. The mode and tab code is one piece of script for every view, and walking all eleven screens took
over 90 s in Firefox on a slow machine (about 30 s in Chromium); a defect that only one screen's data could trigger
would be a defect of the builder's markup, which its unit tests read for every screen. *Why a separate config and folder, not a file in `e2e/tests/`:* CI builds the report
**after** the default run (the judge and the builder run on the suite's output), so a spec in the default run would
read a report that does not exist yet; the default config is pinned by contract tests that forbid a new ignore
rule; and a command-line filter cannot reach outside `testDir`. The billing-live suite is the precedent for a second
config. *Its own results folder:* Playwright empties its `outputDir` at the start of a run, and the default run keeps
its failure traces in `e2e/test-results/` for the "failures only" upload; the report config writes to
`e2e/report-test-results/`, which the failure upload also names, so neither run erases the other's traces. *Why all three desktop engines and not only
Chromium (the ticket's minimum):* the page is static and opens as a file, so an engine costs seconds; and the blend mode
is exactly the kind of feature engines differ on. *Why a red step for a broken page:* a page that does not work is a
pipeline fault, the same class as the builder's exit 2, and that also ends the job red; a *difference* between the
design and the console still never does. (A red e2e job already adds the "e2e job failed" note to the PR comment; a
broken report page is a reason for that note, because the comment links to it.) CI runs it after the builder, before the
upload, only when the builder succeeded **and a page exists** (`hashFiles`): the builder exits 0 with no page when the
spec never ran, and a second red step there would hide the real cause. It calls the Playwright command line by path with
`--config=` (as the billing-live step does, and without the text of the suite's own command, so the pins that look
for that command keep finding the real one), from `e2e/`, with `HOME=/root` (Firefox refuses a `HOME` it does not own).
*Proof that the test guards, on every run and not once:* the spec carries two canaries, run on all three engines: a
copy of the report with a wrong script hash, which must fail the "script ran" check, and a copy with a valid hash but the
mode listener removed (the spec recomputes the hash), which passes that check and must fail the mode check; each is
matched by its message, so it cannot pass for another reason. That also answers, in each engine, whether a policy violation on a page
opened as a file is observed. They are also run by hand on the real report once (step notes).

**The blocks no listed region covers (KAN-282, A15f).** The comparison checks only the regions the map lists by
hand, and nothing said what it never looked at: a screen reading "matches the design" could have most of its area
uncompared (the design's Overview draws three cards in the top row, the page two meters; only the first card is a
listed region, and KAN-280's "the design's Plans cards on Usage" sits in the same blind spot). KAN-281's
difference view shows such gaps by eye but neither names nor counts them. This change makes the gap explicit:
per marked screen, on both sides, the large visible blocks are measured, the ones the listed regions already
cover are classified away, and the rest are shown as dashed outlines in the report with one plain line per view,
plus one short line per screen in the pull-request comment. Requirements:
`.requirements/20261111T163014Z_design_unlisted_blocks/REQUIREMENTS.md`; steps `steps/e2e_design_blocks_*.md`.
Advisory only: for well-formed data no verdict, tolerance, exit code or comment-creation rule changes; malformed
block *data* stays in the existing fault class (that screen's error), exactly like a malformed region box.
*What a block is.* A rendered element at least 40 by 40 CSS pixels that paints its own background (computed
background colour with alpha above zero) or border (a side with width above zero), or is a direct child of an
element a listed region matched. `html` and `body` are the canvas, never a block on it. Hidden (zero client
rects, `visibility: hidden`, `display: none` — the map's `prepare` hides the design's banner and controls with
`display:none`, so they cannot appear), zero-size and off-screen (entirely outside the document scroll box)
elements are ignored. An element whose visual mass is a gradient or a background image, with no colour and no
border, is invisible to the collector — the same stated limit as the colour check (KAN-227). Boxes in page
coordinates rounded like the region boxes, listed in document order; capped at 200 per side per screen keeping
the *first* 200, and the entry says how many were dropped (`truncated`), and the report line names truncation per
side, so under-reporting is visible where the outlines are (the comment line carries no hedge of its own; the
report is where truncation is named). The direct-child rule was added with the child-count check (KAN-283) in
mind, which would have wanted the items of a row or list, which need no background of their own. KAN-283 counts
the children in its own pass instead (see its section: the list is capped and carries no parent), so the rule now
only serves a child that overflows its parent, which still needs no paint of its own to be seen; such a child is
classified covered by its parent region anyway, which is correct there. It is left as it is: removing it would change
what KAN-282 reports for no gain.
*Writer and readers.* TypeScript measures, Python judges, the pipeline's standing rule. The measurement entry
gains `blocks`, `page_box` (the document scroll box, what coverage is taken against) and `truncated` per side;
the judge validates them per screen — hostile or oversized input (wrong shapes, non-finite, out of range, too
many, a zero-area page box) is that screen's error, never a crash — and writes into the fidelity screen result a
`blocks` record per side: `coverage` (percent) and `unlisted` boxes plus `truncated`. Both readers of the
fidelity record (the report builder and the comment poster) validate it again through the plain-language layer,
as every file written by pull-request code demands; an *absent* `blocks` field reads as no data, never a fault,
so older producer output stays readable (the schema number does not move).
*Covered, unlisted.* A block is covered when a listed region's box contains it or it contains a listed region's
box; a region whose measurement box is `null` (the app side's "matched nothing") covers nothing, on purpose:
there is genuinely nothing there that was compared. An unlisted block contained by, or equal to, an *earlier*
unlisted block is dropped — the raw list is in document order, so the rule is deterministic, and stacked
wrappers painting the same box are reported once. A wrapper that contains a listed region counts as covered by
that region alone: deliberate, and the trade-off (the rest of a big wrapper's area is never named) is accepted.
Classification is geometric: a block inside a region whose top edge or height is switched off in the map counts
as covered although those axes were never compared — the report says "not compared", never "not checked".
*Coverage.* The union of the listed region boxes against the `page_box`, as a percentage rounded to one decimal.
Union, not sum: the logo and the menu list sit inside the side menu, and a sum would count their area twice.
*In the report.* Per browser view, one plain line — the coverages on both sides, the unlisted counts, and "and N
more blocks not counted" when the raw list was truncated — placed **after** the how-to-read line, because that
line's Difference-view visibility is styled with an adjacent-sibling selector and anything inserted between the
pair and it would silently hide it. The unlisted blocks are drawn as dashed outlines (class `dash`: a muted
dashed border, no number, no tooltip — the line under the pictures says what they mean) at the same percent
positioning as the red difference outlines, visibly different from them, and hidden in the difference view by
the same rule as the red ones (the blend would invert anything drawn on both pictures — the follow-up KAN-281
folded into this ticket). The one inline script, and so the Content-Security-Policy hash, is untouched; no tag
or attribute outside the allow-lists; no new picture. The picture-budget estimate gains the dashed markup's
cost, so outlines cannot squeeze a browser's pictures out of the size-capped page.
*In the comment.* One sub-line per screen that has unlisted blocks, under that screen's bullet ("5 blocks on the
page and 3 in the design are not compared (see the report)"); wording in the plain-language layer, counts folded
across the browsers that compared the screen (an errored browser says nothing, as with findings) taking the
largest. The line appears only when the fidelity section exists: comment creation stays "differences create the
comment" (the owner's 2026-11-07 decision), a fully clean run renders no per-screen bullets at all, and the
section's 12,000-character cap drops matching screens before differing ones — existing behaviours the line
inherits, stated so its absence on a clean run is not read as a bug.
*In the browser test.* The KAN-281 spec's outline checks extend to the dashed outlines: counted in side by side,
vanished in the difference view, back in side by side; the mode, tab and picture-count checks keep covering the
new markup unchanged.

**How many items a row or list holds (KAN-283, A15g).** The comparison checks each listed region's box and colour, so
a row with three cards in the design and two on the page matched as long as its first card did (Overview: the design's
top row has three cards, the page two meters; only `meter_first` is listed). This change counts the direct children of
the regions the map marks as containers, on both sides, and reports a different count as one plain sentence ("Usage cards:
2 items on the page, 3 in the design") in the report and the pull-request comment. Requirements:
`.requirements/20261112T135158Z_design_child_counts/REQUIREMENTS.md`; steps `steps/e2e_design_counts_*.md`. Advisory
only: a count finding makes its screen `differs` like any finding, and nothing else changes (no exit code, no
comment-creation rule, no picture budget, no script hash).
*The map.* Two optional region keys. `container: true` says the region holds repeated children and they are counted;
`counts: false` switches the count off on a container whose count legitimately differs (sample data, a loading
placeholder). `counts` may only be `false` and only on a container (a contract rule): `counts: true` would be noise,
and a switch on a region that is not counted would be a dead setting that reads as if it did something. The switch-off
table above knows it as "item count", so a real use must be listed there with its reason like any other switch-off.
*Why an explicit marker, not every region:* the sidebar, top bar and card regions hold children of different kinds
(a logo, a list, a button), so counting them would raise findings no person calls design faults, and the ticket says the
default is on "for regions marked as containers".
*What is counted.* The direct children of the matched element that are not `visibility: hidden` and
are at least `MIN_CHILD_PX` = 8 CSS pixels in both directions. `display: none` and `display: contents` children paint no box, so they measure 0 by 0 and fall
below the threshold without a test of their own (an explicit client-rects test was tried and proved redundant by
mutation, so it was dropped). The size test allows 0.01 px of rounding: iPhone emulation scales the page, and a box of
exactly 8 CSS px then measures 7.9999995 (found by CI, because the helper spec runs on the phone projects too; a
strict comparison counted one item too few there) (`design_measure.ts`, in-page
function, the constant passed in as an argument like the block constants). A visible absolutely positioned or fixed
child of 8 px or more (a popover inside the container) renders a box and is counted: "rendered" is the rule, and such a
child is a reason to mark `counts: false` or pick another element, not a bug. Grandchildren are never counted: a wrapper is
either the listed container or not counted, so choosing the right element is a map decision and no "finer wrapper rule"
is needed (the KAN-282 note asked). 8 px is below every real list item and above a screen-reader-only helper (1 px).
*Why not the KAN-282 block list* (the ticket suggested reusing it): that list is capped at 200 per side, carries no
parent, and keeps only 40 px blocks that paint or are direct children of a listed region, so a count taken from it
would silently drop short menu entries and stop at the cap; an exact count needs its own pass. The 40 px block threshold
stays (it is pinned equal to its Python twin) and the "tune the threshold" note is settled by the separate constant.
*Writer and readers.* TypeScript counts and writes `children` (integer) on each container region's measurement entry
(`design_compare.spec.ts` already writes whole `MeasuredRegion`s, so the spec itself does not change); the page side's
"matched nothing" region has none. The judge compares only when both boxes exist (a region missing on a side stays the
`missing` finding, which says more) and `counts` is not `false`; equal counts give nothing, different counts give
`{"kind": "count", "region", "label", "design", "app", "text"}`. A `children` that is not an integer (a bool is not one),
is negative, above `MAX_CHILDREN` (1000), or is absent on a counted container with both boxes present is that screen's
error whose message names the side ("region usage_cards: page children is not a count from 0 to 1000"). *Why absent is
an error:* the spec always writes it for a container, so an absence means a producer bug or measurement written by a
spec older than this change, and a silent skip would read as "counts match". *No clamp in the helper:* a real container
with more than 1000 direct children errors its screen instead of reporting a number, because clamping would make 1000
against 1500 read as equal. `MAX_CHILDREN` is pinned equal in the judge and the plain layer by the render contract, as are
the field name, the kind and the checked word.
*A region compared only by its count covers nothing (the KAN-282 interaction).* KAN-282 calls a block "covered" when a
listed region's box contains it, and coverage is the union of those boxes. A region whose every axis and whose colours
are switched off is listed for its count alone: nothing about its box is compared. Counted as covering, it would turn
the design's second and third top cards from KAN-282's dashed "not compared" blocks into "covered" ones (and raise
Overview's coverage), hiding the very gap this ticket reports as a count. So `design_compare._compares_box` gives such a
region the same treatment as a region that matched nothing on a side: its box covers nothing. A region with any axis or
the colours on covers as before. Checked on the real Overview: coverage stays 62.4% (design) and 46.3% (page) and the
same two cards stay dashed.
*The wording.* `design_plain.describe`: "`<label>`: `<app>` item(s) on the page, `<design>` in the design" (singular for
one, "0 items" for none; the noun is written once, after the first number, as the blocks line does). One neutral noun
("items") serves cards, menu entries and rows; the ticket's "boxes" was an
example. The page's count comes first because the sentence is written from the page's point of view like every other
("is 10 px shorter than in the design"). *Ranking:* as large as a missing region (`MISSING_SIZE`): a whole item present
on one side only is the largest kind of difference a list has, the ticket says so. *Folding, with two keys:* the
fold groups findings by the shared (region, kind) **plus the two numbers**, so the same region with the same two numbers
in several browsers is one difference, and a browser that shows 4 where another shows 3 is a separate difference (it
must not be folded under "3": there is no pixel window for a count, `_value` is 0). The *difference's own* `key` stays
(region, kind) without the numbers, because the report's "other browsers" sentence compares keys to find a browser that
shows the same kind of gap at another size. *"Other browsers" wording for a count:* a count has no tolerance, so the report
says "Same number of items in Firefox." and "WebKit shows another number of items (see 2)." and never "within the allowed
difference" (`_others` is kind-aware; ~~like the layout wording it speaks for every compared browser that shows no count
difference, including one where the region was missing and no count was judged: a known limit of that sentence, shared
with the layout kind~~ — a known limit of both sentences when written, **fixed by KAN-284 (A15h below)**: the sentences now
name only the browsers whose own findings hold no `missing` finding for the region, or, for a position measured inside
another region, for the anchor region either); the pull-request comment's heading says what is compared: "layout boxes, region
colours and how many items a row or list holds; text is not compared" (**superseded by KAN-284**: the heading names the
one-sided texts as the fourth check). *Checked words:* a counted container's `checked`
list ends with "item count" (`design_plain.COUNT_WORD`) so a match says the count was checked. It is a separate constant
and **not** in `CHECKED_WORDS`: the report lists every word of that tuple a region lacks as "not checked", and a region
that is not a container has no count to be unchecked (the design review caught this before it shipped). *No silent
fall-through:* `parse_finding`, `describe` and `size` end in an explicit branch for the last kind and fail loudly for a
kind nobody handled, so the next kind added cannot read as "missing from the page" (a unit test lists every kind).
*The real map.* Overview gains a region `usage_cards` ("Usage cards": the design's row `div` and the page's
`section[aria-label="Plan usage"]`, the same two selectors the quota screen already uses) that is a container with every
axis and the colours switched off, so only its count is compared: its first card is already compared by `meter_first`,
the wrapper's colour differs because the design paints the gaps between its cards (the table above, "Overview with quota
reached"), and widening this ticket to the wrapper's size would add findings nobody asked for. (The ticket's example label
was "Top row"; "Usage cards" matches the quota screen's region of the same row.) The side menu list `nav` becomes a
container (the design's entries against the page's links); on the first real run it matches (five and five), so it
guards against a menu entry being added or dropped on one side and proves nothing about the failing path today. The
quota screen's `usage_cards` is **not** marked: it is the same row and the same three-against-two, reported once, on
Overview, as the menu highlight is. Tables are not marked: a `table`'s direct children are its row groups, and the
repository rows are sample data, so a table count needs a region on the element that holds the rows, which is a map choice
with a `counts` decision of its own, made when someone wants it. *Expectation, stated so it is not read as a defect:*
Overview reports the usage cards in all three desktop browsers on the first run; the ticket's example numbers have the
sides reversed (the design has three, the page two, as KAN-281 recorded), and the sentence states what was measured.
Counts can differ for reasons that are not design faults (a loading placeholder, a hidden helper element): that is what
`counts: false` and the sized-and-visible rule are for, and the first real run should be read by a person before any
rule is loosened.

**Texts on one side only (KAN-284, A15h).** The comparison has never compared text — a deliberate KAN-227 choice
("It never compares text", A15 above), because wording legitimately differs between a design export and a live
product. But a missing box usually shows in its title or label: the design says "Repositories" and the page does
not, and nothing said so. This change adds a text check that **supersedes that sentence**: it collects each side's
headings, labels and button texts during measurement, and the judge lists the strings found on one side only.
Requirements: `.requirements/20261112T181139Z_design_text_compare/REQUIREMENTS.md`; steps
`steps/e2e_design_texts_*.md`. Advisory only, exactly like the blocks record (KAN-282): for well-formed data no
verdict, exit code or comment-creation rule changes — *stated assumption, for the owner to confirm in review:* a
text difference alone never flips its screen to `differs` (unlike a count, which is structural), because the
ticket calls the check "noisier than the other checks" and a flipped verdict would redden every report heading and
carry the comment on nearly every pull request.
*KAN-300 refinements.* A link drawn as a button (`a.o-btn`) and the sidebar's menu links are read as buttons, because the design draws them as buttons and the page draws them as links; on the sign-in screens the design side reads only inside the product area (`design.nav_scope`), so the prototype's own controls (Desktop, Phone, Success...) are never one-sided. *Why:* these were the same differences the clicks check had already been told to ignore, and they drowned the real ones. What remains one-sided is recorded, not hidden: "log out" (a working feature the design never shows) and the design's Reveal and Copy (Reveal is not built because a token is shown once and never stored; Copy exists only right after minting).
*Collection.* One in-page pass per side (`design_measure.collectTexts`, beside the block collection): the visible
text of every `h1`–`h6`, `button` and `label` element, normalised **in this order** — lower case, digits removed,
internal whitespace collapsed to single spaces, trimmed (the collapse runs after the digit removal, so "3
repositories" and "repositories" are the same string). A bare count or date normalises to nothing or to
punctuation, which the letters-only show rule hides; a date with month words ("12 Mar 2026") normalises to a word
fragment ("mar"), which the same rule hides. Strings over `MAX_TEXT_LEN` = 40 normalised characters are not
collected; at most `MAX_TEXTS` = 200 are kept per side and the entry names how many were dropped (`truncated`),
carried through to the report so under-collection is visible there, as the blocks line names its truncation. Each
string carries the **nearest listed region ancestor** it sits in (`region: string | null` outside every listed
region): one pass yields both the screen-level list and the per-region attribution the judge and the report need —
why attribution happens at collection time and not by re-reading region subtrees: a region that matched nothing on
a side (a real gap) must still let that side's texts be collected, and a second subtree pass per region would
triple the DOM walks for data one walk already holds.
*One record, not findings.* The judge writes a `texts` record on the screen result — `design` / `app`: the shown
entries, measurement order, deduplicated, each `{"text", "region"}` so the report can prefix the region's display
label (a normalised string alone carries no region; the label is looked up from the screen's validated regions at
read time, as a finding's label is); `design_hidden` / `app_hidden`: how many one-sided strings are not shown;
`design_truncated` / `app_truncated`: the measurement's dropped counts — and adds nothing to `findings`. Why not a
`text` finding kind: findings drive outlines, numbering, verdicts and the comment-creation rule, and a text has no
box to outline — a whole new presentation path inside the fold for a check the ticket wants listed, not ranked.
The record rides the blocks record's machinery instead: absent on an older producer (no fault; the key's absence
is "no data", while a present key must be well-formed even when its lists are empty — an empty list is legitimate
data, a side with no headings), texts data on one side only is that screen's error, hostile shape (not an object,
over the caps, a `region` that names no region of the screen, a text that is not a string or is over 40
characters, a `truncated` that is not a count) is that screen's error with the side named.
*Two gates, on purpose.* The judge decides what is worth **showing** (the product filter, per the ticket: short — the 40-character cap — and made of letters, `^[a-z]+( [a-z]+)*$`
after normalisation): amounts and dates normalise to punctuation or word fragments, so fixture data is counted as
hidden, never shown; and every string attributed
to a region whose map entry carries `texts: false` is dropped before any of it. The readers decide what is safe
to **print**: each shown string passes the same plain-text check as display titles (`design_plain.DISPLAY`:
letters, digits, spaces, hyphens, at most 40 characters) before it is rendered, and a string that fails is moved
into the hidden count — "and 4 more texts that are not shown" — never an error and never printed. Why twice: the
judge runs on the pull request's own code and its output reaches the comment job, which holds a write token, so
no producer output is trusted on content (KAN-278's rule); but a gate failure is exactly the case the gate exists
for, so it withholds rather than faults — hostile input degrades into a count, never into printed text and never
into a red job (the count is bounded like the blocks `truncated` count, so inflating it degrades into a number,
never into printed text). A record of the wrong *shape* stays a fault, as with blocks. Everything printed is also
escaped as every shown string already is; the comment copies no string at all, only counts.
*Map.* Regions gain `texts`, following the `counts` precedent exactly: it may only be `false` (spelling the
default `true` is noise; a contract rule refuses anything else), on any region whose texts legitimately differ
(sample data) — and it must be listed with its reason in the switch-off table like any other switch-off. The two
repositories tables (Overview and the quota screen) carry `texts: false` now: the design's sample repository
names sit against the seeded customer's real ones, most are one-sided by construction, and letters-only sample
names would pass the show rule (Overview's own switch-off is explained here rather than in the table, as
KAN-227's are). *Expectation, stated so it is not read as a defect:* the first real run will list menu entries,
headings and button words that genuinely exist on one side (the design's "Connect a repository" against the
console's "Connect"), and it will also carry hidden volume: hyphenated words ("sign-in"), apostrophes and any
label that keeps a digit ("2fa") fail the letters-only show rule and are counted, not shown — that volume is part
of what the owner reads when they confirm the show rules. The owner reads that run and confirms the show rules
before it is shared — the ticket's own note.
*In the report.* Per screen, after the difference list, before "Matches the design": "Texts on one side only" —
built from the **first compared browser's** record (the report already treats the first browser as
representative, KAN-281's three-screens rule; other browsers' texts are not rendered). The shown entries are
grouped under "Only in the design" / "Only on the page", each prefixed with its region's display label when it
has one, and the hidden phrase once ("and 2 more texts that are not shown"; with nothing shown the note stands
alone), truncation named once per side when there was any. No script text change, so the
Content-Security-Policy hash is untouched; `ul` and `li` are already allow-listed; no picture is embedded again
and no budget changes — the texts markup is part of the pictureless base render the size estimate already counts,
**which holds only while the list stays per-screen**: as a per-view element it would have to enter the per-view
cost estimate, as the dashed outlines had to in KAN-282. A screen with no texts record renders exactly as before.
*In the comment.* The heading sentence names the four checks (layout boxes, region colours, how many items a row
or list holds, and headings and labels that exist on only one side). Per screen, one sub-line in the blocks
line's style: "3 texts are on one side only (see the report)" — the shown counts folded across the compared
browsers **as per-side maxima, then added** (the blocks fold's exact shape: a browser that saw 5 design-only
texts and another that saw 5 page-only texts state 10 together), shown only when the total is above zero, and
only when the fidelity section exists (comment creation stays "differences create the comment", so a clean run
has no per-screen bullets at all — inherited from KAN-282, stated so its absence is not read as a bug). The
comment never prints the strings themselves; the report is where they are listed, and the line says so.
*The "other browsers" sentences (the owner's scope addition, comment 12457).* A15g recorded the known limit that
"Within the allowed difference in Firefox." / "Same number of items in Firefox." spoke for every compared browser
with no finding of its own for that region — including one where the region was missing on a side and nothing
was judged there. Fixed here, while the wording layer was open: a browser is named as within the allowed
difference (or as holding the same number of items) only when its own findings for the screen hold **no
`missing` finding for the difference's region** — and, when the difference is a position measured inside another
region, none for the anchor region either (a missing anchor silently skips the x/y axes; `compare_region`
continues with the size). Why the `missing` finding is the signal: the judge writes exactly one `missing` finding
for a region absent on a side and nothing else for that region, so "no findings for this region" cannot
distinguish "matched, within tolerance" from "never compared", but a `missing` finding can. The rule applies to
every kind, colour included: a region missing on a side means nothing about it was compared. To let the readers
see the anchor, `design_plain.Finding` and `Difference` carry the anchor's *region id* (`anchor`; the shown
`anchor_label` stays what it was — the parse-time local that holds the label keeps that role, and the new field
carries the id, never the label, or the `_others` check would compare labels against ids and silently never
match). Two stated limits: the readers do not re-enforce the judge's shape (exactly one `missing` finding for an
absent region, nothing else for it) — a malformed producer writing a `missing` finding beside real findings only
*under-names* browsers, the safe direction; and `load_map` now refuses a `relative_to` that is not another region
of the same screen (the committed map's contract rule, made a judge rule too), so the anchor assumption holds at
the judge and not only in the committed map.
*Tests.* Judge unit tests for the one-sided computation (both directions, dedup, order), the show rule, the
switch, the caps, one-side-only data, hostile measured input and older producers; plain-layer tests for the
record parsing, the display gate with hostile input (markup, mentions, links, very long strings, many strings)
and the wording; builder tests for the rendered list and the `_others` exclusion (layout, count and anchor
cases); poster tests for the line, the folding, the heading and the absent record; map-contract cases for the
key and the quota table row; and the constant pins — text length 40 across the helper, the judge and DISPLAY's
own cap; collected list 200 across the helper and the judge; shown list 40 across the judge and the plain layer —
in `test_e2e_design_compare_render_contract.py` beside the existing `MAX_CHILDREN`/`MAX_BLOCKS` pins; and hand
mutation checks recorded in the step notes. (DC-40: that suite and the design fixtures it reads are not
carried in this public repo — the pins live in the full uml_tool checkout.) The report browser test is untouched:
the list is static markup inside the existing section, guarded by the checks the page already has.

**Where clicks lead (KAN-279, A15i).** The comparison has so far asked whether the real page *looks* like the design.
It never asked where a click *goes*: a "Billing" link that opens the usage screen, or a design button that is no link
on the page, passes every other check. This change adds a third advisory record beside the blocks (KAN-282) and
texts (KAN-284) records: for each marked screen it lists the clickable items that go somewhere, with the destination
on each side, and reports the ones that differ. Requirements:
`.requirements/20261113T191942Z_design_navigation_compare/REQUIREMENTS.md`; steps `steps/e2e_design_navigation_*.md`.
Advisory only, exactly like texts and blocks: no verdict, exit code or comment-creation rule changes, because a
navigation finding has no box to outline and the ticket says "nothing blocks a pull request". A design review
(2026-11-13) found four faults in the first draft of this section; each is fixed below and named so it is not
reintroduced.
*Why destinations cannot be compared as addresses.* The design pages are prototypes: a click changes the page's own
state, there is no URL. The real page has addresses. So the two sides are measured differently and compared through the
screen map, which already pairs every marked design screen with a real route.
*Page side — read, never clicked.* One in-page pass lists each visible `a[href]` and each visible `button` /
`summary` (the toggle of a `<details>`, listed as a button; KAN-299) / `input[type=submit|button]` with a non-empty label of at most 40 normalised characters (the KAN-284 normalisation:
lower case, digits removed, whitespace collapsed). A link whose address differs from the page's own only by its
fragment (the skip link `#main`, `#connect`) is a jump inside the page: listed as a **button** (an action, with no route; KAN-299),
because it is something to press that goes nowhere else; `javascript:` and `mailto:` links are not listed. A link carries its **route** (path and query, when it is in the portal) or its **host** (another
site); a button carries neither — a button is an action, not a destination. Why never click: a click on the portal
could post a form or change fixture state, and every link already carries its own destination. A submit button's form
`action` is **not** read as its destination (stated limit): the Sign-in button and "Try again" are POST forms, so they
are actions here, and the check lists them as "unmapped" against the design's click, never as a difference. While the
check runs, any request other than a GET from the real page is recorded; if there is one the screen's navigation is
withheld (no data, never judged on a page that changed something) and the run says so as an annotation.
*Design side — clicked, offline.* The renderer already refuses every outside request, so a design click cannot reach the
portal; only `button` items and `a` items whose `href` is absent or a fragment are clicked (an external design link is
read-only: clicking it would open a tab the renderer does not route; since KAN-336 it is read with its host and path, see
"Design links are read" below). Each visible such item inside the screen's
product area (the map's optional `design.nav_scope`; the whole design by default) is clicked once, unique by label
(first occurrence; stated limit: per-row repeats such as a "Disconnect" per repository are represented by the first).
*Settling:* each click waits up to 5 s for the control (a disabled control cannot move the design, so it counts as
staying put), then the fingerprint is read until two reads 150 ms apart agree (at most 2 s), because a click's own
change can take a moment to draw. A change a timer makes later, inside a screen the click already reached (the plan
confirmation flips 2.6 s after the click, `console.dc.html:897`), is not waited for: the landing is the screen the click
reaches, which is what "where it leads" means. The fingerprint is a
short hash of the visible text of the product area. If it moved, the screen is **restored through the same
open-and-wait path used first**: the design's stored prototype state is cleared (the sign-in design keeps its state in
`localStorage` under `orrial-signin-proto` and a plain reload would reopen on the screen the click reached — design
review blocker), the page is reloaded, the screen's own steps are replayed and the ready selector, the chrome hiding and
the animation switch-off are applied exactly as for the measurement. After every restore the fingerprint must equal
`here`; if it does not, or a click fails for any reason other than a disabled control, clicking stops and the screen
carries **no navigation data** (an annotation names why), never a thrown error and never a judgement on a dirty state.
*Why text:* the design has no ids or addresses, and a screen is recognised by what it says; the screen's own
measurement and a click landing on it share exactly that. *Why `nav_scope`:* the sign-in design draws its prototype
controls (desktop/phone, state jumps, Restart) above the product; they change screens too and are not the product, so
they must not read as design-only navigation (KAN-284's first run listed fifteen of them as texts).
*Judge — a table, no new visits.* Each marked screen's own measurement already reaches its design state, so the judge
builds, per project, a table fingerprint → (route, title) from every measured screen's `here` (two screens with one
fingerprint but different routes are ambiguous and name nothing; a screen with no navigation data adds nothing, so a
click that lands on it reads as unmapped). A clicked item's landing resolves to: **stays** (same fingerprint as `here`:
the click goes nowhere, or to the screen itself); the screen whose text it matches (its route and title); or
**unmapped** (a screen the map does not list, or a state the design carries across clicks). Why the route and not a
screen id: the same route serves three overview screens (different customers); comparing routes keeps "Overview" from
reading as different between them.
*Classification, per label (normalised, exact).* Only items that go somewhere count: on the page a link, in the design
an item whose click moved the screen. Both go somewhere: the same route is **same**, another is **differs** — but only
when the design landed on a screen the map names; a design landing the map cannot name is **unmapped** against any page
destination, **never** a difference (design review blocker: the design carries its state across clicks — on "Quota
reached" every menu click lands on a state no screen owns — so calling that a difference would fabricate findings). A
design click that stays on a page link to the screen's **own** route is **same** (the current menu item: the page keeps
the link, the design does nothing visible — design review blocker; the other page links of a design that stays are
**differs**). A design click to a screen the map names against a page button, or against another site, is **differs**
("a button that exists in the design is not a link in the portal"); against a button with the design landing unlisted
it is **unmapped**. A label that goes somewhere on one side and has no clickable item at all on the other is **only in
the design** / **only on the page**. A label whose items on one side name different destinations is **unmapped**
(which one stands for the label cannot be told). Items that go nowhere on both sides (Disconnect, Re-sync) are actions,
not navigation, and are not listed. The record keeps at most 60 entries, differences first so the cap drops matches
before anything a person has to act on, and counts the rest; strings that fail the plain-text gate are counted as
hidden, never printed. A design item that changes a screen's text without leaving it (the token reveal toggle, the
disconnect confirmation) reads as a navigation to an unlisted screen: a stated limit, expected first-run noise, read by
the owner before the check is shared, as KAN-284's was.
*Stated limits.* A route is compared **exactly, query included** (the map's routes carry the query that picks the screen,
for example `?trip=login`): a page link to the same screen with another query or a trailing slash reads as "differs",
which is a finding about a real address difference, not noise to hide. The design side clicks only `button`s and `a`s
whose `href` is absent or a fragment, because an outside design link would open a tab the offline renderer does not
route (since KAN-336 such a link is read instead); the page side reads real `href`s. A page link to a host the judge's character rule refuses (IPv6 brackets, an
underscore) is not listed, so one odd link cannot turn a screen's verdict into an error.
*The map.* `design.nav_scope` (optional selector string) limits the design side to the product area; a scope that
matches other than one element fails the spec naming the screen (a stale map), never a finding. `navigation: false`
(screen level, only the literal false) switches a screen off: the two overview states that carry a customer state
(`overview_quota`, `overview_no_repositories`) are off, because the design carries its state across clicks there and
every landing would be unmapped — pure noise, and 5 clicks per screen saved. The screen-level switches are not rows of
the per-region switch-off table (they switch no region off); a contract test pins that this section names every screen
the map switches off, with its id in code font.
*Stated assumptions, for the owner to confirm (the ticket's two open questions).* (1) Labels are matched **exactly**
after normalising, so "Log in with GitHub" against "Continue with GitHub" is one item only in the design and one only
on the page, not a fuzzy match and not ignored — the ticket says a one-sided label is itself a finding, and a fuzzy rule
needs a threshold nobody has chosen. (2) Links to another site are compared **by host only**, never followed.
*In the report and the comment.* The report's per-screen list "Where clicks lead" follows the texts list and reads the
first compared browser's record (the texts rule): the matching labels on one line, then one plain sentence per
difference, naming screens by their titles; a route is printed only when the map does not name it, as a bare path
without its query (a query may carry an id). The comment gets one sub-line per screen — "3 clicks lead to a different
place or exist on one side only (see the report)" — the largest count among the compared browsers, and never prints a
label or a route; the heading sentence names the new check.
*Expected clicks (KAN-299).* The first report listed 20 lines; most are not faults (the design is a prototype and leaves out working
features). Left unrecorded they would repeat in every report and hide a new problem, so a marked screen may carry
`expected_clicks`: a list of `{label, side, reason}`, one entry per line, read by the judge. Requirements:
`.requirements/20261116T165338Z_expected_clicks_and_see_plans/REQUIREMENTS.md`; steps `steps/e2e_clicks_expected_*.md`.
*What an entry matches.* A line of the same screen with the same label (normalised, exact; no wildcards) whose kind agrees with `side`:
`design` is "only in the design", `page` is "only on the page", `both` is a line present on both sides whose destinations differ or
whose design landing the map does not list (`differs`, `unmapped`). A matched line is left out of the record, so the report and the
comment show only what is new; a line that was `design` and becomes `both` (or any other change of side) is **not** matched and shows,
because the owner approved one situation, not the label. *Why the side is part of the key and not the label alone:* a label that
later turns up on the other side is exactly the change this check exists to show. *Two limits, stated:* `both` is deliberately
coarse (it hides the line whatever the two destinations are, so the "manage in stripe" and (since KAN-337) "open billing portal" page links could change their route unseen);
and a label whose items on one side name different destinations is judged `unmapped` even when it was one-sided (the ambiguity rule
above), so an entry of side `both` can match a line that was `design` or `page` before. The entry never changes a verdict (the check is
advisory) and is never a switch: `navigation: false` stays the only way to switch a screen off, and an entry on such a screen is a
map error (nothing could match it). *Why a list in the map and not a list in the judge:* the reason sits next to the screen it
belongs to, and the contract test can hold it to the sources. The map loader (`load_map`) and the contract test refuse a list that is
not a non-empty list of objects with exactly `label`, `side` and `reason`, an empty or over-long label or reason, an unknown side, a
repeated label on a screen, a label that is not in the readers' normalised form (a hand-typed "Delete Account" would match nothing),
and any entry on a screen that is not marked, has no real page or has `navigation: false`. The contract test goes further: a label
must be an *element text* that still exists (text between two tags or a button macro's first argument in the portal sources; in the
design file also its quoted script strings, because the design sets labels such as "Reveal" by script), so an entry cannot outlive
the control it recorded and a word that only occurs inside a sentence does not count (a stated limit: the text may be a heading
rather than the control, and the portal's texts are pooled over all pages, so it is a guard against a deleted label, not a proof of
the control); the entry's screen, label, side and reason must be in the table
below word for word (the check is shown to fail on a changed reason, side or label and on a missing row); and the committed list is pinned to the owner-approved set so an entry cannot be added without a decision (as
the KAN-298 tolerance is). *An entry that matches no line at run time is harmless:* it hides nothing. The prompt to delete one is the
line itself: when a difference is fixed (as KAN-300 did for the sign-in button's wording, whose entry went with it) the old line disappears and a new,
different one (here `unmapped`) shows, and the entry for it goes in the same change. The judge does not print the entries or a
count of hidden lines (the reasons live here and in the map), so a report reader cannot tell a hidden line from one that never
existed; the PR that records entries names them.
*Owner marks of 2026-11-16 (ticket KAN-299, 20 lines).* Items 1-12 and 14 are recorded below; **item 13** (`signin_cancelled`,
"back to orrial.dev": the design opens Sign-in, the page goes to `/`, the public site) is **Fix design**: the design is edited elsewhere,
the line stays in the report until it is, and it is expected to be the only line left (confirmed by the CI report of the PR).
*KAN-336 (2026-11-18):* the design now makes "Back to orrial.dev" a link to `https://orrial.dev/`. The design side used to skip such
a link, so the line would only have turned from "different" into "only on the page"; see "Design links are read" below. Item 6 (Delete account) is seven
entries, one per screen, with one reason (the ticket asks for one entry per item and no wildcards).

| Screen | Label | Side | Reason | Item |
|---|---|---|---|---|
| `overview` | "disconnect" | both | The design's Disconnect opens a confirmation screen the map does not list; the page's is a disclosure that opens the same confirmation inline. | 1 |
| `overview` | "connect a repository" | both | The design's button opens its Connect screen, which the map does not list; the page's is a jump to the connect list on the same page. | 2 |
| `tokens` | "reveal" | design | A token is shown once at creation and never stored, so there is nothing to reveal later. | 4 |
| `overview`, `tokens`, `usage`, `mcp`, `billing`, `plan`, `cancel` | "delete account" | page | A working feature (the account deletion flow) that the prototype never shows; it stays on the page. | 6 |
| `mcp` | "mint a token" | page | A shortcut to the Tokens page that the prototype does not have. | 7 |
| `plan` | "cancel your plan" | page | A link to the Cancel plan page; the prototype has none. | 9 |
| `plan` | "back to your billing page" | page | A link back to Billing; the prototype has none. | 10 |
| `billing` | "manage in stripe" | both | The design does nothing on click (a prototype has no Stripe); the page hands off to Stripe's portal. | 11 |
| `billing` | "open billing portal" | both | The design does nothing on click (a prototype has no Stripe); the page hands off to Stripe's portal. | KAN-337 |
| `cancel` | "continue to stripe to cancel" | both | The design does nothing on click (a prototype has no Stripe); the page hands off to Stripe's portal. | 12 |
| `signin_cancelled` | "try again" | both | On the page a form button restarts sign-in; the design opens a screen the map does not list. | 14 |
| `usage` | "downgrade" | both | The design's Plans button does nothing on click (a prototype has no checkout); the page opens the Change plan screen. | KAN-331 |
| `usage` | "talk to us" | both | The design's Plans button does nothing on click (a prototype has no checkout); the page opens the Change plan screen. | KAN-331 |

*Added by KAN-337 (2026-11-18; not one of the 20 lines).* The design's Billing screen has two Stripe buttons that do nothing
and the page two links to the portal, so the screen has two "both" lines; the second ("open billing portal", the Stripe card's
button) had no entry. The first stays: its label is still on both sides (see the KAN-337 bullet in section 4.7.1).

*Items 1 and 2: the check was fixed, then the residue recorded.* The page's Disconnect is a `<summary>` (the toggle of a native
`<details>`) and its "Connect a repository" is a fragment link (`#connect`, a jump to the connect list on the same page); the reader
looked at neither (it did not list `summary`, and it dropped fragment links), so both read "only in the design". It now lists a visible
`summary` and a same-page jump as **buttons** (actions, never destinations). The design's two clicks move to screens the map does not
list, so each line is now `unmapped`, recorded as `both`; if the page ever loses either control the line becomes "only in the design",
which no entry matches, so it shows. *Why this is safe for the other pages:* a button the design has no twin of goes nowhere on both
sides and is never listed (the skip link, the Usage page's "Daily figures" and the menu toggle of the phone layout are listed as page
buttons and nothing more); the reader reads only `href`, the label and visibility, and a closed `<details>`' content is not visible.
The same hole exists for the three `design` entries (items 3, 4, 5): the page's control has another label, so a page that loses it is
not noticed by this check; the wording tickets own that.
*The quota banner's button (asked with the 20; not one of them).* The design's "See plans" opens the plan screen. The owner answered
"follow the design" on 2026-11-16, so the banner's link reads "See plans" and goes to `/console/billing/plans` (the Change plan page).
*Where it shows:* on the pages it showed on before (every banner page but Usage) and **only when billing is configured**, because that
page answers 503 ("billing is not set up") without it and the old link, to Usage, always worked; with billing off the banner has no
link, as the Usage page's banner never had. *Decisions left as they were, to be revisited by the wording ticket:* the Usage page still
has no link (its reason, a link to itself, is gone with the old target, but adding one is a behaviour nobody asked for), and on the
Change plan page the link points at the page itself (harmless; a page-specific switch is also unasked). The ticket's guess, a Plans
section on Usage, is not built: the design's button does not point at one. The banner's wording (title and body) stays KAN-300's; the
overview state screens switch this check off, so the report never listed the banner's button.
*Cost.* Each design click that moves the screen is followed by a restore (measured 2026-11-13 on Chromium: reload to
ready about 1.6 s, the click about 1 s). The check is its own test per screen with its own timeout, so it cannot eat the
90-second margin of the measuring test. *Measured on the owner's slow laptop, one worker, 2026-11-13:* the click-through
takes 12-17 s per console screen on Chromium (2.2 min for all eleven) and 30-55 s on Firefox (5.8 min); WebKit was not
timed and is expected to be near Firefox. The `e2e-playwright` job already runs about 18 of its 30 minutes in CI, so
three engines could cost it its margin. **Decision: the click-through runs on Chromium only** (`NAV_PROJECT`; the other
engines write no navigation part, so the judge reads "no data" for them, which the report and the comment already treat
as nothing to say). *Why this is safe and not a shortcut:* where a click leads is decided by the design's own script and
the page's own links, not by the engine, so a second engine would repeat the same answer for minutes of the job's
time; the rendering checks, which do differ per engine, still run on all three. A contract test pins the choice, so
widening it is a deliberate edit that must re-read this budget.
*Design links are read (KAN-336).* Until KAN-336 the design side skipped every `a` whose `href` was not a fragment, so a design
that links out had no item at all: when the owner's "Fix design" for item 13 made the sign-in prototype's "Back to orrial.dev" a
link to `https://orrial.dev/`, the line would only have changed from "different" to "only on the page". Now such a link is
**read, never clicked**, like a page link: the reader (`readDesignAddress` in `e2e/helpers/design_measure.ts`) keeps an absolute
`http(s)` address on another origin as its lower-case **host** and its **path** with the query (a relative link resolves to the
offline renderer's own origin, means nothing in an exported prototype and is still skipped; so are `mailto:` and
`javascript:`; a host or path the judge's rules refuse is dropped, as on the page side), and the item carries `host` and `path`
instead of `landing`. The judge turns it into a destination: a host in `DESIGN_SITE_HOSTS` (`orrial.dev`, `www.orrial.dev`)
names the **portal route of the same path**, because the prototype's addresses are illustrative and the site and the console
share the portal's one origin (D15; the portal's `GET /` is the public holding page); any other host is **another site**. The
two are then compared exactly as two page links are: the same route (query included) or the same host is **same**, anything
else is **differs**, a page button included; with no item of that label on the page it is **only in the design**. A label that
is read once and clicked once on the design side names two destinations and is **unmapped** (the ambiguity rule). The
expected-clicks key (label and side) is unchanged, so an entry still matches whatever kind of design item made its line.
*Why a constant in the judge and not a map key:* the site's host is a fact about the design export, not about one screen, and
no screen of the map can name it; a second site host would be one edit, with a unit test. *Why the path is not dropped for a
site link:* "Back to orrial.dev" to `/pricing` is a real difference from a page link to `/`. Tests: the reader (Playwright,
`design_measure.spec.ts`: host and path read, the link never clicked, the address rules), the judge (`TestDesignLinks` in
`tests/unit/test_e2e_design_compare.py`: every pairing, malformed items are that screen's error) and the plain layer (a design
link is worded like a page link).

**Saying how much of the page was measured (KAN-332, A15j).** On 2026-11-17 the owner saw that the Usage and quota page
differs a lot from the design while the comparison said "11 screens compared, 0 findings". The headline was true for what is
measured and misleading for what is not: a screen's verdict comes only from its listed regions, and the listed regions cover
between 3 and 100 percent of a page (3.4 percent at the lowest; Chromium, 2026-11-17, design / page: Overview 62.4 / 59.7,
Sign-in 71.2 / 100, Tokens 32.8 / 19.8, Usage 28.1 / 23.7 (before KAN-332 added the Plans region), MCP 62.4 / 57.3, Billing 5.6 / 3.4, Change plan 38.7 / 41.4, Cancel 25.3 / 15.6, Overview
with quota reached 56.2 / 47.7, Overview with no repositories 50.7 / 27.8, Sign-in cancelled 71.2 / 100). Requirements:
`.requirements/20261117T154346Z_design_compare_whole_page/REQUIREMENTS.md`; steps `steps/e2e_design_whole_page_*.md`.
*Four decisions, all the owner's (2026-11-17, asked before any work).* (1) **Print the numbers, make none of them a finding
yet.** The share of the page measured, the blocks and texts not compared and the page-height difference are printed on
every screen; the verdict, the exit code and the rule that differences create the comment do not change. *Why not findings
now:* nine of the eleven screens measure under 60 percent of the page on the page side (Billing 3.4), so any threshold
would turn nearly every screen red on day one, for a reason nobody has looked at yet; the owner reads the first report and a
later ticket decides which numbers become findings. (2) **Checks come back on for the Usage screen only.** (3) **No
accepted-differences list.** Only Usage changes verdict (the screen the owner named); the other screens keep their switches
and are fixed screen by screen under KAN-292. *Why not the expected-clicks style list (KAN-299) for findings:* it would be
a second place that says "this is fine", with no screen yet re-enabled that needs it. (4) **The footer plan line and the top
bar subtitle are listed as deliberately not compared** (below), not compared by shape. *Why not shape (present, one line):*
it needs a new in-browser measuring pass for two items whose content is real by design (the account's plan name, the MCP
address) and whose presence the portal's route tests already pin; the list keeps the omission visible and a contract test
keeps the list honest, at the cost of one table.
*The four facts and where each comes from.* Coverage, the unlisted blocks and the one-sided texts already exist in the
fidelity files (KAN-282, KAN-284). The one new fact is the **page height** of each side: the judge writes `page_height`
(from the measured page box) into each side's blocks record, and the readers accept a record without it (an older producer
is no fault) but refuse a present one (a `null` included) that is not a positive finite number within the box bound of
100,000 px, as for every other record. The page-height difference is the page's height minus the design's. *Not comparable
where the windows differ:* the height is the document's scroll height, never below the window, and the two Sign-in screens
draw the design in a 1360 by 1000 window (`design.viewport`) while the page uses the project's own, so for a screen whose map
sets `design.viewport` the judge writes no `page_height` and the sentence has no height clause: a "280 px shorter" there
would describe the window setting and not the page.
*One fold, one sentence.* `design_plain.py` is the only place that puts the facts together, so the report and the comment
cannot word them differently (the KAN-278 rule). Across the compared browsers it takes the **lowest** coverage per side, the
largest unlisted-block count per side, the per-side maxima of the shown one-sided texts (as KAN-284 does) and the page-height
difference of the largest size. *Why the lowest coverage and not the first browser's:* the number says how much is *not*
looked at, so the cautious figure is the one that cannot flatter a screen; the other facts keep the "largest" rule the blocks
and texts folds already use. The sentence reads, for example, "Measured: the listed regions cover 24% of the page and 28%
of the design; 5 blocks on the page and 3 in the design are not compared; 3 texts on the page only; the page is 213 px
taller than the design." A side with a zero count is left out of the blocks and texts clauses, the coverage clause is always
there, and the height clause is left out when either side has no `page_height` (an older producer, or a screen that sets
`design.viewport`); "the same height" within half a pixel. It starts with "Measured:" so it is never mistaken for the
per-picture line that begins "The listed regions cover" (KAN-282). *The one coverage figure for a screen* (the clean-run line
and the summary below use it) is the **lower of the page's and the design's** coverage, lowest over the compared browsers:
Sign-in covers all of its page and 71.2 percent of its design, and a figure that read 100 would flatter it.
*Where it shows, and what it replaces.* (a) The HTML report: the sentence under each screen's heading, and a match is worded
"No differences in the measured part in Chromium" instead of "Matches the design in Chromium", which said more than was
measured (**supersedes** the KAN-278 heading); the per-region list headed "Matches the design" stays, because it is region
by region and says what was checked. The report's lead adds that a screen with no differences is only as good as the part
that is measured. The report's one-sided texts list keeps coming from the first compared browser (KAN-284) while the
sentence's text count is the largest of the compared browsers, so the two can differ by a browser's width. (b) The PR
comment: **one new short sub-line** per screen, "Measured: the listed regions cover 24% of the page and 28% of the design;
the page is 213 px taller than the design (see the report)" (the same sentence without its blocks and texts clauses, which
the existing KAN-282 and KAN-284 sub-lines already carry, so nothing is said twice and nothing existing is removed); a screen
with no differences reads "no differences in the measured regions in Chromium"; and the clean-run sentence says "no
differences in the measured regions of N compared screen checks; the regions cover X% to Y% of each screen" (no "see
the report": a clean comment carries no link to it). It **supersedes** the KAN-227 words "matches the design" and "no differences from the design"; the KAN-282 and
KAN-284 sub-lines stay as they were. (c) The judge's own summary line and `summary.json` state the same range (`coverage`:
`{"lowest": X, "highest": Y}`, per screen the lowest over the browsers of the lower side, then the lowest and highest over
the compared screens; `null` when no compared screen has a record; the schema stays 1, a key is added), so the line the owner
reads after the recipe ("11 screens compared, 0 findings") also says how much that covered. The comment reads X and Y from
`summary.json` (validated like its other counts) and not from its own fold, so the two cannot disagree; the per-screen line
uses the fold. With the figure absent the clean-run sentence simply has no coverage clause. Each sentence speaks for the
compared browsers only: a browser that errored or was not compared adds nothing to it.
*What does not change, stated so it is not read as a gap.* No verdict, finding, exit code, picture budget or comment-creation
rule depends on these numbers (a unit test fixes a screen with 3 percent coverage and a 500 px height difference as
`match`); the report's script, and so its Content-Security-Policy hash, is untouched; no new picture.
*The Usage screen.* Three things come back or are added (owner decision 2, 2026-11-17): the **Usage card height**
(342.1 px in the design, 442.9 px on the page, Chromium: not sample data, the page's card holds more rows than the design's),
the **Repository sizes top edge** (175.8 against 188.4, 12.54 px lower, over the 8 px tolerance; the earlier "stays off until
the three engines are measured" is now a decision to show it on the three engines as they run), and a new **Plans block**
region (`plans`: the design's heading "Plans" and the grid after it, the page's `.o-plans` after its "Plans" heading, built
by KAN-300 (*KAN-331: now the joined `.o-plantable` panel; the selector, the heading plus the block after it, is unchanged*); at the 2026-11-17 measurement the design's grid sat at y 498 and was 254 px high, the page's three cards at y 605
and 307 px high, and neither was listed). Every axis and the colours are on for the Plans block. Its selectors are the design's
`#dc-root .sc-host h2:text-is("Plans") + div` and the page's `main >> h2:text-is("Plans") + div` (the heading's next sibling on
each side); the measuring spec ran green on Chromium with them, which it does only when each selector finds its element. The
Repository sizes height stays off (the row count is sample data: three rows in the design and on the page, but the page's closing note also holds the agent-query count). *What the first
real run said (Chromium, 2026-11-17):* Usage `differs` with six findings, and the other ten screens still `match`. The six:
Usage card height +100.8 px, Repository sizes top edge +12.5 px, Plans block top edge +107.2 px and height +53.4 px, its
background colour (ΔE 6.8 against 3.0) and its border colour, which only the design has (the design draws the three plans in
one bordered panel; the page draws three separate cards). The regions on Usage now cover 52.6 percent of the design and 47.1
percent of the page (28.1 and 23.7 before the Plans block was listed). The lowest coverage of any compared screen is 3.4
percent (Billing's page), the highest 71.2 percent (Sign-in's design). *Why Usage now says `differs`:* that is
the point, the page does differ; the findings come from real measurements, not from a rule about unmeasured area. The
companion ticket KAN-331 fixes the page; as it does, the findings go away on their own (*KAN-331, 2026-11-19: done on Chromium, all six findings gone; section 4.7.1*). *A consequence, stated so it is not
a surprise:* until KAN-331 lands, every pull request's run has a difference on Usage, so the PR comment is created on every
run (`FIDELITY_CREATES_COMMENT` has been True since KAN-227: differences create the comment; today every screen matches, so
none is created). That is the owner's 2026-11-07 decision working as designed, not a new rule, and the constant stays True; it
is the one switch if the noise proves too much. It also means the clean-run sentence is reached only in unit tests until the
Usage findings are gone. Owner decision 2 is a named exception to the earlier "switch a check on only where the three
engines show no finding" habit (KAN-293 to KAN-297): the point here is that Usage shows what it was hiding.
*The switched-off reasons, re-examined (decision 2).* Every row of the table below was checked against the 2026-11-17
Chromium measurement (design value, page value of each switched-off axis) and each reason now cites it. Three reasons were
stale and are corrected, none is switched on (only Usage is): the quota banner's height is equal in Chromium (84 px both,
the copy is the design's since KAN-300) although its reason said the copy is longer; the quota usage strip's top edge is
equal in Chromium (176 px both) although its reason said it starts 31 to 41 px lower; the quota repositories table starts
48.5 px lower, not 79.5 to 89.5. The Usage card's reason ("follows the sample content") was wrong and is gone with its row.
Another reason is bigger than it sounded: the MCP tools list is 585.8 px taller on the page (1191 against 605), a list that
long is a page difference and not sample length. These corrected rows are the owner's to switch on, screen by screen.
*Deliberately not compared.* The footer plan line (KAN-301: the account's plan name, for example INDIVIDUAL PLAN) and the top
bar subtitle (KAN-301) are never compared: the one-sided text check reads only headings, buttons, labels and sidebar links
(KAN-284), so neither is read, and a plain text comparison would report both for ever because they hold real values where the
design prints sample data. The map's top-level list `never_compared` names them (name, display label, reason; not `not_compared`, which already
means a verdict, a total in `summary.json` and `Fidelity.not_compared`, all about screen checks that were skipped), the
map's `_comment` names the key like the other optional keys, `load_map`
refuses a malformed list, and a contract test keeps the table below equal to the map word for word, as the expected-clicks
table is kept (KAN-299): an item added to or dropped from one side and not the other fails the test. The list says what is
*not* checked; it is not a waiver of anything that is.

| Item | Label | Why it is not compared |
|---|---|---|
| `footer_plan_line` | Footer plan line | It shows the account's real plan name where the design prints sample data, and the text check never reads it; the portal's route tests pin it. |
| `top_bar_subtitle` | Top bar subtitle | It shows the account's real values (for example the MCP address) where the design prints sample data, and the text check never reads it; the portal's route tests pin it. |

*Rejected or deferred, so it is not mistaken for an oversight.* Coverage or the height difference as a finding with a
threshold (decision 1; revisited after the owner reads the first report). A per-engine measured line (three near-equal
lines per screen would bury the one number that matters; the report still lists each browser's own coverage in its views).
Counting uncovered area as "blocks" of its own (the unlisted blocks already say which blocks are left out). *Known limits:*
coverage is area, not importance (a large uncovered footer and a small uncovered button read alike); the lowest-coverage fold
can name a browser's number that another browser's page does not share; the page height of a page that scrolls inside a
container is the document's, not the container's, and never below the window (hence the `design.viewport` rule above); a
listed region that encloses others counts its whole area towards the coverage (Sign-in's `page` region); the sentence counts
the shown items only, so the blocks the cap dropped and the texts the show rule hid stay in the per-picture line and the
texts list, where they are named; the footer plan line and the top bar subtitle are said to be not compared in this document
and not in the report, which does not read the map (a sentence there would be a second copy that can drift). *Where the
reader shapes change:* `FidelityScreen` in `pr_feedback.py` gains one field, `measured`, beside its `blocks` and `texts`
(which keep their meaning for the existing sub-lines); the report's `Screen` gains `measured` the same way. *Tests:* the judge
and the plain layer's unit tests (page height recorded and validated, left out under `design.viewport`, fold, sentence, numbers
never change a verdict, summary roll-up), the report and comment builders' tests (wording, the new sub-line, clean sentence),
the map contract (Usage rows, Plans block, `never_compared` equal to the table, broken copies) and hand mutation checks recorded
in the step notes.


## DC-49 — the welcome pre-fill reads what design-compare reads

**Product view.** A customer who installs the app gets a welcome pull request that already lists the screens of
their design. If that list differs from what design-compare itself reads, their first comparison is refused, so the
pre-fill must use the same screen names the engine uses.

**The one rule for a screen name.** It is the text of each page's `<title>`, HTML entities decoded once, in the
export's page order. It is never a gallery label (the `<iframe title>` of the outer template) and never a key of a
`const STATES` block: Claude Design writes no such block, the one we had seen was added by hand.

**Two copies of one small reader.**

| Place | Runs where |
|---|---|
| `page_titles` in `app/scripts/map_updater.py` (used by the receiver) | our Cloud Run service |
| the same function inline in `app/templates/design-compare.setup.yml` | the customer's GitHub Actions |

*Why not call `engine/ingest.py`* in the receiver: the app is public, so the export is untrusted input in a service
all customers share. Ingest unpacks every embedded resource without a size limit and has checks whose cost grows
with the square of the input; a small hostile file could exhaust the instance. The reader unpacks only the first
64 KiB of each page (on the real export every `</title>` sits within 124 bytes), reads at most 1,000 pages and
never touches the resources. It refuses a page list that does not name each page once (ingest's own rule, so a
repeated entry cannot multiply the work) and a title over 200 characters (the engine's map limit). *Why a copy in the workflow:* it runs in the customer's repository, and fetching the
engine would tie the map update to an engine pin that can be older than the template.

*What keeps the copies honest:* tests hold both to `engine/ingest.py` on generated exports, including random
titles. The reader is not strict: it may read names from an export the engine rejects for another reason. The
comparison run then reports that reason.

**Which files are read.** `design-export/<canvas>/<name>.html`, exactly one per canvas folder, as
`engine/config.py` enumerates canvases. A file directly in `design-export/`, or deeper, is not part of the design.
Folder and file names may hold spaces or non-ASCII letters, so the GitHub session percent-encodes paths.

**Personas and routes without a `STATES` block** (owner, 2026-12-27): the starter values. `personas.json` is
`["active"]`, `routes.json` is `[]`, every map entry has `marked: false` and `route: "REPLACE-ME"`. The export
holds no routes, and a guessed route would have to be found and corrected. A hand-added `STATES` block still feeds
these two files with its text values; a block that is not valid JSON counts as absent.

**Failure behaviour.** If any canvas cannot be read, the receiver logs the cause and opens the welcome pull
request with the empty starter files. The workflow fails its job, names the file and leaves the map unchanged; a
silently shorter list would hide the problem.

**Config paths are repository-relative.** The engine resolves `map_path`, `route_manifest_path` and
`persona_list_path` against the project root, not against `design_export_path`. The starter
`design-compare.json` therefore says `design-export/map.json` and so on, and the workflow uses `map_path` as it
stands. The bare file names shipped before made every new install's first run fail.

**Tests use exports built in this repository** (`tests/bundle_generator.py`). The live test against
`orrial/uml_tool` and its CI job are removed: a change in another repository must not break this build.

**What a new install still has to do before its first run passes** (not closed here):

- give every map entry a `route` listed in `routes.json` and an `origin` (and a `persona` when seeded) — the
  engine refuses the map until then (DC-48);
- add a `fonts/` folder and `login-states/active.json`, which the welcome pull request neither writes nor mentions.

**Not repaired:** repositories that already merged the welcome pull request keep their config and their copy of
the workflow.

Requirements: `.requirements/20261227T150056Z_prefill_real_export/REQUIREMENTS.md` · Steps:
`.system_design/steps/dc49_*.md`


## DC-50 — the receiver is deployed with one button

**Product view.** A merged receiver change reaches customers only once it is deployed. The deploy was a hand-typed
sequence, and DC-49 sat merged but not live. An operator now presses **Run workflow** on `deploy-receiver`
(`.github/workflows/deploy-receiver.yml`); the run is green only when the new version is really serving.

**Flow.** One job: check out → may this commit be deployed? → build the image → sign in to Google Cloud → push →
deploy and move the traffic → is the new revision serving? → does the live webhook reject an unsigned request?

**Decisions, and why:**

- **The engine version moves with every deploy** (owner, 2026-12-31). The receiver writes a new customer's setup files,
  and `DC_ENGINE_SHA` picks the engine that reads them; if the two drift, the customer's first run breaks. That
  happened: the 2026-12-09 pin cannot run the file layout DC-49's welcome pull request writes. Both now come from one
  commit. This replaces M7c's "bumped per engine release", a step that never fired because `ENGINE_VERSION` never
  changed. Existing installations keep the version pinned in their own repository.
- **Only the tested tip of `main`** (owner for "tested"). `main` is not branch-protected, so the button checks the `ci`
  run of the commit itself. The tip rule stops a "Re-run" of an old run from quietly putting old code, and an old
  engine version, back into service. Going back is a deliberate `update-traffic` command in the runbook.
- **No key in GitHub.** The repository is public, so sign-in is Workload Identity Federation. The real lock is on
  Google's side (repository id, owner id, `refs/heads/main`, this workflow file): a branch can edit the workflow's own
  checks, but cannot change what Google accepts.
- **Built on the GitHub runner, not Cloud Build** (owner). The deploy account then needs write access to one image
  repository, not Cloud Build and its storage bucket. The build runs before the sign-in step, so no credential file is
  in the build folder. `app/cloudbuild.yaml` stays for the manual path.
- **The deploy account gets the least that works** (setup commands in `app/DEPLOY.md`): developer on the one service,
  read-only Cloud Run on the project (the deploy command follows an operation that lives outside the service), "act as"
  on the runtime account only, and write access to the one image repository. The sign-in conditions use GitHub's id
  claims and workflow path, never `sub`: this repository issues the newer id-carrying `sub` format.
- **Nothing about the service's settings is printed.** Run logs of a public repository are public and cannot be taken
  back.
- **`--update-env-vars`, never `--set-env-vars`.** The set form deletes every variable it does not name.
- **Traffic is moved and then measured.** A deploy can succeed while traffic stays on the old revision.
- **The checks are a small script** (`scripts/deploy_checks.py`), not shell in the workflow, so they can be tested;
  the workflow keeps only the commands an operator recognises from the runbook.
- **No automatic rollback.** A red run after the traffic moved leaves the new version live, and the operator decides.
  A rollback script would be a second deploy path that is exercised only on a bad day.

**Trust, stated plainly.** Anyone with write access to the repository can press the button; they need no Google
rights. What goes live is the tip of `main`, so whoever can push to `main` decides what runs, and the deploy account
may act as the service's runtime account, so control of `main` is control of whatever that account may do. DC-51 narrows
that account to the service's three secrets; branch protection on `main` (DC-7) is still open and limits what reaches
`main`, not who may press.

**What "tested" does not cover.** On `main`, `ci` skips the two jobs that call the reusable engine workflow for real;
they run on the pull request before the merge. The image is built fresh at deploy time (moving base image, unpinned
`cryptography`) and `ci` does not build it. The live checks catch an image that does not start or does not answer.

**Not provable before merge:** GitHub offers the button only for a workflow on the default branch, and the one-time
Google Cloud setup is the operator's. Tests cover the checks, the workflow's wiring and a rehearsal with stand-ins.

Requirements: `.requirements/20261231T124306Z_one_button_deploy/REQUIREMENTS.md` · Steps:
`.system_design/steps/dc50_*.md`


## DC-51 — the receiver runs as its own account

**Product view.** The receiver faces the open internet. It ran as Google's default account, with Editor rights on the
whole project, so one flaw in it would have exposed everything. It now runs as an account that can read the service's
three secrets and nothing else.

**Who can do what:**

| Account | Rights | Used by |
|---|---|---|
| `receiver-runtime` | Read `dc-app-id`, `dc-webhook-secret`, `dc-private-key`, granted on each secret | The running service |
| `github-deployer` | As in DC-50; "act as" `receiver-runtime` only | The deploy button |
| Default compute account | `roles/cloudbuild.builds.builder` on the project | The manual build only |

**Decisions, and why:**

- **A grant on each secret**, not on the project: a secret added later is not readable by default.
- **The deploy command names the account** (`--service-account`). `gcloud` would keep it anyway; naming it puts a
  hand-changed account back at the next press.
- **The default account keeps a build role** (owner, 2026-12-31). The manual build runs as it, and it is the backup way
  to ship. Nothing else found uses the account. It can still write images and storage; only a project owner can now act
  as it.
- **Move first, remove second.** The service reads its secrets each time an instance starts, so the old account keeps
  its access until the service no longer runs as it.

**Consequence: rollback has a floor.** A revision made before the move runs as the default account, which can no longer
read the secrets, so it cannot start. Roll back only to later revisions. For older code, deploy the old image again with
its `DC_ENGINE_SHA` and move the traffic to it; a new revision takes the current account.

**What is still exposed.** A change on `main` can deploy any code as `receiver-runtime`, which can read the GitHub App's
private key. That is inherent in deploying the service; DC-7 (protect `main`) is the remaining guard.

Requirements: `.requirements/20261231T220550Z_receiver_service_account/REQUIREMENTS.md` · Steps:
`.system_design/steps/dc51_*.md`
