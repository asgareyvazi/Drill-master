# Sprint Handoff — Qt Runtime Blocker and Remote Reconciliation

## Current state

The local full-suite run remains blocked at Step 0: PySide6 cannot import `QtGui` because the sandbox lacks `libGL.so.1`; `ldd` also reports missing `libEGL.so.1`, `libxkbcommon.so.0`, and `libdbus-1.so.3`. A full `pytest` invocation exits during plugin configuration before collection. No GUI acceptance or screenshot review is claimed.

The branch histories have now been reconciled in an in-progress, conflict-resolved merge of local checkpoint `1d9075b` and remote `e7e7343` (the latter is the merge's second parent). The integration commit is not yet created or pushed. The 16 merge-conflict paths were reviewed, all 79 audit evidence files that the older local snapshot had deleted were restored, and the resulting working tree has zero deletions relative to the fetched remote. `AGENTS.md` and `PRODUCT_SCOPE.md` are now present in the merge result. No branch switch, force-push, or PR merge occurred.

Available non-Qt evidence on the current merge result:

- `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -o addopts='' -q tests/test_import_router.py tests/test_ddr_import_pipeline.py tests/test_database_migration_acceptance.py tests/test_wellbore_ownership_integrity.py tests/test_professional_export_nested_report_info.py` — **37 passed in 10.92s**. This is a targeted, non-Qt subset only; it is not the full suite or G0 acceptance.
- `.venv/bin/ruff check` over the changed Python modules/tests — **All checks passed**.
- `git diff --check` and `git diff origin/arena/72010272-drill-master --check` — clean; zero new dependency/requirements changes and zero file deletions relative to fetched remote. `git diff --cached --check` reports whitespace only in historical audit/log artifacts that exist unchanged on fetched `origin` (captured terminal output/CSV evidence); they were preserved rather than reformatted.

A remote Linux CI workflow (`.github/workflows/ci.yml`) installs actual Qt system libraries and can run the full source release suite after the integration commit is pushed. That is an alternate verification route for tests, but it will not itself satisfy the requested visual screenshot inspection unless screenshot artifacts are produced and reviewed.

## Exact baseline

Command:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

Result: exit code 3; **0 collected, 0 passed, 0 failed, 0 skipped**. Pytest's `pytestqt.plugin.pytest_configure` failed while importing `PySide6.QtGui` with `ImportError: libGL.so.1: cannot open shared object file`. The full stderr was captured temporarily at `/tmp/full-pytest-baseline.log`; it is not a repository artifact.

## Unblock attempts already made

1. `apt-get install -y libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libxcb-cursor0 xvfb` failed because the unprivileged process could not acquire the dpkg lock.
2. `sudo -n apt-get install -y ...` ran but could not find package records.
3. `sudo -n apt-get update` could not fetch Debian Bookworm indexes; the sandbox could not connect to `deb.debian.org`.
4. `conda`, `mamba`, and `micromamba` are not installed.
5. PyPI has no `libgl`, `libglvnd`, `mesa-libgl`, or `xorg-libgl` projects; pip install of Debian package names found no distribution. The `tinymesa` wheel inspected from PyPI does not contain the GL dispatch library or GL entry points and was not installed.
6. A venv was recreated from the locked runtime requirements and test-only packages; it is ignored and not part of the product diff. Offscreen Qt import still fails.

Do not create a fake `libGL.so.1`, symlink an unrelated renderer, disable Qt tests, or treat screenshots as verified. Provide a Linux runner/container with the actual shared libraries and Xvfb (or working offscreen support), or make a supported apt mirror reachable. Then verify `ldconfig -p` resolves the needed libraries and that a real QWidget can be created, grabbed, and visually inspected before restarting the sprint.

## Immediate safe continuation

1. Finish the already-resolved merge by reviewing `git diff origin/arena/72010272-drill-master`, stage the two updated reports, and commit a reconciliation checkpoint on the current Arena branch. Confirm `git merge-base --is-ancestor origin/arena/72010272-drill-master HEAD` before a normal `git push origin arena/72010272-drill-master`; never force-push.
2. After push, inspect the exact-SHA Linux Source release-gate run. Its workflow installs real Qt libraries, runs the complete source suite on Python 3.11–3.13 and checks the wheel. Record each exact status/result; do not treat this as screenshot inspection.
3. If the remote run fails, inspect the failing test/log and repair only the highest-impact product defect, add a regression, rerun locally where possible and in CI, then commit. If it succeeds, still arrange a real headless GUI screenshot artifact and visually inspect it before claiming G0.
4. Do not open a PR or claim a gate checkpoint until G0 is actually satisfied. Do not merge any PR.

## Next steps after Qt is available

1. Recreate the ignored venv if needed:
   ```bash
   python -m venv .venv
   .venv/bin/python -m pip install -r requirements-lock.txt pytest pytest-qt pytest-cov ruff hypothesis
   ```
2. Run the full suite with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q`, record the actual pass/fail/skip baseline, and run the Qt save tests plus a real dialog screenshot smoke test.
3. Read `docs/mission-reports/SPRINT_LOG.md` before continuing. Step 1–6 remain NOT RUN. No fixture corpus, dogfood CLI/GUI harness, or screenshot review was built.
4. There are zero files under `tests/fixtures/real_samples/`; only the existing synthetic fixture was found. Owner-authorized real samples are still needed for real-world import acceptance.
5. Continue on Arena's fixed branch `arena/72010272-drill-master`. The requested `sprint/full-product` branch cannot be created or checked out in this session. Do not merge any PR.

## Gates

- G0 Qt verification: **BLOCKED**.
- G1 Import: **NOT RUN**.
- G2 Hierarchy: **NOT RUN in this sprint** (prior ownership work exists in the current worktree, but does not satisfy this mission's full acceptance criteria).
- G3 Reports: **NOT RUN**.
- G4 Daily-use polish: **NOT RUN**.
- G5 Full tested-path quality: **NOT RUN**.
- G6 Windows readiness: **NOT RUN**.

No release-readiness claim is made. Full details and the branch/commit record are in `docs/mission-reports/SPRINT_LOG.md` and the branch history.
