"""Render a SHA-verified immutable architecture revision as PNG, SVG, or PDF.

The caller supplies a revision ID, never a mutable ``WellboreSchematic``. The
revision is reloaded through ``well_architecture.revision_export_document``
(which verifies its components SHA-256 and well ownership) and the renderer is
built only from those frozen components. Each drawing carries scope, revision,
hash and unsigned/not-approval provenance in its visual footer and file metadata.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QMarginsF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtSvg import QSvgGenerator

from core import well_architecture as wa
from core.wellbore_schematic_engine import SchematicConfig, WellboreSchematicRenderer

SUPPORTED_SUFFIXES = frozenset({".png", ".svg", ".pdf"})
PNG_SCALE = 2
XMP_META_NS = "adobe:ns:meta/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
DRILLMASTER_XMP_NS = "https://drillmaster.example/ns/architecture/1.0/"


class ArchitectureSchematicExportError(ValueError):
    """A selected immutable revision cannot be rendered to the requested file."""


def _document_metadata(document: dict) -> tuple[dict, str]:
    revision = document["revision"]
    integrity = document["integrity"]
    wellbore = document.get("wellbore")
    metadata = {
        "record_type": "immutable_well_architecture_revision_drawing",
        "revision_id": revision["id"],
        "revision_number": revision["number"],
        "parent_revision_id": revision["parent_id"],
        "survey_revision_id": revision["survey_revision_id"],
        "schema_version": revision["schema_version"],
        "created_at": revision["created_at"],
        "well_id": document["well"]["id"],
        "well_name": document["well"].get("name"),
        "wellbore_id": wellbore.get("id") if wellbore else None,
        "wellbore_name": wellbore.get("name") if wellbore else None,
        "component_count": revision["component_count"],
        "components_sha256": integrity["components_sha256"],
        "hash_scope": integrity["hash_scope"],
        "signature": None,
        "status": "UNSIGNED",
        "notice": "UNSIGNED DATA EXPORT — not engineering approval.",
    }
    metadata_json = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
    return metadata, metadata_json


def _pdf_xmp_metadata(metadata: dict, metadata_json: str) -> bytes:
    """Build a well-formed XMP packet; PDF metadata streams must contain XML, not JSON."""
    root = ET.Element(f"{{{XMP_META_NS}}}xmpmeta", {f"{{{XMP_META_NS}}}xmptk": "DrillMaster"})
    rdf = ET.SubElement(root, f"{{{RDF_NS}}}RDF")
    description = ET.SubElement(rdf, f"{{{RDF_NS}}}Description", {f"{{{RDF_NS}}}about": ""})
    for key, value in metadata.items():
        node = ET.SubElement(description, f"{{{DRILLMASTER_XMP_NS}}}{key}")
        node.text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    node = ET.SubElement(description, f"{{{DRILLMASTER_XMP_NS}}}metadata_json")
    node.text = metadata_json
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _draw_revision_footer(painter: QPainter, config: SchematicConfig, document: dict) -> None:
    """Print revision, scope, schema, full component hash, and approval status."""
    metadata, _metadata_json = _document_metadata(document)
    width, height = config.total_width, config.total_height
    footer_top = max(0, height - 76)
    painter.save()
    painter.fillRect(QRectF(0, footer_top, width, height - footer_top), QColor(config.background_color))
    painter.setPen(QColor(config.text_color))
    painter.drawLine(8, footer_top, width - 8, footer_top)
    font = QFont(config.font_family, max(6, config.font_size - 3))
    metrics = QFontMetrics(font)
    painter.setFont(font)
    caption = (f"Immutable architecture rev {metadata['revision_number']} (record {metadata['revision_id']}) "
               f"| well id {metadata['well_id']}")
    wellbore_scope = (str(metadata["wellbore_id"]) if metadata["wellbore_id"] is not None else "unscoped")
    parent = str(metadata["parent_revision_id"] if metadata["parent_revision_id"] is not None else "none")
    scope_line = (f"wellbore id: {wellbore_scope} | parent revision: {parent} "
                  f"| schema: {metadata['schema_version']}")
    digest = metadata["components_sha256"]
    half = len(digest) // 2
    lines = (
        caption,
        scope_line,
        f"Components SHA-256: {digest[:half]}",
        digest[half:],
        metadata["notice"],
    )
    for index, line in enumerate(lines):
        if index < 2:
            line = metrics.elidedText(line, Qt.ElideRight, max(1, width - 16))
        painter.drawText(QRectF(8, footer_top + 1 + index * 14, width - 16, 14),
                         Qt.AlignLeft | Qt.AlignVCenter, line)
    painter.restore()


def _render(painter: QPainter, schematic, config: SchematicConfig, document: dict) -> None:
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    WellboreSchematicRenderer(schematic, config).render(painter)
    _draw_revision_footer(painter, config, document)


def _export_png(target: Path, schematic, config: SchematicConfig, document: dict) -> None:
    image = QImage(config.total_width * PNG_SCALE, config.total_height * PNG_SCALE, QImage.Format_ARGB32)
    image.fill(QColor(config.background_color))
    painter = QPainter(image)
    if not painter.isActive():
        raise ArchitectureSchematicExportError("Could not start the PNG renderer.")
    try:
        painter.scale(PNG_SCALE, PNG_SCALE)
        _render(painter, schematic, config, document)
    finally:
        painter.end()
    metadata, metadata_json = _document_metadata(document)
    for key, value in metadata.items():
        image.setText(f"drillmaster.{key}", json.dumps(value, ensure_ascii=False))
    image.setText("drillmaster.metadata_json", metadata_json)
    if not image.save(str(target), "PNG"):
        raise OSError(f"Could not write PNG to {target}.")


def _export_svg(target: Path, schematic, config: SchematicConfig, document: dict) -> None:
    metadata, metadata_json = _document_metadata(document)
    generator = QSvgGenerator()
    generator.setFileName(str(target))
    generator.setSize(QSize(config.total_width, config.total_height))
    generator.setViewBox(QRect(0, 0, config.total_width, config.total_height))
    generator.setTitle(f"Wellbore architecture revision {metadata['revision_number']}")
    generator.setDescription(metadata_json)
    painter = QPainter(generator)
    if not painter.isActive():
        raise ArchitectureSchematicExportError("Could not start the SVG renderer.")
    try:
        _render(painter, schematic, config, document)
    finally:
        painter.end()


def _export_pdf(target: Path, schematic, config: SchematicConfig, document: dict) -> None:
    metadata, metadata_json = _document_metadata(document)
    writer = QPdfWriter(str(target))
    writer.setTitle(f"Wellbore architecture revision {metadata['revision_number']}")
    writer.setCreator("DrillMaster — unsigned architecture drawing export")
    writer.setDocumentXmpMetadata(_pdf_xmp_metadata(metadata, metadata_json))
    writer.setResolution(144)
    writer.setPageSize(QPageSize(QPageSize.A3))
    writer.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Millimeter)
    painter = QPainter(writer)
    if not painter.isActive():
        raise ArchitectureSchematicExportError("Could not start the PDF renderer.")
    try:
        page = writer.pageLayout().paintRectPixels(writer.resolution())
        scale = min(page.width() / config.total_width, page.height() / config.total_height)
        if scale <= 0:
            raise ArchitectureSchematicExportError("The PDF page has no drawable area.")
        offset_x = page.x() + (page.width() - config.total_width * scale) / 2
        offset_y = page.y() + (page.height() - config.total_height * scale) / 2
        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)
        _render(painter, schematic, config, document)
    finally:
        painter.end()


def export_revision_schematic(db, revision_id: int, path, *, expected_well_id: Optional[int] = None,
                              config: Optional[SchematicConfig] = None) -> str:
    """Render one stored architecture revision to PNG, SVG, or PDF.

    ``config`` controls presentation only; the schematic data always comes
    from the selected SHA-verified immutable revision. The supplied config is
    copied because renderer scale calculation is view state.
    """
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ArchitectureSchematicExportError("Choose a .png, .svg, or .pdf output for a revision drawing.")

    try:
        document = wa.revision_export_document(db, revision_id, expected_well_id=expected_well_id)
        wellbore = document.get("wellbore") or {}
        schematic = wa.to_schematic(
            document["components"], well_name=str(document["well"].get("name") or ""),
            wellbore_name=str(wellbore.get("name") or ""),
        )
    except (wa.ArchitectureError, LookupError) as exc:
        raise ArchitectureSchematicExportError(str(exc)) from exc

    render_config = copy.deepcopy(config) if config is not None else SchematicConfig()
    if render_config.total_width <= 0 or render_config.total_height <= 0:
        raise ArchitectureSchematicExportError("The schematic canvas dimensions must be positive.")
    render_config.margin_bottom = max(render_config.margin_bottom, 60)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        if suffix == ".png":
            _export_png(temporary, schematic, render_config, document)
        elif suffix == ".svg":
            _export_svg(temporary, schematic, render_config, document)
        else:
            _export_pdf(temporary, schematic, render_config, document)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise OSError(f"The revision drawing was not written to {target}.")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target)
