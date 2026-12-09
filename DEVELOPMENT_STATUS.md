# DrillMaster Development Status

Last updated: 2026-12-08
Authoritative base branch: `arena/72010272-drill-master`
Current recorded base commit: `c49f9488bd2c081751a6b044723d7fcd906c00bc`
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
| Phase 0B: durable status record | #10 | Merged | Squash commit `c49f9488bd2c081751a6b044723d7fcd906c00bc` adds this file. |

## CI Baseline

The first complete Windows/Python 3.11 pytest run on PR #9 completed on 2026-12-08 and failed after approximately 1 hour 13 minutes with exit code 1. The workflow successfully produced and retained the JUnit artifact `windows-py311-pytest` (165 KB, SHA-256 `0b0c03286bd2e23444304ce6ba711ea69cede28803e223178c25b82402385e81`). This proves the workflow itself reaches and executes the suite; the inherited test baseline is not green.

The existing Windows release gate passed on the same pull request. Existing Linux source-gate jobs failed or were cancelled. Therefore a passing packaging/release smoke gate must not be treated as proof that the complete source suite is green.

Exact Windows pass/fail/error/skipped totals are not committed yet because they currently exist only inside the CI JUnit artifact. A dedicated CI-baseline PR must extract those counts into durable repository evidence before failures are fixed in bulk. A pre-existing base failure is never a valid reason to stop a phase; it must be recorded, classified, and handled in a focused follow-up PR.

## Open Pull Requests at This Baseline

| PR | Purpose | Status decision |
|---:|---|---|
| #7 | Large read-only audit and generated evidence | Do not merge as one unit. Reuse verified findings through small focused PRs after review. |
| #8 | Product-boundary guard | Rebase onto the current base and re-audit before any merge decision. |
| #11 | Import capability matrix | Phase 1 import work; see below. |

## Import Capability Position

Import is a headline requirement, so the application must state the truth about every format before a user selects a file.

`core/import_capabilities.py` is the single source of truth for format support. Each format carries one of five statuses: `supported` (deterministic built-in path), `optional_engine` (needs the optional document parser), `convert_first` (for example legacy `.xls`), `not_implemented` (recognised but placeholder only, currently LAS, WITSML and generic XML) and `unsupported`.

`tests/test_import_capabilities.py` enforces parity with `core/import_router.py`, so a format can never be advertised as working while the router rejects it. LAS and WITSML remain placeholders and must not be presented as working until a real parser plus review, validation and atomic persistence exist.

## Third-Party Source Policy

The open-source adoption register in `docs/engineering/OPEN_SOURCE_ADOPTION_REGISTER.md` remains binding. No upstream source code is copied into DrillMaster. Apache-2.0 and MIT projects may contribute documented method ideas with independent re-implementation and attribution in `THIRD_PARTY_NOTICES.md`. LGPL projects stay owner-gated and may only ever be installed dependencies. GPL, CC BY-NC and licence-free repositories contribute nothing beyond ideas.

## Verified High-Priority Findings

1. The full test baseline is red even though the Windows release gate is green.
2. Formula and conversion logic exists outside the target `core/engineering` and canonical unit layers. No new formulas may be added outside the canonical core.
3. Procedure/program workflow code exists in the repository although program/procedure generation is outside DrillMaster scope. It must be frozen before any approved removal; existing code is not to be deleted in this phase.
4. DDR, import, chart, engineering, assistant, backup/restore, and Windows packaging surfaces already exist, but each requires acceptance against the current product scope rather than being assumed production-ready from file presence.
5. Import format support was previously described in several documents with different wording; it now has one machine-checked source.

## Delivery Roadmap

| Phase | Scope | Exit condition |
|---:|---|---|
| 0B | Durable CI baseline and failure classification | Exact test totals and each non-passing test classified with reproducible evidence. |
| 1 | Product boundary, out-of-scope freeze, import capability truth | Boundary tests pass; the capability matrix matches the router; no format is advertised beyond its real status. |
| 2 | DDR and coding | End-to-end DDR CRUD, IADC/custom operation-time-NPT-cost coding, validation, reconciliation, and persistence tests pass. |
| 3 | Unit and formula architecture | Field/SI conversions use the canonical unit service; engineering formulas live once in `core/engineering`; guard tests prevent regressions. |
| 4 | Excel/CSV import and report analysis | Review, normalization, validation, atomic persistence, error recovery, and cross-well analysis pass against clean and dirty fixtures. |
| 5 | Operations and real-time charts | Chart datasets, units, missing values, well scope, refresh, and export behaviour pass deterministic tests. |
| 6 | Engineering calculators | Hydraulics, torque and drag, casing, well control, trajectory, and rheology pass independent reference, boundary, warning, and persistence tests. |
| 7 | Internal assistant | Answers only from local DrillMaster data or deterministic engines, cites report/date, flags missing data, and never calculates numbers in the LLM layer. |
| 8 | Windows production release | Installer works without system Python; clean install, upgrade, uninstall, database migration, backup/restore, and full user journey pass on Windows. |

## Immediate Next Actions

1. Make CI publish exact JUnit totals and failing node IDs as durable baseline evidence.
2. Surface the import capability matrix in the import dialog so unsupported and placeholder formats are explained before file selection.
3. Fix real code defects separately from stale generated snapshots and environment failures.
4. Begin DDR and coding acceptance only after the baseline and boundary gates are durable.

## Production-Ready Definition

DrillMaster is ready for use only when required Windows checks are green, deterministic calculations are independently verified, no UI/import/export/assistant layer owns formulas, local data survives upgrade and backup/restore, the installer runs on a clean supported Windows machine without Python, and a complete well-to-DDR-to-import-to-analysis-to-calculation-to-report journey passes with traceable evidence.

## Import Channel Truth (2026-12-09, branch `arena/phase1-import-channel-truth`)

The file-capability matrix answers only "can this file suffix be imported". It said WITSML is a placeholder, which is true for WITSML *files* but hid a working channel:

| Channel | Status | Module | Dialog | Imports |
|---|---|---|---|---|
| WITSML 1.4.1.1 store, trajectory | pilot (read-only, not certified, not real-time, not field-accepted) | `core/witsml_pilot.py` | `dialogs/witsml_import_dialog.py` | trajectory stations saved as an immutable survey revision after review |
| WITSML file `.witsml` / `.xml` | not implemented | `core/witsml_import.py` | none | nothing |
| LAS file `.las` | not implemented | `core/witsml_import.py` | none | nothing |

`core/import_channels.py` records this; `tests/test_import_channels.py` fails if a channel's module or dialog disappears, if the store client gains a write operation, if the placeholder file engine starts claiming success without the registry being updated, or if a file-channel claim disagrees with `core/import_capabilities.py`. `core/witsml_import.py` is frozen as a placeholder, not deleted.
