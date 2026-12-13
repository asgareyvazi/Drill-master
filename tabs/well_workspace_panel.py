"""Phase 2: Well Info › Well workspace — the read-only overview of the selected well (``core.well_workspace``).

One row per area (sections, daily reports, survey, architecture, casing runs, BHA/bit/equipment, mud reports,
formations, directional plans, stored calculations, data quality, linked documents and programs) with its status and
summary. "Open" (or a double-click) goes to the owning top-level or nested engineering workspace through the
``navigate`` callback (``MainWindow.open_workspace_target``). The overview is computed when a
well is selected and the panel is visible, and again on "Refresh"; it never writes or recalculates anything.
"""
from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

from core import well_workspace as ww

STATE_COLOURS = {ww.OK: "#2e7d32", ww.ATTENTION: "#a94400", ww.EMPTY: "#5f6b7a"}


class WellWorkspacePanel(QGroupBox):
    def __init__(self, db=None, navigate: Optional[Callable[[str], object]] = None, parent=None):
        super().__init__("Well workspace", parent)
        self.setObjectName("wellWorkspacePanel")
        self.db = db
        self.navigate = navigate
        self.well_id: Optional[int] = None
        self.areas: List[ww.Area] = []
        self._dirty = False
        layout = QVBoxLayout(self)
        self.headline = QLabel(ww.headline([]))
        self.headline.setObjectName("wellWorkspaceHeadline")
        self.headline.setWordWrap(True)
        layout.addWidget(self.headline)
        self.table = QTableWidget(0, 3)
        self.table.setObjectName("wellWorkspaceTable")
        self.table.setHorizontalHeaderLabels(["Area", "Status", "Summary"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.cellDoubleClicked.connect(lambda row, _col: self.open_row(row))
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.open_btn = QPushButton("Open")
        self.open_btn.setObjectName("wellWorkspaceOpen")
        self.open_btn.setToolTip("Go to the screen that owns the selected area.")
        self.open_btn.clicked.connect(self._open_clicked)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("wellWorkspaceRefresh")
        self.refresh_btn.clicked.connect(self._refresh_clicked)
        buttons.addWidget(self.open_btn)
        buttons.addWidget(self.refresh_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._update_buttons()

    # ------------------------------------------------------------------------------------------- context
    def set_well(self, well_id: Optional[int]) -> None:
        self.well_id = well_id or None
        self.areas = []
        self.table.setRowCount(0)
        self.headline.setText(ww.headline([]) if self.well_id is None else "Loading the well workspace…")
        self._dirty = self.well_id is not None
        if self._dirty and (self.isVisible() or self.parentWidget() is None):
            self.refresh()
        self._update_buttons()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> List[ww.Area]:
        self._dirty = False
        self.areas = ww.overview(self.db, self.well_id)
        self.table.setRowCount(len(self.areas))
        for row, area in enumerate(self.areas):
            state = QTableWidgetItem(area.state)
            state.setForeground(QColor(STATE_COLOURS[area.state]))
            for col, item in enumerate((QTableWidgetItem(area.title), state, QTableWidgetItem(area.summary))):
                item.setToolTip(area.summary)
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents()
        self.headline.setText(ww.headline(self.areas))
        self._update_buttons()
        return self.areas

    # ------------------------------------------------------------------------------------------- navigation
    def _update_buttons(self) -> None:
        self.refresh_btn.setEnabled(self.well_id is not None and self.db is not None)
        self.open_btn.setEnabled(self.navigate is not None and bool(self.table.selectedItems()))

    def open_row(self, row: int) -> bool:
        if self.navigate is None or not 0 <= row < len(self.areas):
            return False
        return bool(self.navigate(self.areas[row].target))

    def _open_clicked(self, _checked: bool = False) -> None:
        rows = {i.row() for i in self.table.selectedItems()}
        if rows:
            self.open_row(min(rows))

    def _refresh_clicked(self, _checked: bool = False) -> None:
        self.refresh()
