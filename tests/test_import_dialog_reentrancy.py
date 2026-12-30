"""Import dialog: one batch at a time, preview cancel persists nothing (M43 closure).

Before the guard, a second click while MinerU was parsing (or while
processEvents() repainted during the pipeline) started another batch: it
overwrote the pending file list, so the first batch was silently dropped and
the second one ran twice. Real Qt widgets (offscreen); persistence is replaced
by a recorder, no database is touched.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from PySide6 import QtWidgets


@pytest.fixture
def dialog(monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    import dialogs.excel_import_dialog as module

    dlg = module.ExcelImportDialog(db_manager=SimpleNamespace(), well_id=1)

    # Persistence is stubbed on a database stand-in without wells, so the M175 well-identity step (it reads

    # the wells table) is stubbed with it; that step is tested on a real database in test_m175.

    monkeypatch.setattr(dlg, "_confirm_well_identity", lambda extracted: True)
    persisted = []
    monkeypatch.setattr(dlg, "_do_import", lambda extracted, refresh_ui=False: persisted.append(extracted) or {
        "status": "ACCEPT", "details": ["ok"], "imported": 1, "failed": 0})
    monkeypatch.setattr(module.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    dlg._persisted = persisted
    yield module, dlg
    dlg.deleteLater()
    app.processEvents()


class FakeWorker:
    instances = []

    def __init__(self, function, sources, parent=None):
        self.sources = list(sources)
        self.result_ready = SimpleNamespace(connect=lambda slot: setattr(self, "on_ready", slot))
        self.failed = SimpleNamespace(connect=lambda slot: setattr(self, "on_failed", slot))
        FakeWorker.instances.append(self)

    def start(self):
        pass  # the test decides when the "thread" finishes

    def deleteLater(self):
        pass


def test_second_click_while_mineru_parses_is_refused_and_batch_is_kept(dialog, monkeypatch, tmp_path):
    module, dlg = dialog
    FakeWorker.instances = []
    first = tmp_path / "first.pdf"
    first.write_bytes(b"synthetic pdf")
    second = tmp_path / "second.pdf"
    second.write_bytes(b"synthetic pdf")
    picks = iter([([str(first)], ""), ([str(second)], "")])
    monkeypatch.setattr(module.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: next(picks)))
    monkeypatch.setattr(module, "route_file", lambda source, template_matcher=None: SimpleNamespace(
        engine="mineru", fallback_engine=None, reason=""))
    monkeypatch.setattr(module, "FunctionWorker", FakeWorker)
    ran = []
    monkeypatch.setattr(dlg, "_run_import_pipeline_steps", lambda files, results: ran.append(list(files)))

    dlg._unified_import()
    assert dlg._import_busy and not dlg._import_btn.isEnabled()
    dlg._unified_import()  # second click while the worker is still parsing
    assert len(FakeWorker.instances) == 1, "no second batch may start"
    assert dlg._pending_import_files == [str(first)]
    assert "already running" in dlg.import_status.text()

    FakeWorker.instances[0].on_ready([])
    assert ran == [[str(first)]]
    assert not dlg._import_busy and dlg._import_btn.isEnabled()


def test_guard_is_released_when_the_pipeline_raises(dialog, monkeypatch, tmp_path):
    module, dlg = dialog
    source = tmp_path / "a.xlsx"
    source.write_bytes(b"synthetic workbook")
    monkeypatch.setattr(module.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([str(source)], "")))
    monkeypatch.setattr(module, "route_file", lambda source, template_matcher=None: SimpleNamespace(
        engine="excel_intelligence", fallback_engine=None, reason=""))

    def boom(files, results):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(dlg, "_run_import_pipeline_steps", boom)
    with pytest.raises(RuntimeError):
        dlg._unified_import()
    assert not dlg._import_busy and dlg._import_btn.isEnabled()


def test_no_file_selected_leaves_the_dialog_idle(dialog, monkeypatch):
    module, dlg = dialog
    monkeypatch.setattr(module.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([], "")))
    dlg._unified_import()
    assert not dlg._import_busy and dlg._import_btn.isEnabled()


def test_drop_zone_accepts_local_files_and_emits_the_batch(dialog, tmp_path):
    module, dlg = dialog

    class Url:
        def __init__(self, path, local=True):
            self.path, self.local = path, local

        def isLocalFile(self):
            return self.local

        def toLocalFile(self):
            return self.path if self.local else ""

    class Mime:
        def __init__(self, urls):
            self._urls = urls

        def hasUrls(self):
            return bool(self._urls)

        def urls(self):
            return self._urls

    class Event:
        def __init__(self, mime):
            self._mime = mime
            self.accepted = False

        def mimeData(self):
            return self._mime

        def acceptProposedAction(self):
            self.accepted = True

        def accept(self):
            self.accepted = True

        def ignore(self):
            self.accepted = False

    first = tmp_path / "one.xlsx"
    second = tmp_path / "two.csv"
    zone = module.ImportDropZone(dlg)
    batches = []
    zone.files_dropped.connect(batches.append)
    event = Event(Mime([Url(str(first)), Url(str(second))]))

    zone.dragEnterEvent(event)
    assert event.accepted
    zone.dropEvent(event)
    assert event.accepted
    assert batches == [[str(first), str(second)]]
    zone.deleteLater()


def test_drop_zone_rejects_non_local_urls(dialog):
    module, dlg = dialog

    class Url:
        def isLocalFile(self):
            return False

        def toLocalFile(self):
            return ""

    class Mime:
        def hasUrls(self):
            return True

        def urls(self):
            return [Url()]

    class Event:
        def mimeData(self):
            return Mime()

        def acceptProposedAction(self):
            raise AssertionError("remote URLs must not be accepted")

        def ignore(self):
            self.ignored = True

    event = Event()
    zone = module.ImportDropZone(dlg)
    zone.dragEnterEvent(event)
    assert event.ignored
    zone.deleteLater()


def test_selection_keeps_supported_files_and_explains_rejected_ones(dialog, tmp_path, monkeypatch):
    _module, dlg = dialog
    supported = tmp_path / "daily.xlsx"
    supported.write_bytes(b"synthetic workbook")
    unsupported = tmp_path / "notes.txt"
    unsupported.write_text("not a report", encoding="utf-8")
    started = []
    monkeypatch.setattr(dlg, "_start_import_batch", lambda files: started.append(list(files)))

    assert dlg._start_selected_files([str(supported), str(unsupported)])
    assert started == [[str(supported)]]
    assert "notes.txt" in dlg.batch_summary.toPlainText()
    assert "unsupported import format" in dlg.batch_summary.toPlainText()
    dlg._set_import_busy(False)  # the fake starter does not run the pipeline's finally block


@pytest.mark.parametrize("confirmed,expected_persisted", [(False, 0), (True, 1)])
def test_preview_cancel_persists_nothing(dialog, monkeypatch, tmp_path, confirmed, expected_persisted):
    module, dlg = dialog
    source = tmp_path / "synthetic.xlsx"          # M70.6: the queue re-reads the file at start
    source.write_bytes(b"SYNTHETIC preview-cancel source")
    monkeypatch.setattr(module, "route_file", lambda source, template_matcher=None: SimpleNamespace(
        engine="excel_intelligence", fallback_engine=None, reason=""))
    extracted = {"daily_report": {"report_date": "2026-01-02", "report_number": 1},
                 "time_logs_24h": [{"time_from": "00:00", "time_to": "06:00", "duration": 6,
                                    "activity_description": "synthetic"}],
                 "metadata": {"review_matrix": []}}
    monkeypatch.setattr(dlg, "extract_file", lambda path: (None, extracted))

    class Preview:
        def __init__(self, *args):
            self.confirmed = confirmed
            self.apply_to_remaining = False

        def exec(self):
            return module.QDialog.Accepted if confirmed else module.QDialog.Rejected

        def apply_review_changes(self, payload):
            pass

    monkeypatch.setattr(module, "ImportPreviewDialog", Preview)
    emitted = []
    dlg.import_completed.connect(emitted.append)
    dlg._set_import_busy(True)
    dlg._run_import_pipeline([str(source)], {})
    assert len(dlg._persisted) == expected_persisted
    assert emitted and (emitted[0][0].get("skipped") == 1) is (not confirmed)
    assert not dlg._import_busy
