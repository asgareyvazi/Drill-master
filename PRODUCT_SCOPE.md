# DrillMaster — Product Scope

DrillMaster is a standalone Windows desktop application for drilling operations records, local report analysis, and deterministic engineering calculations.

It is a completely independent product. It must not share code, internal packages, or implementation structure with Prog-Proc or DrillAI.

## Product Type

- Desktop application for Windows
- Python + PySide6
- Single-user local workflow
- Local SQLite database
- Offline-first operation
- Manual and imported drilling data
- Deterministic engineering calculations routed through canonical core engines

## In Scope

- Daily Drilling Report (DDR) entry and management
- IADC-based operation, time, NPT, and cost coding
- User-defined custom operation/time/NPT/cost codes
- Manual data entry
- Excel and CSV import for each well’s drilling reports
- Imported-report review, normalization, validation, and analysis
- Operations charts and real-time drilling charts
- Engineering calculations:
  - Hydraulics
  - Torque & drag
  - Casing
  - Well control
  - Well trajectory
  - Rheology
- Engineering formulas must live in core/engineering only, unless an existing legacy canonical engine is explicitly documented as a temporary migration exception
- English user interface
- Dual unit system:
  - Field units
  - SI units
  - Automatic conversion
- Internal chatbot over DrillMaster’s own data:
  - Search reports
  - Summarize reports
  - Compare wells
  - Answer questions such as when an event happened, how much NPT a well had, and when/where a kick occurred
  - Call deterministic engineering functions when calculations are needed

## Chatbot Rules

The internal chatbot is a data assistant for this application only.

It must follow these rules:

1. The LLM must not invent numbers.
2. The LLM must not calculate engineering or operational totals by itself.
3. Numeric answers must come from stored data, deterministic queries, or core engineering functions.
4. Every answer based on reports must cite the source report and date.
5. Missing or incomplete data must be stated clearly.
6. The provider must remain replaceable:
   - cloud API provider
   - local model provider such as Ollama
7. Provider choice is not finalized in this PR.

## Out of Scope

The following are outside DrillMaster’s scope:

- Drilling Program generation
- Procedure generation
- General drilling industry assistant over external documents
- Web architecture
- PostgreSQL
- Docker
- Cloud-first architecture
- Multi-tenant architecture
- Unapproved side tools such as WITSML, money, perf, privacy, or similar modules unless explicitly approved later

## Frozen, pending owner removal decision

PROGRAMME Phase 1 (A3: freeze, never delete). The 16 out-of-scope modules below are FROZEN: each file carries the
banner `# FROZEN: out of scope (<class>) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.` as
its first line after the module docstring. Wiring is baselined in `tests/fixtures/frozen_imports_baseline.json` and
enforced by `tests/test_scope_freeze_guard.py` — existing imports pass, new imports of a frozen module fail, and even
removing wiring fails until the owner approves `python tests/test_scope_freeze_guard.py --write-baseline`. Full
live-entry-point / breaks-if-removed / recommendation analysis: `docs/audit/FREEZE_IMPACT.md`.

| frozen module | class | live entry point | removal recommendation |
|---|---|---|---|
| `core/default_procedure_templates.py` | Prog-Proc | `core/database.py:16` | owner Prog-Proc separation PR (unwire seeding first) |
| `core/procedure_program.py` | Prog-Proc | `core/report_provenance.py:92`, `core/well_package.py:368`, `core/well_workspace.py:259` | owner Prog-Proc separation PR |
| `tabs/w14_Procedure_Widget.py` | Prog-Proc | `main_window.py:55` | owner Prog-Proc separation PR (unwire tab first) |
| `dialogs/procedure_program_dialog.py` | Prog-Proc | `tabs/w14_Procedure_Widget.py:198` | owner Prog-Proc separation PR |
| `core/api/__init__.py` | infra | none in the product (tests/tools only) | remove now (owner PR) candidate |
| `core/api/rest_api.py` | infra | none in the product (tests/tools only) | remove now (owner PR) candidate |
| `core/money.py` | side-tool | `core/cost_semantics.py:177` → w10/w12/w16 cost totals | remove after replacement (migrate `sum_money` first) |
| `core/witsml_import.py` | side-tool | none (dormant, 0 importers) | remove now (owner PR) candidate |
| `core/witsml_pilot.py` | side-tool | tests only | remove after replacement with the dialog |
| `dialogs/witsml_import_dialog.py` | side-tool | `tabs/survey_revision_panel.py:63,195` | remove after replacement (unwire button) |
| `tools/money/money_audit.py` | side-tool | CLI | remove with test update (owner PR) |
| `tools/perf/db_workload.py` | side-tool | CLI | remove now (owner PR) candidate |
| `tools/perf/m80_measure.py` | side-tool | CLI | remove now (owner PR) candidate |
| `tools/privacy/privacy_check.py` | side-tool | CI gate via `tests/test_privacy_check.py:23,176` | keep frozen indefinitely (privacy gate) |
| `tools/privacy/sanitize_ddr_workbook.py` | side-tool | CLI (owner machine, DDR fixtures) | keep frozen indefinitely (fixture infra) |
| `tools/witsml/mock_store.py` | side-tool | tests only | remove with test updates (owner PR) |

### Out-of-scope CI red resolved in Phase 1 (record per §1.5)

- `tests/test_m672_w14_program_journey.py` — end-to-end Prog-Proc journey (w14 / procedure_program /
  procedure_program_dialog only; no in-scope module) — skipped by default, runnable on demand, nothing deleted;
  both test identities + the exact reason are registered in `verify_release.OPTIONAL_ACCEPTANCE_SKIPS` (the source
  gate's reasoned-skip policy, which still blocks any other new skip):
  `DRILLMASTER_TEST_OUT_OF_SCOPE=1 python -m pytest tests/test_m672_w14_program_journey.py -q`
- `tests/test_m686_ui_scale_audit.py` (in scope, C-G) — stays enabled; the frozen `w14_program_dialog` target is
  measured only under the same opt-in and the test's required target set no longer includes it:
  `DRILLMASTER_TEST_OUT_OF_SCOPE=1 python -m pytest tests/test_m686_ui_scale_audit.py -q`
- Both opt-in runs currently fail on frozen Prog-Proc defects (dialog caution wording; W14 dialog width over the
  1920 px reference at 1.8x) — owner-gated fixes; details in `docs/audit/FREEZE_IMPACT.md` §D.

## Product Boundary With Other Products

### Prog-Proc

Prog-Proc owns:

- Drilling Program generation
- Procedure generation
- Procedure templates
- Operational step-by-step procedure authoring
- Program/procedure revision workflows

DrillMaster must not implement those features.

### DrillAI

DrillAI owns:

- General drilling industry AI assistant behavior
- External document assistant behavior
- Cross-document industry knowledge assistant behavior outside DrillMaster’s own local application data

DrillMaster’s chatbot is limited to DrillMaster’s own local data and deterministic application functions.

## Engineering Formula Rule

All engineering formulas must be centralized.

Target rule:

- Formulas live in core/engineering
- UI contains no formulas
- Import/export contains no formulas
- Reports contain no formulas
- Chatbot contains no formulas
- Duplicate formula implementations are not allowed

Existing canonical legacy engines outside core/engineering must be treated as migration exceptions only when they are already guarded by tests. Do not add new formulas outside core/engineering.

## Change Policy

- One small PR per mission
- No code deletion without owner approval
- Out-of-scope modules should be frozen first, not removed
- Deletions happen only in separate approved PRs
- Python version and dependencies must not change without owner approval
- Database schema changes require an explicit migration and owner approval
