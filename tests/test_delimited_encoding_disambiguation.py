"""Regression tests for legacy CSV encoding and delimiter disambiguation."""

from core.delimited_reader import detect_delimiter, detect_encoding, read_delimited


def test_western_cp1252_is_not_misdecoded_as_persian(tmp_path):
    source = tmp_path / "western.csv"
    source.write_bytes("Engineer;Remarks\nJosé;Café inspection\n".encode("cp1252"))

    rows, dialect = read_delimited(source)

    assert dialect.encoding == "cp1252"
    assert rows == [["Engineer", "Remarks"], ["José", "Café inspection"]]


def test_persian_cp1256_still_selects_persian_codec(tmp_path):
    source = tmp_path / "persian.csv"
    text = "تاريخ;عمليات\n1403/01/15;حفاري چاه\n"
    source.write_bytes(text.encode("cp1256"))

    rows, dialect = read_delimited(source)

    assert dialect.encoding == "cp1256"
    assert rows == [["تاريخ", "عمليات"], ["1403/01/15", "حفاري چاه"]]


def test_arbitrary_bytes_always_have_a_lossless_fallback():
    encoding, had_bom = detect_encoding(bytes(range(256)))

    assert encoding == "latin-1"
    assert had_bom is False
    bytes(range(256)).decode(encoding)


def test_consistent_semicolon_beats_many_commas_in_one_narrative_cell():
    text = (
        "Date;Depth;Remarks\n"
        "2026-01-01;100;Drill, circulate, condition, survey, and test\n"
        "2026-01-02;200;Trip out\n"
        "2026-01-03;300;Run casing\n"
    )

    assert detect_delimiter(text) == ";"
