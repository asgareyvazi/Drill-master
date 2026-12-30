"""Keep package Python metadata aligned with the supported runtime lock."""
from pathlib import Path
import tomllib


def test_project_metadata_matches_locked_python_support():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock_header = (root / "requirements-lock.txt").read_text(encoding="utf-8").splitlines()[:4]

    assert project["project"]["requires-python"] == ">=3.11,<3.14"
    assert any("Python 3.11-3.13" in line for line in lock_header)
