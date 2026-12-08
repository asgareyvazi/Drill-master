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
| 0 - trust restoration (3 defects) | PR #7 (phase-0 commits appended - see decision D1) | `6ee2a956b6d8e230a048f84af052c8f6d8a42ab5` | delivered; report posted as PR #7 comment `issuecomment-7487747504` | source `47846155337`, windows `47846155343` (back-filled by Phase 1 per B11) | windows SUCCESS; source FAILURE = exactly 2 pre-existing out-of-scope Qt-red tests (m686, m672), both resolved in Phase 1; check annotations collected=6836 passed=6830 skipped=4 failed=2 errors=0; local full suite zero new failures vs `test_baseline.json` |
| 1 - scope freeze + out-of-scope CI red | PR #7 (appended - A1 fallback: the platform binds this session to one branch) | `103b291e8db8bf58c6a4c3d4cec31137dffd8c7f` | pushed; awaiting owner review | pending - back-filled by Phase 2's ledger update (B11); see the Phase 1 PR #7 comment | freeze guard 2 passed; banners = comment-only diff over the 16 frozen files; full-suite diff vs `test_baseline.json` = zero new failures; CI run id + conclusion appended to PR #7 |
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

- **D1 - how phase PRs land given the session's single-branch constraint. RESOLVED by programme Section A1** (owner authorises stacked `arena/phase<N>` branches with one PR per phase; the platform still binds this session to a single branch, so Phase 1 applies A1's own fallback and appends to PR #7 without stalling, stated in one line). Original question: Phase 0 could not open its own stacked PR: the session may only push to `arena/822d8296-drill-master` (PR #7's head branch), a stacked PR requires a *distinct* head branch, and no other branch contains `6ee2a95`. Options: **(a)** authorize creating a stacked `arena/*` branch per phase (matches this repository's stacked-branch pattern; recommended); **(b)** the owner merges each phase PR before the next phase starts (works with one branch but reintroduces the wait that stalled the old protocol); **(c)** every phase appends to PR #7 (loses per-phase isolation). **Recommendation: (a)**, fallback (b). Phase 0 itself was delivered under (c) as the only non-stalling option - see the PR #7 comment \"Phase 0 report\".
- **D2 - removal of frozen out-of-scope modules. RESOLVED by programme Section A3** (freeze + document + guard only; removal happens only in a separate owner-initiated PR). Phase 1 delivered the per-module evidence in `docs/audit/FREEZE_IMPACT.md` and the frozen table in `PRODUCT_SCOPE.md`; the recommendations there are now input to the owner's removal decision, not an open method question.
- **D3 - canonical value per inconsistent physical constant. RESOLVED by programme Section A4** (adopt the exact physical value only where no asserted test number moves; otherwise keep the field-rounded value, document the deviation and its magnitude in `docs/engineering/`, and list it as an owner decision; never silently change a result). Numeric effects remain to be presented per constant in Phase 3.
- **D4 - chatbot cloud provider. RESOLVED by programme Section A5** (interface + local Ollama default + cloud adapter present but unconfigured; no vendor, no bundled model). Phase 9 ships exactly that.

## 4. Known unverified

- 487 Qt-gated tests cannot run in this sandbox (no libGL; apt unreachable - `docs/audit/TEST_BASELINE.md` C1/C3). Qt/UI behaviour is verifiable only through CI.
- `tests/test_m29_release_closure.py::test_w12_mud_sample_is_not_two_directional_measurements` assertion remains unproven beyond its import point (TEST_BASELINE C4).
- GitHub Actions job **logs** are unfetchable (Actions blob storage blocked by the sandbox network allowlist); run/job conclusions are observable, and the check-runs **annotations** API (`gh api repos/asgareyvazi/Drill-master/check-runs/<jobId>/annotations`) is the proven substitute for per-test failure evidence (used for Phase 0 and Phase 1: it reproduced every failed test's assertion message). PR #7's pre-Phase-0 source-job failures are attributed to the three defects fixed in Phase 0 but are not log-verified.
- `docs/engineering/density_constant_inventory.json` has no committed golden file in the repository (audit B1), so `density_constant_inventory_m192.py --check` cannot run as-is.
- This file's own CI run id/result follow the same chicken-and-egg as Phase 0's did: they are back-filled by the next phase's ledger update (B11), which Phase 1 has now performed for Phase 0.
