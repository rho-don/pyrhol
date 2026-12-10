"""Guard the package boundary: only pyq2x may reach into vendored py2many."""

import ast
from pathlib import Path

from pyq2x import ALL_SETTINGS, FAKE_ARGS, main


def test_pyq2x_exposes_the_target_stage():
    assert callable(main)
    assert "rust" in ALL_SETTINGS
    assert FAKE_ARGS.indent == 4


def test_pyqcli_does_not_import_py2many_directly():
    package = Path(__file__).resolve().parents[1] / "src" / "pyqcli"
    for path in package.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            else:
                continue
            for module in modules:
                assert not module.startswith(
                    "py2many"
                ), f"{path.name} imports {module}; use pyq2x instead"
