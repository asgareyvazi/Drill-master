# M521–M600: Integrated engineering delivery report

**PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

## Result: PARTIAL

Delivered for the stated synthetic scope:

- H-01, the exact concentric HB annulus (M536–M540);
- U4, citation record v2 (M546–M550);
- U5, the EOWR consistency analyzer (M551–M555);
- the drill-off audit and diagnostics (M556–M560);
- the CI reliability ledger (M561–M565);
- the WITSML read-only trajectory pilot (M566–M570);
- the per-well integrity sweep (M571–M575);
- the governance packages (M576–M580);
- final verification (M581–M600).

**Why the result is PARTIAL:**

1. **CI is not cleanly green (D88).** The Source gate keeps reaching the 60 min job limit:
   - at `be4ad93`, 3.13 TIMEOUT (3.11 and 3.12 SUCCESS);
   - at `8585a0c`, 3.12-coverage TIMEOUT (3.11 SUCCESS in 57m50s, 3.13 SUCCESS in 59m46s).

   The local full suite on the same tree passes (§1). TIMEOUT ≠ SUCCESS, and neither the workflow nor the limit was
   changed (owner decision).
2. **Missions blocked by sources:**
   - M528 / M531–M535: open-ended surge (M479 is still BLOCKED);
   - M529: eccentric HB and pipe rotation (M480–M481 are still BLOCKED);
   - the Erge 2015 coefficients stay NOT VERIFIED (M526–M527).
3. **Owner decisions:** none of P1–P19 is approved, and `OWNER_APPROVALS` is empty. `BL-M408` stays OPEN.

The result "ACCEPTED FOR STATED SYNTHETIC SCOPE" is **not** claimed.

**Context**

- **Branch:** `arena/72010272-drill-master`. Nothing was merged.
- **Start:** `1ab35e1bff2595e657d5a677d1ddca364699a05f`, the M461–M520 closure (`m521_live_baseline.md`).
- **Evidence:** `docs/mission-reports/m521-m600-evidence/`.
- **Scope of the evidence:** synthetic data, offscreen Qt on Linux and GitHub-hosted runners. This is not Windows
  desktop acceptance, real-DDR acceptance or field acceptance (P17 NOT RUN). The WITSML pilot never contacted a real
  store.
- **Mutation results** show that the listed tests detect the listed defects. They are not proof of correctness.

**Re-committed work.** The sandbox was reset after the local commits `d94e084`, `daa2a69`, `ac3ed03` and `1185afd`
(never pushed). The working tree survived intact. It was re-based with a mixed reset onto the remote `be4ad93` and
re-committed as `61211ca`, `dbe7626` and `8585a0c`, which hold the same content plus the M581 fixes below. Every
gate was re-run on the re-committed tree.

## 1. SHAs, CI, suite, mutation, benchmarks

| Item | Value |
|---|---|
| Commits | `43ee98f` (M521–M545) → `f1c23ea` (M546–M555) → `0f5a817` / `be4ad93` (M556–M560) → `61211ca` (M561–M565) → `dbe7626` (M566–M575) → `8585a0c` (M576–M581) → this report |
| CI `be4ad93` | Windows `46145318773` **SUCCESS** (33m31s). Source `46145318720`: 3.11 SUCCESS (42m), 3.12-coverage SUCCESS (59m), 3.13 **TIMEOUT** ("exceeded the maximum execution time of 1h0m0s"). |
| CI `8585a0c` | Windows `46228490830` **SUCCESS** (36m26s). Source `46228490850`: 3.11 SUCCESS (57m50s), 3.13 SUCCESS (59m46s), 3.12-coverage **TIMEOUT** (60 min, D88). |
| CI on the pushed tip (this report) | Not knowable inside this file. It is reported in the hand-over message. |
| Full local suite at `8585a0c` | **6396 collected, 6392 passed, 0 failed, 0 error, 4 skipped. 8/8 shards OK; 2325 s** (`m581_full_suite_8585a0c.txt`; the JSON form is not committed because it repeats the privacy checker's synthetic test ids). The 4 skips stay **NOT RUN**: they need real DDR files, real MinerU or a real Windows bundle. |
| M581 regression found and fixed | The first full run (before the reset) had 1 failure: `test_m352_prepush_guard`. The new sweep button widened the History tab's actions row to 2438 px at 1.8× font, against a 2076 px budget. The button was moved to the lineage row (2076 px again). The budget was not raised. |
| Mutation M521–M600 | **72 mutants, 72 KILLED, 0 invalid, complete=True** (`m581_mutation_m521_m600_full.json`). Families: EX 14 + HB 2 + HR 2 + W13 1 + ESD 1 (M538, 20); CR2 6 + CP 4 + DT 1 (U4, 11); EC 10 + RE 1 + RP 1 (U5, 12); DD 8; WP 15; IS 6. |
| Mutation anchors | `test_m473_mutation_anchor_integrity` now pins six tools, including `mutation_m521_m600`. |
| Benchmarks | M538 exact HB annulus 14/14 (Newtonian against Lamb ≤ 2e-15; M416 agreement for κ ≥ 0.3); M559 drill-off diagnostics 14/14; M478 robust drill-off 9/9. |
| Inventories and privacy | `engine_inventory`, `constant_inventory` and `dependency_audit`: `--check` clean. Catalogue **68 entries, 0 approved**. Privacy check: 1990 files, 0 findings. Exception scan within the ceiling (83 / 81, unchanged). |
| Lock | `requirements-lock.txt` unchanged. PySide6 / shiboken6 stay at 6.8.1.1. |

## 2. Missions

| Mission | Delivered | Evidence | State |
|---|---|---|---|
| M521 | Live baseline; a wrong local base was detected and re-based without loss | `m521_live_baseline.md` | done |
| M522–M524 | Forensic audit of the M461–M520 claims, crosswalk, CI addendum | `m522_m524_forensic_audit_crosswalk_ci.md` | done |
| M525 | Canonical M521–M600 backlog | `docs/engineering/M521_M600_CANONICAL_BACKLOG.md` | done |
| M526–M527, M541–M545 | Erge citation record corrected; coefficients unchanged; pinned by `test_m541` | `sources/M526_M527_ERGE_RECORD_CORRECTION.md` | **NOT VERIFIED** (no primary paper) |
| M528, M531–M535 | Open-ended surge source audit | `sources/M528_OPEN_ENDED_SURGE_SOURCE_AUDIT.md` | **BLOCKED** (validation source) |
| M529 | Eccentric HB / rotation source audit | `sources/M529_ECCENTRIC_HB_AND_ROTATION_SOURCE_AUDIT.md` | **BLOCKED** |
| M530, M536–M540 | `m538.hb_annulus_exact` v1: catalogue, replay, W13 "HB Annulus exact (laminar)", benchmark, MainWindow journey, 20 mutants | spec M536–M540; `test_m538`, `test_m540` | done (SCREENING; NOT APPROVED) |
| M546–M550 | U4 citation record v2; passage SHA-256 only on EXACT verification; v1 readable | `M546_M550_CITATION_RECORD_V2.md`; `test_m546`, `test_m550` | done |
| M551–M555 | U5 EOWR consistency R1–R8, read-only | `M551_M555_EOWR_CONSISTENCY_ANALYZER.md`; `test_m551`, `test_m555` | done |
| M556–M560 | Drill-off audit (no M475 defect), LOO diagnostics, wording, benchmark m559 | `M556_M560_DRILLOFF_AUDIT_DIAGNOSTICS_DOSSIER.md` | done |
| M561–M563 | `BL-M408` ledger: 0 recurrences in 658 passing legs over 374 runs, with the detector positive-controlled | `m561_m565_reliability_ledger.md`, `m561_ci_ledger_all.json` | **OPEN** (owner sets N) |
| M564–M565 | D88 duration audit. No safe optimisation qualified; workflow and limit unchanged | same; `m564_ci_ledger_since_2026-11-15.json` | done (decision input); D88 active |
| M566–M570 | WITSML 1.4.1.1 read-only trajectory pilot: `GetFromStore` only, paging, retries, error categories, review gate, no secrets stored | `M566_M570_WITSML_READ_ONLY_PILOT.md`; `test_m566` (20), `test_m570` | done (pilot, synthetic store only) |
| M571–M575 | Read-only per-well integrity sweep (History tab); cross-hydraulics, isolation and security re-checks | `M571_M575_INTEGRITY_SWEEP.md`; `test_m571` (7) | done |
| M576–M580 | E1c / E11 / E12 packages, P1–P19 matrix, owner portfolio; M196 M600 status | `M576_M580_GOVERNANCE_PACKAGES.md` | PACKAGE-ONLY |
| M581–M590 | Full sharded suite, full mutation run, benchmarks, inventories, privacy; M352 regression fixed; ledger label corrected; M529 date corrected | §1 | done |
| M591–M595 | M600 catalogue (55 domains) and roadmap; backlog statuses | links below | done |
| M596–M600 | This report and exact-SHA CI | §1 | **CI not cleanly green** (D88) |

## 3. Owner decisions

**No owner decision P1–P19 is approved.** The matrix is in `docs/engineering/M576_M580_GOVERNANCE_PACKAGES.md`, and
the M600 status table is in `M196_OWNER_DECISION_PACKAGES.md`.

| Item | Decision needed |
|---|---|
| D88 | Split or rebalance the matrix, raise the limit, or inject the restore drain timeout in tests. In M521–M600 every leg has timed out at least once. |
| BL-M408 | Set N and close it against the ledger, or keep it open. |
| P12 | Review `m538.hb_annulus_exact` and the 67 other entries. |
| WITSML | A trial against a real store with owner credentials, and an Energistics licence review. |
| Citation v2 | Whether the Knowledge Assistant should write v2. |
| Sources and data | Primary sources for M479–M481 and Erge; a downhole drill-off data set with rights. |

## 4. Capabilities that remain NOT IMPLEMENTED

| Capability | Gate |
|---|---|
| ISCWSA error models and separation factor | P19 |
| Stiff-string torque and drag; wellbore temperature model | P3 |
| Casing triaxial envelope, connection ratings, casing buckling | P12, P18 |
| Well-control worksheets beyond the TRAINING AID set (gas-law migration, lubricate-and-bleed, bullheading) | P11 |
| Datum / CRS conversion | P10 |
| Eccentric-annulus HB, pipe rotation and turbulent HB | sources |
| Open-ended and transient surge / swab | sources, method |
| Validated downhole drill-off | data rights |
| WITSML beyond the read-only trajectory pilot (logs, real time, write, real-store acceptance) | P17, licence |
| Bit wear prediction; encryption at rest | data rights; P13 |
| Erge 2015 coefficient verification | source access |

## 5. Links

- Capability catalogue: `docs/engineering/DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M600.md`
- Roadmap: `docs/engineering/DRILLMASTER_ENGINEERING_ROADMAP_M600.md`
- Backlog: `docs/engineering/M521_M600_CANONICAL_BACKLOG.md`
- Owner packages: `docs/engineering/M576_M580_GOVERNANCE_PACKAGES.md` and `M196_OWNER_DECISION_PACKAGES.md`
- Evidence: `docs/mission-reports/m521-m600-evidence/`

## Addendum (M606–M607, written in M601–M700; the text above is unchanged)

**Exact-SHA CI of the M600 tip `36813e7a99b4a2b423cbed2904dcaac3956dbfcf`** (attempt 1 each; values from the API):

- Source release gate, run `46233143718`: **success**. 3.11 success (54m30s), 3.12-coverage success (52m51s), 3.13
  success (45m29s).
- Windows release validation, run `46233143731`: **success** (30m06s).

The M600 tip is green on every required job. This is a separate fact from D88: the timeouts at `be4ad93` (3.13) and
`8585a0c` (3.12) stay in the record, and D88 remains an active risk.

**Correction found by the M603 audit.** The WITSML pilot (M566) followed HTTP 301/302/303 redirects and sent the Basic
credentials to the redirect target. This was reproduced against loopback servers and fixed in M603; see
`docs/mission-reports/m601-m700-evidence/m602_m607_forensic_audit.md`, F-1.

The M600 statement that the pilot's import is safe therefore did not hold for a store that redirects. The
synthetic-store test set had no redirect case.
