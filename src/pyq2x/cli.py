"""Console script for the PYQ -> target-language transpilers."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from py2many.cli import main as _py2many_main
from pyq_common import __version__

from .go_module import write_module


def _write_go_module(argv: list[str]) -> None:
    """Add ``go.mod`` for directory-mode Go runs (py2many has no hook)."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--go", action="store_true")
    parser.add_argument("--outdir")
    parser.add_argument("paths", nargs="*")
    ns, _ = parser.parse_known_args(argv)
    if not ns.go:
        return
    for path in ns.paths:
        source = Path(path)
        if not source.is_dir():
            continue
        out_dir = (
            Path(ns.outdir)
            if ns.outdir is not None
            else source.parent / f"{source.name}-py2many"
        )
        if out_dir.is_dir():
            write_module(source, out_dir)


def main(argv: list[str] | None = None) -> int:
    """Delegate to py2many while keeping a PYQ-facing command name."""
    args = list(sys.argv[1:]) if argv is None else list(argv)
    if "--version" in args:
        # py2many has its own --version; this workspace ships one release.
        print(f"pyq2x {__version__}")
        return 0
    rv = _py2many_main(args)
    _write_go_module(args)
    return int(rv) if rv else 0


if __name__ == "__main__":
    raise SystemExit(main())
