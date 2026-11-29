"""M637-M646: pipe rotation stays NOT IMPLEMENTED (no fully read source with equations and lawful data).

Guards that no hydraulics engine silently accepts a rotation input, that every annular-hydraulics catalogue entry
states the missing rotation effect, and that the blocker record exists with its unblock list.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from core import hydraulics_hb_annulus_exact as ex
from core import hydraulics_hb_eccentric as ec
from core import method_catalogue as mc
from core import surge_swab_open_end as oe

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "engineering" / "M637_M646_PIPE_ROTATION_RESEARCH_AND_BLOCKER.md"


@pytest.mark.parametrize("module,error", [(ex, ex.AnnulusError), (ec, ec.EccentricError), (oe, ValueError)])
@pytest.mark.parametrize("key", ["rotation_rpm", "rpm", "pipe_rpm"])
def test_engines_refuse_a_rotation_input(module, error, key):
    with pytest.raises(error, match="unknown input"):
        module.freeze({key: 120.0})


def test_annular_catalogue_entries_state_no_rotation():
    ids = {"m416.hb_slot_annulus", "m538.hb_annulus_exact", "m617.surge_swab_open_end", "m627.hb_annulus_eccentric"}
    entries = {e.method_id: e for e in mc.catalogue()}
    assert ids <= set(entries)
    for method_id in ids:
        assert "rotation" in entries[method_id].limits.lower(), method_id
    assert not [e.method_id for e in mc.catalogue() if "rotation" in e.title.lower()]
    assert mc.OWNER_APPROVALS == {}


def test_blocker_record_is_explicit():
    text = DOC.read_text(encoding="utf-8")
    assert "NOT IMPLEMENTED — BLOCKED BY LICENSE OR DATA RIGHTS" in text
    for needle in ("OMAE2026-181498", "10.2118/167950-PA", "10.1016/j.petrol.2015.02.007", "OMAE2018-77832",
                   "Minimum evidence to unblock", "wrong sign"):
        assert needle in text
