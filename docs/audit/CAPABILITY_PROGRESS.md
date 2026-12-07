# DrillMaster Capability Progress

Status page for the capability-completion programme. Updated in every phase PR.
Audit source of truth: `docs/audit/SCOPE_INVENTORY.md`, `docs/audit/FORMULA_LOCATIONS.md`, `docs/audit/TEST_BASELINE.md`, `docs/audit/test_baseline.json` (PR #7, head `6ee2a95`).

## 1. Capability status

| capability | status | evidence | remaining work | closing phase |
|---|---|---|---|---|
| C-A DDR capture and management | partial | reachable DDR UI `tabs/w2_Daily_Report.py` (SCOPE_INVENTORY reachability table: imported_by 2, reachable_from_main_window yes); header validators covered by `tests/test_functions_validation.py` (32 passed, PR #6) | gap matrix from the code (5.1); extend validator coverage (5.3) | 5 |
| C-B operation/time/NPT/cost coding | partial (depth unverified) | in scope `PRODUCT_SCOPE.md:19-21`; operation/NPT/cost code fields in `core/npt_reconciliation.py`, `core/operational_analysis.py`, `core/domain_records.py` (grep `operation_code|npt_code|cost_code`) | verify IADC sets are versioned and single-source; custom-code CRUD/roll-ups; duration reconciliation; tests (5.2) | 5 |
| C-C manual data entry with validation | partial | validators in `core/functions.py` and `core/validators.py` (e.g. bit record `core/validators.py:340-353`); `tests/test_functions_validation.py` = 32 passed | extend to every uncovered validator (5.3) | 5 |
| C-D Excel/CSV import with review and analysis | partial | canonical path confirmed (audit C4): `core/excel_intelligence.py`, `core/ddr_import_pipeline.py`, `core/canonical_mapper.py`, `core/canonical_schema.py` (SCOPE_INVENTORY A4 row C4) | CSV parity with the Excel path, dirty-fixture review tests, legacy-path-disabled tests, manual-vs-import equivalence (Phase 6) | 6 |
| C-E operations and real-time charts | partial | chart views `tabs/w12_Analysis.py:93` (`ChartImageView`), `:694` chart data, `:937` export; `tabs/parameter_trend_panel.py`; `tabs/trajectory_viewer.py`; pyqtgraph plots `tabs/well_plan_designer_panel.py:249` (grep) | chart inventory with formula audit, completeness matrix, cross-well comparison, dataset tests (7.1-7.4) | 7 |
| C-F engineering calculations | partial | `python tools/quality/engine_inventory.py --check` -> "engine inventory current" (audit B1); guard `tests/test_single_source_guard.py` = 39 passed; 20 ENGINE_OUTSIDE modules (SCOPE_INVENTORY classification table) | collapse the 7 duplicate formula groups (Phase 3); per-discipline gap closure (Phase 8) | 3, 8 |
| C-G dual Field/SI units with automatic conversion | partial | canonical module `core/unit_manager.py:1` ("Central unit conversion used by import, UI and reports", FORMULA_LOCATIONS B5); inline literals remain 61x 3.28084 / 32x 0.3048 / 14x 42.0 (FORMULA_LOCATIONS B1) | route UI/report conversions through unit_manager (Phase 2); coverage matrix + round-trip tests (Phase 4) | 2, 4 |
| C-H internal chatbot over the app's own data | partial | numbers gate `core/knowledge_answer.py:104` (`numbers_in_cited_source`) and `:371-375`; own-data scope `core/knowledge_retrieval.py:4-18`; offline loopback provider `core/local_llm.py:1-60` (audit C9 CONFIRMED) | question coverage, provider abstraction + detector, capability tests (Phase 9) | 9 |

## 2. Phase ledger

| phase | PR | base SHA | state | CI run id | result |
|---|---|---|---|---|---|
| 0 - trust restoration (3 defects) | PR #7 (phase-0 commits appended - see decision D1) | `6ee2a956b6d8e230a048f84af052c8f6d8a42ab5` | pushed; awaiting owner review | cannot be pre-filled (the push that creates the run also creates this file's commit); reported in PR #7 comment | reported in PR #7 comment; finalized in the next phase's update of this table |
| 1 - scope freeze | not started | - | - | - | - |
| 2 - units single source | not started | - | - | - | - |
| 3 - formula single source | not started | - | - | - | - |
| 4 - C-G completion | not started | - | - | - | - |
| 5 - C-A/C-B/C-C completion | not started | - | - | - | - |
| 6 - C-D completion | not started | - | - | - | - |
| 7 - C-E completion | not started | - | - | - | - |
| 8 - C-F completion | not started | - | - | - | - |
| 9 - C-H completion | not started | - | - | - | - |
| 10 - programme closure | not started | - | - | - | - |

## 3. Open owner decisions

- **D1 - how phase PRs land given the session's single-branch constraint.** Phase 0 could not open its own stacked PR: the session may only push to `arena/822d8296-drill-master` (PR #7's head branch), a stacked PR requires a *distinct* head branch, and no other branch contains `6ee2a95`. Options: **(a)** authorize creating a stacked `arena/*` branch per phase (matches this repository's stacked-branch pattern; recommended); **(b)** the owner merges each phase PR before the next phase starts (works with one branch but reintroduces the wait that stalled the old protocol); **(c)** every phase appends to PR #7 (loses per-phase isolation). **Recommendation: (a)**, fallback (b). Phase 0 itself was delivered under (c) as the only non-stalling option - see the PR #7 comment "Phase 0 report".
- **D2 - removal of frozen out-of-scope modules (decided at/after Phase 1).** From SCOPE_INVENTORY A5: `core/money.py` is live through `core/cost_semantics.py:177` (cost totals in w10/w12/w16), the WITSML pilot is live through `tabs/survey_revision_panel.py:63,195`. Options: remove now / remove after replacement / keep frozen indefinitely. **Recommendation: keep frozen** (Phase 1 adds banners + `docs/audit/FREEZE_IMPACT.md`), then decide per module with that evidence.
- **D3 - canonical value per inconsistent physical constant.** `pcf<->ppg` is INCONSISTENT (7.48052 x10, 7.4805 x1, 7.48 x11) and `psi/ft per ppg` has two encodings (0.052 vs exact 0.0519480) per `python tools/quality/constant_inventory.py`; open as M196 in `tools/quality/density_constant_inventory_m192.py:1-4`. Phase 3.3 will present the numeric effect of each choice. **Recommendation: adopt the exact value only where no asserted test number changes; otherwise keep the field-rounded value and document it.**
- **D4 - chatbot cloud provider.** `PRODUCT_SCOPE.md:60-66` explicitly defers provider choice; Phase 9 ships the interface with local Ollama as default and the cloud adapter unconfigured. **Recommendation: leave unconfigured until the owner picks a vendor.**

## 4. Known unverified

- 487 Qt-gated tests cannot run in this sandbox (no libGL; apt unreachable - `docs/audit/TEST_BASELINE.md` C1/C3). Qt/UI behaviour is verifiable only through CI.
- `tests/test_m29_release_closure.py::test_w12_mud_sample_is_not_two_directional_measurements` assertion remains unproven beyond its import point (TEST_BASELINE C4).
- GitHub Actions job **logs** are unfetchable (Actions blob storage blocked by the sandbox network allowlist); only run/job conclusions are observable. PR #7's pre-Phase-0 source-job failures are attributed to the three defects fixed in Phase 0 but are not log-verified.
- `docs/engineering/density_constant_inventory.json` has no committed golden file in the repository (audit B1), so `density_constant_inventory_m192.py --check` cannot run as-is.
- Phase-0 CI run id/result cannot be written into this file before the push that creates it (chicken-and-egg); it is recorded in the PR #7 comment and finalized in the next phase's update of the phase ledger.
