# DrillMaster master capability status

**Status date:** 2026-10-13 (UTC)

**Product / release label:** **PARTIAL — UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED**

## Snapshot and authority

This is the present-tense, whole-product summary for the active working branch, not a reproduction of the earlier Product-First delivery report.

- **Branch:** `arena/72010272-drill-master` (active)
- **Committed baseline reviewed:** `e2e1ee496d6e507226604598721d6794286466d7`
- **Working-tree boundary:** the review also includes uncommitted M130/M133 DDR-source freshness and scope checks, their tests, and related documentation. Local results below apply to that working tree. The CI evidence refers to the committed baseline only; no CI run for these uncommitted changes is claimed. A document cannot name the commit that eventually contains itself.
- **Detail sources:** the M700 engineering catalogue describes 58 capability domains; the method registry lists 71 method entries; the PF product catalogue groups the GUI into 30 product areas. These are different inventories. The PF roadmap records outstanding outcomes. The PF delivery report is historical and does not override this status.

## Executive determination

DrillMaster is a broad desktop application for well data, drilling operations, engineering calculations, planning, analysis, and reporting. Many capabilities are integrated from the GUI through a canonical service or engine to persistence, provenance, and review workflows. The current codebase and test suite demonstrate substantial implementation, but **they do not demonstrate release approval, owner approval, Windows-desktop acceptance, real-data acceptance, or field qualification**.

The method registry currently records **64 IMPLEMENTED, 1 NOT IMPLEMENTED, 4 NOT SUPPORTED, and 2 OWNER REVIEW REQUIRED** entries. **None of the 71 method entries is owner-approved** (`OWNER_APPROVALS` is empty), and none is validated against field data. “Implemented” is an implementation inventory state—not proof of a complete design method, standards compliance, or suitability for operational decisions. Screening, worksheet, planning-aid, and training-aid limits remain controlling. There is no general COMPLETE or FIELD-ACCEPTED state.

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

`core/source_freshness.py` is a read-only assessment service used by Calculation History, the Well Workspace, and W14 reference evaluation. It checks supported survey/architecture revision links and the method-specific frozen sources for M130 bit-run cost cases and M133 mud evaluations.

- M130 checks the saved well/wellbore scope, run identity, DDR row fingerprint and identities, report links, bit size, footage, and hours.
- M133 checks the saved well scope and the mud-report values plus report, wellbore, and source identity. If a source has moved across scope, its values are not disclosed as though they still belonged to the calculation.
- A source change is reported; it does not silently re-run the engineering method, retarget the stored calculation, or rewrite history. Recalculation remains an explicit action producing a new linked record.
- W14 consumes the same assessment through `procedure_program.evaluate_reference`; a supported source change makes a referenced case stale and blocks readiness until reviewed. Replacement is explicit and saved as a new program revision.
- This is **not** universal DDR lineage coverage. Other DDR-derived methods need their own verifiable immutable source snapshots. Typed or incomplete inputs remain `NOT LINKED` / not assessed. A status of `NOT LINKED` must not be interpreted as `CURRENT`.

The focused regression test also verifies that a changed M133 source makes a W14 program `ATTENTION`, appears as stale in readiness, and blocks submission without changing the stored case.

## Acceptance and release evidence

| Gate | Current evidence | Determination |
|---|---|---|
| Automated implementation tests | Synthetic databases and Linux offscreen Qt tests exist across the product. The current working-tree runs are listed below. | Useful regression evidence; not field or desktop acceptance. |
| Exact-commit Source CI | Run `47500601216` was cancelled/incomplete at the Python 3.12 60-minute limit; Python 3.11 and 3.13 passed, while the 3.12 outcome is unknown. | Not a fully green matrix. |
| Exact-commit Windows CI | Run `47500601127` succeeded with an unsigned result (`tests=1894/1898`, lifecycle `PASS`, signing `UNSIGNED`). | CI success only; not a human Windows-desktop acceptance. |
| Supported Windows desktop acceptance (P17) | No human acceptance evidence recorded. | **PENDING.** |
| Real DDR acceptance | Confidential `08-DDR` files were not opened or used for acceptance. | **NOT RUN.** |
| Field qualification / operator approval | No field qualification or method-owner approvals recorded. | **NOT ACCEPTED.** |
| Signed release | Release remains unsigned and not release-approved. | **NOT APPROVED.** |

### Working-tree verification performed for this status

- Source freshness / M130 / M133 / Workspace / W14 regression set: **66 passed** across `test_m130_bit_runs.py`, `test_m133_mud_engineering.py`, `test_source_freshness_p2.py`, `test_well_workspace_p2.py`, and `test_procedure_stale_p16.py`.
- Additional targeted groups passed: **34** NPT/package/report tests, **42** W14/cross-module workflow tests, and **271** knowledge/citation tests. These are separate invocations, not an aggregate or full-suite count; the W14 group overlaps the primary regression set.
- Ruff on the changed Python files and `git diff --check`: **passed**.
- The 66-test offscreen run emitted 14 matplotlib/Pyparsing deprecation warnings and a D74 diagnostic reporting two retained `MainWindow` instances. This lifecycle observation remains subject to the pinned PySide6 6.8.1.1 policy.
- These local checks used Python 3.11 and the sandbox's headless Qt stubs. They do not establish native Windows GUI acceptance. The complete repository test suite was **not** run against this uncommitted working tree.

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
