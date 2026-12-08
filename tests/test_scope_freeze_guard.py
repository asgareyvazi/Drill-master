"""Scope-freeze guard (PROGRAMME Phase 1, A3): the 16 frozen out-of-scope modules carry their FROZEN banner, and
no in-scope module gains a NEW import of a frozen module.

(i) banner check - each frozen file's module docstring is followed by the exact Phase-1 banner line;
(ii) import wiring - today's importers of every frozen module are the committed baseline
    (tests/fixtures/frozen_imports_baseline.json). Existing wiring passes; new wiring fails and names the exact
    offending file and the frozen module it imported. Removal of wiring also fails until the owner approves a
    baseline regeneration, so the baseline only ever moves by an explicit, reviewed command:

        python tests/test_scope_freeze_guard.py --write-baseline
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).resolve().parent / "fixtures" / "frozen_imports_baseline.json"

# The Phase-1 freeze list (PRODUCT_SCOPE.md, "Frozen, pending owner removal decision").
FROZEN = {
    "core/default_procedure_templates.py": "Prog-Proc",
    "core/procedure_program.py": "Prog-Proc",
    "dialogs/procedure_program_dialog.py": "Prog-Proc",
    "tabs/w14_Procedure_Widget.py": "Prog-Proc",
    "core/api/__init__.py": "infra",
    "core/api/rest_api.py": "infra",
    "core/money.py": "side-tool",
    "core/witsml_import.py": "side-tool",
    "core/witsml_pilot.py": "side-tool",
    "dialogs/witsml_import_dialog.py": "side-tool",
    "tools/money/money_audit.py": "side-tool",
    "tools/perf/db_workload.py": "side-tool",
    "tools/perf/m80_measure.py": "side-tool",
    "tools/privacy/privacy_check.py": "side-tool",
    "tools/privacy/sanitize_ddr_workbook.py": "side-tool",
    "tools/witsml/mock_store.py": "side-tool",
}

BANNER = "# FROZEN: out of scope ({kind}) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval."


def _module_name(rel: str) -> str:
    """`core/money.py` -> `core.money`; `core/api/__init__.py` -> `core.api`."""
    stem = rel[:-3] if rel.endswith(".py") else rel
    if stem.endswith("/__init__"):
        stem = stem[: -len("/__init__")]
    return stem.replace("/", ".")


def _basename(rel: str) -> str:
    return Path(rel).stem


def _package_of(rel: str) -> str:
    """Package a file lives in: `core/cost_semantics.py` -> `core`; `core/api/x.py` -> `core.api`."""
    parent = Path(rel).parent.as_posix()
    if Path(rel).stem == "__init__":
        return _module_name(rel)
    return parent.replace("/", ".")


def _dotted_imports(rel: str) -> list[str]:
    """Every module name a file references, in `import` and `from ... import ...` form (local imports included)."""
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:  # relative import: resolve against the file's own package
                pkg = _package_of(rel).split(".")
                up = node.level - 1
                base = pkg[: len(pkg) - up] if up else pkg
                module = ".".join(base + ([module] if module else []))
            if module:
                names.append(module)
                names.extend(f"{module}.{alias.name}" for alias in node.names if alias.name != "*")
            else:
                names.extend(alias.name for alias in node.names if alias.name != "*")
    return names


def _matches(dotted: str, frozen_rel: str) -> bool:
    module = _module_name(frozen_rel)
    base = _basename(frozen_rel)
    for candidate in (module, base):
        if not candidate or candidate == "__init__":
            continue
        if dotted == candidate or dotted.startswith(candidate + "."):
            return True
    return False


def current_importers() -> dict[str, list[str]]:
    """frozen file (posix rel path) -> sorted in-scope files that import it."""
    tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.split()
    out: dict[str, list[str]] = {rel: [] for rel in FROZEN}
    for rel in tracked:
        if rel in FROZEN:
            continue  # frozen modules importing each other is not new in-scope wiring
        try:
            dotted = _dotted_imports(rel)
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        for frozen_rel in FROZEN:
            if any(_matches(name, frozen_rel) for name in dotted):
                out[frozen_rel].append(rel)
    return {rel: sorted(files) for rel, files in out.items()}


def _banner_position(src: str) -> int:
    """0-based line index where the banner must sit: first line after the module docstring (0 = top of file)."""
    tree = ast.parse(src)
    doc = tree.body[0] if tree.body else None
    if isinstance(doc, ast.Expr) and isinstance(doc.value, ast.Constant) and isinstance(doc.value.value, str):
        return doc.end_lineno  # ast end_lineno is 1-based -> next line index
    return 0


def test_frozen_modules_carry_the_banner():
    for rel, kind in FROZEN.items():
        path = ROOT / rel
        assert path.is_file(), f"frozen file missing: {rel}"
        src = path.read_text(encoding="utf-8")
        expected = BANNER.format(kind=kind)
        lines = src.splitlines()
        at = _banner_position(src)
        assert at < len(lines) and lines[at] == expected, (
            f"{rel}: banner must be the first line after the module docstring "
            f"(line {at + 1}); expected {expected!r}, found {lines[at] if at < len(lines) else '<EOF>'!r}"
        )


def test_no_new_imports_of_frozen_modules():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["modules"]
    assert set(baseline) == set(FROZEN), (
        "frozen module list and baseline disagree - regenerate the baseline only with owner approval via "
        "`python tests/test_scope_freeze_guard.py --write-baseline`"
    )
    current = current_importers()
    added = {rel: sorted(set(files) - set(baseline[rel])) for rel, files in current.items()}
    added = {rel: files for rel, files in added.items() if files}
    assert not added, (
        "NEW import wiring of a FROZEN module (PRODUCT_SCOPE.md: frozen modules must not be extended): "
        + "; ".join(f"{rel} <- {files}" for rel, files in sorted(added.items()))
        + " - route through in-scope code instead, or ask the owner to change the freeze"
    )


if __name__ == "__main__":
    if "--write-baseline" in sys.argv:
        data = {
            "_regenerate": "python tests/test_scope_freeze_guard.py --write-baseline "
                           "(only for owner-approved changes to frozen-module wiring)",
            "modules": current_importers(),
        }
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {BASELINE} ({sum(len(v) for v in data['modules'].values())} importer entries)")
    else:
        print("use --write-baseline to regenerate the committed import baseline")
        sys.exit(2)
