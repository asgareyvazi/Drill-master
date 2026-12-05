"""R3 remainder: typed float equipment, authored depth notes, and revision-bound drawings (SYNTHETIC)."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from core import schematic_document as sd  # noqa: E402
from core import well_architecture as wa  # noqa: E402
from core.wellbore_schematic_engine import (  # noqa: E402
    CompletionItem,
    ElementType,
    SchematicConfig,
    WellboreSchematic,
    WellboreSchematicRenderer,
)
from test_m311_architecture_diff import world  # noqa: E402, F401, F811 (fixture)
from test_m74_well_architecture import ARCH  # noqa: E402


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def schematic_tab(world, app):  # noqa: F811 (imported pytest fixture)
    from tabs.w3b_wellbore_schematic_tab import WellboreSchematicTab

    db, ids = world
    tab = WellboreSchematicTab(db)
    tab.current_well_id = ids["dev"]
    yield tab, db, ids
    tab.deleteLater()
    app.processEvents()


def test_float_types_and_standalone_notes_round_trip_through_architecture_and_document():
    source = WellboreSchematic(completion=[
        CompletionItem(ElementType.FLOAT_COLLAR, 1850.0, od_inch=4.5, length_m=2.0,
                       label="SYN collar", color="#4169e1"),
        CompletionItem(ElementType.FLOAT_SHOE, 1990.0, od_inch=None, length_m=None,
                       label="SYN float shoe"),
        CompletionItem(ElementType.DEPTH_LABEL, 500.0, label="SYN casing point"),
        CompletionItem(ElementType.ANNOTATION, 1200.0, label="SYN TOC observed"),
    ])

    components = wa.from_schematic(source)
    by_type = {item["completion_type"]: item for item in components}
    assert set(by_type) == {"float_collar", "float_shoe", "depth_label", "annotation"}
    assert by_type["float_collar"]["kind"] == by_type["float_shoe"]["kind"] == "accessory"
    assert wa.validate(components)["errors"] == []

    architecture_round_trip = wa.to_schematic(components)
    assert [(item.element_type, item.label, item.depth_m, item.od_inch, item.length_m)
            for item in architecture_round_trip.completion] == [
                (item.element_type, item.label, item.depth_m, item.od_inch, item.length_m)
                for item in source.completion
            ]

    document = sd.dumps(source, well_id=73)
    document_round_trip, report = sd.loads(document, expected_well_id=73)
    assert report["foreign"] is False
    assert [(item.element_type, item.label, item.depth_m, item.od_inch, item.length_m)
            for item in document_round_trip.completion] == [
                (item.element_type, item.label, item.depth_m, item.od_inch, item.length_m)
                for item in source.completion
            ]

    unlabeled = [{"kind": "accessory", "name": "float_collar", "completion_type": "float_collar", "top_md": 900}]
    restored_unlabeled = wa.to_schematic(unlabeled)
    assert restored_unlabeled.completion[0].label == ""
    assert wa.from_schematic(restored_unlabeled)[0]["name"] == "float_collar"


def test_architecture_schema_v3_adds_float_types_without_redefining_v1_or_v2():
    components = [{"kind": "accessory", "name": "SYN float collar", "completion_type": "float_collar",
                   "top_md": 900.0}]

    assert wa.validate(components)["errors"] == []
    assert wa.validate_version(components, wa.ARCHITECTURE_V1_VERSION)["errors"] == []
    v2_errors = wa.validate_version(components, wa.ARCHITECTURE_V2_VERSION)["errors"]
    assert any("unknown completion type 'float_collar'" in error for error in v2_errors)
    assert wa.ARCHITECTURE_VERSION.endswith("v3 (typed float equipment)")


def test_completion_editor_exposes_first_class_float_and_standalone_actions(schematic_tab, monkeypatch):
    from tabs import w3b_wellbore_schematic_tab as schematic_ui

    tab, _db, _ids = schematic_tab
    made = []

    class AcceptedItemDialog:
        def __init__(self, etype, _max_depth, _parent):
            self.item = CompletionItem(etype, 1400.0 + len(made), label=f"SYN {etype.value}")

        def exec(self):
            return True

        def get_item(self):
            made.append(self.item)
            return self.item

    monkeypatch.setattr(schematic_ui, "CompletionItemDialog", AcceptedItemDialog)
    expected_types = (ElementType.FLOAT_COLLAR, ElementType.FLOAT_SHOE,
                      ElementType.DEPTH_LABEL, ElementType.ANNOTATION)
    for etype in expected_types:
        button = tab.findChild(QtWidgets.QPushButton, f"completion_add_{etype.value}")
        assert button is not None and not button.isHidden()
        button.click()

    assert [item.element_type for item in tab.schematic.completion] == list(expected_types)
    assert {item["completion_type"] for item in tab.architecture_panel.current_components()} == {
        item.value for item in expected_types
    }


def test_standalone_annotation_gui_add_save_reload_remove_and_freeze_lifecycle(schematic_tab):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialogButtonBox

    tab, db, _ids = schematic_tab
    completion_table = tab.completion_table
    add_button = tab.findChild(QtWidgets.QPushButton, "completion_add_depth_label")
    remove_button = tab.findChild(QtWidgets.QPushButton, "completion_remove_selected")
    assert add_button is not None and remove_button is not None
    callback_errors = []

    for depth, label in ((750.0, "SYN casing point"), (1200.0, "SYN TOC note")):
        def accept_dialog(depth=depth, label=label):
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is None:
                callback_errors.append("the completion dialog was not modal")
                return
            dialog.depth_spin.setValue(depth)
            dialog.label_edit.setText(label)
            buttons = dialog.findChild(QDialogButtonBox)
            if buttons is None:
                callback_errors.append("the completion dialog has no button box")
                dialog.reject()
                return
            buttons.button(QDialogButtonBox.Ok).click()

        QTimer.singleShot(0, accept_dialog)
        add_button.click()

    assert callback_errors == []
    assert [(item.element_type, item.label, item.depth_m) for item in tab.schematic.completion] == [
        (ElementType.DEPTH_LABEL, "SYN casing point", 750.0),
        (ElementType.DEPTH_LABEL, "SYN TOC note", 1200.0),
    ]
    panel = tab.architecture_panel
    first = panel.freeze_current()
    assert first is not None
    assert len(wa.get_revision(db, first["id"])["components"]) == 2

    panel.table.selectRow(0)
    assert panel.load_selected()
    assert [item.label for item in tab.schematic.completion] == ["SYN casing point", "SYN TOC note"]
    completion_table.selectRow(0)
    remove_button.click()
    assert [item.label for item in tab.schematic.completion] == ["SYN TOC note"]

    second = panel.freeze_current()
    assert second is not None and second["id"] != first["id"]
    assert len(wa.get_revision(db, first["id"])["components"]) == 2  # saved revisions remain immutable
    assert [item["name"] for item in wa.get_revision(db, second["id"])["components"]] == ["SYN TOC note"]

    panel.table.selectRow(1)  # older frozen revision: removal did not rewrite its history
    assert panel.load_selected()
    assert [item.label for item in tab.schematic.completion] == ["SYN casing point", "SYN TOC note"]


def test_standalone_annotation_dialog_requires_text_and_keeps_measurements_unknown(app):
    from tabs.w3b_wellbore_schematic_tab import CompletionItemDialog

    float_dialog = CompletionItemDialog(ElementType.FLOAT_COLLAR, 2000.0)
    try:
        float_dialog.depth_spin.setValue(1750.0)
        float_dialog._on_ok()
        float_item = float_dialog.get_item()
        assert float_item.element_type == ElementType.FLOAT_COLLAR
        assert (float_item.od_inch, float_item.length_m) == (None, None)
        from core.wellbore_schematic_engine import completion_od_annotation

        note = completion_od_annotation(float_item)
        assert "OD not recorded" in note and "length not recorded" in note and "not to scale" in note
    finally:
        float_dialog.deleteLater()
        app.processEvents()

    dialog = CompletionItemDialog(ElementType.ANNOTATION, 2000.0)
    try:
        assert dialog.od_spin.isHidden() and dialog.length_spin.isHidden()
        assert dialog.depth_spin.value() < 0
        dialog.label_edit.setText("TOC observed")
        dialog._on_ok()
        assert dialog.get_item() is None
        assert "recorded depth" in dialog.validation_label.text()
        dialog.depth_spin.setValue(1250.0)
        dialog.label_edit.setText("   ")
        dialog._on_ok()
        assert dialog.get_item() is None
        assert dialog.validation_label.text() == "Enter the text to display."
        dialog.label_edit.setText("TOC observed")
        dialog._on_ok()
        item = dialog.get_item()
        assert item.element_type == ElementType.ANNOTATION
        assert (item.label, item.depth_m, item.od_inch, item.length_m) == ("TOC observed", 1250.0, None, None)
    finally:
        dialog.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("suffix", (".png", ".svg", ".pdf"))
def test_revision_drawing_export_uses_selected_sha_verified_revision_not_mutable_drawing(
        schematic_tab, monkeypatch, tmp_path, suffix):
    import core.architecture_schematic_export as revision_export

    tab, db, ids = schematic_tab
    from core.database import Wellbore

    with db.session_scope() as session:
        bore = Wellbore(well_id=ids["dev"], name="SYN architecture export bore")
        session.add(bore)
        session.flush()
        bore_id = bore.id
    components = [
        ({**item, "completion_type": "float_collar"} if item["kind"] == "accessory" else dict(item))
        for item in ARCH
    ]
    revision = wa.save_revision(db, ids["dev"], components, wellbore_id=bore_id)
    panel = tab.architecture_panel
    panel.refresh()
    panel.table.selectRow(0)
    assert panel.export_revision_drawing_btn.isEnabled()

    tab.schematic = WellboreSchematic(completion=[
        CompletionItem(ElementType.ANNOTATION, 100.0, label="UNSAVED mutable drawing")
    ])
    mutable_schematic = tab.schematic
    rendered_schematics = []
    original_render = revision_export.WellboreSchematicRenderer.render

    def record_render(renderer, painter):
        rendered_schematics.append(renderer.schematic)
        return original_render(renderer, painter)

    monkeypatch.setattr(WellboreSchematicRenderer, "render", record_render)
    path = tmp_path / f"selected_revision{suffix}"
    assert panel.export_selected_revision_drawing(str(path)) == str(path)
    assert path.is_file() and path.stat().st_size > 0
    assert tab.schematic is mutable_schematic
    assert len(rendered_schematics) == 1
    rendered = rendered_schematics[0]
    assert [(item.element_type, item.label) for item in rendered.completion] == [
        (ElementType.PACKER, "SYN packer"),
        (ElementType.FLOAT_COLLAR, "SYN float collar"),
    ]
    assert "UNSAVED mutable drawing" not in [item.label for item in rendered.completion]
    assert revision["components_sha256"] in panel.status.text()
    assert "UNSIGNED" in panel.status.text()

    import json

    if suffix == ".png":
        image = QImage(str(path))
        assert not image.isNull()
        assert (image.width(), image.height()) == (tab.config.total_width * 2, tab.config.total_height * 2)
        metadata = json.loads(image.text("drillmaster.metadata_json"))
        assert metadata["revision_id"] == revision["id"]
        assert metadata["components_sha256"] == revision["components_sha256"]
        assert metadata["well_id"] == ids["dev"]
        assert metadata["wellbore_id"] == bore_id
        assert metadata["status"] == "UNSIGNED"
    elif suffix == ".svg":
        import xml.etree.ElementTree as ET

        root = ET.parse(path).getroot()
        description = root.find("{http://www.w3.org/2000/svg}desc")
        assert description is not None
        metadata = json.loads(description.text)
        assert metadata["revision_id"] == revision["id"]
        assert metadata["components_sha256"] == revision["components_sha256"]
        assert metadata["well_id"] == ids["dev"]
        assert metadata["wellbore_id"] == bore_id
        assert metadata["status"] == "UNSIGNED"
    else:
        import xml.etree.ElementTree as ET

        encoded = path.read_bytes()
        assert encoded.startswith(b"%PDF-")
        metadata_start = encoded.index(b"/Type /Metadata /Subtype /XML")
        stream_start = encoded.index(b"stream\n", metadata_start) + len(b"stream\n")
        stream_end = encoded.index(b"\nendstream", stream_start)
        xmp = ET.fromstring(encoded[stream_start:stream_end])
        namespace = "https://drillmaster.example/ns/architecture/1.0/"
        metadata_json = xmp.findtext(f".//{{{namespace}}}metadata_json")
        metadata = json.loads(metadata_json)
        assert metadata["revision_id"] == revision["id"]
        assert metadata["components_sha256"] == revision["components_sha256"]
        assert metadata["well_id"] == ids["dev"]
        assert metadata["wellbore_id"] == bore_id
        assert metadata["status"] == "UNSIGNED"


def test_revision_drawing_export_rechecks_owner_and_component_hash(world, tmp_path):  # noqa: F811
    import core.architecture_schematic_export as revision_export

    db, ids = world
    revision = wa.save_revision(db, ids["dev"], ARCH)
    foreign_path = tmp_path / "foreign.png"
    with pytest.raises(revision_export.ArchitectureSchematicExportError, match="another well"):
        revision_export.export_revision_schematic(db, revision["id"], foreign_path,
                                                  expected_well_id=ids["qa"])
    assert not foreign_path.exists()

    with db.engine.begin() as connection:
        triggers = connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='well_architecture_revisions'"
        ).fetchall()
        for (trigger_name,) in triggers:
            connection.exec_driver_sql(f"DROP TRIGGER {trigger_name}")
        connection.exec_driver_sql(
            "UPDATE well_architecture_revisions SET components_json = "
            "replace(components_json, '8.681', '8.5') WHERE id = ?", (revision["id"],)
        )
    tampered_path = tmp_path / "tampered.png"
    with pytest.raises(revision_export.ArchitectureSchematicExportError, match="SHA-256"):
        revision_export.export_revision_schematic(db, revision["id"], tampered_path,
                                                  expected_well_id=ids["dev"])
    assert not tampered_path.exists()


def test_revision_drawing_export_rechecks_wellbore_ownership(world, tmp_path):  # noqa: F811
    import core.architecture_schematic_export as revision_export
    from core.database import Wellbore

    db, ids = world
    with db.session_scope() as session:
        bore = Wellbore(well_id=ids["dev"], name="SYN valid bore")
        foreign_bore = Wellbore(well_id=ids["qa"], name="SYN foreign bore")
        session.add_all((bore, foreign_bore))
        session.flush()
        bore_id, foreign_bore_id = bore.id, foreign_bore.id
    revision = wa.save_revision(db, ids["dev"], ARCH, wellbore_id=bore_id)
    with db.engine.begin() as connection:
        triggers = connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='well_architecture_revisions'"
        ).fetchall()
        for (trigger_name,) in triggers:
            connection.exec_driver_sql(f"DROP TRIGGER {trigger_name}")
        connection.exec_driver_sql(
            "UPDATE well_architecture_revisions SET wellbore_id = ? WHERE id = ?",
            (foreign_bore_id, revision["id"]),
        )

    target = tmp_path / "foreign_wellbore.svg"
    with pytest.raises(revision_export.ArchitectureSchematicExportError, match="wellbore link"):
        revision_export.export_revision_schematic(db, revision["id"], target, expected_well_id=ids["dev"])
    assert not target.exists()


@pytest.mark.parametrize(("suffix", "renderer"), ((".png", "_export_png"), (".svg", "_export_svg"),
                                                      (".pdf", "_export_pdf")))
def test_revision_drawing_export_is_atomic_when_rendering_fails(
        world, tmp_path, monkeypatch, suffix, renderer):  # noqa: F811 (imported fixture)
    import core.architecture_schematic_export as revision_export

    db, ids = world
    revision = wa.save_revision(db, ids["dev"], ARCH)
    target = tmp_path / f"drawing{suffix}"
    target.write_bytes(b"prior complete export")

    def fail_after_partial_write(temporary, *_args):
        temporary.write_bytes(b"incomplete")
        raise RuntimeError("synthetic renderer failure")

    monkeypatch.setattr(revision_export, renderer, fail_after_partial_write)
    with pytest.raises(RuntimeError, match="synthetic renderer failure"):
        revision_export.export_revision_schematic(db, revision["id"], target, expected_well_id=ids["dev"])
    assert target.read_bytes() == b"prior complete export"
    assert list(tmp_path.glob(f".{target.name}.*.tmp")) == []


def test_revision_renderer_handles_typed_float_equipment_and_annotations(app):
    schematic = WellboreSchematic(total_depth_m=2000.0, completion=[
        CompletionItem(ElementType.FLOAT_COLLAR, 1000.0, label="SYN collar"),
        CompletionItem(ElementType.FLOAT_SHOE, 1500.0, label="SYN shoe"),
        CompletionItem(ElementType.DEPTH_LABEL, 500.0, label="SYN marker"),
        CompletionItem(ElementType.ANNOTATION, 1200.0, label="SYN note"),
    ], show_xmas_tree=False, show_wellhead=False, show_tubing=False)
    config = SchematicConfig(total_width=640, total_height=900, show_formations=False, show_cement=False,
                             show_legend=False, show_depth_scale=False, show_grid=False)
    image = QImage(config.total_width, config.total_height, QImage.Format_ARGB32)
    image.fill(QColor("#000000"))
    painter = QPainter(image)
    try:
        WellboreSchematicRenderer(schematic, config).render(painter)
    finally:
        painter.end()
    assert not image.isNull()
    assert image.pixelColor(config.total_width // 2, 460) != QColor("#000000")
