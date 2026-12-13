"""Import capability matrix: parity with the router and boundary guards."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.import_capabilities import (
    CONVERT_FIRST,
    NOT_IMPLEMENTED,
    UNSUPPORTED,
    capability_for,
    capability_matrix,
    routable_suffixes,
)
from core.import_router import route_file
from core.mineru_engine import IMAGE_SUFFIXES, SUPPORTED_SUFFIXES


def test_matrix_suffixes_are_unique_lowercase_with_dot():
    suffixes = [item.suffix for item in capability_matrix()]
    assert len(suffixes) == len(set(suffixes))
    for suffix in suffixes:
        assert suffix.startswith(".")
        assert suffix == suffix.lower()


@pytest.mark.parametrize("item", capability_matrix(), ids=lambda i: i.suffix)
def test_matrix_agrees_with_router(item):
    route = route_file(f"sample{item.suffix}")
    if item.routable:
        assert route.engine == item.engine
    else:
        assert route.engine == "unsupported"


def test_every_mineru_suffix_is_described():
    described = {item.suffix for item in capability_matrix()}
    assert SUPPORTED_SUFFIXES <= described


def test_image_suffixes_match_mineru_engine():
    images = {item.suffix for item in capability_matrix() if item.label == "Scanned image"}
    assert images == set(IMAGE_SUFFIXES)


def test_lookup_is_case_insensitive_and_path_based():
    assert capability_for("C:/wells/W-1/DDR_001.XLSX").engine == "excel_intelligence"
    assert capability_for(str(Path("a") / "b.CSV")).engine == "csv"


def test_legacy_xls_says_convert_first():
    assert capability_for("old.xls").status == CONVERT_FIRST


def test_las_and_witsml_are_never_claimed_as_working():
    for name in ("log.las", "survey.witsml", "export.xml"):
        item = capability_for(name)
        assert item.status == NOT_IMPLEMENTED
        assert not item.routable


def test_unknown_and_missing_suffix_are_unsupported():
    assert capability_for("notes.abc").status == UNSUPPORTED
    assert capability_for("README").status == UNSUPPORTED
    assert "<none>" in capability_for("README").note


def test_routable_suffixes_helper_matches_matrix():
    assert routable_suffixes() == frozenset(i.suffix for i in capability_matrix() if i.routable)


def test_module_has_no_ui_or_sibling_product_imports():
    source = (Path(__file__).resolve().parents[1] / "core" / "import_capabilities.py").read_text(encoding="utf-8")
    for forbidden in ("PySide6", "sqlalchemy", "drillai", "prog_proc", "progproc"):
        assert forbidden.lower() not in source.lower()
