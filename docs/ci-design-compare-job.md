# Design comparison — CI wiring excerpt

Excerpted from the uml_tool repository's `.github/workflows/ci.yml`
(commit a0848e1, 2026-11-24, worktree carol). Three slices, in file order:

1. Lines 128-136 — the unit/contract job's test list: the suites that pin this
   subsystem (pr-feedback fidelity, design-compare judge, design-plain,
   report, and the three contract suites).
2. Lines 383-425 — the e2e job after the Playwright run: judge, report
   builder, the real-browser check of the report, and the artifact upload.
3. Lines 613-650 — the comment job: downloading the report artifact and
   posting the advisory "Design fidelity" section with `pr_feedback.py`.

The full original is `reference/ci.yml`.

---

## Slice 1 — unit/contract job test list

```yaml

            tests/unit/test_e2e_pr_feedback_comment.py \
            tests/unit/test_e2e_pr_feedback_fidelity.py \
            tests/unit/test_e2e_design_compare.py \
            tests/unit/test_e2e_design_plain.py \
            tests/unit/test_e2e_design_compare_report.py \
            tests/integration/test_e2e_design_compare_map_contract.py \
            tests/integration/test_e2e_design_compare_render_contract.py \
            tests/integration/test_e2e_design_compare_ci_contract.py \
            tests/integration/test_e2e_pr_feedback_contract.py \
```

## Slice 2 — e2e job: judge, report, report check, upload

```yaml
      # KAN-227 (A15): the design comparison. The suite's design_compare spec only MEASURES (it never
      # fails on a difference); this step judges those measurements and writes the reports the
      # comment job turns into the advisory "Design fidelity" section. A difference never turns it
      # red, only unusable input does (exit 2). Runs after a red suite too, like the collector.
      - name: Judge the design comparison
        id: design_compare
        if: ${{ always() && steps.suite.conclusion != 'skipped' }}
        run: python e2e/scripts/design_compare.py
      # KAN-278 (A15c): the page a person reads, built from the judge's reports and the measurements. It
      # has the judge's own condition: no summary means the spec never ran, so there is no page and no
      # failure; unusable input fails the step (exit 2) but still lets the upload below run.
      - name: Build the readable design comparison report
        id: design_report
        if: ${{ always() && steps.suite.conclusion != 'skipped' }}
        run: python e2e/scripts/design_compare_report.py
      # KAN-281 (A15e): the page opened in three real engines, to prove its one script still works (the builder's
      # own tests read the page as text and never run it). It runs only when the builder succeeded AND a page exists:
      # no page means the measuring spec never ran, which the builder treats as no fault. A broken page fails the
      # job (a pipeline fault, like the builder's exit 2); a difference between the design and the console never
      # does. Its own config and results folder (the default run's traces live in e2e/test-results/). Calls the
      # command line by path, as the billing step does, so the pins that look for the suite's own command and the
      # listing step keep finding the real ones. HOME as in the suite step (Firefox refuses a HOME it does not own).
      - name: Check the design comparison report in real browsers
        id: design_report_check
        if: ${{ always() && steps.design_report.conclusion == 'success' && hashFiles('e2e/design-compare/report/design-report.html') != '' }}
        working-directory: e2e
        env:
          HOME: /root
        run: node node_modules/@playwright/test/cli.js test --config=playwright.report.config.ts
      # The folder holds the judge's reports, the readable report and the screenshots of both versions;
      # overwrite lets a re-run of the job replace it, and the comment job downloads it by this name.
      # Its artifact-url output is the link the comment shows (a zip: download, unzip, open the page).
      - name: Upload the design comparison report
        id: design_report_artifact
        if: ${{ always() }}
        uses: actions/upload-artifact@v7
        with:
          name: design-compare-report
          path: e2e/design-compare/
          overwrite: true
          retention-days: 14
          # warn, not ignore: no folder means the comparison never ran.
          if-no-files-found: warn
```

## Slice 3 — comment job: download + post the fidelity section

```yaml
      # KAN-227: the design comparison's reports. Written by pull-request code, so the poster validates
      # every record; a missing artifact makes the comment say "Incomplete", never "clean".
      - name: Download the design comparison report
        continue-on-error: true
        uses: actions/download-artifact@v7
        with:
          name: design-compare-report
          path: flags/design-compare
      # The values reach the script as environment variables, so no expression is
      # ever pasted into the shell text. Only numbers, hashes, the repository
      # name, URLs and job results are used: never a title, body, branch name or
      # comment, which anyone can fill with instructions. Quoted below, so an
      # empty value cannot swallow the next option.
      - name: Post or update the feedback comment
        env:
          GH_TOKEN: ${{ github.token }}
          REPO: ${{ github.repository }}
          PR_NUMBER: ${{ github.event.pull_request.number }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
          RUN_URL: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
          IMAGES_URL: ${{ needs.e2e-playwright.outputs.images_url }}
          REPORT_URL: ${{ needs.e2e-playwright.outputs.design_report_url }}
          E2E_RESULT: ${{ needs.e2e-playwright.result }}
          REVIEW_RESULT: ${{ needs.e2e-pr-feedback-review.result }}
        run: |
          python3 e2e/scripts/pr_feedback.py \
            --changes-dir flags/pr-feedback-flags \
            --tokens-dir flags/token-report \
            --notes-dir vision-review \
            --fidelity-dir flags/design-compare/report \
            --repo "$REPO" \
            --pr "$PR_NUMBER" \
            --sha "$HEAD_SHA" \
            --run-url "$RUN_URL" \
            --images-url "$IMAGES_URL" \
            --report-url "$REPORT_URL" \
            --e2e-result "$E2E_RESULT" \
            --review-result "$REVIEW_RESULT"
```
