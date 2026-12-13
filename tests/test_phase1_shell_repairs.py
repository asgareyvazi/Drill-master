"""Phase 1 shell repairs: U-1 (W13 text follows the application font), O-8 (Calculation History fits a 1920 px
screen at 1.8x font) and O-1 (WITSML DNS rebinding: resolve once, refuse bad addresses, pin every request).

Oracles are independent of the implementation: the U-1 sizes are hand arithmetic (12 px = 9 pt at 96 DPI), the O-8
limit is the physical screen width, and the O-1 resolver is a scripted fake whose answers change between calls.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from core import ui_scale
from core import witsml_pilot as wp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --------------------------------------------------------------------------------------------- U-1 pure functions
def test_u1_reference_font_keeps_the_designed_size():
    # 12 px at 96 DPI is 9 pt (12 * 72 / 96); at the 9 pt reference font nothing changes visually.
    assert ui_scale.scaled_point_size(12, 9.0) == 9.0
    assert ui_scale.scaled_point_size(16, 9.0) == 12.0


def test_u1_enlarged_font_scales_proportionally():
    # 16.2 pt is 1.8x the reference: 12 px -> 9 pt * 1.8 = 16.2 pt; 10 px -> 7.5 pt * 1.8 = 13.5 pt.
    assert ui_scale.scaled_point_size(12, 16.2) == pytest.approx(16.2)
    assert ui_scale.scaled_point_size(10, 16.2) == pytest.approx(13.5)


def test_u1_only_font_size_px_is_rewritten():
    css = "QLabel { color: #333; padding: 4px; border-radius: 6px; font-size: 12px; font-weight: bold; }"
    out = ui_scale.scale_px_fonts(css, 16.2)
    assert out == "QLabel { color: #333; padding: 4px; border-radius: 6px; font-size: 16.2pt; font-weight: bold; }"
    assert ui_scale.scale_px_fonts("font-size: 11pt; margin: 3px;", 16.2) == "font-size: 11pt; margin: 3px;"


@pytest.mark.parametrize("px, pt", [(0, 9.0), (-3, 9.0), (12, 0.0), (12, -1.0)])
def test_u1_invalid_sizes_are_refused(px, pt):
    with pytest.raises(ValueError):
        ui_scale.scaled_point_size(px, pt)


# --------------------------------------------------------------------------------------------- U-1 in the real tab
_W13_CHILD = textwrap.dedent(
    """
    import os, re
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
    app = QApplication.instance() or QApplication([])
    for name in ("information", "warning", "critical"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    font = QApplication.font()
    font.setPointSizeF(16.2)
    app.setFont(font)
    from tabs.w13_Engineering_Calculator import EngineeringCalculatorTab
    tab = EngineeringCalculatorTab()
    px_left = [w.objectName() or type(w).__name__ for w in [tab, *tab.findChildren(QLabel)]
               if re.search(r"font-size:\\s*\\d+(\\.\\d+)?px", w.styleSheet() or "")]
    assert not px_left, ("pixel font sizes left after U-1", px_left[:5])
    sizes = sorted({float(m) for w in tab.findChildren(QLabel)
                    for m in re.findall(r"font-size:\\s*([\\d.]+)pt", w.styleSheet() or "")})
    assert sizes, "no scaled label found"
    assert min(sizes) >= 13.5 - 1e-9, sizes      # the smallest W13 px size (10 px) at 1.8x
    print("OK", sizes)
    """
)


def test_u1_w13_labels_grow_at_enlarged_font():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DRILLMASTER_ENV="test")
    env["PYTHONPATH"] = os.pathsep.join(p for p in (ROOT, env.get("PYTHONPATH", "")) if p)
    proc = subprocess.run([sys.executable, "-c", _W13_CHILD], cwd=ROOT, env=env, capture_output=True, text=True,
                          timeout=240)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-4000:]
    assert "OK" in proc.stdout


# --------------------------------------------------------------------------------------------- O-8 layout
_O8_CHILD = textwrap.dedent(
    """
    import os, sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, "tools/quality")
    import prepush_guard_m352 as g
    width = g.measure(["calculation_history"])["calculation_history"]
    print("WIDTH", width)
    """
)


def test_o8_calculation_history_fits_1920_at_enlarged_font():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DRILLMASTER_ENV="test")
    env["PYTHONPATH"] = os.pathsep.join(p for p in (ROOT, os.path.join(ROOT, "tests"), env.get("PYTHONPATH", ""))
                                        if p)
    proc = subprocess.run([sys.executable, "-c", _O8_CHILD], cwd=ROOT, env=env, capture_output=True, text=True,
                          timeout=240)
    assert proc.returncode == 0, proc.stderr[-4000:]
    width = int(proc.stdout.split("WIDTH", 1)[1].split()[0])
    assert width < 1920, width


def test_o8_actions_are_split_into_case_and_records_rows():
    source = open(os.path.join(ROOT, "tabs", "calculation_history_tab.py"), encoding="utf-8").read()
    assert 'actions.addWidget(QLabel("Case:"))' in source
    assert 'records.addWidget(QLabel("Records:"))' in source
    records_line = next(line for line in source.splitlines() if "for button in (self.archive_btn" in line)
    assert "self.compare_btn" not in records_line


# --------------------------------------------------------------------------------------------- O-1 DNS rebinding
def _info(address):
    family = 10 if ":" in address else 2
    return (family, 1, 6, "", (address, 443) if family == 2 else (address, 443, 0, 0))


def test_o1_name_resolving_to_metadata_address_is_refused():
    with pytest.raises(wp.WitsmlError) as exc:
        wp.resolve_and_pin("store.example.test", 443, resolver=lambda *a: [_info("169.254.169.254")])
    assert exc.value.category == wp.CONFIG


def test_o1_any_bad_address_refuses_the_whole_name():
    answers = [_info("10.1.2.3"), _info("169.254.169.254")]
    with pytest.raises(wp.WitsmlError):
        wp.resolve_and_pin("store.example.test", 443, resolver=lambda *a: answers)


@pytest.mark.parametrize("bad", ["::ffff:169.254.169.254", "0.0.0.0", "224.0.0.1", "fe80::1%eth0", "240.0.0.1"])
def test_o1_refused_address_classes(bad):
    with pytest.raises(wp.WitsmlError):
        wp.resolve_and_pin("store.example.test", 443, resolver=lambda *a: [_info(bad)])


def test_o1_private_and_loopback_stay_allowed_for_on_premises():
    assert wp.resolve_and_pin("store.example.test", 443, resolver=lambda *a: [_info("10.20.30.40")]) == "10.20.30.40"
    assert wp.resolve_and_pin("127.0.0.1", 443) == "127.0.0.1"


def test_o1_unresolvable_name_is_a_transport_error_not_a_default():
    def fail(*_a):
        raise OSError("no such host")
    with pytest.raises(wp.WitsmlError) as exc:
        wp.resolve_and_pin("store.example.test", 443, resolver=fail)
    assert exc.value.category == wp.TRANSPORT
    with pytest.raises(wp.WitsmlError):
        wp.resolve_and_pin("store.example.test", 443, resolver=lambda *a: [])


def test_o1_transport_resolves_once_and_connects_every_page_to_the_pinned_address(monkeypatch):
    import socket

    answers = iter([[_info("10.0.0.5")], [_info("169.254.169.254")]])    # a rebinding DNS: second answer moves
    calls = []

    def resolver(host, port, *rest):
        calls.append(host)
        return next(answers)

    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    connected = []

    def fake_connect(address, *a, **k):
        connected.append(address)
        raise OSError("stop before TLS")

    monkeypatch.setattr(socket, "create_connection", fake_connect)
    spec = wp.ConnectionSpec(url="https://store.example.test/witsml", username="u", timeout_s=5, max_retries=0)
    send = wp.http_transport(spec, lambda: "pw")
    for _page in range(3):
        with pytest.raises(wp.WitsmlError):
            send(b"<x/>")
    assert calls == ["store.example.test"]                      # resolved exactly once
    assert connected == [("10.0.0.5", 443)] * 3                 # every page went to the pinned address


def test_o1_environment_proxy_is_not_used(monkeypatch):
    import urllib.request

    monkeypatch.setenv("https_proxy", "http://proxy.example.test:3128")
    monkeypatch.setenv("http_proxy", "http://proxy.example.test:3128")
    unpinned = urllib.request.build_opener()               # control: urllib would honour the environment proxy
    assert any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in unpinned.handlers)
    opener = wp.build_opener("10.0.0.5")
    assert not any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in opener.handlers)
