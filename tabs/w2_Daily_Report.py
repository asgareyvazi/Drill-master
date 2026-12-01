"""
Daily Report Tab - گزارش روزانه با استفاده از توابع مرکزی (بازنویسی کامل)
"""

import logging
from datetime import date, time, timedelta
import os
from PySide6.QtCore import QDate, QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog

from PySide6.QtGui import QTextOption

from core.editor_state import editor_loaded, editor_saved
from core.editor_bindings import exclude_from_editor_snapshot
from core.base_tab import DrillTabBase
from core.permissions import require_permission, permissions
from core.text_utils import fmt_num


from core.managers import (
    AutoSaveManager,
    ExportManager,
)
from core.database import DatabaseManager, Well, DailyReport, TimeLog24H, TimeLogMorning


logger = logging.getLogger(__name__)

from core.time_utils import TimeLineEdit, DrillTime
from core.combo_identity import DEFAULT_ACTIVITY_CATALOG

class DailyReportWidget(DrillTabBase):
    """تب گزارش روزانه با استفاده از توابع مرکزی"""

    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__("DailyReportWidget", db_manager, parent)
        self.db_manager = db_manager
        self.db = db_manager
        self.parent_window = parent
        self.status_manager.register_widget("DailyReport", self)
        
        # متغیرهای حالت
        self.current_well = None
        self.current_section = None
        self.current_report = None 
        self.current_report_id = None
        self.current_section_id = None
        self.current_daily_report_id = None
        self.current_tab_data = {}
        
        
        self.export_manager = ExportManager(self)
        
        # دیکشنری کدهای فعالیت (کامل و بدون تغییر)
        self.main_codes_dict = {
            "Rig Up/ Tear Down / Move ": [
                "Rig Moving/Positioning",
                "Rig Up",
                "Rig Down",
                "Tear Out",
                "Rig Skid",
            ],
            "Drilling ": [
                "Vertical Drilling",
                "Directional Drilling (Rotating)",
                "Directional Drilling (Sliding)",
            ],
            "Reaming": [
                "Reaming / Back Reaming",
                "Wash Down",
                "Under reaming/ Hole Opening/ Hole Enlargement",
                "Drill Out Cement/ Shoe track",
            ],
            "Coring": [
                "Trip in for Coring",
                "Trip out for Coring",
                "Coring Operation",
                "Core Recovery",
            ],
            "Circulate & Condition": [
                "Hole displacement",
                "Circulate/ Condition Mud",
                "Coiled Tubing Ops.",
                "Loss control",
            ],
            "Trips": [
                "R/U & R/D Pipe Handling Equip.",
                "PU/LD BHA",
                "Pick up Drill Pipe",
                "Lay Down Drill Pipe",
                "Run in Hole",
                "Pull Out Of Hole",
                "POOH with Pumping",
                "Wiper/ Condition Trip",
                "Wear Bushing",
            ],
            "Service/ Maintain Rig": ["Rig Lubricate"],
            "Repair Rig": [
                "Circulating System",
                "Power System",
                "Hoisting System",
                "Rotating System",
                "Well Control System",
                "Other",
            ],
            "Replacing Drill Line": ["Slip & Cut of Drill Line"],
            "Deviation Survey": ["Performing Survey Operation"],
            "Logging": [
                "R/U & R/D Logging Equip.",
                "Wire line logging",
                "TLC Logging",
                "CT Logging",
            ],
            "Run Casing/ Liner": [
                "R/U & R/D Handling Equip.",
                "CSG Running",
                "Pulling Casing",
                "CSG/Liner Integrity Test",
                "Liner Running",
                "Liner Tie back Operation",
                "Pull out Liner hanger setting tools and L/D",
                "Other Related Casing/Liner Activities",
                "Nipple up/down Wellhead",
            ],
            "Cementing": [
                "Casing/ Liner Cementing",
                "Plug Back",
                "Squeeze CMT",
                "Balance Plug",
                "Other",
            ],
            "Wait on Cement": ["for Casing/ Liner", "for Cement plug", "Other"],
            "Rig Up/Down BOP": ["Nipple up/down BOP", "Test BOP", "Pressure Test BOPs"],
            "Drill Stem Test": ["Conventional DST", "Full Bore DST", "Dry test"],
            "Fishing": [
                "Fishing Job",
                "Milling",
                "Coiled Tubing Ops.",
                "Work on Stuck",
            ],
            "Specialized Directional Work": [
                "RIH/ POOH Side-Track equip.",
                "Side-Tracking in Open Hole",
                "Side-Tracking in Cased Hole",
                "Other",
            ],
            "Operation Status (Waiting)": [
                "Waiting on Client",
                "Waiting on Operator Company",
                "Waiting on Rig Contractor",
                "Waiting on Service companies",
                "Waiting on Weather",
                "Waiting on Logistics/ Fuel",
            ],
            "Safety": ["Pre Job Safety Meeting (PJSM)", "Drills", "Other"],
            "Perforating": ["Wire line Perforation", "TCP Perforatin", "CT Perforatin"],
            "Completion/XMT": [
                "Completion Trips",
                "Completion Test",
                "Fluid displacement",
                "Slick line jobs",
                "Coiled Tubing Ops.",
                "Nipple up/down XMT",
                "XMT Test",
            ],
            "Treating": ["Acidizing", "N2 Lifting", "Coiled Tubing Ops."],
            "Swabbing": ["Swabbing"],
            "Surface Testing": ["Surface Testing", "Clean Up"],
            "Well Control": [
                "Kill the well",
                "Take S.C.R",
                "FIT/ LOT",
                "Flow Check",
                "Strip In / Out",
                "Coiled Tubing Ops.",
            ],
            "Other": ["Other"],
            "Subsea Operation": ["Run/ Retrieve Riser Equip.", "Subsea Installation"],
        }
        
        from core.npt_catalog import NPT_CODES
        self.NPT_CODES = NPT_CODES
        
        self.init_ui()
        self.setup_connections()
        self.setup_managers()
        self.configure_save_tracking()
  
    # -------- رابط کاربری (بدون تغییر) --------
    def init_ui(self):
        """راه‌اندازی رابط کاربری (بدون کامبوهای شرکت، پروژه، چاه و سکشن)"""
        main_layout = QVBoxLayout()
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)

        # ========== Header Section ==========
        header_group = QGroupBox("📋 Report Header")
        header_layout = QGridLayout()
        header_layout.setSpacing(10)

        # ردیف 0 - Report Date و Report Number
        header_layout.addWidget(QLabel("📅 Report Date:"), 0, 0)
        self.report_date = QDateEdit()
        self.report_date.setDate(QDate.currentDate())
        self.report_date.setCalendarPopup(True)
        self.report_date.setDisplayFormat("yyyy-MM-dd")
        header_layout.addWidget(self.report_date, 0, 1)

        header_layout.addWidget(QLabel("🔢 Report No.:"), 0, 2)
        self.report_number = QSpinBox()
        self.report_number.setRange(1, 9999)
        self.report_number.setValue(1)
        self.report_number.setReadOnly(True)
        self.report_number.setStyleSheet("QSpinBox { background-color: #f0f0f0; color: #555; }")
        header_layout.addWidget(self.report_number, 0, 3)

        # ردیف 1 - Rig Day و Status
        header_layout.addWidget(QLabel("🔢 Rig Day:"), 1, 0)
        self.rig_day = QSpinBox()
        self.rig_day.setRange(1, 365)
        self.rig_day.setValue(1)
        self.rig_day.setReadOnly(True)
        self.rig_day.setStyleSheet("QSpinBox { background-color: #f0f0f0; color: #555; }")
        header_layout.addWidget(self.rig_day, 1, 1)

        header_layout.addWidget(QLabel("📊 Status:"), 1, 2)
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Draft", "Submitted", "Under Review", "Rejected", "Approved", "Final"])
        # Status is workflow-controlled: it is set by Submit/Approve/Reject
        # actions, never by casually picking a value here. Display-only.
        self.status_combo.setEnabled(False)
        self.status_combo.setToolTip("Status is controlled by the workflow actions (Submit / Approve / Reject).")
        header_layout.addWidget(self.status_combo, 1, 3)

        # ردیف 2 - Depth measurements
        header_layout.addWidget(QLabel("📏 Depth @ 00:00 (m):"), 2, 0)
        self.depth_0000 = QDoubleSpinBox()
        self.depth_0000.setRange(-1, 20000)
        self.depth_0000.setSpecialValueText("Not recorded")
        self.depth_0000.setValue(-1)
        self.depth_0000.setDecimals(2)
        self.depth_0000.setSuffix(" m")
        header_layout.addWidget(self.depth_0000, 2, 1)

        header_layout.addWidget(QLabel("📏 Depth @ 06:00 (m):"), 2, 2)
        self.depth_0600 = QDoubleSpinBox()
        self.depth_0600.setRange(-1, 20000)
        self.depth_0600.setSpecialValueText("Not recorded")
        self.depth_0600.setValue(-1)
        self.depth_0600.setDecimals(2)
        self.depth_0600.setSuffix(" m")
        header_layout.addWidget(self.depth_0600, 2, 3)

        # ردیف 3 - Depth at 24:00
        header_layout.addWidget(QLabel("📏 Depth @ 24:00 (m):"), 3, 0)
        self.depth_2400 = QDoubleSpinBox()
        self.depth_2400.setRange(-1, 20000)
        self.depth_2400.setSpecialValueText("Not recorded")
        self.depth_2400.setValue(-1)
        self.depth_2400.setDecimals(2)
        self.depth_2400.setSuffix(" m")
        header_layout.addWidget(self.depth_2400, 3, 1)

        # Distinct DDR Remark MW (PCF), not the Mud Properties sample MW.
        header_layout.addWidget(QLabel("🧪 DDR Header MW (PCF):"), 3, 2)
        self.mw_pcf = QDoubleSpinBox()
        self.mw_pcf.setRange(-1, 187.01298639122953)
        self.mw_pcf.setSpecialValueText("Not recorded")
        self.mw_pcf.setToolTip("DDR header remark measurement; distinct from W3 Mud Properties MW.")
        self.mw_pcf.setValue(-1)
        self.mw_pcf.setDecimals(1)
        self.mw_pcf.setSuffix(" pcf")
        header_layout.addWidget(self.mw_pcf, 3, 3)

        header_group.setLayout(header_layout)
        main_layout.addWidget(header_group)
        
        # ========== Time Log Tabs ==========
        self.time_log_tabs = QTabWidget()

        # 24 Hours Tab
        self.time_24_tab = QWidget()
        self.time_24_layout = QVBoxLayout(self.time_24_tab)
        self.time_24_layout.setContentsMargins(5, 5, 5, 5)
        self.time_24_layout.setSpacing(10)

        title_24_label = QLabel("<h3>🕒 Rig Activity in Last 24 Hours</h3>")
        title_24_label.setFixedHeight(40)
        title_24_label.setAlignment(Qt.AlignCenter)
        self.time_24_layout.addWidget(title_24_label)

        self.time_24_table = QTableWidget(0, 9)
        self.setup_time_log_table(self.time_24_table)
        self.time_24_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.time_24_table.setMinimumHeight(400)
        self.time_24_table.horizontalHeader().setStretchLastSection(True)
        self.time_24_table.verticalHeader().setDefaultSectionSize(30)
        self.time_24_layout.addWidget(self.time_24_table, 1)

        btn_24_layout = QHBoxLayout()
        add_24_btn = QPushButton("➕ Add Row")
        remove_24_btn = QPushButton("➖ Remove Row")
        export_24_btn = QPushButton("📤 Export")

        add_24_btn.clicked.connect(lambda: self.add_time_log_row(self.time_24_table))
        remove_24_btn.clicked.connect(lambda: self.remove_time_log_row(self.time_24_table))
        export_24_btn.clicked.connect(lambda: self.export_manager.export_table_with_dialog(
            self.time_24_table, "24h_time_log"
        ))

        btn_24_layout.addWidget(add_24_btn)
        btn_24_layout.addWidget(remove_24_btn)
        self._add_row_move_buttons(btn_24_layout, self.time_24_table)
        btn_24_layout.addWidget(export_24_btn)
        btn_24_layout.addStretch()

        self.time_24_layout.addLayout(btn_24_layout)

        add_24_dialog_btn = QPushButton("📝 Add Activity")
        add_24_dialog_btn.setStyleSheet(
            "background: #9b59b6; color: white; padding: 4px 10px; "
            "border-radius: 3px; border: none; font-weight: bold;"
        )
        add_24_dialog_btn.setToolTip("Add activity with professional dialog")
        add_24_dialog_btn.clicked.connect(lambda: self._add_activity_dialog(self.time_24_table))
        btn_24_layout.addWidget(add_24_dialog_btn)



        # Morning Tour Tab
        self.morning_tab = QWidget()
        self.morning_layout = QVBoxLayout(self.morning_tab)

        morning_title = QLabel("<h3>☀️ Rig Activity in Morning Tour</h3>")
        morning_title.setAlignment(Qt.AlignCenter)
        self.morning_layout.addWidget(morning_title)

        self.morning_table = QTableWidget(0, 9)
        self.setup_time_log_table(self.morning_table)
        self.morning_layout.addWidget(self.morning_table)

        btn_morning_layout = QHBoxLayout()
        add_morning_btn = QPushButton("➕ Add Row")
        remove_morning_btn = QPushButton("➖ Remove Row")

        export_morning_btn = QPushButton("📤 Export")

        add_morning_btn.clicked.connect(lambda: self.add_time_log_row(self.morning_table))
        remove_morning_btn.clicked.connect(lambda: self.remove_time_log_row(self.morning_table))
        export_morning_btn.clicked.connect(lambda: self.export_manager.export_table_with_dialog(
            self.morning_table, "morning_time_log"
        ))

        btn_morning_layout.addWidget(add_morning_btn)
        btn_morning_layout.addWidget(remove_morning_btn)
        self._add_row_move_buttons(btn_morning_layout, self.morning_table)
        btn_morning_layout.addWidget(export_morning_btn)
        btn_morning_layout.addStretch()

        self.morning_layout.addLayout(btn_morning_layout)
        
        add_morning_dialog_btn = QPushButton("📝 Add Activity")
        add_morning_dialog_btn.setStyleSheet(
            "background: #9b59b6; color: white; padding: 4px 10px; "
            "border-radius: 3px; border: none; font-weight: bold;"
        )
        add_morning_dialog_btn.clicked.connect(lambda: self._add_activity_dialog(self.morning_table))
        btn_morning_layout.addWidget(add_morning_dialog_btn)

        self.time_log_tabs.addTab(self.time_24_tab, "🕒 24 Hours")
        self.time_log_tabs.addTab(self.morning_tab, "☀️ Morning Tour")

        main_layout.addWidget(self.time_log_tabs)
        
        # ========== Summary Section ==========
        summary_group = QGroupBox("📝 Daily Summary")
        summary_layout = QVBoxLayout()
        
        self.summary_text = QTextEdit()
        self.summary_text.setMaximumHeight(150)
        self.summary_text.setWordWrapMode(QTextOption.WordWrap)
        self.summary_text.setLineWrapMode(QTextEdit.WidgetWidth)
        self.summary_text.setPlaceholderText("Enter daily activities summary, observations, notes...")
        summary_layout.addWidget(self.summary_text)
        
        self.char_counter = QLabel("0/2000 characters")
        self.char_counter.setAlignment(Qt.AlignRight)
        self.char_counter.setStyleSheet("color: #7f8c8d; font-size: 10px;")
        summary_layout.addWidget(self.char_counter)
        
        self.summary_text.textChanged.connect(self.update_char_counter)
        
        summary_group.setLayout(summary_layout)
        main_layout.addWidget(summary_group)

        # M54: report timeline of the selected well (double-click opens a report).
        self._build_report_timeline(main_layout)

        # ========== Action Buttons ==========
        button_layout = QHBoxLayout()
        
        self.create_report_btn = QPushButton("📅 Create Daily Report")
        self.create_report_btn.setStyleSheet("""
            QPushButton {
                background-color: #9b59b6;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #8e44ad;
            }
        """)
        self.create_report_btn.clicked.connect(self.create_daily_report_for_current_section)
        self.create_report_btn.setEnabled(False)
        button_layout.addWidget(self.create_report_btn)
        # M52: step through the well's reports in date order without the report dialog.
        self.prev_report_btn = QPushButton("◀ Previous report")
        self.next_report_btn = QPushButton("Next report ▶")
        self.prev_report_btn.setToolTip("Open the previous daily report of this well (by date, then number)")
        self.next_report_btn.setToolTip("Open the next daily report of this well (by date, then number)")
        self.prev_report_btn.clicked.connect(lambda: self.navigate_report(-1))
        self.next_report_btn.clicked.connect(lambda: self.navigate_report(1))
        button_layout.addWidget(self.prev_report_btn)
        button_layout.addWidget(self.next_report_btn)
    
        self.save_btn = QPushButton("💾 Save Report")
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #229954;
            }
        """)
        self.save_btn.clicked.connect(self.save_report)
        
        self.load_btn = QPushButton("📂 Load Report")
        self.load_btn.clicked.connect(self.load_report_dialog)
        
        self.new_btn = QPushButton("🆕 New Report")
        self.new_btn.clicked.connect(self.new_report)
        # M54: duplicate the open report into an UNSAVED draft after a review dialog.
        self.duplicate_btn = QPushButton("⧉ Duplicate…")
        self.duplicate_btn.setToolTip(
            "Prepare an unsaved draft for the next day from this report; review it, then Save Report."
        )
        self.duplicate_btn.clicked.connect(lambda: self.duplicate_report_for_review())
        # M217: state of every section of the open report (carried / confirmed / imported / ...).
        self.day_states_btn = QPushButton("🗂 Day states…")
        self.day_states_btn.setObjectName("day_states_btn")
        self.day_states_btn.clicked.connect(lambda: self.show_day_states())
        # M272: what an empty / zero header number means (unknown, N/A, not reported, zero, calculated).
        self.value_states_btn = QPushButton("🔢 Value states…")
        self.value_states_btn.setObjectName("value_states_btn")
        self.value_states_btn.clicked.connect(self._value_states_clicked)    # bound method (D74: no closure)
        # M314: recorded vs recomputed bit hydraulics of the open report (SCREENING, read-only on the report).
        self.hydraulics_check_btn = QPushButton("💧 Hydraulics check…")
        self.hydraulics_check_btn.setObjectName("hydraulics_check_btn")
        self.hydraulics_check_btn.clicked.connect(self._hydraulics_check_clicked)
        
        
        self.print_btn = QPushButton("🖨️ Print")
        self.print_btn.clicked.connect(self.print_report)
        
        export_pdf_btn = QPushButton("📄 Export PDF")
        export_pdf_btn.setStyleSheet(
            "background: #e74c3c; color: white; padding: 4px 10px; "
            "border-radius: 3px; border: none; font-weight: bold;"
        )
        export_pdf_btn.clicked.connect(self._export_ddr_pdf)

        self.submit_btn = QPushButton("📤 Submit")
        self.submit_btn.clicked.connect(self.submit_report)
        self.approve_btn = QPushButton("✅ Approve")
        self.approve_btn.clicked.connect(self.approve_report)
        self.reject_btn = QPushButton("⛔ Reject")
        self.reject_btn.clicked.connect(self._reject_with_comment)
        self.history_btn = QPushButton("🕑 History")
        self.history_btn.setToolTip("Show revision and approval history for this report.")
        self.history_btn.clicked.connect(self._show_report_history)

        button_layout.addWidget(self.save_btn)
        button_layout.addWidget(self.load_btn)
        button_layout.addWidget(self.new_btn)
        button_layout.addWidget(self.duplicate_btn)
        button_layout.addWidget(self.day_states_btn)
        button_layout.addWidget(self.value_states_btn)
        button_layout.addWidget(self.hydraulics_check_btn)
        button_layout.addWidget(self.print_btn)
        button_layout.addWidget(export_pdf_btn)
        button_layout.addWidget(self.submit_btn)
        button_layout.addWidget(self.approve_btn)
        button_layout.addWidget(self.reject_btn)
        button_layout.addWidget(self.history_btn)
        button_layout.addStretch()
        



        main_layout.addLayout(button_layout)

        # ========== Statistics ==========
        stats_layout = QHBoxLayout()
        
        self.total_time_label = QLabel("Total Time: 0.0h")
        self.total_npt_label = QLabel("NPT Time: 0.0h")
        self.productivity_label = QLabel("Productivity: 100%")
        
        for label in [self.total_time_label, self.total_npt_label, self.productivity_label]:
            label.setStyleSheet("""
                QLabel {
                    background-color: #f8f9fa;
                    border: 1px solid #dee2e6;
                    border-radius: 4px;
                    padding: 5px 10px;
                    font-weight: bold;
                }
            """)
            stats_layout.addWidget(label)
        
        stats_layout.addStretch()
        main_layout.addLayout(stats_layout)

        # M45: documents linked to this report (read-only; links are edited in Documents).
        from tabs.related_documents import RelatedDocumentsPanel
        self.related_documents = RelatedDocumentsPanel(self.db_manager, "report")
        exclude_from_editor_snapshot(self.related_documents)
        main_layout.addWidget(self.related_documents)

        central_widget = QWidget()
        central_widget.setLayout(main_layout)

        scroll_area = QScrollArea()
        scroll_area.setWidget(central_widget)
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setFrameShape(QFrame.NoFrame)

        main_container_layout = QVBoxLayout(self)
        main_container_layout.addWidget(scroll_area)
        self.setLayout(main_container_layout)

        # برچسب نمایش چاه و سکشن فعلی (اختیاری)
        self.current_info_label = QLabel("")
        self.current_info_label.setAlignment(Qt.AlignRight)
        self.current_info_label.setStyleSheet("color: #7f8c8d; font-size: 10px;")

        button_layout.insertWidget(0, self.current_info_label)
        self.current_info_label.hide() 

        # Phase 1: a well without sections is an inline state with an explicit action, not a modal prompt that
        # interrupts the user as soon as the tab is opened (and blocked unattended launches).
        self.create_section_btn = QPushButton("➕ Create section…")
        self.create_section_btn.setObjectName("daily_report_create_section")
        self.create_section_btn.setToolTip("This well has no sections yet. A daily report belongs to a section.")
        self.create_section_btn.clicked.connect(self.create_section_for_current_well)
        button_layout.insertWidget(1, self.create_section_btn)
        self.create_section_btn.hide()

    def setup_managers(self):
        self.auto_save_manager = AutoSaveManager()
        self.auto_save_manager.enable_for_widget(
            "DailyReportWidget", self, interval_minutes=10
        )

    def setup_connections(self):
        # اتصال فقط به تغییر تاریخ برای محاسبه شماره گزارش
        self.report_date.dateChanged.connect(self.on_date_changed)
    
    def on_selection_cleared(self):
        """M83: the selected record no longer exists; show the empty state."""
        self.current_well = None
        self.current_well_id = None
        self.current_info_label.clear()
        self.current_info_label.hide()
        self.create_section_btn.hide()
        self.create_report_btn.setEnabled(False)
        self.refresh_report_timeline()
        self._empty_report_form()           # M102: no report values outlive their context
        self.reset_context_view()

    def on_well_changed(self, well_id, well_data):
        """وقتی چاهی از طریق SelectionManager انتخاب می‌شود."""
        # M102: the loaded report belongs to another well; it is never shown (or saved) under this one.
        # (the base class has already reset current_report_id; the loaded record is self.current_report)
        if isinstance(self.current_report, dict) and self.current_report.get("well_id") != well_id:
            self._empty_report_form()
            self.acknowledge_loaded_state()
        self.current_well = well_data
        self.current_well_id = well_id
        self.create_section_btn.hide()
        self.refresh_report_timeline()
        if well_data:
            self.current_info_label.setText(f"Well: {well_data.get('name', '')}")
            self.current_info_label.show()
            
            # محاسبه شماره گزارش و روز ریگ
            self.calculate_report_number_from_spud_date()
            self.auto_calculate_rig_day()
            
            # ========== انتخاب خودکار اولین سکشن ==========
            if self.db_manager and well_id:
                sections = self.db_manager.get_sections_by_well(well_id)
                if len(sections) == 1:
                    first_section = sections[0]
                    # انتخاب سکشن از طریق SelectionManager (این باعث فراخوانی on_section_changed می‌شود)
                    self.sel_manager.select_section(first_section['id'], first_section)
                    self.create_report_btn.setEnabled(True)
                elif sections:
                    self.sel_manager.select_section(None, {})
                    self.create_report_btn.setEnabled(False)
                    self.status_manager.show_warning("DailyReport", "Select a section explicitly; this well has multiple sections.")
                else:
                    # No section yet: say so inline and offer the action; never a modal on tab open (Phase 1).
                    self.create_report_btn.setEnabled(False)
                    self.create_section_btn.show()
                    self.status_manager.show_warning(
                        "DailyReport", "This well has no sections yet; create one to start daily reports.")
            else:
                self.create_report_btn.setEnabled(True)
        else:
            self.current_info_label.hide()
            self.create_report_btn.setEnabled(False)
        
    def create_section_for_current_well(self):
        """Open the New Section dialog for the selected well (explicit user action only)."""
        well_id = self.current_well_id
        if not (self.db_manager and well_id):
            return
        from dialogs.hierarchy_dialogs import NewSectionDialog
        dialog = NewSectionDialog(self.db_manager, self, well_id)
        if not dialog.exec():
            return
        sections = self.db_manager.get_sections_by_well(well_id)
        if sections:
            self.create_section_btn.hide()
        if len(sections) == 1:
            self.sel_manager.select_section(sections[0]['id'], sections[0])
            self.create_report_btn.setEnabled(True)
        else:
            self.create_report_btn.setEnabled(False)

    def on_section_changed(self, section_id, section_data):
        """وقتی سکشنی انتخاب می‌شود."""
        if not section_id:
            return  # اگه تغییر نکرده، کاری نکن
        
        self.current_section_id = section_id
        self.current_section = section_data
        
        if section_data:
            well_name = ""
            if self.current_well and isinstance(self.current_well, dict):
                well_name = self.current_well.get('name', '')
            section_name = section_data.get('name', '') if isinstance(section_data, dict) else ''
            self.current_info_label.setText(f"Well: {well_name} | Section: {section_name}")
            self.current_info_label.show()
            
            # بارگذاری گزارش‌های این سکشن
            self.load_reports_for_section(section_id)
            self.create_report_btn.setEnabled(True)
        else:
            self.create_report_btn.setEnabled(False)

    def on_report_changed(self, report_id, report_info):
        """بارگذاری گزارش مشخص از SelectionManager."""
        if report_id:
            return self.load_report_by_id(report_id)

    def calculate_report_number_from_spud_date(self):
        if not self.current_well_id:
            return
        try:
            session = self.db_manager.create_session()
            try:
                well = session.query(Well).filter(Well.id == self.current_well_id).first()
                if well and well.spud_date:
                    report_date = self.report_date.date().toPython()
                    spud_date = well.spud_date
                    if report_date >= spud_date:
                        existing_count = session.query(DailyReport).filter(
                            DailyReport.well_id == self.current_well_id,
                            DailyReport.report_date <= report_date
                        ).count()
                        
                        if existing_count > 0:
                            self.report_number.setValue(existing_count + 1)
                        else:
                            delta_days = (report_date - spud_date).days
                            self.report_number.setValue(max(1, delta_days + 1))
            finally:
                session.close()
        except Exception as e:
            logger.error(f"Error calculating report number: {e}")

    def auto_calculate_rig_day(self):
        """محاسبه روز ریگ بر اساس اولین گزارش یا اسپاد"""
        if not self.current_well_id:
            return
        # اگر سکشن انتخاب شده باشد، بر اساس سکشن محاسبه می‌کنیم
        section_id = self.current_section_id
        if section_id:
            self.calculate_rig_day_for_section(section_id)
        else:
            self.calculate_rig_day_for_well(self.current_well_id)

    def calculate_rig_day_for_section(self, section_id):
        try:
            session = self.db_manager.create_session()
            try:
                report_date = self.report_date.date().toPython()
                existing_report = session.query(DailyReport).filter(
                    DailyReport.section_id == section_id,
                    DailyReport.report_date == report_date
                ).first()
                if existing_report:
                    self.rig_day.setValue(existing_report.rig_day or 1)
                else:
                    last_report = session.query(DailyReport).filter(
                        DailyReport.section_id == section_id
                    ).order_by(DailyReport.report_date.desc()).first()
                    if last_report:
                        self.rig_day.setValue((last_report.rig_day or 0) + 1)
                    else:
                        self.rig_day.setValue(1)
            finally:
                session.close()
        except Exception as e:
            logger.error(f"Error calculating rig day for section: {e}")

    def calculate_rig_day_for_well(self, well_id):
        try:
            session = self.db_manager.create_session()
            try:
                report_date = self.report_date.date().toPython()
                existing_report = session.query(DailyReport).filter(
                    DailyReport.well_id == well_id,
                    DailyReport.report_date == report_date
                ).first()
                if existing_report:
                    self.rig_day.setValue(existing_report.rig_day or 1)
                else:
                    last_report = session.query(DailyReport).filter(
                        DailyReport.well_id == well_id
                    ).order_by(DailyReport.report_date.desc()).first()
                    if last_report:
                        self.rig_day.setValue((last_report.rig_day or 0) + 1)
                    else:
                        self.rig_day.setValue(1)
            finally:
                session.close()
        except Exception as e:
            logger.error(f"Error calculating rig day for well: {e}")

    def load_reports_for_section(self, section_id):
        """بارگذاری آخرین گزارش سکشن (اختیاری)"""
        if not section_id or section_id == -1:
            return
        try:
            reports = self.db_manager.get_daily_reports_by_section(section_id)
            if reports:
                latest_report = reports[0]
                self.load_report_by_id(latest_report["id"])
        except Exception as e:
            logger.error(f"Error loading reports: {e}")
            raise

    def on_date_changed(self):
        """هنگام تغییر تاریخ، شماره گزارش و روز ریگ را به‌روز می‌کنیم"""
        if self.current_well_id:
            self.calculate_report_number_from_spud_date()
            self.auto_calculate_rig_day()
        self.status_manager.show_message("DailyReport", f"Report date: {self.report_date.date().toString('yyyy-MM-dd')}", 1500)

    def setup_time_log_table(self, table):
        table.setColumnCount(10)
        table.setHorizontalHeaderLabels([
            "🕐 From", "🕒 To", "⏱️ Duration", 
            "📊 Main Phase", "🏷️ Main Code", "🏷️ Sub Code",
            "📈 Status", "⚠️ NPT", "🏢 Contractor", "📝 Description"
        ])

        # ستون‌های ثابت
        table.setColumnWidth(0, 80)
        table.setColumnWidth(1, 80)
        table.setColumnWidth(2, 80)
        table.setColumnWidth(3, 120)
        table.setColumnWidth(4, 150)
        table.setColumnWidth(5, 150)
        table.setColumnWidth(6, 100)
        table.setColumnWidth(7, 60)
        table.setColumnWidth(8, 120)

        # Description بزرگ ولی کنترل‌شده
        table.setColumnWidth(9, 420)

        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setWordWrap(True)

        table.verticalHeader().setDefaultSectionSize(30)
        table.verticalHeader().setMinimumSectionSize(30)
        table.verticalHeader().setMaximumSectionSize(120)

        # اگر عرض ستون description عوض شد، دوباره ارتفاع‌ها محاسبه شوند
        table.horizontalHeader().sectionResized.connect(
            lambda *_: self._adjust_all_row_heights(table)
        )

        
    # ========== Time Log Helpers ==========
    def add_time_log_row(self, table, log_data=None):
        row = table.rowCount()
        table.insertRow(row)

        # ستون 0: زمان شروع
        from_time = TimeLineEdit()
        if log_data and hasattr(log_data, 'time_from'):
            if hasattr(log_data.time_from, 'hour'):
                # Preserve the ORM time value; midnight is an explicit value,
                # while malformed legacy strings below stay visibly invalid.
                if log_data.time_from.hour == 0 and log_data.time_from.minute == 0:
                    from_time.set_time(0, 0, is_2400=True)
                else:
                    from_time.set_time(log_data.time_from.hour, log_data.time_from.minute)
            elif isinstance(log_data.time_from, str):
                if log_data.time_from == "24:00":
                    from_time.set_time(0, 0, is_2400=True)
                else:
                    try:
                        parts = log_data.time_from.split(':')
                        if len(parts) not in (1, 2):
                            raise ValueError("time must have at most one colon")
                        hour = int(parts[0])
                        minute = int(parts[1]) if len(parts) == 2 else 0
                        if 0 <= hour <= 23 and 0 <= minute <= 59:
                            from_time.set_time(hour, minute)
                        else:
                            from_time.set_invalid_time(log_data.time_from)
                    except (AttributeError, IndexError, ValueError):
                        from_time.set_invalid_time(log_data.time_from)
            else:
                from_time.set_invalid_time(log_data.time_from)
        else:
            # A blank/new row has no operational time yet. Do not prefill an
            # illustrative interval that can be saved as if it were observed.
            from_time.set_invalid_time(None)
        
        from_time.timeChanged.connect(lambda: self.calculate_row_duration(table, row))
        table.setCellWidget(row, 0, from_time)

        # ستون 1: زمان پایان
        to_time = TimeLineEdit()
        if log_data and hasattr(log_data, 'time_to'):
            if hasattr(log_data.time_to, 'hour'):
                if log_data.time_to.hour == 0 and log_data.time_to.minute == 0:
                    to_time.set_time(0, 0, is_2400=True)
                else:
                    to_time.set_time(log_data.time_to.hour, log_data.time_to.minute)
            elif isinstance(log_data.time_to, str):
                if log_data.time_to == "24:00":
                    to_time.set_time(0, 0, is_2400=True)
                else:
                    try:
                        parts = log_data.time_to.split(':')
                        if len(parts) not in (1, 2):
                            raise ValueError("time must have at most one colon")
                        hour = int(parts[0])
                        minute = int(parts[1]) if len(parts) == 2 else 0
                        if 0 <= hour <= 23 and 0 <= minute <= 59:
                            to_time.set_time(hour, minute)
                        else:
                            to_time.set_invalid_time(log_data.time_to)
                    except (AttributeError, IndexError, ValueError):
                        to_time.set_invalid_time(log_data.time_to)
            else:
                to_time.set_invalid_time(log_data.time_to)
        else:
            # End time remains unknown until entered or loaded from a record.
            to_time.set_invalid_time(None)
        
        to_time.timeChanged.connect(lambda: self.calculate_row_duration(table, row))
        table.setCellWidget(row, 1, to_time)

        # ستون 2: دیرکرد
        duration_label = QLabel("0.00")
        duration_label.setAlignment(Qt.AlignCenter)
        table.setCellWidget(row, 2, duration_label)

        # ستون 3: فاز اصلی
        main_phase_combo = QComboBox()
        phases = [
            ("MOV - Moving", "MOV"), ("DRL - Drilling", "DRL"), ("LOG - Logging", "LOG"),
            ("CSG - Casing/Liner", "CSG"), ("COM - Completion", "COM"), ("FTS - Formation Testing", "FTS"),
            ("PIH - Pilot Hole", "PIH"), ("COR - Coring", "COR"), ("REE - Re-Entry", "REE"), ("ABD - Abandonment", "ABD")
        ]
        for label, identity in phases:
            main_phase_combo.addItem(label, identity)
        if log_data and hasattr(log_data, 'main_phase'):
            index = self._find_code_index(main_phase_combo, log_data.main_phase)
            if index >= 0:
                main_phase_combo.setCurrentIndex(index)
            elif str(log_data.main_phase or "").strip():
                self._set_unresolved_combo_value(main_phase_combo, log_data.main_phase)
        table.setCellWidget(row, 3, main_phase_combo)

        # ستون 4: QStackedWidget برای دو کامبو (عادی و NPT)
        stacked = QStackedWidget()
        normal_code_combo = QComboBox()
        for option in DEFAULT_ACTIVITY_CATALOG.main_options():
            normal_code_combo.addItem(option.label, option.identity)
        npt_code_combo = QComboBox()
        for code in self.NPT_CODES:
            npt_code_combo.addItem(code, code)

        normal_code_combo.setCurrentIndex(-1)
        npt_code_combo.setCurrentIndex(-1)
        is_npt = False
        if log_data and hasattr(log_data, 'is_npt'):
            is_npt = log_data.is_npt
        stored_main_code = ""
        if log_data and hasattr(log_data, 'main_code'):
            stored_main_code = str(log_data.main_code or "")
            target_combo = npt_code_combo if is_npt else normal_code_combo
            idx = self._find_code_index(target_combo, stored_main_code)
            if idx >= 0:
                target_combo.setCurrentIndex(idx)
            elif stored_main_code:
                self._set_unresolved_combo_value(target_combo, stored_main_code)

        stacked.addWidget(normal_code_combo)
        stacked.addWidget(npt_code_combo)
        stacked.setCurrentIndex(1 if is_npt else 0)
        table.setCellWidget(row, 4, stacked)

        # ستون 5: زیرکد
        sub_code_combo = QComboBox()
        if is_npt:
            self._update_sub_codes_for_npt(sub_code_combo, npt_code_combo.currentText())
        else:
            self._update_sub_codes_normal(sub_code_combo, normal_code_combo.currentText())
        if log_data and hasattr(log_data, 'sub_code'):
            self._select_code_value(sub_code_combo, str(log_data.sub_code or ""))
        table.setCellWidget(row, 5, sub_code_combo)

        # اتصالات
        normal_code_combo.currentTextChanged.connect(
            lambda text, sc=sub_code_combo: self._update_sub_codes_normal(sc, text))
        npt_code_combo.currentTextChanged.connect(
            lambda text, sc=sub_code_combo: self._update_sub_codes_for_npt(sc, text))

        # ستون 6: وضعیت
        status_combo = QComboBox()
        status_combo.addItems(["Normal", "Delayed", "Completed", "In Progress", "On Hold"])
        if log_data and hasattr(log_data, 'status'):
            index = status_combo.findText(log_data.status)
            if index >= 0:
                status_combo.setCurrentIndex(index)
            elif str(log_data.status or "").strip():
                self._set_unresolved_combo_value(status_combo, log_data.status)
        table.setCellWidget(row, 6, status_combo)

        # ستون 7: چک‌باکس NPT
        npt_checkbox = QCheckBox()
        npt_checkbox.setChecked(is_npt)
        npt_checkbox.stateChanged.connect(
            lambda state, r=row: self._on_npt_checkbox_changed(table, r, state))
        table.setCellWidget(row, 7, npt_checkbox)

        # ستون 8: Contractor - Professional with Autocomplete, Recent Contractors, Company Master Data, NPT Contractor Mapping
        contractor_widget = QWidget()
        contractor_layout = QHBoxLayout(contractor_widget)
        contractor_layout.setContentsMargins(0, 0, 0, 0)

        contractor_edit = QLineEdit()
        contractor_edit.setPlaceholderText("NPT contractor / company - Autocomplete + Recent + Master Data")
        contractor_edit.setClearButtonEnabled(True)

        # Autocomplete from recent contractors, company master data, and NPT mapping
        try:
            recent_contractors = self._get_recent_contractors()
            completer = QCompleter(recent_contractors, contractor_edit)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            contractor_edit.setCompleter(completer)
        except Exception:  # silent-ok: completer is a typing aid only; the field stays editable
            pass

        # ✅ اگر از import آمده و contractor دارد
        if log_data and hasattr(log_data, 'contractor') and log_data.contractor:
            contractor_text = str(log_data.contractor).strip()
            if contractor_text:
                contractor_edit.setText(contractor_text)

        contractor_edit.setEnabled(is_npt)
        contractor_edit.setVisible(is_npt)

        contractor_layout.addWidget(contractor_edit)
        table.setCellWidget(row, 8, contractor_widget)

        # ستون 9: توضیحات (با Wrap)
        desc_edit = QTextEdit()
        desc_edit.setMinimumHeight(28)
        desc_edit.setMaximumHeight(110)
        desc_edit.setPlaceholderText("Enter activity description...")
        desc_edit.setWordWrapMode(QTextOption.WordWrap)
        desc_edit.setLineWrapMode(QTextEdit.WidgetWidth)
        desc_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        desc_edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        desc_edit.setStyleSheet("""
            QTextEdit {
                border: none;
                background: transparent;
                font-size: 11px;
                padding: 2px;
            }
        """)

        if log_data and hasattr(log_data, 'activity_description'):
            desc_edit.setPlainText(str(log_data.activity_description or ""))

        desc_edit.textChanged.connect(
            lambda r=row, t=table, d=desc_edit: self._adjust_row_height(t, r, d)
        )
        table.setCellWidget(row, 9, desc_edit)

        QTimer.singleShot(50, lambda: self._adjust_row_height(table, row, desc_edit))
        
        # محاسبه اولیه دیرکرد
        self.calculate_row_duration(table, row)

        if is_npt:
            self.highlight_npt_row(table, row, 2)
        
    def _adjust_row_height(self, table, row, text_edit):
        """ارتفاع ردیف بر اساس wrap واقعی متن در عرض ستون"""
        try:
            if row >= table.rowCount():
                return

            col = 9  # Description column
            available_width = max(80, table.columnWidth(col) - 12)

            doc = text_edit.document()
            doc.setTextWidth(available_width)

            doc_height = doc.size().height()

            min_height = 30
            max_height = 120
            desired_height = max(min_height, min(max_height, int(doc_height) + 8))

            table.setRowHeight(row, desired_height)

        except Exception as exc:
            logger.debug("Time-log row height adjustment failed: %s", type(exc).__name__)
            
            
    def _adjust_all_row_heights(self, table):
        """تنظیم ارتفاع همه ردیف‌ها بر اساس Description"""
        try:
            for row in range(table.rowCount()):
                desc_widget = table.cellWidget(row, 9)
                if desc_widget and isinstance(desc_widget, QTextEdit):
                    self._adjust_row_height(table, row, desc_widget)
        except Exception as exc:
            logger.debug("Time-log row heights not refreshed: %s", type(exc).__name__)
                
    def _get_recent_contractors(self) -> list:
        """Professional: Autocomplete + Recent Contractors + Company Master Data + NPT Contractor Mapping"""
        contractors = set()
        try:
            from dialogs.smart_template_dialog import NPT_CONTRACTOR_MAP
            contractors.update(NPT_CONTRACTOR_MAP.values())
            contractors.update(["Rig Contractor", "Directional Company", "Mud Company", "Cementing Company", "Wireline Company", "Logging Company", "Casing Company", "Bit Supplier", "Completion Company"])
        except Exception:  # silent-ok: optional template contractor names; static defaults below still apply
            pass
        try:
            if self.db_manager:
                session = self.db_manager.create_session()
                try:
                    from core.database import TimeLog24H
                    recent = session.query(TimeLog24H.contractor).filter(TimeLog24H.contractor != None, TimeLog24H.contractor != "").distinct().limit(50).all()  # noqa: E711 - SQLAlchemy column expression (SQL `IS NOT NULL`)
                    for r in recent:
                        if r[0] and str(r[0]).strip():
                            contractors.add(str(r[0]).strip())
                finally:
                    session.close()
        except Exception as exc:
            logger.warning("Contractor suggestions from saved time logs unavailable: %s", type(exc).__name__)
        try:
            if self.db_manager:
                services = self.db_manager.get_service_companies(well_id=self.current_well_id) if self.current_well_id else []
                for svc in services:
                    name = svc.get("company_name")
                    if name and str(name).strip():
                        contractors.add(str(name).strip())
        except Exception as exc:
            logger.warning("Contractor suggestions from services unavailable: %s", type(exc).__name__)
        contractors.update(["Weather", "Client", "Operations", "Logistics", "Service Company"])
        return sorted(list(contractors))

    def _add_contractor_if_new(self, combo):
        """اگر کاربر نام شرکت جدیدی تایپ کرد، به لیست اضافه کن"""
        text = combo.currentText().strip()
        if text and combo.findText(text) == -1:
            combo.addItem(text)
            self.status_manager.show_message("DailyReport", f"New contractor '{text}' added", 2000)
            
    @staticmethod
    def _code_variants(value):
        text = str(value or "").strip()
        # Stored imports may be "2 - Drilling" while UI uses "Drilling".
        variants = [text]
        if " - " in text:
            variants.append(text.split(" - ", 1)[1].strip())
        return [v.lower().strip() for v in variants if v]

    def _find_code_index(self, combo, stored_value):
        wanted = self._code_variants(stored_value)
        for index in range(combo.count()):
            data = combo.itemData(index)
            candidates = self._code_variants(data) + self._code_variants(combo.itemText(index))
            if any(a == b or a in b or b in a for a in wanted for b in candidates):
                return index
        return -1

    @staticmethod
    def _set_unresolved_combo_value(combo, value):
        """Show an unresolved source token without selecting item zero."""
        combo.setEditable(True)
        combo.setCurrentIndex(-1)
        combo.setCurrentText(str(value))

    def _select_code_value(self, combo, stored_value):
        index = self._find_code_index(combo, stored_value)
        if index >= 0:
            combo.setCurrentIndex(index)
        elif stored_value:
            # Preserve an imported code not present in the local catalogue;
            # silently replacing it with the first item is data corruption.
            self._set_unresolved_combo_value(combo, stored_value)

    def _combo_value(self, combo):
        """Stable itemData identity, never the visible label or index."""
        data = combo.currentData()
        return data if data not in (None, "") else combo.currentText()

    def _update_sub_codes_normal(self, sub_combo, main_code):
        """به‌روزرسانی زیرکدها برای فعالیت عادی using the shared catalogue."""
        sub_combo.clear()
        main_resolution = DEFAULT_ACTIVITY_CATALOG.resolve_main(main_code)
        options = DEFAULT_ACTIVITY_CATALOG.sub_options(main_resolution.code if main_resolution.accepted else None)
        for option in options:
            sub_combo.addItem(option.label, option.identity)
        sub_combo.setEditable(True)

    def _update_sub_codes_for_npt(self, sub_combo, npt_code):
        """به‌روزرسانی زیرکدها برای NPT"""
        sub_combo.clear()
        desc = self.NPT_CODES.get(npt_code, "")
        if desc:
            sub_combo.addItem(desc)
        sub_combo.addItem("")
        sub_combo.setEditable(True)

    def _on_npt_checkbox_changed(self, table, row, state):
        is_npt = (state == 2)
        stacked = table.cellWidget(row, 4)
        if stacked:
            stacked.setCurrentIndex(1 if is_npt else 0)

        # نمایش/مخفی کردن کامبوی Contractor
        contractor_widget = table.cellWidget(row, 8)
        if contractor_widget:
            contractor_edit = contractor_widget.findChild(QLineEdit)
            if contractor_edit:
                contractor_edit.setEnabled(is_npt)
                contractor_edit.setVisible(is_npt)

        self.highlight_npt_row(table, row, 2 if is_npt else 0)
        self.update_statistics()
    
    def calculate_row_duration(self, table, row):
        from_widget = table.cellWidget(row, 0)
        to_widget = table.cellWidget(row, 1)
        duration_widget = table.cellWidget(row, 2)
        
        if from_widget and to_widget and duration_widget:
            # An invalid legacy value is unknown, not 00:00 and not a duration.
            try:
                from_hour, from_minute, from_is_2400 = from_widget.get_time()
                to_hour, to_minute, to_is_2400 = to_widget.get_time()
            except (AttributeError, TypeError, ValueError) as exc:
                duration_widget.setText("NOT ASSESSED")
                duration_widget.setToolTip(str(exc))
                self.update_statistics()
                return
            duration_widget.setToolTip("")

            # تبدیل به ثانیه
            if from_is_2400:
                from_seconds = 24 * 3600
            else:
                from_seconds = from_hour * 3600 + from_minute * 60
            
            if to_is_2400:
                to_seconds = 24 * 3600
            else:
                to_seconds = to_hour * 3600 + to_minute * 60
            
            # محاسبه اختلاف
            diff_seconds = to_seconds - from_seconds
            if diff_seconds < 0:
                diff_seconds += 24 * 3600
            
            hours = diff_seconds / 3600.0
            duration_widget.setText(f"{hours:.2f}")
        
    def calculate_all_durations(self, table):
        for row in range(table.rowCount()):
            self.calculate_row_duration(table, row)
        self.update_statistics()
        self.status_manager.show_success("DailyReport", "Durations calculated")

    def remove_time_log_row(self, table):
        """Remove the selected row (M52: without leaving stale row bindings).

        Every row's widgets are connected with their row index captured at
        creation.  Removing a Qt row shifted the rows below while their handlers
        kept the old index, so editing a time on a shifted row recalculated a
        different row.  The rows below now move their states up one row and the
        last row is removed, so each widget keeps working on its own row.
        """
        current_row = table.currentRow()
        if current_row >= 0:
            last = table.rowCount() - 1
            for row in range(current_row, last):
                self._apply_time_row_state(table, row, self._time_row_state(table, row + 1))
            table.removeRow(last)
            self.update_statistics()
            self.status_manager.show_message("DailyReport", "Row removed", 2000)

    # ========== M52: reorder rows / navigate reports ==========
    def _add_row_move_buttons(self, layout, table):
        up = QPushButton("⬆ Move Up")
        down = QPushButton("⬇ Move Down")
        up.setToolTip("Move the selected activity one row up")
        down.setToolTip("Move the selected activity one row down")
        up.clicked.connect(lambda: self.move_time_log_row(table, -1))
        down.clicked.connect(lambda: self.move_time_log_row(table, 1))
        layout.addWidget(up)
        layout.addWidget(down)

    @staticmethod
    def _time_widget_state(widget):
        if widget is None:
            return None
        if getattr(widget, "_invalid_time", False):
            return ("invalid", widget.text())          # raw text moves as is, never a made-up time
        return ("time", widget._hour, widget._minute, widget._is_2400)

    @staticmethod
    def _combo_state(combo):
        if combo is None:
            return None
        return (combo.currentIndex(), combo.currentText(), combo.isEditable())

    def _apply_combo_state(self, combo, state):
        if combo is None or state is None:
            return
        index, text, editable = state
        combo.setEditable(bool(editable))        # both directions: the flag belongs to the row
        if index >= 0 and index < combo.count():
            combo.setCurrentIndex(index)
        elif text:
            self._set_unresolved_combo_value(combo, text)
        else:
            combo.setCurrentIndex(-1)
            if editable:
                combo.setCurrentText("")

    def _time_row_state(self, table, row) -> dict:
        """Everything the user entered in one row, including raw invalid text."""
        stacked = table.cellWidget(row, 4)
        contractor = table.cellWidget(row, 8)
        contractor_edit = contractor.findChild(QLineEdit) if contractor else None
        description = table.cellWidget(row, 9)
        npt = table.cellWidget(row, 7)
        if isinstance(description, QTextEdit):
            description_text = description.toPlainText()
        elif isinstance(description, QLineEdit):
            description_text = description.text()
        else:
            description_text = ""
        return {
            "from": self._time_widget_state(table.cellWidget(row, 0)),
            "to": self._time_widget_state(table.cellWidget(row, 1)),
            "phase": self._combo_state(table.cellWidget(row, 3)),
            "normal_code": self._combo_state(stacked.widget(0)) if stacked else None,
            "npt_code": self._combo_state(stacked.widget(1)) if stacked else None,
            "sub_code": self._combo_state(table.cellWidget(row, 5)),
            "status": self._combo_state(table.cellWidget(row, 6)),
            "is_npt": bool(npt.isChecked()) if npt else False,
            "contractor": contractor_edit.text() if contractor_edit else "",
            "description": description_text,
        }

    def _apply_time_row_state(self, table, row, state) -> None:
        for column, key in ((0, "from"), (1, "to")):
            widget, value = table.cellWidget(row, column), state.get(key)
            if widget is None or value is None:
                continue
            if value[0] == "invalid":
                widget.set_invalid_time(value[1] if value[1] != "" else None)
            else:
                widget.set_time(value[1], value[2], is_2400=value[3])
        npt = table.cellWidget(row, 7)
        if npt is not None:
            npt.setChecked(state["is_npt"])             # switches the code stack / highlight of THIS row
        self._apply_combo_state(table.cellWidget(row, 3), state["phase"])
        stacked = table.cellWidget(row, 4)
        if stacked is not None:
            # The active code combo goes last: its change repopulates this row's sub-codes.
            order = (("normal_code", 0), ("npt_code", 1)) if state["is_npt"] else (("npt_code", 1), ("normal_code", 0))
            for key, index in order:
                self._apply_combo_state(stacked.widget(index), state[key])
            stacked.setCurrentIndex(1 if state["is_npt"] else 0)
        self._apply_combo_state(table.cellWidget(row, 5), state["sub_code"])
        self._apply_combo_state(table.cellWidget(row, 6), state["status"])
        contractor = table.cellWidget(row, 8)
        contractor_edit = contractor.findChild(QLineEdit) if contractor else None
        if contractor_edit is not None:
            contractor_edit.setText(state["contractor"])
        description = table.cellWidget(row, 9)
        if isinstance(description, QTextEdit):
            description.setPlainText(state["description"])
        elif isinstance(description, QLineEdit):
            description.setText(state["description"])
        self.calculate_row_duration(table, row)        # invalid times show NOT ASSESSED, never 0.00

    def move_time_log_row(self, table, delta: int) -> bool:
        """Swap the selected row with its neighbour (states move; widgets and bindings stay)."""
        row = table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < table.rowCount():
            return False
        first, second = self._time_row_state(table, row), self._time_row_state(table, target)
        self._apply_time_row_state(table, row, second)
        self._apply_time_row_state(table, target, first)
        table.setCurrentCell(target, max(table.currentColumn(), 0))
        self.update_statistics()
        return True

    def _well_report_order(self) -> list:
        """Report ids of the current well, oldest first (date, number, id)."""
        well_id = getattr(self, "current_well_id", None)
        if not well_id:
            return []
        reports = self.db_manager.get_daily_reports_by_well(well_id)
        reports.sort(key=lambda r: (r["report_date"] is None, r["report_date"] or 0,
                                    r.get("report_number") if r.get("report_number") is not None else -1, r["id"]))
        return [r["id"] for r in reports]

    def _has_unsaved_edits(self) -> bool:
        return any(section.dirty for section in getattr(self, "_tracked_edit_sections", ()))

    def confirm_discard_edits(self) -> bool:
        reply = QMessageBox.question(self, "Unsaved changes",
                                     "This report has unsaved changes. Open the other report and discard them?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return reply == QMessageBox.Yes

    # ------------------------------------------------------------------
    # M54: time-log validation, report timeline and duplicate-for-review
    # ------------------------------------------------------------------
    def _time_rows_for_validation(self, table, label):
        rows, invalid = [], []
        for row in range(table.rowCount()):
            from_widget, to_widget = table.cellWidget(row, 0), table.cellWidget(row, 1)
            if from_widget is None or to_widget is None or not hasattr(from_widget, "get_time"):
                continue  # not a time-log row widget (same rule as _extract_time_log_row)
            try:
                fh, fm, f24 = from_widget.get_time()
                th, tm, t24 = to_widget.get_time()
            except (AttributeError, TypeError, ValueError):
                invalid.append(f"{label} row {row + 1} has a missing or invalid time")
                continue
            # W2 loads a stored 00:00 start with the 24:00 flag; a START flagged
            # 24:00 is start-of-day midnight, an END flagged 24:00 is end of day.
            rows.append({
                "time_from": "00:00" if f24 else f"{fh:02d}:{fm:02d}",
                "time_to": "24:00" if t24 else f"{th:02d}:{tm:02d}",
                "duration": None,
                "main_code": "",
                "activity_description": "",
            })
        return rows, invalid

    def time_log_issues(self):
        """Return ``(blocking, notes)`` for the 24-hour and morning time logs.

        Uses the canonical ``TimeLogValidator`` (the same rules as import).
        Overlaps, negative/over-24 h rows and unreadable times block the save;
        gaps are informational for the 24-hour log and ignored for the morning
        log (which only covers 00:00–06:00 by design).
        """
        from core.import_quality import TimeLogValidator

        blocking, notes = [], []
        for table, label, check_gaps in (
            (getattr(self, "time_24_table", None), "24-hour log", True),
            (getattr(self, "morning_table", None), "Morning log", False),
        ):
            if table is None:
                continue
            rows, invalid = self._time_rows_for_validation(table, label)
            blocking.extend(invalid)
            if not rows:
                continue
            report = TimeLogValidator.validate_logs(rows, sheet=label)
            for issue in report.issues:
                if issue.field == "time_range" and issue.level == "error":
                    blocking.append(f"{label}: {issue.message}")
                elif issue.field in ("time_from", "time_to") and issue.level == "error":
                    blocking.append(f"{label} row {max(issue.row - 1, 1)}: {issue.message}")
                elif issue.field == "time_range" and check_gaps and "Gap" in issue.message:
                    notes.append(f"{label}: {issue.message}")
        return blocking, notes

    def _build_report_timeline(self, main_layout):
        box = QGroupBox("🗂 Reports of this well")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(6, 6, 6, 6)
        self.report_timeline = QTableWidget(0, 5)
        self.report_timeline.setHorizontalHeaderLabels(
            ["Date", "Report #", "Depth @ 24:00 (m)", "Status", "Summary"]
        )
        self.report_timeline.setEditTriggers(QAbstractItemView.NoEditTriggers)
        exclude_from_editor_snapshot(self.report_timeline)
        self.report_timeline.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.report_timeline.setSelectionMode(QAbstractItemView.SingleSelection)
        self.report_timeline.verticalHeader().setVisible(False)
        self.report_timeline.horizontalHeader().setStretchLastSection(True)
        self.report_timeline.setMaximumHeight(150)
        self.report_timeline.setToolTip("Double-click a report to open it (unsaved edits are protected).")
        self.report_timeline.itemDoubleClicked.connect(self._timeline_activated)
        self.report_timeline_status = QLabel("Select a well to list its reports.")
        layout.addWidget(self.report_timeline)
        layout.addWidget(self.report_timeline_status)
        main_layout.addWidget(box)

    def refresh_report_timeline(self):
        table = getattr(self, "report_timeline", None)
        if table is None:
            return
        table.setRowCount(0)
        well_id = self.current_well_id
        if not well_id:
            self.report_timeline_status.setText("Select a well to list its reports.")
            return
        try:
            reports = self.db_manager.get_daily_reports_by_well(well_id)
        except Exception as exc:
            logger.error("Report timeline load failed: %s", exc)
            self.report_timeline_status.setText("Reports could not be loaded — see the log.")
            return
        reports = sorted(
            reports,
            key=lambda r: (r.get("report_date") is None, r.get("report_date") or date.min,
                           r.get("report_number") or 0, r.get("id") or 0),
        )
        for report in reports:
            row = table.rowCount()
            table.insertRow(row)
            depth = report.get("depth_2400")
            values = [
                str(report.get("report_date") or "—"),
                str(report.get("report_number") if report.get("report_number") is not None else "—"),
                f"{depth:.1f}" if isinstance(depth, (int, float)) and depth >= 0 else "—",
                str(report.get("status") or "—"),
                str(report.get("summary") or ""),
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, report.get("id"))
                table.setItem(row, col, item)
        self.report_timeline_status.setText(
            f"{len(reports)} report(s), oldest first." if reports else "No reports for this well yet."
        )
        self._highlight_timeline()

    def _highlight_timeline(self):
        table = getattr(self, "report_timeline", None)
        if table is None:
            return
        current = self.current_report_id
        table.clearSelection()
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is not None and current is not None and item.data(Qt.UserRole) == current:
                table.selectRow(row)
                table.scrollToItem(item)
                break

    def _timeline_activated(self, item):
        report_id = item.data(Qt.UserRole) if item is not None else None
        if report_id is None or report_id == self.current_report_id:
            return False
        if self._has_unsaved_edits() and not self.confirm_discard_edits():
            self._highlight_timeline()
            return False
        self.load_report_by_id(report_id)
        return True

    def duplicate_report_for_review(self, source_id=None, options=None):
        """Prepare an UNSAVED next-day draft from a report after review.

        ``options`` (see ``dialogs.ddr_duplicate_dialog``) skip the dialog for
        programmatic use. The form is left dirty so the unsaved-edit guard
        applies; nothing is persisted until the user presses Save Report.
        """
        from dialogs.ddr_duplicate_dialog import DuplicateReportDialog

        source_id = source_id or self.current_report_id
        if not source_id:
            self.status_manager.show_error("DailyReport", "Open a saved report to duplicate it.")
            return False
        if self._has_unsaved_edits() and not self.confirm_discard_edits():
            return False
        source = self.db_manager.get_daily_report_by_id(source_id)
        if not source:
            self.status_manager.show_error("DailyReport", "The source report was not found.")
            return False
        if options is None:
            existing = set()
            if source.get("well_id"):
                existing = {r.get("report_date") for r in self.db_manager.get_daily_reports_by_well(source["well_id"])}
            dialog = DuplicateReportDialog(source, existing, self)
            if dialog.exec() != QDialog.Accepted:
                return False
            options = dialog.options()

        if self.current_report_id != source_id:
            self.load_report_by_id(source_id)
        source_depth = self.depth_2400.value()
        # Detach from the source record: Save Report will create a NEW report.
        self.current_report = None
        self.current_report_id = None
        self.current_daily_report_id = None
        self.related_documents.set_report(None)
        if options.get("target_date") is not None:
            self.report_date.setDate(QDate(options["target_date"]))
        if options.get("report_number"):
            self.report_number.setValue(int(options["report_number"]))
        self.rig_day.setValue(self.rig_day.value() + 1)
        self.depth_0000.setValue(source_depth if options.get("carry_depth") else -1)
        self.depth_0600.setValue(-1)
        self.depth_2400.setValue(-1)
        self.status_combo.setCurrentText("Draft")
        if not options.get("copy_summary"):
            self.summary_text.clear()
        if not options.get("copy_time_log"):
            self.time_24_table.setRowCount(0)
            self.add_time_log_row(self.time_24_table)
        if not options.get("copy_morning_log"):
            self.morning_table.setRowCount(0)
            self.add_time_log_row(self.morning_table)
        self._highlight_timeline()
        self.status_manager.show_success(
            "DailyReport", "Duplicate draft prepared — review it, then press Save Report (nothing saved yet)."
        )
        return True

    def navigate_report(self, step: int):
        """Open the previous (-1) or next (+1) report of the well; returns the opened id or None."""
        try:
            order = self._well_report_order()
        except Exception as exc:
            logger.error("Report navigation could not read the report list: %s", type(exc).__name__)
            self.status_manager.show_error("DailyReport", "Report list could not be read")
            return None
        if not order:
            self.status_manager.show_message("DailyReport", "This well has no daily reports", 3000)
            return None
        current = getattr(self, "current_report_id", None)
        if current in order:
            index = order.index(current) + step
        else:
            index = len(order) - 1 if step < 0 else 0
        if not 0 <= index < len(order):
            self.status_manager.show_message("DailyReport",
                                             "Already at the first report" if step < 0 else "Already at the last report",
                                             3000)
            return None
        if self._has_unsaved_edits() and not self.confirm_discard_edits():
            return None
        target = order[index]
        if self.load_report_by_id(target) is False:
            return None
        return target

    NPT_ROW_COLOUR = "#ffcccc"

    def highlight_npt_row(self, table, row, state):
        is_npt = (state == 2)
        for col in range(table.columnCount()):
            widget = table.cellWidget(row, col)
            if widget:
                self._set_npt_tint(widget, is_npt)
        self.update_statistics()

    def _set_npt_tint(self, widget, is_npt: bool) -> None:
        """Tint one cell widget for an NPT row without losing the widget's own style (M52).

        The tint used to replace the stylesheet and clear it again: the description lost its font size,
        border and transparency after any NPT toggle, and an invalid time lost its warning colour.
        """
        if isinstance(widget, TimeLineEdit):
            if widget.is_invalid():
                return                                  # the invalid-time warning outranks the NPT tint
            widget.setStyleSheet(f"background-color: {self.NPT_ROW_COLOUR};" if is_npt else "")
            return
        base = widget.property("npt_base_style")
        if base is None:
            base = widget.styleSheet()
            widget.setProperty("npt_base_style", base)
        if not is_npt:
            widget.setStyleSheet(base)
        elif not base.strip():
            widget.setStyleSheet(f"background-color: {self.NPT_ROW_COLOUR};")
        elif "{" in base:                               # selector rules: a later rule of the same type wins
            widget.setStyleSheet(f"{base}\n{widget.metaObject().className()} "
                                 f"{{ background-color: {self.NPT_ROW_COLOUR}; }}")
        else:
            widget.setStyleSheet(f"{base.rstrip().rstrip(';')}; background-color: {self.NPT_ROW_COLOUR};")

    # ========== Core Operations ==========
    def _collect_report_data(
        self,
        well_id: int,
        section_id: int
    ) -> dict:
        """جمع‌آوری داده‌های فرم برای ذخیره"""
        report_data = {
            "well_id": well_id,
            "section_id": section_id,
            "report_date": self.report_date.date().toPython(),
            "report_number": self.report_number.value(),
            "rig_day": self.rig_day.value(),
            "depth_0000": self._depth_value("depth_0000"),
            "depth_0600": self._depth_value("depth_0600"),
            "depth_2400": self._depth_value("depth_2400"),
            "mw_pcf": None if self.mw_pcf.value() <= self.mw_pcf.minimum() else self.mw_pcf.value(),
            "summary": self.summary_text.toPlainText(),
            "status": self.status_combo.currentText(),
            "created_by": (
                self.parent_window.user['id']
                if hasattr(self.parent_window, 'user')
                else None
            ),
        }

        if self.current_report and self.current_report.get("id"):
            report_data["id"] = self.current_report["id"]

        from core.mud_records import preserve_widget_values
        return preserve_widget_values(self.current_report or {}, getattr(self, "_loaded_report_display", {}),
                                      report_data, getattr(self, "_form_touched", ()))

    def _build_header_snapshot(self, well_id: int) -> dict:
        """ساخت snapshot از اطلاعات چاه"""
        if not well_id or not self.db_manager:
            return {}
        well = self.db_manager.get_well_by_id(well_id)
        if not well:
            return {}
        return {
            "well_name": well.get("name", ""),
            "rig_name": well.get("rig_name", ""),
            "operator": well.get("operator", ""),
            "client": well.get("client", ""),
            "field_name": well.get("field_name", ""),
            "supervisor_day": well.get("supervisor_day", ""),
            "supervisor_night": well.get("supervisor_night", ""),
            "geologist1": well.get("geologist1", ""),
            "tool_pusher_day": well.get("tool_pusher_day", ""),
            "formation": well.get("formation", ""),
            "section_name": well.get("section_name", ""),
            "drilling_contractor": well.get("drilling_contractor", ""),
        }

    def _validate_save_preconditions(
        self,
        well_id: int,
        section_id: int
    ) -> tuple[bool, str]:
        """
        بررسی شرایط ذخیره
        Returns: (is_valid, error_message)
        """
        if not well_id:
            return False, "Please select a well first"

        if not section_id or section_id == -1:
            return False, "No section selected. Please create a section first."

        sections = self.db_manager.get_sections_by_well(well_id)
        valid_ids = [s['id'] for s in sections]

        if section_id not in valid_ids:
            return False, "Selected section does not belong to this well. Select a valid section explicitly."

        return True, ""

    def _refresh_after_save(self, result: dict) -> None:
        """به‌روزرسانی UI بعد از ذخیره موفق"""
        if self.parent_window and hasattr(
            self.parent_window, 'populate_hierarchy'
        ):
            self.parent_window.populate_hierarchy()
            if result.get('id'):
                QTimer.singleShot(
                    100,
                    lambda: self.parent_window.select_item_in_tree(
                        "daily_report", result['id']
                    )
                )

    @require_permission("can_edit_reports")
    @editor_saved()
    def save_report(self) -> bool:
        """ذخیره گزارش روزانه - نسخه refactor شده"""
        try:
            creating_report = not (self.current_report and self.current_report.get("id"))
            well_id = self.current_well_id
            section_id = self.current_section_id

            # fallback از گزارش جاری
            if not well_id and self.current_report:
                well_id = self.current_report.get("well_id")
            if (not section_id or section_id == -1) and self.current_report:
                section_id = self.current_report.get("section_id")

            # Validation
            is_valid, message = self._validate_save_preconditions(
                well_id, section_id
            )
            if not is_valid:
                self.status_manager.show_error("DailyReport", message)
                return False

            # جمع‌آوری داده
            report_data = self._collect_report_data(well_id, section_id)
            report_data["header_snapshot"] = self._build_header_snapshot(
                well_id
            )

            # Validation با validators
            from core.validators import DailyReportValidator
            validation = DailyReportValidator.validate(report_data)
            if not validation.is_valid:
                from core.save_outcome import validation_outcome
                self.last_save_outcome = validation_outcome("Daily report", validation)
                self.status_manager.show_error("DailyReport", self.last_save_outcome.summary())
                return False

            # M54: overlapping or invalid time-log rows block the save; gaps are
            # reported but do not block (a day may legitimately be incomplete).
            blocking, notes = self.time_log_issues()
            self.last_time_log_issues = (blocking, notes)
            if blocking:
                more = f" (+{len(blocking) - 2} more)" if len(blocking) > 2 else ""
                self.status_manager.show_error(
                    "DailyReport", "Report not saved — fix the time log: " + "; ".join(blocking[:2]) + more
                )
                return False

            # Atomic logical DDR save: the report header and its time logs
            # (plus the derived NPT synchronization) commit together in ONE
            # session, so a time-log failure can never leave a committed header
            # with stale/absent time logs (mission §21/§22/§42).
            session = self.db_manager.create_session()
            try:
                result = self.db_manager.save_daily_report(report_data, session=session)
                if not result:
                    session.rollback()
                    self.status_manager.show_error(
                        "DailyReport", "Failed to save report"
                    )
                    return False
                report_id = result["id"]
                self.save_time_logs_to_db(report_id, session=session)
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

            # Audit the save outside the data transaction (its own boundary).
            from core.permissions import permissions as _perms
            self.db_manager.log_audit(
                action="update" if not creating_report else "create",
                entity_type="daily_report", entity_id=report_id,
                entity_name=f"Report #{result.get('report_number')}",
                user_id=_perms.user_id, username=_perms.username,
            )

            # به‌روزرسانی state
            self.current_report_id = report_id
            self.current_report = result
            self.current_daily_report_id = report_id
            self.related_documents.set_report(report_id)

            # ذخیره تب‌های دیگر
            # Global saves are coordinated by MainWindow, never cascaded here.

            # refresh UI
            if creating_report:
                self._refresh_after_save(result)

            self.refresh_report_timeline()
            if notes:
                self.status_manager.show_success(
                    "DailyReport",
                    f"Report #{result['report_number']} saved. Time-log note: " + "; ".join(notes[:2]),
                )
            else:
                self.status_manager.show_success(
                    "DailyReport",
                    f"Report #{result['report_number']} saved!"
                )
            return True

        except Exception as e:
            logger.error(f"Save report error: {e}", exc_info=True)
            self.status_manager.show_error(
                "DailyReport", f"Error: {str(e)}"
            )
            return False

    def save_time_logs_to_db(self, report_id, session=None):
        """Persist the 24h/morning time logs and refresh derived NPT.

        When ``session`` is supplied the work joins that transaction (the
        caller owns commit/rollback), keeping the logical DDR save atomic.
        When omitted it manages its own session for backward compatibility.
        """
        owns_session = session is None
        session = session or self.db_manager.create_session()
        try:
            # Validate required time fields before deleting the stored rows. A
            # malformed legacy value must be corrected, not replaced by a
            # synthetic midnight/default interval or silently dropped.
            for table, table_name in (
                (self.time_24_table, "24-hour"),
                (self.morning_table, "morning"),
            ):
                for row in range(table.rowCount()):
                    for column, field_name in ((0, "start"), (1, "end")):
                        widget = table.cellWidget(row, column)
                        try:
                            widget.get_time()
                        except (AttributeError, TypeError, ValueError) as exc:
                            raise ValueError(
                                f"{table_name} time-log row {row + 1} {field_name} "
                                f"time is missing or invalid: {exc}"
                            ) from exc

            session.query(TimeLog24H).filter_by(report_id=report_id).delete()
            session.query(TimeLogMorning).filter_by(report_id=report_id).delete()
            
            for row in range(self.time_24_table.rowCount()):
                log = self._extract_time_log_row(self.time_24_table, row)
                if log:
                    session.add(TimeLog24H(
                        report_id=report_id,
                        time_from=log["time_from"],
                        time_to=log["time_to"],
                        duration=log["duration"],
                        main_phase=log["main_phase"],
                        main_code=log["main_code"],
                        sub_code=log["sub_code"],
                        status=log["status"],
                        is_npt=log["is_npt"],
                        activity_description=log["activity_description"],
                        contractor=log.get("contractor", "")
                    ))
            
            for row in range(self.morning_table.rowCount()):
                log = self._extract_time_log_row(self.morning_table, row)
                if log:
                    session.add(TimeLogMorning(
                        report_id=report_id,
                        time_from=log["time_from"],
                        time_to=log["time_to"],
                        duration=log["duration"],
                        main_phase=log["main_phase"],
                        main_code=log["main_code"],
                        sub_code=log["sub_code"],
                        status=log["status"],
                        is_npt=log["is_npt"],
                        activity_description=log["activity_description"],
                        contractor=log.get("contractor", "")
                    ))
            
            session.flush()
            self.db_manager.auto_update_from_daily_report(report_id, session=session)
            if owns_session:
                session.commit()
        except Exception as e:
            if owns_session:
                session.rollback()
            logger.error(f"Time log save error: {e}")
            raise
        finally:
            if owns_session:
                session.close()

    def _extract_time_log_row(self, table, row):
        try:
            from_widget = table.cellWidget(row, 0)
            to_widget = table.cellWidget(row, 1)
            duration_widget = table.cellWidget(row, 2)

            if not from_widget or not to_widget:
                return None

            # ✅ خواندن duration
            duration = 0.0
            if duration_widget and isinstance(
                duration_widget, QLabel
            ):
                try:
                    duration = float(duration_widget.text())
                except (ValueError, TypeError):  # silent-ok: non-numeric duration keeps the previous value
                    pass

            # Times are required schema inputs; invalid widgets must not default
            # to midnight or be swallowed as a successful row.
            try:
                from_hour, from_minute, from_is_2400 = from_widget.get_time()
                to_hour, to_minute, to_is_2400 = to_widget.get_time()
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError(f"Time-log row {row + 1} has a missing/invalid time") from exc
            from_python_time = time(0, 0) if from_is_2400 else time(from_hour, from_minute)
            to_python_time = time(0, 0) if to_is_2400 else time(to_hour, to_minute)

            # ✅ محاسبه duration اگر صفر بود
            if duration == 0.0:
                from_dt = DrillTime(
                    from_python_time.hour,
                    from_python_time.minute
                )
                to_dt = DrillTime(
                    to_python_time.hour,
                    to_python_time.minute
                )
                duration = to_dt - from_dt

            # ✅ Main Code از stacked widget
            stacked = table.cellWidget(row, 4)
            main_code = ""
            if stacked and isinstance(stacked, QStackedWidget):
                current = stacked.currentWidget()
                if isinstance(current, QComboBox):
                    main_code = self._combo_value(current)

            npt_checkbox = table.cellWidget(row, 7)
            is_npt = (
                npt_checkbox.isChecked()
                if npt_checkbox else False
            )

            # ✅ Contractor
            contractor = ""
            contractor_widget = table.cellWidget(row, 8)
            if contractor_widget:
                contractor_edit = contractor_widget.findChild(QLineEdit)
                if contractor_edit:
                    contractor = contractor_edit.text().strip()

            # ✅ Description
            desc_edit = table.cellWidget(row, 9)
            description = ""
            if desc_edit and isinstance(desc_edit, QTextEdit):
                description = desc_edit.toPlainText()
            elif desc_edit and isinstance(desc_edit, QLineEdit):
                description = desc_edit.text()

            return {
                "time_from": from_python_time,
                "time_to": to_python_time,
                "duration": duration,
                "main_phase": (
                    self._combo_value(table.cellWidget(row, 3))
                    if table.cellWidget(row, 3) else ""
                ),
                "main_code": main_code,
                "sub_code": (
                    self._combo_value(table.cellWidget(row, 5))
                    if table.cellWidget(row, 5) else ""
                ),
                "status": (
                    table.cellWidget(row, 6).currentText()
                    if table.cellWidget(row, 6) else ""
                ),
                "is_npt": is_npt,
                "contractor": contractor,
                "activity_description": description
            }
        except Exception as e:
            logger.error(f"Row extraction error at row {row}: {e}")
            raise
            
    def _calculate_duration_with_2400(self, from_time: DrillTime, to_time: DrillTime) -> float:
        """محاسبه دیرکرد با پشتیبانی از 24:00"""
        return to_time - from_time
        
    def load_report_dialog(self):
        well_id = self.current_well_id
        section_id = self.current_section_id

        if not well_id:
            self.status_manager.show_error("DailyReport", "Please select a well first")
            return
        if not section_id or section_id == -1:
            self.status_manager.show_error("DailyReport", "Please select a section first")
            return

        try:
            reports = self.db_manager.get_daily_reports_by_section(section_id)
            if not reports:
                self.status_manager.show_message("DailyReport", "No reports found for this section")
                return
            
            dialog = QDialog(self)
            dialog.setWindowTitle("📂 Load Report")
            dialog.setFixedSize(600, 400)
            layout = QVBoxLayout()
            
            table = QTableWidget(len(reports), 4)
            table.setHorizontalHeaderLabels(["Date", "Report #", "Rig Day", "Status"])
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setSelectionMode(QTableWidget.SingleSelection)
            
            for i, report in enumerate(reports):
                date_str = str(report.get("report_date", ""))
                table.setItem(i, 0, QTableWidgetItem(date_str))
                table.setItem(i, 1, QTableWidgetItem(str(report.get("report_number", ""))))
                table.setItem(i, 2, QTableWidgetItem(str(report.get("rig_day", ""))))
                table.setItem(i, 3, QTableWidgetItem(report.get("status", "")))
                # ذخیره ID در اولین ستون
                table.item(i, 0).setData(Qt.UserRole, report["id"])
            
            table.resizeColumnsToContents()
            table.horizontalHeader().setStretchLastSection(True)
            layout.addWidget(table)
            
            button_layout = QHBoxLayout()
            load_btn = QPushButton("📥 Load Selected")
            cancel_btn = QPushButton("❌ Cancel")
            
            load_btn.clicked.connect(lambda: self._load_selected_report_from_dialog(dialog, table))
            cancel_btn.clicked.connect(dialog.reject)
            
            button_layout.addWidget(load_btn)
            button_layout.addWidget(cancel_btn)
            button_layout.addStretch()
            layout.addLayout(button_layout)
            
            dialog.setLayout(layout)
            dialog.exec()
            
        except Exception as e:
            logger.error(f"Error loading reports dialog: {e}")
            self.status_manager.show_error("DailyReport", f"Error: {str(e)[:100]}")
            raise

    def _load_selected_report_from_dialog(self, dialog, table):
        selected_items = table.selectedItems()
        if not selected_items:
            self.status_manager.show_error("DailyReport", "Please select a report")
            return
        report_id = selected_items[0].data(Qt.UserRole)
        if report_id:
            self.load_report_by_id(report_id)
            dialog.accept()
            self.status_manager.show_success("DailyReport", "Report loaded")

    @editor_loaded()
    def load_report_by_id(self, report_id):
        self.current_report_id = report_id
        self.current_daily_report_id = report_id
        self._highlight_timeline()
        
        try:
            report_data = self.db_manager.get_daily_report_by_id(report_id)
            if not report_data:
                self.related_documents.set_report(None)
                self.status_manager.show_error("DailyReport", "Report not found")
                return False

            self.current_report = report_data
            self._loaded_report_display = {}
            self.current_well_id = report_data.get("well_id")
            self.current_section_id = report_data.get("section_id")

            self.report_date.setDate(report_data["report_date"])
            self.report_number.setValue(report_data.get("report_number") if report_data.get("report_number") is not None else 0)
            self.rig_day.setValue(report_data.get("rig_day") if report_data.get("rig_day") is not None else 0)
            self.depth_0000.setValue(report_data.get("depth_0000") if report_data.get("depth_0000") is not None else -1)
            self.depth_0600.setValue(report_data.get("depth_0600") if report_data.get("depth_0600") is not None else -1)
            self.depth_2400.setValue(report_data.get("depth_2400") if report_data.get("depth_2400") is not None else -1)
            self.mw_pcf.setValue(report_data.get("mw_pcf") if report_data.get("mw_pcf") is not None else self.mw_pcf.minimum())
            import textwrap
            raw_summary = report_data.get("summary", "") or ""
            if len(raw_summary) > 150:
                lines = textwrap.wrap(raw_summary, width=150, break_long_words=False, break_on_hyphens=False)
                self.summary_text.setPlainText("\n".join(lines))
            else:
                self.summary_text.setPlainText(report_data.get("summary", "") or "")
            status_value = str(report_data.get("status", "") or "")
            if status_value:
                idx = self.status_combo.findText(status_value)
                if idx >= 0:
                    self.status_combo.setCurrentIndex(idx)
                else:
                    self._set_unresolved_combo_value(self.status_combo, status_value)

            well_id = report_data.get("well_id")
            section_id = report_data.get("section_id")


            self.load_time_logs(report_id, self.time_24_table, is_morning=False)
            self.load_time_logs(report_id, self.morning_table, is_morning=True)

            self._loaded_report_display = self._collect_report_data(well_id, section_id)
            from core.editor_state import reset_form_edit_tracking
            reset_form_edit_tracking(self,
                          [(key, getattr(self, key)) for key in ("report_date", "report_number", "rig_day", "depth_0000", "depth_0600", "depth_2400", "mw_pcf")])
            self._update_workflow_controls()
            self.related_documents.set_report(report_id)
            # M153: a report loaded by this tab's own navigation is the loaded context (same well only).
            self.acknowledge_direct_load(report_data.get("well_id"), report_data.get("section_id"), report_id)
            self.status_manager.show_success("DailyReport", f"Report #{report_data.get('report_number', '')} loaded")
        except Exception as e:
            logger.error(f"Load report error: {e}")
            self.status_manager.show_error("DailyReport", f"Error loading report: {str(e)[:100]}")
            raise

    def load_time_logs(self, report_id, table, is_morning=False):
        table.setRowCount(0)
        session = self.db_manager.create_session()
        try:
            # Rows are saved in the order shown (delete + insert), so id order is
            # the user's order - explicit, not whatever order SQLite returns (M52).
            if is_morning:
                logs = session.query(TimeLogMorning).filter_by(report_id=report_id).order_by(TimeLogMorning.id).all()
            else:
                logs = session.query(TimeLog24H).filter_by(report_id=report_id).order_by(TimeLog24H.id).all()
            for log in logs:
                self.add_time_log_row(table, log)
            QTimer.singleShot(100, lambda: self._adjust_all_row_heights(table))
        except Exception as e:
            logger.error(f"Error loading time logs: {e}")
            raise
        finally:
            session.close()


    @require_permission("can_edit_reports")
    def create_daily_report_for_current_section(self):
        section_id = self.current_section_id
        if not section_id or section_id == -1:
            self.status_manager.show_error("DailyReport", "Please select a section first")
            return

        try:
            from dialogs.hierarchy_dialogs import NewDailyReportDialog
            dialog = NewDailyReportDialog(self.db_manager, self.parent_window, section_id)
            if dialog.exec():
                created_id = getattr(dialog, 'created_id', None)
                if created_id:
                    # M217: the operator chooses and confirms what is carried from the previous day.
                    if hasattr(dialog, 'copy_previous_cb') and dialog.copy_previous_cb.isChecked():
                        previous_id = getattr(dialog, 'previous_report_id', None)
                        if previous_id:
                            self._carry_into_new_report(previous_id, created_id)

                    # به‌روزرسانی SelectionManager
                    self.sel_manager.select_report(
                        created_id,
                        {"report_id": created_id, "section_id": section_id}
                    )

                    # به‌روزرسانی درخت
                    if hasattr(self.parent_window, 'populate_hierarchy'):
                        self.parent_window.populate_hierarchy()

                    # لود گزارش جدید
                    self.load_report_by_id(created_id)

                    self.status_manager.show_success(
                        "DailyReport", "Daily report created and loaded"
                    )
                else:
                    self.status_manager.show_error(
                        "DailyReport", "Failed to create report: no ID returned"
                    )
        except Exception as e:
            logger.error(f"Error creating daily report: {e}")
            self.status_manager.show_error("DailyReport", f"Error: {str(e)}")
                

    def populate_from_report(self, source_report_id: int):
        """
        پر کردن فرم از یک گزارش منبع (بدون تغییر current_report_id)
        برای کپی کردن از روز قبل در حین ایجاد گزارش جدید
        """
        session = self.db_manager.create_session()
        try:
            source = session.query(DailyReport).filter(DailyReport.id == source_report_id).first()
            if not source:
                return False
            
            # پر کردن فیلدهای هدر (عمق‌ها، خلاصه، روز ریگ)
            self.depth_0000.setValue(source.depth_2400 if source.depth_2400 is not None else -1)
            self.depth_0600.setValue(source.depth_2400 if source.depth_2400 is not None else -1)
            self.depth_2400.setValue(source.depth_2400 if source.depth_2400 is not None else -1)  # اختیاری
            self.summary_text.setPlainText(source.summary or "")
            # روز ریگ را یک روز افزایش می‌دهیم (چون روز جدید است)
            self.rig_day.setValue((source.rig_day or 0) + 1)
            
            # کپی Time Logs
            self.time_24_table.setRowCount(0)
            logs_24 = session.query(TimeLog24H).filter(TimeLog24H.report_id == source.id).all()
            for log in logs_24:
                self.add_time_log_row(self.time_24_table, log)
            
            self.morning_table.setRowCount(0)
            logs_morning = session.query(TimeLogMorning).filter(TimeLogMorning.report_id == source.id).all()
            for log in logs_morning:
                self.add_time_log_row(self.morning_table, log)
            
            self.update_statistics()
            return True
        except Exception as e:
            logger.error(f"Error in populate_from_report: {e}")
            return False
        finally:
            session.close()

    @require_permission("can_edit_reports")
    def copy_data_from_report(self, source_report_id: int, target_report_id: int, sections=(), *,
                              confirmed: bool = False, derive_header=()) -> bool:
        """M217: carry the chosen ``sections`` of an earlier report into ``target_report_id`` (with confirmation).

        Delegates to ``core.ddr_carry_forward.apply``: never-carried measurements are refused, rows already on
        the target day are never replaced, and the carry is stored with its lineage in one transaction.
        """
        from core import ddr_carry_forward as carry
        try:
            user_id, username = self.db._audit_actor() if hasattr(self.db, "_audit_actor") else (None, None)
            with self.db.session_scope() as session:
                carry.apply(session, source_report_id, target_report_id, sections, confirmed=confirmed,
                            derive_header=derive_header, actor={"user_id": user_id, "username": username})
            return True
        except carry.CarryForwardRefused as refusal:
            self.show_error(str(refusal))
            return False
        except Exception as e:
            logger.error("Carry-forward failed: %s", type(e).__name__)
            return False

    def _carry_into_new_report(self, previous_id, created_id) -> bool:
        from core import ddr_carry_forward as carry
        try:
            with self.db.session_scope() as session:
                plan = carry.plan(session, previous_id, created_id)
        except carry.CarryForwardRefused as refusal:
            self.status_manager.show_warning("DailyReport", str(refusal))
            return False
        choice = self._ask_carry_forward(plan)
        if choice is None:
            self.status_manager.show_message("DailyReport", "Nothing was carried forward", 3000)
            return False
        sections, header = choice
        if not self.copy_data_from_report(previous_id, created_id, sections, confirmed=True, derive_header=header):
            self.status_manager.show_warning("DailyReport", "Nothing was carried forward")
            return False
        self.status_manager.show_success("DailyReport", f"Carried {len(sections)} section(s) from the previous "
                                                         "report; confirm them under Day states…")
        return True

    def _ask_carry_forward(self, plan):
        """The operator's choice: ``(sections, derived header fields)`` or ``None`` (cancelled)."""
        from dialogs.carry_forward_dialog import CarryForwardDialog
        dialog = CarryForwardDialog(plan, self)
        if dialog.exec() != QDialog.Accepted or not dialog.confirmed():
            return None
        return dialog.selected_sections(), dialog.selected_header()

    def show_day_states(self):
        """M217: NEW / CARRIED / CONFIRMED / IMPORTED / DERIVED / MISSING per section of the open report."""
        from core import ddr_carry_forward as carry
        from dialogs.carry_forward_dialog import DayStatesDialog
        report_id = self.current_report_id
        if not report_id:
            self.show_error("Open a saved report first")
            return None
        with self.db.session_scope() as session:
            states = carry.section_states(session, report_id)
        dialog = DayStatesDialog(states, self)
        dialog.exec()
        if dialog.confirm_requested:
            carried = [k for k, e in states.items() if e["state"] == carry.CARRIED]
            user_id, username = self.db._audit_actor() if hasattr(self.db, "_audit_actor") else (None, None)
            with self.db.session_scope() as session:
                carry.confirm(session, report_id, carried, actor={"user_id": user_id, "username": username})
            self.show_success(f"{len(carried)} carried section(s) confirmed for this day")
        return states

    def value_states_dialog(self):
        """M272: the value-states dialog of the open (saved) report, or None with a message."""
        from dialogs.ddr_value_states_dialog import DdrValueStatesDialog
        report_id = self.current_report_id
        if not report_id:
            self.show_error("Open a saved report first")
            return None
        user_id, _username = self.db._audit_actor() if hasattr(self.db, "_audit_actor") else (None, None)
        # M295: typed values change the stored report; with unsaved form edits they stay disabled so a later
        # Save Report cannot overwrite them with the form's stale inputs.
        return DdrValueStatesDialog(self.db, report_id, self, user_id=user_id,
                                    allow_typed_values=not self._has_unsaved_edits())

    def after_value_states(self, dialog) -> None:
        """M295: reload the form when the dialog wrote typed values (the form must show the stored values)."""
        if dialog is not None and dialog.values_changed:
            self.load_report_by_id(dialog.report_id)

    def _value_states_clicked(self, _checked=False):
        dialog = self.value_states_dialog()
        if dialog is not None:
            dialog.exec()
            self.after_value_states(dialog)

    def hydraulics_check_dialog(self):
        """M314: the hydraulics-check dialog of the open (saved) report, or None with a message."""
        from dialogs.ddr_hydraulics_check_dialog import DdrHydraulicsCheckDialog
        report_id = self.current_report_id
        if not report_id:
            self.show_error("Open a saved report first")
            return None
        if self._has_unsaved_edits():
            self.show_error("Save the report first: the check reads the stored values")
            return None
        user_id, _username = self.db._audit_actor() if hasattr(self.db, "_audit_actor") else (None, None)
        return DdrHydraulicsCheckDialog(self.db, report_id, self, user_id=user_id)

    def _hydraulics_check_clicked(self, _checked=False):
        dialog = self.hydraulics_check_dialog()
        if dialog is not None:
            dialog.exec()

    # -------- متدهای کمکی برای سازگاری با سایر تب‌ها --------
    def set_current_report(self, report_id):
        """برای سازگاری با فراخوانی‌های خارجی."""
        self.load_report_by_id(report_id)

    def set_current_daily_report(self, daily_report_id):
        """برای سازگاری با سایر بخش‌ها."""
        self.current_daily_report_id = daily_report_id
        self.load_report_by_id(daily_report_id)

    def get_current_report_info(self):
        if self.current_daily_report_id:
            return {
                'id': self.current_daily_report_id,
                'report_number': self.report_number.value(),
                'report_date': self.report_date.date().toString('yyyy-MM-dd'),
                'well': self.current_well.get('name', '') if self.current_well else '',
                'section': self.current_section.get('name', '') if self.current_section else ''
            }
        return None

    def validate_tab_ownership(self):
        """اعتبارسنجی مالکیت تب‌ها با دیلی ریپورت جاری."""
        if self.current_report and self.current_well:
            rep_well_id = self.current_report.get('well_id')
            curr_well_id = self.current_well.get('id') if isinstance(self.current_well, dict) else getattr(self.current_well, 'id', None)
            if rep_well_id and curr_well_id and rep_well_id != curr_well_id:
                logger.warning(f"Report well_id ({rep_well_id}) does not match active well ({curr_well_id})")
                return False
        return True

    # -------- سایر متدهای کمکی (بدون تغییر) --------
    def update_statistics(self):
        try:
            total_time = 0.0
            total_npt = 0.0
            for row in range(self.time_24_table.rowCount()):
                duration_widget = self.time_24_table.cellWidget(row, 2)
                npt_widget = self.time_24_table.cellWidget(row, 7)
                if duration_widget and npt_widget:
                    try:
                        duration = float(duration_widget.text())
                        total_time += duration
                        if npt_widget.isChecked():
                            total_npt += duration
                    except (AttributeError, TypeError, ValueError):  # silent-ok: incomplete row excluded from totals
                        pass  # incomplete row — excluded from totals
            self.total_time_label.setText(f"Total Time: {total_time:.1f}h")
            self.total_npt_label.setText(f"NPT Time: {total_npt:.1f}h")
            if total_time > 0:
                productivity = ((total_time - total_npt) / total_time) * 100
                self.productivity_label.setText(f"Productivity: {productivity:.1f}%")
                if productivity >= 90:
                    color = "#27ae60"
                elif productivity >= 70:
                    color = "#f39c12"
                else:
                    color = "#e74c3c"
                self.productivity_label.setStyleSheet(f"""
                    QLabel {{
                        background-color: {color};
                        color: white;
                        border: 1px solid {color};
                        border-radius: 4px;
                        padding: 5px 10px;
                        font-weight: bold;
                    }}
                """)
        except Exception as e:
            logger.error(f"Error updating statistics: {e}")

    def update_char_counter(self):
        text = self.summary_text.toPlainText()
        char_count = len(text)
        self.char_counter.setText(f"{char_count}/2000 characters")
        if char_count > 1900:
            self.char_counter.setStyleSheet("color: #e74c3c; font-size: 10px;")
        elif char_count > 1500:
            self.char_counter.setStyleSheet("color: #f39c12; font-size: 10px;")
        else:
            self.char_counter.setStyleSheet("color: #7f8c8d; font-size: 10px;")

    def _depth_value(self, name):
        value = getattr(self, name).value()
        return value if value >= 0 else None

    def _depth_gain(self):
        start, end = self._depth_value("depth_0000"), self._depth_value("depth_2400")
        return end - start if start is not None and end is not None else None

    def calculate_depth_gained(self):
        depth_start = self._depth_value("depth_0000")
        depth_end = self._depth_value("depth_2400")
        if depth_start is None or depth_end is None:
            self.status_manager.show_error("DailyReport", "Depth gain: NOT ASSESSED (missing depth)")
            return
        if depth_end >= depth_start:
            gained = depth_end - depth_start
            self.status_manager.show_message("DailyReport", f"📈 Depth gained today: {gained:.2f} meters", 3000)
        else:
            self.status_manager.show_error("DailyReport", "End depth must be greater than start depth")

    @require_permission("can_edit_reports")
    def copy_previous_day(self, source_report_id=None):
        """M217: carry chosen sections of the previous report into this one, only after confirmation."""
        from core import ddr_carry_forward as carry
        well_id = self.current_well_id
        section_id = self.current_section_id

        if not well_id or not section_id:
            self.show_error("Well or section not selected")
            return False

        current_date = self.report_date.date().toPython()
        previous_date = current_date - timedelta(days=1)
        with self.db.session_scope() as session:
            if source_report_id is None:
                prev_report = session.query(DailyReport).filter(
                    DailyReport.well_id == well_id,
                    DailyReport.section_id == section_id,
                    DailyReport.report_date == previous_date
                ).one_or_none()
            else:
                prev_report = session.query(DailyReport).filter(
                    DailyReport.id == source_report_id, DailyReport.well_id == well_id).one_or_none()
            prev_id, prev_number = (prev_report.id, prev_report.report_number) if prev_report else (None, None)
        if prev_id is None:
            self.show_message("No previous report found", 3000)
            return False
        if not self.current_report_id:
            self.save_report()                       # the target day must exist before anything is carried
        if not self.current_report_id:
            return False
        target_id = self.current_report_id
        try:
            with self.db.session_scope() as session:
                plan = carry.plan(session, prev_id, target_id)
        except carry.CarryForwardRefused as refusal:
            self.show_error(str(refusal))
            return False
        choice = self._ask_carry_forward(plan)
        if choice is None:
            self.show_message("Nothing was carried forward", 3000)
            return False
        sections, header = choice
        if not self.copy_data_from_report(prev_id, target_id, sections, confirmed=True, derive_header=header):
            return False
        self.load_report_by_id(target_id)
        self.show_success(f"Carried {len(sections)} section(s) from Report #{prev_number}; "
                          "they stay CARRIED until confirmed (Day states…)")
        return True

    def new_report(self):
        """پاک کردن فرم برای گزارش جدید"""
        if self._has_unsaved_edits() and not self.confirm_discard_edits():
            return False
        self._empty_report_form()
        self.status_manager.show_success("DailyReport", "📝 New report ready")

    def _empty_report_form(self):
        """Empty the report form (M102: also used when the loaded report leaves the selected context)."""
        self.current_report = None
        self.current_report_id = None
        self.related_documents.set_report(None)
        self.current_daily_report_id = None
        self.report_date.setDate(QDate.currentDate())
        self.report_number.setValue(1)
        self.rig_day.setValue(1)
        self.depth_0000.setValue(-1)
        self.depth_0600.setValue(-1)
        self.depth_2400.setValue(-1)
        self.mw_pcf.setValue(self.mw_pcf.minimum())
        self.summary_text.clear()
        self.status_combo.setCurrentText("Draft")
        self.time_24_table.setRowCount(0)
        self.morning_table.setRowCount(0)
        # اضافه کردن یک ردیف خالی
        self.add_time_log_row(self.time_24_table)
        self.add_time_log_row(self.morning_table)

    @require_permission("can_export")
    def print_report(self):
        if not self.current_report:
            self.status_manager.show_error("DailyReport", "No report to print")
            return
        try:
            printer = QPrinter()
            dialog = QPrintDialog(printer, self)
            if dialog.exec():
                html = self.create_print_html()
                from PySide6.QtGui import QTextDocument
                document = QTextDocument()
                document.setHtml(html)
                document.print_(printer)
                self.status_manager.show_success("DailyReport", "🖨️ Report sent to printer")
        except Exception as e:
            logger.error(f"Error printing: {e}")
            self.status_manager.show_error("DailyReport", f"Print error: {str(e)[:100]}")

    def create_print_html(self):
        well_name = 'Unknown'
        if self.current_well:
            if isinstance(self.current_well, dict):
                well_name = self.current_well.get('name', 'Unknown')
            elif hasattr(self.current_well, 'name'):
                well_name = self.current_well.name

        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial; margin: 20px; }}
                h1 {{ color: #2c3e50; }}
                table {{ border-collapse: collapse; width: 100%; }}
                th, td {{ border: 1px solid #ddd; padding: 8px; }}
                th {{ background-color: #f2f2f2; }}
            </style>
        </head>
        <body>
            <h1>Daily Drilling Report</h1>
            <p><strong>Well:</strong> {well_name}</p>
            <p><strong>Date:</strong> {self.report_date.date().toString('yyyy-MM-dd')}</p>
            <p><strong>Report #:</strong> {self.report_number.value()}</p>
            <p><strong>Rig Day:</strong> {self.rig_day.value()}</p>
            <p><strong>Depth @ 00:00:</strong> {fmt_num(self._depth_value("depth_0000"), 1, default=None)} m</p>
            <p><strong>Depth @ 06:00:</strong> {fmt_num(self._depth_value("depth_0600"), 1, default=None)} m</p>
            <p><strong>Depth @ 24:00:</strong> {fmt_num(self._depth_value("depth_2400"), 1, default=None)} m</p>
            <p><strong>DDR Header MW (PCF):</strong> {fmt_num(None if self.mw_pcf.value() <= self.mw_pcf.minimum() else self.mw_pcf.value(), 1, default=None)}</p>
            <p><em>This header remark measurement is distinct from W3 Mud Properties MW (PCF).</em></p>
            <h2>Summary</h2>
            <p>{self.summary_text.toPlainText()}</p>
        </body>
        </html>
        """
        return html

    def on_tab_changed(self, index):
        tab_names = ["24 Hours", "Morning Tour"]
        if 0 <= index < len(tab_names):
            self.status_manager.show_message("DailyReport", f"Viewing: {tab_names[index]}", 1000)

    def save_data(self):
        if not self.current_well:
            self.status_manager.show_message("DailyReportWidget", "No well selected", 2000)
            return False
        return self.save_report()

    def _update_workflow_controls(self):
        """Reflect the real workflow state + permissions in the UI controls.

        Buttons are enabled only when the transition is structurally valid AND
        the current user is authorized. Body widgets are locked when the report
        state is not editable. This mirrors the backend rules; the backend
        remains the authority that actually rejects illegitimate calls.
        """
        from core.report_lifecycle import allowed_actions, is_editable, ACTION_PERMISSION
        status = (self.current_report or {}).get("status") if self.current_report else None
        has_report = bool(self.current_report_id)
        actions = set(allowed_actions(status)) if has_report else set()

        def gate(action):
            return (action in actions
                    and permissions.has_permission(ACTION_PERMISSION[action]))

        if hasattr(self, "submit_btn"):
            self.submit_btn.setEnabled(gate("submit"))
        if hasattr(self, "approve_btn"):
            self.approve_btn.setEnabled(gate("approve"))
        if hasattr(self, "reject_btn"):
            self.reject_btn.setEnabled(gate("reject"))
        if hasattr(self, "history_btn"):
            self.history_btn.setEnabled(has_report)

        editable = has_report and is_editable(status) and permissions.has_permission("can_edit_reports")
        if hasattr(self, "save_btn"):
            self.save_btn.setEnabled(editable or not has_report)

    def _show_report_history(self):
        if not self.current_report_id:
            self.show_warning("Select a report first")
            return
        try:
            from dialogs.report_history_dialog import ReportHistoryDialog
            dialog = ReportHistoryDialog(self.db_manager, self.current_report_id, self)
            dialog.exec()
        except Exception as exc:
            logger.error("Show report history failed: %s", exc, exc_info=True)
            self.show_error(str(exc))

    def _run_transition(self, action, comment="", success_message=""):
        """Drive one lifecycle action through the atomic backend boundary.

        The backend is authoritative: it validates the transition, permission,
        comment, and well/section ownership, then writes status + revision +
        approval action in one transaction. The UI only reflects the outcome.
        """
        if not self.current_report_id:
            self.show_warning("Select a report first")
            return False
        result = self.db_manager.transition_report(
            self.current_report_id, action,
            has_permission=permissions.has_permission,
            user_id=permissions.user_id, comment=comment,
            expected_well_id=self.current_well_id,
            expected_section_id=self.current_section_id,
        )
        if result.ok:
            self.load_report_by_id(self.current_report_id)
            self.show_success(success_message or f"Report {action} succeeded")
            return True
        # Explicit, non-coercing feedback per outcome.
        from core.report_lifecycle import LifecycleOutcome
        if result.outcome == LifecycleOutcome.PERMISSION_DENIED:
            self.show_warning(result.message)
        elif result.outcome in (LifecycleOutcome.VALIDATION_ERROR,
                                LifecycleOutcome.INVALID_TRANSITION,
                                LifecycleOutcome.CONTEXT_ERROR,
                                LifecycleOutcome.NOT_FOUND):
            self.show_warning(result.message)
        else:
            self.show_error(result.message)
        return False

    @require_permission("can_edit_reports")
    def submit_report(self):
        return self._run_transition("submit", success_message="Report submitted for review")

    def _reject_with_comment(self):
        comment, ok = QInputDialog.getMultiLineText(self, "Reject Report", "Reason:")
        if ok:
            self.reject_report(comment)

    @require_permission("can_approve_reports")
    def approve_report(self, comment=""):
        return self._run_transition("approve", comment=comment,
                                    success_message="Report approved")

    def finalize_report(self, comment=""):
        return self._run_transition("finalize", comment=comment,
                                    success_message="Report finalized")

    @require_permission("can_approve_reports")
    def reject_report(self, comment=""):
        if not (comment or "").strip():
            self.show_warning("A rejection comment is required")
            return False
        return self._run_transition("reject", comment=comment,
                                    success_message="Report rejected")

    def refresh(self):
        if self.current_report_id:
            self.load_report_by_id(self.current_report_id)
        self.status_manager.show_success("DailyReport", "Data refreshed")

    def _add_activity_dialog(self, table):
        """اضافه کردن فعالیت با دیالوگ حرفه‌ای"""
        from dialogs.daily_report_dialogs import AddActivityDialog

        # آخرین زمان
        prev_time = "06:00"
        if table.rowCount() > 0:
            last_row = table.rowCount() - 1
            to_widget = table.cellWidget(last_row, 1)
            if to_widget and hasattr(to_widget, 'get_display_string'):
                prev_time = to_widget.get_display_string()
            elif to_widget and hasattr(to_widget, 'get_time'):
                h, m, is24 = to_widget.get_time()
                prev_time = "24:00" if is24 else f"{h:02d}:{m:02d}"

        dlg = AddActivityDialog(self, prev_time=prev_time)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                # ساخت یک شبه‌آبجکت برای add_time_log_row
                class LogData:
                    pass
                log = LogData()
                
                # Parse time strings
                # Kept from the former unused parse: a non-text time still raises here, as before.
                data['time_from'].split(':')
                data['time_to'].split(':')
                
                log.time_from = data['time_from']
                log.time_to = data['time_to']
                log.duration = data['duration']
                log.main_phase = data['main_phase']
                log.main_code = data['main_code']
                log.sub_code = data['sub_code']
                log.status = data['status']
                log.is_npt = data['is_npt']
                log.contractor = data.get('contractor', '')
                log.activity_description = data['description']

                self.add_time_log_row(table, log)
                self.update_statistics()
                self.show_message(f"Activity added: {data['main_code'][:30]}")

    @require_permission("can_export")
    def _export_ddr_pdf(self):
        """اکسپورت DDR حرفه‌ای"""
        if not self.current_report_id:
            if not self.save_report():
                return

        well_name = ""
        if self.current_well and isinstance(self.current_well, dict):
            well_name = self.current_well.get('name', 'Unknown')

        rd = self.report_date.date().toString('yyyy-MM-dd')

        filename, selected_filter = QFileDialog.getSaveFileName(
            self, "Export DDR",
            f"DDR_{well_name}_{rd}.pdf",
            "PDF (*.pdf);;HTML (*.html);;Excel (*.xlsx)"
        )
        if not filename:
            return

        try:
            from core.report_engine import DDRReportEngine

            engine = DDRReportEngine(self.db_manager)

            if "html" in selected_filter.lower():
                fmt = "html"
            elif "xlsx" in selected_filter.lower():
                fmt = "excel"
            else:
                fmt = "pdf"

            success = engine.generate(
                self.current_report_id, filename, format=fmt
            )

            if success:
                self.status_manager.show_success(
                    "DailyReport", f"DDR exported: {filename}"
                )
                if os.name == 'nt':
                    os.startfile(filename)
            else:
                self.status_manager.show_error(
                    "DailyReport", "Export failed"
                )

        except Exception as e:
            logger.error(f"DDR export error: {e}")
            self.status_manager.show_error(
                "DailyReport", f"Export error: {str(e)}"
            )
    @require_permission("can_export")
    def _export_ddr_html(self, filename):
        """Fallback: اکسپورت HTML"""
        try:
            well_name = ""
            if self.current_well and isinstance(self.current_well, dict):
                well_name = self.current_well.get('name', 'Unknown')

            html = f"""<html><head><style>
            body {{ font-family: Arial; font-size: 10pt; margin: 20px; }}
            h1 {{ color: #2c3e50; border-bottom: 2px solid #3498db; }}
            table {{ border-collapse: collapse; width: 100%; margin: 10px 0; }}
            th {{ background: #2c3e50; color: white; padding: 5px; }}
            td {{ border: 1px solid #ddd; padding: 4px; }}
            </style></head><body>
            <h1>Daily Drilling Report</h1>
            <p>Well: {well_name} | Date: {self.report_date.date().toString('yyyy-MM-dd')} | 
            Report #: {self.report_number.value()} | Rig Day: {self.rig_day.value()} | 
            Status: {(self.current_report or {}).get('status', 'Draft')}</p>
            <h2>Depth Summary</h2>
            <p>00:00: {fmt_num(self._depth_value("depth_0000"), 1, default=None)}m | 06:00: {fmt_num(self._depth_value("depth_0600"), 1, default=None)}m |
            24:00: {fmt_num(self._depth_value("depth_2400"), 1, default=None)}m | Progress: {fmt_num(self._depth_gain(), 1, default=None)}m</p>
            <h2>Operations</h2>
            <table><tr><th>From</th><th>To</th><th>Hrs</th><th>Phase</th><th>Code</th><th>NPT</th><th>Description</th></tr>
            """

            for row in range(self.time_24_table.rowCount()):
                from_w = self.time_24_table.cellWidget(row, 0)
                to_w = self.time_24_table.cellWidget(row, 1)
                dur_w = self.time_24_table.cellWidget(row, 2)
                phase_w = self.time_24_table.cellWidget(row, 3)
                npt_w = self.time_24_table.cellWidget(row, 7)
                desc_w = self.time_24_table.cellWidget(row, 9)

                time_from = from_w.get_display_string() if from_w and hasattr(from_w, 'get_display_string') else ""
                time_to = to_w.get_display_string() if to_w and hasattr(to_w, 'get_display_string') else ""
                duration = dur_w.text() if dur_w and isinstance(dur_w, QLabel) else ""
                phase = phase_w.currentText() if phase_w and isinstance(phase_w, QComboBox) else ""
                is_npt = npt_w.isChecked() if npt_w and isinstance(npt_w, QCheckBox) else False
                desc = desc_w.toPlainText() if desc_w and hasattr(desc_w, 'toPlainText') else ""

                npt_style = "background: #fadbd8;" if is_npt else ""
                html += f'<tr style="{npt_style}"><td>{time_from}</td><td>{time_to}</td>'
                html += f'<td>{duration}</td><td>{phase}</td><td></td>'
                html += f'<td>{"⚠️" if is_npt else ""}</td><td>{desc}</td></tr>'

            html += f"""</table>
            <h2>Summary</h2>
            <p>{self.summary_text.toPlainText()}</p>
            <hr><p style="color:#999; font-size:8pt;">Generated by DrillMaster</p>
            </body></html>"""

            with open(filename, 'w', encoding='utf-8') as f:
                f.write(html)

            self.status_manager.show_success("DailyReport", f"HTML exported: {filename}")
            import os
            if os.name == 'nt':
                os.startfile(filename)

        except Exception as e:
            logger.error(f"HTML export error: {e}")