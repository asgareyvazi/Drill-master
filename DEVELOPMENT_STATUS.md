# DrillMaster Development Status

Last updated: 2026-12-09
Authoritative base branch: `arena/72010272-drill-master`
Current recorded base commit: `e7e73431107080372befd68b40af731c63c6815a`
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
- PRs are **not** stacked on each other. Every PR targets the authoritative base branch directly. A PR built on a feature branch merges into the feature branch, not into the base; this incident happened with PR #12 and is now forbidden.

## Completed Work

| Phase | Pull request | Result | Evidence |
|---|---:|---|---|
| Phase 0A: Windows pytest workflow | #9  | Merged | Squash commit `801d239bc056e23bdf447ba0d26526d1068ba647` adds `.github/workflows/tests.yml`. |
| Phase 0B: durable status record    | #10 | Merged | Squash commit `c49f9488bd2c081751a6b044723d7fcd906c00bc` adds this file. |
| Phase 1: import capability matrix  | #11 | Merged | Squash commit `2974482150c122603b78271cedd2d76b3ffecea4` adds the single source of truth and the Qt file-filter builder. |
| Phase 3: unit conversion `KeyError` fix | #15 | Merged (owner-approved 2026-12-09) | Squash commit `4afb864f06b602c52481237b9b5aeedb0c5e908e`; `windows-release` green, Windows pytest and Linux source failures match the inherited red baseline. |
| Phase 1: import channel truth (WITSML store pilot vs file placeholders) | #16 | Merged (owner-approved 2026-12-09) | Squash commit `e7e73431107080372befd68b40af731c63c6815a`; pure-data registry `core/import_channels.py` plus guard tests. |

## Open Pull Requests

| PR  | Purpose | Status decision |
|----:|---|---|
| #7  | Large read-only audit and generated evidence | Do not merge as one unit. Reuse verified findings through small focused PRs after review. |
| #8  | Product-boundary guard | Rebase onto the current base and re-audit before any merge decision. |
| #13 | Accidental PR built on the Phase 1 branch (already merged) | Close manually; superseded by #14. |
| #14 | Delimited reader (`.csv`/`.tsv`/`.tab`, Persian/Arabic encodings) delivered directly on the base | CI re-running after the encoding-disambiguation commits; Windows pytest outcome for the new tests not yet confirmed. Will need a `DEVELOPMENT_STATUS.md` conflict resolution after #15/#16. |
| next | Activity-code integrity (this change) | Awaiting CI and owner approval. |

## Phase 2 finding: activity codes pointing at missing canonical activities

`core/activity_mapper.KNOWN_CODE_PATTERNS` mapped DDR main code `1` to `RIG_UP`, code `4` to `CORING` and the alphabetic code `TRP` to `TRIPPING`. None of those three ids existed in `CANONICAL_ACTIVITIES`. The exact-code strategy did `CANONICAL_ACTIVITIES.get(...)`, got `None`, silently skipped the match and let the row fall through to keyword or fuzzy guessing on free text. A "Code 1" rig-move line containing the word "drill" was therefore classified as `SAFETY`, and a coring line was classified by whatever word its description happened to contain.

The fix adds the three canonical activities (`RIG_UP` in category Rig, `CORING` in Operations, `TRIPPING` as a direction-neutral trip in Trips), all productive time. No other mapping, confidence value or public signature changed. `tests/test_activity_code_integrity.py` fails if any known code points at a missing canonical activity, if any DDR main code 1-29 has no known pattern, or if any of them resolves by guessing instead of by its code.

Known remaining coding issues, deliberately left for separate PRs:

1. Keyword matching uses raw substrings: `drill` (SAFETY) matches "slip & cut drill line", `lot` matches "pilot"/"slot", `fit` matches "fitting", `fix` matches "prefix". Needs word-boundary matching with regression tests.
2. The alphabetic code `NPT` maps to `OTHER`, which is productive time. A row literally coded NPT is counted as productive. Needs an owner decision: map to a review-required NPT state rather than guess a category.
3. Two NPT vocabularies exist: `core/npt_catalog.NPT_CODES` (T-/F-/W- prefixes, used by the DDR Add Row dialog) and `CANONICAL_ACTIVITIES` NPT categories (used by import). They are not cross-referenced. Needs one mapping table and a parity test.

## CI Baseline

The first complete Windows/Python 3.11 pytest run on PR #9 completed on 2026-12-08 and failed after approximately 1 hour 13 minutes with exit code 1. The workflow successfully produced and retained the JUnit artifact `windows-py311-pytest` (165 KB, SHA-256 `0b0c03286bd2e23444304ce6ba711ea69cede28803e223178c25b82402385e81`). This proves the workflow itself reaches and executes the suite; the inherited test baseline is not green.

The existing Windows release gate passed on the same pull request. Existing Linux source-gate jobs failed or were cancelled. Therefore a passing packaging/release smoke gate must not be treated as proof that the complete source suite is green.

Exact Windows pass/fail/error/skipped totals are not committed yet because they currently exist only inside the CI JUnit artifact. A dedicated CI-baseline PR must extract those counts into durable repository evidence before failures are fixed in bulk. A pre-existing base failure is never a valid reason to stop a phase; it must be recorded, classified, and handled in a focused follow-up PR.

## Import Capability Position

Import is a headline requirement, so the application must state the truth about every format before a user selects a file.

`core/import_capabilities.py` is the single source of truth for format support. Each format carries one of five statuses: `supported` (deterministic built-in path), `optional_engine` (needs the optional document parser), `convert_first` (for example legacy `.xls`), `not_implemented` (recognised but placeholder only, currently LAS, WITSML files and generic XML) and `unsupported`.

`tests/test_import_capabilities.py` enforces parity with `core/import_router.py`, so a format can never be advertised as working while the router rejects it. LAS and WITSML files remain placeholders and must not be presented as working until a real parser plus review, validation and atomic persistence exist.

PR #14 extends the deterministic import path to `.csv`, `.tsv` and `.tab` with Persian/Arabic encoding and delimiter detection. The Qt file-filter builder `file_dialog_filter()` is already shipped and must now be wired into the import dialog so the user sees exactly the supported formats.

## Import Channel Truth

The file-capability matrix answers only "can this file suffix be imported". It said WITSML is a placeholder, which is true for WITSML *files* but hid a working channel:

| Channel | Status | Module | Dialog | Imports |
|---|---|---|---|---|
| WITSML 1.4.1.1 store, trajectory | pilot (read-only, not certified, not real-time, not field-accepted) | `core/witsml_pilot.py` | `dialogs/witsml_import_dialog.py` | trajectory stations saved as an immutable survey revision after review |
| WITSML file `.witsml` / `.xml` | not implemented | `core/witsml_import.py` | none | nothing |
| LAS file `.las` | not implemented | `core/witsml_import.py` | none | nothing |

`core/import_channels.py` records this; `tests/test_import_channels.py` fails if a channel's module or dialog disappears, if the store client gains a write operation, if the placeholder file engine starts claiming success without the registry being updated, or if a file-channel claim disagrees with `core/import_capabilities.py`. `core/witsml_import.py` is frozen as a placeholder, not deleted.

## Third-Party Source Policy

The open-source adoption register in `docs/engineering/OPEN_SOURCE_ADOPTION_REGISTER.md` remains binding. No upstream source code is copied into DrillMaster. Apache-2.0 and MIT projects may contribute documented method ideas with independent re-implementation and attribution in `THIRD_PARTY_NOTICES.md`. LGPL projects stay owner-gated and may only ever be installed dependencies. GPL, CC BY-NC and licence-free repositories contribute nothing beyond ideas.

## Verified High-Priority Findings

1. The full test baseline is red even though the Windows release gate is green.
2. Formula and conversion logic exists outside the target `core/engineering` and canonical unit layers. No new formulas may be added outside the canonical core.
3. Procedure/program workflow code exists in the repository although program/procedure generation is outside DrillMaster scope. It must be frozen before any approved removal; existing code is not to be deleted in this phase.
4. DDR, import, chart, engineering, assistant, backup/restore, and Windows packaging surfaces already exist, but each requires acceptance against the current product scope rather than being assumed production-ready from file presence.
5. Import format support was previously described in several documents with different wording; it now has one machine-checked source.
6. `UnitManager` had a dormant `KeyError` on every underscore-keyed unit; the torque canonical unit is one of those, so every torque conversion crashed. Fixed by PR #15.
7. DDR activity codes 1 (rig up/move), 4 (coring) and `TRP` pointed at canonical activities that did not exist, so they were classified by free-text guessing. Fixed by the activity-code integrity PR.

## Delivery Roadmap

| Phase | Scope | Exit condition |
|---:|---|---|
| 0B | Durable CI baseline and failure classification | Exact test totals and each non-passing test classified with reproducible evidence. |
| 1  | Product boundary, out-of-scope freeze, import capability truth | Boundary tests pass; the capability matrix matches the router; no format is advertised beyond its real status. |
| 2  | DDR and coding | End-to-end DDR CRUD, IADC/custom operation-time-NPT-cost coding, validation, reconciliation, and persistence tests pass. |
| 3  | Unit and formula architecture | Field/SI conversions use the canonical unit service; engineering formulas live once in `core/engineering`; guard tests prevent regressions. |
| 4  | Excel/CSV import and report analysis | Review, normalization, validation, atomic persistence, error recovery, and cross-well analysis pass against clean and dirty fixtures. |
| 5  | Operations and real-time charts | Chart datasets, units, missing values, well scope, refresh, and export behaviour pass deterministic tests. |
| 6  | Engineering calculators | Hydraulics, torque and drag, casing, well control, trajectory, and rheology pass independent reference, boundary, warning, and persistence tests. |
| 7  | Internal assistant | Answers only from local DrillMaster data or deterministic engines, cites report/date, flags missing data, and never calculates numbers in the LLM layer. |
| 8  | Windows production release | Installer works without system Python; clean install, upgrade, uninstall, database migration, backup/restore, and full user journey pass on Windows. |

## Immediate Next Actions

1. Confirm the Windows pytest result of PR #14's own tests, resolve its `DEVELOPMENT_STATUS.md` conflict, then request owner approval to merge.
2. Merge the activity-code integrity PR after CI and owner approval.
3. Coding follow-ups: word-boundary keyword matching; owner decision on the `NPT` code; one cross-reference between `npt_catalog.NPT_CODES` and canonical NPT categories.
4. Wire `file_dialog_filter()` into `dialogs/excel_import_dialog.py` and show the detected encoding/delimiter in the import preview (requires a complete read of the 73 KB dialog file or an owner upload).
5. Make CI publish exact JUnit totals and failing node IDs as durable baseline evidence.

## Production-Ready Definition

DrillMaster is ready for use only when required Windows checks are green, deterministic calculations are independently verified, no UI/import/export/assistant layer owns formulas, local data survives upgrade and backup/restore, the installer runs on a clean supported Windows machine without Python, and a complete well-to-DDR-to-import-to-analysis-to-calculation-to-report journey passes with traceable evidence.
