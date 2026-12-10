"""Command-line entry point for the composed JAQ/PYQ pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from pyq_common import __version__

from .pipeline import LANGUAGES, transpile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="java2x",
        description=(
            "Transpile JAQ to PYQ, then to Rust or another PYQ target; "
            "AssemblyScript and the experimental typescript-jree targets are "
            "emitted directly from JAQ by jaq2as and jaq2jree."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"java2x {__version__}",
        help="show the workspace version and exit",
    )
    parser.add_argument(
        "inputs", nargs="+", type=Path, help=".java files or directories"
    )
    parser.add_argument(
        "-l",
        "--lang",
        action="append",
        choices=LANGUAGES,
        help="target language; repeatable (default: rust)",
    )
    parser.add_argument(
        "-o", "--out", type=Path, default=Path("out"), help="output root"
    )
    parser.add_argument(
        "--python-only", action="store_true", help="stop after langspec Python"
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help=(
            "type-check Rust with rustc, build Go with go build, compile JAQ "
            "with javac --release 6, compile AssemblyScript to WASM/WAT with "
            "asc, and type-check typescript-jree with tsc (requires local "
            "toolchains)"
        ),
    )
    args = parser.parse_args(argv)

    langs = args.lang or ["rust"]
    try:
        results = transpile(
            args.inputs,
            args.out,
            langs,
            args.python_only,
            verify=args.verify,
        )
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))

    for stage, files in results.items():
        for path in files:
            print(f"{stage:8} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
