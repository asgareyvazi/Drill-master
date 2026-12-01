"""Font scaling for widgets whose style sheets were written with pixel font sizes (U-1).

A Qt style sheet ``font-size: 12px`` is a fixed pixel size: when the engineer enlarges the application font (settings,
high-DPI, accessibility), that text does not grow. Qt style sheets accept only ``px`` and ``pt`` (no ``em`` or ``%``),
and a fixed ``pt`` would not follow the application font either. So the pixel size is rewritten, when the widget is
styled, as a point size RELATIVE to the current application font:

    pt = px × 0.75 × (application point size / 9 pt)

At the 9 pt reference font this is exactly the old size at 96 DPI (12 px = 9 pt). At 1.8× (16.2 pt) the text is 1.8×
larger. Only ``font-size: <n>px`` is touched; every other declaration of the style sheet is kept byte for byte.
"""
from __future__ import annotations

import re

REFERENCE_POINT_SIZE = 9.0   # the font the pixel sizes were designed against (Qt default on Linux and Windows)
PX_TO_PT = 0.75              # 96 DPI: 1 px = 0.75 pt
_PX_FONT = re.compile(r"font-size:\s*(\d+(?:\.\d+)?)px")


def scaled_point_size(px: float, app_point_size: float) -> float:
    """The point size that replaces ``px`` for an application font of ``app_point_size`` points."""
    if px <= 0 or app_point_size <= 0:
        raise ValueError("font sizes must be positive")
    return round(px * PX_TO_PT * app_point_size / REFERENCE_POINT_SIZE, 2)


def scale_px_fonts(css: str, app_point_size: float) -> str:
    """Rewrite every ``font-size: <n>px`` of a style sheet as a point size relative to the application font."""
    return _PX_FONT.sub(lambda m: f"font-size: {scaled_point_size(float(m.group(1)), app_point_size):g}pt", css)


def application_point_size() -> float:
    """The current application font size in points (the reference size when no application exists yet)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return REFERENCE_POINT_SIZE
    font = QApplication.font()
    if font.pointSizeF() > 0:
        return float(font.pointSizeF())
    if font.pixelSize() > 0:          # a font defined in pixels: convert at the same 96 DPI reference
        return font.pixelSize() * PX_TO_PT
    return REFERENCE_POINT_SIZE


def apply_font_scale(root) -> int:
    """Rescale the pixel font sizes of ``root`` and every child widget; returns how many style sheets changed."""
    from PySide6.QtWidgets import QWidget

    size = application_point_size()
    changed = 0
    for widget in [root, *root.findChildren(QWidget)]:
        css = widget.styleSheet()
        if css and "px" in css:
            scaled = scale_px_fonts(css, size)
            if scaled != css:
                widget.setStyleSheet(scaled)
                changed += 1
    return changed
