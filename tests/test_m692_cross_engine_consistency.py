"""M692: the laminar HB annulus engines (M416, M538, M627, M617) agree with each other in their shared limits and
orderings on one SYNTHETIC case. Model-internal consistency only; not field or experimental validation."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "quality"))

import cross_engine_consistency_m692 as m692  # noqa: E402


def test_every_cross_engine_relation_holds():
    report = m692.run()
    assert [c["id"] for c in report["checks"]] == ["R-1", "R-2", "R-3", "R-4", "R-5"]
    failed = [c for c in report["checks"] if not c["pass"]]
    assert failed == [] and report["all_pass"] is True
    r2 = report["checks"][1]
    assert r2["ratio_to_m538"] == sorted(r2["ratio_to_m538"], reverse=True) and r2["ratio_to_m538"][0] < 1.0
    assert "not field or experimental validation" in report["note"]
