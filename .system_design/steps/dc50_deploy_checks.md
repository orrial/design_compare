---
id: dc50_deploy_checks
depends_on: []
---

# DC-50 (1) — the three checks the deploy button relies on

`scripts/deploy_checks.py`, standard library only, one subcommand per check: `may-deploy` (tip of `main`, its `ci`
run passed), `serving` (latest revision is this image and engine version and takes all traffic) and
`rejects-unsigned` (the live webhook answers 401). Requirements R2, R3, R7, R8, R12.

Test: `tests/unit/test_deploy_checks.py`.

## Implementation notes (2026-12-31)

- GitHub's run record names its workflow in `path` (`.github/workflows/ci.yml`, no `@ref`); checked against the live
  API. The check filters on path, commit, branch and event itself, whatever the query string already filtered.
- A `sleep=time.sleep` default is bound at definition, so patching `time.sleep` did nothing and one test took 26 s.
  It is now `None`, resolved at call time.
