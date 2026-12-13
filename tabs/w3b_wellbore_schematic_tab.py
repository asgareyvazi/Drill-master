# tabs/w3b_wellbore_schematic_tab.py
"""
Wellbore Schematic Tab - تب رسم حرفه‌ای شماتیک چاه
"""
import json
import logging
from typing import Optional

from PySide6.QtCore import QRect, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGraphicsScene, QGraphicsView, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtSvg import QSvgGenerator

from core import schematic_document
from core.editor_state import editor_loaded
from core.base_tab import DrillTabBase
from core.wellbore_schematic_engine import (
    WellboreSchematic, WellboreSchematicRenderer, SchematicConfig,
    SchematicAutoBuilder, CasingData, FormationLayer, CompletionItem,
    ElementType, SchematicColors,
)

logger = logging.getLogger(__name__)


class WellboreSchematicTab(DrillTabBase):
    """تب حرفه‌ای Wellbore Schematic."""

    def __init__(self, db_manager=None, parent=None):
        super().__init__("WellboreSchematicTab", db_manager, parent)
        self.schematic = WellboreSchematic()
        self.config = SchematicConfig()
        self.renderer = None
        self._is_loading = False
        # Bore scope: when a specific wellbore is selected the schematic is
        # built for that bore only; None = whole-well view. Never inferred.
        self.current_wellbore_id = getattr(
            self.sel_manager, "current_wellbore_id", None)

        self.init_ui()
        self.configure_save_tracking()

        # A wellbore selection must re-scope the schematic. The base tab only
        # tracks well/section/report, so the bore signal is wired here.
        try:
            self.selection_routes().connect(self.sel_manager.wellbore_changed, self.on_wellbore_changed)
        except Exception:  # silent-ok: selection managers without a wellbore signal (tests, legacy hosts)
            pass

    def init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ========== پنل چپ: کنترل‌ها ==========
        left_panel = self._create_left_panel()
        left_panel.setMaximumWidth(300)
        main_layout.addWidget(left_panel)

        # ========== پنل راست: Canvas ==========
        right_panel = self._create_right_panel()
        main_layout.addWidget(right_panel, 1)

    def _create_left_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet("background: #f8f9fa;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(5)

        # ===== Header =====
        header = QLabel("⚙️ Schematic Controls")
        header.setStyleSheet(
            "font-weight: bold; font-size: 13px; "
            "color: #2c3e50; padding: 5px;"
        )
        layout.addWidget(header)

        # ===== Tabs =====
        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabBar::tab { padding: 5px 8px; font-size: 10px; }
            QTabBar::tab:selected { background: #3498db; color: white; }
        """)

        # تب Auto-Generate
        tabs.addTab(self._create_auto_tab(), "🤖 Auto")
        # تب Casing
        tabs.addTab(self._create_casing_tab(), "🛢️ Casings")
        # تب Formation
        tabs.addTab(self._create_formation_tab(), "🏔️ Formations")
        # تب Completion
        tabs.addTab(self._create_completion_tab(), "✅ Completion")
        # تب Settings
        tabs.addTab(self._create_settings_tab(), "⚙️ Settings")
        # M74: validated, immutable architecture revisions of what is drawn here
        from tabs.well_architecture_panel import WellArchitecturePanel
        self.architecture_panel = WellArchitecturePanel(self)
        tabs.addTab(self.architecture_panel, "🏗️ Architecture")

        layout.addWidget(tabs, 1)

        # ===== دکمه‌های پایین =====
        btn_layout = QVBoxLayout()

        refresh_btn = QPushButton("🔄 Refresh Drawing")
        refresh_btn.setStyleSheet(
            "background: #3498db; color: white; "
            "font-weight: bold; padding: 8px; "
            "border-radius: 4px; border: none;"
        )
        refresh_btn.clicked.connect(self.refresh_drawing)

        export_btn = QPushButton("📤 Export")
        export_btn.setStyleSheet(
            "background: #27ae60; color: white; "
            "font-weight: bold; padding: 8px; "
            "border-radius: 4px; border: none;"
        )
        export_btn.clicked.connect(self.export_schematic)

        # M207: reopen the saved (versioned) schematic of this well / import an exported one (ownership-checked).
        load_btn = QPushButton("📂 Load Saved")
        load_btn.setToolTip("Reopen the latest schematic saved for the selected well")
        load_btn.clicked.connect(self._load_saved_clicked)
        import_btn = QPushButton("📥 Import JSON…")
        import_btn.setToolTip("Import an exported schematic JSON; another well's file needs confirmation")
        import_btn.clicked.connect(self._import_json_clicked)

        btn_layout.addWidget(refresh_btn)
        btn_layout.addWidget(export_btn)
        btn_layout.addWidget(load_btn)
        btn_layout.addWidget(import_btn)
        layout.addLayout(btn_layout)

        return panel

    def _create_auto_tab(self) -> QWidget:
        """تب Auto-Generate از DB."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        info = QLabel(
            "Auto-generate schematic from\nyour well data in database."
        )
        info.setStyleSheet("color: #666; font-size: 10px;")
        info.setWordWrap(True)
        layout.addWidget(info)

        auto_btn = QPushButton("🤖 Auto-Generate from DB")
        auto_btn.setStyleSheet(
            "background: #9b59b6; color: white; "
            "font-weight: bold; padding: 8px; "
            "border-radius: 4px; border: none;"
        )
        auto_btn.clicked.connect(self.auto_generate)
        layout.addWidget(auto_btn)

        # Well info manual
        g = QGroupBox("Well Parameters")
        f = QFormLayout(g)

        self.well_name_edit = QLineEdit()
        self.well_name_edit.setPlaceholderText("Well Name")
        f.addRow("Well:", self.well_name_edit)

        self.td_spin = QDoubleSpinBox()
        self.td_spin.setRange(0, 20000)
        # 0 = not set. The well's real TD is loaded on well change; a
        # pre-filled 3000 would present a fabricated depth as data.
        self.td_spin.setValue(0)
        self.td_spin.setSuffix(" m")
        f.addRow("Total Depth:", self.td_spin)

        self.tubing_od_spin = QDoubleSpinBox()
        self.tubing_od_spin.setRange(0, 20)
        self.tubing_od_spin.setValue(0)
        self.tubing_od_spin.setDecimals(3)
        self.tubing_od_spin.setSuffix("\"")
        f.addRow("Tubing OD:", self.tubing_od_spin)

        self.show_tubing_cb = QCheckBox("Show Tubing")
        self.show_tubing_cb.setChecked(True)
        f.addRow(self.show_tubing_cb)

        self.show_xmas_cb = QCheckBox("Show Xmas Tree")
        self.show_xmas_cb.setChecked(True)
        f.addRow(self.show_xmas_cb)

        self.show_wh_cb = QCheckBox("Show Wellhead")
        self.show_wh_cb.setChecked(True)
        f.addRow(self.show_wh_cb)

        layout.addWidget(g)

        apply_btn = QPushButton("✅ Apply Changes")
        apply_btn.clicked.connect(self._apply_manual_changes)
        layout.addWidget(apply_btn)

        layout.addStretch()
        return tab

    def _create_casing_tab(self) -> QWidget:
        """تب مدیریت کیسینگ‌ها."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        # جدول کیسینگ‌ها
        # M205/M206: weight ("—" = not recorded, never 0) and where the values came from.
        self.casing_table = QTableWidget(0, 7)
        self.casing_table.setHorizontalHeaderLabels([
            "Type", "OD\"", "ID\"", "Top", "Bottom", "Wt (ppf)", "Source"
        ])
        self.casing_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self.casing_table.setMaximumHeight(250)
        self.casing_table.setEditTriggers(QTableWidget.DoubleClicked)
        self.casing_table.itemChanged.connect(self._on_casing_table_changed)
        layout.addWidget(self.casing_table)

        # دکمه‌ها
        btn_layout = QHBoxLayout()

        add_types = [
            ("🟤 Conductor", ElementType.CONDUCTOR, 20.0, 18.73),
            ("🔵 Surface", ElementType.SURFACE_CASING, 13.375, 12.415),
            ("🟢 Interm.", ElementType.INTERMEDIATE_CASING, 9.625, 8.835),
            ("🟡 Prod.", ElementType.PRODUCTION_CASING, 7.0, 6.276),
            ("🟣 Liner", ElementType.LINER, 5.0, 4.276),
        ]

        # M206: these OD / ID pairs are built-in templates of unverified origin - the operator sees it.
        from core.engineering import value_provenance as vp
        combo = QComboBox()
        for name, _, _, _ in add_types:
            combo.addItem(vp.display_name(name))
        combo.setToolTip(f"Template OD / ID values: {vp.PRESET_LABEL}. Not manufacturer data - "
                         "replace them from 📚 Library… or type measured values.")
        self._casing_add_combo = combo
        self._casing_add_types = add_types
        btn_layout.addWidget(combo)

        add_btn = QPushButton("➕")
        add_btn.setFixedWidth(30)
        add_btn.clicked.connect(self._add_casing_from_combo)
        btn_layout.addWidget(add_btn)

        rem_btn = QPushButton("🗑️")
        rem_btn.setFixedWidth(30)
        rem_btn.clicked.connect(self._remove_casing)
        btn_layout.addWidget(rem_btn)

        # M184: fill the selected string from the tubular reference library (immutable snapshot).
        self.casing_lib_btn = QPushButton("📚 Library…")
        self.casing_lib_btn.setToolTip("Fill OD / ID / weight / grade of the selected string from a PUBLISHED "
                                       "tubular library item; frozen with the architecture revision")
        self.casing_lib_btn.clicked.connect(self._casing_library_clicked)
        btn_layout.addWidget(self.casing_lib_btn)
        self.casing_lib_label = QLabel("")
        self.casing_lib_label.setWordWrap(True)

        layout.addLayout(btn_layout)
        layout.addWidget(self.casing_lib_label)

        # Cement controls
        g_cement = QGroupBox("Cement Settings")
        cf = QFormLayout(g_cement)
        self.cement_top_spin = QDoubleSpinBox()
        self.cement_top_spin.setRange(0, 20000)
        self.cement_top_spin.setSuffix(" m")
        cf.addRow("Cement Top:", self.cement_top_spin)
        self.show_cement_cb = QCheckBox("Show Cement")
        self.show_cement_cb.setChecked(True)
        cf.addRow(self.show_cement_cb)
        layout.addWidget(g_cement)

        layout.addStretch()
        return tab

    def _create_formation_tab(self) -> QWidget:
        """تب مدیریت سازندها."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.formation_table = QTableWidget(0, 4)
        self.formation_table.setHorizontalHeaderLabels([
            "Name", "Top(m)", "Base(m)", "Lithology"
        ])
        self.formation_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        self.formation_table.setMaximumHeight(250)
        self.formation_table.itemChanged.connect(
            self._on_formation_table_changed
        )
        layout.addWidget(self.formation_table)

        btn_layout = QHBoxLayout()
        add_btn = QPushButton("➕ Add Formation")
        add_btn.clicked.connect(self._add_formation)
        rem_btn = QPushButton("🗑️ Remove")
        rem_btn.clicked.connect(self._remove_formation)
        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(rem_btn)
        layout.addLayout(btn_layout)

        # پیش‌تعریف‌ها
        preset_group = QGroupBox("Quick Add")
        preset_layout = QGridLayout(preset_group)
        presets = [
            ("Shale", "#808080"), ("Sandstone", "#DEB887"),
            ("Limestone", "#87CEEB"), ("Dolomite", "#DEB887"),
            ("Salt", "#F0F0F0"), ("Coal", "#2F2F2F"),
        ]
        for i, (name, color) in enumerate(presets):
            btn = QPushButton(name)
            btn.setStyleSheet(
                f"background: {color}; color: #333; "
                f"padding: 3px; border-radius: 2px; font-size: 10px;"
            )
            btn.clicked.connect(
                lambda checked, n=name, c=color: self._add_formation_preset(n, c)
            )
            preset_layout.addWidget(btn, i // 2, i % 2)
        layout.addWidget(preset_group)

        layout.addStretch()
        return tab

    def _create_completion_tab(self) -> QWidget:
        """تب Completion."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.completion_table = QTableWidget(0, 6)
        self.completion_table.setHorizontalHeaderLabels([
            "Type", "Label", "Depth (m)", "Length (m)", "OD (in)", "OD source"
        ])
        self.completion_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.completion_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.completion_table.setMaximumHeight(200)
        layout.addWidget(self.completion_table)

        # دکمه‌های اضافه کردن
        completion_items = [
            ("🔴 Packer", ElementType.PACKER),
            ("⭐ Perfs", ElementType.PERFORATIONS),
            ("🟤 Bridge Plug", ElementType.BRIDGE_PLUG),
            ("🟢 Safety Valve", ElementType.SAFETY_VALVE),
            ("🔵 Sand Screen", ElementType.SAND_SCREEN),
            ("🟠 Gas Lift Valve", ElementType.GAS_LIFT_VALVE),
            ("🔷 Float Collar", ElementType.FLOAT_COLLAR),
            ("🟣 Float Shoe", ElementType.FLOAT_SHOE),
            ("🏷 Depth Label", ElementType.DEPTH_LABEL),
            ("📝 Annotation", ElementType.ANNOTATION),
        ]

        btn_grid = QGridLayout()
        for i, (label, etype) in enumerate(completion_items):
            btn = QPushButton(label)
            btn.setObjectName(f"completion_add_{etype.value}")
            btn.setStyleSheet(
                "font-size: 10px; padding: 4px; "
                "border: 1px solid #ddd; border-radius: 3px;"
            )
            btn.clicked.connect(
                lambda checked, e=etype: self._add_completion_item(e)
            )
            btn_grid.addWidget(btn, i // 2, i % 2)

        layout.addLayout(btn_grid)

        rem_btn = QPushButton("🗑️ Remove Selected")
        rem_btn.setObjectName("completion_remove_selected")
        rem_btn.clicked.connect(self._remove_completion_item)
        layout.addWidget(rem_btn)

        layout.addStretch()
        return tab

    def _create_settings_tab(self) -> QWidget:
        """تب تنظیمات ظاهری."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QFormLayout(content)

        # Dark Mode
        self.dark_mode_cb = QCheckBox("Dark Mode")
        self.dark_mode_cb.setChecked(True)
        self.dark_mode_cb.stateChanged.connect(self.refresh_drawing)
        content_layout.addRow(self.dark_mode_cb)

        # Show options
        self.show_formations_cb = QCheckBox("Show Formations")
        self.show_formations_cb.setChecked(True)
        content_layout.addRow(self.show_formations_cb)

        self.show_cement_setting_cb = QCheckBox("Show Cement")
        self.show_cement_setting_cb.setChecked(True)
        content_layout.addRow(self.show_cement_setting_cb)

        self.show_legend_cb = QCheckBox("Show Legend")
        self.show_legend_cb.setChecked(True)
        content_layout.addRow(self.show_legend_cb)

        self.show_depth_scale_cb = QCheckBox("Show Depth Scale")
        self.show_depth_scale_cb.setChecked(True)
        content_layout.addRow(self.show_depth_scale_cb)

        self.show_labels_cb = QCheckBox("Show Labels")
        self.show_labels_cb.setChecked(True)
        content_layout.addRow(self.show_labels_cb)

        # Width & Height
        self.width_spin = QSpinBox()
        self.width_spin.setRange(400, 2000)
        self.width_spin.setValue(800)
        self.width_spin.setSingleStep(50)
        content_layout.addRow("Width:", self.width_spin)

        self.height_spin = QSpinBox()
        self.height_spin.setRange(600, 4000)
        self.height_spin.setValue(1200)
        self.height_spin.setSingleStep(100)
        content_layout.addRow("Height:", self.height_spin)

        # OD Scale
        self.od_scale_spin = QDoubleSpinBox()
        self.od_scale_spin.setRange(5, 30)
        self.od_scale_spin.setValue(15)
        self.od_scale_spin.setDecimals(1)
        content_layout.addRow("OD Scale:", self.od_scale_spin)

        # Font size
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(7, 16)
        self.font_size_spin.setValue(9)
        content_layout.addRow("Font Size:", self.font_size_spin)

        scroll.setWidget(content)
        layout.addWidget(scroll)

        apply_btn = QPushButton("✅ Apply Settings")
        apply_btn.clicked.connect(self.refresh_drawing)
        layout.addWidget(apply_btn)

        return tab

    def _create_right_panel(self) -> QWidget:
        """پنل راست شامل Canvas."""
        panel = QWidget()
        panel.setStyleSheet("background: #1e2a3a;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)

        # Toolbar کوچک بالای Canvas
        canvas_toolbar = QWidget()
        canvas_toolbar.setStyleSheet("background: #2c3e50; padding: 4px;")
        canvas_toolbar_layout = QHBoxLayout(canvas_toolbar)
        canvas_toolbar_layout.setContentsMargins(5, 3, 5, 3)

        zoom_in_btn = QPushButton("🔍+")
        zoom_in_btn.setFixedSize(30, 24)
        zoom_in_btn.clicked.connect(lambda: self._zoom(1.2))

        zoom_out_btn = QPushButton("🔍-")
        zoom_out_btn.setFixedSize(30, 24)
        zoom_out_btn.clicked.connect(lambda: self._zoom(0.8))

        fit_btn = QPushButton("⊞ Fit")
        fit_btn.setFixedWidth(50)
        fit_btn.clicked.connect(self._fit_to_view)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setStyleSheet("color: white; font-size: 11px;")

        for w in [zoom_in_btn, zoom_out_btn, fit_btn, self.zoom_label]:
            canvas_toolbar_layout.addWidget(w)
        canvas_toolbar_layout.addStretch()

        # وضعیت
        self.canvas_status = QLabel("Select a well to generate schematic")
        self.canvas_status.setStyleSheet(
            "color: #95a5a6; font-size: 10px; padding: 0 10px;"
        )
        canvas_toolbar_layout.addWidget(self.canvas_status)

        layout.addWidget(canvas_toolbar)

        # Graphics View
        self.scene = QGraphicsScene()
        self.view = WellboreGraphicsView(self.scene)
        self.view.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(self.view)

        return panel

    # ==================== Actions ====================

    def on_wellbore_changed(self, wellbore_id, wellbore_data):
        """Re-scope the schematic to the selected wellbore.

        Selecting a specific bore isolates its casing/formation/completion;
        an unknown bore keeps the current whole-well view rather than
        fabricating one.
        """
        self.current_wellbore_id = wellbore_id
        if self.current_well_id:
            self.auto_generate()
        if getattr(self, "architecture_panel", None) is not None:
            self.architecture_panel.refresh()

    def on_selection_cleared(self):
        """M83: the selected record no longer exists; show the empty state."""
        self.current_well_id = self.current_wellbore_id = None
        self.scene.clear()
        self.canvas_status.setText(self.NO_SELECTION_TEXT)
        self.td_spin.setValue(0.0)
        if getattr(self, "architecture_panel", None) is not None:
            self.architecture_panel.refresh()
        self.reset_context_view(edits=(self.well_name_edit,))

    def on_well_changed(self, well_id, well_data):
        """وقتی چاه تغییر می‌کند، شماتیک را به‌روزرسانی می‌کنیم."""
        self.current_well_id = well_id
        if getattr(self, "architecture_panel", None) is not None:
            self.architecture_panel.refresh()
        # A new well clears any prior bore scope (bore belongs to the old well).
        self.current_wellbore_id = getattr(
            self.sel_manager, "current_wellbore_id", None)
        if well_id and well_data:
            self.well_name_edit.setText(well_data.get("name", ""))
            # TD is displayed exactly as the source reports it: absent
            # stays 0 in the input (unset), explicit zero stays 0.0.
            td = well_data.get("target_depth")
            try:
                self.td_spin.setValue(float(td) if td is not None else 0.0)
            except (TypeError, ValueError):
                self.td_spin.setValue(0.0)
            # Auto-generate
            return self.auto_generate()

    @editor_loaded()
    def auto_generate(self):
        """ساخت خودکار شماتیک از DB."""
        if not self.current_well_id or not self.db:
            self.canvas_status.setText("No well selected")
            return

        self.canvas_status.setText("🔄 Generating...")
        QApplication.processEvents()

        try:
            builder = SchematicAutoBuilder(self.db)
            # Scope to the selected bore when one is active; otherwise the
            # whole-well (single-bore / explicit aggregate) view.
            self.schematic = builder.build_from_well(
                self.current_well_id, wellbore_id=self.current_wellbore_id)

            self._sync_tables_to_schematic()
            self.refresh_drawing()
            if (
                not self.schematic.casings
                and not self.schematic.formations
                and not self.schematic.completion
                and self.schematic.total_depth_m is None
            ):
                self.canvas_status.setText(
                    "⚠️ No source data available — schematic is empty "
                    "(no invented values)"
                )
            else:
                self.canvas_status.setText(
                    f"✅ Generated: "
                    f"{len(self.schematic.casings)} casings, "
                    f"{len(self.schematic.formations)} formations"
                )

        except Exception as e:
            logger.error(f"Auto-generate error: {e}")
            self.canvas_status.setText(f"❌ Error: {str(e)[:50]}")
            raise

    def _apply_manual_changes(self):
        """اعمال تغییرات دستی."""
        self.schematic.well_name = self.well_name_edit.text()
        self.schematic.total_depth_m = self.td_spin.value()
        self.schematic.tubing_od_inch = self.tubing_od_spin.value()
        self.schematic.show_tubing = self.show_tubing_cb.isChecked()
        self.schematic.show_xmas_tree = self.show_xmas_cb.isChecked()
        self.schematic.show_wellhead = self.show_wh_cb.isChecked()
        self.refresh_drawing()

    def refresh_drawing(self):
        """رندر مجدد شماتیک."""
        self.config.dark_mode = self.dark_mode_cb.isChecked()
        self.config.show_formations = self.show_formations_cb.isChecked()
        self.config.show_cement = self.show_cement_setting_cb.isChecked()
        self.config.show_legend = self.show_legend_cb.isChecked()
        self.config.show_depth_scale = self.show_depth_scale_cb.isChecked()
        self.config.show_labels = self.show_labels_cb.isChecked()
        self.config.total_width = self.width_spin.value()
        self.config.total_height = self.height_spin.value()
        self.config.od_scale = self.od_scale_spin.value()
        self.config.font_size = self.font_size_spin.value()

        if self.config.dark_mode:
            self.config.background_color = "#1e2a3a"
            self.config.text_color = "#ecf0f1"
        else:
            self.config.background_color = "#ffffff"
            self.config.text_color = "#2c3e50"

        self.view.setStyleSheet(
            f"background: {self.config.background_color}; border: none;"
        )

        painter = None
        try:
            pixmap = QPixmap(self.config.total_width, self.config.total_height)
            pixmap.fill(QColor(self.config.background_color))

            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setRenderHint(QPainter.TextAntialiasing)

            renderer = WellboreSchematicRenderer(self.schematic, self.config)
            renderer.render(painter)

        except Exception as e:
            logger.error(f"Refresh drawing error: {e}")
            self.canvas_status.setText(f"❌ Drawing error: {str(e)[:50]}")
            return

        finally:
            if painter is not None and painter.isActive():
                painter.end()

        self.scene.clear()
        self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(
            0, 0, self.config.total_width, self.config.total_height
        )

    def export_schematic(self):
        """اکسپورت شماتیک."""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Wellbore Schematic",
            f"wellbore_{self.schematic.well_name or 'schematic'}.png",
            "PNG Image (*.png);;SVG Vector (*.svg);;PDF Document (*.pdf);;Schematic JSON (*.json)"
        )
        if not filename:
            return

        try:
            if filename.endswith('.json'):
                self.export_schematic_json(filename)
            elif filename.endswith('.svg'):
                self._export_svg(filename)
            elif filename.endswith('.pdf'):
                self._export_pdf(filename)
            else:
                self._export_png(filename)

            self.show_success(f"Schematic exported: {filename}")

        except Exception as e:
            logger.error(f"Export error: {e}")
            self.show_error(f"Export failed: {str(e)}")

    def _export_png(self, filename: str):
        """اکسپورت PNG با رزولوشن بالا."""
        scale = 2.0  # High-DPI
        w = int(self.config.total_width * scale)
        h = int(self.config.total_height * scale)

        pixmap = QPixmap(w, h)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(QColor(self.config.background_color))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.scale(scale, scale)

        renderer = WellboreSchematicRenderer(self.schematic, self.config)
        renderer.render(painter)
        painter.end()

        pixmap.save(filename, "PNG")

    def _export_svg(self, filename: str):
        """اکسپورت SVG."""
        generator = QSvgGenerator()
        generator.setFileName(filename)
        generator.setSize(QSize(self.config.total_width, self.config.total_height))
        generator.setViewBox(
            QRect(0, 0, self.config.total_width, self.config.total_height)
        )
        generator.setTitle(
            f"Wellbore Schematic - {self.schematic.well_name}"
        )

        painter = QPainter(generator)
        painter.setRenderHint(QPainter.Antialiasing)

        renderer = WellboreSchematicRenderer(self.schematic, self.config)
        renderer.render(painter)
        painter.end()

    def _export_pdf(self, filename: str):
        """اکسپورت PDF."""
        from PySide6.QtPrintSupport import QPrinter

        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(filename)
        printer.setPageSize(QPrinter.A3)

        painter = QPainter(printer)
        renderer = WellboreSchematicRenderer(self.schematic, self.config)
        renderer.render(painter)
        painter.end()

    # ==================== Table Management ====================

    def _sync_tables_to_schematic(self):
        """همگام‌سازی جداول UI با شماتیک."""
        self._is_loading = True

        # Casing table
        self.casing_table.setRowCount(0)
        for c in self.schematic.casings:
            row = self.casing_table.rowCount()
            self.casing_table.insertRow(row)
            type_names = {
                ElementType.CONDUCTOR: "Conductor",
                ElementType.SURFACE_CASING: "Surface",
                ElementType.INTERMEDIATE_CASING: "Intermediate",
                ElementType.PRODUCTION_CASING: "Production",
                ElementType.LINER: "Liner",
                ElementType.CASING: "Casing",
            }
            self.casing_table.setItem(
                row, 0, QTableWidgetItem(
                    type_names.get(c.element_type, c.name)
                )
            )
            self.casing_table.setItem(
                row, 1, QTableWidgetItem(f"{c.od_inch:.3f}")
            )
            self.casing_table.setItem(
                row, 2, QTableWidgetItem(
                    f"{c.id_inch:.3f}" if c.id_inch is not None else "—"
                )
            )
            self.casing_table.setItem(
                row, 3, QTableWidgetItem(f"{c.top_depth_m:.0f}")
            )
            self.casing_table.setItem(
                row, 4, QTableWidgetItem(f"{c.bottom_depth_m:.0f}")
            )
            self.casing_table.setItem(
                row, 5, QTableWidgetItem(f"{c.weight_ppf:g}" if c.weight_ppf is not None else "—")
            )
            source = QTableWidgetItem(self.casing_source_text(c))
            source.setFlags(source.flags() & ~Qt.ItemIsEditable)
            source.setToolTip(self.casing_source_text(c, detail=True))
            self.casing_table.setItem(row, 6, source)

        # Formation table
        self.formation_table.setRowCount(0)
        for f in self.schematic.formations:
            row = self.formation_table.rowCount()
            self.formation_table.insertRow(row)
            self.formation_table.setItem(row, 0, QTableWidgetItem(f.name))
            self.formation_table.setItem(
                row, 1, QTableWidgetItem(f"{f.top_depth_m:.0f}")
            )
            self.formation_table.setItem(
                row, 2, QTableWidgetItem(f"{f.bottom_depth_m:.0f}")
            )
            self.formation_table.setItem(
                row, 3, QTableWidgetItem(f.lithology)
            )

        from core.wellbore_schematic_engine import completion_od_status

        self.completion_table.setRowCount(0)
        for item in self.schematic.completion:
            row = self.completion_table.rowCount()
            self.completion_table.insertRow(row)
            values = (item.element_type.value, item.label or "—", f"{item.depth_m:g}",
                      f"{item.length_m:g}" if item.length_m is not None else "—",
                      f"{item.od_inch:g}" if item.od_inch is not None else "—",
                      completion_od_status(item.od_inch, item.od_source_status))
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 5:
                    cell.setToolTip("Source OD is recorded only when the source status says RECORDED; "
                                    "missing OD/length is not filled from a display default.")
                self.completion_table.setItem(row, column, cell)

        self._is_loading = False

    def _on_casing_table_changed(self, item):
        """وقتی جدول کیسینگ تغییر می‌کند."""
        if self._is_loading:
            return
        self._update_casings_from_table()
        self.refresh_drawing()

    def _update_casings_from_table(self):
        """به‌روزرسانی شماتیک از جدول."""
        if len(self.schematic.casings) != self.casing_table.rowCount():
            return

        type_map = {
            "Conductor": ElementType.CONDUCTOR,
            "Surface": ElementType.SURFACE_CASING,
            "Intermediate": ElementType.INTERMEDIATE_CASING,
            "Production": ElementType.PRODUCTION_CASING,
            "Liner": ElementType.LINER,
            "Casing": ElementType.CASING,
        }

        for i, casing in enumerate(self.schematic.casings):
            try:
                type_item = self.casing_table.item(i, 0)
                od_item = self.casing_table.item(i, 1)
                id_item = self.casing_table.item(i, 2)
                top_item = self.casing_table.item(i, 3)
                bot_item = self.casing_table.item(i, 4)

                if type_item:
                    casing.element_type = type_map.get(
                        type_item.text(), casing.element_type
                    )
                if od_item:
                    casing.od_inch = float(od_item.text())
                if id_item:
                    # "—"/empty = explicitly unknown wall thickness (None);
                    # a numeric value (including 0) is a real fact.
                    id_text = id_item.text().strip()
                    if id_text in ("", "—", "-"):
                        casing.id_inch = None
                    else:
                        casing.id_inch = float(id_text)
                if top_item:
                    casing.top_depth_m = float(top_item.text())
                if bot_item:
                    casing.bottom_depth_m = float(bot_item.text())
                    casing.cement_bottom_m = float(bot_item.text())
                wt_item = self.casing_table.item(i, 5)
                if wt_item:
                    # M205: "—"/empty = weight not recorded (None); a number is a fact.
                    wt_text = wt_item.text().strip()
                    casing.weight_ppf = None if wt_text in ("", "—", "-") else float(wt_text)

            except (ValueError, IndexError):  # silent-ok: non-numeric depth cell keeps the stored casing depth
                pass
            self._refresh_casing_source(i, casing)

    def _refresh_casing_source(self, row: int, casing) -> None:
        item = self.casing_table.item(row, 6)
        if item is not None:
            item.setText(self.casing_source_text(casing))
            item.setToolTip(self.casing_source_text(casing, detail=True))

    @staticmethod
    def casing_source_text(casing, detail: bool = False) -> str:
        """M206/M221: where this row's values come from - a preset is never shown as manufacturer data."""
        from core import schematic_document as sd
        from core.engineering import reference_binding as rb
        from core.engineering import value_provenance as vp

        values = sd.casing_values(casing)
        if rb.binding_holds(casing.tubular_reference, values):
            snap = casing.tubular_reference["snapshot"]
            text = f"Library {snap.get('set_name')} v{snap.get('set_version')}"
        elif vp.preset_holds(casing.legacy_preset, {"od": casing.od_inch, "id": casing.id_inch}):
            text = vp.PRESET_LABEL
        else:
            text = casing.value_source or "user-entered"
        if not detail:
            return text
        origins = sd.casing_origins(casing)
        return text + " — " + "; ".join(f"{k}: {vp.describe(v)}" for k, v in origins.items())

    def _on_formation_table_changed(self, item):
        """وقتی جدول سازند تغییر می‌کند."""
        if self._is_loading:
            return
        self._update_formations_from_table()
        self.refresh_drawing()

    def _update_formations_from_table(self):
        """به‌روزرسانی سازندها از جدول."""
        new_formations = []
        for row in range(self.formation_table.rowCount()):
            try:
                name = self.formation_table.item(row, 0)
                top = self.formation_table.item(row, 1)
                base = self.formation_table.item(row, 2)
                litho = self.formation_table.item(row, 3)

                if name and top and base:
                    new_formations.append(FormationLayer(
                        name=name.text(),
                        top_depth_m=float(top.text()),
                        bottom_depth_m=float(base.text()),
                        lithology=litho.text().strip() if litho else "",
                        color=SchematicColors.FORMATIONS.get(
                            litho.text().strip() if litho else "", "#808080"
                        ),
                    ))
            except (ValueError, AttributeError):  # silent-ok: incomplete formation row is not drawn
                pass

        self.schematic.formations = new_formations

    def _add_casing_from_combo(self):
        """اضافه کردن کیسینگ از combo."""
        idx = self._casing_add_combo.currentIndex()
        name, etype, od, id_ = self._casing_add_types[idx]

        last_bottom = max(
            (c.bottom_depth_m for c in self.schematic.casings), default=0
        )
        # Explicit user-initiated template add: the suggested shoe is
        # clamped to TD when TD is known, otherwise unclamped. The values
        # land in an editable table before any save.
        td = self.schematic.total_depth_m
        new_bottom = (
            min(last_bottom + 500, td) if td is not None else last_bottom + 500
        )

        from core.engineering import value_provenance as vp
        new_casing = CasingData(
            name=name.split()[-1],
            element_type=etype,
            od_inch=od, id_inch=id_,
            top_depth_m=0, bottom_depth_m=new_bottom,
            cement_top_m=max(0, new_bottom - 300),
            cement_bottom_m=new_bottom,
            show_cement=True,
            # M206: the template values carry their (unverified) origin until edited or replaced from the library.
            legacy_preset=vp.preset_record("w3b_casing_templates", name, {"od": od, "id": id_}),
            value_source="typed (template edited)",
        )
        self.schematic.casings.append(new_casing)
        self._sync_tables_to_schematic()
        self.refresh_drawing()

    def apply_library_to_casing(self, row: int, snapshot) -> bool:
        """M184: set the string's OD / ID / weight / grade from a library snapshot; unavailable stays unknown."""
        from core.engineering import reference_binding as rb

        if not 0 <= row < len(self.schematic.casings):
            self.casing_lib_label.setText("Select a casing row first.")
            return False
        try:
            binding = rb.make_binding(snapshot, rb.ARCHITECTURE_FIELDS)
        except rb.BindingError as exc:
            self.casing_lib_label.setText(f"Library item NOT USED — {exc}")
            return False
        values = rb.bound_values(binding)
        if "od_in" not in values:
            self.casing_lib_label.setText("Library item NOT USED — it has no nominal OD; the string needs one.")
            return False
        casing = self.schematic.casings[row]
        casing.od_inch = float(values["od_in"])
        casing.id_inch = float(values["id_in"]) if "id_in" in values else None       # unknown, never derived
        # M205: a weight the library does not give stays None (not recorded) - never 0.0.
        casing.weight_ppf = float(values["weight_ppf"]) if values.get("weight_ppf") is not None else None
        casing.grade = str(values.get("grade") or "")
        casing.tubular_reference = binding
        casing.legacy_preset = None               # M206: the library replaces the template; the snapshot keeps it
        casing.value_source = "tubular library"
        self._sync_tables_to_schematic()
        self.refresh_drawing()
        snap = binding["snapshot"]
        missing = ", ".join(binding["unavailable"])
        self.casing_lib_label.setText(
            f"{casing.name}: {snap['spec'].get('designation')} from {snap['set_name']} v{snap['set_version']}"
            + (f"; unavailable: {missing}" if missing else "") + ". Freeze a revision to keep it.")
        return True

    def _casing_library_clicked(self, _checked=False):
        from core.engineering import reference_binding as rb
        from core.wellbore_schematic_engine import ElementType
        from dialogs.tubular_reference_dialog import TubularReferenceDialog

        row = self.casing_table.currentRow()
        if not 0 <= row < len(self.schematic.casings) or not self.db:
            self.casing_lib_label.setText("Select a casing row (and open a database) first.")
            return
        kind = "liner" if self.schematic.casings[row].element_type == ElementType.LINER else "casing"
        dialog = TubularReferenceDialog(self.db, self, component_type=rb.STRING_KIND_TO_COMPONENT[kind])
        try:
            if dialog.exec() and dialog.selected_snapshot:
                self.apply_library_to_casing(row, dialog.selected_snapshot)
        finally:
            dialog.deleteLater()

    def _remove_casing(self):
        """حذف کیسینگ انتخاب‌شده."""
        row = self.casing_table.currentRow()
        if 0 <= row < len(self.schematic.casings):
            self.schematic.casings.pop(row)
            self._sync_tables_to_schematic()
            self.refresh_drawing()

    def _add_formation(self):
        """اضافه کردن سازند جدید."""
        last_base = max(
            (f.bottom_depth_m for f in self.schematic.formations), default=0
        )
        new_formation = FormationLayer(
            name=f"Formation {len(self.schematic.formations) + 1}",
            top_depth_m=last_base,
            bottom_depth_m=last_base + 200,
            lithology="Shale",
            color="#808080",
        )
        self.schematic.formations.append(new_formation)
        self._sync_tables_to_schematic()
        self.refresh_drawing()

    def _add_formation_preset(self, lithology: str, color: str):
        """اضافه کردن سازند از preset."""
        last_base = max(
            (f.bottom_depth_m for f in self.schematic.formations), default=0
        )
        self.schematic.formations.append(FormationLayer(
            name=lithology,
            top_depth_m=last_base,
            bottom_depth_m=last_base + 200,
            lithology=lithology,
            color=color,
        ))
        self._sync_tables_to_schematic()
        self.refresh_drawing()

    def _remove_formation(self):
        """حذف سازند."""
        row = self.formation_table.currentRow()
        if 0 <= row < len(self.schematic.formations):
            self.schematic.formations.pop(row)
            self._sync_tables_to_schematic()
            self.refresh_drawing()

    def _add_completion_item(self, etype: ElementType):
        """اضافه کردن المنت Completion."""
        # Dialog depth bound: TD when known, else the model's maximum
        # input range (a bound, not a value).
        max_depth = self.schematic.total_depth_m
        if max_depth is None or max_depth <= 0:
            max_depth = 20000.0
        dlg = CompletionItemDialog(etype, max_depth, self)
        if dlg.exec():
            item = dlg.get_item()
            if item:
                self.schematic.completion.append(item)
                self._sync_tables_to_schematic()
                self.refresh_drawing()

    def _remove_completion_item(self):
        """حذف المنت Completion."""
        row = self.completion_table.currentRow()
        if 0 <= row < len(self.schematic.completion):
            self.schematic.completion.pop(row)
            self._sync_tables_to_schematic()
            self.refresh_drawing()

    # ==================== Zoom ====================

    def _zoom(self, factor: float):
        self.view.scale(factor, factor)
        current_scale = self.view.transform().m11()
        self.zoom_label.setText(f"{current_scale * 100:.0f}%")

    def _fit_to_view(self):
        self.view.fitInView(
            self.scene.sceneRect(), Qt.KeepAspectRatio
        )
        current_scale = self.view.transform().m11()
        self.zoom_label.setText(f"{current_scale * 100:.0f}%")

    def save_data(self) -> bool:
        """ذخیره شماتیک در DB."""
        if not self.current_well_id or not self.db:
            return False

        try:
            schematic_data = {
                "well_id": self.current_well_id,
                "report_date": __import__('datetime').date.today(),
                "schematic_name": f"Schematic_{self.schematic.well_name}",
                # M207: versioned document - missing values stay null, bindings / presets / origins kept.
                "elements_json": schematic_document.dumps(
                    self.schematic, well_id=self.current_well_id,
                    wellbore_id=getattr(self, "current_wellbore_id", None)),
            }
            result = self.db.save_wellbore_schematic(schematic_data)
            if result:
                self.show_success("Schematic saved")
                return True
        except Exception as e:
            logger.error(f"Save schematic error: {e}")
            self.show_error(f"Save failed: {str(e)}")
        return False

    # ---------------------------------------------------------------- M207 versioned schematic documents
    def _apply_document(self, text_or_data, *, stored_well_id=None, accept_foreign=False, origin="") -> bool:
        try:
            schematic, report = schematic_document.loads(
                text_or_data, expected_well_id=self.current_well_id, stored_well_id=stored_well_id,
                accept_foreign=accept_foreign)
        except schematic_document.SchematicDocumentError as exc:
            self.canvas_status.setText(f"⛔ Not loaded — {exc}")
            return False
        self.schematic = schematic
        self._sync_tables_to_schematic()
        self.refresh_drawing()
        notes = []
        if report["legacy"]:
            notes.append("legacy format: weight / grade not stored (unknown)")
        if report["foreign"]:
            notes.append(f"imported from well id {report['owner_well_id']} after confirmation")
        if report["dropped_bindings"]:
            notes.append("library reference dropped (snapshot altered): " + ", ".join(report["dropped_bindings"]))
        missing = [m for m in report["missing"] if "weight_ppf" in m or "skipped" in m or "completion" in m]
        if missing:
            notes.append(f"{len(missing)} value(s) not recorded")
        self.last_document_report = report
        self.canvas_status.setText(f"✅ Loaded {origin}" + (" — " + "; ".join(notes) if notes else ""))
        return True

    def load_saved_schematic(self) -> bool:
        """The latest schematic saved for the selected well (refuses another well's document)."""
        if not self.current_well_id or not self.db:
            self.canvas_status.setText("No well selected")
            return False
        row = self.db.get_wellbore_schematic(well_id=self.current_well_id)
        if not row or not row.get("elements_json"):
            self.canvas_status.setText("No saved schematic for this well.")
            return False
        return self._apply_document(row["elements_json"], stored_well_id=row.get("well_id"),
                                    origin=f"saved schematic of {row.get('report_date')}")

    def export_schematic_json(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(schematic_document.dumps(self.schematic, well_id=self.current_well_id,
                                                  wellbore_id=getattr(self, "current_wellbore_id", None)))

    def import_schematic_json(self, path: str, *, confirm_foreign=None) -> bool:
        """Import an exported document. Another well's document needs ``confirm_foreign(owner) -> bool``."""
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        try:
            return self._apply_document(text, origin=path) if self._import_owner_ok(text) else \
                self._import_foreign(text, path, confirm_foreign)
        except schematic_document.SchematicDocumentError as exc:
            self.canvas_status.setText(f"⛔ Not loaded — {exc}")
            return False

    def _import_owner_ok(self, text) -> bool:
        try:
            schematic_document.loads(text, expected_well_id=self.current_well_id)
        except schematic_document.SchematicOwnershipError:  # silent-ok: foreign owner -> confirmation path
            return False
        return True

    def _import_foreign(self, text, path, confirm_foreign) -> bool:
        owner = (json.loads(text) or {}).get("well_id")
        if confirm_foreign is None:
            confirm_foreign = self._ask_foreign_import
        if not confirm_foreign(owner):
            self.canvas_status.setText(f"⛔ Not loaded — the file belongs to well id {owner}.")
            return False
        return self._apply_document(text, accept_foreign=True, origin=path)

    def _ask_foreign_import(self, owner) -> bool:
        from PySide6.QtWidgets import QMessageBox
        return QMessageBox.question(
            self, "Schematic of another well",
            f"This file belongs to well id {owner}, not to the selected well. Import it into the selected well "
            "anyway?") == QMessageBox.Yes

    def _load_saved_clicked(self, _checked=False):
        self.load_saved_schematic()

    def _import_json_clicked(self, _checked=False):
        path, _ = QFileDialog.getOpenFileName(self, "Import schematic JSON", "", "Schematic JSON (*.json)")
        if path:
            self.import_schematic_json(path)

    def refresh(self):
        if self.current_well_id:
            QTimer.singleShot(200, self.auto_generate)


# ==================== Graphics View با Zoom/Pan ====================

class WellboreGraphicsView(QGraphicsView):
    """
    Graphics View با قابلیت Zoom و Pan.
    """

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._zoom_factor = 1.0

    def wheelEvent(self, event):
        """Zoom با mouse wheel."""
        if event.modifiers() == Qt.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 0.87
            self.scale(factor, factor)
            self._zoom_factor *= factor
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        """Keyboard shortcuts."""
        if event.key() == Qt.Key_Plus and event.modifiers() == Qt.ControlModifier:
            self.scale(1.2, 1.2)
        elif event.key() == Qt.Key_Minus and event.modifiers() == Qt.ControlModifier:
            self.scale(0.8, 0.8)
        elif event.key() == Qt.Key_0 and event.modifiers() == Qt.ControlModifier:
            self.resetTransform()
        else:
            super().keyPressEvent(event)


# ==================== Completion Item Dialog ====================

class CompletionItemDialog(QDialog):
    """دیالوگ اضافه کردن المنت Completion."""

    def __init__(self, etype: ElementType, max_depth: float, parent=None):
        super().__init__(parent)
        self.etype = etype
        self.max_depth = max_depth
        self._item = None

        self.setWindowTitle(f"Add {etype.value.replace('_', ' ').title()}")
        self.setFixedSize(330, 260)
        self._init_ui()

    def _init_ui(self):
        layout = QFormLayout(self)
        self._label_required = self.etype in (ElementType.DEPTH_LABEL, ElementType.ANNOTATION)

        layout.addRow(QLabel(f"Type: {self.etype.value.replace('_', ' ').title()}"))

        self.depth_spin = QDoubleSpinBox()
        self.depth_spin.setObjectName("completion_depth")
        self.depth_spin.setDecimals(3)
        self.depth_spin.setRange(-0.001, self.max_depth)
        self.depth_spin.setSpecialValueText("Enter depth")
        self.depth_spin.setValue(-0.001)  # UI-only sentinel; never persisted as a depth
        self.depth_spin.setSuffix(" m")
        layout.addRow("Depth:", self.depth_spin)

        self.od_spin = QDoubleSpinBox()
        self.od_spin.setObjectName("completion_od")
        self.od_spin.setRange(0, 20)
        self.od_spin.setSpecialValueText("Not recorded")
        self.od_spin.setToolTip(
            "Optional source OD. Leave as Not recorded when it is not known; "
            "the schematic will mark the symbol not to scale."
        )
        self.od_spin.setValue(0)
        self.od_spin.setDecimals(3)
        self.od_spin.setSuffix("\"")
        layout.addRow("OD:", self.od_spin)
        self._od_label = layout.labelForField(self.od_spin)

        self.length_spin = QDoubleSpinBox()
        self.length_spin.setObjectName("completion_length")
        self.length_spin.setRange(0, 500)
        self.length_spin.setDecimals(2)
        self.length_spin.setSpecialValueText("Not recorded")
        self.length_spin.setValue(0)
        self.length_spin.setToolTip("Optional recorded length; zero means not recorded, not a zero-length tool.")
        self.length_spin.setSuffix(" m")
        layout.addRow("Length:", self.length_spin)
        self._length_label = layout.labelForField(self.length_spin)

        self.label_edit = QLineEdit()
        self.label_edit.setObjectName("completion_label")
        self.label_edit.setPlaceholderText("Text to display at this depth" if self._label_required else "Optional label")
        layout.addRow("Label:", self.label_edit)
        self.validation_label = QLabel("")
        self.validation_label.setStyleSheet("color: #b03a2e;")
        layout.addRow(self.validation_label)

        if self._label_required:
            self.od_spin.hide()
            self.length_spin.hide()
            if self._od_label is not None:
                self._od_label.hide()
            if self._length_label is not None:
                self._length_label.hide()
            self.label_edit.setToolTip("Required display text for this standalone depth annotation.")

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _on_ok(self):
        depth = self.depth_spin.value()
        if depth < 0:
            self.validation_label.setText("Enter a recorded depth (0 m is valid when intentional).")
            self.depth_spin.setFocus()
            return
        label = self.label_edit.text().strip()
        if self._label_required and not label:
            self.validation_label.setText("Enter the text to display.")
            self.label_edit.setFocus()
            return
        self._item = CompletionItem(
            element_type=self.etype,
            depth_m=depth,
            od_inch=(self.od_spin.value() if self.od_spin.value() > 0 else None),
            length_m=(self.length_spin.value() if self.length_spin.value() > 0 else None),
            label=label,
        )
        self.accept()

    def get_item(self) -> Optional[CompletionItem]:
        return self._item