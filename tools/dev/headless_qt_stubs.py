#!/usr/bin/env python3
"""Build no-op stub libraries so PySide6 can run with ``QT_QPA_PLATFORM=offscreen`` on a bare Linux container.

A container without the GL / EGL / D-Bus / xkbcommon system libraries cannot even import ``PySide6.QtGui``. This
script reads the undefined dynamic symbols of the installed Qt libraries, writes one C file per missing library with a
``return 0`` function for each symbol, and builds them with ``gcc`` into ``OUT`` (default ``~/qt-libs``).

Sandbox / headless development ONLY: nothing here is shipped, and the CI and Windows gates use the real system
libraries. Rendering through the stubs is not visual acceptance (P17).

Usage::

    python tools/dev/headless_qt_stubs.py [--out ~/qt-libs]
    LD_LIBRARY_PATH=~/qt-libs QT_QPA_PLATFORM=offscreen python -m pytest ...
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

LIBS = {  # library -> (symbol prefixes, symbol version or None)
    "libGL.so.1": (("gl",), None),
    "libEGL.so.1": (("egl",), None),
    "libdbus-1.so.3": (("dbus_",), "LIBDBUS_1_3"),
    "libxkbcommon.so.0": (("xkb_",), "V_0.5.0"),
}


def _undefined_symbols(qt_root: Path) -> set:
    names = set()
    for lib in qt_root.rglob("*.so*"):
        if not lib.is_file():
            continue
        out = subprocess.run(["nm", "-D", "--undefined-only", str(lib)], capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.split()
            if parts:
                names.add(parts[-1].split("@")[0])
    return names


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(Path.home() / "qt-libs"))
    args = parser.parse_args(argv)
    import PySide6

    qt_root = Path(PySide6.__file__).parent / "Qt"
    symbols = _undefined_symbols(qt_root)
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for lib, (prefixes, version) in LIBS.items():
        names = sorted(s for s in symbols if s.startswith(prefixes))
        base = out / lib.split(".so")[0]
        base.with_suffix(".c").write_text(
            "/* no-op stub for headless tests (never shipped) */\n"
            + "".join(f"void *{n}(void) {{ return 0; }}\n" for n in names), encoding="utf-8")
        cmd = ["gcc", "-shared", "-fPIC", "-o", str(out / lib), str(base.with_suffix(".c")), f"-Wl,-soname,{lib}"]
        if version:
            base.with_suffix(".map").write_text(f"{version} {{ global: *; }};\n", encoding="utf-8")
            cmd.append(f"-Wl,--version-script={base.with_suffix('.map')}")
        subprocess.run(cmd, check=True)
        print(f"{lib}: {len(names)} symbols")
    return 0


if __name__ == "__main__":
    sys.exit(main())
