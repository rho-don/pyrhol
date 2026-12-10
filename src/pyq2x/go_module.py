"""Scaffold a packaged PYQ tree as one Go module.

Go packages are directories, and py2many names imports after the class file.
Package mode therefore emits one directory per PYQ package plus a ``go.mod``
that gives those import paths a module prefix; flat output keeps py2many's
single-directory layout and needs no module file.
"""

from __future__ import annotations

from pathlib import Path

from py2many.pygo.transpiler import GO_MODULE


def write_module(py_root: Path, out_dir: Path) -> Path | None:
    """Write ``go.mod`` for a packaged PYQ tree.

    Returns the module file, or ``None`` when the tree has no package
    directories (flat output needs no scaffold).
    """
    py_root = Path(py_root)
    modules = [
        path.relative_to(py_root)
        for path in py_root.rglob("*.py")
        if path.name != "__init__.py"
    ]
    if not any(len(module.parts) > 1 for module in modules):
        return None
    go_mod = Path(out_dir) / "go.mod"
    go_mod.write_text(f"module {GO_MODULE}\n\ngo 1.21\n")
    return go_mod
