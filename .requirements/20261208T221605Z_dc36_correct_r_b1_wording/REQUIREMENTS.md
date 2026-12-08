# REQUIREMENTS — DC-36: correct R-B1 wording about embedded-file serving

Ticket: https://olyaromanyuk.atlassian.net/browse/DC-36
Found by: DC-10 (renderer smoke on the real export, 2026-12-04)

## 1. As Is

R-B1 in the master requirements
(`.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`) reads:

> The renderer serves, from the unpack, exactly the requests the unpacked pages
> make: **the embedded nested resources by their normalized ids** (the DC
> runtime, react@18.3.1, react-dom@18.3.1, the Schibsted woff2 — R-A1's
> blobs), and every Google-Fonts URL the pages reference answered from the
> project's font source per R-B3.

Two factual errors:

1. **Wrong path described.** In a healthy render the page never asks for
   embedded resources over the network. The page unpacks its own `__bundler`
   sections into `blob:` URLs entirely in-browser. The renderer's `/<uuid>`
   route is a fallback, triggered only when the page's own runtime script is
   missing.

2. **Wrong ID type.** When the fallback is triggered, the page asks by the
   raw nested-manifest UUIDs from its markup — not "normalized ids"
   (the `dc-res-N-K` placeholders are digest-side only and never reach the
   wire).

The design doc (`docs/SYSTEM_DESIGN-design-compare.md`) notes this discrepancy
in its "still falls short" shortfall section and at the renderer smoke notes,
both pending the owner's wording decision.

Evidence: step notes `.system_design/steps/m1b_first_project.md` (lines 25-29);
design doc lines 253-270 and 1769-1774.

## 2. To Be

R-B1 accurately describes:

- The renderer loads the page from `https://design.test` and answers the shell
  at the root, `/<uuid>` requests (raw nested-manifest UUIDs), and Google-Fonts
  URLs.
- In a healthy render the page makes no network requests for embedded resources
  (they are served as `blob:` URLs).
- The `/<uuid>` path is a fallback for a missing runtime script.
- The existing refusal rules (jsdelivr, outside origins) are unchanged.

The two design-doc passages that track the discrepancy as open are updated to
reflect that the master wording has been corrected.

## 3. Requirements

1. **R1 — Correct R-B1 wording.** The R-B1 bullet in
   `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` is
   replaced with wording that accurately describes: (a) the shell served at the
   origin root; (b) `/<uuid>` as a fallback path for a missing runtime script,
   answering raw nested-manifest UUIDs; (c) the blob: URL normal path; (d)
   Google-Fonts served by the font source per R-B3; (e) no integrity
   attributes; (f) jsdelivr refusal; (g) any other outside request failing the
   run.

2. **R2 — Resolve design-doc shortfall entry.** The "still falls short of
   R-B1's letter" paragraph in `docs/SYSTEM_DESIGN-design-compare.md` (which
   lists the normalized-ids discrepancy as open) is updated to remove that
   specific item and reflect that the master wording has been corrected.

3. **R3 — Update renderer smoke note.** The sentence at lines 1772-1774 of
   `docs/SYSTEM_DESIGN-design-compare.md` ("R-B1's 'served by their normalized
   ids' therefore describes a path a healthy render never takes; the master
   wording is the owner's to change") is updated to record that the wording
   has been corrected.

4. **R4 — No engine or test changes.** No code, no contract tests, no
   engine logic changes. The contract tests already test actual behaviour
   (raw UUIDs, blob: path); R-B1's wording correction does not alter what
   the engine does.

## 4. Acceptance Criteria

- **AC-1 (R1):** R-B1 no longer contains "normalized ids". R-B1 contains the
  word "blob" and the path pattern `/<uuid>`. R-B1 describes the renderer's
  embedded-resource route as a fallback for a missing runtime script.
- **AC-2 (R2):** The "still falls short of R-B1's letter" paragraph no longer
  lists "normalized ids" as an open item. The remaining shortfalls (sink-based
  host naming for HTTPS/WSS, shared-worker embedded resource, WebRTC, unrecorded
  favicon/WebTransport) are intact.
- **AC-3 (R3):** The renderer smoke notes no longer say "the master wording is
  the owner's to change."
- **AC-4 (R4):** `git diff` shows changes only in
  `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` and
  `docs/SYSTEM_DESIGN-design-compare.md`.

## 5. Testing Plan

This is a documentation-only change. Verification is manual diff inspection
against the acceptance criteria above. No test suite changes are needed —
contract tests already pin the actual runtime behaviour independently of the
wording.

Verification steps:
1. `git diff` lists exactly the two files in AC-4.
2. `grep "normalized ids" .requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md`
   returns no matches.
3. R-B1 reads coherently end-to-end (blob: normal path, UUID fallback, existing
   refusal rules intact).
4. The shortfalls paragraph retains all items other than the normalized-ids one.
5. The smoke note at the former lines 1772-1774 no longer references the
   owner's pending decision.

## 6. Implementation Plan

1. **Edit R-B1 in master requirements** —
   `.requirements/20261125T125704Z_convergence_tool/REQUIREMENTS.md` lines
   119-128. Replace the eight-line block with the corrected wording. Verify:
   AC-1, AC-4.

2. **Edit design doc shortfalls paragraph** —
   `docs/SYSTEM_DESIGN-design-compare.md` lines 253-270. Remove the
   normalized-ids item; keep all other shortfalls; update the heading to drop
   "(open for the owner; the master wording is not amended)". Verify: AC-2, AC-4.

3. **Edit renderer smoke note** —
   `docs/SYSTEM_DESIGN-design-compare.md` lines 1772-1774. Replace with a note
   recording that the wording has been corrected. Verify: AC-3, AC-4.
