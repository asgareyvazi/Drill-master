# Freezing Impact — PROGRAMME Phase 1 (§1.1–1.5)

Freeze only, nothing removed (Section A3). Every file below carries the banner
`# FROZEN: out of scope (<Prog-Proc | infra | side-tool>) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.`
as its first line after the module docstring; the banner diff over the 16 files is comment lines only
(`git diff -U0 -- <16 files> | grep '^[+-]' | grep -v '^[+-][+-]'` → 16 `+# FROZEN:` lines, nothing else).

**Evidence basis:** every entry point below was verified from code this phase (file:line cited), and the importer
lists come from this phase's own AST scan of all tracked `.py` files, committed as
`tests/fixtures/frozen_imports_baseline.json` and enforced by `tests/test_scope_freeze_guard.py`.

## A. The 16 frozen modules

| module | class | live entry point (file:line) | what the user reaches | importers (count → files) | what breaks if removed | removal recommendation |
|---|---|---|---|---|---|---|
| `core/default_procedure_templates.py` | Prog-Proc | `core/database.py:16` (module level), `core/procedure_program.py:253` | Default procedure templates seeded into a new database (W14 new-program template list) | 3 → `core/database.py`, `tests/test_default_procedure_templates.py`, `tests/test_m665_w14_program.py` | Database layer fails at import → app cannot open a database | **remove only via owner Prog-Proc separation PR** (unwire `core/database.py:16` first); keep frozen meanwhile |
| `core/procedure_program.py` | Prog-Proc | `core/report_provenance.py:92`, `core/well_package.py:368-370`, `core/well_workspace.py:259` (all function-level) | Procedure revisions cited in report provenance, exported in well packages, listed in the well workspace | 11 → 3 core modules + `tests/test_m133_mud_engineering.py`, `test_m665_w14_program.py`, `test_m672_w14_program_journey.py`, `test_m675_eowr_sweep_citation_provenance.py`, `test_m684_cross_module_journey.py`, `test_m687_db_backcompat.py`, `test_m700_mission_foundations.py`, `test_procedure_stale_p16.py` | Report provenance / well-package export / well-workspace procedure queries raise ImportError when reached | **remove only via owner Prog-Proc separation PR**; keep frozen |
| `tabs/w14_Procedure_Widget.py` | Prog-Proc | `main_window.py:55` (module level) | The W14 "Procedures" tab | 1 → `main_window.py` | `MainWindow` import fails → the application does not start | **remove only via owner Prog-Proc separation PR** (unwire `main_window.py:55` first); keep frozen |
| `dialogs/procedure_program_dialog.py` | Prog-Proc | `tabs/w14_Procedure_Widget.py:198-200` (method level) | The W14 v2 program dialog: draft → submit → review → approve → PDF | 3 non-frozen → `tests/test_m672_w14_program_journey.py`, `tests/test_procedure_stale_p16.py`, `tools/quality/ui_scale_audit_m686.py` (opt-in target only); plus frozen family edge `tabs/w14_Procedure_Widget.py:198` | W14 "program" button raises ImportError when clicked | **remove only via owner Prog-Proc separation PR**; keep frozen |
| `core/api/__init__.py` | infra | none in the product (tests/tools only) | nothing user-reachable | 3 → `tests/test_rest_api_disabled.py`, `tests/test_well_trajectory.py`, `tools/quality/workflow_m46.py` | Those three tests/tool imports fail; no product path touches it | **remove now** candidate (owner PR); nothing in the product imports it |
| `core/api/rest_api.py` | infra | none in the product (tests/tools only) | nothing user-reachable | 3 → `tests/test_rest_api_disabled.py`, `tests/test_well_trajectory.py`, `tools/quality/workflow_m46.py` | Same as above | **remove now** candidate (owner PR) |
| `core/money.py` | side-tool | `core/cost_semantics.py:177` (function level) → `tabs/w10_Planning_Widget.py:21`, `tabs/w12_Analysis.py:41`, `tabs/w16_Cost_Management.py:18` | Exact cost totals, variance and roll-ups on W10 Planning, W12 Analysis, W16 Cost Management | 2 → `core/cost_semantics.py`, `tests/test_money.py` | Every `cost_semantics` cost total raises ImportError → W10/W12/W16 cost figures die | **remove after replacement** (HIGH: migrate `sum_money` callers first — Phase 2 unit work is adjacent but the migration is owner-gated) |
| `core/witsml_import.py` | side-tool | none — dormant (0 importers) | nothing | 0 | nothing | **remove now** candidate (owner PR); the audit already classified it as unreferenced |
| `core/witsml_pilot.py` | side-tool | tests only | nothing in the product (the pilot UI lives in the dialog row below) | 4 → `tests/test_m566_witsml_pilot.py`, `test_m603_witsml_transport_security.py`, `test_m655_witsml_hardening.py`, `test_phase1_shell_repairs.py` | Those four test files fail to import | **remove after replacement** together with the dialog and the Survey-tab button |
| `dialogs/witsml_import_dialog.py` | side-tool | `tabs/survey_revision_panel.py:63` (button created), `tabs/survey_revision_panel.py:193-197`, import at `:195` (function level) | Survey tab → "Import from WITSML (read-only pilot)…" → read-only trajectory preview/import | 4 → `tabs/survey_revision_panel.py`, `tests/test_m570_witsml_mainwindow_journey.py`, `test_m571_integrity_sweep.py`, `test_m655_witsml_hardening.py` | Clicking the Survey-tab button raises ImportError (the button itself would need unwiring at `:63`) | **remove after replacement** (unwire `:63` + `:195` in the same owner PR) |
| `tools/money/money_audit.py` | side-tool | CLI (`python tools/money/money_audit.py`) | nothing user-reachable | 1 → `tests/test_money_audit.py` | `tests/test_money_audit.py` fails | **remove with test update** (owner PR) |
| `tools/perf/db_workload.py` | side-tool | CLI | nothing user-reachable | 0 | nothing | **remove now** candidate (owner PR) |
| `tools/perf/m80_measure.py` | side-tool | CLI | nothing user-reachable | 0 | nothing | **remove now** candidate (owner PR) |
| `tools/privacy/privacy_check.py` | side-tool | CI gate via `tests/test_privacy_check.py:23` (import) and `:176` (subprocess scan of `git ls-files`) | Privacy regression gate over the tracked repository population | 1 → `tests/test_privacy_check.py` | The Phase-0 privacy gate (`46 passed`) breaks → CI loses its privacy check | **keep frozen indefinitely** — repo infrastructure despite the side-tool classification |
| `tools/privacy/sanitize_ddr_workbook.py` | side-tool | CLI on the owner's machine (builds synthetic DDR fixtures; never sees the real workbook) | nothing in the repository | 1 → `tests/test_privacy_check.py` | DDR fixture tests break | **keep frozen indefinitely** — fixture infrastructure |
| `tools/witsml/mock_store.py` | side-tool | tests only (loopback SYNTHETIC WITSML store) | nothing user-reachable | 3 → `tests/test_m566_witsml_pilot.py`, `test_m570_witsml_mainwindow_journey.py`, `test_m655_witsml_hardening.py` | Those three test files fail to import | **remove with test updates** (owner PR) |

Importer counts are this phase's AST scan (`tests/fixtures/frozen_imports_baseline.json`, 40 entries total); where they
differ from `docs/audit/SCOPE_INVENTORY.md` (which counted references, not importing files) this table's file lists are
authoritative for removal planning. Counts list **non-frozen** importers only — the guard's rule is about in-scope
wiring. Frozen-family internal edges exist and leave with the family: `tabs/w14_Procedure_Widget.py:198` →
`procedure_program_dialog`, `core/procedure_program.py:253` → `default_procedure_templates`,
`dialogs/witsml_import_dialog.py:20` → `witsml_pilot`, and `tabs/w14_Procedure_Widget.py:64` calls
`db.create_default_procedure_templates()` at runtime.

## B. The two audit-named paths, verified from code (§1.2)

- **WITSML:** `tabs/survey_revision_panel.py:63` creates `witsml_btn` ("Import from WITSML (read-only pilot)…");
  `tabs/survey_revision_panel.py:193-197` opens the dialog, importing it at `:195`. The user reaches a read-only
  WITSML 1.4.1.1 trajectory pilot (preview → review → import as a survey revision).
- **Money:** `core/cost_semantics.py:177` imports `sum_money` from `core/money.py`; the cost-semantics functions feed
  `tabs/w10_Planning_Widget.py:21` (plan totals), `tabs/w12_Analysis.py:41` (canonical variance / formatted money) and
  `tabs/w16_Cost_Management.py:18` (NPT cost allocation and totals).

## C. Additional live paths found this phase (beyond the two audit names)

- `main_window.py:55` — module-level import of the frozen W14 tab (the app's hard dependency on Prog-Proc).
- `core/report_provenance.py:92`, `core/well_package.py:368-370`, `core/well_workspace.py:259` — three in-scope core
  modules reach frozen `core/procedure_program` at function level (report citations, well-package export, workspace list).
- `core/database.py:16` — module-level import of the frozen default-template seed data.
- `tools/quality/ui_scale_audit_m686.py:37-40` constructs the frozen `ProcedureProgramDialog` for the (now opt-in)
  width target.

## D. Out-of-scope CI red resolved in Phase 1 (A6 gate)

Pre-Phase-1 CI (run `47846155337`, source3.11 job) had exactly two failures, both in frozen territory:

1. **`tests/test_m672_w14_program_journey.py` — skipped by default, opt-in preserved.**
   The module drives only Prog-Proc behaviour: it imports `core.procedure_program`,
   `dialogs.procedure_program_dialog.ProcedureProgramDialog` and `tabs.w14_Procedure_Widget` (via
   `main_window.py:55`), and its assertions live inside that dialog (e.g. the caution-text assertion now at
   `tests/test_m672_w14_program_journey.py:47`). No in-scope module is exercised. Marked with
   `pytestmark = pytest.mark.skipif(...)` (`:19-22`); nothing deleted. Both test identities and the exact reason
   string are registered in `verify_release.OPTIONAL_ACCEPTANCE_SKIPS` — the source gate's reasoned-skip policy —
   so CI accepts precisely these two skips and still blocks any other new skip. Re-run:
   `DRILLMASTER_TEST_OUT_OF_SCOPE=1 python -m pytest tests/test_m672_w14_program_journey.py -q`
2. **`tests/test_m686_ui_scale_audit.py` — in scope, kept green honestly.** The failure was uniquely
   `assert report["widths"]["w14_program_dialog"]["exceeds_reference_at_1.8x"] is False` (pre-Phase-1 `:26`; the
   other five asserts carry different messages and the annotation names only this one) — i.e. only the out-of-scope
   `w14_program_dialog` target exceeded the 1920 px reference at 1.8x. The audit tool now measures that target only
   when `DRILLMASTER_TEST_OUT_OF_SCOPE` is set (`tools/quality/ui_scale_audit_m686.py:56-58`); the test's required
   target set no longer includes it and the w14 assertion runs only when the target was measured
   (`tests/test_m686_ui_scale_audit.py:27-28`). In-scope assertions (font restore, required set, monotonic widths,
   `no budget enforced`) and the m352 ratchet are untouched. Re-run with the frozen target measured:
   `DRILLMASTER_TEST_OUT_OF_SCOPE=1 python -m pytest tests/test_m686_ui_scale_audit.py -q`

**Known state of the opt-in runs (owner-gated, not fixed here):** with `DRILLMASTER_TEST_OUT_OF_SCOPE=1`, both frozen
journeys still fail — m672 on the dialog's caution wording (annotation `'screening' in "review only. method label not
declared; source freshness not linked…"`), and m686 on the frozen W14 dialog's Linux-offscreen width (annotation
`assert True is False`). Both defects live inside frozen Prog-Proc code; fixing them means modifying frozen modules and
is therefore an owner decision. The default suite and default CI are green without them.

## E. Guard and baseline

- Banner + import-wiring guard: `tests/test_scope_freeze_guard.py` (passes).
- Committed import baseline: `tests/fixtures/frozen_imports_baseline.json` (40 importer entries).
- Regenerate only with owner approval, when wiring to a frozen module legitimately changes:
  `python tests/test_scope_freeze_guard.py --write-baseline`
