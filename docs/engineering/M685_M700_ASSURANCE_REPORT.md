# M685–M700 assurance report

**PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**

This report covers the closing audits of M601–M700:

- desktop application;
- UI scale;
- database back-compatibility;
- tests and mutation;
- the D88 / BL-M408 ledger;
- security and licences;
- the method review dossier;
- cross-engine consistency;
- the historical crosswalk;
- the method registry.

Every number is taken from a tool output stored in `docs/mission-reports/m601-m700-evidence/` or from a named test.
Nothing here is an approval, a signature, a validation against field data, or Windows / desktop acceptance (P17).

## M685 Desktop application audit

`tests/test_m685_desktop_entry_points.py` builds the real `MainWindow` on Linux offscreen Qt with a SYNTHETIC
database. It checks that every top tab builds (21 tabs on Linux) with unique titles. It also checks that every
user-facing entry point added in M601–M700 is reachable from the window:

| Missions | Entry point | How it is found |
|---|---|---|
| M617 | Eng. Calc > "Surge/Swab HB (open-end)" | button text, exactly once in `engineering_calc_tab` |
| M627 | Eng. Calc > "HB Annulus eccentric (laminar)" | button text, exactly once |
| M655–M664 | Trajectory > survey revisions > "Import from WITSML (read-only pilot)..." | objectName `surveyWitsmlImport` |
| M665–M674 | Procedures > "Revisioned program (v2)..." | objectName `w14ProgramButton` |
| M665–M674 | the legacy status field tooltip says the typed status is "NOT a workflow approval" | `procedure_widget.editor_page.status_combo` |
| M676–M678 | Calc History > "Re-check all records of this well" and "Export sweep..." (disabled until a sweep ran) | objectNames `historyIntegritySweep`, `historySweepExport` |
| M680 | Documents > Knowledge Assistant, "Evidence quality" diagnostics row | `documents_tab` plus module text |

The workflow itself is covered by `test_m672_w14_program_journey.py` and `test_m684_cross_module_journey.py`:
program → workflow → PDF → EOWR provenance → sweep → export. Windows desktop acceptance: **NOT RUN**.

## M686 UI scale at 1.0× and 1.8×

`tools/quality/ui_scale_audit_m686.py` (test `test_m686_ui_scale_audit.py`; evidence `m686_ui_scale_audit.json`)
measures the minimum widths with the application font at 9 pt and at 16.2 pt (1.8×), using Linux offscreen font
metrics. **Audit only: no budget is enforced, and no layout budget was raised.**

| Surface | 1.0× px | 1.8× px | Growth | > 1920 px at 1.8× |
|---|---|---|---|---|
| W13 tab | 992 | 1188 | 1.198 | no |
| W13 finder toolbar | 224 | 378 | 1.688 | no |
| W13 case bar | 866 | 1178 | 1.360 | no |
| W14 program dialog | 1044 | 1769 | — | no |
| Knowledge Assistant (M352) | 883 | 1275 | 1.444 | no |
| Well architecture panel (M352) | 805 | 1333 | 1.656 | no |
| Calculation history (M352) | 1272 | **2076** | 1.632 | **yes** (O-8) |

**Findings:**

- **U-1 (OPEN):** W13 stylesheets set px font sizes, so W13 text does not follow the application font scale (growth
  1.198 compared with 1.6–1.7 elsewhere). This is an accessibility defect, recorded and not fixed, because the fix
  touches about 1900 lines of stylesheet in `w13_Engineering_Calculator.py`. Exit criterion: roadmap R5.
- **O-8 (OPEN):** at 1.8×, the Calc History tab needs 2076 px, which is wider than a 1920 px screen. The M352 guard
  holds it at 2076 and the budget was not raised. Exit criterion: roadmap R6.

### R-1 follow-up audit against the current code

The original M686 snapshot above predates the app-wide, repeatable pixel-font scaling path and records the earlier
U-1/O-8 findings. The same synthetic Linux offscreen audit was rerun against current code; detailed output is
`m601-m700-evidence/m686_ui_scale_audit_r1_followup.json`.

| Surface | 1.0× px | 1.8× px | Growth | > 1920 px at 1.8× |
|---|---:|---:|---:|---|
| W13 tab | 992 | 1685 | 1.699 | no |
| W13 finder toolbar | 224 | 378 | 1.688 | no |
| W13 case bar | 866 | 1178 | 1.360 | no |
| W14 program dialog | 1044 | 1769 | 1.694 | no |
| Knowledge Assistant (M352) | 883 | 1275 | 1.444 | no |
| Well architecture panel (M352) | 805 | 1333 | 1.656 | no |
| Calculation history (M352) | 888 | 1466 | 1.651 | no |

`ui/utils.py` no longer has a local `font_size_map`; styled helper buttons route their authored pixel sizes through
`core.ui_scale`. The M352 pre-push guard passed at the existing 1466 px Calc History budget; the budget was not
raised. This follow-up resolves U-1 and O-8 for the current synthetic/offscreen qualification only. Windows desktop
acceptance remains **NOT RUN** (P17), and these measurements are not Windows font metrics.

## M687 Database migration and back-compatibility

`tests/test_m687_db_backcompat.py` (2 tests) builds a schema-version-6 database and rewinds it to the shape it had
before M665: no program table, no program guards, and SYNTHETIC company, project, well, user and legacy-procedure
rows. It then reopens the database with the current code. Results:

- the W14 program table and its four guards (`trg_procedure_program_{immutable,noreplace,nodupkey,nodelete}_v1`) are
  created;
- the schema version stays 6;
- every legacy row is byte-identical, and a second open changes nothing (idempotent).

No data migration rewrites user rows.

## M688 Test and mutation campaign

- The full sharded suite runs on the pushed tip. Results are in the integrated report.
- Mutation (scratch copies; every mutant must be KILLED by its listed tests): `mutation_m601_m700.py` and
  `mutation_m521_m600.py`. Results are in the integrated report and in the evidence files `m688_mutation_*.txt`.
- No test was skipped, marked xfail or weakened to get these results.

## M689 D88 / BL-M408 ledger since M601

`tools/quality/m561_ci_ledger.py` (evidence `m689_ci_ledger_since_m601.json`):

- 11 workflow runs since `2026-11-29T06:00Z`, 33 jobs: 5 PASSED, 25 NOT RUN (cancelled by the next push), 3 PENDING
  when collected.
- **BL-M408:** 0 recurrences of the `test_m129` failure pattern. It stays OPEN (the owner sets N).
- **D88:** the longest completed 3.13 source leg was 45.58 min, with no timeout in the window. The completed 3.12
  sample is small because pushes cancelled runs. D88 stays an **active risk; BLOCKED BY OWNER DECISION**. There is
  no change to the timeout, the workflow split, the matrix or the coverage.
- **After the ledger window:** at `3026cc7` (run `46254620840`) the 3.12-coverage leg hit the 60 min limit
  ("exceeded the maximum execution time of 1h0m0s"). 3.11 took 52m35s and 3.13 59m19s. D88 recurred in M601–M700.

## M690 Security and licences

- `tools/quality/vuln_audit_m386.py` (evidence `m690_vuln_audit.txt`) asks the PyPI JSON API for the advisories
  that PyPI publishes from OSV for each pin in `requirements-lock.txt`. Result: 26 pins, each with **NO PUBLISHED
  ADVISORY** on the run date (a failed lookup would read NOT CHECKED). This is not a penetration test.
- No requirement or lock file changed between `36813e7` and M700, and no dependency was added.
- Licences (dependency audit): own code 66 files; MIT 13 (including variants); BSD-3 2; Apache-2.0 2; PSF 1;
  UNKNOWN 1.
- **LGPL 4:** PySide6 and shiboken6 (owner gate P1 / P3), plus pwptemp and torque_drag, which are not imported (P3).
- Security changes in M601–M700:
  - WITSML refuses every redirect (F-1) and verifies TLS;
  - the WITSML pilot adds an SSRF literal-address block and XML entity, depth and namespace limits;
  - no secret is persisted or logged.
- **Open:** DNS rebinding (O-1); no XSD validation (O-2).
- `tools/privacy/privacy_check.py` passes on every commit.
- There is no encryption claim (P13) and no signing claim (P16).

## M691 Method review dossier: the new-method checklist

Each M601–M700 method is checked against the standing method rules. Evidence is in the named tests, benchmarks and
mutation tools. An engineer still has to review the method; this dossier is the input to that review, not its result.

| Rule | `m617.surge_swab_open_end` | `m627.hb_annulus_eccentric` |
|---|---|---|
| Unique id + version | `METHOD_ID`, `METHOD_VERSION` "…concentric v1" | `METHOD_ID`, `METHOD_VERSION` "…bipolar FV + Richardson v1" |
| Source | He et al. 2016 Eqs 1–10, re-derived (lawful copy; SCREENING, F-5) | own numerical method; validated against the exact Newtonian eccentric series (Piercy, Hooper & Winny 1933) and against M538 |
| Units | `UNITS` table; SI conversion test | units in the catalogue and contract test |
| Validation / refusal | `test_invalid_inputs_are_refused`, `test_not_assessed_cases`, laminar gate on both flow paths | invalid inputs, Bingham gate, non-convergence and the error gate give NOT ASSESSED |
| Missing stays missing; zero is a value | `test_zero_speed_is_a_value_not_missing` | `test_zero_flow_is_a_value` |
| Hash snapshot | `inputs_sha256`; deterministic and input-sensitive | `inputs_sha256` |
| Replay | `replay_results`; a tampered snapshot is refused | `test_save_replay_tamper` |
| UI journey | W13 dialog runs, saves and replays (`test_w13_open_end_dialog_runs_saves_and_replays`); button reachable from MainWindow (M685) | W13 dialog runs and refuses bad geometry; button reachable (M685) |
| Independent expected values | Newtonian closed form; power-law and Buckingham–Reiner limits; brute-force solver; M538 at a stationary wall | exact eccentric series; Lamb limit; power-law scale law; narrow-gap lubrication integral; M538 near concentric |
| Benchmark | `benchmark_m617_open_end_surge.py` 10/10 | `benchmark_m627_hb_eccentric.py` 11/11 |
| Mutation | OE-* 14/14 KILLED | EC-* 15/15 KILLED |
| Older methods unchanged | M420 unchanged (contract test) | M416 / M538 unchanged (contract test) |
| Label / approval | SCREENING; NOT APPROVED | SCREENING; NOT APPROVED |
| Not validated | no measured-data validation; concentric, steady, laminar only | laminar only; no rotation; no measured data |

**Reviewer's observation:** the "UI journey" for both methods is a dialog-level journey plus MainWindow
reachability. There is no single test that clicks through from MainWindow to a saved result for these two methods.
Recorded; it does not change the SCREENING state.

The M637 rotation item has no method entry: **BLOCKED BY LICENSE OR DATA RIGHTS**. `test_m637_rotation_blocked.py`
checks three things:

- the hydraulics engines refuse a rotation input;
- every annular catalogue entry states "no rotation" in its limits;
- no catalogue entry claims rotation in its title.

## M692 Cross-engine consistency

`tools/quality/cross_engine_consistency_m692.py` (test `test_m692_cross_engine_consistency.py`; evidence
`m692_cross_engine_consistency.json`) runs one synthetic HB case through the independent engines. These are
**model-internal consistency checks, not validation**:

| Check | What is compared | Result |
|---|---|---|
| R-1 | M627 at e = 0.01 against M538 concentric | 471.136 vs 471.167 Pa/m, rel 6.5e-5, PASS |
| R-2 | M627 at e = 0.25 / 0.5 / 0.75 | 443.3 / 378.1 / 317.2 Pa/m, monotonic decreasing, PASS |
| R-3 | M538 exact against M416 slot at κ = 0.9 | rel 1.5e-4, PASS |
| R-4 | M617 annulus with a stationary wall against M538 | rel 4e-13, PASS |
| R-5 | M617 open end against closed end (same case) | 297.0 < 390.4 Pa/m, PASS |

## M693 Historical crosswalk (M1–M700)

Per-mission states for M1–M400 are in `M403_TRACEABILITY_LEDGER_M1_M400.md`, unchanged:

- 202 NOT VERIFIED — NO NAMED ARTEFACT;
- 182 IMPLEMENTED — PARTIALLY QUALIFIED;
- 5 VERIFIED COMPLETE FOR STATED SYNTHETIC SCOPE (an older state term, kept as written);
- 4 NOT UI-INTEGRATED;
- 3 DOCUMENTED ONLY;
- 2 NOT IMPLEMENTED;
- 2 BLOCKED BY OWNER DECISION.

This crosswalk is at range level. "Test files" counts `tests/test_mNNN_*.py` whose number falls in the range. It is
computed from the tree at M700 and is not a coverage measure.

| Range | Report(s) in `docs/mission-reports/` | Evidence folder | Test files | Mutation tool | Domains (M700 catalogue) |
|---|---|---|---|---|---|
| M1–M42 | none in repository (M403: UNAVAILABLE) | — | 7 | — | per M403 ledger |
| M43–M52 | one or more reports per mission (M43 ×3, M44–M52) | m51, m52 | 37 | — | data, search, KA, DB reliability |
| M53–M60, M61–M69 | `M53_M60_*`, `M61_M69_*` | yes | 6, 4 | — | per report |
| M70–M81, M82–M100 | `M70_M81_*`, `M82_M100_*` | — | 14, 14 | — | per report |
| M101–M120 | `M101_M120_PRODUCT_CLOSURE_REPORT.md` | m118 | 22 | m101_m120 | per report |
| M121–M140 | `M121_M140_*` + `M140_RESIDUALS_ADDENDUM.md` | m140 | 20 | m121_m140 | per report |
| M141–M170 | `M141_M170_*` | yes | 4 | m141_m170 | per report |
| M171–M200 | `M171_M200_*` | yes | 12 | m171_m200 | per report |
| M201–M230 | `M201_M230_*` | yes | 15 | m201_m230 | per report |
| M231–M260 | `M231_M260_*` | yes | 2 | m231_m260 | per report |
| M261–M290 | `M261_M290_*` (+ roadmap M290) | yes | 9 | m261_m290 | per report |
| M291–M320 | `M291_M320_*` (+ roadmap M320) | yes | 13 | — | per report |
| M321–M360 | `M321_M360_*` | yes | 7 | m321_m360 | per report |
| M361–M400 | `M361_M400_*` (+ catalogue / roadmap M400, M403 ledger) | yes | 14 | m361_m400 | catalogue M400 |
| M401–M460 | `M401_M460_*` (+ catalogue / roadmap M460) | yes | 3 | m401_m460 | catalogue M460 |
| M461–M520 | `M461_M520_*` (+ catalogue / roadmap M520); **M504–M520 RESERVED, never completed** | yes | 8 | m461_m520 | catalogue M520 |
| M521–M600 | `M521_M600_*` (+ catalogue / roadmap M600, backlog) | yes | 12 | m521_m600 | catalogue M600 |
| M601–M700 | `M601_M700_INTEGRATED_ENGINEERING_DELIVERY_REPORT.md` (+ catalogue / roadmap / registry M700, backlog) | yes | 16 | m601_m700 | new domains 56, 57, 58; changes to 2, 9, 37–41, 43, 45, 47, 48, 50, 54, 55 |

Corrections to earlier missions found in M601–M700:

| Finding | Earlier mission | Fix |
|---|---|---|
| F-1 | WITSML pilot (M566) | redirect credential leak; fixed `7cf0fd5` |
| F-2 | M571 integrity sweep | cap without a coverage statement; fixed `e8586b5` |
| F-3 | M600 catalogue | P10 wording; fixed in the M700 catalogue |
| F-4 | M600 report | CI addendum |
| E-1, E-2 | M551 EOWR rules | fixed `e8586b5` |
| C-1 | M546 citation v2 | refuses NOT_VERIFIED with a hash; `e8586b5` |
| date fix | M609 register | `95e167d` |

## M694 Method registry

`tools/quality/method_registry_m700.py` regenerates `DRILLMASTER_METHOD_REGISTRY_M700.md` from
`core/method_catalogue.py`, and `test_m694_method_registry.py` fails if the file drifts from the code. The **70**
method entries and status/label counts below are the historical M700-era snapshot recorded by this report; they are
not the current live count. The current catalogue and generated registry contain **71 method entries**, after the
P9 wellbore-stability method was added. The M700 capability catalogue's **58 domains** remain a separate count;
domains, methods, and GUI product areas are different inventories.

- M700-era snapshot status: IMPLEMENTED 63, NOT SUPPORTED 4, OWNER REVIEW REQUIRED 2, NOT IMPLEMENTED 1;
- M700-era snapshot labels: SCREENING 28, WORKSHEET 7, PLANNING AID 3, TRAINING AID 3, REFERENCE-ONLY 1, none 28;
- **all 70 in that historical snapshot were NOT APPROVED — OWNER REVIEW REQUIRED**. The current live registry has
  71 unapproved methods (64 IMPLEMENTED; the other status counts remain 1 NOT IMPLEMENTED, 4 NOT SUPPORTED,
  and 2 OWNER REVIEW REQUIRED).

**Gaps the registry makes visible (OPEN, recorded rather than hidden):**

- no test file has an import line for the thermal, stiff-string or ISCWSA catalogue modules. Whatever tests they
  have are indirect, and this report does not claim more;
- `analysis.cost_per_currency` and `analysis.time_log_summary` have no mutation tool targeting their module file.
