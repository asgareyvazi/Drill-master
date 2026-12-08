"""Deterministic delimited reader: encoding, delimiter, router parity, XLSX hand-off.

These tests use only the standard library plus openpyxl (already a runtime
dependency). They never touch SQLite, PySide6 or an engineering formula.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.delimited_reader import (
    CANDIDATE_DELIMITERS,
    DialectInfo,
    detect_delimiter,
    detect_encoding,
    read_delimited,
    sniff,
)
from core.document_import import csv_to_xlsx
from core.import_capabilities import SUPPORTED, capability_for
from core.import_router import DELIMITED_SUFFIXES, route_file

PERSIAN_HEADER = "\u062a\u0627\u0631\u06cc\u062e;\u0639\u0645\u0642;\u0634\u0631\u062d \u0639\u0645\u0644\u06cc\u0627\u062a"  # تاریخ;عمق;شرح عملیات
PERSIAN_ROW = "1403/01/15;1250;\u062d\u0641\u0627\u0631\u06cc \u0628\u0627 \u06af\u0644 \u067e\u0627\u06cc\u0647 \u0622\u0628"  # حفاری با گل پایه آب


def _write(tmp_path: Path, name: str, text: str, encoding: str, newline: str = "\n") -> Path:
    path = tmp_path / name
    path.write_bytes(text.replace("\n", newline).encode(encoding))
    return path


# --------------------------------------------------------------------------- #
# Encoding detection
# --------------------------------------------------------------------------- #


def test_utf8_bom_is_detected_and_stripped(tmp_path):
    path = _write(tmp_path, "bom.csv", "Date,Depth\n2026-01-01,100\n", "utf-8-sig")
    rows, info = read_delimited(path)
    assert info.had_bom is True
    assert info.encoding == "utf-8-sig"
    assert rows[0] == ["Date", "Depth"]  # no \ufeff prefix on the first header


def test_plain_utf8_persian_round_trips(tmp_path):
    path = _write(tmp_path, "utf8.csv", f"{PERSIAN_HEADER}\n{PERSIAN_ROW}\n", "utf-8")
    rows, info = read_delimited(path)
    assert info.encoding in {"utf-8", "utf-8-sig"}
    assert rows[0] == PERSIAN_HEADER.split(";")
    assert rows[1] == PERSIAN_ROW.split(";")


def test_cp1256_persian_excel_export_round_trips(tmp_path):
    """Persian Excel 'CSV (MS-DOS/ANSI)' exports are cp1256, not UTF-8."""
    path = _write(tmp_path, "ansi.csv", f"{PERSIAN_HEADER}\n{PERSIAN_ROW}\n", "cp1256")
    rows, info = read_delimited(path)
    assert info.had_bom is False
    # The exact label may be cp1256 or its alias; what matters is lossless text.
    assert rows[0] == PERSIAN_HEADER.split(";")
    assert rows[1] == PERSIAN_ROW.split(";")
    assert "\ufffd" not in "".join("".join(r) for r in rows)


def test_utf16_bom_is_honoured(tmp_path):
    path = _write(tmp_path, "u16.csv", "Date\tDepth\n2026-01-01\t100\n", "utf-16")
    rows, info = read_delimited(path)
    assert info.encoding == "utf-16"
    assert info.had_bom is True
    assert rows == [["Date", "Depth"], ["2026-01-01", "100"]]


def test_detect_encoding_never_fails_on_arbitrary_bytes():
    encoding, had_bom = detect_encoding(bytes(range(256)))
    assert isinstance(encoding, str) and encoding
    assert had_bom is False
    bytes(range(256)).decode(encoding)  # must not raise


# --------------------------------------------------------------------------- #
# Delimiter detection
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("delimiter", CANDIDATE_DELIMITERS)
def test_each_candidate_delimiter_is_detected(delimiter):
    text = delimiter.join(["Date", "Depth", "Ops"]) + "\n" + delimiter.join(["2026-01-01", "100", "Drilling"]) + "\n"
    assert detect_delimiter(text) == delimiter


def test_semicolon_file_with_decimal_commas_is_not_split_on_commas():
    """European/Persian locales use ',' as the decimal mark inside ';' files."""
    text = "Depth;Mud weight;ROP\n100;8,5;12,3\n200;9,1;10,8\n300;9,4;9,9\n"
    assert detect_delimiter(text) == ";"
    rows, _ = read_delimited_from_text(text)
    assert rows[1] == ["100", "8,5", "12,3"]


def test_comma_file_with_quoted_commas_keeps_cells_intact(tmp_path):
    text = 'Date,Remarks,Depth\n2026-01-01,"Drill 12 1/4\" hole, circulate",1500\n'
    path = _write(tmp_path, "quoted.csv", text, "utf-8")
    rows, info = read_delimited(path)
    assert info.delimiter == ","
    assert rows[1] == ["2026-01-01", 'Drill 12 1/4" hole, circulate', "1500"]


def test_single_column_file_defaults_to_comma():
    assert detect_delimiter("Depth\n100\n200\n") == ","


def test_empty_probe_defaults_to_comma():
    assert detect_delimiter("") == ","
    assert detect_delimiter("\n\n   \n") == ","


def test_dialect_names_are_human_readable():
    assert DialectInfo("utf-8", ";", False).delimiter_name == "semicolon"
    assert DialectInfo("utf-8", "\t", False).delimiter_name == "tab"
    assert DialectInfo("utf-8", "|", False).delimiter_name == "pipe"
    assert DialectInfo("utf-8", ",", False).delimiter_name == "comma"


# --------------------------------------------------------------------------- #
# Whole-file reading
# --------------------------------------------------------------------------- #


def read_delimited_from_text(text: str):
    """Helper: run the public reader on in-memory text via a temp file."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.csv"
        path.write_text(text, encoding="utf-8")
        return read_delimited(path)


def test_crlf_and_cr_newlines_produce_uniform_rows(tmp_path):
    crlf = _write(tmp_path, "crlf.csv", "A,B\n1,2\n3,4\n", "utf-8", newline="\r\n")
    cr = _write(tmp_path, "cr.csv", "A,B\n1,2\n3,4\n", "utf-8", newline="\r")
    assert read_delimited(crlf)[0] == [["A", "B"], ["1", "2"], ["3", "4"]]
    assert read_delimited(cr)[0] == [["A", "B"], ["1", "2"], ["3", "4"]]


def test_cells_are_returned_verbatim_without_normalisation(tmp_path):
    """The reader must not type, trim or convert values; that is downstream work."""
    path = _write(tmp_path, "raw.csv", "Depth, MW ,Note\n 1500 ,8.6,\n", "utf-8")
    rows, _ = read_delimited(path)
    assert rows[0] == ["Depth", " MW ", "Note"]
    assert rows[1] == [" 1500 ", "8.6", ""]


def test_empty_file_yields_no_rows(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    rows, info = read_delimited(path)
    assert rows == []
    assert info.delimiter == ","


def test_sniff_does_not_require_reading_whole_file(tmp_path):
    big = "A;B\n" + "".join(f"{i};{i * 2}\n" for i in range(50_000))
    path = _write(tmp_path, "big.csv", big, "utf-8")
    info = sniff(path)
    assert info.delimiter == ";"


# --------------------------------------------------------------------------- #
# Router and capability parity
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("suffix", sorted(DELIMITED_SUFFIXES))
def test_delimited_suffixes_route_to_csv_engine_and_are_supported(suffix):
    route = route_file(f"handover{suffix}")
    assert route.engine == "csv"
    cap = capability_for(f"handover{suffix}")
    assert cap.status == SUPPORTED
    assert cap.engine == "csv"


def test_delimited_suffixes_are_exactly_csv_tsv_tab():
    assert DELIMITED_SUFFIXES == frozenset({".csv", ".tsv", ".tab"})


def test_free_form_txt_is_not_claimed_as_a_table():
    assert route_file("notes.txt").engine == "unsupported"
    assert not capability_for("notes.txt").routable


def test_suffix_matching_is_case_insensitive():
    assert route_file("HANDOVER.TSV").engine == "csv"
    assert route_file("handover.Tab").engine == "csv"


# --------------------------------------------------------------------------- #
# XLSX hand-off used by the existing Excel/IR pipeline
# --------------------------------------------------------------------------- #


def _read_xlsx(path: Path):
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True)
    try:
        ws = wb.worksheets[0]
        return ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def test_csv_to_xlsx_semicolon_cp1256_round_trip(tmp_path):
    src = _write(tmp_path, "DDR_W14.csv", f"{PERSIAN_HEADER}\n{PERSIAN_ROW}\n", "cp1256")
    out = tmp_path / "out.xlsx"
    result = csv_to_xlsx(src, out)

    assert result["engine"] == "delimited"
    assert result["delimiter"] == "semicolon"
    assert result["rows"] == 2
    assert result["path"] == str(out)

    title, rows = _read_xlsx(out)
    assert title == "DDR_W14"
    assert rows[0] == PERSIAN_HEADER.split(";")
    assert rows[1] == PERSIAN_ROW.split(";")


def test_csv_to_xlsx_tsv_round_trip(tmp_path):
    src = _write(tmp_path, "survey.tsv", "MD\tInc\tAzi\n0\t0\t0\n100\t1.5\t45\n", "utf-8-sig")
    out = tmp_path / "survey.xlsx"
    result = csv_to_xlsx(src, out)
    assert result["delimiter"] == "tab"
    assert result["encoding"] == "utf-8-sig"
    _, rows = _read_xlsx(out)
    assert rows == [["MD", "Inc", "Azi"], ["0", "0", "0"], ["100", "1.5", "45"]]


def test_csv_to_xlsx_cells_stay_strings_no_typing_here(tmp_path):
    """Typing/normalisation belongs to the Excel/IR pipeline, not the converter."""
    src = _write(tmp_path, "nums.csv", "Depth,MW\n1500,8.6\n", "utf-8")
    out = tmp_path / "nums.xlsx"
    csv_to_xlsx(src, out)
    _, rows = _read_xlsx(out)
    assert rows[1] == ["1500", "8.6"]


def test_csv_to_xlsx_empty_file_raises_clear_error(tmp_path):
    src = tmp_path / "empty.csv"
    src.write_bytes(b"")
    with pytest.raises(ValueError, match="no rows"):
        csv_to_xlsx(src, tmp_path / "empty.xlsx")


def test_csv_to_xlsx_missing_file_raises_value_error(tmp_path):
    with pytest.raises(ValueError, match="Delimited import failed"):
        csv_to_xlsx(tmp_path / "does-not-exist.csv", tmp_path / "x.xlsx")


def test_sheet_title_is_truncated_to_excel_limit(tmp_path):
    long_name = "A" * 40
    src = _write(tmp_path, f"{long_name}.csv", "A,B\n1,2\n", "utf-8")
    out = tmp_path / "long.xlsx"
    csv_to_xlsx(src, out)
    title, _ = _read_xlsx(out)
    assert len(title) <= 31


# --------------------------------------------------------------------------- #
# Boundary: pure module, no UI / DB / sibling-product imports
# --------------------------------------------------------------------------- #


def test_delimited_reader_is_pure_stdlib_and_product_bounded():
    source = (Path(__file__).resolve().parents[1] / "core" / "delimited_reader.py").read_text(encoding="utf-8")
    for forbidden in ("PySide6", "sqlite3", "sqlalchemy", "openpyxl", "pandas", "drillai", "prog_proc", "progproc"):
        assert forbidden.lower() not in source.lower(), forbidden
