# core/base_tab.py
"""
Base class for all tabs in DrillMaster.

Usage:
    class MyTab(DrillTabBase):
        def __init__(self, db_manager, parent=None):
            super().__init__("MyTab", db_manager, parent)

        def on_well_changed(self, well_id, well_data):
            self.load_data_for_well(well_id)

        def on_report_changed(self, report_id, report_data):
            self.load_data_for_report(report_id)

        def save_data(self) -> bool:
            ...
            return True
"""

import logging
from PySide6.QtWidgets import QWidget, QMessageBox

from core.managers import StatusBarManager
from core.selection_manager import SelectionManager

logger = logging.getLogger(__name__)


class DrillTabBase(QWidget):
    """
    Common base for all DrillMaster tabs.

    Features:
    - Auto-connects to SelectionManager signals
    - Lazy loading: only loads when tab is visible
    - Pending updates: queued while tab is hidden
    - Status bar integration
    - Common require_* guards
    """

    def __init__(
        self,
        widget_name: str,
        db_manager=None,
        parent=None,
    ):
        super().__init__(parent)  # ✅ pass parent to Qt directly

        self._edit_sections = {}
        self.widget_name = widget_name
        self.db = db_manager
        self.status_manager = StatusBarManager()
        self.sel_manager = SelectionManager()

        # Current state - synced from SelectionManager
        self.current_well_id = self.sel_manager.current_well_id
        self.current_section_id = self.sel_manager.current_section_id
        self.current_report_id = self.sel_manager.current_report_id
        self.current_well_data = self.sel_manager.current_well_data or {}
        self.current_section_data = self.sel_manager.current_section_data or {}
        self.current_report_data = self.sel_manager.current_report_data or {}
        # M102: every tab also knows the wellbore and the full context snapshot
        # (company/project/rig/well/wellbore/section/report/date/period).
        self.current_wellbore_id = self.sel_manager.current_wellbore_id
        self.current_context = self.sel_manager.snapshot()

        # ✅ Pending updates - initialized upfront
        self._pending_well = None       # (well_id, well_data)
        self._pending_section = None    # (section_id, section_data)
        self._pending_report = None     # (report_id, report_data)

        # ✅ Track last loaded IDs to avoid duplicate loads
        self._loaded_well_id = None
        self._loaded_section_id = None
        self._loaded_report_id = None
        self._applying_context = None   # the pending level _apply_pending_context is loading right now (M153)

        # Connect to SelectionManager.  M265 (D74): recorded, so the window disconnects them on its accepted
        # close and a closed window's tabs stop receiving later selections.
        routes = self.selection_routes()
        routes.connect(self.sel_manager.well_changed, self._on_well_changed_internal)
        routes.connect(self.sel_manager.section_changed, self._on_section_changed_internal)
        routes.connect(self.sel_manager.report_changed, self._on_report_changed_internal)
        routes.connect(self.sel_manager.selection_cleared, self._on_selection_cleared_internal)
        # M102: wellbore state is stored here (tabs that react to it keep their own
        # wellbore_changed connection, so nothing is delivered twice); the context
        # snapshot reaches every tab through one hook.
        routes.connect(self.sel_manager.wellbore_changed, self._on_wellbore_changed_internal)
        routes.connect(self.sel_manager.context_changed, self._on_context_changed_internal)

        # Register in StatusManager
        try:
            self.status_manager.register_widget(widget_name, self)
        except Exception:
            logger.exception("Permission check failed; operation blocked")
            return False

    # ================================================================
    # Internal Signal Handlers
    # ================================================================

    def configure_save_tracking(self):
        from core.editor_bindings import configure
        self._edit_sections = configure(self)

    @property
    def is_dirty(self):
        return any(section.dirty for section in self._edit_sections.values())

    def save_changes(self):
        from core.save_outcome import save_all
        self.last_save_outcome = save_all([(self.widget_name, self._save_changed_sections)])
        return self.last_save_outcome

    def _save_changed_sections(self):
        from core.save_outcome import save_all
        return save_all([(name, section.save) for name, section in self._edit_sections.items()])

    def _apply_pending_context(self):
        """A failed load is pending, not a successfully loaded editor.

        Stop at the failed parent to avoid mixing a new report with an old well.
        The pending event can be retried on reopening/refresh, and Save All must
        not persist these stale widgets into the newly selected context.
        """
        for kind in ("well", "section", "report"):
            pending = getattr(self, f"_pending_{kind}")
            if pending is None:
                continue
            self._applying_context = kind
            try:
                if getattr(self, f"on_{kind}_changed")(*pending) is False:
                    raise RuntimeError(f"{kind} context loader did not succeed")
            except Exception:
                logger.exception("%s.on_%s_changed (pending)", self.widget_name, kind)
                return False
            finally:
                self._applying_context = None
            setattr(self, f"_loaded_{kind}_id", pending[0])
            setattr(self, f"_pending_{kind}", None)
        return True

    def save_context_ready(self):
        """Whether this editor actually loaded the selected domain identities."""
        return all(getattr(self, f"_pending_{kind}") is None and
                   getattr(self, f"_loaded_{kind}_id") == getattr(self, f"current_{kind}_id")
                   for kind in ("well", "section", "report"))

    def acknowledge_direct_load(self, well_id, section_id, report_id) -> bool:
        """M153: a tab's own navigation (timeline, latest report, after create) loaded ``report_id`` itself.

        It counts as loaded only when nothing is pending and the record belongs to the well this tab has actually
        loaded; otherwise the guard keeps blocking (a report of another well must never be saved over stale
        well data). Returns whether the load was acknowledged.
        """
        kinds = ("well", "section", "report")
        applying = getattr(self, "_applying_context", None)
        # While a pending level is being applied, its loader may load a report itself (e.g. the latest one);
        # that level and the ones below it are still to be confirmed by _apply_pending_context afterwards.
        settled = kinds[:kinds.index(applying)] if applying in kinds else kinds
        if any(getattr(self, f"_pending_{kind}", None) is not None for kind in settled):
            return False
        if applying == "well":
            pending_well = getattr(self, "_pending_well", None)
            loaded_well = pending_well[0] if pending_well else None
        else:
            loaded_well = getattr(self, "_loaded_well_id", None)
        if well_id is None or report_id is None or well_id != loaded_well:
            return False
        self.current_section_id, self.current_report_id = section_id, report_id
        self._loaded_section_id, self._loaded_report_id = section_id, report_id
        return True

    def context_block_reason(self) -> str:
        """M153: why ``save_context_ready`` is False, in words (the guard itself is unchanged).

        A tab that was hidden when the selection changed loads the new context only when it is shown; until
        then its widgets still hold the previously loaded context and must not be saved into the new one.
        """
        parts = []
        for kind in ("well", "section", "report"):
            pending = getattr(self, f"_pending_{kind}", None)
            loaded = getattr(self, f"_loaded_{kind}_id", None)
            current = getattr(self, f"current_{kind}_id", None)
            if pending is not None:
                parts.append(f"{kind} {current} is selected but not loaded yet")
            elif loaded != current:
                parts.append(f"{kind} {loaded} is loaded while {kind} {current} is selected")
        if parts and not self.isVisible():
            parts.append("the tab has not been opened since the selection changed")
        return "; ".join(parts)

    def _on_well_changed_internal(self, well_id, well_data):
        self.current_well_id = well_id
        self.current_well_data = well_data or {}
        manager = getattr(self, "sel_manager", None)      # editors built without one (tests, stubs): unknown
        self.current_wellbore_id = manager.current_wellbore_id if manager is not None else None   # a well switch clears it
        self.current_section_id = self.current_report_id = None
        self.current_section_data = {}
        self.current_report_data = {}
        self._loaded_section_id = self._loaded_report_id = None
        self._pending_well = (well_id, self.current_well_data)
        self._pending_section = self._pending_report = None
        if self.isVisible():
            self._apply_pending_context()

    def _on_section_changed_internal(self, section_id, section_data):
        self.current_section_id = section_id
        self.current_section_data = section_data or {}
        self.current_report_id = None
        self.current_report_data = {}
        self._loaded_report_id = None
        self._pending_section = (section_id, self.current_section_data)
        self._pending_report = None
        if self.isVisible():
            self._apply_pending_context()

    def _on_report_changed_internal(self, report_id, report_data):
        self.current_report_id = report_id
        self.current_report_data = report_data or {}
        self._pending_report = (report_id, self.current_report_data)
        if self.isVisible():
            self._apply_pending_context()

    def _on_wellbore_changed_internal(self, wellbore_id, _wellbore_data):
        self.current_wellbore_id = wellbore_id or None      # the signal carries 0 for "no wellbore"

    def _on_context_changed_internal(self, snapshot):
        self.current_context = snapshot
        try:
            self.on_context_changed(snapshot)
        except Exception as e:
            logger.error(f"{self.widget_name}.on_context_changed error: {e}")

    def on_context_changed(self, snapshot):
        """M102: the full selection context changed (``ContextSnapshot``). Override in subclass."""
        pass

    def _on_selection_cleared_internal(self):
        """Handle full clear signal."""
        self.current_wellbore_id = None
        self.current_well_id = None
        self.current_section_id = None
        self.current_report_id = None
        self.current_well_data = {}
        self.current_section_data = {}
        self.current_report_data = {}
        self._pending_well = None
        self._pending_section = None
        self._pending_report = None
        self._loaded_well_id = None
        self._loaded_section_id = None
        self._loaded_report_id = None
        try:
            self.on_selection_cleared()
        except Exception as e:
            logger.error(
                f"{self.widget_name}.on_selection_cleared error: {e}"
            )

    # ================================================================
    # showEvent - Process pending updates
    # ================================================================

    def showEvent(self, event):
        """Process pending updates when tab becomes visible."""
        super().showEvent(event)

        # A tab can be created after the selection was made.  In that case
        # there is no queued signal, so bootstrap it from the manager state.
        if self._pending_well is None and self.current_well_id is not None and self._loaded_well_id != self.current_well_id:
            self._pending_well = (self.current_well_id, self.current_well_data)
        if self._pending_section is None and self.current_section_id is not None and self._loaded_section_id != self.current_section_id:
            self._pending_section = (self.current_section_id, self.current_section_data)
        if self._pending_report is None and self.current_report_id is not None and self._loaded_report_id != self.current_report_id:
            self._pending_report = (self.current_report_id, self.current_report_data)

        self._apply_pending_context()

    # ================================================================
    # Override These in Subclasses
    # ================================================================

    def on_well_changed(self, well_id: int, well_data: dict):
        """Called when well selection changes. Override in subclass."""
        pass

    def sync_well_picker(self, combo, well_id, reload=None) -> bool:
        """Show ``well_id`` in this tab's own well picker (signals blocked); True when it is listed.

        Phase 1 (found by ``tools/dev/launch_probe.py``): pickers are filled once, so a well created after that
        was missing and the picker kept showing the PREVIOUS well while the tab loaded the new one. A missing well
        now reloads the list once (``reload``); if it is still missing the placeholder (index 0) is shown - never
        another well.
        """
        combo.blockSignals(True)
        try:
            index = combo.findData(well_id) if well_id else -1
            if index < 0 and well_id and reload is not None:
                reload()                       # the tab's own fill; it may unblock signals, so block again
                combo.blockSignals(True)
                index = combo.findData(well_id)
            combo.setCurrentIndex(index if index >= 0 else 0)
            return index >= 0
        finally:
            combo.blockSignals(False)

    def select_well_from_picker(self, well_id) -> bool:
        """M124 (D7): a tab's own well picker selects the well for the WHOLE application.

        Before M124 the W5, W6 and W10 pickers switched only their tab, so the tab (its plans, equipment
        and the trajectory viewer/comparison) could work on another well than the status bar, the other
        tabs and every background job bound to the central selection.  The picker now goes through the
        SelectionManager like the hierarchy tree does; the tab follows through its own ``on_well_changed``
        (which re-syncs the picker with its signals blocked).  Returns False when there is no selection
        manager or no well, so the caller can keep its previous behaviour.
        """
        manager = getattr(self, "sel_manager", None)
        if manager is None or not well_id:
            return False
        well_data = {}
        getter = getattr(self.db, "get_well_by_id", None)
        if callable(getter):
            try:
                well_data = getter(well_id) or {}
            except Exception as exc:  # the id is still selected; labels come from the payload when present
                logger.warning("%s: well %s could not be read for the selection: %s",
                               self.widget_name, well_id, type(exc).__name__)
        manager.select_well(well_id, well_data)
        return True

    def on_section_changed(self, section_id: int, section_data: dict):
        """Called when section selection changes. Override in subclass."""
        pass

    def on_report_changed(self, report_id: int, report_data: dict):
        """Called when report selection changes. Override in subclass."""
        pass

    def on_selection_cleared(self):
        """Called when all selections are cleared. Override in subclass."""
        pass

    NO_SELECTION_TEXT = "No well selected"

    def reset_context_view(self, *, labels=(), pickers=(), edits=(), tables=(), table_roots=()):
        """M83: show the empty state after the selection was cleared.

        The selection is cleared only when the selected record no longer exists
        (well, report, or the company/project holding the well was deleted), so
        widgets bound to that context are emptied and the edit baselines are
        re-taken: there is no context left to save those widgets into.
        """
        from PySide6.QtWidgets import QTableWidget
        for label in labels:
            label.setText(self.NO_SELECTION_TEXT)
        for combo in pickers:
            combo.blockSignals(True)
            combo.setCurrentIndex(-1)
            combo.blockSignals(False)
        for edit in edits:
            edit.clear()
        for table in list(tables) + [t for root in table_roots for t in root.findChildren(QTableWidget)]:
            table.setRowCount(0)
        self.acknowledge_loaded_state()

    def acknowledge_loaded_state(self, *owners):
        """Re-take edit baselines after a programmatic load or reset.

        The widgets now show what was loaded, which must not read as unsaved
        user edits. With ``owners``, only their sections (and this tab's
        sections of the same name) are re-taken, so edits elsewhere survive;
        without, every section of this tab and its children.
        """
        from PySide6.QtWidgets import QWidget
        everyone = [self, *self.findChildren(QWidget)]
        tracked = [s for owner in everyone for s in getattr(owner, "_tracked_edit_sections", ())]
        tracked += list(getattr(self, "_edit_sections", {}).values())
        if owners:
            names = {s.name for owner in owners for s in getattr(owner, "_tracked_edit_sections", ())}
            own = [s for owner in owners for s in getattr(owner, "_tracked_edit_sections", ())]
            mine = list(getattr(self, "_edit_sections", {}).values()) + list(getattr(self, "_tracked_edit_sections", ()))
            tracked = own + [s for s in mine if s.name in names]
        for section in {id(s): s for s in tracked}.values():
            section.checkpoint()

    def save_data(self) -> bool:
        """Save current tab data. Override in subclass.

        P0: Permission enforcement - Viewer must be read-only.
        """
        try:
            from core.permissions import permissions
            if permissions.is_viewer():
                self.show_warning("Viewer role is read-only: No Save allowed")
                return False
            if not permissions.has_permission("can_edit_reports"):
                self.show_warning("You do not have permission to edit reports")
                return False
        except Exception:
            logger.exception("Permission check failed; operation blocked")
            return False
        return True

    def check_permission(self, permission: str) -> bool:
        """Check permission for sensitive operations.

        Protected operations: Create, Edit, Save, Delete, Import, Export, Approve, Reject, Finalize
        Roles: Viewer, Engineer, Supervisor, Manager, Admin
        Viewer is truly read-only: No Save, No Delete, No Import, No Approve, No Edit
        """
        try:
            from core.permissions import permissions
            if permission in ("can_edit_reports", "can_create_well", "can_delete_reports", "can_delete_well", "can_import", "can_approve_reports"):
                if permissions.is_viewer():
                    self.show_warning(f"Viewer role cannot perform {permission}")
                    return False
            if not permissions.has_permission(permission):
                self.show_warning(f"Permission denied: {permission}")
                return False
        except Exception:
            logger.exception("Permission check failed; operation blocked")
            return False
        return True

    def load_data(self):
        """Load data for current state. Override in subclass."""
        pass

    def refresh(self):
        """Refresh current view. Default: reload data."""
        self.load_data()

    def force_refresh(self):
        """Reload without losing downstream selection during parent resets."""
        context = [(kind, getattr(self, f"current_{kind}_id"),
                    dict(getattr(self, f"current_{kind}_data")))
                   for kind in ("well", "section", "report")]
        for kind, identity, data in context:
            if identity is not None:
                setattr(self, f"_loaded_{kind}_id", None)
                getattr(self, f"_on_{kind}_changed_internal")(identity, data)
        if self.current_well_id is None:
            self.load_data()

    def cleanup(self):
        """Cleanup on close. Override in subclass."""
        pass

    def selection_routes(self):
        """This object's routes from the process-wide ``SelectionManager`` (see ``core.qt_lifetime``)."""
        from core.qt_lifetime import routes_of

        return routes_of(self)

    # ================================================================
    # Guards
    # ================================================================

    def require_well(self) -> bool:
        """
        Check if a well is selected.
        Shows error message if not.
        Returns True if well is selected.
        """
        if not self.current_well_id:
            self.show_error("Please select a well first.")
            return False
        return True

    def require_section(self) -> bool:
        """
        Check if a section is selected.
        Returns True if section is selected.
        """
        if not self.current_section_id:
            self.show_error("Please select a section first.")
            return False
        return True

    def require_report(self) -> bool:
        """
        Check if a report is selected.
        Returns True if report is selected.
        """
        if not self.current_report_id:
            self.show_error("Please select a daily report first.")
            return False
        return True

    # ================================================================
    # Status Messages
    # ================================================================

    def show_error(self, message: str):
        """Show error in MessageBox."""
        QMessageBox.warning(self, "Error", message)

    def show_info(self, message: str):
        """Show info in MessageBox."""
        QMessageBox.information(self, "Info", message)

    def show_message(self, message: str, timeout: int = 3000):
        """Show message in Status Bar."""
        try:
            self.status_manager.show_message(
                self.widget_name, message, timeout
            )
        except Exception:
            logger.info(f"{self.widget_name}: {message}")

    def show_success(self, message: str):
        """Show success message in Status Bar."""
        try:
            self.status_manager.show_success(
                self.widget_name, message
            )
        except Exception:
            logger.info(f"{self.widget_name}: ✅ {message}")

    def show_warning(self, message: str):
        """Show warning in Status Bar."""
        try:
            self.status_manager.show_message(
                self.widget_name, f"⚠️ {message}", 4000
            )
        except Exception:
            logger.warning(f"{self.widget_name}: ⚠️ {message}")

    def show_progress(self, message: str):
        """Show progress message."""
        try:
            self.status_manager.show_progress(
                self.widget_name, message
            )
        except Exception:
            logger.info(f"{self.widget_name}: ⏳ {message}")

    # ================================================================
    # Utilities
    # ================================================================

    def get_well_name(self) -> str:
        """Get current well name - uses cached data first."""
        # ✅ Use cached data, avoid DB query
        if self.current_well_data:
            name = self.current_well_data.get("name")
            if name:
                return name

        # Fallback to DB
        if self.db and self.current_well_id:
            try:
                well = self.db.get_well_by_id(self.current_well_id)
                if well:
                    self.current_well_data = well
                    return well.get("name", "Unknown")
            except Exception:
                pass

        return "No well selected"

    def get_context(self) -> dict:
        """Get current selection context as dict."""
        return {
            "well_id": self.current_well_id,
            "section_id": self.current_section_id,
            "report_id": self.current_report_id,
            "well_data": self.current_well_data,
            "section_data": self.current_section_data,
            "report_data": self.current_report_data,
        }
