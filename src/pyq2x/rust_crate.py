"""Assemble a packaged PYQ tree into one Rust crate.

py2many emits one Rust file per PYQ module and treats each module as its own
crate (``extern crate <module>``). A PYQ package is a directory, so packaged
output needs a crate root (``lib.rs``) and a ``mod.rs`` per directory before the
generated files form a tree; imports then use ``crate::a::b::C::Name`` paths.
Flat (default-package) output keeps py2many's layout.
"""

from __future__ import annotations

from pathlib import Path

# Rust keywords that need a raw identifier when used as a module name.
RUST_KEYWORDS = frozenset(
    """
    as break const continue crate dylib else enum extern false fn for if impl in
    let loop macro match mod move mut no_mangle offsetof override priv pub ref
    return self Self static struct super trait true type typeof unsafe unsized
    use virtual where while yield
    """.split()
)


def _ident(name: str) -> str:
    return f"r#{name}" if name in RUST_KEYWORDS else name


def _tree(modules: list[Path]) -> dict:
    tree: dict = {}
    for module in modules:
        parts = module.with_suffix("").parts
        node = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = None
    return tree


def _write(tree: dict, directory: Path, root: bool = False) -> None:
    lines = [f"pub mod {_ident(name)};" for name in sorted(tree)]
    name = "lib.rs" if root else "mod.rs"
    (directory / name).write_text("\n".join(lines) + "\n")
    for module, children in sorted(tree.items()):
        if children is not None:
            _write(children, directory / module)


def write_crate(py_root: Path, out_dir: Path) -> Path | None:
    """Write ``lib.rs``/``mod.rs`` for a packaged PYQ tree.

    Returns the crate root, or ``None`` when the tree has no package
    directories (flat output needs no crate scaffold).
    """
    py_root = Path(py_root)
    modules = sorted(
        path.relative_to(py_root)
        for path in py_root.rglob("*.py")
        if path.name != "__init__.py"
    )
    if not any(len(module.parts) > 1 for module in modules):
        return None
    _write(_tree(modules), Path(out_dir), root=True)
    return Path(out_dir) / "lib.rs"
