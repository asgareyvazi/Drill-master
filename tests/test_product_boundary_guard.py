"""Regression guards for DrillMaster's standalone product boundary.

These tests prevent accidental code/package coupling to DrillAI, Prog-Proc, or a
shared drilling core. They intentionally do not delete or modify the frozen
legacy procedure/program surfaces; removal needs a separate owner-approved PR.
"""
from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PRODUCT_DIRS = ("core", "dialogs", "tabs", "ui", "config")
PRODUCT_FILES = ("app.py", "main_window.py", "run.py", "reset_database.py")

# Canonicalised distribution/import roots that would couple this standalone
# application to either sibling product or to a shared implementation package.
FORBIDDEN_ROOTS = frozenset(
    {
        "drillai",
        "drill_ai",
        "progproc",
        "prog_proc",
        "shared_core",
        "drilling_shared",
        "shared_drilling_core",
    }
)


def _canonical_name(value: str) -> str:
    return re.sub(r"[-_.]+", "_", value.strip().lower())


def _product_python_files() -> list[Path]:
    files = [ROOT / name for name in PRODUCT_FILES if (ROOT / name).is_file()]
    for directory in PRODUCT_DIRS:
        files.extend(sorted((ROOT / directory).rglob("*.py")))
    return files


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


def test_distribution_identity_remains_drillmaster_only():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert _canonical_name(project["name"]) == "drillmaster"


@pytest.mark.parametrize("dependency", tomllib.loads(
    (ROOT / "pyproject.toml").read_text(encoding="utf-8")
)["project"].get("dependencies", []))
def test_runtime_dependencies_do_not_include_sibling_or_shared_products(dependency: str):
    distribution = re.split(r"[<>=!~\[ ;]", dependency, maxsplit=1)[0]
    assert _canonical_name(distribution) not in FORBIDDEN_ROOTS


def test_product_code_does_not_import_sibling_or_shared_products():
    violations: list[str] = []
    for path in _product_python_files():
        forbidden = sorted(
            root for root in _imports(path)
            if _canonical_name(root) in FORBIDDEN_ROOTS
        )
        if forbidden:
            violations.append(f"{path.relative_to(ROOT)}: {', '.join(forbidden)}")
    assert not violations, "cross-product imports are forbidden:\n" + "\n".join(violations)


def test_no_sibling_or_shared_product_package_exists_in_this_repository():
    package_roots = {
        _canonical_name(path.name)
        for path in ROOT.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    }
    assert package_roots.isdisjoint(FORBIDDEN_ROOTS)


def test_scope_document_keeps_the_standalone_boundary_explicit():
    scope = (ROOT / "PRODUCT_SCOPE.md").read_text(encoding="utf-8")
    required = (
        "completely independent product",
        "must not share code, internal packages, or implementation structure",
        "DrillMaster must not implement those features",
    )
    missing = [statement for statement in required if statement not in scope]
    assert not missing, f"PRODUCT_SCOPE.md lost boundary statements: {missing}"
