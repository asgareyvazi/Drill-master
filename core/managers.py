"""Managers - StatusBar, AutoSave, Shortcut, plus new Architecture Managers for Intelligence Platform

P0: Existing managers kept
P1/P2 Future: NavigationManager, TabRegistry, ContextManager, MenuManager, ExportCoordinator, ImportCoordinator, WindowStateManager
"""

import logging
import weakref

from PySide6.QtCore import QTimer

from core.qt_lifetime import weak_or_strong

logger = logging.getLogger(__name__)


class StatusBarManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._main_window_ref = None
            # M132 (D49): weak values. A strong registry kept every disposed tab's wrapper tree alive until a tab
            # of the same name registered again or the interpreter exited, then an arbitrary garbage-collection
            # pass freed its Qt / Matplotlib wrappers inside unrelated Qt work (native crash, the M50 hazard).
            cls._instance._widgets = weakref.WeakValueDictionary()
        return cls._instance

    def register_main_window(self, main_window):
        # M265 (D74): weak. The process-wide singleton held the last registered window strongly, so a closed
        # window stayed alive (with its ~9,500 widgets) until the next window registered or the process ended.
        self._main_window_ref = weak_or_strong(main_window)

    def unregister_main_window(self, main_window):
        """Forget ``main_window`` if it is the registered one (accepted close); another window stays."""
        if self._main_window is main_window:
            self._main_window_ref = None

    @property
    def _main_window(self):
        ref = self._main_window_ref
        return ref() if ref is not None else None

    def _reset_ready(self, window_ref):
        window = window_ref()
        label = getattr(window, "status_label", None) if window is not None else None
        if label is not None:
            try:
                label.setText("✅ Ready")
            except RuntimeError:        # the label's C++ object was already destroyed with its window
                logger.debug("status label gone before the ready reset")

    def register_widget(self, name, widget):
        self._widgets[name] = widget

    def show_message(self, source, message, timeout=3000):
        try:
            if self._main_window and hasattr(self._main_window, 'status_label'):
                self._main_window.status_label.setText(message)
                if timeout:
                    window_ref = self._main_window_ref
                    QTimer.singleShot(timeout, lambda: self._reset_ready(window_ref))
        except Exception:
            logger.info(f"{source}: {message}")

    def show_success(self, source, message):
        self.show_message(source, f"✅ {message}", 3000)

    def show_error(self, source, message):
        self.show_message(source, f"❌ {message}", 5000)

    def show_warning(self, source, message):
        self.show_message(source, f"⚠️ {message}", 4000)

    def show_progress(self, source, message):
        self.show_message(source, f"⏳ {message}", 2000)


class AutoSaveManager:
    def __init__(self):
        self._timers = {}
        self._enabled = True

    def enable_for_widget(self, name, widget, interval_minutes=5):
        """Enable autosave using the manager's established minute unit.

        Re-enabling a name replaces the existing timer so repeated setup calls
        cannot leave multiple save timers attached to the same widget.
        """
        if not self._enabled:
            return None

        existing = self._timers.pop(name, None)
        if existing is not None:
            existing.stop()
            existing.deleteLater()

        timer = QTimer(widget)
        timer.timeout.connect(
            lambda: self.save_widget(name, widget)
        )
        timer.start(int(interval_minutes * 60 * 1000))
        self._timers[name] = timer
        return timer

    @staticmethod
    def hidden_clean_pending(widget) -> bool:
        """M153: a hidden tab whose selected context is still pending and which holds no edits.

        Its timer has nothing to save - the CONTEXT_BLOCKED guard would only repeat that every interval. Any
        doubt (visible, edited, unknown dirtiness, no readiness contract) answers False, so the guard runs.
        """
        ready = getattr(widget, "save_context_ready", None)
        visible = getattr(widget, "isVisible", None)
        if not callable(ready) or not callable(visible):
            return False
        try:
            return (not ready()) and (not visible()) and getattr(widget, "is_dirty", None) is False
        except Exception:                      # an unknown state keeps the guard
            import logging
            logging.getLogger("core.managers").debug("Auto-save readiness unknown; guard kept", exc_info=True)
            return False

    @staticmethod
    def save_widget(name, widget):
        from core.save_outcome import SaveOutcome, save_all
        if AutoSaveManager.hidden_clean_pending(widget):
            import logging
            explain = getattr(widget, "context_block_reason", None)
            logging.getLogger("core.managers").debug(
                "Auto-save skipped for %s: no edits; %s", name, explain() if callable(explain) else "context pending")
            return SaveOutcome()               # nothing edited, no saver called: truthfully NO_CHANGES
        callback = getattr(widget, "save_changes", None) or getattr(widget, "save_data", None)
        result = save_all([(name, callback)] if callable(callback) else [])
        if not result:
            import logging
            log = logging.getLogger("core.managers")
            # CONTEXT_BLOCKED means the tab has no loaded context — the guard is
            # working as intended; warning every autosave interval is noisy (the
            # user sees it repeatedly). Real save failures remain warnings.
            disposition = ""
            try:
                disposition = str(getattr(result, "disposition", "") or "")
            except Exception as exc:
                log.debug("Unable to inspect autosave disposition: %s", type(exc).__name__)
                disposition = ""
            if disposition == "CONTEXT_BLOCKED":
                log.debug("Auto-save skipped for %s: %s", name, result.summary())
            else:
                log.warning("Auto-save: %s", result.summary())
        return result

    def active_timer_count(self) -> int:
        """Autosave timers currently running (for status displays)."""
        return sum(1 for timer in self._timers.values() if timer.isActive())

    def set_enabled(self, enabled):
        self._enabled = enabled
        for timer in self._timers.values():
            if enabled:
                timer.start()
            else:
                timer.stop()


class TableButtonManager:
    def __init__(self, table):
        self.table = table


class TableManager:
    """Thin, standard table-row manager used across the report tabs.

    API (used by w4/w5/w6/w7/w8/w10/w12):
        add_row(data=None)               -> inserts a row (QTableWidgetItem
                                           for strings, cell widgets for
                                           non-str values)
        delete_row()                     -> removes the current row
        set_alternating_row_colors(bool) -> forwards to the table
        import_from_csv(filename)        -> loads rows from a CSV file
        remove_row()                     -> alias of delete_row()
    """

    def __init__(self, table, parent=None):
        self.table = table
        self.parent = parent

    def _widget_for(self, value):
        try:
            from PySide6.QtWidgets import QTableWidgetItem
            from PySide6.QtCore import Qt
        except Exception:
            return None
        item = QTableWidgetItem(str(value))
        item.setFlags(
            Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable
        )
        return item

    def add_row(self, data=None):
        table = self.table
        row = table.rowCount()
        table.insertRow(row)
        if data is None:
            return row
        for col, value in enumerate(data[: table.columnCount()]):
            item = self._widget_for(value)
            if item is not None:
                table.setItem(row, col, item)
        return row

    def delete_row(self):
        table = self.table
        row = table.currentRow()
        if row >= 0:
            table.removeRow(row)

    remove_row = delete_row

    def set_alternating_row_colors(self, enabled):
        try:
            self.table.setAlternatingRowColors(bool(enabled))
        except Exception as e:
            logger.error(f"set_alternating_row_colors error: {e}")

    def import_from_csv(self, filename):
        import csv
        try:
            with open(filename, "r", encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            if not rows:
                return
            table = self.table
            table.setRowCount(0)
            # Skip header row when the table already has headers.
            start = 1 if table.columnCount() > 0 else 0
            for values in rows[start:]:
                self.add_row(values)
        except Exception as e:
            logger.error(f"import_from_csv error: {e}")


def setup_widget_with_managers(
    widget,
    widget_name,
    enable_autosave=False,
    autosave_interval=60,
    setup_shortcuts=True,
):
    """Attach standard managers, interpreting ``autosave_interval`` as minutes."""
    if getattr(widget, "_managers_ready", False):
        return
    widget.widget_name = widget_name
    if enable_autosave:
        widget.autosave_timer = AutoSaveManager()
        widget.autosave_timer.enable_for_widget(
            widget_name,
            widget,
            interval_minutes=autosave_interval,
        )
    if setup_shortcuts:
        widget.shortcut_manager = ShortcutManager(widget)
    widget._managers_ready = True


class ExportManager:
    def __init__(self, parent=None):
        self.parent = parent

    def export_table_with_dialog(self, table, default_name):
        try:
            from PySide6.QtWidgets import QFileDialog
            import csv
            path, _ = QFileDialog.getSaveFileName(None, "Export", f"{default_name}.csv", "CSV (*.csv)")
            if not path:
                return
            with open(path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                headers = [table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else f"Col {c}" for c in range(table.columnCount())]
                writer.writerow(headers)
                for r in range(table.rowCount()):
                    row = []
                    for c in range(table.columnCount()):
                        item = table.item(r, c)
                        widget = table.cellWidget(r, c)
                        if item:
                            row.append(item.text())
                        elif widget:
                            # Try to get text from widget
                            if hasattr(widget, 'text'):
                                row.append(widget.text())
                            elif hasattr(widget, 'currentText'):
                                row.append(widget.currentText())
                            else:
                                row.append("")
                        else:
                            row.append("")
                    writer.writerow(row)
            return path
        except Exception:
            from PySide6.QtWidgets import QMessageBox
            logger.exception("CSV export failed")
            QMessageBox.critical(None, "Export failed", "CSV was not exported completely. Check the destination permissions and runtime log, then retry.")
            return False


class ShortcutManager:
    def __init__(self, main_window):
        # M132 (D49): weak, so ``widget.shortcut_manager`` does not make a widget <-> manager reference cycle that
        # only an arbitrary later garbage-collection pass would free (with the widget's Qt wrappers).
        self._window = weakref.ref(main_window)
        self._shortcuts = {}

    @property
    def main_window(self):
        return self._window()

    def setup_default_shortcuts(self):
        pass

    def add_shortcut_with_feedback(self, key, slot, desc):
        try:
            from PySide6.QtGui import QShortcut, QKeySequence
            window = self.main_window
            if window is None:
                return
            sc = QShortcut(QKeySequence(key), window)
            sc.activated.connect(slot)
            self._shortcuts[key] = sc
        except Exception as e:
            logger.debug(f"Shortcut {key} failed: {e}")


# ==================== New Architecture Managers (P1/P2 skeleton) ====================

class NavigationManager:
    """Manages navigation between wells/sections/reports/tabs."""

    def __init__(self, tab_widget, selection_manager):
        self.tab_widget = tab_widget
        self.sel_manager = selection_manager

    def navigate_to_well(self, well_id: int):
        self.sel_manager.select_well(well_id, {})

    def navigate_to_report(self, report_id: int):
        self.sel_manager.select_report(report_id, {})


class TabRegistry:
    """Registry of all tabs with ownership (software/well/section/report)."""

    def __init__(self):
        self._tabs = {}

    def register(self, name: str, widget, ownership: str):
        """ownership: software, well, section, report"""
        self._tabs[name] = {"widget": widget, "ownership": ownership}

    def get_by_ownership(self, ownership: str):
        return [info for info in self._tabs.values() if info["ownership"] == ownership]


class ContextManager:
    """Manages current context: Company/Project/Well/Section/Report."""

    def __init__(self, selection_manager):
        self.sel_manager = selection_manager

    def get_full_context(self) -> dict:
        return {
            "well_id": self.sel_manager.current_well_id,
            "section_id": self.sel_manager.current_section_id,
            "report_id": self.sel_manager.current_report_id,
            "well_data": self.sel_manager.current_well_data,
            "section_data": self.sel_manager.current_section_data,
            "report_data": self.sel_manager.current_report_data,
        }


class MenuManager:
    """Manages menus and permission-based enabling."""

    def __init__(self, main_window):
        self.main_window = main_window

    def apply_permissions(self):
        try:
            from core.permissions import permissions
            is_viewer = permissions.is_viewer()
            # Disable sensitive actions for viewer
            if hasattr(self.main_window, 'auto_save_action'):
                self.main_window.auto_save_action.setEnabled(not is_viewer)
        except Exception:
            pass


class ExportCoordinator:
    """Coordinates professional export with full metadata."""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_export_metadata(self, well_id: int, report_id: int = None) -> dict:
        """Professional export metadata as per spec."""
        # M110: one source of truth (it used to hard-code "Rev 0", "Validated" and present the well's
        # operation manager as "approved_by")
        from core.professional_export import ProfessionalExportMetadata

        meta = ProfessionalExportMetadata.build(self.db, well_id, None, report_id)
        return {key.lower().replace(" ", "_"): value for key, value in meta.items()
                if not isinstance(value, (dict, list))}


class ImportCoordinator:
    """Coordinates atomic import with preview and validation."""

    def __init__(self, db_manager):
        self.db = db_manager

    def import_file(self, file_path: str, well_id: int = None) -> dict:
        """Atomic import flow as per spec."""
        # This is coordinated in ExcelImportDialog._unified_import
        # Here is the logical flow:
        # Begin Transaction
        #   Well (universal alias resolution)
        #   Project
        #   Section (name + depth range)
        #   Daily Report (well_id + section_id + report_date unique, no fake defaults)
        #   Mud, Drilling Parameters, Time Logs (24h validation), Bit, BHA, Survey, Equipment, Logistics, Safety, Services, Cost
        # Commit / Rollback All
        # Batch report successful/failed
        return {"status": "coordinated in dialog"}


class DrillingManager:
    """Thin façade so existing tabs call the canonical engineering engines.

    Do not put formulas here. Delegates to core.engineering.
    """

    @staticmethod
    def calculate_tfa(nozzles_data):
        """TFA of the given nozzles; None when it cannot be computed.

        No nozzles is "not entered", not a measured 0 in², and an engine
        failure is not a valid result either.
        """
        from core.engineering.core import BitEngine
        sizes = []
        if not nozzles_data:
            return None
        for n in nozzles_data:
            if isinstance(n, dict):
                size = n.get("size_32nd", n.get("size", 0))
                qty = int(n.get("quantity", n.get("qty", 1)) or 1)
                sizes.extend([size] * qty)
            else:
                sizes.append(n)
        try:
            return BitEngine.calculate_tfa(sizes)
        except Exception:
            return None

    @staticmethod
    def calculate_rop(depth_in, depth_out, hours):
        from core.engineering.engines.bit_performance import BitPerformanceEngine
        r = BitPerformanceEngine.from_run(
            depth_in=depth_in, depth_out=depth_out, hours_on_bottom=hours, bit_size_in=1
        )
        if not r.success:
            return None
        # A missing ROP in the engine result is unknown, never 0 m/hr.
        return r.values.get("rop")

    @staticmethod
    def calculate_hsi(pump_pressure, flow_rate, bit_size):
        """HSI requires bit pressure drop, not standpipe pressure.

        Existing drilling-report UI passes SPP as a screening proxy; the
        engine still uses the Teale/API HSI formula HHP/Ab with whatever
        ΔP is supplied. Treat the result as screening if ΔP is SPP.
        """
        from core.engineering.core import BitEngine
        try:
            return BitEngine.calculate_hsi(flow_rate, pump_pressure, bit_size)
        except Exception:
            return None

    @staticmethod
    def calculate_annular_velocity(flow_rate, hole_id, pipe_od):
        from core.engineering.core import HydraulicsEngine
        try:
            av = HydraulicsEngine.calculate_annular_velocity(flow_rate, hole_id, pipe_od)
            return {"ft_min": av, "m_min": av * 0.3048, "status": "OK"}
        except Exception as exc:
            return {"ft_min": 0, "m_min": 0, "status": str(exc)}

    @staticmethod
    def calculate_bit_revolution_result(rpm_min, rpm_max, hours):
        """Canonical W3 bit-revolution result; missing input remains unknown."""
        from core.engineering.engines.bit_performance import BitPerformanceEngine
        return BitPerformanceEngine.bit_revolutions(rpm_min, rpm_max, hours)

    @staticmethod
    def calculate_bit_revolution(rpm_avg, hours):
        """Legacy scalar compatibility wrapper; W3 consumes the result method."""
        from core.engineering.engines.bit_performance import BitPerformanceEngine
        result = BitPerformanceEngine.bit_revolutions(rpm_avg, rpm_avg, hours)
        return result.value if result.success else 0.0


class WindowStateManager:
    """Manages window state persistence."""

    def __init__(self, settings):
        self.settings = settings

    def save(self, main_window):
        try:
            self.settings.setValue("window/geometry", main_window.saveGeometry())
            self.settings.setValue("window/state", main_window.saveState())
        except Exception:
            pass

    def restore(self, main_window):
        try:
            geom = self.settings.value("window/geometry")
            state = self.settings.value("window/state")
            if geom:
                main_window.restoreGeometry(geom)
            if state:
                main_window.restoreState(state)
        except Exception:
            pass
