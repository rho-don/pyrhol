"""Console script for the experimental JAQ -> TypeScript/JREE emitter."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from pyq_common import __version__

from .transpiler import DEFAULT_WORKSPACE_ROOT, transpile_files


def find_tool(name: str, workspace_root: Path = DEFAULT_WORKSPACE_ROOT) -> str | None:
    """Find an npm tool, including this workspace's local ``node_modules/.bin``."""
    bin_dir = workspace_root / "node_modules" / ".bin"
    entries = [str(bin_dir)] if bin_dir.is_dir() else []
    entries.extend(os.environ.get("PATH", "").split(os.pathsep))
    return shutil.which(name, path=os.pathsep.join(entries))


def _java_files(inputs: list[Path]) -> list[Path]:
    files: list[Path] = []
    for item in inputs:
        if item.is_dir():
            files.extend(sorted(item.rglob("*.java")))
        elif item.suffix == ".java":
            files.append(item)
        else:
            raise ValueError(f"not a .java file or directory: {item}")
    if not files:
        raise ValueError("no .java inputs found")
    return files


def main(argv: list[str] | None = None) -> int:
    workspace = Path(DEFAULT_WORKSPACE_ROOT)
    parser = argparse.ArgumentParser(
        prog="jaq2jree",
        description="Emit readable TypeScript with JREE runtime types from JAQ.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"jaq2jree {__version__}",
        help="show the workspace version and exit",
    )
    parser.add_argument("inputs", nargs="+", type=Path, help=".java files or dirs")
    parser.add_argument("-o", "--out", type=Path, default=Path("out/jaq2jree"))
    args = parser.parse_args(argv)

    tools = {name: find_tool(name, workspace) for name in ("java2ts", "prettier")}
    missing = [name for name, tool in tools.items() if tool is None]
    if missing:
        parser.error(
            f"missing npm tool(s): {', '.join(missing)}; run 'npm install' first"
        )

    try:
        files = _java_files(args.inputs)
    except ValueError as exc:
        parser.error(str(exc))

    outputs, warnings = transpile_files(
        files,
        args.out,
        java2ts=tools["java2ts"],
        prettier=tools["prettier"],
        workspace_root=workspace,
    )
    for warning in warnings:
        print(f"warning: {warning}")
    for output in outputs:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
