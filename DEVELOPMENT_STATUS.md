# DrillMaster Development Status

Last updated: 2026-12-08
Authoritative base branch: `arena/72010272-drill-master`
Current recorded base commit: `801d239bc056e23bdf447ba0d26526d1068ba647`
Target: production-ready standalone Windows desktop application

## Product Boundary

DrillMaster remains a fully standalone product. It must not import, package, or share an internal runtime package with DrillAI or Prog-Proc.

In scope: local Windows/PySide6/SQLite operation, DDR, operation/time/NPT/cost coding, manual entry, Excel/CSV import, report analysis, operations and real-time charts, deterministic engineering calculations, Field/SI conversion, and an internal assistant over DrillMaster data.

Out of scope and frozen pending a separate owner decision: drilling-program generation, procedure generation, general external-document AI, web/PostgreSQL/Docker architecture, and unapproved side tools.

## Git and Release Policy

- Never commit directly to `main` or `arena/72010272-drill-master`.
- Use one small, single-purpose branch and pull request per change.
- Add or update tests for executable behaviour changes.
- Do not merge a pull request without owner approval.
- Do not delete existing code without owner approval; freeze out-of-scope code first.
- Do not change Python constraints, dependencies, database schema, or packaging without explicit approval.
- Update this file in every development pull request.

## Completed Work

| Phase | Pull request | Result | Evidence |
|---|---:|---|---|
| Phase 0A: Windows pytest workflow | #9 | Merged | Squash commit `801d239bc056e23bdf447ba0d26526d1068ba647` adds `.github/workflows/tests.yml`. |

## CI Baseline

The first complete Windows/Python 3.11 pytest run on PR #9 completed on 2026-12-08 and failed after approximately 1 hour 13 minutes with exit code 1. The workflow successfully produced and retained the JUnit artifact `windows-py311-pytest` (165 KB, SHA-256 `0b0c03286bd2e23444304ce6ba711ea69cede28803e223178c25b82402385e81`). This proves the workflow itself reaches and executes the suite; the inherited test baseline is not green.

The existing Windows release gate passed on the same pull request. Existing Linux source-gate jobs failed or were cancelled. Therefore a passing packaging/release smoke gate must not be treated as proof that the complete source suite is green.

Exact Windows pass/fail/error/skipped totals are not committed yet because they currently exist only inside the CI JUnit artifact. The next CI-baseline PR must extract those counts into durable repository evidence before fixing failures. A pre-existing base failure is never a valid reason to stop a phase; it must be recorded, classified, and handled in a focused follow-up PR.

## Open Pull Requests at This Baseline

| PR | Purpose | Status decision |
|---:|---|---|
| #7 | Large read-only audit and generated evidence | Do not merge as one unit. Reuse verified findings through small focused PRs after review. |
| #8 | Product-boundary guard | Review and rebase after Phase 0 baseline recording. Do not merge until its source checks and scope are re-audited. |

## Verified High-Priority Findings

The current audit evidence identifies these priorities:

1. The full test baseline is red even though the Windows release gate is green.
2. Formula and conversion logic exists outside the target `core/engineering` and canonical unit layers. No new formulas may be added outside the canonical core.
3. Procedure/program workflow code exists in the repository although program/procedure generation is outside DrillMaster scope. It must be frozen before any approved removal; existing code is not to be deleted in this phase.
4. DDR, import, chart, engineering, assistant, backup/restore, and Windows packaging surfaces already exist, but each requires acceptance against the current product scope rather than being assumed production-ready from file presence.
5. `DEVELOPMENT_STATUS.md` did not exist on the Phase 0 base and is introduced now as the durable status record.

## Delivery Roadmap

| Phase | Scope | Exit condition |
|---:|---|---|
| 0B | Durable CI baseline and failure classification | Exact test totals and each non-passing test classified with reproducible evidence. |
| 1 | Product-boundary guard and out-of-scope freeze | Automated boundary tests pass; program/procedure and unapproved side tools cannot expand or appear as supported DrillMaster features. |
| 2 | DDR and coding | End-to-end DDR CRUD, IADC/custom operation-time-NPT-cost coding, validation, reconciliation, and persistence tests pass. |
| 3 | Unit and formula architecture | Field/SI conversions use the canonical unit service; engineering formulas live once in `core/engineering`; guard tests prevent regressions. |
| 4 | Excel/CSV import and report analysis | Review, normalization, validation, atomic persistence, error recovery, and cross-well analysis pass against clean and dirty fixtures. |
| 5 | Operations and real-time charts | Chart datasets, units, missing values, well scope, refresh, and export behaviour pass deterministic tests. |
| 6 | Engineering calculators | Hydraulics, torque and drag, casing, well control, trajectory, and rheology pass independent reference, boundary, warning, and persistence tests. |
| 7 | Internal assistant | Answers only from local DrillMaster data or deterministic engines, cites report/date, flags missing data, and never calculates numbers in the LLM layer. |
| 8 | Windows production release | Installer works without system Python; clean install, upgrade, uninstall, database migration, backup/restore, and full user journey pass on Windows. |

## Immediate Next Actions

1. Make CI publish exact JUnit totals and failing node IDs as durable baseline evidence.
2. Rebase and audit the product-boundary guard as a focused Phase 1 PR.
3. Fix real code defects separately from stale generated snapshots and environment failures.
4. Begin DDR and coding acceptance only after the baseline and boundary gates are durable.

## Production-Ready Definition

DrillMaster is ready for use only when required Windows checks are green, deterministic calculations are independently verified, no UI/import/export/assistant layer owns formulas, local data survives upgrade and backup/restore, the installer runs on a clean supported Windows machine without Python, and a complete well-to-DDR-to-import-to-analysis-to-calculation-to-report journey passes with traceable evidence.
