"""Phase 1 launch reliability: the REAL application start-up path (``app.DrillMasterApp``: splash, development
auto-login, startup dialog, MainWindow) in a subprocess, offscreen, on a throw-away data directory.

Asserts what a user would notice: the main window appears; every reachable push / tool button on every tab page has
a handler (no dead controls); opening tabs raises no modal dialog or message box; with a selected well, every
top-level tab shows the well context. Linux offscreen Qt: not Windows desktop acceptance (P17).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_real_app_launches_with_no_dead_controls_and_well_context_everywhere(tmp_path):
    out = tmp_path / "launch.json"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for key in ("DRILLMASTER_DATA_DIR", "DRILLMASTER_DB_PATH", "DRILLMASTER_ENVIRONMENT"):
        env.pop(key, None)
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "dev", "launch_probe.py"), "--well-context",
                           "--json", str(out)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["main_window"] == "MainWindow" and result["exit_code"] == 0
    assert result["modal_dialogs_accepted"] == ["StartupDialog"]
    assert result["tab_count"] >= 20
    assert result["buttons_scanned"] > 300, result["buttons_per_tab"]       # the probe really visited the pages
    assert result["dead_control_candidates"] == []
    assert result["modal_dialogs_during_navigation"] == []
    assert result["message_boxes_during_navigation"] == []
    context = result["well_context"]
    assert context["status_bar_names_well"]
    assert context["tabs_without_any_well_context"] == []
    assert len(context["context_bar"]) == result["tab_count"]
