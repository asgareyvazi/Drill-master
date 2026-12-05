# tabs/w11_Export.py
"""
Export Center - مرکز تمام خروجی‌ها
"""
import os
import logging
from datetime import datetime

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from core.base_tab import DrillTabBase
from core.export_jobs import ExportJob, extension_for, plan_batch

logger = logging.getLogger(__name__)
# ==================== Main Export Widget ====================
class ExportWidget(DrillTabBase):
    """Export Center حرفه‌ای - مرکز تمام خروجی‌ها"""

    def __init__(self, db_manager=None, parent=None):
        super().__init__("ExportWidget", db_manager, parent)
        self.db = db_manager
        self._current_well_id = None
        # One export at a time, generated in a worker thread (core.export_jobs).
        self._export_worker = None
        self._export_buttons = []
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)

        self.tab_widget = QTabWidget()
        self.tab_widget.setStyleSheet("""
            QTabBar::tab {
                padding: 10px 18px; font-size: 11pt; font-weight: bold;
            }
            QTabBar::tab:selected {
                background: #2c3e50; color: white; border-radius: 4px;
            }
            QTabBar::tab:!selected { background: #ecf0f1; color: #555; }
        """)

        self.tab_widget.addTab(self._create_ddr_tab(), "📅 Daily Report")
        self.tab_widget.addTab(self._create_eowr_tab(), "📑 End of Well")
        self.tab_widget.addTab(self._create_npt_tab(), "⏱️ NPT Report")
        self.tab_widget.addTab(self._create_cost_tab(), "💰 Cost Report")
        self.tab_widget.addTab(self._create_plan_tab(), "📋 Drilling Plan")
        self.tab_widget.addTab(self._create_batch_tab(), "📦 Batch Export")
        self.tab_widget.addTab(self._create_package_tab(), "🗂️ End-of-well package")   # M135

        # M93: every report carries scope, sources, revisions, methods and the UNSIGNED label;
        # the document text direction is chosen here for all report kinds.
        direction_row = QHBoxLayout()
        direction_row.addWidget(QLabel("Document direction:"))
        self.direction_combo = QComboBox()
        self.direction_combo.addItem("Left-to-right (LTR)", "ltr")
        self.direction_combo.addItem("Right-to-left (RTL)", "rtl")
        direction_row.addWidget(self.direction_combo)
        provenance = QLabel("Reports include a provenance section (scope, sources, revisions, methods) and are "
                            "labelled UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED.")
        provenance.setWordWrap(True)
        direction_row.addWidget(provenance, 1)
        layout.addLayout(direction_row)
        layout.addWidget(self.tab_widget)

    # ==================== Well Selection Header ====================
    def _well_header(self, title, color="#2c3e50"):
        """هدر مشترک برای همه تب‌ها"""
        header = QWidget()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 5)

        lbl = QLabel(title)
        lbl.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {color}; "
            f"padding: 6px; background: {color}15; "
            f"border-left: 4px solid {color}; border-radius: 3px;"
        )
        hl.addWidget(lbl)

        hl.addWidget(QLabel("Well:"))
        combo = QComboBox()
        combo.setMinimumWidth(250)
        hl.addWidget(combo)

        refresh = QPushButton("🔄")
        refresh.setFixedWidth(30)
        refresh.clicked.connect(lambda: self._load_wells_into(combo))
        hl.addWidget(refresh)
        hl.addStretch()

        self._load_wells_into(combo)
        return header, combo

    def _load_wells_into(self, combo):
        combo.clear()
        if self.db:
            h = self.db.get_hierarchy()
            for c in h:
                for p in c.get("projects", []):
                    for w in p.get("wells", []):
                        combo.addItem(f"{w['name']} ({p['name']})", w["id"])
            current_id = self.sel_manager.current_well_id
            if current_id is not None:
                index = combo.findData(current_id)
                if index >= 0:
                    combo.setCurrentIndex(index)

    def _scope_hint(self, plan_level=False):
        """Whole-well scope banner for well-level report tabs (EOWR/NPT/Cost/Plan).

        These engines query by well_id across every wellbore/sidetrack, so the
        output is a whole-well aggregate. DDR is report-scoped and gets no banner.
        """
        text = ("Scope: Whole-Well (Well-Level Plan)" if plan_level
                else "Scope: Whole-Well Aggregate — spans all wellbores/sidetracks")
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #7f8c8d; font-size: 10px; font-style: italic; padding: 0 6px;")
        return lbl

    def direction(self) -> str:
        combo = getattr(self, "direction_combo", None)
        return combo.currentData() if combo is not None else "ltr"

    def _format_selector(self):
        """ساخت انتخابگر فرمت"""
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(QLabel("Format:"))
        combo = QComboBox()
        combo.addItems(["PDF", "HTML", "Excel", "CSV", "JSON"])
        hl.addWidget(combo)
        hl.addStretch()
        return w, combo

    def _watermark_input(self):
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(QLabel("Watermark:"))
        inp = QLineEdit()
        inp.setPlaceholderText("Draft / Confidential / Final")
        inp.setMaximumWidth(200)
        hl.addWidget(inp)
        hl.addStretch()
        return w, inp

    # ==================== 1. DDR Tab ====================
    def _create_ddr_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.ddr_well = self._well_header(
            "📅 Daily Drilling Report Export", "#3498db"
        )
        layout.addWidget(header)

        # Report selector
        rl = QHBoxLayout()
        rl.addWidget(QLabel("Report:"))
        self.ddr_report_combo = QComboBox()
        self.ddr_report_combo.setMinimumWidth(300)
        rl.addWidget(self.ddr_report_combo)
        load_btn = QPushButton("📂 Load Reports")
        load_btn.clicked.connect(self._load_ddr_reports)
        rl.addWidget(load_btn)
        rl.addStretch()
        layout.addLayout(rl)

        fmt_w, self.ddr_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        wm_w, self.ddr_watermark = self._watermark_input()
        layout.addWidget(wm_w)

        # Preview
        self.ddr_preview = QTextEdit()
        self.ddr_preview.setReadOnly(True)
        self.ddr_preview.setMaximumHeight(150)
        self.ddr_preview.setStyleSheet(
            "font-size: 9px; background: #f9f9f9;"
        )
        layout.addWidget(QLabel("Preview:"))
        layout.addWidget(self.ddr_preview)

        # Buttons
        bl = QHBoxLayout()
        preview_btn = QPushButton("👁️ Preview")
        preview_btn.clicked.connect(self._preview_ddr)
        bl.addWidget(preview_btn)
        export_btn = QPushButton("🚀 Export DDR")
        export_btn.setStyleSheet(
            "background: #3498db; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_ddr)
        self._export_buttons.append(export_btn)
        bl.addWidget(export_btn)
        bl.addStretch()
        layout.addLayout(bl)

        self.ddr_status = QLabel("Select a well and report")
        self.ddr_status.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.ddr_status)
        layout.addStretch()

        self.ddr_well.currentIndexChanged.connect(self._load_ddr_reports)
        return tab

    def _load_ddr_reports(self):
        self.ddr_report_combo.clear()
        self.ddr_preview.clear()            # M102: a preview never outlives its report list
        well_id = self.ddr_well.currentData()
        if not well_id or not self.db:
            return
        reports = self.db.get_daily_reports_by_well(well_id)
        for r in reports:
            self.ddr_report_combo.addItem(
                f"#{r.get('report_number','')} - {r.get('report_date','')}",
                r["id"]
            )

    def _preview_ddr(self):
        rid = self.ddr_report_combo.currentData()
        self.ddr_preview.clear()
        if not rid:
            return
        r = self.db.get_daily_report_by_id(rid)
        if r:
            self.ddr_preview.setPlainText(
                f"Report #{r.get('report_number','')} | "
                f"Date: {r.get('report_date','')} | "
                f"Day: {r.get('rig_day','')} | "
                f"Depth: {r.get('depth_2400',0)} m\n"
                f"Status: {r.get('status','')}\n"
                f"Summary: {(r.get('summary','') or '')[:200]}"
            )

    def _export_ddr(self):
        target = self.ddr_report_combo.currentData()
        if not target:
            QMessageBox.warning(self, "Warning", "Select a report.")
            return
        fmt = self.ddr_fmt.currentText().lower()
        ext = extension_for(fmt)
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export DDR",
            f"DDR_{datetime.now().strftime('%Y%m%d')}{ext}",
            f"Files (*{ext})"
        )
        if not fn:
            return
        job = ExportJob("ddr", "DDR", fn, target, fmt, watermark=self.ddr_watermark.text(),
                        direction=self.direction())
        self._start_single_export(job, self.ddr_status)

    # ==================== 2. EOWR Tab ====================
    def _create_eowr_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.eowr_well = self._well_header(
            "📑 End of Well Report", "#27ae60"
        )
        layout.addWidget(header)
        layout.addWidget(self._scope_hint())

        fmt_w, self.eowr_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        wm_w, self.eowr_watermark = self._watermark_input()
        layout.addWidget(wm_w)

        # M465: optional period scope (unchecked = whole well, the historical behaviour)
        pr = QHBoxLayout()
        self.eowr_period = QCheckBox("Limit to period (dated records only)")
        pr.addWidget(self.eowr_period)
        pr.addWidget(QLabel("From:"))
        self.eowr_from = QDateEdit()
        self.eowr_from.setCalendarPopup(True)
        self.eowr_from.setDate(QDate.currentDate().addDays(-30))
        pr.addWidget(self.eowr_from)
        pr.addWidget(QLabel("To:"))
        self.eowr_to = QDateEdit()
        self.eowr_to.setCalendarPopup(True)
        self.eowr_to.setDate(QDate.currentDate())
        pr.addWidget(self.eowr_to)
        pr.addStretch()
        for w in (self.eowr_from, self.eowr_to):
            w.setEnabled(False)
            self.eowr_period.toggled.connect(w.setEnabled)
        layout.addLayout(pr)

        export_btn = QPushButton("🚀 Generate EOWR")
        export_btn.setStyleSheet(
            "background: #27ae60; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_eowr)
        self._export_buttons.append(export_btn)
        layout.addWidget(export_btn)

        self.eowr_status = QLabel("Select a well")
        self.eowr_status.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.eowr_status)
        layout.addStretch()
        return tab

    def _export_eowr(self):
        target = self.eowr_well.currentData()
        if not target:
            QMessageBox.warning(self, "Warning", "Select a well.")
            return
        fmt = self.eowr_fmt.currentText().lower()
        args = ()
        if self.eowr_period.isChecked():
            date_from, date_to = self.eowr_from.date().toPython(), self.eowr_to.date().toPython()
            if date_from > date_to:
                QMessageBox.warning(self, "Warning", "The EOWR period starts after it ends.")
                return
            args = ((date_from, date_to),)
        ext = extension_for(fmt)
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export EOWR",
            f"EOWR_{datetime.now().strftime('%Y%m%d')}{ext}",
            f"Files (*{ext})"
        )
        if not fn:
            return
        job = ExportJob("eowr", "EOWR", fn, target, fmt, args=args, watermark=self.eowr_watermark.text(),
                        direction=self.direction())
        self._start_single_export(job, self.eowr_status)

    # ==================== 3. NPT Tab ====================
    def _create_npt_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.npt_well = self._well_header(
            "⏱️ NPT Summary Report", "#e74c3c"
        )
        layout.addWidget(header)
        layout.addWidget(self._scope_hint())

        # Date range
        dr = QHBoxLayout()
        dr.addWidget(QLabel("From:"))
        self.npt_from = QDateEdit()
        self.npt_from.setCalendarPopup(True)
        self.npt_from.setDate(QDate.currentDate().addDays(-90))
        dr.addWidget(self.npt_from)
        dr.addWidget(QLabel("To:"))
        self.npt_to = QDateEdit()
        self.npt_to.setCalendarPopup(True)
        self.npt_to.setDate(QDate.currentDate())
        dr.addWidget(self.npt_to)
        dr.addStretch()
        layout.addLayout(dr)

        fmt_w, self.npt_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        export_btn = QPushButton("🚀 Generate NPT Report")
        export_btn.setStyleSheet(
            "background: #e74c3c; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_npt)
        self._export_buttons.append(export_btn)
        layout.addWidget(export_btn)

        self.npt_status = QLabel("Select a well and date range")
        self.npt_status.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.npt_status)
        layout.addStretch()
        return tab

    def _export_npt(self):
        target = self.npt_well.currentData()
        if not target:
            QMessageBox.warning(self, "Warning", "Select a well.")
            return
        fmt = self.npt_fmt.currentText().lower()
        ext = extension_for(fmt)
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export NPT Report",
            f"NPT_{datetime.now().strftime('%Y%m%d')}{ext}",
            f"Files (*{ext})"
        )
        if not fn:
            return
        date_from = self.npt_from.date().toPython()
        date_to = self.npt_to.date().toPython()
        job = ExportJob("npt", "NPT", fn, target, fmt, args=(date_from, date_to), direction=self.direction())
        self._start_single_export(job, self.npt_status)

    # ==================== 4. Cost Tab ====================
    def _create_cost_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.cost_well = self._well_header(
            "💰 Cost Analysis Report", "#f39c12"
        )
        layout.addWidget(header)
        layout.addWidget(self._scope_hint())

        # Optional day-rate PROJECTION inputs. Left at 0 (the default), the
        # report shows stored ACTUAL cost from CostRecord. A non-zero rate adds
        # an explicitly-labelled projection alongside — it never replaces or is
        # presented as actual cost (§12/§27).
        rl = QHBoxLayout()
        rl.addWidget(QLabel("Rig Rate ($/day, optional projection):"))
        self.cost_rig_rate = QDoubleSpinBox()
        self.cost_rig_rate.setRange(0, 999999)
        self.cost_rig_rate.setValue(0)
        self.cost_rig_rate.setPrefix("$ ")
        rl.addWidget(self.cost_rig_rate)
        rl.addWidget(QLabel("Spread ($/day):"))
        self.cost_spread = QDoubleSpinBox()
        self.cost_spread.setRange(0, 999999)
        self.cost_spread.setValue(0)
        self.cost_spread.setPrefix("$ ")
        rl.addWidget(self.cost_spread)
        rl.addStretch()
        layout.addLayout(rl)
        note = QLabel("Leave rates at 0 to report stored actual cost only.")
        note.setStyleSheet("color: #b9770e; font-size: 9px;")
        layout.addWidget(note)

        fmt_w, self.cost_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        export_btn = QPushButton("🚀 Generate Cost Report")
        export_btn.setStyleSheet(
            "background: #f39c12; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_cost)
        self._export_buttons.append(export_btn)
        layout.addWidget(export_btn)

        self.cost_status = QLabel("Select a well")
        self.cost_status.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.cost_status)
        layout.addStretch()
        return tab

    def _export_cost(self):
        target = self.cost_well.currentData()
        if not target:
            QMessageBox.warning(self, "Warning", "Select a well.")
            return
        fmt = self.cost_fmt.currentText().lower()
        ext = extension_for(fmt)
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export Cost Report",
            f"Cost_{datetime.now().strftime('%Y%m%d')}{ext}",
            f"Files (*{ext})"
        )
        if not fn:
            return
        # A rate of 0 means "no projection" — pass None so the report shows
        # stored actual cost instead of a fabricated $0 daily projection.
        rig = self.cost_rig_rate.value() or None
        spread = self.cost_spread.value() or None
        if rig is None or spread is None:
            rig = spread = None
        job = ExportJob("cost", "Cost", fn, target, fmt, args=(rig, spread), direction=self.direction())
        self._start_single_export(job, self.cost_status)

    # ==================== 5. Plan Tab ====================
    def _create_plan_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.plan_well = self._well_header(
            "📋 Drilling Plan Report", "#9b59b6"
        )
        layout.addWidget(header)
        layout.addWidget(self._scope_hint(plan_level=True))

        fmt_w, self.plan_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        export_btn = QPushButton("🚀 Generate Plan Report")
        export_btn.setStyleSheet(
            "background: #9b59b6; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_plan)
        self._export_buttons.append(export_btn)
        layout.addWidget(export_btn)

        self.plan_status = QLabel("Select a well with a saved plan")
        self.plan_status.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.plan_status)
        layout.addStretch()
        return tab

    def _export_plan(self):
        target = self.plan_well.currentData()
        if not target:
            QMessageBox.warning(self, "Warning", "Select a well.")
            return
        fmt = self.plan_fmt.currentText().lower()
        ext = extension_for(fmt)
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export Plan Report",
            f"Plan_{datetime.now().strftime('%Y%m%d')}{ext}",
            f"Files (*{ext})"
        )
        if not fn:
            return
        job = ExportJob("plan", "Plan", fn, target, fmt, direction=self.direction())
        self._start_single_export(job, self.plan_status)

    # ==================== 6. Batch Tab ====================
    def _create_batch_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header, self.batch_well = self._well_header(
            "📦 Batch Export - All Reports - Professional", "#2c3e50"
        )
        layout.addWidget(header)
        layout.addWidget(self._scope_hint())

        # Professional export info
        info = QLabel(
            "Professional Export includes:\n"
            "• Company, Project, Field, Well, Section, Report Number, Report Date, Revision (stored report revision, or none recorded), Status, names as recorded, approval workflow record (not a signature), Generated At UTC, Timezone, Units, Data Quality, Audit ID\n"
            "• Excel: Provenance, 16 core sheets (Executive Summary … Raw Data), Mud Chemicals and the report sections\n"
            "• PDF: label banner, metadata, names as recorded (not an approval), data quality, provenance\n"
            "• Text direction follows the LTR/RTL choice; UNSIGNED — NOT RELEASE-APPROVED — NOT FIELD-ACCEPTED\n"
            "• Atomic transaction for export data collection, no fake defaults"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #555; font-size: 10px; padding: 8px; background: #eaf2f8; border-radius: 4px;")
        layout.addWidget(info)

        # Checkboxes
        cb_layout = QHBoxLayout()
        self.batch_ddr = QCheckBox("📅 All DDRs")
        self.batch_ddr.setChecked(True)
        self.batch_eowr = QCheckBox("📑 EOWR")
        self.batch_eowr.setChecked(True)
        self.batch_npt = QCheckBox("⏱️ NPT")
        self.batch_npt.setChecked(True)
        self.batch_cost = QCheckBox("💰 Cost")
        self.batch_cost.setChecked(True)
        self.batch_plan = QCheckBox("📋 Plan")
        self.batch_plan.setChecked(True)
        self.batch_professional = QCheckBox("🌟 Professional (16 core sheets + sections)")
        self.batch_professional.setChecked(True)
        self.batch_professional_per_report = QCheckBox("Professional workbook per report")   # M110
        self.batch_professional_per_report.setToolTip(
            "Also write one report-scoped workbook (own revision and provenance) for every daily report.")
        self.batch_professional.setStyleSheet("font-weight: bold; color: #27ae60;")
        for cb in [self.batch_ddr, self.batch_eowr, self.batch_npt,
                    self.batch_cost, self.batch_plan, self.batch_professional,
                    self.batch_professional_per_report]:
            cb_layout.addWidget(cb)
        cb_layout.addStretch()
        layout.addLayout(cb_layout)

        fmt_w, self.batch_fmt = self._format_selector()
        layout.addWidget(fmt_w)

        export_btn = QPushButton("🚀 Export All Selected - Professional")
        export_btn.setStyleSheet(
            "background: #2c3e50; color: white; font-weight: bold; "
            "padding: 10px 20px; border-radius: 4px; border: none; "
            "font-size: 12px;"
        )
        export_btn.clicked.connect(self._export_batch)
        self._export_buttons.append(export_btn)
        layout.addWidget(export_btn)

        self.batch_cancel_btn = QPushButton("⏹ Cancel export")
        self.batch_cancel_btn.setToolTip("Stops after the file being written; remaining files are skipped")
        self.batch_cancel_btn.setEnabled(False)
        self.batch_cancel_btn.clicked.connect(self._cancel_export)
        layout.addWidget(self.batch_cancel_btn)

        self.batch_log = QTextEdit()
        self.batch_log.setReadOnly(True)
        self.batch_log.setMaximumHeight(250)
        self.batch_log.setStyleSheet(
            "font-family: Consolas; font-size: 10px; "
            "background: #1e1e2e; color: #ecf0f1;"
        )
        layout.addWidget(self.batch_log)
        layout.addStretch()
        return tab

    def _export_batch(self):
        wid = self.batch_well.currentData()
        if not wid:
            QMessageBox.warning(self, "Warning", "Select a well.")
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Select Output Folder"
        )
        if not folder:
            return

        fmt = self.batch_fmt.currentText().lower()
        direction = self.direction()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        selected = [kind for kind, box in (
            ("professional", self.batch_professional), ("eowr", self.batch_eowr),
            ("npt", self.batch_npt), ("cost", self.batch_cost),
            ("plan", self.batch_plan), ("ddr", self.batch_ddr),
        ) if box.isChecked()]
        report_id = getattr(self, '_current_report_id', None)
        per_report = "professional" in selected and self.batch_professional_per_report.isChecked()

        def build_jobs(db):
            # Runs in the worker with its own read-only connection.
            reports = db.get_daily_reports_by_well(wid) if ("ddr" in selected or per_report) else []
            return plan_batch(well_id=wid, folder=folder, fmt=fmt, timestamp=ts,
                              selected=selected, report_id=report_id, ddr_reports=reports,
                              direction=direction, professional_per_report=per_report)

        def progress(done, total, outcome):
            self.batch_log.append(f"[{done}/{total}] {self._outcome_text(outcome)}")

        def completed(result):
            line = f"\n📊 Done: {result.ok_count} of {len(result.outcomes)} files exported to {folder}"
            if result.problems:
                line += f" — {len(result.problems)} failed"
            if result.cancelled:
                line += " — cancelled; remaining files were not generated"
            self.batch_log.append(line)
            self._open_output(folder)

        def failed(error_type):
            self.batch_log.append(f"❌ Batch export failed ({error_type})")

        if self._start_export(build_jobs, completed, on_progress=progress, on_failed=failed):
            self.batch_log.clear()
            self.batch_log.append(f"📦 Professional Batch Export Started: {ts}")
            self.batch_log.append("Metadata: Company/Project/Field/Well/Section/Report Number/Date/Revision/Status/names as recorded/approval workflow record/Generated At UTC/Timezone/Units/Data Quality/Audit ID; provenance in every file")

    # ==================== Export execution (worker thread) ====================
    def export_running(self) -> bool:
        return self._export_worker is not None

    def _start_export(self, build_jobs, on_completed, *, on_progress=None, on_failed=None) -> bool:
        """Start one export worker; refuse while another export is running."""
        if self._export_worker is not None:
            QMessageBox.information(
                self, "Export running",
                "An export is already running. Wait for it to finish or cancel it.")
            return False
        from core.async_workers import ExportWorker

        worker = ExportWorker(self.db, build_jobs, parent=self)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        worker.completed.connect(on_completed)
        if on_failed is not None:
            worker.failed.connect(on_failed)
        self._export_worker = worker
        self._set_export_busy(True)
        from core.export_jobs import shares_single_connection
        if shares_single_connection(self.db):
            # In-memory (test) database: never query its one shared connection
            # from a worker thread; run the jobs here (M47).
            worker.run()
            self._on_export_finished()
            return True
        worker.finished.connect(self._on_export_finished)
        worker.start()
        return True

    def _start_single_export(self, job, status_label):
        def completed(result):
            outcome = result.outcomes[0] if result.outcomes else None
            if outcome is not None and outcome.ok:
                status_label.setText(f"✅ Exported: {job.path}")
                self._open_output(job.path)
            elif outcome is not None and outcome.error:
                status_label.setText(f"❌ Export failed ({outcome.error})")
            else:
                status_label.setText("❌ Export failed")

        def failed(error_type):
            status_label.setText(f"❌ Export failed ({error_type})")

        if self._start_export(lambda _db: [job], completed, on_failed=failed):
            status_label.setText("🔄 Generating...")

    def _set_export_busy(self, busy: bool) -> None:
        for button in self._export_buttons:
            button.setEnabled(not busy)
        self.batch_cancel_btn.setEnabled(busy)

    def _on_export_finished(self):
        worker = self._export_worker
        self._export_worker = None
        self._set_export_busy(False)
        if worker is not None:
            worker.deleteLater()

    def _cancel_export(self):
        worker = self._export_worker
        if worker is None or worker.cancel_requested:
            return
        worker.cancel()
        self.batch_log.append("⏹ Cancel requested — the file being written will finish; the rest are skipped.")

    @staticmethod
    def _outcome_text(outcome) -> str:
        if outcome.ok:
            return f"✅ {outcome.job.label}: {outcome.job.path}"
        if outcome.error:
            return f"❌ {outcome.job.label} failed ({outcome.error})"
        return f"❌ {outcome.job.label} failed"

    @staticmethod
    def _open_output(path):
        if os.name == 'nt':
            os.startfile(path)

    def cleanup(self):
        """Shutdown: cancel, then wait for the file being written to finish."""
        worker = self._export_worker
        panel = getattr(self, "package_panel", None)
        if panel is not None:
            panel.shutdown()                    # M135: bounded; a running build is left to finish, never killed
        if worker is None:
            return
        worker.cancel()
        if not worker.wait(120_000):
            logger.warning("Export still writing a file at shutdown; waiting for it to finish")
            worker.wait()

    # ==================== M135 End-of-well package ====================
    def _create_package_tab(self):
        from tabs.well_package_panel import WellPackagePanel
        tab = QWidget()
        layout = QVBoxLayout(tab)
        header, self.package_well = self._well_header("🗂️ End-of-well package", "#6c3483")
        layout.addWidget(header)
        self.package_panel = WellPackagePanel(self.db, parent=tab)
        layout.addWidget(self.package_panel)
        self.package_well.currentIndexChanged.connect(self._sync_package_panel)
        self._sync_package_panel()
        return tab

    def _sync_package_panel(self, *_args):
        panel = getattr(self, "package_panel", None)
        if panel is None:
            return
        text = self.package_well.currentText()
        panel.set_well(self.package_well.currentData(), text.rsplit(" (", 1)[0] if text else "")

    # ==================== DrillTabBase ====================
    def on_well_changed(self, well_id, well_data):
        self._current_well_id = well_id
        # Sync all combos
        for combo in [self.ddr_well, self.eowr_well, self.npt_well,
                       self.cost_well, self.plan_well, self.batch_well, self.package_well]:
            combo.blockSignals(True)
            index = next((i for i in range(combo.count()) if combo.itemData(i) == well_id), -1)
            combo.setCurrentIndex(index)       # M102: never stay on the previous well
            combo.blockSignals(False)
        self._sync_package_panel()
        # Load DDR reports
        self._load_ddr_reports()

    def on_report_changed(self, report_id, report_data):
        """Keep export center aligned with the globally selected report."""
        for i in range(self.ddr_report_combo.count()):
            if self.ddr_report_combo.itemData(i) == report_id:
                self.ddr_report_combo.blockSignals(True)
                self.ddr_report_combo.setCurrentIndex(i)
                self.ddr_report_combo.blockSignals(False)
                self._preview_ddr()
                break

    def on_selection_cleared(self):
        """M83: the selected well no longer exists; no export picker keeps it."""
        self._current_well_id = None
        self.reset_context_view(pickers=(self.ddr_well, self.eowr_well, self.npt_well, self.cost_well,
                                         self.plan_well, self.batch_well, self.package_well))
        self._sync_package_panel()
        self._load_ddr_reports()                # M102: empties the report list and the preview

    def set_current_well(self, well_id, well_data=None):
        """Sync همه combo ها و load reports"""
        self._current_well_id = well_id

        # ✅ Sync تمام well combo ها
        combos = [
            self.ddr_well, self.eowr_well, self.npt_well,
            self.cost_well, self.plan_well, self.batch_well, self.package_well
        ]
        for combo in combos:
            combo.blockSignals(True)

            # اگر well در لیست نیست، refresh کن
            found = False
            for i in range(combo.count()):
                if combo.itemData(i) == well_id:
                    combo.setCurrentIndex(i)
                    found = True
                    break

            if not found:
                # ✅ Reload wells
                self._load_wells_into(combo)
                for i in range(combo.count()):
                    if combo.itemData(i) == well_id:
                        combo.setCurrentIndex(i)
                        break

            combo.blockSignals(False)
        self._sync_package_panel()

        # Load DDR reports
        self._load_ddr_reports()

    def save_data(self):
        return True

    def refresh(self):
        for combo in [self.ddr_well, self.eowr_well, self.npt_well,
                       self.cost_well, self.plan_well, self.batch_well, self.package_well]:
            self._load_wells_into(combo)