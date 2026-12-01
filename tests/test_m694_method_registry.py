"""M694: the M700 method registry is generated from the live method catalogue and cannot drift silently."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "quality"))

import method_registry_m700 as reg  # noqa: E402

from core import method_catalogue as mc  # noqa: E402


def _rows(text: str) -> list:
    body = text.split("## Registry", 1)[1]
    return [line for line in body.splitlines() if line.startswith("| ") and line[2:3].isdigit()]


def test_committed_registry_is_current():
    assert reg.main(["--check"]) == 0


def test_one_row_per_catalogue_method_and_ids_unique():
    entries = mc.catalogue()
    rows = _rows(reg.render())
    assert len(rows) == len(entries) == 71          # P9: wellbore stability (Geomechanics) added
    ids = [e.method_id for e in entries]
    assert len(set(ids)) == len(ids)
    for e, row in zip(entries, rows):
        assert f"`{e.method_id}`" in row


def test_no_method_is_approved():
    text = reg.render()
    assert "| NOT APPROVED — OWNER REVIEW REQUIRED | 71 |" in text          # P9 stability added
    for row in _rows(text):
        assert "| APPROVED |" not in row
    assert not mc.OWNER_APPROVALS


def test_new_m601_m700_methods_carry_tests_and_mutation_evidence():
    rows = {row.split("|")[2].strip(): row for row in _rows(reg.render())}
    for method_id in ("`m617.surge_swab_open_end`", "`m627.hb_annulus_eccentric`"):
        cells = [c.strip() for c in rows[method_id].split("|")]
        assert cells[6] == "IMPLEMENTED" and cells[7] == "SCREENING"
        assert int(cells[13]) >= 1                      # at least one test file imports the module
        assert "m601_m700" in cells[14]                 # mutants target the module file


def test_check_detects_drift(tmp_path, monkeypatch, capsys):
    stale = tmp_path / "registry.md"
    stale.write_text(reg.render().replace("SCREENING", "VALIDATED", 1), encoding="utf-8")
    monkeypatch.setattr(reg, "OUT", stale)
    monkeypatch.setattr(reg, "ROOT", tmp_path)
    assert reg.main(["--check"]) == 1
    assert "stale" in capsys.readouterr().out
    assert reg.main(["--write"]) == 0
    assert reg.main(["--check"]) == 0
