# Engineering methods and limitations

Scope: the calculation and data-ingestion methods that DrillMaster exposes to users after M53–M55, with their version strings, units, assumptions and limits. The method and version strings below are quoted from the code (`METHOD`, `*_VERSION` constants). If this document and the code disagree, the code is authoritative and this document is out of date.

**Release status:** UNSIGNED and NOT RELEASE-APPROVED. None of the methods here has field, regulatory or third-party certification. Anything labelled SCREENING is a planning or check aid. It is not a design approval.

## General rules (all methods)

* No invented values. A missing input produces an explicit *unavailable* state. It never becomes a zero or a default.
* Units are never mixed silently. Survey depths are stored in metres. Feet are converted with exactly 0.3048, and only when the unit is known.
* Azimuth references (true or grid north) are recorded as stated and **never converted**. No CRS or convergence correction exists in the product.
* Currencies are never summed together. A mixed-currency scope reports `total_actual = None` and raises a `COST_CURRENCY` alert.
* Calculation results carry method, version, inputs and warnings. Saved records are append-only.

## Directional

| Method | Version / method string | Module |
|---|---|---|
| Minimum curvature (canonical) | `TrajectoryCalculator.calculate` | `core/engineering/engines/trajectory.py` |
| Survey file import | `M55 survey file import v1` | `core/survey_file_import.py` |
| Well plan designer | `M55 plan designer v1`, "Minimum curvature (canonical TrajectoryCalculator); constant-curvature arcs" | `core/well_plan_designer.py` |
| Plan vs actual, offset screening | `M52 centre-to-centre screening v1` | `core/trajectory_compare.py` |
| Legacy anti-collision screening | "Linear-interpolated 3D centerline separation screening" | `core/engineering/engines/anti_collision.py` |

**Survey import (M55)**
* Reads CSV, TXT, DAT (comma, semicolon, tab, pipe, or two or more spaces) and XLSX (with sheet selection).
* Header aliases cover MD, inclination and azimuth. The depth unit comes from the header (`MD (ft)`, `MD [m]`, …) or from the user. A missing unit, or a conflict between the header and the user's choice, **blocks the import**.
* Rows are validated by the canonical `core.survey_records.prepare_surveys`:
  * finite numbers;
  * inclination 0–180°;
  * MD strictly increasing.
* The importer also requires azimuth in [0, 360).
* Every rejected row is reported with its source row number and reason. If two rows claim the same MD and one of them is invalid, both are rejected; the importer does not pick one silently.
* Nothing is persisted. The accepted stations are only placed into the editable survey table.

**Plan designer (M55)**
* Segments are *hold* (length), *curve* (target inclination and azimuth at a DLS in deg/30 m) and *hold to TVD*.
* Curves are constant-curvature arcs. Stations are sampled by spherical interpolation of the tangent vector, then the canonical calculator integrates them, so the plan uses exactly the same MinCurv as surveys.
* Verification: an independent closed-form J-profile check gives R = 30/DLS(rad). For KOP 500 m, build to 30° at 3°/30 m and hold to TVD 1500 m:

  | Quantity | Value |
  |---|---|
  | End of build MD | 800 m |
  | End of build TVD | 786.4789 m |
  | End of build HD | 76.7618 m |
  | TD MD | 1623.9032 m |
  | HD | 488.7134 m |

  The designer reproduces these values (`tests/test_m55_directional.py`).
* A breach of the DLS limit is **warned, never clipped**.
* Target check (M62, `M72 plan designer v3`): the closest point on the **continuous minimum-curvature path**. Between stations the path is the circular arc p(θ) = p1 + R(sin θ·t1 + (1−cos θ)·n), R = L/β, n the unit normal towards t2 (straight line when β → 0); each interval is sampled and refined by golden section. The closest station is reported alongside. A target without a radius is never reported as hit. Validated against the planar closed form HD = R(1−cos θ), TVD = KOP + R sin θ, and the arc reproduces the canonical MinCurv station positions to 1e-6 m.
* Safeguards (M62): non-finite inputs, an antiparallel curve (dogleg ≈ 180°, undefined arc plane) and an impossible hold-to-TVD are explicit errors.
* Limitations:
  * no tangent-to-target solver;
  * no turn-rate-only segments;
  * no plan versioning model (see the capability matrix);
  * the output is a planning aid, not an approved plan. The CSV header says so.

**Plan vs actual and offsets (M52, reused by M55)**
* Uses the exact MinCurv arc and continuous closest approach.
* Reports high-side and right-side (HL/RL) deviation along the well.
* **SCREENING — NO ISCWSA UNCERTAINTY — NOT APPROVED (centre-to-centre).** Separation factor and ellipse clearance are not computed, because no uncertainty data or validated error model exists.
* welleng ISCWSA error models remain owner-gated.

## Drilling engineering engines (pre-existing; audited in M53–M60, not changed)

| Engine | Method string | Label |
|---|---|---|
| Casing | API TR 5C3 pipe-body subset (Barlow + four-regime + fyax + VME; capped-end r2; transition F r3) | Subset only; connections, tri-axial design factors and ductile-rupture models are not implemented (see the module docstring) |
| Cement | Oilfield capacity (D²/1029.4) + stacked column hydrostatic; balanced plug `M52 balanced plug v1` | Balanced plug is SCREENING. No slurry data is invented |
| Torque & drag | Johancsik soft-string (SPE 11380) | SCREENING; no stiff-string model; no LGPL code used |
| MSE | Teale (1965) Mechanical Specific Energy | |
| Well control | IWCF / IADC well-control manuals; Bourgoyne et al. | Training and check aid; not a kill-sheet approval |
| Fishing | Legacy free-point/stretch chart approximations | SCREENING |
| Mud volume | Mass/volume balance; no hidden defaults | |
| Hydraulics | `core/hydraulics_engine.py` | Pre-existing; not re-validated in M53–M60 |

## Operations and dashboard (M53)

* The KPIs come from `core/operations_dashboard.build_snapshot`. Each KPI declares its definition, unit, source table and freshness (latest report date).
* Rates such as ROP, NPT % and cost per metre are computed only when the numerator and denominator are both known and positive. Otherwise the KPI is *unavailable*.
* Footage ignores negative depth progress.
* Alert thresholds:
  * `NPT_HIGH`: NPT share above 20 %;
  * `COST_OVER_AFE`: actual cost above the AFE in the same currency;
  * `COST_CURRENCY`: more than one currency in scope.

## DDR ingestion (M54)

| Component | Version | Behaviour |
|---|---|---|
| Generic PDF tables | `M54 generic PDF tables v1` | Detects scanned pages (no text layer) and reports them. Excludes headers and footers by page margin. Joins tables that continue over pages when their header repeats. Joins ruled headerless continuations. Merges wrapped cells. |
| OCR | — | Not available. No local OCR engine is installed, so scanned pages show "OCR unavailable" and are not guessed. |
| Report profiles | `M54 report profile v1` | Immutable, append-only versions holding operator, format, header aliases, column maps and units. The profile resolves the field. A unit in the column header beats the profile unit. Aliases may only target canonical fields (`core.canonical_schema.FIELD_SPECS`). |

Fields stored in profiles but **not yet applied** by the importer (PARTIAL): `date_formats`, `table_rules`, `continuation`, `confidence_threshold`.

Document-to-well matching is a suggestion only. Every imported value goes through the review workspace (source, page, original value, normalized value, unit, mapping, confidence, warning, decision) before it is saved.

## DDR profile rules (M61, `PROFILE_RULES_VERSION = 1`)

* Dates: the profile's `date_formats` are tried in order on textual date fields. Exactly one resulting calendar date is accepted (formats that agree are not ambiguous). No match, or two formats giving different dates, sets the value to empty and adds a review item quoting the original string and every reading. The day/month convention is never inferred. Without a profile the canonical parser is unchanged.
* Table rules: `stop_markers` ignore the marker row and every later row of that table; `skip_rows_containing` ignores matching rows; `skip_tables_containing` ignores a whole table. Matching is case-insensitive substring on the joined row (or table name and headers). Each ignored row or table is a review warning with the rule, profile key/version, value and page/row source.
* Continuation: when the profile disables it, tables on consecutive pages are never joined and no header-less carry-over is applied.
* Confidence threshold: acceptance-eligible ≥ threshold; review band [min(0.70, threshold), threshold); low below that. Values in a needs-review state are never bulk-accepted. Without a profile the historical 95 % / 70 % bands apply.

## Calculation history (M67)

* Read-only adapters; the source records are never changed. Recalculation uses each engine's own `recalculate_from_snapshot` on the frozen snapshot and the shared `classify_verification`; a method change is flagged, and a recalculation is stored only as a new `calculation_cases` row whose note names the original record and verification status.
* W13 cases (M63) capture what the calculator page shows; W13 calculators have no per-method version, which the case label states.

## Survey revisions, plan tie-in and target solver (M72)

- **Survey revisions** (`core/survey_revisions.py`, `SURVEY_REVISION_VERSION = "M72 survey revision v1"`):
  numbered per well, insert-only (storage trigger), stations stored canonically (MD m, angles deg) with the
  declared source unit (m or ft; ft = 0.3048 m exactly), azimuth reference (true/grid/magnetic, default true)
  and depth datum. A missing datum or an unknown unit or reference is refused; no azimuth or datum conversion is
  performed, and a replace/append/branch revision whose reference or datum differs from its parent is refused.
  Modes `initial`/`replace`/`append`/`branch` with `parent_id`; the SHA-256 of the canonical stations and the minimum-curvature result (`core.well_trajectory`) are stored with the revision.
- **Plan tie-in** (`PLAN_VERSION = "M72 plan designer v3"`): a plan may pin a survey revision station through
  `inputs.tie_in` (`survey_revision_id`, `survey_sha256`, MD/inc/azi/TVD/N/E). Saving checks that the revision
  belongs to the well (and wellbore), that its SHA-256 still matches and that the tie-in is one of its
  stations (1e-6). The designed path is offset so its first station sits at the tie-in TVD/N/E; VS is
  recomputed. An unavailable pin refuses to design; it never falls back to the surface. v2 plans verify as
  METHOD CHANGED with numerically identical stations.
- **Build-hold solver** (`SOLVER_VERSION = "M72 build-hold target solver v1"`), closed form, vertical tie-in
  only: R = 5400/(pi*DLS); V = target TVD - KOP TVD; H = horizontal offset; d = hypot(R - H, V);
  inclination = atan2(V, R - H) - acos(R/d); tangent = sqrt(d^2 - R^2); azimuth = atan2(dE, dN).
  Infeasible (with the reason, no plan) when d < R, V <= 0, inclination > max_inc, KOP above the tie-in,
  DLS <= 0, non-finite input or a non-vertical tie-in. Golden: KOP 500 m, 3 deg/30 m, target N -300 E 300
  TVD 1400 m gives 30.0 deg at 135.0 deg and TD 1623.903201 m (miss 3e-13 m).
- **Target checks in plan vs actual**: closest approach of the actual path to each 3D target
  (`trajectory_compare.closest_point`), distance and hit within the target radius; without a radius, hit is
  not judged. Labelled SCREENING; offsets are never fabricated.

## Calculator contracts and history statuses (M73)

- `core/calculator_contracts.py` (`CONTRACT_REGISTRY_VERSION = "M73 calculator contracts v1"`): stable ID,
  schema version, method ID/version, field IDs and canonical units bound to the W13 form labels. First
  contract: Volume > Quick Calc (`M73 pipe capacity v1`, capacity ID^2/1029.4 bbl/ft, displacement
  (OD^2 - ID^2)/1029.4 bbl/ft, reusing `AdvancedHydraulicsEngine`).
- Verification re-runs the current method: MATCH/DIFFERENT within the display rounding of each result
  (0.5 x 10^-decimals); results never stored are listed as not compared. Cases without a method version
  (before M73) or whose version is no longer available are NOT_REPRODUCIBLE; missing or rejected inputs give
  UNREADABLE.
- History shows three separate statuses (readable / comparable / reproducible with the reason) and a
  unit-safe numeric comparison: values in different units are listed as UNIT MISMATCH and never converted.
  Filters and paging (200 per page) run in the database; the text filter matches name and method.

## Well architecture (M74)

- `core/well_architecture.py` writes `M74 well architecture v3 (typed float equipment)`
  revisions. The original v1 and v2 validators remain available for History replay; old immutable rows are not
  rewritten or silently revalidated with v3. New component hashes cover typed completion type, depth, optional
  length/OD, label, color and OD-source status. Missing dimensions stay null.
- Revisions cover sections, casing, liners, tubing, shoes, formations, typed completion equipment and cement
  (TOC), bound to a wellbore and optionally a survey revision; component SHA-256 is checked on read. Validation
  errors refuse saving; unknown inputs are warnings and are not judged.
- W3b renders the selected revision through the existing schematic renderer. Revision comparison reports component
  changes and pinned cases for any explicitly selected pair (not just adjacent revisions). The selected immutable
  revision can be exported as JSON or as a revision-bound PNG/SVG/PDF drawing with revision identity, well scope,
  component SHA-256 and an explicit unsigned/not-an-approval notice. The export hash covers components only and is
  not a digital signature.
- Cement annulus remains a WORKSHEET: TOC-to-cement-bottom intervals split at outer-string boundaries; cased
  intervals use outer-string ID, open hole uses the recorded or explicitly entered hole size, caliper and excess
  remain declared inputs, and an unknown size leaves the interval volume empty (never zero). Capacity reuses
  `AdvancedHydraulicsEngine.calc_annular_capacity_bbl_ft`. Saved worksheets are cases pinned to the architecture
  revision ID and SHA-256; they are NOT REPRODUCIBLE from History (no worksheet contract).

## Engine inventory, labels and specialist methods (M75, M76, M79)

- `docs/engineering/ENGINE_INVENTORY.md` is generated from the source (`tools/quality/engine_inventory.py`)
  and checked by a test. Formula mutants (bit pressure drop, HHP, jet velocity, capacities, Fann PV, Teale MSE)
  are in `tools/quality/mutation_m70_m76.py`.
- Casing remains the TR 5C3 pipe-body subset (no connection ratings, no triaxial design envelope); torque and
  drag remain Johancsik soft-string SCREENING; the kill sheet shows a TRAINING AID notice on its page.
- `core/specialist_methods.py`: a method may be implemented only when reference, licence, inputs/units,
  limits, independent benchmark and approval are all met. ISCWSA error model and the pwptemp temperature
  model are OWNER REVIEW REQUIRED (licence); stiff-string T&D is NOT IMPLEMENTED (no benchmark).

## Survey references and conversions (M85)

- Every revision stores its azimuth reference (`true`, `grid`, `magnetic` or unknown), depth datum, source and a
  SHA-256 of its stations. The hash is checked on every read; a mismatch reads `HASH MISMATCH` (history:
  `UNREADABLE`). It is never silently recomputed.
- Conversions use explicit values only: true = magnetic + declination (east positive) and true = grid +
  convergence (positive when grid north lies east of true north). There is no online or model lookup. An unknown
  reference is never treated as true north. A conversion is a **new** revision that names its parent, the value,
  its source and the convention.
- NOT IMPLEMENTED: depth-datum shifts (no TVD-offset field) and CRS transforms. Mixing datums or references
  is refused.

## Directional solver (M86)

- Build-hold to a target from a tie-in that may be inclined: R = 5400/(π·DLS) (DLS in °/30 m, R in m),
  hold = √(ρ² − R²), φ = (atan2(a, R − b) − acos(R/ρ)) mod 2π. Build/drop/hold/turn segments are checked
  against DLS and inclination limits; targets carry a radius and TVD.
- An infeasible case returns a structured reason (`INSIDE_TURN_RADIUS`, `TURN_TOO_LARGE`, `TARGET_BEHIND`, …),
  never a plan. Independent goldens: build-hold TD 1623.903201 m, J-profile VS 488.7133898 m.
- Plan vs actual and closest approach are labelled **SCREENING — NO ISCWSA UNCERTAINTY — NOT APPROVED**.
  No separation factor is computed.

## W13 calculator contracts (M87) and history lineage (M88)

- 7 calculators have a full contract (IDs, method version, semantic field IDs, units, validation, recalculation
  adapter, validation cases). The other 20 are `NOT_SUPPORTED`: their cases are stored as captured and are NOT
  REPRODUCIBLE.
- Cases and history records are immutable. A re-run, clone or recalculation is a new linked record. The
  verdicts are MATCH / DIFFERENT / NOT_REPRODUCIBLE (method version no longer available) / UNREADABLE. A
  link whose method version differs from the original is annotated "METHOD CHANGED". Comparison is
  unit-aware: values in different units are never compared numerically.

## Casing and cement against an architecture revision (M89)

- Casing checks record the architecture revision they used and mark each value as derived, user-entered or
  unknown (API TR 5C3 pipe-body subset). Yield is never inferred from the grade name.
- Cement stays a **WORKSHEET**: segment geometry per outer boundary. A declared excess applies to open-hole
  intervals only; an unknown hole size gives an unknown volume (never zero). Cement re-run: NOT IMPLEMENTED.

## Engine qualification (M90)

Per-engine regressions for hydraulics, mud, bit, MSE, casing, cement, T&D, well control, fishing and
directional. Documented deviation for owner review: 7.48 vs 7.48052 (gal/ft³ rounding).

## Operational analysis (M91, W12 → Operational analysis)

- Daily footage = depth at 24:00 − depth at 00:00 (a decrease is reported INVALID). Day ROP = footage / drilling
  hours. Summary ROP is time-weighted: Σ footage / Σ drilling hours over the days where both are known, with
  the count of such days shown.
- A sum with any unknown member is unknown, not a partial total. Missing ≠ 0.
- Activities are mapped by `ActivityMapper`. Only learned or exact code matches are trusted; fuzzy or
  description matches are shown as `UNCERTAIN`. Mapping is memoised per analysis call (M95); results are
  identical to unmemoised mapping (tested).
- Costs are grouped per currency (no FX, no mixing). MSE trends are shown as saved, with no interpolation. Plan vs
  actual: PARTIAL.

## Method catalogue (M92) and report provenance (M93)

- Help → Method catalogue lists 54 methods (M106; 53 before, the earlier "52" was stale) with ID, status, version, reference, licence, limits, approval and
  blocker. Every entry reads "NOT APPROVED — OWNER REVIEW REQUIRED". There is no approve action.
- EOWR/well/plan/daily/analysis reports (HTML, PDF via QTextDocument, Excel, CSV; LTR/RTL) carry scope, sources,
  revisions (or "none recorded"), methods and the label **UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED**.
  The professional 16-sheet batch export is not yet routed through provenance (PARTIAL).

## Persistence guarantees (M96)

- Foreign keys are enforced on every connection (WAL, busy timeout). Deleting a company, project, well, section
  or report through the application removes or unlinks every reference in one audited transaction; a refused
  or failing delete changes nothing.
- History tables (plan, survey and architecture revisions, calculation cases, lineage links) reject UPDATE, a
  replacing INSERT and a direct DELETE at storage level. They leave only with their well's cascade. Well-less
  calculation cases cannot be deleted.

## M361–M400 methods (M392)

Every method below stores a calculation case with the declared inputs, their SHA-256 and the method version, and
replays from Calculation History (MATCH / DIFFERENT / NOT_REPRODUCIBLE / UNREADABLE). A missing input is NOT
ASSESSED, never 0. Help → Method catalogue now lists **62** methods (the M106 count of 54 plus 8 calculation-case
services); every entry stays "NOT APPROVED — OWNER REVIEW REQUIRED".

- **Hydraulics workflow (M366, SCREENING).** W13 circulating-system engine: losses per group, bit ΔP, TFA, HHP, HSI,
  jet velocity, impact force, annular velocity; ECD only when the annular geometry is complete; pump-limit check
  only against an entered limit; flow-rate and nozzle sensitivities; plan vs actual only with a declared tolerance.
  Refused until the displayed inputs are confirmed. Surface losses NOT ASSESSED without surface geometry. P8 kept.
- **Hole cleaning (M370, SCREENING).** CCI = K·AV·MW/400 000 with K = 511^(1−n)·θ300, n = 3.32·log10(θ600/θ300);
  ≥ 1 GOOD, ≤ 0.5 POOR; NOT APPLICABLE above 35°.
- **Survey plan vs actual (M368, SCREENING).** The plan's stored stations are interpolated by minimum curvature;
  right / high / distance per actual station; targets HIT / MISS against their declared radius. Centreline only;
  a datum or azimuth-reference mismatch is refused, never converted (P10).
- **Anti-collision (M369, SCREENING).** `closest_approach_3d` gives the geometric minimum next to the equal-MD
  pairing; no uncertainty, no separation factor (P19).
- **Torque and drag (M367, SCREENING).** Johancsik soft string, segments ≤ 5 m, D93 v2 buckling onset; benchmarks
  in `tools/quality/benchmark_m396.py` are independent closed forms.
- **Casing axial loads and wear (M371, SCREENING).** A_s = π/4 (OD² − ID²); σb = E·OD/2·DLS·π/180/1200;
  ΔF_T = −E·α·ΔT·A_s; ΔF_B = 2ν(A_i ΔP_i − A_o ΔP_o) (both ends fixed); σ = F/A_s + σb; worn wall
  t(1 − wear/100) into `CasingEngine` burst and collapse (0.875 wall tolerance still applied). E, α, ν declared; a
  partial sum is not a total. Pipe body only: no triaxial envelope, connection rating or casing buckling (P12, P18).
- **Drill-off test (M372, SCREENING).** Dupriest & Koederitz (SPE 92194): steps sorted by WOB; slope dROP/dWOB per
  interval; founder = lower step of the first interval below `fraction` × the first interval's slope (fraction and
  RPM tolerance are declared and stored); MSE per step through `MSEEngine` (Teale, 120π); drilling efficiency =
  CCS/MSE only with a declared CCS. Refused when RPM varies beyond the tolerance or ROP does not rise at first.
- **Volumetric method (M373, TRAINING AID — P11).** G = ρ[pcf]/144 psi/ft (exact; no gallon divisor),
  H = G/C psi/bbl, ΔV = Pw·C/G; cycle k holds SICP + Ps + k·Pw; migration = (ΔP/Δt)/G. The table stops at the first
  cycle above a declared casing limit. Single bubble, constant capacity, no gas law, no lubricate-and-bleed.
- **Replay tolerances (M388).** Absolute, per unit, repeatability only: adds `in` 1e-6, `ft/h` 0.01,
  `psi/bbl` 1e-4; every unit an M361–M400 adapter reports is listed (tested).

## M401–M460 methods

Four calculation-case services were added. The method catalogue now has 66 entries, and every entry stays "NOT APPROVED — OWNER REVIEW REQUIRED".

- **R-HYD-2 HB annulus (M416, SCREENING).** Concentric annulus as a narrow slot (Dh = Do − Di), allowed only for κ = Di/Do ≥ 0.3. At κ = 0.3 the Newtonian slot under-predicts the exact concentric flow by 2.25 %.
  - **Laminar.** Exact HB slot solution, solved for τw by bisection.
  - **Generalised Reynolds number.** Re_G = 12ρV²/τw,lam.
  - **Transition.** Published transition bands with a linear blend.
  - **Turbulent.** Colebrook on Dh.
  - **Inputs.** τ0, K and n are declared. They are never fitted inside the method, and `core/mud_engineering.py` still reports the HB fit as NOT ASSESSED.
  - **Not modelled.** Eccentricity, pipe rotation, tool joints, cuttings and temperature.
  - **Relation to the legacy engine.** The legacy W13 hydraulics engine is unchanged. Its HB option is still a power-law plus yield-stress screening approximation, and it says so in its own warning. M416 is a separate method and is not a replacement for it.
- **Surge / swab (M420, SCREENING, quasi-steady).**
  - **Model.** Closed-end string, Q = v_p·πDi²/4. Burkhardt effective velocity V_f + K_c·v_p, with K_c declared. For a Newtonian laminar slot, K_c = 0.5 equals the exact Couette–Poiseuille result.
  - **Section losses.** Computed by M416.
  - **Total.** The total is the sum over sections, and a partial sum is never reported as a total.
  - **EMW.** MW ± ΔP/((12/231)·TVD), and only when TVD is declared.
  - **Not implemented.** The open-ended string. No transient model is provided.
  - **Relation to the legacy surge.** The legacy W13 "📉 Surge/Swab" (Bingham / power-law with a fixed 0.45 clinging factor) is unchanged and separate. Consolidation is backlog `BL-SS-CONSOLIDATE`.
- **CCI provenance (M422).** `M366 v2` stores the CCI value, class and inputs as case fields: lowest annular velocity and its section, θ600, θ300, K, n and inclination. `M366 v1` cases replay unchanged.
  - **Correction to M400 catalogue row 16.** CCI value and class were already stored since `70fa14b`; only the provenance fields were missing.
- **Fitted drill-off (M423, SCREENING).** ROP = a + b·WOB + c·max(WOB − W*, 0), a continuous hinge fitted by least squares over W* with at least two steps per side.
  - **Founder.** Reported when b + c < r·b, with r declared.
  - **Outlier flags.** A step is flagged when |r_i| > 3·s₍ᵢ₎, where s₍ᵢ₎ is the leave-one-out scale. The pooled scale cannot flag anything for n ≤ 12.
  - **Limitation.** Least squares is not robust. A gross outlier near the knee can capture the breakpoint (tested). M372 is unchanged.
- **IADC dull grade (M427, RECORD).**
  - **Validation.** The eight fields are checked against the stored IADC code set, with bit-type gating.
  - **Trend.** Saved grades of a well, ordered by depth out.
  - **Not implemented.** Remaining-life or wear prediction (`BIT_DULL_GRADE_RECORD_NOTE_M427.md`).

