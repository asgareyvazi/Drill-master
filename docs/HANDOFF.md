# Sprint Handoff — Qt Runtime Blocker

## Stop reason

The full-product sprint stopped at Step 0 after documented unblock attempts. PySide6 cannot import `QtGui` because the sandbox lacks `libGL.so.1`; `ldd` also reports missing `libEGL.so.1`, `libxkbcommon.so.0`, and `libdbus-1.so.3`. A full `pytest` invocation exits during plugin configuration before collection. This is an environment blocker; no GUI or product gate is claimed passed.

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
