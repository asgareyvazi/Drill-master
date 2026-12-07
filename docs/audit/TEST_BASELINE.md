# DrillMaster Test Baseline (verified)

Read-only audit on base commit `5bf0268c83db019e4a3472fd775375ff27815573`. Companion machine-readable file: `docs/audit/test_baseline.json` (every test with outcome; all non-passing tests carry category, root cause and evidence).

## C1 - Environment

| item | value |
|---|---|
| OS | Debian GNU/Linux 12 (bookworm), x86_64 |
| Python | 3.11.2 (venv at /tmp/drillvenv, outside the repo) |
| Dependencies | installed from **`requirements-lock.txt`** (the repo's lock file) per the audit rule; `pytest` and `build` installed separately as dev tools - the lock header states "Development tools such as pytest, ruff, and build are intentionally not runtime dependencies" |
| PySide6 | 6.8.1.1 (from the lock) |
| libGL.so.1 | **MISSING** |
| libxkbcommon.so.0 | **MISSING** |
| libEGL.so.1 | **MISSING** |
| libdbus-1.so.3 | **MISSING** |
| libfontconfig.so.1 | **MISSING** |
| apt | **unreachable** - `sudo apt-get update` fails with "Connection failed [deb.debian.org]" (sandbox network allowlist: github.com, codeload.github.com, api.github.com, registry.npmjs.org, pypi.org, files.pythonhosted.org); `sudo apt-get install libgl1` -> "Unable to locate package" |
| `QT_QPA_PLATFORM=offscreen` | set for the run - **does not help**: the failure is `ImportError: libGL.so.1` at shared-library load time during `from PySide6 import QtWidgets`, before any platform plugin initialises |

**Which approach worked:** none for Qt. No Qt-importing test can run in this sandbox; non-Qt tests run normally. The baseline below therefore reports the honest sandbox state rather than a Qt-capable CI state.

## C2 - Full-suite run

Final command used (exactly as recorded in `test_baseline.json`):

```
QT_QPA_PLATFORM=offscreen /tmp/drillvenv/bin/python -m pytest tests -q -rA --continue-on-collection-errors -p no:cacheprovider --junitxml=/tmp/junit.xml
```

Notes on flags: `pyproject.toml [tool.pytest.ini_options] addopts = "-q"` adds a second `-q`; no adjustment was needed otherwise. The run completed to 100%.

| metric | value |
|---|---|
| passed | **4892** |
| failed | **175** |
| errors | **317** (of which **141 are module-level collection errors**, all `libGL.so.1` import failures; 176 are test-level errors) |
| skipped | **46** |
| collection errors (modules) | **141** |
| total tests | 5430 |
| wall time | **1386.014 s (~23m 06s)** (junit `time` attribute) |
| exit code | 1 (pytest `PYTEST_EXIT=1`) |

## C3 - Classification of every failed / errored test

All 492 non-passing tests are classified in `docs/audit/test_baseline.json`. Grouped counts:

| category | count | grouped root cause |
|---|---|---|
| ENV_QT_LIBS | **487** | 486 x `ImportError: libGL.so.1` (direct import, or a subprocess child importing PySide6 - e.g. all `*_in_subprocess` smoke tests, `test_ddr_save_atomicity`, `test_m29_release_closure::test_w12_mud_sample...`, `test_m112_dependency_audit::test_d30...`) + 1 x `test_m119_adversarial::test_the_must_not_raise...` (child probe dies on libGL -> empty stdout -> IndexError) |
| ENV_DEPENDENCY | **2** | `test_release_boundary_imports::test_wheel_from_tracked_population_starts`, `test_release_population_has_no_cache_or_evidence_artifacts` - `No module named build` (dev package absent from the lock; after `pip install build` the wheel builds and the first test then fails on the latent libGL issue) |
| REAL_BUG | **1** | `test_exception_scan::test_repository_does_not_exceed_the_unexplained_silent_ceiling` - see C4 |
| STALE_SNAPSHOT | **2** | `test_m113_constant_inventory::test_the_committed_inventory_is_current`, `test_m403_m411_ledger_and_mutant_audit::test_the_committed_ledger_is_current_and_covers_m1_to_m400` - see C4 |
| FLAKY | **0** | no test was observed passing and failing across reruns in this environment (see BHA note in C4 - it passes consistently here) |
| UNKNOWN | **0** | every non-passing test's failure text matched one of the categories above |
| **total non-passing** | **492** | 175 failed + 317 errors |

Passing (4892) and skipped (46) tests are listed in `test_baseline.json` as `nodeid` + `outcome` only, per the required format.

## C4 - Investigated tests (root cause with evidence)

### tests/test_m113_constant_inventory.py - **STALE_SNAPSHOT**
- The pytest repr suggests a `cost per length` per-metre vs per-foot disagreement. **That is a repr artifact**: a deep comparison of `scan()` vs the committed `docs/engineering/constant_inventory.json` shows `cost per length` is **identical on both sides** (`per foot`: uses=20, files={bit_runs:4, calculator_contracts:7, bit_performance:2, report_engine:3, w13:4}; `per metre`: uses=36, same files). The committed file is written with `sort_keys=True` (`tools/quality/constant_inventory.py:160`) while the in-memory scan dict has insertion order, so pytest prints different first keys, and the middle of the long repr is elided - hiding the real difference.
- **Real difference:** `conventions.dog-leg severity unit`, `deg/30 m`: scan **74** vs committed **73**; file-level diff = `core/hydraulics_workflow.py` (scan=1, committed=None). `deg/100 ft` (24), all `quantities`, `temperature unit` and `version` match.
- **Which side is correct:** the **scan** - it tokenizes the current code (`constant_inventory.py:124-157`), and the document test `test_conventions_and_the_document_agree_with_the_scan` passes against the same scan. The committed JSON is the stale artifact (introduced together with the scanner in `d2b1d1a` without a final regeneration).
- Do-not-fix note: regenerating is `python tools/quality/constant_inventory.py --write` (proposal only).

### tests/test_bha_bit_ownership_integrity.py - **passes in this baseline (old failure was the old environment)**
- In the recorded run **all 14 tests pass** (junit shows `passed` for every `TestLongitudinalImport`, `TestPersistenceBoundary`, `TestServiceOwnershipGuards`, `TestPhysicalSchema` node).
- Isolated reruns: `pytest tests/test_bha_bit_ownership_integrity.py::TestLongitudinalImport -q` -> **4 passed, twice**.
- The historical failure (`assert 0 == 2 wells` in `test_rig_is_not_bha_bit_identity`, from the pre-lock sandbox that installed unpinned `requirements.txt` ranges) does **not** reproduce with `requirements-lock.txt` (SQLAlchemy 2.0.36). Root cause of the old failure: **ENV_DEPENDENCY** (unpinned dependency versions in that environment), not a data bug and not a fixture bug - `_mem_import_env`/`_import` (`tests/test_bha_bit_ownership_integrity.py:248-262`) use the same in-memory `memory_manager`/`import_ddr` helpers that work here.

### tests/test_ddr_save_atomicity.py - **ENV_QT_LIBS**
- Both tests spawn a child (`tests/test_ddr_save_atomicity.py:15-24`, `_run`) that does `from tabs.w2_Daily_Report import DailyReportWidget`; the child dies with `ImportError: libGL.so.1` (stderr captured in the assertion at `:24`), so `returncode == 0` fails.
- The test even sets `LD_LIBRARY_PATH=/home/user/qt-libs` (`:20`) - that directory does not exist in this sandbox.

### tests/test_m112_dependency_audit.py - **ENV_QT_LIBS (only remaining failure)**
- With the lock installed, 8 of 9 tests **pass**, including `test_every_pinned_package_has_a_licence_class_and_copyleft_is_an_owner_gate` and `test_the_committed_audit_is_current_and_has_no_failure` (they failed in the previous unpinned sandbox where a newer PyMuPDF carried different license metadata - that was ENV_DEPENDENCY).
- Only `test_d30_the_vendor_workbook_sheet_is_chosen_with_the_pyside6_dialog` fails: `from PySide6 import QtWidgets` at `tests/test_m112_dependency_audit.py:88` -> libGL.

### tests/test_m29_release_closure.py::test_w12_mud_sample_is_not_two_directional_measurements - **ENV_QT_LIBS**
- Fails at collection of its helper import: `from test_w12_analytics_truth import _Stub` -> `tests/test_w12_analytics_truth.py:29` -> `tabs/w12_Analysis.py:26` (`from PySide6.QtGui import QColor, QTextDocument`) -> `ImportError: libGL.so.1`. Reproduced in isolation.
- The assertion itself (`mud_weight == 1.2`, `mw_in/mw_out` semantics, `tests/test_m29_release_closure.py:512-529`) is **UNVERIFIED** beyond that point - proving or refuting it needs a Qt-capable environment.

### tests/test_exception_scan.py - **REAL_BUG**
- `tools/quality/exception_scan.py --check .github/exception-silent-ceiling.json` reports `silent_unexplained: 84` vs ceiling `total: 83`, and `tabs: 1` vs ceiling `tabs: 0`.
- `--list-silent` names exactly one new tabs handler: **`tabs/well_plan_designer_panel.py:279`** - `except (TypeError, ValueError): return False` inside `_editor_matches_open_revision` (`:272-279`) with no `# silent-ok: <reason>` marker.
- The ceiling file's own rule (`.github/exception-silent-ceiling.json` `_doc`) says "never raise it" - so the stale side is not the JSON; the code introduced an unexplained silent handler. Suspected bug file:line = `tabs/well_plan_designer_panel.py:278-279`. Diagnosis only; not fixed in this PR.

## C5 - Format

`docs/audit/test_baseline.json` follows the required schema: `base_commit`, `environment`, `command`, `totals`, `tests[]`. Non-passing entries carry `category` (`ENV_QT_LIBS|ENV_DEPENDENCY|REAL_BUG|STALE_SNAPSHOT|FLAKY|UNKNOWN`), `root_cause`, `evidence`. Passing/skipped entries carry `nodeid` + `outcome` only.

## C6 - Recommended fix order (proposal only; REAL_BUG and STALE_SNAPSHOT items, ranked by user impact)

| # | item | category | files it would touch | size | why this rank |
|---|---|---|---|---|---|
| 1 | Unexplained silent exception handler in the well-plan designer breaches the ratchet (`tabs/well_plan_designer_panel.py:278-279`) | REAL_BUG | `tabs/well_plan_designer_panel.py` (add `# silent-ok:` marker if deliberate, or surface the error) | **S** | a swallowed `TypeError/ValueError` in plan-revision matching can hide real UI defects from users; it also keeps the release-gate test red |
| 2 | `docs/engineering/constant_inventory.json` stale by one `deg/30 m` occurrence (`core/hydraulics_workflow.py`) | STALE_SNAPSHOT | `docs/engineering/constant_inventory.json` (regenerate via `python tools/quality/constant_inventory.py --write`) | **S** | engineering-constant drift stops being visible to the guard; wrong constants could otherwise re-enter unnoticed |
| 3 | `docs/engineering/M403_TRACEABILITY_LEDGER_M1_M400.md` stale vs generator | STALE_SNAPSHOT | `docs/engineering/M403_TRACEABILITY_LEDGER_M1_M400.md` (regenerate via `python tools/quality/traceability_ledger_m403.py --write`, then review the diff) | **S/M** | traceability evidence for M1-M400 is process-level, not user-facing; mechanical regeneration plus a review pass |

Not ranked here (environmental, not repo defects): install Qt system libs (blocked by sandbox network) and add the `build` dev package to the sandbox venv (already verified to move `test_release_boundary_imports` past its first failure).
