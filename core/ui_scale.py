"""Canonical, repeatable font scaling for pixel-sized Qt style sheets.

Qt style sheets accept ``px`` and ``pt`` but not relative units. DrillMaster
keeps each widget's authored pixel stylesheet and derives its point-size form
from the current application font. Repeated application, and later changes to
the application font, always scale from the authored CSS rather than an
already-scaled value.
"""
from __future__ import annotations

import re

REFERENCE_POINT_SIZE = 9.0
PX_TO_PT = 0.75
_PX_FONT = re.compile(r"font-size:\s*(\d+(?:\.\d+)?)px")
_BUTTON_FONT_PX = {"small": 10, "normal": 11, "large": 13}
_BASE_CSS_PROPERTY = "_drillmaster_font_scale_base_css"
_LAST_CSS_PROPERTY = "_drillmaster_font_scale_last_css"
_APP_SCALERS = {}


def scaled_point_size(px: float, app_point_size: float) -> float:
    """The point size that replaces ``px`` for an application font of ``app_point_size`` points."""
    if px <= 0 or app_point_size <= 0:
        raise ValueError("font sizes must be positive")
    return round(px * PX_TO_PT * app_point_size / REFERENCE_POINT_SIZE, 2)


def scale_px_fonts(css: str, app_point_size: float) -> str:
    """Rewrite authored ``font-size: <n>px`` declarations as app-relative point sizes."""
    return _PX_FONT.sub(lambda match: f"font-size: {scaled_point_size(float(match.group(1)), app_point_size):g}pt", css)


def button_font_size_px(size: str) -> int:
    """Canonical base pixel size for the button hierarchy used by ``ui.utils``."""
    return _BUTTON_FONT_PX.get(str(size), _BUTTON_FONT_PX["normal"])


def application_point_size() -> float:
    """The current application font size in points (the reference size when no application exists yet)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return REFERENCE_POINT_SIZE
    font = app.font()
    if font.pointSizeF() > 0:
        return float(font.pointSizeF())
    if font.pixelSize() > 0:
        return font.pixelSize() * PX_TO_PT
    return REFERENCE_POINT_SIZE


def _scale_widget(widget, app_point_size: float) -> bool:
    """Apply a stylesheet from its authored base; return whether the stylesheet changed."""
    css = widget.styleSheet()
    if not css:
        return False
    base = widget.property(_BASE_CSS_PROPERTY)
    last = widget.property(_LAST_CSS_PROPERTY)
    if base is not None and css == last:
        base_css = str(base)
    else:
        # A different stylesheet is a fresh authoring event. Never retain stale CSS
        # when a widget switches to a style without pixel font declarations.
        base_css = css
        if not _PX_FONT.search(base_css):
            widget.setProperty(_BASE_CSS_PROPERTY, None)
            widget.setProperty(_LAST_CSS_PROPERTY, None)
            return False
        widget.setProperty(_BASE_CSS_PROPERTY, base_css)

    scaled = scale_px_fonts(base_css, app_point_size)
    if scaled == css:
        widget.setProperty(_LAST_CSS_PROPERTY, css)
        return False
    widget.setStyleSheet(scaled)
    widget.setProperty(_LAST_CSS_PROPERTY, scaled)
    return True


def _scale_tree(root, app_point_size: float) -> int:
    from PySide6.QtWidgets import QWidget

    changed = 0
    for widget in [root, *root.findChildren(QWidget)]:
        changed += int(_scale_widget(widget, app_point_size))
    return changed


class _ApplicationFontScaler:
    """One per application: handles font changes and stylesheet updates from QApplication.notify."""

    def __init__(self, app):
        self.app = app
        self._busy = False
        font_changed = getattr(app, "fontChanged", None)
        if font_changed is not None:
            font_changed.connect(self.rescale_application)

    def _guarded_scale(self, root) -> int:
        if self._busy:
            return 0
        self._busy = True
        try:
            return _scale_tree(root, application_point_size())
        finally:
            self._busy = False

    def rescale_application(self, *_args) -> None:
        if self._busy:
            return
        from PySide6.QtWidgets import QWidget

        self._busy = True
        try:
            size = application_point_size()
            for widget in self.app.topLevelWidgets():
                if isinstance(widget, QWidget):
                    _scale_tree(widget, size)
        finally:
            self._busy = False

    def stylesheet_changed(self, widget) -> int:
        return self._guarded_scale(widget)


def install_application_font_scaling(app=None):
    """Install one app-wide font-change listener; safe to call repeatedly."""
    from PySide6.QtWidgets import QApplication

    app = app or QApplication.instance()
    if app is None:
        return None
    key = id(app)
    scaler = _APP_SCALERS.get(key)
    if scaler is None:
        scaler = _ApplicationFontScaler(app)
        _APP_SCALERS[key] = scaler
        # Styles may predate installation (e.g. tests that reuse QApplication).
        scaler.rescale_application()
    return scaler


def stylesheet_changed(widget) -> int:
    """Hook for the application's ``StyleChange`` notification; scales the affected subtree."""
    scaler = install_application_font_scaling()
    return scaler.stylesheet_changed(widget) if scaler is not None else 0


def apply_font_scale(root) -> int:
    """Rescale pixel font sizes of ``root`` and children; repeat calls never double-scale."""
    scaler = install_application_font_scaling()
    if scaler is None:
        return 0
    return scaler._guarded_scale(root)
