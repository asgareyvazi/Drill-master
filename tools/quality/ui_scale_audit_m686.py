#!/usr/bin/env python3
"""M686: desktop UI scale audit - minimum widths at 1.0x and 1.8x the application font (Linux offscreen Qt).

Measures ``minimumSizeHint().width()`` of the W13 calculator toolbars (M56 finder row, M63 case bar), the whole W13
tab, the three M352-guarded panels and - only when ``DRILLMASTER_TEST_OUT_OF_SCOPE`` is set - the frozen W14 v2
program dialog (PRODUCT_SCOPE.md), on a throw-away SYNTHETIC database, at the
normal application font and at ``1.8x``. It is an AUDIT: it reports the widths and the growth factor and whether a
panel would exceed a reference screen width; it enforces nothing and records no budget (the M352 ratchet stays the
only budget, and budgets are never raised here). Linux font metrics are NOT Windows metrics.

    python tools/quality/ui_scale_audit_m686.py [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "quality"))
AUDIT_VERSION = "M686 UI scale audit v1"
SCALES = (1.0, 1.8)
REFERENCE_SCREEN_PX = 1920       # a common full-HD desktop width; only a reference line in the report


def _w13(db):
    from tabs.w13_Engineering_Calculator import EngineeringCalculatorTab

    return EngineeringCalculatorTab(db)


def _w14_program(db):
    from dialogs.procedure_program_dialog import ProcedureProgramDialog

    well_id = _first_well(db)
    return ProcedureProgramDialog(db, well_id, user_id=None, has_permission=lambda _p: False)


def _first_well(db):
    from core.database import Well

    with db.session_scope() as session:
        well = session.query(Well).order_by(Well.id).first()
        return well.id if well is not None else None


def targets():
    import prepush_guard_m352 as guard

    out = {"w13_tab": (_w13, None), "w13_finder_toolbar": (_w13, "calculator_finder"),
           "w13_case_bar_toolbar": (_w13, "case_bar")}
    if os.environ.get("DRILLMASTER_TEST_OUT_OF_SCOPE"):
        # frozen Prog-Proc target (PRODUCT_SCOPE.md): measured only under the out-of-scope opt-in
        out["w14_program_dialog"] = (_w14_program, None)
    for pid, (factory, _sources, _limit) in guard.PANELS.items():
        out[f"m352:{pid}"] = (factory, None)
    return out


def measure() -> dict:
    from PySide6.QtWidgets import QApplication

    sys.path.insert(0, str(ROOT / "tests"))
    from synthetic_operations import build_synthetic_operations, make_file_database

    app = QApplication.instance() or QApplication([])
    original = QApplication.font()
    base_pt = original.pointSizeF() if original.pointSizeF() > 0 else 9.0
    db = make_file_database(Path(tempfile.mkdtemp(prefix="m686_")) / "probe.db")
    build_synthetic_operations(db)
    widths: dict = {}
    try:
        for scale in SCALES:
            font = type(original)(original)
            font.setPointSizeF(base_pt * scale)
            app.setFont(font)
            for name, (factory, child) in targets().items():
                owner = factory(db)
                widget = getattr(owner, child) if child else owner
                owner.show()
                app.processEvents()
                widths.setdefault(name, {})[f"{scale:g}x"] = int(widget.minimumSizeHint().width())
                owner.hide()
                probe_owner = getattr(owner, "_probe_owner", owner)
                if hasattr(owner, "cleanup"):
                    owner.cleanup()
                probe_owner.deleteLater()
                app.processEvents()
    finally:
        app.setFont(original)
        db.engine.dispose()
    rows = {}
    for name, w in widths.items():
        small, large = w["1x"], w["1.8x"]
        rows[name] = {"1.0x_px": small, "1.8x_px": large, "growth": round(large / small, 3) if small else None,
                      "exceeds_reference_at_1.8x": large > REFERENCE_SCREEN_PX}
    return {"version": AUDIT_VERSION, "base_font_pt": base_pt, "family": original.family(),
            "reference_screen_px": REFERENCE_SCREEN_PX, "widths": rows,
            "note": "Linux offscreen font metrics; Windows Segoe UI is wider. Audit only - no budget enforced."}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", default=None)
    args = parser.parse_args(argv)
    report = measure()
    print(f"{AUDIT_VERSION}: font {report['family']} {report['base_font_pt']:g} pt; reference screen "
          f"{REFERENCE_SCREEN_PX} px")
    for name, row in report["widths"].items():
        flag = "  > reference width at 1.8x" if row["exceeds_reference_at_1.8x"] else ""
        print(f"  {name:34s} 1.0x {row['1.0x_px']:5d} px   1.8x {row['1.8x_px']:5d} px   x{row['growth']}{flag}")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
