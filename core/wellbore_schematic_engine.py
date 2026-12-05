# core/wellbore_schematic_engine.py
"""
Wellbore Schematic Engine - موتور رندر حرفه‌ای
قابلیت‌ها:
- Christmas Tree (Xmas Tree)
- Wellhead
- Casing strings (Conductor, Surface, Intermediate, Production)
- Tubing string
- Packers
- Perforations
- Cement
- Formation layers
- Completion equipment
- Auto-generate از DB
- Export به SVG/PNG/PDF
"""

import logging
import math
from dataclasses import dataclass, field
from typing import List, Optional
from enum import Enum

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen

logger = logging.getLogger(__name__)


# ==================== Enums ====================

class ElementType(Enum):
    """انواع المنت‌های شماتیک."""
    XMAS_TREE = "xmas_tree"
    WELLHEAD = "wellhead"
    CONDUCTOR = "conductor"
    SURFACE_CASING = "surface_casing"
    INTERMEDIATE_CASING = "intermediate_casing"
    PRODUCTION_CASING = "production_casing"
    LINER = "liner"
    # Source row with real casing geometry but an unclassifiable string
    # label — generic casing, never silently re-classified as Surface.
    CASING = "casing"
    TUBING = "tubing"
    PACKER = "packer"
    PERFORATIONS = "perforations"
    CEMENT = "cement"
    FORMATION = "formation"
    DRILL_STRING = "drill_string"
    BIT = "bit"
    MWD = "mwd"
    MOTOR = "motor"
    STABILIZER = "stabilizer"
    BRIDGE_PLUG = "bridge_plug"
    SAND_SCREEN = "sand_screen"
    SLIDING_SLEEVE = "sliding_sleeve"
    SAFETY_VALVE = "safety_valve"
    GAS_LIFT_VALVE = "gas_lift_valve"
    FLOAT_COLLAR = "float_collar"
    FLOAT_SHOE = "float_shoe"
    DEPTH_LABEL = "depth_label"
    ANNOTATION = "annotation"


# ==================== Data Classes ====================

@dataclass
class CasingData:
    """اطلاعات یک رشته کیسینگ."""
    name: str
    element_type: ElementType
    od_inch: float
    # None = wall thickness unknown (drawn solid); 0.0 stays 0.0.
    id_inch: Optional[float]
    top_depth_m: float
    bottom_depth_m: float
    # Unknown metallurgy stays "" — never a fabricated grade/connection.
    grade: str = ""
    connection: str = ""
    # M205: None = weight not recorded (never 0.0); a placeholder is a rendering matter only.
    weight_ppf: Optional[float] = None
    cement_top_m: float = 0.0
    cement_bottom_m: float = 0.0
    show_cement: bool = False
    color: str = ""
    # M184: tubular library binding (core.engineering.reference_binding) - kept only while the values match it.
    tubular_reference: Optional[dict] = None
    # M206: the built-in template the values were copied from (core.engineering.value_provenance.preset_record);
    # kept only while the copied values are unchanged. Where the row came from, for the operator ("" = typed).
    legacy_preset: Optional[dict] = None
    value_source: str = ""


@dataclass
class FormationLayer:
    """یک لایه سازند."""
    name: str
    top_depth_m: float
    bottom_depth_m: float
    # Unknown lithology stays "" — never a fabricated "Shale".
    lithology: str = ""
    color: str = "#808080"
    hatch_pattern: str = "shale"


@dataclass
class CompletionItem:
    """یک المنت Completion."""
    element_type: ElementType
    depth_m: float
    # Missing geometry is None; explicit nonpositive/non-finite source values
    # remain distinguishable from absent source data via od_source_status.
    od_inch: Optional[float] = None
    length_m: Optional[float] = None
    label: str = ""
    color: str = ""
    od_source_status: str = ""


def completion_od_status(value, source_status="") -> str:
    """Classify persisted completion OD without conflating unknown and zero."""
    if source_status == "INVALID_SOURCE":
        return "INVALID"
    if value is None:
        return "NOT_RECORDED"
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return "INVALID"
    return "RECORDED" if math.isfinite(number) and number > 0 else "INVALID"


def completion_od_annotation(item: CompletionItem) -> str:
    """User-visible non-scale annotation for an unrecorded completion OD."""
    status = completion_od_status(item.od_inch, item.od_source_status)
    od_note = "OD not recorded" if status == "NOT_RECORDED" else "OD invalid/unusable"
    labels = {
        ElementType.PACKER: "Packer",
        ElementType.PERFORATIONS: "Perforations",
        ElementType.BRIDGE_PLUG: "Bridge Plug",
        ElementType.SAND_SCREEN: "Sand Screen",
        ElementType.FLOAT_COLLAR: "Float Collar",
        ElementType.FLOAT_SHOE: "Float Shoe",
    }
    label = item.label if item.label and item.label != item.element_type.value else labels.get(
        item.element_type, "Completion")
    length_note = _completion_length_note(item)
    length_suffix = f"; {length_note}" if length_note.startswith("length ") else ""
    return f"{label} @ {item.depth_m:.0f}m — {od_note}{length_suffix}; symbol not to scale"


def _completion_visual_length(item: CompletionItem) -> float:
    """Visual-only length for drawing an interval; absent/invalid measurements stay absent in the data model."""
    try:
        length = float(item.length_m)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return length if math.isfinite(length) and length > 0 else 0.0


def _completion_length_note(item: CompletionItem) -> str:
    if item.length_m is None:
        return "length not recorded"
    visual_length = _completion_visual_length(item)
    if visual_length <= 0:
        return "length invalid/unusable"
    return f"{item.depth_m:.0f}-{item.depth_m + visual_length:.0f}m"


@dataclass
class SchematicConfig:
    """تنظیمات ظاهری شماتیک."""
    # ابعاد
    total_width: int = 800
    total_height: int = 1200
    margin_top: int = 80
    margin_bottom: int = 50
    margin_left: int = 120
    margin_right: int = 120

    # مقیاس
    depth_scale: float = 0.0  # pixel per meter (auto-calculated)
    od_scale: float = 15.0    # pixel per inch OD

    # رنگ‌ها
    background_color: str = "#1e2a3a"
    text_color: str = "#ecf0f1"
    grid_color: str = "#2c3e50"
    depth_line_color: str = "#34495e"

    # فونت
    font_family: str = "Arial"
    font_size: int = 9
    title_font_size: int = 12

    # نمایش
    show_depth_scale: bool = True
    show_formations: bool = True
    show_cement: bool = True
    show_labels: bool = True
    show_grid: bool = True
    show_legend: bool = True
    dark_mode: bool = True

    use_tvd_for_display: bool = True
    show_depth_type: str = "TVD"  
    
@dataclass
class WellboreSchematic:
    """مدل کامل شماتیک چاه.

    None = engineering fact absent from source data. An explicit 0.0 is a
    real reported value and MUST survive generation and persistence intact
    (GL/KB of 0 m MSL is a valid fact). No synthetic defaults here.
    """
    well_name: str = ""
    # Bore identity when the schematic is scoped to a single wellbore. Empty for
    # the whole-well (single-bore or explicit aggregate) view — never fabricated.
    wellbore_name: str = ""
    rig_name: str = ""
    total_depth_m: Optional[float] = None
    water_depth_m: Optional[float] = None
    gle_msl_m: Optional[float] = None
    kb_msl_m: Optional[float] = None

    casings: List[CasingData] = field(default_factory=list)
    formations: List[FormationLayer] = field(default_factory=list)
    completion: List[CompletionItem] = field(default_factory=list)

    show_xmas_tree: bool = True
    show_wellhead: bool = True
    show_tubing: bool = True
    tubing_od_inch: Optional[float] = None
    tubing_bottom_m: Optional[float] = None


# ==================== Colors & Patterns ====================

class SchematicColors:
    """رنگ‌های استاندارد المنت‌ها."""

    CONDUCTOR = "#8B4513"          # قهوه‌ای
    SURFACE_CASING = "#4682B4"     # آبی فولادی
    INTERMEDIATE_CASING = "#2E8B57"  # سبز دریایی
    PRODUCTION_CASING = "#DAA520"  # طلایی
    LINER = "#9370DB"              # بنفش
    TUBING = "#FF6347"             # قرمز گوجه

    CEMENT = "#C0C0C0"             # خاکستری نقره‌ای
    CEMENT_ALPHA = 160

    PACKER = "#FF4500"             # قرمز نارنجی
    PERFORATION = "#FFD700"        # طلایی
    BRIDGE_PLUG = "#8B008B"        # بنفش تیره
    SAFETY_VALVE = "#006400"       # سبز تیره
    FLOAT_COLLAR = "#4169E1"
    FLOAT_SHOE = "#6A5ACD"
    DEPTH_LABEL = "#008B8B"
    ANNOTATION = "#D2691E"

    XMAS_TREE = "#2F4F4F"          # سبز تیره
    WELLHEAD = "#696969"           # خاکستری

    # سازندها
    FORMATIONS = {
        "Shale": "#808080",
        "Sandstone": "#DEB887",
        "Limestone": "#87CEEB",
        "Dolomite": "#DEB887",
        "Salt": "#F0F0F0",
        "Anhydrite": "#E0E0E0",
        "Coal": "#2F2F2F",
        "Conglomerate": "#CD853F",
        "Marl": "#BDB76B",
        "Chalk": "#FFFFF0",
        "Granite": "#A0A0A0",
    }

    FORMATION_HATCHES = {
        "Shale": "horizontal",
        "Sandstone": "dots",
        "Limestone": "diagonal",
        "Salt": "cross",
        "Coal": "solid",
    }


# ==================== Main Renderer ====================

class WellboreSchematicRenderer:
    """
    موتور اصلی رندر Wellbore Schematic.
    """

    def __init__(self, schematic: WellboreSchematic, config: SchematicConfig = None):
        self.schematic = schematic
        self.config = config or SchematicConfig()
        self._calculate_scale()

    def _calculate_scale(self):
        """محاسبه مقیاس depth."""
        drawable_height = (
            self.config.total_height
            - self.config.margin_top
            - self.config.margin_bottom
        )
        td = self.schematic.total_depth_m
        # None (TD unknown) or 0 -> neutral canvas scale. This is view
        # geometry only — no fabricated depth is introduced anywhere.
        if td is not None and td > 0:
            self.config.depth_scale = drawable_height / td
        else:
            self.config.depth_scale = 0.3

    def depth_to_y(self, depth_m: float) -> float:
        """تبدیل عمق (متر) به مختصات Y."""
        return self.config.margin_top + depth_m * self.config.depth_scale

    def od_to_pixels(self, od_inch: float) -> float:
        """تبدیل OD (اینچ) به pixel."""
        return od_inch * self.config.od_scale

    def get_center_x(self) -> float:
        """مرکز محور چاه."""
        return self.config.total_width / 2

    def render(self, painter: QPainter):
        """رندر کامل شماتیک."""
        if self.config.dark_mode:
            painter.fillRect(
                0, 0,
                self.config.total_width, self.config.total_height,
                QColor(self.config.background_color)
            )
        else:
            painter.fillRect(
                0, 0,
                self.config.total_width, self.config.total_height,
                QColor("#f8f9fa")
            )

        # ترتیب رندر (پایین به بالا = ابتدا سازندها، سپس کیسینگ‌ها)
        if self.config.show_formations:
            self._draw_formations(painter)

        if self.config.show_cement:
            self._draw_all_cement(painter)

        self._draw_all_casings(painter)
        self._draw_open_hole(painter)

        if self.schematic.show_tubing:
            self._draw_tubing(painter)

        self._draw_completion(painter)
        self._draw_bit(painter)

        if self.schematic.show_wellhead:
            self._draw_wellhead(painter)

        if self.schematic.show_xmas_tree:
            self._draw_xmas_tree(painter)

        if self.config.show_depth_scale:
            self._draw_depth_scale(painter)

        if self.config.show_grid:
            self._draw_grid(painter)

        if self.config.show_labels:
            self._draw_labels(painter)

        self._draw_title(painter)

        if self.config.show_legend:
            self._draw_legend(painter)

    # ==================== Formations ====================

    def _draw_formations(self, painter: QPainter):
        """رندر لایه‌های سازند."""
        formation_width = self.config.total_width - self.config.margin_left - self.config.margin_right

        for layer in self.schematic.formations:
            y_top = self.depth_to_y(layer.top_depth_m)
            y_bottom = self.depth_to_y(layer.bottom_depth_m)
            height = y_bottom - y_top

            if height <= 0:
                continue

            x_left = self.config.margin_left
            width = formation_width

            # رنگ سازند
            color = QColor(
                SchematicColors.FORMATIONS.get(layer.lithology, layer.color)
            )
            color.setAlpha(80)
            painter.fillRect(
                int(x_left), int(y_top),
                int(width), int(height),
                color
            )

            # الگوی هاشور
            self._draw_formation_hatch(
                painter, layer, x_left, y_top, width, height
            )

            # نام سازند
            if height > 20:
                painter.setPen(QColor("#bdc3c7"))
                font = QFont(self.config.font_family, self.config.font_size - 1)
                font.setItalic(True)
                painter.setFont(font)
                painter.drawText(
                    int(x_left + 5), int(y_top + height / 2 + 4),
                    layer.name
                )

    def _draw_formation_hatch(
        self, painter, layer, x, y, width, height
    ):
        """رسم الگوی هاشور سازند."""
        hatch = SchematicColors.FORMATION_HATCHES.get(
            layer.lithology, "horizontal"
        )
        color = QColor(layer.color)
        color.setAlpha(120)
        pen = QPen(color, 0.5)
        painter.setPen(pen)

        if hatch == "horizontal":
            step = 6
            for yi in range(int(y), int(y + height), step):
                painter.drawLine(int(x), yi, int(x + width), yi)

        elif hatch == "diagonal":
            step = 8
            for xi in range(int(x - height), int(x + width), step):
                painter.drawLine(
                    int(xi), int(y),
                    int(xi + height), int(y + height)
                )

        elif hatch == "dots":
            step = 8
            for yi in range(int(y), int(y + height), step):
                for xi in range(int(x), int(x + width), step):
                    painter.drawEllipse(xi, yi, 2, 2)

        elif hatch == "cross":
            step = 8
            for yi in range(int(y), int(y + height), step):
                painter.drawLine(int(x), yi, int(x + width), yi)
            for xi in range(int(x), int(x + width), step):
                painter.drawLine(xi, int(y), xi, int(y + height))

    # ==================== Cement ====================

    def _draw_all_cement(self, painter: QPainter):
        """رندر سیمان همه کیسینگ‌ها."""
        for casing in self.schematic.casings:
            if not casing.show_cement:
                continue
            if casing.cement_top_m >= casing.cement_bottom_m:
                continue
            self._draw_cement(painter, casing)

    def _draw_cement(self, painter: QPainter, casing: CasingData):
        """رندر سیمان یک کیسینگ."""
        cx = self.get_center_x()

        # پیدا کردن کیسینگ بزرگ‌تر (ظرف سیمان)
        outer_casing = self._find_outer_casing(casing)
        if outer_casing:
            outer_id_px = self.od_to_pixels(outer_casing.id_inch) / 2
        else:
            # Open hole
            outer_id_px = self.od_to_pixels(casing.od_inch * 1.5) / 2

        casing_od_px = self.od_to_pixels(casing.od_inch) / 2

        y_top = self.depth_to_y(casing.cement_top_m)
        y_bottom = self.depth_to_y(casing.cement_bottom_m)
        height = y_bottom - y_top

        if height <= 0:
            return

        cement_color = QColor(SchematicColors.CEMENT)
        cement_color.setAlpha(SchematicColors.CEMENT_ALPHA)

        # سمت چپ
        left_rect = QRectF(
            cx - outer_id_px, y_top,
            outer_id_px - casing_od_px, height
        )
        painter.fillRect(left_rect, cement_color)

        # سمت راست
        right_rect = QRectF(
            cx + casing_od_px, y_top,
            outer_id_px - casing_od_px, height
        )
        painter.fillRect(right_rect, cement_color)

        # الگوی سیمان (zigzag)
        self._draw_cement_pattern(
            painter, cx - outer_id_px, y_top,
            outer_id_px - casing_od_px, height, "left"
        )
        self._draw_cement_pattern(
            painter, cx + casing_od_px, y_top,
            outer_id_px - casing_od_px, height, "right"
        )

    def _draw_cement_pattern(
        self, painter, x, y, width, height, side
    ):
        """الگوی هاشور سیمان."""
        pen = QPen(QColor(160, 160, 160, 100), 0.5)
        painter.setPen(pen)
        step = 8
        for yi in range(int(y), int(y + height), step):
            if side == "left":
                painter.drawLine(
                    int(x), yi,
                    int(x + width), yi + 4
                )
            else:
                painter.drawLine(
                    int(x), yi + 4,
                    int(x + width), yi
                )

    def _find_outer_casing(
        self, inner_casing: CasingData
    ) -> Optional[CasingData]:
        """پیدا کردن کیسینگ بیرونی."""
        candidates = [
            c for c in self.schematic.casings
            if c.od_inch > inner_casing.od_inch
            and c.top_depth_m <= inner_casing.top_depth_m
            and c.bottom_depth_m >= inner_casing.cement_bottom_m * 0.5
        ]
        if candidates:
            return min(candidates, key=lambda c: c.od_inch)
        return None

    # ==================== Casings ====================

    def _draw_all_casings(self, painter: QPainter):
        """رندر همه کیسینگ‌ها."""
        # مرتب‌سازی: بزرگ‌ترین اول
        sorted_casings = sorted(
            self.schematic.casings,
            key=lambda c: c.od_inch,
            reverse=True
        )
        for casing in sorted_casings:
            self._draw_casing(painter, casing)

    def _draw_casing(self, painter: QPainter, casing: CasingData):
        """رندر یک رشته کیسینگ."""
        cx = self.get_center_x()
        od_px = self.od_to_pixels(casing.od_inch) / 2
        # Unknown ID (None) -> draw solid: wall thickness stays unknown
        # instead of being invented.
        id_px = (
            self.od_to_pixels(casing.id_inch) / 2
            if casing.id_inch is not None
            else 0.0
        )
        wall_px = od_px - id_px

        y_top = self.depth_to_y(casing.top_depth_m)
        y_bottom = self.depth_to_y(casing.bottom_depth_m)
        height = y_bottom - y_top

        if height <= 0:
            return

        # تعیین رنگ
        color_map = {
            ElementType.CONDUCTOR: SchematicColors.CONDUCTOR,
            ElementType.SURFACE_CASING: SchematicColors.SURFACE_CASING,
            ElementType.INTERMEDIATE_CASING: SchematicColors.INTERMEDIATE_CASING,
            ElementType.PRODUCTION_CASING: SchematicColors.PRODUCTION_CASING,
            ElementType.LINER: SchematicColors.LINER,
            ElementType.CASING: "#7f8c8d",
        }
        color = QColor(
            casing.color or color_map.get(casing.element_type, "#4682B4")
        )

        # رسم دیواره کیسینگ (سمت چپ)
        left_wall = QRectF(cx - od_px, y_top, wall_px, height)
        painter.fillRect(left_wall, color)

        # رسم دیواره کیسینگ (سمت راست)
        right_wall = QRectF(cx + id_px, y_top, wall_px, height)
        painter.fillRect(right_wall, color)

        # کفشک (shoe) - انتهای کیسینگ
        self._draw_shoe(painter, cx, y_bottom, od_px, id_px, color)

        # خطوط مرز
        pen = QPen(color.darker(120), 1.0)
        painter.setPen(pen)

        # خط بیرونی چپ
        painter.drawLine(
            int(cx - od_px), int(y_top),
            int(cx - od_px), int(y_bottom)
        )
        # خط بیرونی راست
        painter.drawLine(
            int(cx + od_px), int(y_top),
            int(cx + od_px), int(y_bottom)
        )
        # خط داخلی چپ
        painter.drawLine(
            int(cx - id_px), int(y_top),
            int(cx - id_px), int(y_bottom)
        )
        # خط داخلی راست
        painter.drawLine(
            int(cx + id_px), int(y_top),
            int(cx + id_px), int(y_bottom)
        )

        # هدر کیسینگ در بالا
        if casing.top_depth_m == 0:
            self._draw_casing_head(painter, cx, y_top, od_px, color)

        # برچسب
        if self.config.show_labels:
            self._draw_casing_label(painter, casing, cx, y_top, od_px)

    def _draw_shoe(
        self, painter, cx, y, od_px, id_px, color
    ):
        """رسم کفشک کیسینگ (guide shoe)."""
        shoe_height = 12
        shoe_path = QPainterPath()
        # شکل مثلثی shoe
        shoe_path.moveTo(cx - od_px, y - shoe_height)
        shoe_path.lineTo(cx - od_px, y)
        shoe_path.lineTo(cx, y + shoe_height / 2)
        shoe_path.lineTo(cx + od_px, y)
        shoe_path.lineTo(cx + od_px, y - shoe_height)
        shoe_path.closeSubpath()

        painter.fillPath(shoe_path, color.darker(130))
        painter.setPen(QPen(color.darker(150), 1))
        painter.drawPath(shoe_path)

    def _draw_casing_head(
        self, painter, cx, y, od_px, color
    ):
        """رسم سر کیسینگ (casing head/spool)."""
        head_width = od_px * 1.3
        head_height = 15

        head_rect = QRectF(
            cx - head_width, y - head_height,
            head_width * 2, head_height
        )
        painter.fillRect(head_rect, color.darker(110))
        painter.setPen(QPen(color.darker(130), 1.5))
        painter.drawRect(head_rect)

    def _draw_casing_label(
        self, painter, casing, cx, y_top, od_px
    ):
        """برچسب کیسینگ."""
        label_text = (
            f'{casing.od_inch:.3f}" {casing.name}'
            if casing.name else
            f'{casing.od_inch:.3f}" Casing'
        )

        painter.setPen(QColor(self.config.text_color))
        font = QFont(self.config.font_family, self.config.font_size)
        font.setBold(True)
        painter.setFont(font)

        label_x = cx + od_px + 5
        label_y = y_top + 12
        painter.drawText(int(label_x), int(label_y), label_text)

        # خط راهنما
        pen = QPen(QColor(self.config.text_color), 0.5, Qt.DashLine)
        painter.setPen(pen)
        painter.drawLine(
            int(cx + od_px), int(y_top + 6),
            int(label_x - 3), int(y_top + 6)
        )

    # ==================== Open Hole ====================

    def _draw_open_hole(self, painter: QPainter):
        """رندر چاه باز (زیر آخرین کیسینگ)."""
        if not self.schematic.casings:
            return

        # عمیق‌ترین کیسینگ
        deepest = max(
            self.schematic.casings, key=lambda c: c.bottom_depth_m
        )
        oh_top = deepest.bottom_depth_m
        oh_bottom = self.schematic.total_depth_m

        # TD unknown -> the open-hole extent is unknown; drawing it would
        # assert a depth fact the source does not contain.
        if oh_bottom is None or oh_bottom <= oh_top:
            return

        # قطر حفره باز (کمی بزرگتر از کوچک‌ترین کیسینگ)
        smallest_od = min(c.od_inch for c in self.schematic.casings)
        oh_radius_px = self.od_to_pixels(smallest_od * 0.85) / 2

        cx = self.get_center_x()
        y_top = self.depth_to_y(oh_top)
        y_bottom = self.depth_to_y(oh_bottom)

        # رنگ خاک
        dirt_color = QColor(139, 90, 43, 150)
        dirt_width = 20

        # سمت چپ
        painter.fillRect(
            int(cx - oh_radius_px - dirt_width), int(y_top),
            dirt_width, int(y_bottom - y_top),
            dirt_color
        )
        # سمت راست
        painter.fillRect(
            int(cx + oh_radius_px), int(y_top),
            dirt_width, int(y_bottom - y_top),
            dirt_color
        )

        # دیواره حفره
        pen = QPen(QColor(101, 67, 33), 2.0, Qt.DashLine)
        painter.setPen(pen)
        painter.drawLine(
            int(cx - oh_radius_px), int(y_top),
            int(cx - oh_radius_px), int(y_bottom)
        )
        painter.drawLine(
            int(cx + oh_radius_px), int(y_top),
            int(cx + oh_radius_px), int(y_bottom)
        )

        # برچسب
        if self.config.show_labels:
            painter.setPen(QColor("#e67e22"))
            font = QFont(self.config.font_family, self.config.font_size - 1)
            font.setItalic(True)
            painter.setFont(font)
            painter.drawText(
                int(cx + oh_radius_px + 8),
                int(y_top + 15),
                f"Open Hole {smallest_od * 0.85:.2f}\""
            )

    # ==================== Tubing ====================

    def _draw_tubing(self, painter: QPainter):
        """رندر رشته تیوبینگ."""
        # Tubing geometry unknown -> no tubing string is drawn.
        if (
            self.schematic.tubing_od_inch is None
            or self.schematic.tubing_bottom_m is None
        ):
            return

        cx = self.get_center_x()
        od_px = self.od_to_pixels(self.schematic.tubing_od_inch) / 2
        wall_px = max(2, od_px * 0.15)
        id_px = od_px - wall_px

        y_top = self.depth_to_y(0)
        y_bottom = self.depth_to_y(self.schematic.tubing_bottom_m)
        height = y_bottom - y_top

        if height <= 0:
            return

        color = QColor(SchematicColors.TUBING)

        # دیواره چپ
        painter.fillRect(
            int(cx - od_px), int(y_top),
            int(wall_px), int(height),
            color
        )
        # دیواره راست
        painter.fillRect(
            int(cx + id_px), int(y_top),
            int(wall_px), int(height),
            color
        )

        # خطوط مرز
        pen = QPen(color.darker(130), 1.0)
        painter.setPen(pen)
        painter.drawLine(int(cx - od_px), int(y_top), int(cx - od_px), int(y_bottom))
        painter.drawLine(int(cx + od_px), int(y_top), int(cx + od_px), int(y_bottom))
        painter.drawLine(int(cx - id_px), int(y_top), int(cx - id_px), int(y_bottom))
        painter.drawLine(int(cx + id_px), int(y_top), int(cx + id_px), int(y_bottom))

        # برچسب
        if self.config.show_labels:
            painter.setPen(QColor(SchematicColors.TUBING))
            font = QFont(self.config.font_family, self.config.font_size)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                int(cx - od_px - 70),
                int(y_top + 20),
                f'{self.schematic.tubing_od_inch:.2f}" Tubing'
            )

    # ==================== Completion ====================

    def _draw_completion(self, painter: QPainter):
        """Render typed completion elements without fabricating missing dimensions."""
        needs_od = {
            ElementType.PACKER,
            ElementType.PERFORATIONS,
            ElementType.BRIDGE_PLUG,
            ElementType.SAND_SCREEN,
        }
        drawable_types = {
            ElementType.PACKER, ElementType.PERFORATIONS, ElementType.BRIDGE_PLUG, ElementType.SAFETY_VALVE,
            ElementType.SAND_SCREEN, ElementType.GAS_LIFT_VALVE,
        }
        for item in self.schematic.completion:
            if item.element_type in (ElementType.FLOAT_COLLAR, ElementType.FLOAT_SHOE):
                self._draw_float_equipment(painter, item)
                continue
            if item.element_type in (ElementType.DEPTH_LABEL, ElementType.ANNOTATION):
                self._draw_standalone_annotation(painter, item)
                continue
            if item.element_type not in drawable_types:
                self._draw_generic_completion(painter, item)
                continue
            if item.element_type in needs_od and completion_od_status(
                    item.od_inch, item.od_source_status) != "RECORDED":
                self._draw_unknown_od_marker(painter, item)
                continue
            if item.element_type == ElementType.PACKER:
                self._draw_packer(painter, item)
            elif item.element_type == ElementType.PERFORATIONS:
                self._draw_perforations(painter, item)
            elif item.element_type == ElementType.BRIDGE_PLUG:
                self._draw_bridge_plug(painter, item)
            elif item.element_type == ElementType.SAFETY_VALVE:
                self._draw_safety_valve(painter, item)
            elif item.element_type == ElementType.SAND_SCREEN:
                self._draw_sand_screen(painter, item)
            elif item.element_type == ElementType.GAS_LIFT_VALVE:
                self._draw_gas_lift_valve(painter, item)

    def _draw_float_equipment(self, painter: QPainter, item: CompletionItem):
        """Draw a schematic-only float collar/shoe glyph; dimensions are not inferred from the icon."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        is_collar = item.element_type == ElementType.FLOAT_COLLAR
        label = item.label if item.label and item.label != item.element_type.value else \
            ("Float Collar" if is_collar else "Float Shoe")
        color = QColor(item.color or (SchematicColors.FLOAT_COLLAR if is_collar else SchematicColors.FLOAT_SHOE))
        painter.setPen(QPen(color.darker(125), 1.5))
        painter.setBrush(QBrush(color))
        if is_collar:
            painter.drawRect(QRectF(cx - 12, y - 6, 24, 12))
            painter.setPen(QPen(color.darker(150), 1))
            painter.drawLine(int(cx - 8), int(y - 2), int(cx + 8), int(y - 2))
            painter.drawLine(int(cx - 8), int(y + 2), int(cx + 8), int(y + 2))
        else:
            path = QPainterPath()
            path.moveTo(cx - 10, y - 7)
            path.lineTo(cx + 10, y - 7)
            path.lineTo(cx + 10, y + 1)
            path.lineTo(cx + 4, y + 7)
            path.lineTo(cx - 4, y + 7)
            path.lineTo(cx - 10, y + 1)
            path.closeSubpath()
            painter.drawPath(path)
            painter.setPen(QPen(color.darker(150), 1))
            painter.drawLine(int(cx - 5), int(y + 2), int(cx + 5), int(y + 2))

        od_status = completion_od_status(item.od_inch, item.od_source_status)
        od_note = (f"OD {item.od_inch:g} in recorded" if od_status == "RECORDED" else
                   "OD not recorded" if od_status == "NOT_RECORDED" else "OD invalid/unusable")
        length_note = _completion_length_note(item)
        painter.setFont(QFont(self.config.font_family, max(7, self.config.font_size - 1)))
        painter.setPen(color)
        painter.drawText(int(cx + 17), int(y + 4),
                         f"{label} @ {item.depth_m:.0f}m — {od_note}; {length_note}; symbol not to scale")

    def _draw_standalone_annotation(self, painter: QPainter, item: CompletionItem):
        """Draw an explicit user-authored depth label or annotation, independent of OD/length data."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        is_depth_label = item.element_type == ElementType.DEPTH_LABEL
        label = item.label if item.label and item.label != item.element_type.value else \
            ("Depth label" if is_depth_label else "Annotation")
        color = QColor(item.color or (SchematicColors.DEPTH_LABEL if is_depth_label else SchematicColors.ANNOTATION))
        painter.setPen(QPen(color, 1.5))
        background = self.config.background_color if self.config.dark_mode else "#ffffff"
        painter.setBrush(QBrush(QColor(background)))
        if is_depth_label:
            painter.drawLine(int(cx - 9), int(y), int(cx + 9), int(y))
            painter.drawLine(int(cx), int(y - 5), int(cx), int(y + 5))
        else:
            painter.drawRect(QRectF(cx - 5, y - 5, 10, 10))
            painter.drawLine(int(cx + 5), int(y), int(cx + 11), int(y - 4))
        painter.setFont(QFont(self.config.font_family, max(7, self.config.font_size - 1)))
        painter.setPen(color)
        text = f"{label} @ {item.depth_m:.0f}m"
        text_rect = QRectF(cx + 15, y - 13, self.config.total_width - cx - 25, 26)
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, text)

    @staticmethod
    def _has_recorded_od(value):
        try:
            return math.isfinite(float(value)) and float(value) > 0
        except (TypeError, ValueError, OverflowError):
            return False

    def _draw_unknown_od_marker(self, painter: QPainter, item: CompletionItem):
        """Show the completion fact without implying a fabricated OD scale."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        color = QColor(item.color or SchematicColors.PACKER)
        painter.setPen(QPen(color, 1.5))
        marker_background = self.config.background_color if self.config.dark_mode else "#f8f9fa"
        painter.setBrush(QBrush(QColor(marker_background)))
        painter.drawEllipse(QRectF(cx - 5, y - 5, 10, 10))
        painter.drawLine(int(cx - 3), int(y), int(cx + 3), int(y))

        font = QFont(self.config.font_family, self.config.font_size - 1)
        painter.setFont(font)
        painter.setPen(color)
        # Provenance warning is mandatory even when general diagram labels are
        # disabled; otherwise the small glyph could be mistaken for scaled OD.
        painter.drawText(
            int(cx + 12), int(y + 4), completion_od_annotation(item)
        )

    def _draw_generic_completion(self, painter: QPainter, item: CompletionItem):
        """Keep an unsupported typed item visible as an annotation, never imply a scaled tool geometry."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        color = QColor(item.color or "#808080")
        painter.setPen(QPen(color, 1.5))
        painter.setBrush(QBrush(QColor(self.config.background_color if self.config.dark_mode else "#ffffff")))
        painter.drawRect(QRectF(cx - 5, y - 5, 10, 10))
        od_status = completion_od_status(item.od_inch, item.od_source_status)
        od_note = {"RECORDED": "OD recorded; symbol not to scale", "NOT_RECORDED": "OD not recorded",
                   "INVALID": "OD invalid/unusable"}[od_status]
        length_note = _completion_length_note(item)
        painter.setFont(QFont(self.config.font_family, self.config.font_size - 1))
        painter.setPen(color)
        painter.drawText(int(cx + 12), int(y + 4),
                         f"{item.label or item.element_type.value} @ {item.depth_m:.0f}m — "
                         f"{od_note}; {length_note}; symbol not to scale")

    def _draw_packer(self, painter: QPainter, item: CompletionItem):
        """رندر Packer."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)

        # شکل packer
        od_px = self.od_to_pixels(item.od_inch) / 2
        packer_height = 14

        packer_color = QColor(item.color or SchematicColors.PACKER)

        # شکل اصلی (مستطیل با زوایای گرد)
        packer_rect = QRectF(
            cx - od_px, y - packer_height / 2,
            od_px * 2, packer_height
        )
        painter.setBrush(QBrush(packer_color))
        painter.setPen(QPen(packer_color.darker(130), 1.5))
        painter.drawRoundedRect(packer_rect, 3, 3)

        # خطوط تزئینی
        pen = QPen(packer_color.darker(150), 1)
        painter.setPen(pen)
        for i in range(3):
            xi = cx - od_px + (i + 1) * od_px / 2
            painter.drawLine(
                int(xi), int(y - packer_height / 2),
                int(xi), int(y + packer_height / 2)
            )

        # برچسب
        if self.config.show_labels:
            painter.setPen(QColor(SchematicColors.PACKER))
            font = QFont(self.config.font_family, self.config.font_size - 1)
            painter.setFont(font)
            label = item.label or "Packer"
            painter.drawText(
                int(cx + od_px + 5),
                int(y + 4),
                f"{label} @ {item.depth_m:.0f}m"
            )

    def _draw_perforations(self, painter: QPainter, item: CompletionItem):
        """رندر Perforations."""
        cx = self.get_center_x()
        y_top = self.depth_to_y(item.depth_m)
        visual_length = _completion_visual_length(item)
        y_bottom = self.depth_to_y(item.depth_m + visual_length)
        height = y_bottom - y_top

        if height <= 0:
            height = 20

        perf_color = QColor(item.color or SchematicColors.PERFORATION)
        casing_od_px = self.od_to_pixels(item.od_inch) / 2

        # خطوط perforation
        num_perfs = max(3, int(height / 6))
        pen = QPen(perf_color, 1.5)
        painter.setPen(pen)

        step = height / num_perfs
        for i in range(num_perfs):
            y = y_top + i * step + step / 2
            perf_len = 15

            # چپ
            painter.drawLine(
                int(cx - casing_od_px - 2), int(y),
                int(cx - casing_od_px - perf_len), int(y)
            )
            # دایره کوچک در انتها
            painter.setBrush(QBrush(perf_color))
            painter.drawEllipse(
                int(cx - casing_od_px - perf_len - 2),
                int(y - 2), 4, 4
            )

            # راست
            painter.drawLine(
                int(cx + casing_od_px + 2), int(y),
                int(cx + casing_od_px + perf_len), int(y)
            )
            painter.drawEllipse(
                int(cx + casing_od_px + perf_len - 2),
                int(y - 2), 4, 4
            )

        # برچسب
        if self.config.show_labels:
            painter.setPen(perf_color)
            font = QFont(self.config.font_family, self.config.font_size - 1)
            painter.setFont(font)
            label = item.label or "Perforations"
            painter.drawText(
                int(cx + casing_od_px + 20),
                int(y_top + height / 2),
                f"{label}\n{_completion_length_note(item)}"
            )

    def _draw_bridge_plug(self, painter: QPainter, item: CompletionItem):
        """رندر Bridge Plug."""
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        od_px = self.od_to_pixels(item.od_inch) / 2

        color = QColor(item.color or SchematicColors.BRIDGE_PLUG)

        # شکل مثلثی وارونه
        path = QPainterPath()
        path.moveTo(cx - od_px, y - 8)
        path.lineTo(cx + od_px, y - 8)
        path.lineTo(cx, y + 8)
        path.closeSubpath()

        painter.fillPath(path, color)
        painter.setPen(QPen(color.darker(130), 1.5))
        painter.drawPath(path)

        # برچسب
        if self.config.show_labels:
            painter.setPen(color)
            font = QFont(self.config.font_family, self.config.font_size - 1)
            painter.setFont(font)
            painter.drawText(
                int(cx + od_px + 5), int(y + 4),
                f"{item.label or 'Bridge Plug'} @ {item.depth_m:.0f}m"
            )

    def _draw_safety_valve(self, painter: QPainter, item: CompletionItem):
        """رندر Surface Safety Valve."""
        if self.schematic.tubing_od_inch is None:
            return
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        tubing_od_px = self.od_to_pixels(
            self.schematic.tubing_od_inch
        ) / 2

        color = QColor(item.color or SchematicColors.SAFETY_VALVE)
        valve_height = 12
        valve_width = tubing_od_px * 2.5

        # مستطیل valve
        valve_rect = QRectF(
            cx - valve_width / 2, y - valve_height / 2,
            valve_width, valve_height
        )
        painter.fillRect(valve_rect, color)
        painter.setPen(QPen(color.darker(130), 1.5))
        painter.drawRect(valve_rect)

        # علامت V داخل
        pen = QPen(QColor("white"), 1.5)
        painter.setPen(pen)
        painter.drawLine(
            int(cx - 5), int(y - 4),
            int(cx), int(y + 4)
        )
        painter.drawLine(
            int(cx), int(y + 4),
            int(cx + 5), int(y - 4)
        )

        # برچسب
        if self.config.show_labels:
            painter.setPen(color)
            font = QFont(self.config.font_family, self.config.font_size - 1)
            painter.setFont(font)
            painter.drawText(
                int(cx + valve_width / 2 + 5), int(y + 4),
                f"{item.label or 'SSV'} @ {item.depth_m:.0f}m"
            )

    def _draw_sand_screen(self, painter: QPainter, item: CompletionItem):
        """رندر Sand Screen."""
        cx = self.get_center_x()
        y_top = self.depth_to_y(item.depth_m)
        visual_length = _completion_visual_length(item)
        y_bottom = self.depth_to_y(item.depth_m + visual_length)
        od_px = self.od_to_pixels(item.od_inch) / 2
        height = max(10, y_bottom - y_top)

        color = QColor(item.color or "#00CED1")  # Dark Turquoise when no color was recorded

        # دو خط موازی با الگوی مشبک
        pen = QPen(color, 2.0)
        painter.setPen(pen)
        painter.drawLine(
            int(cx - od_px), int(y_top),
            int(cx - od_px), int(y_top + height)
        )
        painter.drawLine(
            int(cx + od_px), int(y_top),
            int(cx + od_px), int(y_top + height)
        )

        # الگوی مشبک
        pen = QPen(color, 0.5)
        painter.setPen(pen)
        step = 6
        for yi in range(int(y_top), int(y_top + height), step):
            painter.drawLine(
                int(cx - od_px), yi,
                int(cx + od_px), yi
            )
        if self.config.show_labels:
            painter.setPen(color)
            painter.setFont(QFont(self.config.font_family, self.config.font_size - 1))
            painter.drawText(int(cx + od_px + 5), int(y_top + height / 2),
                             f"{item.label or 'Sand Screen'} @ {item.depth_m:.0f}m — "
                             f"{_completion_length_note(item)}")

    def _draw_gas_lift_valve(self, painter: QPainter, item: CompletionItem):
        """رندر Gas Lift Valve."""
        if self.schematic.tubing_od_inch is None:
            return
        cx = self.get_center_x()
        y = self.depth_to_y(item.depth_m)
        tubing_od_px = self.od_to_pixels(self.schematic.tubing_od_inch) / 2

        color = QColor(item.color or "#FF8C00")  # Dark Orange when no color was recorded

        # دایره خارجی
        radius = 8
        painter.setPen(QPen(color.darker(120), 1.5))
        painter.setBrush(QBrush(color))
        painter.drawEllipse(
            int(cx + tubing_od_px - 2), int(y - radius),
            radius * 2, radius * 2
        )

        # G داخل
        painter.setPen(QColor("white"))
        font = QFont(self.config.font_family, 7)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            int(cx + tubing_od_px + 3), int(y + 4), "GL"
        )

    # ==================== Wellhead ====================

    def _draw_wellhead(self, painter: QPainter):
        """رندر Wellhead کامل."""
        cx = self.get_center_x()
        y_surface = self.depth_to_y(0)

        # محاسبه عرض بر اساس بزرگ‌ترین کیسینگ
        max_od = max(
            (c.od_inch for c in self.schematic.casings), default=20.0
        )
        base_width = self.od_to_pixels(max_od) * 1.2

        self._draw_wellhead_assembly(painter, cx, y_surface, base_width)

    def _draw_wellhead_assembly(self, painter, cx, y_base, base_width):
        """رسم مجموعه Wellhead."""
        wh_color = QColor(SchematicColors.WELLHEAD)

        # لایه‌های Wellhead (از پایین به بالا)
        layers = [
            (base_width, 18, "Conductor Head"),
            (base_width * 0.82, 15, "Surface Head"),
            (base_width * 0.65, 15, "Intermediate Head"),
            (base_width * 0.50, 12, "Production Head"),
            (base_width * 0.40, 10, "Tubing Head"),
        ]

        y = y_base
        for i, (width, height, name) in enumerate(layers):
            if i >= len(self.schematic.casings) + 1:
                break

            rect = QRectF(
                cx - width / 2, y - height,
                width, height
            )
            painter.fillRect(rect, wh_color.lighter(100 + i * 8))
            painter.setPen(QPen(wh_color.darker(130), 1.5))
            painter.drawRect(rect)

            # پیچ‌های کنار
            bolt_color = QColor(150, 150, 150)
            for bolt_x in [cx - width / 2 + 4, cx + width / 2 - 4]:
                painter.setPen(QPen(bolt_color, 2))
                painter.drawLine(
                    int(bolt_x), int(y - height),
                    int(bolt_x), int(y)
                )
                painter.setBrush(QBrush(bolt_color))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(
                    int(bolt_x - 2), int(y - height + 2), 4, 4
                )
                painter.drawEllipse(
                    int(bolt_x - 2), int(y - 5), 4, 4
                )

            y -= height

        # برچسب Wellhead
        if self.config.show_labels:
            painter.setPen(QColor(SchematicColors.WELLHEAD))
            font = QFont(self.config.font_family, self.config.font_size)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                int(cx + base_width / 2 + 8),
                int(y_base - 30),
                "Wellhead"
            )

    # ==================== Christmas Tree ====================

    def _draw_xmas_tree(self, painter: QPainter):
        """رندر Christmas Tree (Xmas Tree) کامل."""
        if self.schematic.tubing_od_inch is None:
            return
        cx = self.get_center_x()
        y_wellhead = self.depth_to_y(0)

        # محاسبه ارتفاع wellhead
        wellhead_height = min(70, len(self.schematic.casings) * 15 + 10)
        y_tree_base = y_wellhead - wellhead_height

        tubing_od_px = self.od_to_pixels(self.schematic.tubing_od_inch) / 2
        self._draw_xmas_tree_assembly(
            painter, cx, y_tree_base, tubing_od_px
        )

    def _draw_xmas_tree_assembly(
        self, painter, cx, y_base, tubing_px
    ):
        """رسم مجموعه Xmas Tree."""
        tree_color = QColor(SchematicColors.XMAS_TREE)
        valve_color = QColor("#2c2c2c")
        handle_color = QColor("#555555")

        body_width = tubing_px * 2 * 1.3
        body_height = 60

        # بدنه اصلی Xmas Tree
        body_rect = QRectF(
            cx - body_width / 2, y_base - body_height,
            body_width, body_height
        )
        painter.fillRect(body_rect, tree_color)
        painter.setPen(QPen(tree_color.darker(130), 1.5))
        painter.drawRect(body_rect)

        # ==================
        # Master Valve (پایین)
        # ==================
        valve_y = y_base - 15
        valve_width = body_width * 1.4
        valve_height = 12
        master_rect = QRectF(
            cx - valve_width / 2, valve_y - valve_height,
            valve_width, valve_height
        )
        painter.fillRect(master_rect, valve_color)
        painter.setPen(QPen(valve_color.darker(120), 1))
        painter.drawRect(master_rect)
        # هندل valve
        painter.setPen(QPen(handle_color, 3))
        painter.drawLine(
            int(cx), int(valve_y - valve_height - 2),
            int(cx), int(valve_y - valve_height - 12)
        )
        painter.drawLine(
            int(cx - 8), int(valve_y - valve_height - 12),
            int(cx + 8), int(valve_y - valve_height - 12)
        )
        # برچسب
        painter.setPen(QColor("#bdc3c7"))
        font = QFont(self.config.font_family, 7)
        painter.setFont(font)
        painter.drawText(
            int(cx - valve_width / 2 - 55),
            int(valve_y - 2),
            "Master Valve"
        )

        # ==================
        # Wing Valves (دو طرف)
        # ==================
        wing_y = y_base - 35
        wing_valve_width = 30
        wing_valve_height = 10

        for side in [-1, 1]:
            x_start = cx + side * body_width / 2
            x_end = cx + side * (body_width / 2 + 35)

            # لوله wing
            painter.setPen(QPen(tree_color, 4))
            painter.drawLine(
                int(x_start), int(wing_y),
                int(x_end), int(wing_y)
            )

            # Wing Valve
            wing_rect = QRectF(
                x_end - wing_valve_width / 2 * (1 + side * 0.5) + side * 10,
                wing_y - wing_valve_height / 2,
                wing_valve_width, wing_valve_height
            )
            painter.fillRect(wing_rect, valve_color)
            painter.setPen(QPen(valve_color.darker(120), 1))
            painter.drawRect(wing_rect)

            # هندل wing valve
            handle_x = x_end + side * (wing_valve_width / 2)
            painter.setPen(QPen(handle_color, 2.5))
            painter.drawLine(
                int(handle_x), int(wing_y - 2),
                int(handle_x), int(wing_y - 12)
            )
            painter.drawLine(
                int(handle_x - 6), int(wing_y - 12),
                int(handle_x + 6), int(wing_y - 12)
            )

        # ==================
        # Swab Valve (بالا)
        # ==================
        swab_y = y_base - body_height - 8
        swab_rect = QRectF(
            cx - body_width * 0.6 / 2,
            swab_y - 10,
            body_width * 0.6, 10
        )
        painter.fillRect(swab_rect, valve_color)
        painter.setPen(QPen(valve_color.darker(120), 1))
        painter.drawRect(swab_rect)

        # ==================
        # Cap بالای Xmas Tree
        # ==================
        cap_width = body_width * 0.5
        cap_height = 8
        cap_rect = QRectF(
            cx - cap_width / 2, swab_y - 10 - cap_height,
            cap_width, cap_height
        )
        painter.fillRect(cap_rect, tree_color.darker(120))

        # ==================
        # Pressure Gauges
        # ==================
        gauge_color = QColor("#f39c12")
        for pos_y, side in [
            (y_base - 25, -1),
            (y_base - 45, 1),
        ]:
            gauge_x = cx + side * (body_width / 2 + 5)
            painter.setPen(QPen(gauge_color, 1.5))
            painter.setBrush(QBrush(QColor(50, 50, 50)))
            painter.drawEllipse(
                int(gauge_x - 6), int(pos_y - 6), 12, 12
            )
            painter.setPen(QPen(gauge_color, 1))
            # خط نشانگر
            painter.drawLine(
                int(gauge_x), int(pos_y),
                int(gauge_x + side * 4), int(pos_y - 3)
            )

        # برچسب Xmas Tree
        if self.config.show_labels:
            painter.setPen(QColor("#2ecc71"))
            font = QFont(self.config.font_family, self.config.font_size)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                int(cx - body_width / 2 - 75),
                int(y_base - body_height / 2),
                "Xmas Tree"
            )

    # ==================== Bit ====================

    def _draw_bit(self, painter: QPainter):
        """رندر Bit."""
        td = self.schematic.total_depth_m
        # Bit position IS total depth; unknown or non-positive TD -> no bit.
        if td is None or td <= 0:
            return

        cx = self.get_center_x()
        y_bottom = self.depth_to_y(td)
        bit_width = 20
        bit_height = 18

        bit_color = QColor("#2F4F4F")

        # شکل مثلثی bit
        path = QPainterPath()
        path.moveTo(cx - bit_width, y_bottom)
        path.lineTo(cx, y_bottom + bit_height)
        path.lineTo(cx + bit_width, y_bottom)
        path.closeSubpath()

        painter.fillPath(path, bit_color)
        painter.setPen(QPen(bit_color.lighter(130), 1.5))
        painter.drawPath(path)

        # نازل‌ها
        nozzle_color = QColor("#4169E1")
        for nx in [cx - 5, cx, cx + 5]:
            painter.setPen(QPen(nozzle_color, 2))
            painter.drawLine(
                int(nx), int(y_bottom),
                int(nx), int(y_bottom + 6)
            )

    # ==================== Depth Scale ====================

    def _draw_depth_scale(self, painter: QPainter):
        """رندر مقیاس عمق در سمت چپ."""
        x_scale = self.config.margin_left - 10

        # تعیین فواصل مقیاس
        total_depth = self.schematic.total_depth_m
        if total_depth is None:
            # TD absent: the ruler only spans data that actually exists.
            # This is a view extent, not a fabricated well depth.
            element_bottoms = [
                c.bottom_depth_m for c in self.schematic.casings
            ] + [
                f.bottom_depth_m for f in self.schematic.formations
            ] + [
                i.depth_m for i in self.schematic.completion
            ]
            total_depth = max(element_bottoms, default=0.0)
        if total_depth <= 500:
            interval = 50
        elif total_depth <= 1000:
            interval = 100
        elif total_depth <= 3000:
            interval = 250
        elif total_depth <= 6000:
            interval = 500
        else:
            interval = 1000

        painter.setPen(QColor(self.config.text_color))
        font = QFont(self.config.font_family, self.config.font_size - 1)
        painter.setFont(font)

        depth = 0
        while depth <= total_depth:
            y = self.depth_to_y(depth)

            # خط تیک
            tick_color = QColor(self.config.depth_line_color)
            pen = QPen(tick_color, 0.5, Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(
                self.config.margin_left - 5, int(y),
                self.config.total_width - self.config.margin_right, int(y)
            )

            # برچسب عمق
            painter.setPen(QColor(self.config.text_color))
            depth_text = f"{depth:.0f}m"
            painter.drawText(
                int(x_scale - 40), int(y + 4), depth_text
            )

            depth += interval

        # عنوان محور
        painter.save()
        painter.translate(15, self.config.total_height // 2)
        painter.rotate(-90)
        painter.setPen(QColor(self.config.text_color))
        font_title = QFont(self.config.font_family, self.config.font_size)
        font_title.setBold(True)
        painter.setFont(font_title)
        painter.drawText(-50, 0, "Depth (m MD)")
        painter.restore()

    # ==================== Grid ====================

    def _draw_grid(self, painter: QPainter):
        """رندر خطوط راهنما."""
        pen = QPen(QColor(self.config.grid_color), 0.3, Qt.DotLine)
        painter.setPen(pen)

        cx = self.get_center_x()

        # خط مرکزی
        painter.drawLine(
            int(cx), self.config.margin_top,
            int(cx), self.config.total_height - self.config.margin_bottom
        )

    # ==================== Labels ====================

    def _draw_labels(self, painter: QPainter):
        """رندر برچسب‌های عمق کیسینگ‌ها."""
        for casing in self.schematic.casings:
            cx = self.get_center_x()
            od_px = self.od_to_pixels(casing.od_inch) / 2
            y_bottom = self.depth_to_y(casing.bottom_depth_m)

            # عمق پاشنه
            painter.setPen(QColor(self.config.text_color))
            font = QFont(self.config.font_family, self.config.font_size - 1)
            painter.setFont(font)

            label_x = cx - od_px - 5
            label_text = f"{casing.bottom_depth_m:.0f}m"
            painter.drawText(
                int(label_x - 35), int(y_bottom + 4), label_text
            )

            # خط اتصال
            pen = QPen(QColor(self.config.text_color), 0.3, Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(
                int(label_x - 3), int(y_bottom),
                int(cx - od_px), int(y_bottom)
            )

    # ==================== Title ====================

    def _draw_title(self, painter: QPainter):
        """رندر عنوان شماتیک."""
        painter.setPen(QColor(self.config.text_color))
        font = QFont(
            self.config.font_family, self.config.title_font_size
        )
        font.setBold(True)
        painter.setFont(font)

        title = (
            f"Wellbore Schematic - {self.schematic.well_name}"
            if self.schematic.well_name else "Wellbore Schematic"
        )
        painter.drawText(
            self.config.margin_left, 25, title
        )

        if self.schematic.rig_name:
            font_small = QFont(self.config.font_family, self.config.font_size)
            painter.setFont(font_small)
            painter.setPen(QColor(self.config.text_color).darker(130))
            painter.drawText(
                self.config.margin_left, 42,
                f"Rig: {self.schematic.rig_name}"
            )

    # ==================== Legend ====================

    def _draw_legend(self, painter: QPainter):
        """رندر راهنمای رنگ‌ها."""
        legend_x = self.config.total_width - self.config.margin_right + 5
        legend_y = self.config.margin_top + 10

        items = [
            ("Conductor", SchematicColors.CONDUCTOR),
            ("Surface CSG", SchematicColors.SURFACE_CASING),
            ("Interm. CSG", SchematicColors.INTERMEDIATE_CASING),
            ("Prod. CSG", SchematicColors.PRODUCTION_CASING),
            ("Liner", SchematicColors.LINER),
            ("Tubing", SchematicColors.TUBING),
            ("Cement", SchematicColors.CEMENT),
            ("Packer", SchematicColors.PACKER),
            ("Perfs", SchematicColors.PERFORATION),
            ("Float Collar", SchematicColors.FLOAT_COLLAR),
            ("Float Shoe", SchematicColors.FLOAT_SHOE),
            ("Depth Label", SchematicColors.DEPTH_LABEL),
            ("Annotation", SchematicColors.ANNOTATION),
        ]

        font = QFont(self.config.font_family, self.config.font_size - 2)
        painter.setFont(font)

        for i, (label, color) in enumerate(items):
            y = legend_y + i * 18

            # مربع رنگی
            rect = QRectF(legend_x, y, 12, 10)
            painter.fillRect(rect, QColor(color))
            painter.setPen(QPen(QColor(color).darker(130), 0.5))
            painter.drawRect(rect)

            # متن
            painter.setPen(QColor(self.config.text_color))
            painter.drawText(int(legend_x + 16), int(y + 9), label)


# ==================== Auto Builder ====================

def _to_float(value):
    """Strict numeric coercion for source values.

    None stays None (missing), explicit 0 stays 0.0, numeric strings are
    parsed. Unparseable values are missing, never zero. A non-finite parse
    (``nan``/``inf`` spellings, ``1e400`` overflow) is also missing: the
    depth/size guards below test ``is None`` and sign, and a nan passes both,
    which would fabricate geometry from a meaningless number.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _size_inches(value):
    """Parse a casing size into inches.

    Accepts numbers and the string forms the importers actually store:
    ``13.375``, ``13 3/8"``, ``9-5/8"``. Unparseable/missing -> None, and a
    non-finite parse (``nan``/``inf`` spellings, ``1e400`` overflow) -> None:
    the od guard tests ``is None`` and sign, and a nan passes both, which
    would fabricate casing geometry from a meaningless number.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    text = str(value).strip().replace('"', "").replace("''", "").strip()
    if not text:
        return None
    parts = text.replace("-", " ").split()
    try:
        if len(parts) == 2 and "/" in parts[1]:
            whole = float(parts[0])
            num, den = parts[1].split("/", 1)
            den = float(den)
            if den == 0:
                return None
            number = whole + float(num) / den
            return number if math.isfinite(number) else None
        if len(parts) == 1 and "/" in parts[0]:
            num, den = parts[0].split("/", 1)
            den = float(den)
            if den == 0:
                return None
            number = float(num) / den
            return number if math.isfinite(number) else None
        return float(text) if math.isfinite(float(text)) else None
    except (TypeError, ValueError):
        return None


class SchematicAutoBuilder:
    """
    ساخت خودکار شماتیک از داده‌های دیتابیس.

    Non-fabrication contract: an engineering fact absent from the
    authoritative source stays absent (None). An explicit zero is a real
    reported value and is preserved exactly. No default casing program,
    no synthetic TD/GL/KB, no invented shoe depths, grades or cement.
    """

    def __init__(self, db_manager):
        self.db = db_manager

    def build_from_well(
        self, well_id: int, wellbore_id: Optional[int] = None
    ) -> WellboreSchematic:
        """Build a schematic for a well, optionally scoped to one wellbore.

        A well may contain more than one wellbore (an original hole plus one or
        more sidetracks). Their casing programs, penetrated formations and
        completions are physically distinct — combining them produces a
        schematic that describes no real bore.

        * ``wellbore_id is None`` → the legacy well-level view: every record for
          the well is considered. This is only meaningful for a single-bore
          well; for a multi-bore well it is an explicit, caller-chosen
          aggregate, not a silent one.
        * ``wellbore_id`` given → only records attributable to that bore are
          used. Attribution follows the ownership chain, never a column added
          for symmetry: casing by ``section.wellbore_id`` (falling back to its
          report's bore), formation and completion by ``report.wellbore_id``.
          Records with an unknown bore (legacy NULL) are excluded from a
          bore-scoped view rather than being fabricated onto it.
        """
        well = self.db.get_well_by_id(well_id)
        if not well:
            return WellboreSchematic()

        wellbore_name = ""
        if wellbore_id is not None:
            wellbore_name = self._resolve_wellbore_name(well_id, wellbore_id)

        schematic = WellboreSchematic(
            well_name=well.get("name") or "",
            rig_name=well.get("rig_name") or "",
            # Values are taken exactly as the source reports them:
            # None (absent), 0.0 (explicit zero) or the real number.
            total_depth_m=_to_float(well.get("target_depth")),
            water_depth_m=_to_float(well.get("water_depth")),
            gle_msl_m=_to_float(well.get("gle_msl")),
            kb_msl_m=_to_float(well.get("rte_msl")),
        )
        # Preserve bore identity on the schematic when scoped, without
        # fabricating one for the whole-well view.
        if wellbore_name:
            schematic.wellbore_name = wellbore_name

        scope = None
        if wellbore_id is not None:
            scope = self._bore_scope(well_id, wellbore_id)

        # کیسینگ‌ها از DB
        self._add_casings_from_db(schematic, well_id, scope)

        # سازندها از DB
        self._add_formations_from_db(schematic, well_id, scope)

        # Completion از DB
        self._add_completion_from_db(schematic, well_id, scope)

        # NOTE: no default casing program. A well without casing data
        # yields a schematic without casings — unknown stays unknown.

        return schematic

    def _resolve_wellbore_name(self, well_id, wellbore_id):
        try:
            for wb in self.db.get_wellbores_by_well(well_id):
                if wb.get("id") == wellbore_id:
                    return wb.get("name") or ""
        except Exception as e:
            logger.error(f"Error resolving wellbore name: {e}")
        return ""

    def _bore_scope(self, well_id, wellbore_id):
        """Resolve the section_ids and report_ids that belong to one bore.

        Returns a dict with ``section_ids`` and ``report_ids`` frozensets used
        to filter well-level record collections down to a single wellbore. A
        section or report whose bore is NULL (unknown) is deliberately NOT
        included — an unknown bore is never claimed by a specific one.
        """
        from core.database import Section, DailyReport
        section_ids = set()
        report_ids = set()
        session = self.db.create_session()
        try:
            section_ids = {
                sid for (sid,) in session.query(Section.id).filter(
                    Section.well_id == well_id,
                    Section.wellbore_id == wellbore_id,
                ).all()
            }
            report_ids = {
                rid for (rid,) in session.query(DailyReport.id).filter(
                    DailyReport.well_id == well_id,
                    DailyReport.wellbore_id == wellbore_id,
                ).all()
            }
        except Exception as e:
            logger.error(f"Error resolving bore scope: {e}")
        finally:
            session.close()
        return {
            "wellbore_id": wellbore_id,
            "section_ids": frozenset(section_ids),
            "report_ids": frozenset(report_ids),
        }

    def _latest_casing_for_bore(self, well_id, scope):
        """Latest casing report owned by one bore, as a dict like the reader.

        Ownership is by ``section_id`` (a section belongs to exactly one bore),
        falling back to ``report_id`` when the casing row is attributed to a
        report rather than a section. A row whose bore cannot be resolved is
        skipped — it is never claimed by this bore.
        """
        from core.database import CasingReport
        from sqlalchemy import or_
        session = self.db.create_session()
        try:
            sec_ids = scope["section_ids"]
            rep_ids = scope["report_ids"]
            if not sec_ids and not rep_ids:
                return None
            clauses = []
            if sec_ids:
                clauses.append(CasingReport.section_id.in_(sec_ids))
            if rep_ids:
                clauses.append(CasingReport.report_id.in_(rep_ids))
            report = (
                session.query(CasingReport)
                .filter(
                    CasingReport.well_id == well_id,
                    or_(*clauses),
                )
                .order_by(CasingReport.report_date.desc())
                .first()
            )
            if not report:
                return None
            return {"casing_json": report.casing_json}
        except Exception as e:
            logger.error(f"Error loading bore casing: {e}")
            return None
        finally:
            session.close()

    def _latest_formation_for_bore(self, well_id, scope):
        """Latest formation report owned by one bore, as a dict like the reader."""
        from core.database import FormationReport
        session = self.db.create_session()
        try:
            rep_ids = scope["report_ids"]
            if not rep_ids:
                return None
            report = (
                session.query(FormationReport)
                .filter(
                    FormationReport.well_id == well_id,
                    FormationReport.report_id.in_(rep_ids),
                )
                .order_by(FormationReport.updated_at.desc())
                .first()
            )
            if not report:
                return None
            return {"formations": report.formations_json or []}
        except Exception as e:
            logger.error(f"Error loading bore formation: {e}")
            return None
        finally:
            session.close()

    def _add_casings_from_db(
        self, schematic: WellboreSchematic, well_id: int, scope=None
    ):
        """اضافه کردن کیسینگ‌ها از دیتابیس."""
        try:
            if scope is not None:
                # Bore-scoped: pick the latest casing report OWNED by this bore
                # (by section, else by report). Never the well-wide latest,
                # which could belong to a different bore.
                casing_report = self._latest_casing_for_bore(well_id, scope)
            else:
                casing_report = self.db.get_casing_report(well_id=well_id)
            if not casing_report:
                return

            import json
            casing_json = casing_report.get("casing_json")
            if not casing_json:
                return

            casings_data = json.loads(casing_json) if isinstance(casing_json, str) else casing_json
            if not isinstance(casings_data, list):
                return

            # نگاشت نوع کیسینگ
            type_map = {
                "Conductor": ElementType.CONDUCTOR,
                "Surface": ElementType.SURFACE_CASING,
                "Surface Casing": ElementType.SURFACE_CASING,
                "Intermediate": ElementType.INTERMEDIATE_CASING,
                "Intermediate Casing": ElementType.INTERMEDIATE_CASING,
                "Production": ElementType.PRODUCTION_CASING,
                "Production Casing": ElementType.PRODUCTION_CASING,
                "Liner": ElementType.LINER,
            }

            for i, c in enumerate(casings_data):
                od = _size_inches(
                    c["od"] if c.get("od") is not None else c.get("size")
                )
                if od is None or od <= 0:
                    continue

                from_d = _to_float(
                    c["from"] if c.get("from") is not None else c.get("depth_in")
                )
                to_d = _to_float(
                    c["to"] if c.get("to") is not None else c.get("depth_out")
                )
                # A casing row without top or shoe depth is incomplete:
                # it is skipped, never completed with invented depths.
                if from_d is None or to_d is None:
                    continue
                if to_d < from_d:
                    continue

                ctype = str(c.get("type") or c.get("casing_type") or "").strip()

                element_type = type_map.get(ctype, ElementType.CASING)

                # Wall thickness: only what the source reports. None ->
                # unknown (rendered solid), never od*0.9.
                id_ = _to_float(c.get("id"))
                if id_ is not None and id_ <= 0:
                    id_ = None

                # Metallurgy: only what the source reports, never
                # "L-80"/"BTC" defaults.
                grade = str(c.get("grade") or "").strip()
                connection = str(
                    c.get("connection") or c.get("thread") or ""
                ).strip()

                # M205: the reported weight, or None - never 0.0.
                weight = _to_float(c.get("weight") if c.get("weight") is not None else c.get("weight_ppf"))
                if weight is not None and weight <= 0:
                    weight = None

                schematic.casings.append(CasingData(
                    name=ctype,
                    element_type=element_type,
                    od_inch=od,
                    id_inch=id_,
                    top_depth_m=from_d,
                    bottom_depth_m=to_d,
                    grade=grade,
                    connection=connection,
                    weight_ppf=weight,
                    value_source="casing report",
                    # Cement: the casing source carries no cement data,
                    # so none is drawn or persisted.
                    cement_top_m=0.0,
                    cement_bottom_m=0.0,
                    show_cement=False,
                ))

        except Exception as e:
            logger.error(f"Error loading casings: {e}")

    def _add_formations_from_db(
        self, schematic: WellboreSchematic, well_id: int, scope=None
    ):
        """اضافه کردن سازندها از دیتابیس."""
        try:
            if scope is not None:
                formation_report = self._latest_formation_for_bore(
                    well_id, scope)
            else:
                formation_report = self.db.get_formation_report(well_id)
            if not formation_report:
                return

            formations = formation_report.get("formations", [])
            if isinstance(formations, str):
                import json
                formations = json.loads(formations)

            for f in formations:
                top = _to_float(
                    f["top"] if f.get("top") is not None
                    else f["Top MD (m)"] if f.get("Top MD (m)") is not None
                    else f.get("top_md")
                )
                base = _to_float(
                    f["base"] if f.get("base") is not None
                    else f["Base MD (m)"] if f.get("Base MD (m)") is not None
                    else f.get("base_md")
                )
                # A layer without top/base depth is incomplete: skipped,
                # never completed with an invented base of 100 m.
                if top is None or base is None:
                    continue
                if base <= top:
                    continue

                # Unknown lithology stays "" — never a fabricated "Shale".
                litho = str(
                    f.get("lithology") or f.get("Lithology") or ""
                ).strip()
                color = str(f.get("color") or f.get("Color") or "").strip()
                name = str(
                    f.get("name")
                    or f.get("Formation Name")
                    or f.get("formation_name")
                    or ""
                ).strip()

                schematic.formations.append(FormationLayer(
                    name=name,
                    top_depth_m=top,
                    bottom_depth_m=base,
                    lithology=litho,
                    color=color or SchematicColors.FORMATIONS.get(litho, "#808080"),
                ))

        except Exception as e:
            logger.error(f"Error loading formations: {e}")

    def _add_completion_from_db(
        self, schematic: WellboreSchematic, well_id: int, scope=None
    ):
        """اضافه کردن Completion از دیتابیس."""
        try:
            session = self.db.create_session()
            from core.database import DownholeEquipment
            eq_query = session.query(DownholeEquipment).filter(
                DownholeEquipment.well_id == well_id
            )
            if scope is not None:
                # Bore-scoped: only equipment attributed to this bore's reports.
                # Unknown-bore (NULL report) equipment is excluded, never
                # attributed to a specific bore.
                eq_query = eq_query.filter(
                    DownholeEquipment.report_id.in_(scope["report_ids"])
                )
            eq_records = eq_query.all()
            for eq in eq_records:
                if eq.equipment_data_json:
                    items = eq.equipment_data_json if isinstance(eq.equipment_data_json, list) else [eq.equipment_data_json]
                    for it in items:
                        if isinstance(it, dict):
                            depth = _to_float(it.get("depth"))
                            if depth is None:
                                depth = _to_float(it.get("depth_m"))
                            # No install depth in the source -> the item's
                            # position is unknown; nothing is invented. An
                            # explicit surface depth of 0 m remains valid.
                            if depth is None or depth < 0:
                                continue
                            # Geometry/metadata: only what the source
                            # reports — no 4.5"/2.0m/"Tubing" defaults.
                            raw_od = it.get("od_inch")
                            od = _to_float(raw_od)
                            od_source_status = (
                                "INVALID_SOURCE"
                                if raw_od is not None and od is None else ""
                            )
                            length = _to_float(it.get("length_m"))
                            label = str(
                                it.get("name") or it.get("type") or ""
                            ).strip()
                            raw_type = str(it.get("type") or "").strip().lower().replace("-", "_").replace(" ", "_")
                            try:
                                elem_type = ElementType(raw_type)
                            except ValueError:
                                # Preserve the original source label, but do not relabel unknown equipment as tubing.
                                elem_type = ElementType.PACKER if "packer" in raw_type else ElementType.ANNOTATION
                            schematic.completion.append(
                                CompletionItem(
                                    element_type=elem_type,
                                    depth_m=depth,
                                    od_inch=od,
                                    length_m=length,
                                    label=label,
                                    color=str(it.get("color") or ""),
                                    od_source_status=od_source_status
                                )
                            )

            session.close()
        except Exception as e:
            logger.error(f"Error loading completion: {e}")
