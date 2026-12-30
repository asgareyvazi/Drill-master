"""Pin one live import entry point without deleting compatibility modules."""
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_IMPORTERS = (
    "main_window.py",
    "dialogs/excel_import_dialog.py",
    "core/ddr_import_service.py",
    "core/ddr_import_pipeline.py",
    "core/excel_intelligence.py",
)


def _imports(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_runtime_import_path_does_not_mount_legacy_profile_or_smart_template_route():
    for path in RUNTIME_IMPORTERS:
        imports = _imports(path)
        assert "dialogs.smart_template_dialog" not in imports, path
        assert "core.profile_import_engine" not in imports, path
    assert "dialogs.excel_import_dialog" in _imports("main_window.py")


def test_retained_compatibility_modules_state_their_non_runtime_role():
    smart_template = (ROOT / "dialogs/smart_template_dialog.py").read_text(encoding="utf-8")
    profile_engine = (ROOT / "core/profile_import_engine.py").read_text(encoding="utf-8")
    assert "not an application import route" in smart_template
    assert "does not persist data" in profile_engine
