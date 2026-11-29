# M561–M565 — reliability: M129 / BL-M408 instrumentation and the D88 timing audit

Tool: `tools/quality/m561_ci_ledger.py`. It collects Source release gate runs through `gh api`: jobs, plus the
check-run annotations of non-success jobs. Each job is classified with the M377 rules
(`ci_run_states.classify_job`). Tests: `tests/test_m561_ci_ledger.py` (offline fixtures).

Collected 2026-11-28 (UTC). There were 374 Source runs from 2026-09-28T06:49Z to 2026-11-28T12:34Z (1092 jobs),
covering all branches of the repository. Job logs are not reachable from the sandbox (blob-storage redirect), but
failing pytest node ids are published as `pytest failure` annotations, so logs are not needed.

## M561–M563 — `BL-M408` (`test_m129`): instrumentation, reproduction, closure proposal

| Evidence (pattern `test_m129`, node id only) | Jobs |
|---|---|
| PASSED: job SUCCESS, so the whole suite passed, `test_m129` included | 658 |
| RECURRENCE: a `pytest failure` annotation names `test_m129` | **0** |
| OTHER: failed on other tests only, so `test_m129` passed or was not reached (unknown) | 75 |
| NOT_RUN: timeout, superseded, or a failure without pytest annotations (no evidence) | 356 |
| PENDING | 3 |

- **Positive control.** The same tool with the pattern `test_m412_benchmark_table_is_reproduced_exactly` finds
  exactly one RECURRENCE: run 45384695412, `1c5d0f7`, source (3.12). That is the known CI failure, so the detector
  works.
- **Reproduction.** The original observation (M408) was a single local shard failure on `8ceaeb7`, never seen in
  CI. M486 recorded 20/20 isolated repeats; this ledger adds 658 passing CI legs and 0 recurrences.
- **Closure proposal for the owner.** The criterion "N clean CI runs" is the owner's. The ledger reports 200 runs
  in which every leg passed and no recurrence was seen in the collection window. The owner can set N and close
  `BL-M408` against `m561_ci_ledger_all.json`. **Status: OPEN** — not closed here.

## M564–M565 — D88 timing audit (current suite era, runs since 2026-11-15)

| Leg | SUCCESS jobs | median | p90 | max | headroom of max to 60 min | TIMEOUT jobs |
|---|---|---|---|---|---|---|
| source (3.11) | 31 | 40.87 | 45.05 | 58.52 | 2.5 % | 1 |
| source (3.12, coverage) | 22 | 53.90 | 56.63 | 58.58 | 2.4 % | **6** |
| source (3.13) | 28 | 42.22 | 52.07 | 56.45 | 5.9 % | 2 |

TIMEOUT jobs since 2026-11-15 (`m564_ci_ledger_since_2026-11-15.json`; 9 jobs: 3.11 1, 3.12 6, 3.13 2; all about
60.2 min). The full window from 2026-09-28 (`m561_ci_ledger_all.json`) has 15 (3.11 2, 3.12 9, 3.13 4).
Correction (M581): an earlier version of this note labelled this list "since 2026-09-28".

- `39b4d52`, `4eae8f5`, `07a0f8b`, `6ace038` and `3ca8b80` on 3.12;
- `cfaf476` on 3.11 and 3.12;
- `1c5d0f7` and `f7075a0` on 3.13.

The full-window 3.12 SUCCESS maximum of 84.43 min exceeds the 60 min job limit and is **unexplained** (the ledger
takes GitHub's start and end times as given; a re-run or queue artefact is possible but was not established).

TIMEOUT is never counted as SUCCESS. **D88 stays an active risk.** On the 3.12 coverage leg, 6 of 28 completed jobs
since 2026-11-15 timed out.

**Safe-optimisation review.** Allowed: the same tests, assertions and coverage; no skips; workflow and the 60 min
timeout unchanged. The M409 profile leaders were examined:

| Candidate | Finding | Applied? |
|---|---|---|
| `test_m48_analysis_ui::test_w12_scenario[...]` 60 s | The cost of the module-scoped child process running every W12 scenario, attributed to the first parameter; real work | no |
| `test_db_restore_service::test_an_open_transaction_blocks_the_restore_until_it_ends` 31.6 s | Waits out the product's real maintenance drain timeout; shortening it changes what the test exercises | no (owner) |
| `test_privacy_check::test_tracked_repository_population_is_clean` 20.6 s | A full tracked-file scan; that is its purpose | no |

No optimisation qualified under the D88 constraints, so none was applied. The options remain those in M409, all
owner decisions:

- a shorter injectable drain timeout in tests;
- a split or rebalanced matrix;
- a raised limit.

Evidence:

- `m561_ci_ledger_all.json`: every job row;
- `m564_ci_ledger_since_2026-11-15.json`.

Reproduce:

```
python tools/quality/m561_ci_ledger.py collect --max-runs 400 --out raw.json
python tools/quality/m561_ci_ledger.py report raw.json [--since 2026-11-15] --json out.json
```
