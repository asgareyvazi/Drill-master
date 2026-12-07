# DrillMaster Formula Location Map (verified)

Read-only audit on base commit `5bf0268c83db019e4a3472fd775375ff27815573`. Every row below was produced from the code itself (grep/AST over non-test Python files, plus the repository's own scanners). Lines are `path:line` evidence.

## B1 - Scan performed

**Constants scanned** (standalone-token match over all non-test `*.py`):

| constant | hits | notes |
|---|---|---|
| 0.052 | 61 | oilfield psi/ft per ppg gradient; top files: `core/engineering/engines/well_control.py`, `core/engineering/extended.py`, `core/hydraulics_engine.py` |
| 1029.4 | 42 | oilfield capacity constant (in^2 to bbl/ft); top files: `core/hydraulics_engine.py`, `core/engineering/extended.py`, `core/calculator_contracts.py`, `tabs/w15_Reference_Tables.py` |
| 0.3048 | 32 | m per ft (exact); also as `FT_PER_M = 1/0.3048` (`core/well_trajectory.py:47`) |
| 3.28084 | 61 | ft per m; top files: `core/hydraulics_engine.py`, `core/engineering/extended.py`, `core/calculator_contracts.py`, `tabs/w15_Reference_Tables.py` |
| 42.0 | 14 | gal per bbl; e.g. `core/w13_hydraulics.py:21`, `core/engineering/engines/cement.py:373`, `core/hydraulics_workflow.py:48` |
| 1714 | 11 | hydraulic hp divisor; e.g. `core/hydraulics_workflow.py:47` (`HHP_DIVISOR = 1714.0`), `core/ddr_hydraulics_check.py:5` |
| 9.80665 | 6 | standard gravity; `core/surge_swab.py:41`, `core/wellbore_stability.py:63`, `core/surge_swab_open_end.py:72` |
| 2.20462 | 3 | lb per kg (unit-manager conversions) |
| 0.158987 | 3 | m3 per bbl (unit-manager conversions) |
| 0.0519 | 0 | literal absent; exact value appears as `0.0519480` (`core/surge_swab.py:16,41`) |
| 0.433, 19.25, 1.4148, 6.2898, 1.703 | 0 | not present anywhere in non-test code |
| 300 / 511 / 0.5 near rheology | rheology readings only | e.g. `core/engineering/core.py:578` passes `theta300` to `MudProperties.calculate_fann_rheology`; no standalone rheology constants named300/511 found |

**Keyword definition hits** (defs containing the keyword, non-test): cement 39, tvd 17, bbl 13, bingham 10, surge 8, power_law 7, buoyancy 7, collapse 6, pressure_loss 6, annular_velocity 5, ecd 5, capacity 5, torque 5, kill_mw 4, kick_tolerance 4, burst 3, hydrostatic 3, maasp 3, slurry 2, drag 3, minimum_curvature 1, dogleg 1 (substring matches were manually filtered - e.g. `tension` inside `extension_for` at `core/export_jobs.py:53` is a false positive).

**Repository tools run:**

1. `python tools/quality/constant_inventory.py` (read-only mode) - output:
   - `pcf per ppg (gal per ft3): 7.48052x10, 7.4805x1, 7.48x11  INCONSISTENT`
   - `ft3 per bbl: 5.6146x1, 5.615x1, 0.1781x0  INCONSISTENT`
   - `gal per bbl: 42.0x10`; `psi/ft per ppg: 0.052x14`; `psi/ft per pcf: 0.006944x0, 144.0x3`
2. `python -m pytest tests/test_single_source_guard.py -q` -> **39 passed**. This guard forbids legacy constants (12031/1086.31/10863.1/1932) anywhere in app code and confines canonical formula constants (10858/1714/1930/3.117/1029.4/0.000243/0.000162/735294/96250000/65.44/2.67) to `core/`, `tests/`, and `tabs/w15_Reference_Tables.py` (`tests/test_single_source_guard.py:41-49`).
3. `python tools/quality/engine_inventory.py --check` -> `engine inventory current` (AST inventory of every calculation engine is up to date with `docs/engineering/ENGINE_INVENTORY.md`).
4. `tools/quality/density_constant_inventory_m192.py` exists (7.48 vs 7.48052 inventory, `--write/--check`; open owner decision M196 per its docstring:1-4); no committed JSON golden for it was found (only `docs/engineering/M191_M192_W13_REAUDIT_AND_CONSISTENCY.md`).

## B2 - Formula sites (real computations only)

### Layer: core/engineering (canonical home)

| path:line | quantity | formula as written | layer |
|---|---|---|---|
| `core/engineering/core.py:180,:191` | build rate / turn rate (deg per 30 m) | `calculate_build_rate`, `calculate_turn_rate` over course length | core/engineering |
| `core/engineering/core.py:559` | ECD | `ECD = MW + APL / (0.052 * TVD)` (docstring contract of the engine method) | core/engineering |
| `core/engineering/engines/trajectory.py:8,:21` | DLS / minimum curvature | `DLS = arccos(cosI1*cosI2 + sinI1*sinI2*cos(A2-A1)) * (30 / dMD)`; `class TrajectoryCalculator` | core/engineering |
| `core/engineering/engines/well_control.py:22,:129,:154,:513` | Kill MW, MAASP, hydrostatic | `Kill MW = original MW + SIDPP / (0.052 x TVD)`; `MAASP = (Frac MW - Current MW) x 0.052 x Shoe TVD`; `P_hyd = 0.052 x MW x TVD`; `PSI_PER_PPG_FT = 0.052` | core/engineering |
| `core/engineering/engines/cement.py:25,:68,:110,:373` | cement displacement/height/mix water | `Displacement = (ID2/1029.4) x (L - shoe track)`; `height = slurry_bbl / [(Dh2-OD2)/1029.4 x (1+excess)]`; `mix_water_bbl = sacks * mix_w / 42.0` | core/engineering |
| `core/engineering/engines/torque_drag.py:195,:204,:567` | air weight, element lengths | `W_air = length_m x 3.28084 x weight_ppf` | core/engineering |
| `core/engineering/engines/mud_volume.py:27` | ft3 per bbl | `BBL_FT3 = 42.0 / 7.4805` | core/engineering |
| `core/engineering/extended.py:267,:385,:557` | slug hydro gain, bit dP, formation pressure | `hydro_gain = 0.052 * (slug_mw - mud_mw) * dry_len`; `dP_bit = (MW * Q2) / (10858 * TFA2)`; `p_form = sidpp + 0.052 * mw * tvd` | core/engineering |
| `core/engineering/well_control_kill_sheet.py:58` | kill-sheet gradient constant | `PSI_PER_PPG_FT = 0.052` | core/engineering |
| `core/engineering/engines/bit_performance.py:126` | ROP unit conversion | `rop_ft_hr = rop * 3.28084` | core/engineering |

### Layer: core-root engines outside core/engineering (ENGINE_OUTSIDE - see SCOPE_INVENTORY.md)

| path:line | quantity | formula as written | layer |
|---|---|---|---|
| `core/hydraulics_engine.py:51,:56,:822,:986,:200` | pipe/annular capacity, pressure loss, Fann rheology | `(OD2-ID2)/1029.4`, `ID2/1029.4`; `_calc_pipe_pressure_loss`, `_calc_annular_pressure_loss`; `calculate_fann_rheology(theta600, theta300)` | core-root engine (legacy canonical, parity-tested) |
| `core/mud_engineering.py:238-239,:287-289` | mud weight pcf to ppg, LSRYP | `mw_ppg = pcf / 7.48052`; `LSRYP = 2*theta3 - theta6` | core-root engine |
| `core/surge_swab.py:41` | psi/ft per ppg (exact) | `PSI_FT_PER_PPG = KGM3_PER_PPG * 9.80665 * M_PER_FT / PA_PER_PSI  # 0.0519480` | core-root engine |
| `core/surge_swab_open_end.py:72` | psi/ft per ppg (exact) | same derived constant | core-root engine |
| `core/hydraulics_hb_slot.py:59`, `core/hydraulics_hb_annulus_exact.py:55` | m per ft in HB solvers | `M_PER_FT = 0.3048` | core-root engine |
| `core/well_trajectory.py:47,:128` | ft per m, trajectory compose | `FT_PER_M = 1.0 / 0.3048` | core-root engine |
| `core/well_control_volumetric.py:36,:108-116` | mud gradient, volume per cycle | `PSI_PER_FT_PER_PCF = 1.0 / 144.0`; `gradient = pcf * (1/144)`; `volume = working_range / (gradient / capacity)` | core-root engine (TRAINING AID) |
| `core/w13_hydraulics.py:21,:37` | pump flow | `GAL_PER_BBL = 42.0`; `flow = sum(output_bbl_stk * spm * 42)` | core-root engine |
| `core/well_volumes.py:31-32` | ft per m, gal per bbl | `FT_PER_M = 3.28084`; `GAL_PER_BBL = 42.0` (+ docstring formulas `:15-16`) | core-root engine |
| `core/wellbore_stability.py:63,:45` | gravity, EMW window | `G = 9.80665`; `EMW = P / (1000 * 9.80665 * TVD)` | core-root engine |
| `core/hydraulics_workflow.py:47-48,:343` | HHP divisor, gal/bbl, ECD state | `HHP_DIVISOR = 1714.0`; `GAL_PER_BBL = 42.0` | core-root engine |
| `core/cement_job_reconciliation.py:41,:45` | yield units, m to ft | `gal/sk: 42.0`, `M_TO_FT = 3.28084` | core-root engine |
| `core/ddr_hydraulics_check.py:1-6` | recomputed bit hydraulics | `dP = Q2*MW/(10858*TFA2)`, `HHP = Q*dP/1714`, `v = Q/(3.117*TFA)`, `IF = MW*Q*v/1930` (recompute via existing engine) | core-root engine |
| `core/calculator_contracts.py:92-93,:247,:533` | capacity per m, pcf to ppg, fracture EMW | `capacity * 3.28084`; `mw / 7.48`; `fracture_emw = fg / 0.052` | core-root contracts |
| `core/well_plan_designer.py:64` | dogleg segment design | plan-station generation (positions via canonical `core/engineering/engines/trajectory.py:21`) | core-root engine |
| `core/well_architecture.py:426` | cement annulus intervals | `cement_annulus(...)` interval geometry | core-root domain/engineering |

### Layer: tabs / UI

| path:line | quantity | formula as written | layer |
|---|---|---|---|
| `tabs/w13_Engineering_Calculator.py:806-807,:831,:926,:5444,:5469` | bbl/ft to bbl/m display conversion | `cap = cap_ft * 3.28084` (delegated capacity x conversion) | tabs/UI |
| `tabs/w13_Engineering_Calculator.py:5862` | psi/ft gradient to ppg EMW (display) | `fg / 0.052` | tabs/UI |
| `tabs/w13_Engineering_Calculator.py:5424,:5895` | ft tolerance, TVD conversion | `<= 0.3048`; `tvd * 3.28084` | tabs/UI |
| `tabs/w12_Analysis.py:2950` | ROP m/hr to ft/hr | `rop_ft = rop * 3.28084` | tabs/UI |
| `tabs/w3c_section_data.py:1211` | jet load conversion | `jlf = jl * 3.28084` | tabs/UI |
| `tabs/w15_Reference_Tables.py:689-717` | reference formula sheet (display strings only) | e.g. `ID2 / 1029.4`, `GPM x dP / 1714`, `MW + APL / (0.052 x TVD)` | tabs/UI (explicitly allowed by `tests/test_single_source_guard.py:49`) |

### Layer: dialogs

| path:line | quantity | formula as written | layer |
|---|---|---|---|
| `dialogs/calculator_dialog.py:412` | max allowable MW (engine input) | `max_allowable_mw_ppg = self.frac_grad.value() / 0.052` | dialogs |
| `dialogs/calculator_dialog.py:318,:349,:371,:394,:414,:449,:455` | ft/m, AV m/min conversions | `av * 0.3048`, `L * 3.28084`, `tvd * 3.28084` | dialogs |
| `dialogs/engineering_dialogs.py:422,:426-427,:773` | bbl/ft to bbl/m around delegated capacity | `A.calc_pipe_capacity_bbl_ft(id_) * 3.28084` | dialogs |

### Layer: import / export-report / chatbot

| path:line | quantity | formula as written | layer |
|---|---|---|---|
| `core/survey_file_import.py:8,:27` | ft to m on imported survey MD | `0.3048` unit normalization of explicit-unit imports | import |
| `core/survey_revisions.py:7,:44`, `core/trajectory_compare.py:59` | ft/m in revision compare | `0.3048` | core domain (compare) |
| `core/report_engine.py:2119` | cost per m to cost per ft in report rows | `cost_per_foot = cpm / 3.28084` | export/report |
| chatbot layer (`core/knowledge_*`, `core/local_llm.py`, `tabs/knowledge_assistant.py`, `core/rag_search.py`) | - | **no formula constants or engineering computations found (grep = 0 hits)** | chatbot (clean) |
| canonical import pipeline (`core/excel_intelligence.py`, `core/ddr_import_pipeline.py`, `core/canonical_mapper.py`, `core/canonical_schema.py`) | - | **no formula constants found (grep = 0 hits)** | import (clean) |
| `ui/` package | - | **no formula constants found (grep = 0 hits)** | ui (clean) |

### Labels / metadata (not computations - excluded from violation ranking)

- `core/ai_tools.py:64-70` - AI tool spec strings (`"formula": "ECD = MW + APL / (0.052 * TVD)"`), metadata for tool-calling; module is unwired (test-only importers).
- `core/method_catalogue.py:92` - registry description text ("Oilfield capacity constant 1029.4 ...").
- `core/default_procedure_templates.py:215` - procedure template step text ("Calculate: Kill MW = Original MW + SIDPP/(0.052xTVD)").
- `core/calculator_contracts.py:265,:565,:857` - `reference=` / `limits=` contract strings.
- `core/witsml_import.py:20` - docstring text only.

## B3 - DUPLICATES (same physical quantity in more than one place)

| # | quantity | duplicate sites | canonical (best candidate) and why |
|---|---|---|---|
| 1 | pipe/annular capacity `D2/1029.4` | `core/hydraulics_engine.py:51,56` (legacy canonical), `core/engineering/engines/cement.py:68,110`, `core/calculator_contracts.py:106,152`, `core/well_volumes.py:15-16`, display `tabs/w15_Reference_Tables.py:689-692` | `core/engineering/engines/*` is the PRODUCT_SCOPE canonical home; `core/hydraulics_engine.py` remains a documented legacy canonical (imported as canonical by `tests/test_single_source_guard.py:37` and parity-tested `:53+`). Both are confined to `core/`+`w15`+tests by the guard - duplication inside `core/` is tolerated today. |
| 2 | psi/ft per ppg gradient: `0.052` vs exact `0.0519480` | `0.052`: `core/engineering/engines/well_control.py:22`, `engines/cement.py:25`, `well_control_kill_sheet.py:58` + 61 token hits; exact: `core/surge_swab.py:16,41`, `core/surge_swab_open_end.py:72` (derived from SI) | No single owner: two encodings of one physical constant. `tools/quality/constant_inventory.py` tracks `psi/ft per ppg: 0.052x14`. Exact-vs-rounded choice is an owner decision (the exact value exists only in the surge/swab + HB family). |
| 3 | pcf to ppg: `7.48052` vs `7.48` vs `7.4805` | `core/mud_engineering.py:239` (7.48052), `core/calculator_contracts.py:247` (7.48), `core/engineering/engines/mud_volume.py:27` (7.4805) | **INCONSISTENT** per `constant_inventory.py` run (`7.48052x10, 7.4805x1, 7.48x11`); open owner decision M196 (`tools/quality/density_constant_inventory_m192.py:1-4`). No canonical choice yet. |
| 4 | ft to m: `3.28084` vs `1/0.3048` vs `0.3048` | `3.28084`: 61 hits (top: `core/hydraulics_engine.py:41`, `core/engineering/extended.py`, `core/calculator_contracts.py:92`); `FT_PER_M = 1/0.3048` `core/well_trajectory.py:47`; `0.3048` in `core/unit_manager.py:51-68` | `core/unit_manager.py` is the canonical units module for structured fields (B5), but inline literals bypass it; `1/0.3048` vs `3.28084` differ only by rounding (0.00006%). |
| 5 | HHP divisor `1714` | `core/hydraulics_workflow.py:47`, `core/ddr_hydraulics_check.py:5`, `core/calculator_contracts.py:857`, display `tabs/w15_Reference_Tables.py:702` | Canonical constant list in `tests/test_single_source_guard.py:44` allows `1714` only in `core/`, `tests/`, `w15` - guard passes (39/39), so current placements are sanctioned; the duplication is between workflow/contracts/check modules. |
| 6 | Kill MW / ECD / MAASP formula **text** | implementations `core/engineering/engines/well_control.py:129,154`; metadata `core/ai_tools.py:64-70`; reference strings `core/calculator_contracts.py:265`; template text `core/default_procedure_templates.py:215`; display `tabs/w15_Reference_Tables.py:706,717` | One implementation (`core/engineering/engines/well_control.py`); the rest are labels/metadata (no computation) - acceptable duplication, recorded for completeness. |
| 7 | fracture EMW = `fg / 0.052` (computed) | `core/calculator_contracts.py:533` (core), `tabs/w13_Engineering_Calculator.py:5862` (UI), `dialogs/calculator_dialog.py:412` (dialog input) | The contracts site (`core/calculator_contracts.py:533`) is the closest to canonical (delegating layer); the UI and dialog copies are **cross-layer duplicate computations** - see B4. |

## B4 - VIOLATIONS (formula in tabs/ import/ export/report/ chatbot), ranked by risk

| rank | risk | path:line | what it computes | note |
|---|---|---|---|---|
| 1 | **HIGH** (wrong value can be shown/used as engine input) | `dialogs/calculator_dialog.py:412` | `max_allowable_mw_ppg = frac_grad / 0.052` | dialog-layer engineering computation; canonical engines already do this conversion (`core/engineering/well_control_kill_sheet.py:14`, `engines/well_control.py`) |
| 2 | **HIGH** (displayed engineering value computed in UI) | `tabs/w13_Engineering_Calculator.py:5862` | `fg / 0.052` -> ppg EMW shown to the user | duplicates `core/calculator_contracts.py:533`; inconsistent single-source |
| 3 | **MEDIUM** (report output unit conversion) | `core/report_engine.py:2119` | `cost_per_foot = cpm / 3.28084` | export/report layer implements a conversion (PRODUCT_SCOPE: reports contain no formulas) |
| 4 | **MEDIUM** (dialog-layer conversions around delegated calls) | `dialogs/engineering_dialogs.py:422,426-427,773`; `dialogs/calculator_dialog.py:318,349,371,394,414,449,455` | bbl/ft->bbl/m, ft->m, AV m/min | conversions, not engineering formulas, but duplicated per dialog |
| 5 | **MEDIUM-LOW** (UI display conversions) | `tabs/w13_Engineering_Calculator.py:806-807,831,926,5424,5444,5469,5895`; `tabs/w12_Analysis.py:2950`; `tabs/w3c_section_data.py:1211` | bbl/ft->bbl/m, ROP, jet-load, TVD | values first computed by engines, then converted in the tab |
| 6 | **LOW** (import normalization) | `core/survey_file_import.py:8,27` | explicit-unit survey import ft->m (`0.3048`) | arguably required normalization of imported data; flagged by the strict "import contains no formulas" rule |
| - | not violations | `tabs/w15_Reference_Tables.py` (allowed by `tests/test_single_source_guard.py:49`), `core/ai_tools.py` spec strings, `core/method_catalogue.py:92`, `core/default_procedure_templates.py:215` (template text), comments/docstrings | labels/display | |

Clean layers confirmed by grep: `ui/` (0), chatbot (0), canonical import pipeline (0).

## B5 - Unit-conversion constants: where defined, is there one canonical module?

- **Canonical units module exists: `core/unit_manager.py`** - docstring `core/unit_manager.py:1` ("Central unit conversion used by import, UI and reports"); `UnitDefinition.to_base` multipliers from `:47` onward (`0.3048` at `:51-68,:159-166`, `42.0` at `:87`, plus 2.20462/0.158987 conversions). Used for structured field records (`UnitRecord`, `:27-44`).
- **Other definition sites** (same constants redefined): `core/well_trajectory.py:47` (`FT_PER_M = 1/0.3048`), `core/well_volumes.py:31-32`, `core/surge_swab.py:41` (derived exact), `core/hydraulics_hb_slot.py:59`, `core/hydraulics_hb_annulus_exact.py:55`, `core/cement_job_reconciliation.py:41,45`, `core/w13_hydraulics.py:21`, `core/hydraulics_workflow.py:47-48`, `core/engineering/well_control_kill_sheet.py:58`, `core/engineering/engines/well_control.py:22`, `core/engineering/engines/cement.py:25`, `core/engineering/engines/mud_volume.py:27`.
- **Verdict:** one canonical units module exists and carries structured conversions, but inline literals bypass it: `3.28084` (61 sites), `0.3048` (32), `42.0` (14), `0.052` (61). The single-source guard (`tests/test_single_source_guard.py:44-49`) does **not** include `0.052`, `3.28084`, `0.3048`, `42.0` in its canonical-constant list, so those literals are not ratcheted anywhere. No new canonicalization was made in this PR (proposal only).
