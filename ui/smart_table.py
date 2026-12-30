"""Reusable, read-only table presentation for evidence and monitoring panels.

The wrapper deliberately composes a ``QTableWidget`` instead of subclassing it:
imports of this module and its display semantics remain usable in headless
checks, while the actual Qt widget is created only by UI code.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Optional


def table_cell_text(value: Any, *, missing_text: str = "—") -> str:
    """Render a value without turning missing/non-finite data into zero."""
    if value is None:
        return missing_text
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return "Invalid"
        return str(value)
    text = str(value)
    return text if text.strip() else missing_text


class SmartTable:
    """Small shared wrapper with a predictable read-only table contract.

    ``widget`` is the QWidget to add to a layout. The wrapper proxies standard
    QTableWidget methods for gradual adoption. Sorting is intentionally off by
    default so row-index based provenance/drill-through cannot drift away from
    the typed records the view displays.
    """

    def __init__(self, headers: Iterable[str], parent=None, *, min_height: int = 180,
                 resize_mode=None, alternating_rows: bool = True):
        from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget

        self.headers = tuple(str(header) for header in headers)
        self.widget = QTableWidget(0, len(self.headers), parent)
        self.widget.setObjectName("smartTable")
        self.widget.setAccessibleName("Data table")
        self.widget.setHorizontalHeaderLabels(self.headers)
        self.widget.setAlternatingRowColors(alternating_rows)
        self.widget.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.widget.setSelectionMode(QAbstractItemView.SingleSelection)
        self.widget.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.widget.setSortingEnabled(False)
        self.widget.setMinimumHeight(min_height)
        self.widget.verticalHeader().setVisible(False)
        header = self.widget.horizontalHeader()
        header.setSectionResizeMode(resize_mode if resize_mode is not None else QHeaderView.Stretch)
        self.widget.setStyleSheet("""
            QTableWidget#smartTable {
                gridline-color: #46515d;
                selection-background-color: #1769aa;
                selection-color: #ffffff;
            }
            QTableWidget#smartTable::item { padding: 5px; }
            QTableWidget#smartTable QHeaderView::section {
                padding: 6px;
                font-weight: bold;
                border: 0;
            }
        """)

    def set_records(self, records: Iterable[Any], *, source_id: Optional[str] = None) -> None:
        """Replace rows from dicts/objects and retain explicit source id in UserRole."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QTableWidgetItem

        rows = list(records)
        self.widget.setRowCount(len(rows))
        for row_index, record in enumerate(rows):
            getter = record.get if isinstance(record, dict) else lambda key, default=None: getattr(record, key, default)
            for col, key in enumerate(self.headers):
                item = QTableWidgetItem(table_cell_text(getter(key)))
                if source_id and key == self.headers[0]:
                    item.setData(Qt.UserRole, getter(source_id))
                self.widget.setItem(row_index, col, item)

    def clear(self) -> None:
        self.widget.setRowCount(0)

    def __getattr__(self, name):
        # Keep migration incremental: existing panel code can call familiar
        # QTableWidget methods until the table-specific API is adopted.
        return getattr(self.widget, name)
