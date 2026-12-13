"""Launch probe: start the REAL DrillMaster application (``app.DrillMasterApp``) offscreen, accept the startup
dialog the way a user would, then inventory the main window and quit.

Sandbox / CI use only; this is not desktop acceptance (P17). It runs in a throw-away data directory with a
throw-away bootstrap password, so no user data or credential is touched.

    LD_LIBRARY_PATH=~/qt-libs QT_QPA_PLATFORM=offscreen python tools/dev/launch_probe.py [--json OUT]

Reports: whether the main window appeared, the top-level tab titles, whether a well selector exists, and every
visible push / tool button that has no click handler, no menu and no default action ("dead control" candidates).
Exit status 0 only when the main window appeared and the probe completed.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


_SIGNALS = ("clicked()", "clicked(bool)", "pressed()", "released()", "toggled(bool)")
_BASELINE: dict = {}


def _receivers(button) -> tuple:
    from PySide6.QtCore import SIGNAL

    return tuple(button.receivers(SIGNAL(sig)) for sig in _SIGNALS)


def _baseline(cls) -> tuple:
    # Qt connects some classes internally (a QToolButton listens to its own clicked signal); only connections
    # beyond those of a fresh, unconnected instance of the same class count as a handler.
    from PySide6.QtWidgets import QPushButton, QToolButton

    base = QToolButton if issubclass(cls, QToolButton) else QPushButton
    if base not in _BASELINE:
        probe = base()
        _BASELINE[base] = _receivers(probe)
        probe.deleteLater()
    return _BASELINE[base]


def _button_is_dead(button) -> bool:
    from PySide6.QtWidgets import QToolButton

    if any(n > b for n, b in zip(_receivers(button), _baseline(type(button)))):
        return False
    if button.menu() is not None:
        return False
    if isinstance(button, QToolButton) and button.defaultAction() is not None:
        return False
    if button.isCheckable() and getattr(button, "group", lambda: None)() is not None:
        return False
    return True


def inventory(window) -> dict:
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QDialogButtonBox, QPushButton, QTabWidget, QToolButton

    tabs = window.findChild(QTabWidget)
    titles = [tabs.tabText(i) for i in range(tabs.count())] if tabs is not None else []
    well_selectors = [c.objectName() or c.toolTip() or "combo" for c in window.findChildren(QComboBox)
                      if "well" in (c.objectName() + c.toolTip() + c.accessibleName()).lower()]
    from PySide6.QtWidgets import QApplication

    dead, seen, scanned = [], set(), []

    def visit_all_tabs():
        # every page of every (nested) tab widget is shown once, so lazily built pages and hidden buttons count
        for _round in range(3):
            for tw in window.findChildren(QTabWidget):
                for i in range(tw.count()):
                    tw.setCurrentIndex(i)
                    QApplication.processEvents()
                    collect(tw.widget(i))
            for tw in window.findChildren(QTabWidget):
                tw.setCurrentIndex(0)

    def collect(scope):
        for button in scope.findChildren(QAbstractButton):
            if id(button) in seen:
                continue
            check(button)

    def check(button):
        if not isinstance(button, (QPushButton, QToolButton)) or not reachable(button):
            return
        seen.add(id(button))
        scanned.append(tab_path(button).split(" > ")[0] or "(window)")
        from PySide6.QtCore import QObject

        if isinstance(QObject.parent(button), QDialogButtonBox):
            return
        owner = QObject.parent(button)
        if owner is not None and type(owner).__name__ in ("QTabBar", "QScrollBar"):
            return
        if _button_is_dead(button):
            dead.append({"text": button.text(), "tooltip": button.toolTip()[:120], "object": button.objectName(),
                         "tab": tab_path(button)})

    def reachable(widget):
        # hidden only because it sits on a non-current page of a tab / stacked widget -> reachable by navigation
        from PySide6.QtCore import QObject
        from PySide6.QtWidgets import QStackedWidget

        node = widget
        while node is not None and node is not window:
            parent = QObject.parent(node)
            if node.isHidden() and not isinstance(parent, QStackedWidget):
                return False
            node = parent
        return True

    def tab_path(widget):
        from PySide6.QtCore import QObject

        # QObject.parent explicitly: several DrillMaster widgets assign ``self.parent = ...`` and shadow the method
        names, child, node = [], widget, QObject.parent(widget)
        while node is not None:
            if isinstance(node, QTabWidget):
                for i in range(node.count()):
                    if node.widget(i) is child or node.widget(i).isAncestorOf(widget):
                        names.append(node.tabText(i))
                        break
            child, node = node, QObject.parent(node)
        return " > ".join(reversed(names))

    collect(window)
    visit_all_tabs()
    return {"main_window": type(window).__name__, "tab_count": len(titles), "tabs": titles,
            "well_selectors": well_selectors, "buttons_scanned": len(scanned),
            "buttons_per_tab": {t: scanned.count(t) for t in dict.fromkeys(scanned)}, "dead_control_candidates": dead}


PROBE_WELL = "PROBE-SYNTH-WELL-7Q"     # synthetic; unique so a match cannot be a coincidence


def _visible_texts(page) -> list:
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit

    texts = []
    for w in page.findChildren(QLabel):
        texts.append(w.text())
    for w in page.findChildren(QComboBox):
        texts.append(w.currentText())
    for w in page.findChildren(QLineEdit):
        texts.append(w.text())
    for w in page.findChildren(QGroupBox):
        texts.append(w.title())
    for w in page.findChildren(QAbstractButton):
        texts.append(w.text())
    return texts


def well_context(app, window) -> dict:
    """Select a synthetic well exactly as the hierarchy tree does (``MainWindow.navigate_to``) and report, per
    top-level tab, whether the tab shows the well name after the user opens it."""
    from core.database import Company, Project, Well

    db = window.db_manager
    session = db.create_session()
    try:
        company = Company(name="Probe Synthetic Co")
        session.add(company)
        session.flush()
        project = Project(company_id=company.id, name="Probe Synthetic Project")
        session.add(project)
        session.commit()
        project_id = project.id
    finally:
        session.close()
    if not db.save_well({"project_id": project_id, "name": PROBE_WELL}):
        return {"error": "the synthetic well could not be saved"}
    session = db.create_session()
    try:
        well_id = session.query(Well.id).filter(Well.name == PROBE_WELL).scalar()
    finally:
        session.close()
    window.navigate_to({"type": "well", "id": well_id})
    app.processEvents()
    tabs = window.tab_widget
    per_tab, bar_per_tab = {}, {}
    bar = getattr(window, "well_context_bar", None)
    for i in range(tabs.count()):
        tabs.setCurrentIndex(i)
        for _ in range(5):
            app.processEvents()
        title = tabs.tabText(i)
        per_tab[title] = any(PROBE_WELL in (t or "") for t in _visible_texts(tabs.widget(i)))
        if bar is not None:
            bar_per_tab[title] = {"state": bar.state, "text": bar.label.text(), "visible": bar.isVisible()}
    status = window.current_well_label.text()

    def covered(title):
        entry = bar_per_tab.get(title, {})
        on_bar = entry.get("visible") and (PROBE_WELL in entry.get("text", "") or entry.get("state") == "global")
        return per_tab[title] or bool(on_bar)

    return {"well_id": well_id, "status_bar": status, "status_bar_names_well": PROBE_WELL in status,
            "tab_shows_well": per_tab, "context_bar": bar_per_tab,
            "tabs_without_own_well_label": [t for t, ok in per_tab.items() if not ok],
            "tabs_without_any_well_context": [t for t in per_tab if not covered(t)]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", help="write the inventory here")
    parser.add_argument("--well-context", action="store_true",
                        help="create a synthetic well, select it through the tree navigation path and report which "
                             "top-level tabs visibly name it")
    args = parser.parse_args(argv)

    data = tempfile.mkdtemp(prefix="drillmaster-launch-probe-")
    os.environ.update({"DRILLMASTER_ENV": "development", "DRILLMASTER_DATA_DIR": data,
                       "DRILLMASTER_DB_PATH": str(Path(data) / "probe.db"), "DRILLMASTER_AUTO_LOGIN": "1",
                       "DRILLMASTER_ADMIN_PASSWORD": "Probe-" + secrets.token_urlsafe(18), "DRILLMASTER_AI_IMPORT": "0"})
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog, QMessageBox

    from app import DrillMasterApp

    result: dict = {"main_window": None, "modal_dialogs_accepted": [], "message_boxes": []}
    for name in ("information", "warning", "critical", "question"):
        original = getattr(QMessageBox, name)

        def _record(*a, _n=name, _o=original, **k):
            result["message_boxes"].append({"kind": _n, "title": str(a[1]) if len(a) > 1 else "",
                                            "text": str(a[2])[:300] if len(a) > 2 else ""})
            # a question is declined, so the probe never walks into a follow-up flow on its own; only the final
            # "Exit" confirmation of the probe's own quit is accepted
            if _n == "question":
                exiting = len(a) > 1 and str(a[1]) == "Exit"
                return QMessageBox.StandardButton.Yes if exiting else QMessageBox.StandardButton.No
            return QMessageBox.StandardButton.Ok
        setattr(QMessageBox, name, staticmethod(_record))

    original_exec = QDialog.exec

    def _accepting_exec(dialog, *a, **k):
        # the dialog is really built and shown; it is accepted on the next event-loop tick, as a user clicking OK
        result["modal_dialogs_accepted"].append(type(dialog).__name__)
        QTimer.singleShot(0, dialog.accept)
        return original_exec(dialog, *a, **k)

    def _rejecting_exec(dialog, *a, **k):
        # after start-up, a modal dialog that opens while the user only navigates is a finding; it is rejected
        result["modal_dialogs_during_navigation"].append(type(dialog).__name__)
        QTimer.singleShot(0, dialog.reject)
        return original_exec(dialog, *a, **k)

    result["modal_dialogs_during_navigation"] = []
    QDialog.exec = _accepting_exec
    try:
        app = DrillMasterApp([sys.argv[0]])
    finally:
        QDialog.exec = _rejecting_exec
    window = getattr(app, "main_window", None)
    if window is None or not window.isVisible():
        result["error"] = "the main window did not appear"
        code = 1
    else:
        for _ in range(10):
            app.processEvents()
        result.update(inventory(window))
        if args.well_context:
            try:
                result["well_context"] = well_context(app, window)
            except Exception as exc:       # recorded, not hidden: the app's modal crash dialog would block offscreen
                import traceback
                result["error"] = f"well-context probe failed: {type(exc).__name__}: {exc}"
                result["traceback"] = traceback.format_exc()[-3000:]
        QTimer.singleShot(0, app.quit)
        code = app.exec()
    QDialog.exec = original_exec
    result["exit_code"] = code
    result["message_boxes_during_navigation"] = [m for m in result["message_boxes"] if m["title"] != "Exit"]
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.json:
        Path(args.json).write_text(text, encoding="utf-8")
    print(text)
    return 0 if result.get("main_window") and "error" not in result else 1


if __name__ == "__main__":
    raise SystemExit(main())
