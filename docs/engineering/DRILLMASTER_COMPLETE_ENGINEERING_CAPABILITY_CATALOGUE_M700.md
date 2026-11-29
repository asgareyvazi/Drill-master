# DrillMaster complete engineering capability catalogue — M700

**Product label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**
Written against the M601–M700 code (branch `arena/72010272-drill-master`). It covers the whole project from its
start (M1) to M700.

- It supersedes the M600 catalogue (`DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M600.md`) for **state**.
  The M600 catalogue is kept unchanged as the M600 record.
- **58 capability domains**: the 55 domains of M600 plus three new domains, 56 (open-ended surge / swab, M617),
  57 (eccentric HB annulus, M627) and 58 (W14 v2 operational program, M665). Domains are **not** the 70 catalogue
  **method entries** (`core/method_catalogue.py`), which are listed one by one in
  `DRILLMASTER_METHOD_REGISTRY_M700.md`. A domain may contain several methods, or none (workflow, data or tooling).
- Each changed domain says what changed in field 16, starting **M6xx:**. Domain 9 carries the **F-3 correction of
  the P10 wording**.
- Exact commit SHAs, CI runs and mutation results are in
  `docs/mission-reports/M601_M700_INTEGRATED_ENGINEERING_DELIVERY_REPORT.md`. A file cannot name the commit that
  contains it.

## Rules used

**State vocabulary (strict, unchanged since M290):**
IMPLEMENTED AND QUALIFIED — SYNTHETIC · IMPLEMENTED — PARTIALLY QUALIFIED · IMPLEMENTED — NOT UI-INTEGRATED ·
ENGINE ONLY · UI ONLY · DOCUMENTED ONLY · BLOCKED BY OWNER DECISION · BLOCKED BY LICENSE OR DATA RIGHTS ·
NOT IMPLEMENTED · DEPRECATED · READ-ONLY.

* There is **no COMPLETE label**. No domain has real-world or field acceptance (P17), so the highest state used is
  "QUALIFIED — SYNTHETIC". It means UI entry, persistence, provenance, a real-workflow test and a mutation catalogue
  entry, all on **synthetic** data.
* Method labels are part of the state:
  * **SCREENING**: a simplified method, not for design sign-off;
  * **WORKSHEET**: an arithmetic aid, not a design approval;
  * **TRAINING AID**: well control (P11), not for operational use.
* Mutation results show that the listed tests detect the listed defects. They are **not proof of correctness**.
* "Tests" names files on the final tree. It shows where the evidence is; it is not a validation claim.
* Fields 5, 6, 9, 10, 13 and 14 were added in M700:
  * field 5 (source) and field 6 (licence) are copied from the method catalogue entries the domain names;
  * fields 9, 10, 13 and 14 state only what is recorded. Where nothing is recorded, the field says so instead of
    inferring.

**16 fields per domain:**
1 domain · 2 entry point · 3 inputs and units · 4 method and version · 5 source / reference · 6 licence ·
7 persistence · 8 provenance · 9 missing-data behaviour · 10 replay · 11 tests · 12 mutation ·
13 benchmarks / independent values · 14 UI journey · 15 state · 16 limitations, owner gates, M601–M700 changes.

Field 14 names only real-MainWindow journey tests that appear in the domain's test evidence. "No dedicated MainWindow
journey recorded" means none is named there. The domain may still be covered by widget-level tests (for example
`test_m117_widget_journeys.py`) or the cross-tab `test_m229_product_journey.py`. This is a conservative reading, not
a claim that the UI is unreachable. M685 confirms that every M601–M700 entry point is reachable.

## Catalogue (58 domains)

### 1. Well hierarchy, selection and shared well context

| Field | Value |
|---|---|
| 1 Domain | Well hierarchy, selection and shared well context |
| 2 Entry point | `main_window.py`, `core/selection_manager.py`, `core/base_tab.py` |
| 3 Inputs and units | ids |
| 4 Method and version | M83/M102 context; M265 routes; **M387** dialogs freeze the well they open for |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | well id on every case |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m70`, `test_m83`, `test_m102`, `test_m265`, **`test_m387_shared_well_context`** |
| 12 Mutation | m70_m76, m101_m120, LC-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | P17 desktop acceptance — no M601–M700 change |

### 2. Window and Qt lifecycle

| Field | Value |
|---|---|
| 1 Domain | Window and Qt lifecycle |
| 2 Entry point | `main_window.closeEvent`, `core/qt_lifetime.py` |
| 3 Inputs and units | – |
| 4 Method and version | M265; M308 release policy; **M376** dialog parenting |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | – |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m265_*`, `test_m326_window_lifecycle`, `test_d74_*`, **`test_m376_qt_lifecycle`** (M401–M460: + M372 / M373 and the four new dialogs); **(M461–M520)** `test_m488_integration_consistency` (dialog summaries are plain text) |
| 12 Mutation | LC-*, ESD/MDD/VMD-rich-text-summary |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | closed MainWindows retained on 6.8.1.1 (D74/D63); pin change **BLOCKED BY OWNER DECISION** (M378 recommends 6.8.3) — **M685–M686:** MainWindow builds 21 top tabs; every M601–M700 entry point reachable (`test_m685_desktop_entry_points`). UI scale audit at 1.0× / 1.8× (`tools/quality/ui_scale_audit_m686.py`): W13 tab 992 → 1188 px, finder toolbar 224 → 378, case-bar toolbar 866 → 1178 (W13 stylesheets fix font sizes in px, so W13 text does not follow the app font scale — accessibility finding U-1, open). PySide6 / shiboken6 stay 6.8.1.1 (P2). |

### 3. DDR daily workspace

| Field | Value |
|---|---|
| 1 Domain | DDR daily workspace |
| 2 Entry point | `tabs/w2_Daily_Report.py`, `tabs/w3_drilling_report.py`, `core/ddr_value_states.py` |
| 3 Inputs and units | API field units; value states |
| 4 Method and version | M54/M84; M217; `ddr-value-states-v1` |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB (append-only) |
| 8 Provenance | report lineage, value-state events |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m169`, `test_m217_*`, `test_m272_*` |
| 12 Mutation | m54, m201_m230, m261_m290 (VS) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | value states cover 11 header fields; real DDR NOT RUN — no M601–M700 change |

### 4. DDR import and value lineage

| Field | Value |
|---|---|
| 1 Domain | DDR import and value lineage |
| 2 Entry point | `core/ddr_import_service.py`, `dialogs/excel_import_dialog.py` |
| 3 Inputs and units | workbook cells |
| 4 Method and version | M61/M111/M213–M218; M300–M302 lineage |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | source → parsed → normalized → corrected → accepted |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m213_*` … `test_m218_*`, `test_m273_*`, `test_m300_m301_value_lineage`, `test_m302_lineage_ui` |
| 12 Mutation | m61_m67, m201_m230, m261_m290 (IL) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | real DDR acceptance NOT RUN — no M601–M700 change |

### 5. Import review queue

| Field | Value |
|---|---|
| 1 Domain | Import review queue |
| 2 Entry point | `core/import_review_queue.py` |
| 3 Inputs and units | – |
| 4 Method and version | M150 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | parent links |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m147_m152_*`, `test_m239_*` |
| 12 Mutation | m231_m260 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 6. Data-quality workspace

| Field | Value |
|---|---|
| 1 Domain | Data-quality workspace |
| 2 Entry point | `dialogs/data_quality_dialog.py` |
| 3 Inputs and units | – |
| 4 Method and version | M227; M272 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | finding sources |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m227_*`, `test_m272_*` |
| 12 Mutation | m201_m230, m261_m290 (VS) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 7. Well architecture and revision diff

| Field | Value |
|---|---|
| 1 Domain | Well architecture and revision diff |
| 2 Entry point | `tabs/well_architecture_panel.py` |
| 3 Inputs and units | in, ft |
| 4 Method and version | M57/M65; M311 diff; M329 export |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB (revisions) |
| 8 Provenance | revision SHA |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m89_*`, `test_m311_architecture_diff`, `test_m329_*` |
| 12 Mutation | m201_m230, m321_m360 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | independent validation — no M601–M700 change |

### 8. Wellbore schematic

| Field | Value |
|---|---|
| 1 Domain | Wellbore schematic |
| 2 Entry point | `tabs/w3b_wellbore_schematic_tab.py` |
| 3 Inputs and units | in, ft |
| 4 Method and version | M205 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | document |
| 8 Provenance | provenance block |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m205_m207_*` |
| 12 Mutation | m201_m230 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | visual aid only — no M601–M700 change |

### 9. Surveys, integrity, revisions

| Field | Value |
|---|---|
| 1 Domain | Surveys, integrity, revisions |
| 2 Entry point | `tabs/w6_Trajectory_Widget.py` |
| 3 Inputs and units | MD, inc, azi |
| 4 Method and version | minimum curvature; M85/M105 |
| 5 Source / reference | `survey.azimuth_transform`: Declination / grid convergence with stated source and sign; `survey.datum_transform`: Both datum elevations against one stated reference, with source; `survey.revision`: Station hash verified on read |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB |
| 8 Provenance | survey revision SHA |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m105_*`, `test_m270_*` |
| 12 Mutation | m101_m120, TR-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | P10 datum / CRS **M521–M600:** survey revisions can be created from a reviewed WITSML 1.4.1.1 trajectory preview (row 55). — **M700 wording correction (F-3):** the M520 / M600 phrase "no datum / CRS conversion exists" was imprecise. `survey.azimuth_transform` (declination / grid convergence) and `survey.datum_transform` (vertical datum shift) ARE implemented — only with explicit user-declared values, a stated source and a new survey revision. There is NO inference, NO automatic conversion and NO geodetic CRS / projection transform. P10 unchanged. |

### 10. Survey plan vs actual, targets (M368)

| Field | Value |
|---|---|
| 1 Domain | Survey plan vs actual, targets (M368) |
| 2 Entry point | 3D view › layers › **"Plan vs actual…"** (`tabs/trajectory_layers_panel.py`, `dialogs/survey_plan_deviation_dialog.py`), `core/survey_plan_deviation.py` |
| 3 Inputs and units | m; declared tolerance |
| 4 Method and version | `m368.survey_plan_deviation` v1: centreline right/high/distance per plan station, target HIT/MISS |
| 5 Source / reference | `m368.survey_plan_deviation`: Minimum-curvature interpolation on the plan; right / high / distance |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | frozen survey + plan stations, revision SHAs, tie-in |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m368_survey_plan_deviation`, `test_m375_main_window_journey` |
| 12 Mutation | **SPD-* 6** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m375_main_window_journey` |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | centreline only; refuses (never converts) a datum or azimuth-reference mismatch; no uncertainty; P10 — no M601–M700 change |

### 11. Trajectory views, layers, saved views

| Field | Value |
|---|---|
| 1 Domain | Trajectory views, layers, saved views |
| 2 Entry point | `tabs/trajectory_viewer.py` |
| 3 Inputs and units | – |
| 4 Method and version | M132/M178 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m132_*`, `test_m178_*`, `test_trajectory_3d` |
| 12 Mutation | m50 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | D51 not reproduced, not resolved — no M601–M700 change |

### 12. Plan designer

| Field | Value |
|---|---|
| 1 Domain | Plan designer |
| 2 Entry point | `tabs/well_plan_designer_panel.py` |
| 3 Inputs and units | ft/m, deg |
| 4 Method and version | M86/M106 |
| 5 Source / reference | `directional.multi_segment_solver`: Chained closed-form curve-hold legs; closed-form S-profile; verified by the canonical engine to 0.01 m (M106 tests, forward-constructed goldens); `directional.target_solver`: Closed-form tangent construction (M86 tests) |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB |
| 8 Provenance | plan revision |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m106_*` |
| 12 Mutation | m101_m120 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | independent validation — no M601–M700 change |

### 13. Anti-collision screening (M369)

| Field | Value |
|---|---|
| 1 Domain | Anti-collision screening (M369) |
| 2 Entry point | `core/engineering/engines/anti_collision.py`, W13, plan designer |
| 3 Inputs and units | one linear unit |
| 4 Method and version | centreline + supplied 1σ RSS; `closest_approach_3d` geometric minimum (M369) |
| 5 Source / reference | `engine.anti_collision`: Linear-interpolated 3-D centreline distance |
| 6 Licence | own code (product licence) |
| 7 Persistence | – |
| 8 Provenance | method / scope on result |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_anti_collision_*`, `test_m367_m369_m396_engineering` |
| 12 Mutation | AC-*; benchmarks M412 D94-1 / D94-2 (3D closest approach of skew lines) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | **not an ISCWSA separation factor** — ISCWSA **BLOCKED BY OWNER DECISION** (P19) — no M601–M700 change |

### 14. Hydraulics calculator

| Field | Value |
|---|---|
| 1 Domain | Hydraulics calculator |
| 2 Entry point | W13 hydraulics |
| 3 Inputs and units | ppg, gpm, in, psi |
| 4 Method and version | W13 contracts M87/M107 |
| 5 Source / reference | `engine.hydraulics`: Not recorded in the source; bit hydraulics checked against Bernoulli with Cd 0.95 (M90 goldens) |
| 6 Licence | own code (product licence) |
| 7 Persistence | history |
| 8 Provenance | contract id |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m87_*`, `test_m125_*` |
| 12 Mutation | m83_m96, m121_m140 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | independent validation; HB option is a power-law + yield-stress screening approximation (its own warning) — the separate R-HYD-2 method is row 49 — no M601–M700 change |

### 15. Hydraulics workflow: pressure budget, sensitivities, plan vs actual (M366)

| Field | Value |
|---|---|
| 1 Domain | Hydraulics workflow: pressure budget, sensitivities, plan vs actual (M366) |
| 2 Entry point | W13 › **"Budget & sensitivity…"** (`dialogs/hydraulics_workflow_dialog.py`), `core/hydraulics_workflow.py` |
| 3 Inputs and units | gpm, ppg, psi, in |
| 4 Method and version | `m366.hydraulics_workflow` **v2** (M422; v1 cases replay): losses, bit ΔP, TFA, HHP, HSI, jet velocity, impact force, AV; ECD only with complete annular geometry |
| 5 Source / reference | `m366.hydraulics_workflow`: W13 circulating-system engine; CCI = K x AV x MW / 400000 |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m366_hydraulics_workflow`, `test_m375_*` |
| 12 Mutation | **HW-* 9** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | refused until the displayed inputs are confirmed; surface losses NOT ASSESSED without surface geometry; P8 — no M601–M700 change |

### 16. Hole cleaning, CCI (M370; provenance M422)

| Field | Value |
|---|---|
| 1 Domain | Hole cleaning, CCI (M370; provenance M422) |
| 2 Entry point | M366 workflow |
| 3 Inputs and units | ppg, ft/min, Fann 600/300 |
| 4 Method and version | CCI = K·AV·MW/400 000 |
| 5 Source / reference | `m366.hydraulics_workflow`: W13 circulating-system engine; CCI = K x AV x MW / 400000 |
| 6 Licence | own code (product licence) |
| 7 Persistence | in the M366 case: value and class since `70fa14b`; **M422 `M366 v2`** adds the inputs (lowest AV and its section, θ600, θ300, K, n, inclination) as case fields |
| 8 Provenance | inputs SHA-256; v1 cases replay unchanged |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m366_hydraulics_workflow`, `test_m415_m427_engineering_services` |
| 12 Mutation | HW-*, HW-cci-v2-fields-not-stored |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | ≤ 35° only (NOT APPLICABLE above). Correction to M400 row 16 ("summary lines only"): value and class were stored; only provenance was missing (M404 addendum) — no M601–M700 change |

### 17. DDR bit-hydraulics check (M314)

| Field | Value |
|---|---|
| 1 Domain | DDR bit-hydraulics check (M314) |
| 2 Entry point | DDR |
| 3 Inputs and units | gpm, psi |
| 4 Method and version | recorded vs recomputed |
| 5 Source / reference | `m314.ddr_bit_hydraulics_check`: AdvancedHydraulicsEngine.calc_bit_hydraulics at the recorded flow range |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | replay adapter |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m314_ddr_hydraulics_check` |
| 12 Mutation | m321_m360 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 18. Mud volume

| Field | Value |
|---|---|
| 1 Domain | Mud volume |
| 2 Entry point | `core/engineering/engines/mud_volume.py` |
| 3 Inputs and units | bbl |
| 4 Method and version | balance; snapshot v1 |
| 5 Source / reference | `engine.mud_volume`: Mass and volume balance |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | snapshot |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_mud_volume_*`, `test_m270_*` |
| 12 Mutation | m101_m120, MV-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | P8 — no M601–M700 change |

### 19. Mud engineering

| Field | Value |
|---|---|
| 1 Domain | Mud engineering |
| 2 Entry point | `tabs/mud_engineering_panel.py` |
| 3 Inputs and units | ppg / pcf |
| 4 Method and version | – |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | per-tab tests |
| 12 Mutation | partial |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | P8 — no M601–M700 change |

### 20. Casing design, API TR 5C3 pipe-body subset

| Field | Value |
|---|---|
| 1 Domain | Casing design, API TR 5C3 pipe-body subset |
| 2 Entry point | W13 casing, `core/engineering/engines/casing.py` |
| 3 Inputs and units | psi, lbf, in, ppf |
| 4 Method and version | Barlow, four-regime collapse, fyax, VME; `transition F r3` |
| 5 Source / reference | `engine.casing`: API TR 5C3 pipe-body equations (subset) |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | M89 source block |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_casing_*`, `test_m239_*`, `test_m270_*` |
| 12 Mutation | CAS-*, CP-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | P12 methods, P18 tubular data — no M601–M700 change |

### 21. Casing axial-load components and wear (M371)

| Field | Value |
|---|---|
| 1 Domain | Casing axial-load components and wear (M371) |
| 2 Entry point | W13 casing › **"📐 Axial loads & wear…"** (`dialogs/casing_axial_loads_dialog.py`), `core/casing_axial_loads.py` |
| 3 Inputs and units | in, psi, lbf, °F, deg/100 ft, % |
| 4 Method and version | `m371.casing_axial_loads` v1: bending, thermal, ballooning, fibre stress, worn-wall burst / collapse via `CasingEngine` |
| 5 Source / reference | `m371.casing_axial_loads`: Lubinski / Bourgoyne closed forms; CasingEngine burst and collapse on the worn wall |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m371_casing_axial_loads`, `test_m376_*`, `test_m387_*`, `test_m388_units_contract` |
| 12 Mutation | **CAL-* 5** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | pipe body only; no triaxial envelope, no connection rating, no casing buckling; E, α, ν declared (no steel defaults); wear keeps the 0.875 wall tolerance — no M601–M700 change |

### 22. Cementing worksheet and balanced plug

| Field | Value |
|---|---|
| 1 Domain | Cementing worksheet and balanced plug |
| 2 Entry point | `core/engineering/engines/cement.py` |
| 3 Inputs and units | bbl, ft³, ppg |
| 4 Method and version | M109 worksheet; M52 balanced plug (cement-calc method, MIT) |
| 5 Source / reference | `engine.cement`: Oilfield capacity constant 1029.4 (in² → bbl/ft); stacked-column hydrostatic |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | snapshot |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m109_cement_worksheet`, `test_m52_balanced_plug`, cement tests |
| 12 Mutation | m52 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (WORKSHEET)** |
| 16 Limitations, owner gates, M601–M700 changes | no inferred TOC/BOC, yield or sacks — no M601–M700 change |

### 23. Cement job reconciliation (M317)

| Field | Value |
|---|---|
| 1 Domain | Cement job reconciliation (M317) |
| 2 Entry point | cementing |
| 3 Inputs and units | bbl |
| 4 Method and version | recorded job vs architecture |
| 5 Source / reference | `m317.cement_job_reconciliation`: Gauge annulus from the frozen architecture; CementEngine.displacement |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | replay adapter |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m317_cement_job_reconciliation` |
| 12 Mutation | m321_m360 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (WORKSHEET)** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 24. Torque and drag (M367)

| Field | Value |
|---|---|
| 1 Domain | Torque and drag (M367) |
| 2 Entry point | W13 T&D, `core/engineering/engines/torque_drag.py` |
| 3 Inputs and units | lbf, ft·lbf, ppg |
| 4 Method and version | Johancsik soft string (SPE 11380), segments ≤ 5 m |
| 5 Source / reference | `engine.torque_drag`: Johancsik, Friesen and Dawson (1984), SPE 11380 |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | survey revision pinning |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_torque_drag_*`, `test_m367_m369_m396_engineering`, `test_m349_benchmarks_d92` |
| 12 Mutation | TD-*, TDP-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | soft string, never "stiff string"; LGPL `torque_drag` not adopted (P3) — no M601–M700 change |

### 25. Buckling check (D93)

| Field | Value |
|---|---|
| 1 Domain | Buckling check (D93) |
| 2 Entry point | inside T&D |
| 3 Inputs and units | lbf |
| 4 Method and version | D93 v2 = max(Dawson-Paslay/Chen, Lubinski 1.94, WJW 5.55 · (EIw²)^(1/3)) |
| 5 Source / reference | `engine.torque_drag`: Johancsik, Friesen and Dawson (1984), SPE 11380 |
| 6 Licence | own code (product licence) |
| 7 Persistence | with T&D |
| 8 Provenance | version pinned |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m367_*`, `test_m349_*` |
| 12 Mutation | TD-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | onset check only, no post-buckling contact model — no M601–M700 change |

### 26. T&D friction-factor sensitivity (M318)

| Field | Value |
|---|---|
| 1 Domain | T&D friction-factor sensitivity (M318) |
| 2 Entry point | W13 T&D › FF list |
| 3 Inputs and units | — |
| 4 Method and version | `m318.td_friction_sensitivity` |
| 5 Source / reference | `m318.td_friction_sensitivity`: TorqueDragEngine per declared friction factor |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | replay adapter, v2/v3 pinned |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m318_td_friction_sensitivity`, `test_m375_*` |
| 12 Mutation | TDS-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 27. MSE (Teale)

| Field | Value |
|---|---|
| 1 Domain | MSE (Teale) |
| 2 Entry point | W13 bit page, `core/engineering/engines/mse.py` |
| 3 Inputs and units | lbf, rpm, ft·lbf, ft/h, in |
| 4 Method and version | Teale 120π; snapshot v1 |
| 5 Source / reference | `engine.mse`: Teale, R. (1965), Int. J. Rock Mech. Min. Sci. 2, 57–73 |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | snapshot |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_mse_*` |
| 12 Mutation | MSE-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | surface WOB / torque — no M601–M700 change |

### 28. Drill-off test: founder point, step MSE, drilling efficiency (M372)

| Field | Value |
|---|---|
| 1 Domain | Drill-off test: founder point, step MSE, drilling efficiency (M372) |
| 2 Entry point | W13 bit page › **"📈 Drill-off test (founder)…"** (`dialogs/mse_drilloff_dialog.py`), `core/mse_drilloff.py` |
| 3 Inputs and units | klbf, rpm, ft·lbf, ft/h, in, psi (CCS) |
| 4 Method and version | `m372.mse_drilloff` v1: Dupriest & Koederitz step test; stated slope-fraction rule; MSE through `MSEEngine`; efficiency = CCS/MSE |
| 5 Source / reference | `m372.mse_drilloff`: Dupriest & Koederitz (SPE 92194) step test; Teale MSE via MSEEngine; efficiency = CCS / MSE |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs + steps SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m372_mse_drilloff`, `test_m387_*`, `test_m388_*` |
| 12 Mutation | **MDO-* 6** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | fitted-line alternative: row 51 (M423); constant-RPM test only (refuses beyond the declared tolerance); no CCS correlation; not an optimiser — no M601–M700 change |

### 29. Bit performance, bit runs, BHA

| Field | Value |
|---|---|
| 1 Domain | Bit performance, bit runs, BHA |
| 2 Entry point | `core/engineering/engines/bit_performance.py`, `tabs/bit_run_panel.py`, `core/bit_runs.py`, `core/legacy_bha.py` |
| 3 Inputs and units | m, h, rpm, $ |
| 4 Method and version | weighted ROP, d-exponent, cost/ft |
| 5 Source / reference | `engine.bit_performance`: Arithmetic roll-up of recorded bit data |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_weighted_rop`, `test_m130_*`, `test_m270_*` |
| 12 Mutation | BP-*; benchmarks M412 B1–B5 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | independent validation; `BL-BIT-DEFAULTS` (dc normal gradient 8.6 ppg default; cost/ft without rotating hours = trip-only) — no M601–M700 change |

### 30. Kill sheet (Driller's, Wait & Weight)

| Field | Value |
|---|---|
| 1 Domain | Kill sheet (Driller's, Wait & Weight) |
| 2 Entry point | W13 well control, `core/engineering/well_control_kill_sheet.py` |
| 3 Inputs and units | psi, pcf, bbl, stk |
| 4 Method and version | M177; 10-interval choke schedule |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB history |
| 8 Provenance | snapshot |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_well_control_*`, `test_m269_*`, `test_kill_sheet_casing_id_gate` |
| 12 Mutation | KS-*, WC-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (**TRAINING AID**)** |
| 16 Limitations, owner gates, M601–M700 changes | P11 — no M601–M700 change |

### 31. Kick tolerance, MAASP, influx type

| Field | Value |
|---|---|
| 1 Domain | Kick tolerance, MAASP, influx type |
| 2 Entry point | `core/engineering/engines/well_control.py` |
| 3 Inputs and units | psi, ppg, bbl |
| 4 Method and version | IWCF / IADC manuals |
| 5 Source / reference | `engine.well_control`: IWCF / IADC well-control manuals; Bourgoyne et al. (1986) |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB history |
| 8 Provenance | snapshot |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_well_control_*`, `test_m270_*` |
| 12 Mutation | WC-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (**TRAINING AID**)** |
| 16 Limitations, owner gates, M601–M700 changes | single bubble, no z-factor; P11 — no M601–M700 change |

### 32. Volumetric method and gas migration (M373)

| Field | Value |
|---|---|
| 1 Domain | Volumetric method and gas migration (M373) |
| 2 Entry point | W13 well control › **"🫧 Volumetric method (TRAINING AID)…"** (`dialogs/well_control_volumetric_dialog.py`), `core/well_control_volumetric.py` |
| 3 Inputs and units | psi, pcf, bbl/ft, h |
| 4 Method and version | `m373.volumetric_method` v1: G = ρ/144, ΔV = Pw·C/G, hold SICP+Ps+k·Pw; migration (dP/dt)/G |
| 5 Source / reference | `m373.volumetric_method`: IWCF / IADC volumetric method; gradient = density / 144 |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m373_volumetric_method`, `test_m387_*`, `test_m388_*` |
| 12 Mutation | **WCV-* 5** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (**TRAINING AID**)** |
| 16 Limitations, owner gates, M601–M700 changes | stops at a declared casing limit; single bubble, constant capacity, no gas law; lubricate-and-bleed NOT IMPLEMENTED; P11 — no M601–M700 change |

### 33. Fishing / stuck pipe

| Field | Value |
|---|---|
| 1 Domain | Fishing / stuck pipe |
| 2 Entry point | W13 stuck pipe, `core/engineering/engines/fishing.py` |
| 3 Inputs and units | in, ft, lbf, ppg |
| 4 Method and version | legacy chart approximations |
| 5 Source / reference | `engine.fishing`: Hooke's law stretch over pipe area (legacy chart approximations); `fishing.free_point`: Standard stretch formula (Hooke's law, pipe area) |
| 6 Licence | own code; own code (product licence) |
| 7 Persistence | W13 contract |
| 8 Provenance | contract |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m270_*`, `test_w13_fishing_result_ui` |
| 12 Mutation | FI-*; benchmarks M412 F1–F5 |
| 13 Benchmarks / independent values | M412 F1–F5 fishing benchmark table (reproduced exactly; `test_m412_*`) |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 34. W13 calculator classifications

| Field | Value |
|---|---|
| 1 Domain | W13 calculator classifications |
| 2 Entry point | W13 |
| 3 Inputs and units | – |
| 4 Method and version | M107/M125 |
| 5 Source / reference | the 28 `w13.*` catalogue entries (incl. 4 `w13.unsupported.*`), one by one in `DRILLMASTER_METHOD_REGISTRY_M700.md` |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | – |
| 8 Provenance | contract |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m125_*` |
| 12 Mutation | m83_m96 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 35. Executive dashboard KPIs

| Field | Value |
|---|---|
| 1 Domain | Executive dashboard KPIs |
| 2 Entry point | `tabs/home_tab.py`, `tabs/dashboard_widgets.py` |
| 3 Inputs and units | per KPI |
| 4 Method and version | M53; M285 seven-field specs |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | derived |
| 8 Provenance | source, as-of |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m53_*`, `test_m285_*` |
| 12 Mutation | m53_m56, KP-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 36. Operational analysis KPIs, NPT (M374)

| Field | Value |
|---|---|
| 1 Domain | Operational analysis KPIs, NPT (M374) |
| 2 Entry point | `tabs/w12_Analysis.py`, `core/analysis_evidence.py` |
| 3 Inputs and units | h |
| 4 Method and version | M91/M104; **M374** structured KPI specs with tooltips |
| 5 Source / reference | `analysis.operational`: Arithmetic over stored reports (footage, time-weighted ROP, NPT, bit runs, cost); `analysis.time_log_summary`: Arithmetic over recorded durations and NPT flags |
| 6 Licence | own code (product licence) |
| 7 Persistence | derived |
| 8 Provenance | evidence records |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m48_*`, `test_m374_w12_kpi_specs`, `test_m375_*` |
| 12 Mutation | m48, KPI-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | – — no M601–M700 change |

### 37. Calculation workbench: clone, archive, restore, D87 identity (M365)

| Field | Value |
|---|---|
| 1 Domain | Calculation workbench: clone, archive, restore, D87 identity (M365) |
| 2 Entry point | `tabs/calculation_history_tab.py`, `core/calculation_workbench.py`, `core/record_identity.py` |
| 3 Inputs and units | – |
| 4 Method and version | M286; M303–M306; **M365** `D87fp1` fingerprint |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB (+ archive marks) |
| 8 Provenance | clone link; VERIFIED / SOURCE_REPLACED / TIMESTAMP_ONLY |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m286_*`, `test_m303_m306_*`, `test_m365_d87_identity` |
| 12 Mutation | **ID-* 8**, m261_m290 (WB) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | legacy clones stay TIMESTAMP_ONLY — **M676–M678:** the History tab sweep button now re-checks EVERY record (paged `sweep_all`), and an "Export sweep…" button writes CSV / HTML with the coverage statement first. |

### 38. Calculation history replay (M328 + M361–M400 adapters)

| Field | Value |
|---|---|
| 1 Domain | Calculation history replay (M328 + M361–M400 adapters) |
| 2 Entry point | `core/history_replay.py` |
| 3 Inputs and units | per-unit tolerances (M388) |
| 4 Method and version | MATCH / DIFFERENT / NOT_REPRODUCIBLE / UNREADABLE |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | – |
| 8 Provenance | inputs SHA-256 checks |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m323_m328_*`, the M366/M368/M371/M372/M373 replay tests, `test_m388_units_contract`, **(M461–M520)** `test_m475_drilloff_robust`, `test_m488_integration_consistency` (every catalogued case service has an adapter with its version) |
| 12 Mutation | m321_m360, HW/SPD/CAL/MDO/WCV, HR-robust-adapter-missing |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | repeatability tolerances, not engineering acceptance **M521–M600:** M571 read-only per-well integrity sweep (History tab › "Re-check all records of this well"; ISOLATION_BREACH refusal; `test_m571_integrity_sweep`; IS-* 6/6). — **M676–M678 (finding F-2 fixed):** `integrity_sweep` gained offset paging, `sweep_all`, per-source coverage, CHANGED_DURING_SWEEP, a plain coverage statement and manual export. The 500 cap remains the page size of `sweep`; `sweep_all` stops at `max_records` = 100 000 and says so. Tests `test_m675_*`; mutants SW-* 5/5. |

### 39. Report Center, export; EOWR source-data sections (M461–M520)

| Field | Value |
|---|---|
| 1 Domain | Report Center, export; EOWR source-data sections **(M461–M520)** |
| 2 Entry point | `tabs/w11_Export.py` (period controls), `core/report_engine.py`, `core/eowr_sections.py`, `core/report_provenance.py` |
| 3 Inputs and units | – |
| 4 Method and version | M110; **M464–M466** EOWR sections 12–17 (bit records, BHA, 24 h and morning time logs, material requests, equipment logs) rendered from source rows with Source ids, chronology, NOT_RECORDED / NOT_RENDERED / QUERY_FAILED, period filter; manifest v3 |
| 5 Source / reference | `engine.bit_performance`: Arithmetic roll-up of recorded bit data; `directional.minimum_curvature`: Minimum curvature (canonical TrajectoryCalculator); independent goldens in tests; `analysis.cost_per_currency`: Arithmetic over recorded planned/actual cost; `analysis.time_log_summary`: Arithmetic over recorded durations and NPT flags |
| 6 Licence | own code (product licence) |
| 7 Persistence | files (HTML, Excel sheets) |
| 8 Provenance | provenance block; per-row source ids |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m110_*`, `test_m320d_report_sections`, `test_m464_eowr_source_sections`, `test_m467_eowr_mainwindow_journey` |
| 12 Mutation | m101_m120, ES/RE/RS/RP/W11-* (21) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m467_eowr_mainwindow_journey` |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | no byte-identical claim for timestamped output; source data only (nothing inferred); benchmark M468 (60 days) on synthetic data **M521–M600:** M551–M555 EOWR consistency check R1–R8, read-only, reported in the package (`core/eowr_consistency.py`, `test_m551_*`, `test_m555_*`; U5 12/12). — **M675:** EOWR analyzer E-1 (a negative duration hid a > 24 h day; now a contradiction) and E-2 (a failed daily-report / survey source now NOT_ASSESSED, was INSUFFICIENT_DATA). **M681:** plan / EOWR provenance lists the W14 v2 operational programs (approved revision, superseded state; "not a signature"). |

### 40. End-of-well package

| Field | Value |
|---|---|
| 1 Domain | End-of-well package |
| 2 Entry point | `tabs/well_package_panel.py` |
| 3 Inputs and units | – |
| 4 Method and version | M135; M320 section manifest (**v3**, M465: the six former NOT_RENDERED sections are rendered) |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | files |
| 8 Provenance | manifest |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_d59_*`, `test_m320d_report_sections` |
| 12 Mutation | m121_m140, RS-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | – — **M673:** the well package adds W14 v2 program heads with their workflow approval, revision and content hash; the legacy-procedure row is unchanged (still true for legacy procedures). |

### 41. Offline document intelligence; citation navigation (M461–M520)

| Field | Value |
|---|---|
| 1 Domain | Offline document intelligence; citation navigation **(M461–M520)** |
| 2 Entry point | `tabs/knowledge_assistant.py`, `tabs/documents_tab.py` (Library › "Open citation file…"), `core/citation_passage.py` |
| 3 Inputs and units | – |
| 4 Method and version | keyword retrieval, exact citations; M320/M334 citation records; **M469–M471** strict bounded reader (published schema `citation_record_v1.schema.json`), per-entry UNREADABLE / IDENTITY_MISMATCH, passage opening from the Documents tab |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB index |
| 8 Provenance | citations; page SHA-256 |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m49_*` … `test_m52_*`, `test_m334_*`, `test_m469_citation_passage_service`, `test_m472_citation_mainwindow_journey` |
| 12 Mutation | m49–m52, CR/KA-*, CP/DT/KA-* (14) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m472_citation_mainwindow_journey` |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | identity by file name only (no content-hash v2); structural checks, not semantic verification; P4, P5, P7 **M521–M600:** citation record v2 (M546–M550: passage SHA-256 copied only on EXACT verification; v1 still read; `test_m546_*`, `test_m550_*`; U4 11/11). The assistant still writes v1 (owner item). — **M679:** the Knowledge Assistant still WRITES citation v1 (pinned by a test); v2 now refuses a NOT_VERIFIED entry carrying a document hash (C-1). **M680:** answer-level evidence-quality summary (OCR, unreviewed, single document, conflicts, partial term match) shown in the diagnostics; descriptive only, not semantic verification. |

### 42. Units and constants (M388)

| Field | Value |
|---|---|
| 1 Domain | Units and constants (M388) |
| 2 Entry point | `core/unit_manager.py`, `docs/engineering/constant_inventory.json` |
| 3 Inputs and units | – |
| 4 Method and version | M113 inventory; P8 divisor kept; M388 replay-unit contract |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | – |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | inventory gate, `test_m113_*`, `test_m192_*`, `test_m388_units_contract` |
| 12 Mutation | m141_m170 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | P8 — no M601–M700 change |

### 43. Security, authorization, audit, privacy

| Field | Value |
|---|---|
| 1 Domain | Security, authorization, audit, privacy |
| 2 Entry point | `core/authorization.py`, `tools/privacy/privacy_check.py` |
| 3 Inputs and units | – |
| 4 Method and version | M121–M140 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | audit log |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | SEC tests, `test_privacy_check` |
| 12 Mutation | m121_m140 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | encryption at rest NOT PROVIDED; P13–P16 **M521–M600:** sweep HTML escaped; WITSML password masked and never stored (M566 / M574). — **M655–M664:** WITSML pilot hardening (no redirects, TLS verification, UTF-16 DOCTYPE entity refused, depth / namespace / size limits, SSRF literals refused, no password in DB / payload / logs / errors). **Open:** no DNS-rebinding defence (a host name that resolves to a private address after the check is not re-checked). |

### 44. Dependency licence and vulnerability audit (M386)

| Field | Value |
|---|---|
| 1 Domain | Dependency licence and vulnerability audit (M386) |
| 2 Entry point | `tools/quality/dependency_audit.py`, **`tools/quality/vuln_audit_m386.py`** |
| 3 Inputs and units | lock pins |
| 4 Method and version | M112 licence audit; M386 PyPI/OSV advisory check (NOT CHECKED is never clean) |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | `docs/engineering/dependency_audit.json`, M386 evidence JSON |
| 8 Provenance | lock + advisory ids |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m112_*`, `test_m137_*`, **`test_m386_vuln_audit`** |
| 12 Mutation | – |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — NOT UI-INTEGRATED (developer tooling)** |
| 16 Limitations, owner gates, M601–M700 changes | pillow raised 12.3.0 → 13.0.0 for 58 published advisories; PySide pins untouched (P2 / M378) — no M601–M700 change |

### 45. Migrations, backup, restore

| Field | Value |
|---|---|
| 1 Domain | Migrations, backup, restore |
| 2 Entry point | `core/db_maintenance.py` |
| 3 Inputs and units | – |
| 4 Method and version | additive migrations |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m204_*` |
| 12 Mutation | m201_m230 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | P17 — **M687:** a pre-M665 database (schema 6, no program table) opens with the current code: legacy rows byte-identical, schema version stays 6, `procedure_program_revisions` + 4 guards created, idempotent (`test_m687_db_backcompat`). |

### 46. Tubular reference import

| Field | Value |
|---|---|
| 1 Domain | Tubular reference import |
| 2 Entry point | `core/engineering/tubular_import.py` |
| 3 Inputs and units | in, ppf |
| 4 Method and version | M181/M220 |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | import provenance |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m181_*`, `test_m220_*` |
| 12 Mutation | m201_m230 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | ****BLOCKED BY LICENSE OR DATA RIGHTS** (no shipped dataset); import implemented** |
| 16 Limitations, owner gates, M601–M700 changes | P18 — no M601–M700 change |

### 47. Planning, procedures, cost, safety, services, logistics

| Field | Value |
|---|---|
| 1 Domain | Planning, procedures, cost, safety, services, logistics |
| 2 Entry point | `w5`, `w7`, `w8`, `w9`, `w10`, `w14`, `w16` |
| 3 Inputs and units | – |
| 4 Method and version | – |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB |
| 8 Provenance | – |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | per-tab tests, journeys |
| 12 Mutation | m171_m200 |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m672_w14_program_journey.py` (MainWindow → W14 program dialog → workflow → PDF), `test_m684_cross_module_journey.py`; legacy procedures via the per-tab tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | P9 currency — **M665–M674:** the legacy W14 procedures are kept; their typed "Approved" status is now labelled "(typed)" and the tooltip says it is NOT a workflow approval. The revisioned program is the new row 58. |

### 48. Reliability, CI and release tooling (M377), Windows installer

| Field | Value |
|---|---|
| 1 Domain | Reliability, CI and release tooling (M377), Windows installer |
| 2 Entry point | `tools/quality/*`, **`tools/quality/ci_run_states.py`**, **`tools/quality/run_suite_sharded.py`** (M407 exact outcomes, M409 durations / `suite_profile_m409.py`), `mutant_audit_m411.py`, `traceability_ledger_m403.py`, `.github/workflows/*` |
| 3 Inputs and units | – |
| 4 Method and version | M264/M267/M309; M377 states SUCCESS / SUPERSEDED / TIMEOUT / FAILURE / IN_PROGRESS |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | – |
| 8 Provenance | per-SHA CI |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m377_ci_run_states`, `test_m309_*`, `test_windows_release_gate_contract` |
| 12 Mutation | CRS-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — NOT UI-INTEGRATED (developer tooling); installer IMPLEMENTED — PARTIALLY QUALIFIED** |
| 16 Limitations, owner gates, M601–M700 changes | signing **BLOCKED BY OWNER DECISION** (P16); field acceptance P17; D88 **active risk**: `e9244e8` 3.12 attempt 1 TIMEOUT, re-run 56m19s; `f7075a0` 3.13 TIMEOUT; `46c471c` 3.13 attempt 1 TIMEOUT, re-run 42m48s (no code regression found, `m494_python313_ci_investigation.md`); the 3.12 CI leg runs 55–60+ min against a 60 min limit (D88, timeout not raised) **M521–M600:** `tools/quality/m561_ci_ledger.py` CI reliability ledger (BL-M408 0 recurrences / 658 passing legs; D88 3.12 6/28 timeouts since 2026-11-15). — **M689:** CI ledger since M601 — 11 source runs, 0 `test_m129` recurrences (BL-M408 OPEN, owner sets N). D88: source legs took 45.5–54.5 min of the 60 min timeout at M600; D88 stays an active risk; no workflow, timeout, matrix or coverage change. |

### 49. Herschel-Bulkley annulus friction loss, R-HYD-2 slot model (M415 / M416)

| Field | Value |
|---|---|
| 1 Domain | Herschel-Bulkley annulus friction loss, R-HYD-2 slot model (M415 / M416) |
| 2 Entry point | W13 hydraulics toolbar › **"🧮 HB Annulus (R-HYD-2)"** (`dialogs/engineering_service_dialog.py`), `core/hydraulics_hb_slot.py` |
| 3 Inputs and units | in, ft, gpm, ppg, lbf/100 ft², lbf·sⁿ/100 ft² |
| 4 Method and version | `m416.hb_slot_annulus` v1: exact laminar HB slot, Re_G = 12ρV²/τw, published transition bands with linear blend, Colebrook on Dh |
| 5 Source / reference | `m416.hb_slot_annulus`: Founargiotakis et al. 2008 slot solution and transition band; Erge et al. 2015 band (declared, NOT VERIFIED - primary paper unresolved, M541); Colebrook (Darcy = 4 x Fanning) |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs SHA-256; generic replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m415_m427_engineering_services`, `test_m387_*`, `test_m388_*`, `test_m376_qt_lifecycle` |
| 12 Mutation | **HB-* 11** |
| 13 Benchmarks / independent values | M416 slot vs M538 exact in the narrow range (M692 R-3, rel 1.5e-4 at κ 0.9) |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | κ = Di/Do ≥ 0.3 only (slot error −2.25 % at 0.3); concentric, no rotation, no tool joints; τ0, K, n declared (no fit, E1c DISABLED); benchmarks R1–R8; **(M461–M520, M482)** `erge-2015` reported **NOT VERIFIED** against the primary paper in results, summaries and case notes (numbers unchanged) — no M601–M700 change |

### 50. Surge / swab, quasi-steady closed-end string (M419 / M420)

| Field | Value |
|---|---|
| 1 Domain | Surge / swab, quasi-steady closed-end string (M419 / M420) |
| 2 Entry point | W13 hydraulics toolbar › **"📉 Surge/Swab HB (closed-end)"**, `core/surge_swab.py` |
| 3 Inputs and units | ft/min, in, ft, ppg, rheology as row 49 |
| 4 Method and version | `m420.surge_swab` v1: Burkhardt V_f + K_c·v_p (K_c declared) on the row-49 slot loss; EMW with 12/231 psi/ft per ppg |
| 5 Source / reference | `m420.surge_swab`: Burkhardt (1961) effective velocity V + K_c v_p with a declared clinging constant; R-HYD-2 HB slot loss |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs + sections SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m415_m427_engineering_services` |
| 12 Mutation | **SS-* 5** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | open-ended string NOT IMPLEMENTED; no transient / inertia; partial sum is never a total; legacy W13 surge dialog unchanged and separate (`BL-SS-CONSOLIDATE`, owner package M484); benchmarks SS1, SS2; **(M461–M520)** Erge NOT VERIFIED note; open-ended string still blocked (M479, no validation source) — **M617:** the open-ended string is now a SEPARATE method (row 56); M420 (closed-end) is unchanged. |

### 51. Drill-off test, fitted two-segment line (M423 / M424)

| Field | Value |
|---|---|
| 1 Domain | Drill-off test, fitted two-segment line (M423 / M424) |
| 2 Entry point | W13 bit page › **"📐 Drill-off fitted line…"**, `core/drilloff_fitted.py` |
| 3 Inputs and units | klbf, rpm, ft/h |
| 4 Method and version | `m423.drilloff_fitted` v1: continuous hinge least squares, founder when b + c < r·b (r declared), leave-one-out outlier flags |
| 5 Source / reference | `m423.drilloff_fitted`: Continuous hinge least squares (ROP = a + bW + c max(W - W*, 0)); founder rule as declared |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs + steps SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m415_m427_engineering_services` |
| 12 Mutation | **DF-* 5** |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | least squares is not robust (gross outlier near the knee captures the break — tested); surface WOB only; ≥ 5 steps; benchmarks DF1, DF2; **(M461–M520)** unchanged — robust alternative is row 53 — no M601–M700 change |

### 52. Bit dull grade, IADC record and trend (M427)

| Field | Value |
|---|---|
| 1 Domain | Bit dull grade, IADC record and trend (M427) |
| 2 Entry point | W13 bit page › **"🦷 Bit dull grade (IADC)…"**, `core/bit_dull_grade.py` |
| 3 Inputs and units | IADC codes; m |
| 4 Method and version | `m427.bit_dull_grade` v1: I-O-D-L-B-G-O-R validated against the stored IADC code set with bit-type gating; trend by depth out |
| 5 Source / reference | `m427.bit_dull_grade`: IADC dull grading system (roller-cone 1987; fixed-cutter IADC/SPE 23939, 1992) code set |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m415_m427_engineering_services` |
| 12 Mutation | **DG-* 4**, DLG-* |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC (record only)** |
| 16 Limitations, owner gates, M601–M700 changes | no wear / remaining-life prediction (N-10); no inference from DDR rows — no M601–M700 change |

### 53. Drill-off test, robust L1 two-segment line (M461–M520, M475–M478)

| Field | Value |
|---|---|
| 1 Domain | Drill-off test, robust L1 two-segment line **(M461–M520, M475–M478)** |
| 2 Entry point | W13 bit page › **"🛡 Drill-off robust (L1) line…"** (`dialogs/engineering_service_dialog.py`), `core/drilloff_robust.py` |
| 3 Inputs and units | klbf, rpm, ft/h; WOB basis surface / downhole (declared) |
| 4 Method and version | `m475.drilloff_robust` v1: continuous hinge by least absolute deviations (exact vertex search), founder rule as M423, flags at 3 × 1.4826 MAD |
| 5 Source / reference | `m475.drilloff_robust`: Continuous hinge by least absolute deviations (exact vertex search; Bloomfield & Steiger 1983); founder rule as declared |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case |
| 8 Provenance | inputs + steps + WOB basis SHA-256; replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m475_drilloff_robust`, `test_m488_integration_consistency` |
| 12 Mutation | **DR-* 13** |
| 13 Benchmarks / independent values | M478 robust drill-off benchmark 9/9; M559 diagnostics 14/14 |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | 6–30 steps; L1 optimum may be non-unique; not robust to WOB errors; WOB basis never converted (no downhole derivation); not a validated downhole method; benchmark M478 (9 cases) **M521–M600:** M556 audit found no defect; diagnostics (leave-one-out breakpoint stability, wording) in `core/drilloff_diagnostics.py`, `test_m556_*`, benchmark m559 14/14, DD 8/8. — no M601–M700 change |

### 54. Herschel-Bulkley concentric annulus, exact laminar slot-free solution (M521–M600, M536–M540)

| Field | Value |
|---|---|
| 1 Domain | Herschel-Bulkley concentric annulus, exact laminar slot-free solution **(M521–M600, M536–M540)** |
| 2 Entry point | W13 hydraulics toolbar › **"🧮 HB Annulus exact (laminar)"**, `core/hydraulics_hb_annulus_exact.py` |
| 3 Inputs and units | in, ft, gpm, ppg, lbf/100ft², lbf·sⁿ/100ft² |
| 4 Method and version | `m538.hb_annulus_exact` v1: exact concentric plug-region solution, all κ; laminar only |
| 5 Source / reference | `m538.hb_annulus_exact`: Momentum balance tau = (G Ro / 2)(x - lambda^2 / x) with HB plug edges, solved exactly (Fredrickson & Bird 1958; Hanks 1979, method references); laminar check Founargiotakis et al. 2008 Re1 |
| 6 Licence | own code (product licence) |
| 7 Persistence | DB case |
| 8 Provenance | inputs SHA-256, method id / version |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m538_*`, `test_m540_*`, benchmark m538 14/14 (Newtonian vs Lamb ≤ 2e-15; M416 agreement κ ≥ 0.3) |
| 12 Mutation | m521_m600 (20) |
| 13 Benchmarks / independent values | M538 benchmark 14/14 (Lamb Newtonian, Bingham closed form, M416 narrow-gap); M692 R-1/R-3/R-4 |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | concentric only, no rotation, no eccentricity (M479–M481 BLOCKED by sources); turbulent NOT ASSESSED; P12 — **M627:** the eccentric annulus is now a SEPARATE method (row 57); M538 is unchanged. Pipe rotation (M637) BLOCKED BY LICENSE OR DATA RIGHTS. |

### 55. WITSML 1.4.1.1 trajectory, read-only pilot (M521–M600, M566–M570)

| Field | Value |
|---|---|
| 1 Domain | WITSML 1.4.1.1 trajectory, read-only pilot **(M521–M600, M566–M570)** |
| 2 Entry point | Survey revision panel › **"WITSML import…"** (`dialogs/witsml_import_dialog.py`), `core/witsml_pilot.py` |
| 3 Inputs and units | store URL, credentials (session only); MD / incl / azi with declared units |
| 4 Method and version | `GetFromStore` only, paged, retries; review gate, declared azimuth reference and datum |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB survey revision |
| 8 Provenance | `witsml://host` + well / wellbore / trajectory uids + SHA-256 |
| 9 Missing-data behaviour | not separately catalogued for this domain (see its tests) |
| 10 Replay | not a replayable stored calculation (or not recorded) |
| 11 Tests | `test_m566_witsml_pilot` (20), `test_m570_witsml_mainwindow_journey`, synthetic mock store |
| 12 Mutation | m521_m600 (15) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m570_witsml_mainwindow_journey` |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (pilot, SYNTHETIC store only)** |
| 16 Limitations, owner gates, M601–M700 changes | no real store tested; no write, no logs / real time; HTTPS or loopback only; P10, P17, Energistics licence review — **M655–M664:** hardened (see row 43); adversarial mock store and UI journey; stays a pilot — no real store contacted. Open: DNS rebinding, no XSD validation. |

### 56. Surge / swab, open-ended string, steady laminar HB (M617–M626)

| Field | Value |
|---|---|
| 1 Domain | Surge / swab, open-ended string, steady laminar HB (M617–M626) |
| 2 Entry point | W13 hydraulics toolbar › **"📉 Surge/Swab HB (open-end)"** (`dialogs/engineering_service_dialog.py`), `core/surge_swab_open_end.py` |
| 3 Inputs and units | ft/min, in (hole, pipe OD, pipe ID), ft, ppg, HB τ0 / K / n; declared laminar limit |
| 4 Method and version | `m617.surge_swab_open_end` v1 (M617 open-ended steady laminar surge/swab, HB, concentric) |
| 5 Source / reference | `m617.surge_swab_open_end`: He et al. 2016 (J. Pet. Sci. Eng. 145:464, DOI 10.1016/j.petrol.2016.05.039) Eqs 1-10, re-derived in a fixed frame: equal gradient in bore and annulus, HB moving-wall annulus and bore, mass balance; laminar check He Eqs 13-16 against a declared limit |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case (immutable) |
| 8 Provenance | inputs SHA-256, method id / version, replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m617_open_end_surge`, `test_m692_cross_engine_consistency` |
| 12 Mutation | OE-* 14/14 (mutation_m601_m700) |
| 13 Benchmarks / independent values | `tools/quality/benchmark_m617_open_end_surge.py` 10/10 (Newtonian closed form ≤ 1.5e-13; brute-force HB); M692 R-4/R-5 |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | one uniform concentric section; free bore; laminar only; no eccentricity, rotation, transients; analytical limits only; M420 unchanged — **NEW in M617–M626** |

### 57. Herschel-Bulkley eccentric annulus, laminar, numerical (M627–M636)

| Field | Value |
|---|---|
| 1 Domain | Herschel-Bulkley eccentric annulus, laminar, numerical (M627–M636) |
| 2 Entry point | W13 hydraulics toolbar button (`dialogs/engineering_service_dialog.py`), `core/hydraulics_hb_eccentric.py` |
| 3 Inputs and units | in, ft, gpm, ppg, HB τ0 / K / n, eccentricity E (0.01–0.95) |
| 4 Method and version | `m627.hb_annulus_eccentric` v1 (bipolar finite volumes, Papanastasiou-regularised HB, Richardson estimate) |
| 5 Source / reference | `m627.hb_annulus_eccentric`: Generalised-Newtonian momentum balance in bipolar coordinates, finite volumes, Papanastasiou-regularised HB, Richardson error estimate; Krishna et al. 2025 reproduced and NOT adopted (M609) |
| 6 Licence | own code (product licence) |
| 7 Persistence | calculation case (immutable) |
| 8 Provenance | inputs SHA-256, method id / version, replay adapter |
| 9 Missing-data behaviour | a missing input stays missing: the service reports NOT ASSESSED / refuses (M361+ rule, tested) |
| 10 Replay | yes — stored record re-checked by `calculation_history.recalculate_entry` / integrity sweep |
| 11 Tests | `test_m627_hb_eccentric`, `test_m692_cross_engine_consistency` |
| 12 Mutation | EC-* 15/15 (mutation_m601_m700) |
| 13 Benchmarks / independent values | `tools/quality/benchmark_m627_hb_eccentric.py` 11/11 (Piercy-Hooper-Winny 1933 Newtonian series, lubrication integral, Richardson order); M692 R-1/R-2 |
| 14 UI journey | no dedicated MainWindow journey recorded; per-tab / service tests |
| 15 State | **IMPLEMENTED — PARTIALLY QUALIFIED (SCREENING)** |
| 16 Limitations, owner gates, M601–M700 changes | laminar only; 0.2 ≤ κ ≤ 0.9, 0.2 ≤ n ≤ 1, Bn ≤ 30; stationary pipe; yield surface regularised; no measured data; M416 / M538 unchanged; rotation BLOCKED (M637) — **NEW in M627–M636** |

### 58. Operational program builder, W14 v2 revisioned program (M665–M674)

| Field | Value |
|---|---|
| 1 Domain | Operational program builder, W14 v2 revisioned program (M665–M674) |
| 2 Entry point | Procedures tab › **"Revisioned program (v2)…"** (`w14ProgramButton`) → `dialogs/procedure_program_dialog.py`; `core/procedure_program.py` |
| 3 Inputs and units | structured steps (phase, activity, responsible, hold point, caution), checklist, HSE notes; calculation-case references of the same well |
| 4 Method and version | schema `w14.program/1`; `w14.procedure_program` v1 (not a catalogue calculation method) |
| 5 Source / reference | no catalogue method entry (workflow, data or tooling domain) |
| 6 Licence | own code unless stated; third-party dependency licences in row 44 |
| 7 Persistence | DB `procedure_program_revisions` (insert-only; 4 storage guards; policy write=NOBODY) |
| 8 Provenance | canonical-JSON SHA-256 per revision; actor name; parent revision; source-template SHA |
| 9 Missing-data behaviour | missing optional text stays empty; an unresolved legacy number or a STALE / MISSING / FOREIGN reference BLOCKS submission |
| 10 Replay | not a calculation; each calculation reference is re-evaluated against the stored case (CURRENT / STALE / ALTERED / MISSING / FOREIGN_WELL) |
| 11 Tests | `test_m665_w14_program` (27), `test_m672_w14_program_journey`, `test_m684_cross_module_journey`, `test_m687_db_backcompat` |
| 12 Mutation | W14-* 11/11 (mutation_m601_m700) |
| 13 Benchmarks / independent values | none recorded beyond the tests |
| 14 UI journey | `test_m672_w14_program_journey`, `test_m684_cross_module_journey` |
| 15 State | **IMPLEMENTED AND QUALIFIED — SYNTHETIC** |
| 16 Limitations, owner gates, M601–M700 changes | "Approved" is a DrillMaster workflow state (four eyes, typed phrase, named active user), NOT a signature (P16), not field acceptance; 6 built-in templates unchanged and classified LEGACY — NEEDS ENGINEERING REVIEW (19 number flags) — **NEW in M665–M674** |

## Counts

| State | Domains |
|---|---|
| IMPLEMENTED AND QUALIFIED — SYNTHETIC | 1, 3, 4, 5, 6, 18, 27, 34, 37, 38, 40, 45, 52, 58 (14) |
| IMPLEMENTED — PARTIALLY QUALIFIED (incl. SCREENING / WORKSHEET / TRAINING AID / pilot) | 2, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21, 22, 23, 24, 25, 26, 28, 29, 30, 31, 32, 33, 35, 36, 39, 41, 42, 43, 47, 49, 50, 51, 53, 54, 55, 56, 57 (41) |
| IMPLEMENTED — NOT UI-INTEGRATED | 44, 48 (2) |
| BLOCKED BY LICENSE OR DATA RIGHTS | 46 (1) |
| **Total** | **58** |

Owner-gated parts inside other domains:
* ISCWSA (13, P19);
* PySide pin (2, P2);
* signing (48, 58, P16);
* tubular data (20, 46, P18);
* casing method set (20, 21, P12);
* kill-sheet operational use (30–32, P11);
* datum / CRS (9, P10).

None of P1–P19 is approved, and `OWNER_APPROVALS` is empty.

## Open items recorded at M700 (not closed here)

| Id | Item | Domain | State |
|---|---|---|---|
| O-1 | **WITSML DNS rebinding:** a store host name is checked when the URL is validated. A name that later resolves to a private or loopback address is not re-checked at connect time. Only literal IPs are refused. | 43, 55 | OPEN — gap recorded; the pilot contacts no real store |
| O-2 | WITSML responses are not XSD-validated (structural checks only). | 55 | OPEN |
| O-3 | **EP-1** (Erge citation wording in `UNVERIFIED_CRITERIA["erge-2015"]`; numbers and replay unchanged) | 49 | **OWNER-PENDING** |
| O-4 | **EP-3** (lawful full text of Erge SPE 167950-PA / JPSE 128 to verify eqs. 17–18 against M416) | 49 | **OWNER-PENDING** (licence / P-gate) |
| O-5 | U-1: W13 stylesheets fix font sizes in px, so W13 text does not follow the application font scale (M686) | 2, 34 | OPEN (accessibility) |
| O-6 | D88: CI source legs reach the 60 min timeout (3.12-coverage TIMEOUT at `3026cc7`, run `46254620840`) | 48 | ACTIVE RISK |
| O-7 | BL-M408 (`test_m129`): 0 recurrences, criterion N not set | 48 | OPEN (owner sets N) |
| O-8 | Calc History panel minimum width 2076 px at 1.8× font exceeds a 1920 px screen (Linux metrics; budget not raised) | 37 | OPEN |

## PLANNED ENGINEERING CAPABILITIES — NOT YET IMPLEMENTED (M393, updated M700)

Each item below is **NOT IMPLEMENTED** unless it is struck through and replaced by a pointer to a domain. Nothing in
the product computes an open item. The roadmap (`DRILLMASTER_ENGINEERING_ROADMAP_M700.md`) gives the order and the
gates.

| Id | Capability | Why not yet | Gate |
|---|---|---|---|
| N-1 | ISCWSA error models and separation factor | owner decision on the welleng / ISCWSA source | P19 |
| N-2 | Stiff-string torque and drag | method work; the LGPL reference cannot be adopted | P3 |
| N-3 | ~~HB slot annulus~~ (M416, domain 49); ~~exact concentric~~ (M538, 54); ~~eccentric laminar~~ (**M627, 57**). Remaining: **pipe rotation** (BLOCKED BY LICENSE OR DATA RIGHTS, M637) and turbulent HB | sources and data rights | – |
| N-4 | Wellbore temperature model | pwptemp is LGPL | P3 |
| N-5 | Triaxial casing envelope with connection ratings and casing buckling | method set and rating data | P12, P18 |
| N-6 | ~~Surge and swab, closed end~~ (M420, 50); ~~open-ended steady laminar~~ (**M617, 56**). Remaining: transient surge (N-13) and eccentric / rotating surge | method work | – |
| N-7 | Lubricate-and-bleed and bullheading worksheets | not started; TRAINING AID scope | P11 |
| N-8 | Gas-law kick migration (expansion, z-factor) | not started | P11 |
| N-9 | **Geodetic CRS / projection conversion and any inferred datum or azimuth correction.** Declared azimuth (declination / grid convergence) and vertical datum shifts with a stated source ARE implemented (domain 9, F-3) | owner decision | P10 |
| N-10 | Bit wear / dull-grade prediction (the dull-grade **record** is domain 52) | no validated method or dataset with data rights | – |
| N-11 | Real-time WITSML (logs, real time, write) and real-store acceptance. The read-only trajectory pilot is domain 55, hardened in M655 | owner trial with a real store; licence review; O-1 | P17 |
| N-12 | Encryption at rest | NOT PROVIDED | P13 |
| N-13 | Transient surge / swab (fluid inertia, compressibility, pressure waves) | no validated method or data | – |
| N-14 | Validated downhole drill-off | no validation dataset with rights | data rights |
| N-15 | ~~Eccentric-annulus HB losses~~ — laminar implemented in **M627 (57)**; remaining: measured-data validation, turbulent eccentric | data | – |
| N-16 | Pipe rotation effect on annular losses (M637–M646) | BLOCKED BY LICENSE OR DATA RIGHTS: the full equations and data of the candidate sources were not lawfully readable; snippets and abstracts are not implemented | licence / data |
| N-17 | W14 program signatures and electronic approval records | signing is an owner decision | P16 |
