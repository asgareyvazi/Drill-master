# Full-Product Sprint Log

Date: 2026-10-13 (UTC)

## Scope and execution constraints

- Owner requested work on `sprint/full-product`; Arena's active-branch rule fixes this session to `arena/72010272-drill-master` and prohibits creating or switching branches. Work stays on the current branch; no other branch has been created or pushed.
- Worktree started with 793 modified/untracked path entries, including inherited work. Owner authorized committing that existing work after one full-suite baseline run.
- The initial local snapshot did not contain `AGENTS.md` or `PRODUCT_SCOPE.md`; `docs/engineering/OPEN_SOURCE_ADOPTION_REGISTER.md` was present and inspected. A later fetch showed the remote branch has the two scope files; both were read from the remote tree and are being integrated without creating another branch. No upstream repos were re-surveyed or copied.
- No production/runtime dependency or requirements file has been changed.

## Step 0 — Qt verification unblock attempts

1. `apt-get install -y libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libxcb-cursor0 xvfb` — failed because the unprivileged process could not acquire `/var/lib/dpkg/lock-frontend`.
2. `sudo -n apt-get install -y ...` — ran, but package metadata had no available package records for `libgl1`, `libegl1`, `libxkbcommon0`, `libdbus-1-3`, `libxcb-cursor0`, or `xvfb`.
3. `sudo -n apt-get update` — exited successfully but could not fetch Debian Bookworm, updates, or security indexes; all attempts reported connection failures to `deb.debian.org`.
4. Conda, Mamba, and Micromamba are not installed in the sandbox.
5. PyPI checks returned no projects for `libgl`, `libglvnd`, `mesa-libgl`, or `xorg-libgl`; `.venv/bin/python -m pip install libgl1 libegl1 libxkbcommon0 libdbus-1-3` failed with “No matching distribution found for libgl1”.
6. Downloaded and inspected the x86-64 `tinymesa` wheel in `/tmp` as a possible pip route. It contains `libtinymesa.so` and `libtinymesa_cpu.so`, not `libGL.so.1` or the required GL entry points, so it was not installed or used.
7. The snapshot did not contain `.venv`; recreated it from `requirements-lock.txt` and installed test-only `pytest`, `pytest-qt`, `pytest-cov`, `ruff`, and `hypothesis` into the ignored virtual environment. No project dependency file was changed.
8. `QT_QPA_PLATFORM=offscreen .venv/bin/python` importing `PySide6.QtWidgets` still fails with `ImportError: libGL.so.1`. `ldd` on the installed PySide6 extensions additionally reports missing `libEGL.so.1`, `libxkbcommon.so.0`, and `libdbus-1.so.3`. No screenshot-capable Qt runtime is available yet.

Full-suite baseline run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` — **pytest exit 3; 0 collected, 0 passed, 0 failed, 0 skipped**. Pytest stopped during `pytestqt.plugin.pytest_configure` because importing `PySide6.QtGui` raised `ImportError: libGL.so.1: cannot open shared object file`. The complete traceback was captured at `/tmp/full-pytest-baseline.log` (temporary, not a product artifact). This is an environment blocker, not a passing or failing product-test result. GUI acceptance and screenshots remain NOT RUN.

## Gate status and stop decision

- **G0 / Qt verification: BLOCKED.** The required shared libraries are absent, apt package indexes cannot be fetched from the sandbox's restricted network, no Conda toolchain is installed, and PyPI has no matching system-library wheels. No fake library, symlink, or screenshot substitute was used.
- **G1–G6: NOT RUN.** The strict sprint sequence stops here under the hard-blocker rule; none of the product gates is claimed PASS. No GUI dogfood or screenshot review was attempted.
- `tests/fixtures/real_samples/` is absent (zero owner-supplied real samples found); no real customer data was opened. The synthetic fixture corpus and dogfood harness are not started.
- The inherited worktree was 957 changed/untracked paths at the post-baseline inventory (269 tracked files and 688 untracked files). No untracked database, credential, or non-synthetic binary artifact was found; the one untracked workbook is named `tests/fixtures/synthetic_ddr_golden_a.xlsx`. Owner authorized committing this existing work after the baseline.
- Continue only after a Linux test runner with Qt's system dependencies is available. The branch remains the Arena-fixed `arena/72010272-drill-master`; no `sprint/full-product` branch was created. No PR is opened because no gate checkpoint passed.

## Remote-history reconciliation (2026-10-13)

- Fetch established that `origin/arena/72010272-drill-master` is at `e7e7343`, 429 remote-only commits beyond the shared base `4336ea3`; local `1d9075b` is one local-only commit. The remote contains `AGENTS.md` and `PRODUCT_SCOPE.md`, read from that exact tree. Their `Current Mission` paragraph is a narrower, apparently prior task (add those files and fix mud-type validation) that conflicts with this user's explicit full-product sprint; follow the explicit sprint scope while preserving the applicable repository safeguards: no unapproved code deletion, no unapproved dependencies, no scope expansion, and no packaging changes. G2 explicitly authorizes hierarchy enforcement; any database impact remains logged and must be tested. The remote is substantially more complete than the local snapshot.
- Ran a non-mutating `git merge-tree --write-tree origin/arena/72010272-drill-master HEAD`: it reported 16 path conflicts (including import pipeline, import service, SQL triggers, import dialog, migration tests, plus delete/modify audit evidence). Inspected each conflict class and relevant diffs before integration.
- Reconciled by starting a non-fast-forward merge (no branch switch), taking the remote as the base/product tree, retaining only additive local sprint code/tests/docs and restoring all 79 audit files deleted by the old local snapshot. For overlapping import and ownership changes, retained the local guarded CSV/source-identity path, drag/drop validation, SQL ownership triggers and their tests; kept remote migration tests and appended the local ownership case; retained the more complete local re-entrancy tests; took remote engineering/privacy documentation and audit evidence as canonical. The final CSV sheet-title regression has now run within the focused non-Qt subset.
- Reviewed the resulting 20-path local delta against the remote, with no file deletions or dependency-manifest changes relative to remote. `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -o addopts='' -q tests/test_import_router.py tests/test_ddr_import_pipeline.py tests/test_database_migration_acceptance.py tests/test_wellbore_ownership_integrity.py tests/test_professional_export_nested_report_info.py` — **37 passed in 10.92s** (focused non-Qt only). Ruff over the changed Python files reported **All checks passed**. Both `git diff --check` and `git diff origin/arena/72010272-drill-master --check` are clean. `git diff --cached --check` does report whitespace in a number of historical audit/log artifacts newly present relative to the old local checkpoint (for example captured pytest output and CSV evidence); these exact files are present on fetched `origin` and clean relative to it, so they were preserved without reformatting.
- The merge is conflict-resolved but not yet committed or pushed; handoff updated. The fetched remote has a Linux Source release-gate workflow (`.github/workflows/ci.yml`) that installs real Qt shared libraries and runs the complete suite on Python 3.11–3.13. After committing and pushing this merge checkpoint as a normal fast-forward update, inspect exact-SHA CI output; it will not by itself produce or prove visual screenshot review. Do not force-push or merge a PR.
