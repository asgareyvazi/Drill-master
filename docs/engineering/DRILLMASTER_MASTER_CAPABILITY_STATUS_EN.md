# DrillMaster master capability status

**Status date:** 2026-10-13 (UTC)

**Product / release label:** **PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED**

## Snapshot and authority

This is the present-tense, whole-product summary for the active working branch, not a reproduction of the earlier Product-First delivery report.

- **Branch:** `arena/72010272-drill-master` (active)
- **Reviewed starting SHA:** `274672d504072027c6eb84140657c0ea760b8fa4`, the verified remote tip before this repair. The checkout was advanced to it with a forward-only ref update; the worktree then matched the remote tree.
- **Status scope:** this update includes canonical M112/M75 regeneration, current method-count corrections, survey/plan reference parsing, M314/M317 mutable-source identity, and M314 mud-row freshness. The exact-SHA CI status below applies only to the baseline; the follow-up commit's CI is not yet verified.
- **Inventory counts:** the M700 engineering catalogue describes 58 capability domains; the current live method registry has 71 method entries; the PF product catalogue groups the GUI into 30 product areas. The M685–M700 assurance report's 70-method figure is an older historical snapshot, superseded after the P9 wellbore-stability entry was added. These are different inventories. The PF roadmap records outstanding outcomes. The PF delivery report is historical and does not override this status.

## Executive determination

DrillMaster is a broad desktop application for well data, drilling operations, engineering calculations, planning, analysis, and reporting. Many capabilities are integrated from the GUI through a canonical service or engine to persistence, provenance, and review workflows. The current codebase and test suite demonstrate substantial implementation, but **they do not demonstrate release approval, owner approval, Windows-desktop acceptance, real-data acceptance, or field qualification**.

The method registry currently records **64 IMPLEMENTED, 1 NOT IMPLEMENTED, 4 NOT SUPPORTED, and 2 OWNER REVIEW REQUIRED** entries. **None of the 71 method entries is owner-approved** (`OWNER_APPROVALS` is empty), and none is validated against field data. “Implemented” is an implementation inventory state—not proof of a complete design method, standards compliance, or suitability for operational decisions. Screening, worksheet, planning-aid, and training-aid limits remain controlling. There is no general COMPLETE or FIELD-ACCEPTED state.

## Phase Zero repair and exact-SHA evidence

At the reviewed baseline `274672d504072027c6eb84140657c0ea760b8fa4`, Source release gate run [`47634499538`](https://github.com/asgareyvazi/Drill-master/actions/runs/47634499538) failed: GitHub run metadata shows the Python 3.12 leg failed and the 3.11/3.13 legs were cancelled. The failed-step log could not be retrieved in this session (GitHub returned EOF), so no exact traceback or test totals are asserted. The Windows Release Validation run [`47634499534`](https://github.com/asgareyvazi/Drill-master/actions/runs/47634499534) succeeded at the same SHA through automated checks; this is not human desktop acceptance or proof of a signed release.

The repair uses the canonical generators, not hand-edited output: `dependency_audit.py --write/--check` now reports 26 lock entries, 199 imports, 71 method entries and zero findings; `engine_inventory.py --write/--check` refreshes the generated test-file references. The live M700 registry generator/check also produces 71 methods. Focused local M112/M75/M694 verification passed **18 tests**. New exact-SHA CI for the follow-up commit is required before calling the Source gate green; no such result is claimed here.

## Product capability map

| Product surface | Present capability | Status and boundary |
|---|---|---|
| Application shell and well context | 21 top-level tabs, shared well selection/context, navigation, and enlarged-font support. The launch probe records 630 buttons and zero dead controls on its tested tree. | Implemented and integrated in automated offscreen tests. Not Windows-desktop acceptance. |
| Well workspace | Read-only overview of 13 well areas with `OK` / `ATTENTION` / `EMPTY` and navigation to the owning screen. | It reports recorded state; it is not a full engineering validation. Calculation freshness checks at most the newest 2,000 stored results and discloses when its scope is partial. |
| Daily operations and imports | Manual DDR entry, review/correction, value lineage, Excel/PDF import and a WITSML pilot path. | Implemented paths have synthetic tests. Real confidential DDR acceptance has not been run. WITSML XSD validation is blocked by licence/dependency review. |
| Engineering calculations | Method-versioned calculation families across trajectory, hydraulics, casing, cement, mud, well control, performance, and specialist workflows. | See the method limits below and the M700 catalogue. A persisted result or passing software test is not owner or field approval. |
| Calculation History and provenance | Stored calculation cases, linked re-runs, separate readable/comparable/reproducible states, and source review for supported dependencies. | Freshness is method-specific, not universal. No historical result is silently recalculated or rewritten. |
| Operational programs (W14 v2) | Structured, insert-only program revisions, four-eyes review/approval workflow, readiness checks, and calculation references. | Stale supported references block submit/approval. `Approved` is an internal workflow state, **not** a digital signature or engineering authorization. |
| Analysis and reporting | NPT reconciliation, operational KPIs, cost semantics, calculation reports, and integrated end-of-well packages in HTML/PDF/Excel/CSV/JSON paths. | R18 evidence is synthetic. It is not field qualification or proof that a report was accepted by an operator. |
| Knowledge assistant | Offline retrieval/citation workflows; a language model is used only when configured locally. | Partial. Unreachable legacy tools are not treated as active GUI capabilities, and an assistant answer is not an engineering approval. |
| Security and governance | Authentication/authorization, audit-related workflows, backup/maintenance and unit handling exist in the product. | Partial. No encryption-at-rest or digital-signing claim is made; signing is absent from the release status. |

## Engineering scope and limits

These are bounded summaries, not substitutes for the method registry, source notes, or owner review.

| Family | Implemented scope | Critical limitation / label |
|---|---|---|
| Survey and directional planning | Survey revisions, minimum-curvature trajectory work, target/profile solvers, plan comparisons and trajectory views. | Planning aids and centreline comparisons only where labelled; no universal uncertainty model. Anti-collision/plan-versus-actual distance is **SCREENING**: no ISCWSA error model and no separation factor. |
| Hydraulics and surge/swab | Bingham, power-law and Herschel–Bulkley workflows, pressure-loss and bit-hydraulics calculations, and several concentric-annulus / surge-swab cases. | Most are **SCREENING** with stated geometry, regime and rheology limits. Transient, turbulent/rotating extensions and unverified coefficients remain blocked; do not infer coverage from a related method. |
| Well control | A calculation kit for the implemented kill, pressure, margin and kick-related cases. | **TRAINING AID — NOT FOR OPERATIONAL USE.** It is not an approved well-control program. |
| Mud and fluids | Deterministic mud evaluation, volume, mixing, weight-up, dilution and related calculations where inputs support them. | No laboratory properties are invented; a mud evaluation is not a complete mud programme or product-inventory plan. |
| Cement | Annular/pipe volumes, displacement and stacked-column hydrostatic worksheets. | **WORKSHEET**, not cement design approval. Laboratory slurry design, thickening time, UCA, centralization and gas-migration design are unsupported. |
| Casing and tubulars | Selected pipe-body burst/collapse/axial and related calculation paths. | A subset, not a complete API 5C3/connection catalogue or full casing-integrity design envelope. Licensed reference data and owner gates remain open. |
| Wellbore stability | P9 vertical-well Kirsch/Mohr–Coulomb mud-weight-window screening, including a depth-profile workflow. | **SCREENING**; vertical-well assumptions, no stress rotation/deviated-well model, and each profile row is evaluated independently without interpolation. |
| Drilling performance | Recorded bit/run rollups, ROP/MSE and drill-off analysis, and bit dull-grade recording. | Data-dependent screening; dull grade is a record, not a wear or remaining-life prediction. |
| Fishing and stuck pipe | Selected free-point, stretch, back-off, jar and fit calculations. | **SCREENING**; not a field-certified stuck-pipe prognosis. |
| Operations and economics | Recorded actual-versus-plan metrics, NPT and cost summaries with explicit units/currency semantics. | Missing data are not estimated; there is no full AFE, escalation, NPV or budget-forecasting model. Currency conversion is not assumed. |

## Source freshness, history, and program references

`core/source_freshness.py` is a read-only assessment service used by Calculation History, the Well Workspace, and W14 reference evaluation. It checks supported survey/architecture revisions, directional-plan tie-in and M368 plan references, and method-specific frozen DDR sources for M130, M133 and M314.

- Survey pins include supported `survey_source` / W13 references, root `survey_revision_id` in M318/M368 cases, and `tie_in.survey_revision_id` in directional plans. M368's `plan_revision_id` is assessed within its `plan_key`; newer revisions of another plan do not stale the case.
- M130 checks saved well/wellbore scope, run identity, DDR row fingerprints and identities, report links, bit size, footage and hours. M133 checks saved well scope and mud-report values plus report/wellbore/source identity.
- New M314 cases pin their `drilling_parameters` source row with a D87 content fingerprint and store fingerprints for all `mud_reports` rows used to gather mud weight. New M317 cases pin the mutable `cement_reports` source row and separately assess the architecture revision. Older links without fingerprints and older M314 snapshots without mud-row identities remain `NOT LINKED`; they are not upgraded using current values.
- A source change is reported; it does not silently re-run the engineering method, retarget the stored calculation, or rewrite history. Recalculation remains an explicit action producing a new linked record.
- W14 consumes the same assessment through `procedure_program.evaluate_reference`; a supported source change makes a referenced case stale and blocks readiness until reviewed. Replacement is explicit and saved as a new program revision.
- This is **not** universal DDR lineage coverage. Other DDR-derived methods and typed/incomplete inputs remain `NOT LINKED` / not assessed unless they have a verifiable source identity. `NOT LINKED` must not be interpreted as `CURRENT`.

The regression set verifies M314/M317 source changes, M368 survey/plan revisions and W14 stale-reference behavior without changing the stored case.

## Acceptance and release evidence

| Gate | Current evidence | Determination |
|---|---|---|
| Automated implementation tests | Synthetic databases and Linux offscreen Qt tests exist across the product. The current working-tree runs are listed below. | Useful regression evidence; not field or desktop acceptance. |
| Exact-commit Source CI | Baseline `274672d`: run [`47634499538`](https://github.com/asgareyvazi/Drill-master/actions/runs/47634499538) failed in the Python 3.12 leg; the 3.11/3.13 legs were cancelled. The failed-step log was unavailable, so the exact failure trace is not asserted. The follow-up commit's exact-SHA matrix is pending. | Not green until a new exact-SHA run succeeds on every matrix leg. |
| Exact-commit Windows CI | Baseline `274672d`: run [`47634499534`](https://github.com/asgareyvazi/Drill-master/actions/runs/47634499534) succeeded through automated Windows validation. | CI success only; not human Windows-desktop acceptance, signing approval, or field acceptance. |
| Supported Windows desktop acceptance (P17) | No human acceptance evidence recorded. | **PENDING.** |
| Real DDR acceptance | Confidential `08-DDR` files were not opened or used for acceptance. | **NOT RUN.** |
| Field qualification / operator approval | No field qualification or method-owner approvals recorded. | **NOT ACCEPTED.** |
| Signed release | Release remains unsigned and not release-approved. | **NOT APPROVED.** |

### Local verification evidence

- M112/M75/M694: **18 passed**; canonical dependency-audit, engine-inventory and method-registry generator checks pass. The current generator reports 26 lock entries, 199 imports, 71 methods and zero findings.
- Source-freshness / M130–M133 / M314 / M317 / M318 / M368 / D87 / History / Workspace / W14 regression: **269 passed** across the 15 targeted test files listed in the [Phase Zero audit](../audits/2026-10-13_PHASE_ZERO_SOURCE_LINEAGE_AUDIT.md). The offscreen run emitted Matplotlib/PyParsing deprecations, and D74 logged three retained `MainWindow` instances after GUI tests; these diagnostics were not suppressed.
- Phase Zero test groups ran with Python 3.11.2, pinned PySide6/shiboken6 6.8.1.1 and disposable no-op headless Qt system-library stubs because this sandbox lacks GL/EGL/D-Bus/xkbcommon system libraries. This is synthetic/offscreen evidence, not native rendering or Windows desktop acceptance. The full local repository suite has not been run on the follow-up tree.

## Open gates and priorities

1. **P-A — R-3 desktop/release acceptance:** exercise the architecture-editor remainder on the supported Windows desktop and collect exact-SHA release evidence; keep R-3 and the release label partial until then.
2. **P-B — integration:** compare saved hydraulics/hole-cleaning scenarios; add freshness only for other DDR methods with verifiable snapshots; complete directional-plan interpolation/templates and a plan-versus-actual report.
3. **P-C — product extensions:** retire or document unreachable duplicate legacy paths; add budget-versus-actual forecasting and canonical mud-programme/inventory planning only after their scope is approved.
4. **Source blockers:** turbulent/rotating/transient surge-swab, deviated-well stability, and stiff-string torque-and-drag require reviewed primary sources and/or benchmarks; do not implement from abstracts or relabel a simpler method.
5. **Licence/data blockers:** WITSML XSD validation, lawful eccentric-annulus and tubular reference data, real DDR acceptance, and LGPL-dependent references require resolution before implementation or acceptance.
6. **Owner/acceptance gates:** P1–P19 remain unapproved; ISCWSA/separation-factor scope, temperature modelling, signing, encryption, and Windows desktop acceptance need explicit owner decisions and evidence.

## Use boundary

Use each result only within its recorded method/version, scope, assumptions and state. A `SCREENING`, `WORKSHEET`, `PLANNING AID` or `TRAINING AID` result is not design sign-off. The application is not represented as field-qualified, standards-certified, signed, or release-approved. Qualified engineering review and independent validation remain necessary for any operational use.

## Related records

- [Product capability catalogue — PF](DRILLMASTER_PRODUCT_CAPABILITY_CATALOGUE_PF.md)
- [Product roadmap — PF](DRILLMASTER_PRODUCT_ROADMAP_PF.md)
- [Engineering capability catalogue — M700](DRILLMASTER_COMPLETE_ENGINEERING_CAPABILITY_CATALOGUE_M700.md)
- [Method registry — M700](DRILLMASTER_METHOD_REGISTRY_M700.md)
- [User workflows](DRILLMASTER_USER_WORKFLOWS.md)
- [Historical PF delivery report](../mission-reports/PF_PRODUCT_FIRST_TRANSFORMATION_DELIVERY_REPORT.md)
