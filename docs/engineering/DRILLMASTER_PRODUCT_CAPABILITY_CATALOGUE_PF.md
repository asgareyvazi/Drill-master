# DrillMaster product capability catalogue — Product-First transformation (PF)

**Product label: PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.**
Branch `arena/72010272-drill-master`. Covers the whole product from M1 to the end of the Product-First
transformation (PF). It is organised by **product capability area**, the way an engineer meets the product in the
GUI. It is not organised by mission.

- **Detail per domain** (16 fields, M1–M700) stays in `DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M700.md`.
  The **"M700 §n"** references below point to its domains.
- **Per-method rows** (71 catalogue methods, none owner-approved) are in `DRILLMASTER_METHOD_REGISTRY_M700.md`.
  That file is regenerated from `core/method_catalogue.py`.
- **Current whole-product status and verification boundary** are in `DRILLMASTER_MASTER_CAPABILITY_STATUS_EN.md` and
  `DRILLMASTER_MASTER_CAPABILITY_STATUS_FA.md`. The PF delivery report is a historical, at-the-time record; it does
  not override the current workspace implementation or the current master status.
- A file cannot name the commit that contains it; the delivery message records the containing SHA and CI evidence.

## Rules

**State vocabulary (PF).** Ordered from strongest to weakest:

1. `IMPLEMENTED — INTEGRATED`: GUI entry, canonical engine/service, persistence and provenance, replay where it
   applies, and tests through the real UI. Qualified on **synthetic data only**.
2. `IMPLEMENTED — SCREENING`: as 1, but the method is a simplified screening method. It is not for design sign-off.
3. `IMPLEMENTED — WORKSHEET`: as 1, but it is an arithmetic aid. It is not a design approval.
4. `IMPLEMENTED — TRAINING AID`: well control (P11). "TRAINING AID — NOT FOR OPERATIONAL USE".
5. `IMPLEMENTED — PARTIAL`: usable in the GUI, but a part named in field 13 is missing.
6. `IMPLEMENTED — NOT UI-INTEGRATED`: engine or tool only.
7. Blocked states:
   - `BLOCKED — OWNER DECISION`;
   - `BLOCKED — LICENCE / DATA`;
   - `BLOCKED — SOURCE`, where no primary source is available, so nothing is implemented from an abstract.
8. `NOT IMPLEMENTED`.

There is no COMPLETE or FIELD-ACCEPTED state. Nothing has Windows-desktop or field acceptance (P17). Offscreen
Linux and CI runs are not desktop acceptance.

**14 fields per area:**
1 area · 2 GUI entry point · 3 canonical engine / service · 4 method id and version · 5 inputs and units ·
6 result contract and UI states · 7 persistence and provenance · 8 replay and source freshness ·
9 source / licence · 10 independent evidence · 11 real-UI journey · 12 state · 13 limitations, blockers and owner
gates · 14 change in PF.

Field 14 names the PF commit by its first line (the SHAs are in the delivery report). A dash ("–") means that PF
did not change the area.

---

## 1. Application shell, launch, navigation, dead controls
| # | Value |
|---|---|
| 2 | `run.py` → `app.py` (`DrillMasterApp`) → `main_window.py`: 21 top-level tabs, ribbon, hierarchy tree |
| 3 | `main_window.MainWindow`; `tools/dev/launch_probe.py` (launches the real app offscreen and inventories it) |
| 4 | – (workflow) |
| 5 | – |
| 6 | Launch probe: main window shown, tabs, buttons without a handler, modal boxes during navigation |
| 7 | – |
| 8 | – |
| 9 | own code |
| 10 | `tests/test_phase1_launch_probe.py`; at the PF tip the probe reports 21 tabs, 630 buttons, **0 dead controls**, 0 modals during navigation |
| 11 | the probe itself navigates every tab of the real `DrillMasterApp` |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | Offscreen Linux only (headless GL/EGL/dbus/xkb stubs, `tools/dev/headless_qt_stubs.py`, sandbox use only); not Windows-desktop acceptance (P17) |
| 14 | "Phase 1: shared well-context bar above every tab; Daily Report no longer prompts modally on tab open; launch probe" |

## 2. Shared well selection and well context in every tab
| # | Value |
|---|---|
| 2 | Hierarchy tree, dashboard drill-down, per-tab well pickers; the context bar above every tab |
| 3 | `core/selection_manager.py` (one process-wide selection), `ui/well_context_bar.py`, `core/base_tab.py` (`sync_well_picker`) |
| 4 | – |
| 5 | ids |
| 6 | Explicit empty state when no well is selected. Global tabs (Home, Reference) state their scope |
| 7 | – |
| 8 | – |
| 9 | own code |
| 10 | `tests/test_phase1_well_context.py`; `tests/test_well_workspace_p2.py::test_main_window_current_well_follows_every_selection_path` (fails on the pre-fix code) |
| 11 | real MainWindow, offscreen |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | M700 §1 |
| 14 | Context bar (21/21 tabs, was 10/21). Stale pickers fixed (Planning, Equipment, Trajectory showed the previous well). **Defect fixed:** `MainWindow.current_well` did not follow tree/dashboard/picker selection, so Data Quality, Import Review and Well Plan said "Select a well first" |

## 3. Usability at enlarged font
| # | Value |
|---|---|
| 2 | every tab (application font) |
| 3 | `core/ui_scale.py` (px style-sheet fonts rewritten to pt relative to the application font); large-font guard `tools/quality/prepush_guard_m352.py` |
| 4 | – |
| 5 | application point size |
| 6 | – |
| 7 | budgets in `docs/engineering/large_font_budget_m352.json` (lowered only, never raised) |
| 8 | – |
| 9 | own code |
| 10 | `tests/test_phase1_shell_repairs.py`, `tests/test_m686_ui_scale_audit.py`; latest synthetic M686 audit: W13 992 → 1685 px and Calc History 888 → 1466 px at 1.8×; M352 guard passes at the existing 1466 px Calc History budget |
| 11 | measured on real widgets offscreen |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | Linux offscreen/synthetic measurements only; Windows desktop acceptance remains pending under P17. M352 budgets were not raised. |
| 14 | Follow-up R-1 audit: `ui.utils` uses `core.ui_scale`; W13 and Calc History fit the 1920 px reference at 1.8×; current M352 guard passes without a budget increase. Evidence: `docs/mission-reports/m601-m700-evidence/m686_ui_scale_audit_r1_followup.json` |

## 4. Unified well workspace overview
| # | Value |
|---|---|
| 2 | **Well Info › Well workspace** (top of the tab): one row per area, with Open (or double-click) to navigate |
| 3 | `core/well_workspace.py` (read-only service); `tabs/well_workspace_panel.py`; `MainWindow.open_workspace_target` |
| 4 | – (workflow) |
| 5 | selected well id |
| 6 | Per area: OK / ATTENTION / EMPTY, summary, owning screen. Thirteen areas: hole sections, daily reports, survey (ATTENTION when stations are not frozen as a revision), architecture (validation errors), casing & tubulars, BHA / drillstring / bit, drilling fluids & mud reports, formation data, directional plans, stored calculations (with source freshness), data quality, linked documents, **operational programs** (ATTENTION when a program, including an Approved one, references a calculation that is no longer CURRENT) |
| 7 | reads existing records only |
| 8 | uses area 5 for the stored calculations |
| 9 | own code |
| 10 | `tests/test_well_workspace_p2.py`: hand-seeded wells with the expected rows written out; no leakage to another well |
| 11 | real MainWindow: Open → Calc History; Data Quality opens its workspace |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | Read-only overview; calculation freshness scans the newest 2,000 stored results and discloses partial scan scope when more exist. Other rows do not claim to validate the underlying engineering record. |
| 14 | Phase 2 initially shipped 8 areas, then Phase 16 added programs; later workspace work added casing/tubulars, BHA, fluids and formations for 13 areas. The latest implementation supersedes the historical 9-area PF report. |

## 5. Source revisions and result freshness (no silent recalculation)
| # | Value |
|---|---|
| 2 | **Calc History › "Sources" column** (with tooltip), status line, selected-entry status; Well workspace › Stored calculations |
| 3 | `core/source_freshness.py` |
| 4 | – |
| 5 | Survey / architecture revisions named by supported stored results; M130 bit-run cost cases pin DDR drilling-parameter rows; M133 mud evaluations pin the mud-report row, values, well, daily-report and wellbore identity |
| 6 | CURRENT / SOURCE CHANGED / SOURCE MISSING / NOT LINKED. Revision changes name the newer lineage; DDR changes identify the source/run and changed fields without exposing a moved source across wells |
| 7 | read-only |
| 8 | **Never recalculates.** Revision comparisons are well/wellbore scoped. DDR source checks read only the frozen source rows and their ownership / identity; re-running remains an explicit Calc History action that creates a new linked record. |
| 9 | own code |
| 10 | `tests/test_source_freshness_p2.py`; `tests/test_m130_bit_runs.py::test_calc_history_tracks_the_frozen_ddr_bit_run_source_without_recalculation`; `tests/test_m133_mud_engineering.py::test_calc_history_and_program_references_track_mud_ddr_freshness` and `::test_calc_history_sources_column_shows_a_mud_ddr_change_in_the_real_widget` |
| 11 | Calc History tab with a real database (offscreen Qt journey); Workspace and W14 consume the same service |
| 12 | **IMPLEMENTED — INTEGRATED** (survey/architecture revisions, M130 bit-run DDR rows and M133 mud-report rows) |
| 13 | Other DDR-derived methods are not automatically included unless they have a method-specific immutable source snapshot. This is not a universal freshness guarantee for every typed/imported input. The 2,000-result Workspace scan reports its partial scope. |
| 14 | Phase 2 revision freshness extended to M130 / M133 DDR input lineage; W14 references use the same canonical freshness assessment, scoped by source wellbore. No auto-update or recalculation. |

## 6. Well architecture editor
| # | Value |
|---|---|
| 2 | Wellbore Schematic › architecture panel |
| 3 | `core/well_architecture.py`, `core/architecture_diff.py` |
| 4 | M74/M89 (see registry rows `architecture.*`) |
| 5 | depths m, diameters in |
| 6 | validation errors refuse the save; warnings are shown |
| 7 | immutable revisions (`well_architecture_revisions`), SHA-256, parent chain |
| 8 | re-check of validation; revision diff; source freshness for dependent results |
| 9 | own code |
| 10 | M700 §7 |
| 11 | M700 §7 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | R-3 implementation scope in the active branch: float collar and float shoe are first-class typed completion elements; the editor creates standalone depth labels and annotations; PNG/SVG/PDF exports render only a selected SHA-verified immutable revision and carry scope, revision/hash metadata plus an unsigned/not-approval notice; comparison requires two explicitly selected revision IDs and supports non-adjacent pairs. The general schematic export remains an export of the mutable current drawing and is separate from the revision-bound action. |
| 14 | Synthetic implementation evidence: `tests/test_r3_architecture_integration.py`, `tests/test_m74_well_architecture.py`, `tests/test_m311_architecture_diff.py`, `tests/test_m329_architecture_diff_table_export.py`, `tests/test_completion_od_unknown_geometry.py`, and `tests/test_m88_history_lineage.py`. No Windows desktop acceptance or field acceptance is claimed. R-3/release status remains PARTIAL / UNSIGNED / NOT RELEASE-APPROVED pending the applicable acceptance and release evidence. |

## 7. Wellbore schematic
| # | Value |
|---|---|
| 2 | 📊 Wellbore Schematic |
| 3 | `core/wellbore_schematic_engine.py`, `core/schematic_document.py` |
| 4 | – |
| 5 | architecture revision |
| 6 | – |
| 7 | schematic documents |
| 8 | – |
| 9 | own code |
| 10 | M700 §8 |
| 11 | M700 §8 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | see area 6 |
| 14 | – |

## 8. Surveys, revisions, import (file and WITSML)
| # | Value |
|---|---|
| 2 | 📈 Trajectory › survey revisions (file import, WITSML pilot import) |
| 3 | `core/survey_revisions.py`, `core/survey_file_import.py`, `core/witsml_pilot.py` |
| 4 | `survey.revision`, `survey.azimuth_transform`, `survey.datum_transform` |
| 5 | MD m or ft (exact 0.3048), angles deg; declared azimuth reference and depth datum |
| 6 | preview with errors and warnings before import |
| 7 | immutable revisions with SHA-256; the source reference is stored without credentials |
| 8 | hash verification on read; source freshness for dependent results |
| 9 | own code; WITSML 1.4.1.1 error codes from public sources (M609 register) |
| 10 | M700 §9 and §55; `tests/test_phase1_shell_repairs.py` (DNS-rebinding pin) |
| 11 | `tests/test_m570_witsml_mainwindow_journey.py` |
| 12 | **IMPLEMENTED — INTEGRATED** (WITSML: pilot, synthetic store only) |
| 13 | **O-2 XSD validation BLOCKED — LICENCE / DEPENDENCY** (Energistics schema licence cannot be verified offline; a validator needs a new dependency, owner decision). P10: no datum conversion beyond explicit vertical shifts; no CRS |
| 14 | O-1 fixed: host resolved once, any link-local / unspecified / multicast / reserved answer refused (IPv4-mapped too), every page pinned to that address, TLS verified against the name, environment proxies ignored |

## 9. Directional planning (minimum curvature, target solver, profiles)
| # | Value |
|---|---|
| 2 | 📈 Trajectory › plan designer (named profile/solver templates; requested-MD interpolation) |
| 3 | `core/well_plan_designer.py`, `core/directional_plans.py` |
| 4 | `directional.minimum_curvature`, `directional.target_solver`, `directional.multi_segment_solver` (PLANNING AID) |
| 5 | m, deg, deg/30 m |
| 6 | M700 §12 |
| 7 | immutable plan revisions |
| 8 | replay through Calc History |
| 9 | own code; welleng (Apache-2.0) as a method reference (THIRD_PARTY_NOTICES) |
| 10 | M700 §12 |
| 11 | M700 §12 |
| 12 | **IMPLEMENTED — PARTIAL** (PLANNING AID) |
| 13 | Requested-MD interpolation is now available in the designer. It uses the stored minimum-curvature circular arc, refuses non-finite/out-of-range MD and inconsistent station geometry, verifies a saved revision's results SHA-256, and does not write history. Named J, S, multi-target and manual build/hold solver templates only select a geometry/mode; they never invent engineering values. The S solver still requires a vertical tie-in; every numeric input and limit remains for engineering review. Automated synthetic tests added; native desktop acceptance remains pending. |
| 14 | – |

## 10. Plan vs actual, 2D/3D trajectory views, multi-well
| # | Value |
|---|---|
| 2 | 📈 Trajectory (views, layers, saved views, 3D view; dedicated plan-vs-actual HTML/PDF report) |
| 3 | `core/trajectory_compare.py`, `core/survey_plan_deviation.py`, `core/trajectory_3d.py`, `core/trajectory_layers.py`, `core/trajectory_views.py` |
| 4 | `directional.plan_vs_actual`, `m368.survey_plan_deviation` (SCREENING) |
| 5 | m, deg |
| 6 | M700 §10–§11 |
| 7 | saved view revisions |
| 8 | – |
| 9 | own code |
| 10 | M700 §10–§11 |
| 11 | M700 §11 |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | M368 now exports self-contained HTML and PDF from the exact frozen survey/plan revisions, recording their identities and hashes plus the snapshot/result-payload hashes. It does not refresh sources or recompute during export; no declared tolerance means no within/outside judgement. The report is unsigned, centreline-only screening with no positional uncertainty or ISCWSA model. Automated synthetic export tests added; desktop/field acceptance remains pending. |
| 14 | – |

## 11. Anti-collision screening
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › anti-collision |
| 3 | `core/engineering/engines/anti_collision.py` (welleng adapter) |
| 4 | `engine.anti_collision` (SCREENING) |
| 5 | survey revisions of the wells |
| 6 | centre-to-centre distance |
| 7 | M700 §13 |
| 8 | – |
| 9 | welleng, Apache-2.0 |
| 10 | M700 §13 |
| 11 | `tests/test_anti_collision_widget_smoke.py` |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | **P19: no ISCWSA error model, no separation factor.** Centre-line distance only; never presented as an SF |
| 14 | – |

## 12. Hydraulics and hole-cleaning workspace, scenario comparison
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › hydraulics; hydraulics workflow dialog with **Compare saved cases…**; Daily Report bit-hydraulics check |
| 3 | `core/hydraulics_engine.py`, `core/hydraulics_workflow.py`, `core/w13_hydraulics.py`, `core/ddr_hydraulics_check.py` |
| 4 | `engine.hydraulics`, `m366.hydraulics_workflow` (SCREENING), `m314.ddr_bit_hydraulics_check`, `w13.hydraulics.circulating_system` |
| 5 | SI or field units through `core.unit_manager` |
| 6 | M700 §14–§17 |
| 7 | cases and history |
| 8 | replay |
| 9 | own code |
| 10 | M700 §14–§17 |
| 11 | M700 §15 |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | A read-only side-by-side workspace now compares two saved M366 pressure-budget / hole-cleaning cases after replay and integrity checks. It shows all stored input/result fields, case and method versions, well/wellbore scope, explicit unit mismatches, and deltas only for numeric outputs with matching declared units. It does not alter or refresh either case or recommend a preferred scenario. M366 is now v3 for a full values+options+observed-data scenario SHA-256; v1/v2 result layouts remain replayable (legacy v1/v2 snapshots without the new hash retain their older values-only integrity boundary). Automated service/UI tests are added; native desktop/field acceptance remains pending. |
| 14 | – |

## 13. Surge / swab
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › hydraulics › surge/swab dialog |
| 3 | `core/surge_swab.py` (closed end), `core/surge_swab_open_end.py` (open end) |
| 4 | `m420.surge_swab`, `m617.surge_swab_open_end` (SCREENING) |
| 5 | SI |
| 6 | M700 §50 and §56 |
| 7 | cases |
| 8 | replay; the old method stays reproducible |
| 9 | He et al. 2016 (Elsevier, equations re-derived; M609 register S1) |
| 10 | M617 benchmark 10/10 (M700) |
| 11 | M700 §56 |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | Turbulent, rotating-pipe and transient surge: **BLOCKED — SOURCE**. Erge coefficients NOT VERIFIED |
| 14 | – |

## 14. Eccentric annulus (Herschel-Bulkley)
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › hydraulics |
| 3 | `core/hydraulics_hb_eccentric.py` (new method; `hydraulics_hb_slot.py` and `hydraulics_hb_annulus_exact.py` unchanged) |
| 4 | `m627.hb_annulus_eccentric` (SCREENING) |
| 5 | SI |
| 6 | M700 §57 |
| 7 | cases |
| 8 | replay |
| 9 | own numerical method |
| 10 | M627 benchmark 11/11 |
| 11 | M700 §57 |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | M637 data validation **BLOCKED — LICENCE / DATA** (no lawful tabulated eccentric data) |
| 14 | – |

## 15. Mud lab and mud engineering
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › mud; 📊 Analysis › mud engineering |
| 3 | `core/mud_engineering.py`, `core/engineering/engines/mud_volume.py`, W13 mud contracts |
| 4 | `w13.mud.*`, `engine.mud_volume`, `m133.mud_evaluation` (SCREENING) |
| 5 | SG / ppg via `core.unit_manager` |
| 6 | M700 §18–§19 |
| 7 | cases; mud reports from DDR |
| 8 | re-check reports changes in the DDR source |
| 9 | own code |
| 10 | M700 §18–§19 |
| 11 | M700 §19 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | No mud programme / product-inventory planner (roadmap R-7) |
| 14 | – |

## 16. Torque and drag, buckling, drillstring
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › T&D; friction sensitivity |
| 3 | `core/engineering/engines/torque_drag.py`, `core/torque_drag_sensitivity.py` |
| 4 | `engine.torque_drag`, `m318.td_friction_sensitivity`, `w13.weight.torque_drag` (SCREENING) |
| 5 | survey revision, string, friction factors |
| 6 | M700 §24–§26 |
| 7 | T&D runs with a survey-revision reference |
| 8 | replay; **source freshness flags a changed survey revision** |
| 9 | own code |
| 10 | M700 §24–§26 |
| 11 | M700 §24 |
| 12 | **IMPLEMENTED — SCREENING** (soft-string) |
| 13 | **Soft-string only, never presented as stiff-string**. `tnd.stiff_string` NOT IMPLEMENTED. pro-well-plan/torque_drag is LGPL: OWNER REVIEW, not used (P3) |
| 14 | – |

## 17. Wellbore stability and geomechanics (new in PF)
| # | Value |
|---|---|
| 2 | **📋 Planning › 🪨 Wellbore Stability**, with "Single depth" and "Depth profile" modes |
| 3 | `core/wellbore_stability.py` (canonical engine); `tabs/wellbore_stability_panel.py` (UI only, no equations) |
| 4 | `p9.wellbore_stability.kirsch_mc_vertical` — "P9 Kirsch + Mohr-Coulomb vertical-well mud-weight window v1" |
| 5 | TVD m; Sv, SHmax, Shmin, Pp, UCS, T0 in MPa; φ deg; ν; optional planned MW in SG. The UI shows MPa / psi / SG / ppg through `core.unit_manager` |
| 6 | Structured `EngineeringResult`: values, units, method id and version, assumptions, warnings, scope SCREENING, input metadata. UI states: missing (named field, nothing assumed), invalid (reason), success, warnings, NO WINDOW. Profile: each row OK / MISSING / INVALID; failed rows are not plotted or interpolated |
| 7 | "Save case to well" / "Save profile to well" → immutable `calculation_cases`, bound to the selected well |
| 8 | Calc History re-check repeats from the frozen inputs (per depth for profiles) and stores nothing; save-rerun creates a linked `rerun_of` case. A well change invalidates the shown result |
| 9 | Kirsch (1898); Jaeger, Cook & Zimmerman (2007) §8; Zoback (2007) §6; Fjær et al. (2008) §4. Textbook equations, own implementation; no repository code used |
| 10 | **Independent oracles:** the Kirsch field checked against plane elasticity itself (polar equilibrium, compatibility, boundary conditions, far field), and hand-calculated limits (38 MPa base case; 42 MPa when the axial stress is σ1, where the common closed form would give an unsafe 38; 53.6873 MPa with no window; 39 MPa tensile; per-depth SG at 3500 m). `tests/test_wellbore_stability_p9.py`, `tests/test_wellbore_stability_gui_p9.py` |
| 11 | real MainWindow: inputs → evaluate → save → Calc History MATCH → re-run; depth-profile paste → evaluate → save → MATCH |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | Vertical well, principal stresses, linear-elastic isotropic, impermeable wall. No thermal, poroelastic, anisotropy or chemical effects; zero-breakout criterion; high-pressure shear and the intermediate stress (Mogi-Coulomb) not assessed. **Deviated wells / stress rotation: BLOCKED — SOURCE / OWNER** (a reviewed source and owner decision are needed). Catalogue entry NOT APPROVED |
| 14 | "Phase 9: wellbore stability mud-weight window ..." and "Phase 9: wellbore stability depth profile ..." |

## 18. Casing and tubulars
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › casing; casing axial loads dialog |
| 3 | `core/engineering/engines/casing.py`, `core/casing_axial_loads.py`, `core/engineering/tubular_import.py` |
| 4 | `engine.casing`, `m371.casing_axial_loads` (SCREENING), `w13.casing.*` |
| 5 | in, lb/ft, psi; grade yield only when declared |
| 6 | M700 §20–§21 |
| 7 | casing runs with an architecture-revision reference |
| 8 | replay; **source freshness flags a changed architecture revision** |
| 9 | API TR 5C3 pipe-body subset (formulas only; no tables shipped) |
| 10 | M700 §20–§21 |
| 11 | M700 §20 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | Tubular reference data **BLOCKED — LICENCE / DATA** (no shipped dataset; P12/P18: no invented ratings) |
| 14 | – |

## 19. Cementing
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › cement; architecture cement worksheet; job reconciliation |
| 3 | `core/engineering/engines/cement.py`, `core/well_architecture.py` (cement annulus), `core/cement_job_reconciliation.py` |
| 4 | `engine.cement`, `architecture.cement_annulus`, `m317.cement_job_reconciliation`, `w13.cement.*` (WORKSHEET) |
| 5 | m, in, bbl / m³ |
| 6 | M700 §22–§23 |
| 7 | cases with an architecture-revision reference |
| 8 | replay after the SHA-256 check; source freshness |
| 9 | cement-calc (MIT) as a method reference |
| 10 | M700 §22–§23 |
| 11 | M700 §22 |
| 12 | **IMPLEMENTED — WORKSHEET** |
| 13 | not a cement design approval; no displacement / ECD simulation |
| 14 | – |

## 20. Well control
| # | Value |
|---|---|
| 2 | ⚙️ Eng. Calc › well control (kill sheet, kick tolerance, volumetric) |
| 3 | `core/engineering/engines/well_control.py`, `core/engineering/well_control_kill_sheet.py`, `core/well_control_volumetric.py` |
| 4 | `engine.well_control`, `m373.volumetric_method`, `w13.well_control.*` |
| 5 | field units through `core.unit_manager` |
| 6 | M700 §30–§32 |
| 7 | kill-sheet persistence |
| 8 | replay |
| 9 | own code |
| 10 | M700 §30–§32 |
| 11 | M700 §30 |
| 12 | **IMPLEMENTED — TRAINING AID** — "TRAINING AID — NOT FOR OPERATIONAL USE" (P11) |
| 13 | P11 unchanged |
| 14 | – |

## 21. Performance, bit, MSE, drill-off
| # | Value |
|---|---|
| 2 | 📊 Analysis › bit runs; ⚙️ Eng. Calc › bit / MSE |
| 3 | `core/engineering/engines/mse.py`, `core/mse_drilloff.py`, `core/drilloff_fitted.py`, `core/drilloff_robust.py`, `core/bit_runs.py`, `core/bit_dull_grade.py` |
| 4 | `engine.mse`, `engine.bit_performance`, `m372`, `m423`, `m475` (SCREENING), `m427.bit_dull_grade` |
| 5 | field / SI |
| 6 | M700 §27–§29, §51–§53 |
| 7 | MSE history, bit runs |
| 8 | replay; bit-run re-check reports DDR changes |
| 9 | own code |
| 10 | M700 §27–§29 |
| 11 | M700 §29 |
| 12 | **IMPLEMENTED — SCREENING** |
| 13 | dull grade is a record only (no wear prediction) |
| 14 | – |

## 22. DDR manual entry, review and correction
| # | Value |
|---|---|
| 2 | 📅 Daily Report, 🧭 Drilling Report, 📐 Section Data |
| 3 | `core/database.py` report models, `core/ddr_carry_forward.py`, `core/ddr_value_states.py`, `core/review_scalar_correction.py` |
| 4 | – |
| 5 | report values with value states (entered / carried / missing) |
| 6 | M700 §3 |
| 7 | revisions and audit |
| 8 | – |
| 9 | own code |
| 10 | M700 §3 |
| 11 | M700 §3 |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | M700 §3 |
| 14 | A well without sections no longer opens a modal "create one now?" when the tab opens; there is an inline status and an explicit "Create section…" action instead |

## 23. DDR import and review queue
| # | Value |
|---|---|
| 2 | ribbon Import; Import Review Queue |
| 3 | `core/ddr_import_pipeline.py`, `core/import_review_queue.py`, `core/import_value_lineage.py` |
| 4 | – |
| 5 | Excel / PDF DDR |
| 6 | M700 §4–§5 |
| 7 | atomic import, value lineage |
| 8 | – |
| 9 | own code |
| 10 | M700 §4–§5 (synthetic) |
| 11 | M700 §5 |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | **Real DDR acceptance NOT RUN** (confidential `08-DDR` files are not opened) |
| 14 | Import Review Queue now opens for a tree-selected well (the `current_well` defect, area 2) |

## 24. NPT, cost and analytics
| # | Value |
|---|---|
| 2 | 📊 Analysis (NPT reconciliation, operational analysis), 💰 Cost, 🏠 Home KPIs |
| 3 | `core/npt_reconciliation.py`, `core/operational_analysis.py`, `core/cost_semantics.py`, `core/operations_dashboard.py` |
| 4 | `analysis.*` |
| 5 | hours, currency per stated currency |
| 6 | M700 §35–§36 |
| 7 | – |
| 8 | – |
| 9 | own code |
| 10 | M700 §35–§36 |
| 11 | M700 §36 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | no AFE / budget forecasting (roadmap R-15) |
| 14 | – |

## 25. Programs and procedures (W14 v2)
| # | Value |
|---|---|
| 2 | 📋 Procedures › program builder (blank/legacy template, or **Guided draft from selected case…**) |
| 3 | `core/procedure_program.py` |
| 4 | `w14.program/1` schema |
| 5 | structured steps, checklist, HSE, calculation references |
| 6 | readiness gate: references must be CURRENT (STALE / MISSING / ALTERED / FOREIGN_WELL / NOT_WELL_SPECIFIC block). Revision and supported DDR-source freshness are checked through `source_freshness`; the step cell shows the state, reason tooltip and amber blocking background |
| 7 | insert-only revisions, four-eyes workflow |
| 8 | Stale detection (`evaluate_reference`). **"Update stale references..."** proposes, for each STALE reference, the newest CURRENT case derived from it (any depth) or of the same calculator (`suggested_replacement`). It replaces only after the engineer confirms (`replace_reference`, pure); the change is kept only by saving a new revision. A changed survey/architecture or M130/M133 DDR source requires review; no reference is auto-updated and stored cases are never altered. |
| 9 | own code |
| 10 | M700 §58; `tests/test_procedure_stale_p16.py`; `tests/test_m133_mud_engineering.py::test_calc_history_and_program_references_track_mud_ddr_freshness`; `tests/test_m700_mission_foundations.py::test_w14_guided_draft_links_only_current_case_and_never_generates_setpoints`; `tests/test_m672_w14_program_journey.py::test_guided_draft_uses_the_selected_well_case_without_generating_an_operating_sequence` |
| 11 | M700 §58; real MainWindow stale-reference journey; guided-draft UI journey from a case of the selected well; direct method-level test verifies a changed mud-report input marks the referenced case STALE (Qt journey remains subject to native/desktop verification) |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | "Approved" is a DrillMaster workflow state, not a signature (P16). Only supported source types with verifiable snapshots are freshness-checked; unlinked typed inputs remain NOT LINKED. Guided drafts require explicitly selected CURRENT cases and attach the canonical case id, method/version and results hash. They create review-only engineering-basis steps; no operating sequence, pressure/rate/setpoint, barrier or site-specific HSE control is inferred. The editor shows the linked case scope, source-freshness/method warnings, checklist and an editable site-HSE-controls panel. Readiness blocks submission/approval until an operator-reviewed procedure step is added and the explicit no-HSE-controls placeholder is replaced. The normal revisioned four-eyes workflow remains in force. |
| 14 | Phase 16 stale-reference workflow still consumes the canonical, wellbore-scoped source assessment; source changes are reviewed and replaced only on explicit user confirmation and a new program revision. New **Guided draft from selected case…** starts a well-specific, unsaved draft from one CURRENT stored calculation; freshness / result classification are visible, source limitations remain warnings, and the workspace does not auto-save or approve it. The service supports 1–25 same-well / same-wellbore cases; the current GUI starts from one selected case, with additional references added explicitly using Link case to step. |

## 26. AI / RAG knowledge assistant
| # | Value |
|---|---|
| 2 | 📄 Documents › knowledge assistant |
| 3 | `core/knowledge_retrieval.py`, `core/knowledge_answer.py`, `core/citation_record_v2.py`, `core/local_llm.py` |
| 4 | – |
| 5 | library documents |
| 6 | evidence-grounded answers with citations (behaviour as recorded in M700 §41; not re-verified in PF) |
| 7 | citation records |
| 8 | – |
| 9 | own code |
| 10 | M700 §41 |
| 11 | M700 §41 |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | Offline retrieval; an LLM only when configured locally. `core/ai_tools.py` and `core/rag_search.py` are not reachable from the UI (static audit) |
| 14 | – |

## 27. Integrated reports and exports (PDF, Excel, CSV, JSON)
| # | Value |
|---|---|
| 2 | 📤 Export, Calc History report / export, end-of-well package |
| 3 | `core/report_engine.py`, `core/professional_export.py`, `core/well_package.py`, `core/calculation_history.py` report |
| 4 | – |
| 5 | – |
| 6 | M700 §39–§40 |
| 7 | package manifest with SHA-256 and an audit record |
| 8 | verify_package |
| 9 | own code |
| 10 | M700 §39–§40 |
| 11 | M700 §40 |
| 12 | **IMPLEMENTED — INTEGRATED (R-18; synthetic qualification)** |
| 13 | EOWR includes a current, read-only whole-well Workspace snapshot and immutable saved P9 single-depth/profile cases. Package formats share one data/provenance snapshot. Profile plots use stored points only; no historical case is recalculated or interpolated; open/closed/unknown windows and per-row missing/invalid states remain explicit. HTML/PDF, Excel, per-sheet CSV and structured JSON carry the sections and manifest. The audited package includes EOWR HTML, optional PDF, Excel, a ZIP of provenance-bearing sheet CSVs, JSON, and SHA-256/audit verification; an incomplete package cannot verify. |
| 14 | `tests/test_r18_report_integration.py`; report-format tests in `tests/test_m93_report_provenance.py`; package tests in `tests/test_m135_well_package.py` |

## 28. Calculation history, workbench, replay
| # | Value |
|---|---|
| 2 | 🗂️ Calc History |
| 3 | `core/calculation_history.py`, `core/calculation_workbench.py`, `core/history_replay.py` |
| 4 | per method |
| 5 | – |
| 6 | Readable / Comparable / Reproducible, plus **Sources** (PF) |
| 7 | immutable records, linked recalculations, archive / restore |
| 8 | re-check and save-recalculation (new linked record) |
| 9 | own code |
| 10 | M700 §37–§38; `tests/test_source_freshness_p2.py`; M130/M133 source-freshness journeys listed in area 5 |
| 11 | M700 §38; offscreen Qt Calc History widget displays a changed M133 DDR source in Sources |
| 12 | **IMPLEMENTED — INTEGRATED** |
| 13 | Source coverage is method-specific, not universal: survey/architecture revisions and M130/M133 DDR snapshots are tracked; unsupported/unlinked inputs stay NOT LINKED. Workspace scans disclose when only the newest 2,000 results were checked. |
| 14 | two action rows (O-8); Sources column; revision freshness extended to supported DDR source snapshots; no historical result is recalculated or rewritten |

## 29. Security, audit, backup, units
| # | Value |
|---|---|
| 2 | login, settings, database maintenance |
| 3 | `core/authorization.py`, `core/security_posture.py`, `core/db_maintenance.py`, `core/unit_manager` |
| 4 | – |
| 5 | – |
| 6 | M700 §42–§45 |
| 7 | audit trail |
| 8 | – |
| 9 | own code |
| 10 | M700 §42–§45; privacy check 0 findings |
| 11 | – |
| 12 | **IMPLEMENTED — PARTIAL** |
| 13 | no encryption claim (P13); no signing (P16) |
| 14 | – |

## 30. Specialist methods not implemented
| # | Value |
|---|---|
| 12 | `thermal.wellbore_temperature`: **BLOCKED — OWNER DECISION** (pwptemp is LGPL, P3). `wellpath.iscwsa_error_model`: **BLOCKED — OWNER DECISION** (P19). `tnd.stiff_string`: **NOT IMPLEMENTED** |
| 13 | see `DRILLMASTER_METHOD_REGISTRY_M700.md` (Specialist family) |
| 14 | – |
