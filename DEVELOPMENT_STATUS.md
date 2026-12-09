# DrillMaster Development Status

Last updated: 2026-12-09
Authoritative base branch: `arena/72010272-drill-master`
Current recorded base commit: `2974482150c122603b78271cedd2d76b3ffecea4`
Target: production-ready standalone Windows desktop application

## Product Boundary

DrillMaster remains a fully standalone product. It must not import, package, or share an internal runtime package with DrillAI or Prog-Proc.

In scope: local Windows/PySide6/SQLite operation, DDR, operation/time/NPT/cost coding, manual entry, Excel/CSV import, report analysis, operations and real-time charts, deterministic engineering calculations, Field/SI conversion, and an internal assistant over DrillMaster data.

Out of scope and frozen pending a separate owner decision: drilling-program generation, procedure generation, general external-document AI, web/PostgreSQL/Docker architecture, and unapproved side tools.

## Git and Release Policy

- Never commit directly to `main` or `arena/72010272-drill-master`.
- Use one small, single-purpose branch and pull request per change.
- Never stack a pull request on another feature branch; always cut from and target the authoritative base branch (lesson from PR #12, see below).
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
| Phase 1: truthful import capability matrix | #11 | Merged | Squash commit `2974482150c122603b78271cedd2d76b3ffecea4` adds `core/import_capabilities.py` and router-parity tests. |

## Work Awaiting Review

| Phase | Branch / PR | Result | Evidence |
|---|---|---|---|
| Phase 2: deterministic delimited reader | `arena/phase2-delimited-reader-delivery` / PR #14 | Open; not merged | `core/delimited_reader.py` (stdlib only), `.csv/.tsv/.tab` routing, delimiter- and encoding-aware `csv_to_xlsx`, `file_dialog_filter()`, `tests/test_delimited_reader.py`. |

## Incident: PR #12 merged into the wrong branch

PR #12 was stacked on `arena/phase1-import-capability-registry`. Merging it landed the Phase 2 code in that feature branch, not in the authoritative base. Nothing reached the base branch from PR #12. PR #13 was then opened with the wrong head (the already-merged Phase 1 branch) and is superseded by PR #14; it must be closed without merging. PR #14 re-delivers the reviewed Phase 2 tree from a branch cut directly from the base. Stacked pull requests are no longer used.

## CI Baseline

The first complete Windows/Python 3.11 pytest run on PR #9 completed on 2026-12-08 and failed after approximately 1 hour 13 minutes with exit code 1. The workflow successfully produced and retained the JUnit artifact `windows-py311-pytest` (165 KB, SHA-256 `0b0c03286bd2e23444304ce6ba711ea69cede28803e223178c25b82402385e81`). This proves the workflow itself reaches and executes the suite; the inherited test baseline is not green.

The existing Windows release gate passed on PRs #9, #11 and #12. Linux source-gate jobs failed or were cancelled on the same PRs after roughly 50 minutes, which is past lint, so the failures come from the inherited suite. This is an inference from job duration; exact failing node IDs are not yet committed.

Exact Windows pass/fail/error/skipped totals are not committed yet because they currently exist only inside the CI JUnit artifact. A dedicated CI-baseline PR must extract those counts into durable repository evidence before failures are fixed in bulk. A pre-existing base failure is never a valid reason to stop a phase; it must be recorded, classified, and handled in a focused follow-up PR.

## Open Pull Requests at This Baseline

| PR | Purpose | Status decision |
|---:|---|---|
| #7 | Large read-only audit and generated evidence | Do not merge as one unit. Reuse verified findings through small focused PRs after review. |
| #8 | Product-boundary guard | Rebase onto the current base and re-audit before any merge decision. |
| #13 | Mis-targeted Phase 2 delivery | Superseded by #14. Close without merging. |
| #14 | Phase 2 delimited reader | Awaiting CI and owner approval. |

## Import Capability Position

Import is a headline requirement, so the application must state the truth about every format before a user selects a file.

`core/import_capabilities.py` is the single source of truth for format support. Each format carries one of five statuses: `supported` (deterministic built-in path), `optional_engine` (needs the optional document parser), `convert_first` (for example legacy `.xls`), `not_implemented` (recognised but placeholder only, currently LAS, WITSML and generic XML) and `unsupported`.

| Format | Status after PR #14 |
|---|---|
| `.xlsx`, `.xlsm` | Supported, built-in Excel intelligence path |
| `.csv`, `.tsv`, `.tab` | Supported, deterministic delimited reader (UTF-8, UTF-8 BOM, UTF-16, cp1256; comma, semicolon, tab, pipe) |
| `.pdf` | Optional document engine; built-in PDF table fallback otherwise |
| `.docx`, `.pptx`, images | Optional document engine only |
| `.xls` | Convert first; not read yet |
| `.txt` | Unsupported as a table by design |
| `.las`, WITSML, XML | Placeholder; imports nothing |

Known gap: `dialogs/excel_import_dialog.py` still hard-codes its file filter (`Reports (*.xlsx *.xls *.xlsm *.csv *.pdf ...)`). It must call `core.import_capabilities.file_dialog_filter()` so `.tsv/.tab` are offered and `.xls` is no longer advertised as directly importable. The detected encoding and delimiter must also be shown in the import preview. Both are the next focused PR.

## Third-Party Source Policy

The open-source adoption register in `docs/engineering/OPEN_SOURCE_ADOPTION_REGISTER.md` remains binding. No upstream source code is copied into DrillMaster. Apache-2.0 and MIT projects may contribute documented method ideas with independent re-implementation and attribution in `THIRD_PARTY_NOTICES.md`. LGPL projects stay owner-gated and may only ever be installed dependencies. GPL, CC BY-NC and licence-free repositories contribute nothing beyond ideas.

Licence checks recorded so far: `wjwhitmire/wellpath`, `wjwhitmire/kill-sheet`, `wjwhitmire/cement-calc`, `wjwhitmire/npt-cost` and `bpamos/welltrajconvert` are MIT; `jonnymaserati/welleng` is Apache-2.0 (installed dependency only, owner approval required); `nmamzada/drilling-report-database` is CC BY-NC (nothing may be used); `pro-well-plan/torque_drag` has no licence file (nothing may be used until confirmed).

## Verified High-Priority Findings

1. The full test baseline is red even though the Windows release gate is green.
2. Formula and conversion logic exists outside the target `core/engineering` and canonical unit layers. No new formulas may be added outside the canonical core.
3. Procedure/program workflow code exists in the repository although program/procedure generation is outside DrillMaster scope. It must be frozen before any approved removal; existing code is not to be deleted in this phase.
4. DDR, import, chart, engineering, assistant, backup/restore, and Windows packaging surfaces already exist, but each requires acceptance against the current product scope rather than being assumed production-ready from file presence.
5. Import format support now has one machine-checked source; the import dialog does not yet consume it.
6. No real historical DDR file has yet been imported end to end (file to SQLite) as acceptance evidence. Owner-supplied redacted samples are required.

## Delivery Roadmap

| Phase | Scope | Exit condition |
|---:|---|---|
| 0B | Durable CI baseline and failure classification | Exact test totals and each non-passing test classified with reproducible evidence. |
| 1 | Product boundary, out-of-scope freeze, import capability truth | Boundary tests pass; the capability matrix matches the router; no format is advertised beyond its real status. |
| 2 | Import formats and dialog truth | Delimited reader merged; dialog filter and preview driven by the matrix; legacy `.xls` reading decided; batch import with duplicate detection and actionable error report. |
| 3 | DDR and coding | End-to-end DDR CRUD, IADC/custom operation-time-NPT-cost coding, validation, 24-hour reconciliation, and persistence tests pass. |
| 4 | Unit and formula architecture | Field/SI conversions use the canonical unit service; engineering formulas live once in `core/engineering`; guard tests prevent regressions. |
| 5 | Report analysis on real data | Review, normalization, validation, atomic persistence, error recovery, and cross-well analysis pass against owner-supplied clean and dirty fixtures. |
| 6 | Operations and real-time charts | Chart datasets, units, missing values, well scope, refresh, and export behaviour pass deterministic tests. |
| 7 | Engineering calculators | Hydraulics, torque and drag, casing, well control, trajectory, and rheology pass independent reference, boundary, warning, and persistence tests. |
| 8 | Internal assistant | Answers only from local DrillMaster data or deterministic engines, cites report/date, flags missing data, and never calculates numbers in the LLM layer. |
| 9 | Windows production release | Installer works without system Python; clean install, upgrade, uninstall, database migration, backup/restore, and full user journey pass on Windows. |

## Immediate Next Actions

1. Owner review and merge decision for PR #14; close PR #13.
2. Wire `file_dialog_filter()` and detected encoding/delimiter into `dialogs/excel_import_dialog.py` in one focused PR.
3. Make CI publish exact JUnit totals and failing node IDs as durable baseline evidence.
4. Import owner-supplied redacted historical reports end to end and record the results.
5. Begin DDR and coding acceptance.

## Production-Ready Definition

DrillMaster is ready for use only when required Windows checks are green, deterministic calculations are independently verified, no UI/import/export/assistant layer owns formulas, local data survives upgrade and backup/restore, the installer runs on a clean supported Windows machine without Python, and a complete well-to-DDR-to-import-to-analysis-to-calculation-to-report journey passes with traceable evidence.
