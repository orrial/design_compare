---
id: m3c_judge_plain_adaptation
depends_on:
  - m3a_map_schema2
  - m6a_config_schema
---

# M3c: judge + plain layer in the engine, on schema 2 (DC-14)

Goal: the engine can judge schema-2 measurements and word the findings
(R-C2, R-C3, R-F1). Findings stay advisory; a stale design selector fails
the run.

Atomic stages (each verifiable on its own):

1. `engine/plain.py` + `tests/unit/test_engine_plain.py`.
2. `engine/judge.py` + `tests/unit/test_engine_judge.py` on schema 2.
3. Stale-map run failure.
4. `expected_clicks` in schema 2 and the contract tightenings.
5. Config `site_hosts` and `stated_tolerances`.
6. Judge wiring to the config: command line, hosts, tolerance guard,
   browsers.
7. `tests/integration/test_engine_judge_contract.py` and CI lists.

Traceability: `.requirements/20261127T203523Z_m3c_judge_plain_adaptation/REQUIREMENTS.md`
(F1–F9); design doc section "M3c".

Scope boundaries: DC-13 (measuring spec, `viewport`/`nav_scope` contract
keys), DC-15/16/17 (status, report, agent contract), DC-21 (workflow).

## Implementation notes

- Landed on branch `worktree-carol`: `engine/judge.py` and
  `engine/plain.py` (adapted copies; `e2e/` untouched), `site_hosts` and
  `stated_tolerances` in `engine/config.py`, the tightened map contract,
  `tests/unit/test_engine_judge.py`, `tests/unit/test_engine_plain.py`,
  `tests/integration/test_engine_judge_contract.py`, CI lockstep.
- TDD deviation: the ported suite was watched red against the unchanged
  copy, but several new judge behaviours got their tests after the code,
  and the cross-module suite passed on its first run. Hand mutation
  checks stand in: 13 on the judge, then 12 on the gaps the review found;
  all caught.
- Review catches worth noting: a broken anchor record listed after its
  user crashed the judge and left half the reports, and a `NaN` box value
  judged as a match (both carried from the predecessor, fixed in the
  engine only); a non-UTF-8 config raised instead of `ConfigError`;
  "both refuse it" rows passed because a second rule refused the map.
- Open follow-ups: the full map contract at run time; retire the config's
  `default_tolerances`; DC-13, DC-16 and DC-21 duties listed in the
  design doc section "M3c".
- Full CI suite list passes locally on Python 3.12.
