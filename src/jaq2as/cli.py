"""Console script for the JAQ -> AssemblyScript emitter."""

from __future__ import annotations

import argparse
from pathlib import Path

from pyq_common import __version__

from .transpiler import transpile_file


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
    parser = argparse.ArgumentParser(
        prog="jaq2as", description="Emit readable AssemblyScript from JAQ sources."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"jaq2as {__version__}",
        help="show the workspace version and exit",
    )
    parser.add_argument("inputs", nargs="+", type=Path, help=".java files or dirs")
    parser.add_argument("-o", "--out", type=Path, default=Path("out/jaq2as"))
    args = parser.parse_args(argv)

    try:
        files = _java_files(args.inputs)
    except ValueError as exc:
        parser.error(str(exc))

    args.out.mkdir(parents=True, exist_ok=True)
    for source in files:
        output = args.out / f"{source.stem}.ts"
        output.write_text(transpile_file(source))
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
