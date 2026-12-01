"""The shared well-context bar shown above every main tab (Phase 1: "well context in every tab").

One bar, driven by the process-wide ``SelectionManager`` through ``MainWindow``, so every tab names the well it works
on, from the same source, without each tab re-implementing a banner. The path text comes from the canonical
``core.selection_context.path_text`` (the same text as the status bar); this module only decides what to show:

* a well-scoped tab with a selected well   -> "Well context: Company › Project › Well › Wellbore › Section"
* a well-scoped tab without a selected well -> an explicit empty state that says how to select one
* a tab that is not well-specific           -> what the tab applies to (e.g. reference data for every well)

The bar never invents a well and never keeps a stale path: the caller passes the current state every time.
"""
from __future__ import annotations

from typing import Optional

NO_WELL_TEXT = "No well selected — choose a well in the Project tree to give this tab its context."


def context_bar_text(path: Optional[str], *, has_well: bool, global_note: Optional[str] = None) -> str:
    """The bar text for the current tab and selection (pure; tested without Qt)."""
    if global_note:
        return f"{global_note}" + (f"   ·   Selected: {path}" if has_well and path else "")
    if not has_well:
        return NO_WELL_TEXT
    if not path:
        raise ValueError("a selected well needs a context path")
    return f"Well context: {path}"


def context_bar_state(*, has_well: bool, global_note: Optional[str] = None) -> str:
    """'global', 'well' or 'empty' — drives the bar style and lets tests check the state, not the colour."""
    if global_note:
        return "global"
    return "well" if has_well else "empty"


_STYLES = {
    "well": "QFrame#wellContextBar { background: #eaf2fb; border-bottom: 1px solid #b9cfe8; }",
    "empty": "QFrame#wellContextBar { background: #fff6e0; border-bottom: 1px solid #e8cf8f; }",
    "global": "QFrame#wellContextBar { background: #f1f1f1; border-bottom: 1px solid #d0d0d0; }",
}


def _qt():
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy
    return QFrame, QHBoxLayout, QLabel, QSizePolicy


class WellContextBar(_qt()[0]):
    """A one-line (wrapping) bar; ``show_context`` is the only way to change what it says."""

    def __init__(self, parent=None):
        QFrame, QHBoxLayout, QLabel, QSizePolicy = _qt()
        super().__init__(parent)
        self.setObjectName("wellContextBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 8, 3)
        self.label = QLabel(NO_WELL_TEXT)
        self.label.setObjectName("wellContextText")
        self.label.setWordWrap(True)                       # never widens the window at a large font
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        font = self.label.font()
        font.setBold(True)
        self.label.setFont(font)
        layout.addWidget(self.label, 1)
        self.state = "empty"
        self.setStyleSheet(_STYLES[self.state])

    def show_context(self, path: Optional[str], *, has_well: bool, global_note: Optional[str] = None) -> None:
        self.label.setText(context_bar_text(path, has_well=has_well, global_note=global_note))
        state = context_bar_state(has_well=has_well, global_note=global_note)
        if state != self.state:
            self.state = state
            self.setStyleSheet(_STYLES[state])
