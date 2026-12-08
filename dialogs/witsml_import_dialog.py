"""M569: read-only WITSML 1.4.1.1 trajectory pilot: preview with review, then import as a survey revision.

UI only: fetching, validation and saving are in ``core.witsml_pilot`` / ``core.survey_revisions``. The password
field is never saved, logged or written into the revision; it is cleared when the dialog closes. A preview is bound
to the well it was fetched for. Import stays disabled until the preview is reviewed, the azimuth reference is
declared (it must equal what the store states) and a depth datum is entered.
"""
# FROZEN: out of scope (side-tool) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.
from __future__ import annotations

import logging
from typing import Callable, Optional

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from core import survey_revisions as sr
from core import witsml_pilot as wp

logger = logging.getLogger(__name__)


class WitsmlImportDialog(QDialog):
    def __init__(self, db_manager, well_id: int, *, wellbore_id: Optional[int] = None, user_id=None,
                 transport_factory: Optional[Callable] = None, parent=None):
        super().__init__(parent)
        self.setObjectName("witsmlImportDialog")
        self.setWindowTitle("WITSML trajectory import (read-only pilot)")
        self.db_manager, self.well_id, self.wellbore_id, self.user_id = db_manager, int(well_id), wellbore_id, user_id
        self.transport_factory = transport_factory          # tests inject a transport; None = real HTTPS
        self.preview_obj: Optional[wp.PilotPreview] = None
        self.saved: Optional[dict] = None
        layout = QVBoxLayout(self)
        banner = QLabel(wp.LABEL)
        banner.setWordWrap(True)
        layout.addWidget(banner)
        form = QFormLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://store.example/witsml/store")
        self.user_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setToolTip("Used for this read only; never saved, logged or stored in the revision.")
        self.uid_well = QLineEdit()
        self.uid_wellbore = QLineEdit()
        self.uid_traj = QLineEdit()
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(1.0, wp.MAX_TIMEOUT_S)
        self.timeout.setValue(30.0)
        self.timeout.setSuffix(" s")
        self.retries = QSpinBox()
        self.retries.setRange(0, 5)
        self.retries.setValue(2)
        self.azimuth = QComboBox()
        self.azimuth.addItem("— declare —", "")
        for ref in sr.AZIMUTH_REFERENCES:
            self.azimuth.addItem(ref, ref)
        self.datum = QLineEdit()
        self.datum.setPlaceholderText("declare, e.g. RKB (never inferred)")
        for label, widget in (("Store URL", self.url_edit), ("User", self.user_edit), ("Password", self.password_edit),
                              ("uidWell", self.uid_well), ("uidWellbore", self.uid_wellbore),
                              ("Trajectory uid", self.uid_traj), ("Timeout", self.timeout), ("Retries", self.retries),
                              ("Azimuth reference", self.azimuth), ("Depth datum", self.datum)):
            form.addRow(label, widget)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.preview_btn = QPushButton("Preview (read only)")
        self.preview_btn.setObjectName("witsmlPreview")
        self.preview_btn.clicked.connect(self.preview)
        self.reviewed = QCheckBox("I reviewed the stations, the well identity and the units")
        self.reviewed.setObjectName("witsmlReviewed")
        self.import_btn = QPushButton("Import as survey revision")
        self.import_btn.setObjectName("witsmlImport")
        self.import_btn.clicked.connect(self.do_import)
        for w in (self.preview_btn, self.reviewed, self.import_btn):
            row.addWidget(w)
        layout.addLayout(row)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["MD (source unit)", "Inclination (deg)", "Azimuth (deg)"])
        layout.addWidget(self.table)
        self.status = QLabel("Enter the store and the trajectory, then preview.")
        self.status.setObjectName("witsmlStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for signal in (self.reviewed.toggled, self.azimuth.currentIndexChanged, self.datum.textChanged):
            signal.connect(self._update)
        self._update()

    def _update(self, *_args) -> None:
        self.import_btn.setEnabled(bool(self.preview_obj and self.preview_obj.rows and self.reviewed.isChecked()
                                        and self.azimuth.currentData() and self.datum.text().strip()))

    def _spec(self) -> wp.ConnectionSpec:
        return wp.ConnectionSpec(url=self.url_edit.text().strip(), username=self.user_edit.text().strip(),
                                 timeout_s=float(self.timeout.value()), max_retries=int(self.retries.value()))

    def preview(self) -> Optional[wp.PilotPreview]:
        self.preview_obj = None
        self.reviewed.setChecked(False)
        self.table.setRowCount(0)
        self.summary.setText("")
        spec = self._spec()
        ref = wp.TrajectoryRef(self.uid_well.text(), self.uid_wellbore.text(), self.uid_traj.text())
        try:
            transport = self.transport_factory(spec, self.password_edit.text) if self.transport_factory else None
            self.preview_obj = wp.fetch(spec, self.password_edit.text, ref, well_id=self.well_id, transport=transport)
        except wp.WitsmlError as exc:
            self.status.setText(f"Not previewed: {exc}")
            self._update()
            return None
        p = self.preview_obj
        self.table.setRowCount(len(p.rows))
        for i, r in enumerate(p.rows):
            for j, key in enumerate(("md", "inc", "azi")):
                self.table.setItem(i, j, QTableWidgetItem(f"{r[key]:g}"))
        self.summary.setText("\n".join(wp.summary_lines(p)))
        self.status.setText("Review the preview; nothing has been saved.")
        self._update()
        return p

    def do_import(self) -> Optional[dict]:
        if self.preview_obj is None:
            return None
        revisions = sr.list_revisions(self.db_manager, self.well_id)
        latest = revisions[0] if revisions else None
        try:
            self.saved = wp.import_preview(
                self.db_manager, self.preview_obj, well_id=self.well_id, reviewed=self.reviewed.isChecked(),
                azimuth_reference=self.azimuth.currentData(), depth_datum=self.datum.text().strip(),
                mode="replace" if latest else "initial", parent_id=latest["id"] if latest else None,
                wellbore_id=self.wellbore_id, user_id=self.user_id)
        except (wp.WitsmlError, sr.SurveyRevisionError) as exc:
            self.status.setText(f"Not imported: {exc}")
            return None
        except PermissionError:
            self.status.setText("Not imported: your role may not add survey revisions.")
            return None
        self.status.setText(f"Imported as survey revision {self.saved['revision']} "
                            f"({self.saved['station_count']} stations).")
        self.import_btn.setEnabled(False)
        return self.saved

    def done(self, result: int) -> None:
        self.password_edit.clear()
        super().done(result)
