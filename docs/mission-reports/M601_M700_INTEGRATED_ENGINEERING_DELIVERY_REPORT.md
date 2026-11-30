# M601–M700: Integrated engineering delivery report

**PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

## Result: PARTIAL

Delivered for the stated synthetic scope:

- the live baseline and a forensic audit of M521–M600, with five findings (M601–M608);
- the source and rights register (M609–M616);
- the open-ended surge / swab method `m617.surge_swab_open_end` (M617–M626, SCREENING);
- the laminar eccentric HB annulus `m627.hb_annulus_eccentric` (M627–M636, SCREENING);
- the pipe-rotation research and blocker record (M637–M646);
- the Erge bibliography and transcription audit (M647–M654);
- WITSML pilot hardening (M655–M664);
- the W14 revisioned operational program (M665–M674);
- EOWR, sweep, citation, evidence-quality and provenance work (M675–M684);
- the closing audits and the M700 deliverables (M685–M700).

**Why the result is PARTIAL:**

1. **Blocked engineering:**
   - pipe rotation is BLOCKED BY LICENSE OR DATA RIGHTS (M637–M646);
   - the Erge 2015 coefficients stay **NOT VERIFIED**: EP-1 and EP-3 are owner-pending;
   - no new method is validated against measured data (M617 and M627 are SCREENING).
2. **Open defects, recorded and not fixed:**
   - O-1 WITSML DNS rebinding;
   - O-2 no XSD validation;
   - U-1 W13 px fonts do not follow the font scale;
   - O-8 Calc History needs 2076 px at 1.8×.
3. **Owner decisions:** none of P1–P19 is approved, and `OWNER_APPROVALS` is empty. D88 stays an active risk and
   BL-M408 stays OPEN.
4. **CI is not cleanly green (D88).** At `3026cc7` the 3.12-coverage leg hit the 60 min job limit; every other
   job passed. Most intermediate commits had their runs cancelled by the next push. Both release workflows
   (`ci.yml`, `windows-release-gate.yml`) set `cancel-in-progress: true` per ref. The final-tip CI is not knowable
   inside this file and is reported in the hand-over message.

The result "ACCEPTED FOR STATED SYNTHETIC SCOPE" is **not** claimed.

**Context**

- **Branch:** `arena/72010272-drill-master`. Nothing was merged. The protected `drill-Master` stays at
  `e3fa42a3257e981d9bdf9d012c97919e3352a53a`.
- **Start:** `36813e7a99b4a2b423cbed2904dcaac3956dbfcf`, the M600 tip (`m601_live_baseline.md`).
- **Evidence:** `docs/mission-reports/m601-m700-evidence/`.
- **Scope of the evidence:** synthetic data, offscreen Qt on Linux and GitHub-hosted runners. This is not Windows
  desktop acceptance, real-DDR acceptance or field acceptance (P17 NOT RUN). The WITSML pilot never contacted a real
  store.
- **Sandbox resets (2026-11-30).** Two resets happened after `cf91c13` was pushed. Each reset local `HEAD` to the
  base `4336ea3` and wiped the venv, the Qt stub libraries and every file outside the repository. Recovery:
  1. Stop work; tar the working tree and copy `.git` outside the repository.
  2. Fetch. Remote `cf91c13` and protected `e3fa42a` are unchanged.
  3. Compare the working tree against `cf91c13` through a temporary index. Result: byte-identical, except the four
     uncommitted M-2 files; no extra files.
  4. **With the owner's explicit approval** (this is mechanically a mixed reset, which the standing rule otherwise
     forbids), move the branch ref with a guarded `update-ref` from `4336ea3` to the already-pushed `cf91c13`, then
     rebuild the index from that commit. No working-tree file changed (md5 checked), and no commit was re-created.
  5. Rebuild the venv from `requirements-lock.txt`; rebuild the no-op Qt stub libraries (sandbox only, never
     shipped).
  6. Re-run the checks: M352 guard 1275 / 1333 / 2076; privacy 0; registry and inventories current; exception scan
     unchanged; 90 gate tests passed; `mutation_m601_m700` 67/67 with the same verdicts.
- No other destructive git command was used.

## 1. SHAs, CI, suite, mutation, benchmarks

| Item | Value |
|---|---|
| Commits | `7cf0fd5` (M601–M608) → `7f6e321` (M609–M616) → `8b7ead2` (M617–M626) → `95e167d` (date correction) → `9b3597b` (M627–M636) → `bf2665b` (M637–M646) → `2947164` (M647–M654) → `3a451c8` (M655–M664) → `3ab60a4` (M665–M674) → `e8586b5` (M675–M684) → `1a9a7fc` (M685–M694) → `3026cc7` (M688 mutant regression) → `cf91c13` (this report) → the M-2 commit |
| CI with a full result | `8b7ead2` Windows `46240926758` **SUCCESS** (34.4 min). `3a451c8` Windows `46247199840` **SUCCESS** (37.0 min). **`3026cc7`** (same code as this report's tip; only documentation differs): Windows `46254620870` **SUCCESS** (30m44s). Source `46254620840`: 3.11 **SUCCESS** (52m35s), 3.13 **SUCCESS** (59m19s), 3.12-coverage **TIMEOUT** ("The job has exceeded the maximum execution time of 1h0m0s", 60m16s; D88). TIMEOUT ≠ SUCCESS. |
| CI cancelled by a later push | `3a451c8` Source `46247199816`; `2947164` both; `3ab60a4` `46250345728` / `46250345745`; `e8586b5` `46252286646` / `46252286642`; `1a9a7fc` `46254017551` / `46254017566`. A cancelled run is **NOT RUN**, not a pass. |
| CI `cf91c13` (the report commit) | Windows `46259917799` **SUCCESS** (33m53s). Source `46259917752`: 3.11 **SUCCESS** (58m56s), 3.13 **SUCCESS** (56m08s), 3.12-coverage **TIMEOUT** on attempt 1 (60m16s) and on attempt 2 (re-run of the failed job only, 60m17s): "The job has exceeded the maximum execution time of 1h0m0s" (D88). |
| CI on the final tip (the M-2 commit) | Not knowable inside this file; reported in the hand-over message. |
| Full local suite at `e8586b5` | **6585 collected, 6581 passed, 0 failed, 0 error, 4 skipped, 0 xfail. 8/8 shards OK; 2495 s** (clean clone of `e8586b5`; `m688_full_suite_e8586b5.txt`). The 4 skips stay **NOT RUN**: they need real DDR files, real MinerU or a real Windows bundle. |
| Tests added after `e8586b5` | `test_m685`, `test_m686`, `test_m687`, `test_m692` and `test_m694` (11 tests) plus the gate tests (`test_m112`, `m113`, `m119`, `m192`, `m473`, `m75`, `m571`): all passed on the `1a9a7fc` tree. The final-tip CI runs them all. |
| Mutation M601–M700 | **67 mutants, 67 KILLED, 0 invalid, complete=True** (`m688_mutation_m601_m700.txt`). Families: WS 10, OE 14, EC 15, W14 11, E1 2, E2 2, C1 1, KA 3, PV 2, SW 5, CT 2 (finding M-2). The 65-mutant run before M-2 was also 65/65. |
| Mutation M521–M600 (re-run) | First re-run: 72 mutants, **71 KILLED, 1 SURVIVED** (`WP-doctype-allowed`). Regression test added (§2, finding M-1). Re-run: **72/72 KILLED, complete=True** (`m688_mutation_m521_m600.txt`). |
| Older mutation tools re-run (17 tools that target modules changed since M600; logs outside the repository, summary here) | m461_m520 55/55; m401_m460 30/30; m321_m360 119 + 2 declared equivalent (declarations from M461); m261_m290 89/89; m201_m230 55/55; m171_m200 103/103; m141_m170 28/28; m121_m140 329 + 1 declared equivalent (from M136); **m101_m120 182 KILLED + 2 INVALID** (finding M-2); m83_m96 20/20; m70_m76 18/18; m61_m67 19/19; m47 26/26; m49 38/38; **m50 52 KILLED + 3 SURVIVED**, the known M52 survivors (`R-file-name-context-dropped`, `R-absent-ignores-context`, `A-sentence-inherits-any-size`), recorded as such in the M201–M230 report (M210) and killed by `m52`; m51 29/29; m52 70/70. Every run complete=True. |
| Mutation anchors | `test_m473_mutation_anchor_integrity` pins seven tools, including `mutation_m601_m700`. |
| Benchmarks | M617 open end 10/10 (`m622_benchmark_m617.txt`); M627 eccentric 11/11 (`m632_benchmark_m627.txt`); Erge transcription audit (`m649_erge_correlation_audit.txt`); WITSML adversarial set (`m663_witsml_adversarial.txt`); cross-engine R-1 to R-5 all PASS (`m692_cross_engine_consistency.json`). |
| Inventories and privacy | `engine_inventory`, `constant_inventory` and `dependency_audit`: `--check` clean. Catalogue **70 method entries, 0 approved**. Privacy check: 2052 files, 0 findings. Exception scan unchanged (core silent-unexplained 81). M352 guard: 1275 / 1333 / 2076 (no budget raised). |
| Lock | `requirements-lock.txt` and every requirements file unchanged since `36813e7`. PySide6 / shiboken6 stay at 6.8.1.1. |

## 2. Missions

| Missions | Delivered | Evidence | State |
|---|---|---|---|
| M601 | Live baseline of `36813e7` | `m601_live_baseline.md` | done |
| M602–M608 | Forensic audit of M521–M600: crosswalk, test-quality review, reconciliation of 55 domains and 68 methods. Findings F-1 to F-5; F-1 fixed with regression tests; CI addendum in the M600 report | `m602_m607_forensic_audit.md`; `test_m603` (11) | done |
| M609–M616 | Source and rights register; Krishna 2025 reproduced (K1–K7), NOT ADOPTED; He 2016 read in full | `sources/M609_M616_SOURCE_AND_RIGHTS_REGISTER.md`; `test_m609` | done |
| M617–M626 | `m617.surge_swab_open_end` v1: steady laminar HB, concentric, flow split between bore and annulus. W13 dialog, save, replay, catalogue. M420 unchanged | `M617_M626_OPEN_ENDED_SURGE_SWAB.md`; `test_m617` (42); benchmark 10/10; OE 14/14 | done (SCREENING; NOT APPROVED) |
| M627–M636 | `m627.hb_annulus_eccentric` v1: bipolar finite volume, regularised HB, Richardson error estimate and error gate. M416 and M538 unchanged | `M627_M636_HB_ECCENTRIC_ANNULUS.md`; `test_m627` (40); benchmark 11/11; EC 15/15 | done (SCREENING; NOT APPROVED) |
| M637–M646 | Pipe rotation, research-first: no source with full equations and lawful data. Engines refuse rotation input | `M637_M646_PIPE_ROTATION_RESEARCH_AND_BLOCKER.md`; `test_m637` | **BLOCKED BY LICENSE OR DATA RIGHTS** |
| M647–M654 | Erge bibliography confirmed (Crossref); transcription audit; proposals EP-1 to EP-4 (EP-2 applied; EP-1 and EP-3 owner-pending; EP-4 not proposed). M416 coefficients unchanged | `sources/M647_M654_ERGE_BIBLIOGRAPHY_AND_CORRELATION_AUDIT.md`; `m649_*.txt` | done; Erge **NOT VERIFIED** |
| M655–M664 | WITSML hardening: every redirect refused, TLS verified, SSRF literal block, XML entity / depth / namespace / size limits, paging and replay integrity, no secrets persisted | `M655_M664_WITSML_HARDENING.md`; `test_m655` (23); WS 10/10 | done (pilot); O-1 and O-2 OPEN |
| M665–M674 | W14 v2 program `w14.program/1`: immutable revisions; legacy templates kept and 19 numbers flagged for review; well-specific calculation references (CURRENT / STALE / ALTERED / MISSING / FOREIGN_WELL; SCREENING warnings); workflow Draft → In Review → Changes Requested → Reviewed → Approved by human action only (`can_approve_reports`, a typed phrase, four eyes); PDF; journey | `M665_M674_W14_PROGRAM_BUILDER.md`; `test_m665` (27), `test_m672` (1); W14 11/11 | done; approval is a workflow state, **not a signature** (P16) |
| M675 | EOWR review: E-1 (negative duration) and E-2 (failed source gives NOT_ASSESSED) fixed | `M675_M684_EOWR_SWEEP_CITATION_PROVENANCE.md`; E1 / E2 4/4 | done |
| M676–M678 | Sweep: coverage stated, all records paged, manual CSV / HTML export (F-2) | same; SW 5/5 | done |
| M679 | Citation v2 C-1: refuses NOT_VERIFIED with a passage hash. The assistant still writes v1 | same; C1 1/1 | done |
| M680 | KA evidence quality: descriptive, answer-level flags; no correctness claim | same; KA 3/3 | done |
| M681 | W14 programs listed in plan / EOWR provenance | same; PV 2/2 | done |
| M682–M684 | MainWindow journey: program → EOWR → sweep → export | `test_m684` | done |
| M685–M694 | Closing audits: desktop entry points, UI scale, DB back-compatibility, mutation, ledger, security and licences, method dossier, cross-engine consistency, crosswalk, registry | `docs/engineering/M685_M700_ASSURANCE_REPORT.md` | done; U-1 and O-8 OPEN |
| M695–M700 | M700 catalogue (58 domains), method registry (70 entries), roadmap, backlog, this report | links below | done |

**Corrections to earlier missions:**

| Finding | Earlier mission | Fix |
|---|---|---|
| F-1 | M566 | WITSML redirect credential leak (`7cf0fd5`) |
| F-2 | M571 | sweep cap without a coverage statement (`e8586b5`) |
| F-3 | M600 catalogue | P10 wording (M700 catalogue, domain 9) |
| F-4 | M600 report | CI addendum (`7cf0fd5`) |
| F-5 | M609 | He 2016 status stays SCREENING |
| E-1, E-2 | M551 | EOWR rules (`e8586b5`) |
| C-1 | M546 | citation v2 (`e8586b5`) |
| M-2 | M102 / M263 | `m101_m120` anchors `BT-context-hook-not-connected` and `MW-status-path-not-connected` have been INVALID since M263–M265 (`7fe52ff`) moved the connections to `routes.connect`. Nothing had mutated those lines since. The old anchors are left unchanged; two new mutants `CT-*` in `mutation_m601_m700` on the current lines, using the same M102 tests, are KILLED |
| M-1 | M655 (M658) | the expat pre-scan made the M521–M600 byte-level DOCTYPE gate untested (mutant survived); regression test `test_m688_byte_gate_refuses_doctype_before_any_parser_runs` (`3026cc7`) |
| date | M609 register | reading dates corrected (`95e167d`) |

## 3. Owner decisions

**No owner decision P1–P19 is approved.**

| Item | Decision needed |
|---|---|
| D88 | Split or rebalance the matrix, raise the limit, or inject the drain timeout in tests. |
| BL-M408 | Set N; 0 recurrences since M601 (`m689_ci_ledger_since_m601.json`). |
| P12 | Review the 70 method entries, including `m617.surge_swab_open_end` and `m627.hb_annulus_eccentric`. |
| Erge EP-1 / EP-3 | Citation wording; lawful full text of SPE 167950-PA / JPSE 128 for a line-by-line check. |
| P16 | W14 program signatures (today, approval is a workflow state only). |
| WITSML | Real-store trial with owner credentials; Energistics licence review; DNS-rebinding design. |
| Citation v2 | Whether the Knowledge Assistant should write v2. |
| Sources and data | Pipe rotation; turbulent HB; measured data to validate M538, M617 and M627. |

## 4. Capabilities that remain NOT IMPLEMENTED or BLOCKED

| Capability | State / gate |
|---|---|
| Pipe rotation | BLOCKED BY LICENSE OR DATA RIGHTS |
| Turbulent HB (concentric and eccentric); transient surge; eccentric / rotating surge | NOT IMPLEMENTED (method + data) |
| Erge 2015 coefficient verification | NOT VERIFIED (source access; owner) |
| ISCWSA error models and separation factor | P19 |
| Stiff-string torque and drag; wellbore temperature model | P3 |
| Casing triaxial envelope, connection ratings, buckling | P12, P18 |
| Well-control worksheets beyond the TRAINING AID set | P11 |
| Datum / CRS conversion | P10 |
| Validated downhole drill-off; bit wear prediction | data rights |
| WITSML beyond the hardened read-only trajectory pilot | P17, licence |
| Encryption at rest; signatures | P13; P16 |

## 5. Links

- Capability catalogue: `docs/engineering/DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M700.md`
- Method registry: `docs/engineering/DRILLMASTER_METHOD_REGISTRY_M700.md`
- Assurance report: `docs/engineering/M685_M700_ASSURANCE_REPORT.md`
- Roadmap: `docs/engineering/DRILLMASTER_ENGINEERING_ROADMAP_M700.md`
- Backlog: `docs/engineering/M601_M700_CANONICAL_BACKLOG.md`
- Owner packages: `docs/engineering/M576_M580_GOVERNANCE_PACKAGES.md` and `M196_OWNER_DECISION_PACKAGES.md`
- Evidence: `docs/mission-reports/m601-m700-evidence/`
