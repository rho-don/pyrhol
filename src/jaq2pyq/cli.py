"""Console script for the JAQ -> PYQ emitter."""

import argparse
import logging
import sys
from pathlib import Path

from antlr4 import CommonTokenStream, FileStream, StdinStream
from antlr4.tree.Trees import Trees

from pyq_common import __version__

from .lang.JavaLexer import JavaLexer
from .lang.JavaParser import JavaParser
from .packages import parse_stream, write_all
from .transpiler import Transpiler

logger = logging.getLogger("jaq2pyq")


def _dump(file_name: str) -> int:
    stream = StdinStream() if file_name == "-" else FileStream(file_name)
    lexer = JavaLexer(stream)
    parser = JavaParser(CommonTokenStream(lexer))
    print(Trees.toStringTree(parser.compilationUnit(), None, parser))
    return 0


def _emit_stdin() -> int:
    tree = parse_stream(StdinStream())
    sys.stdout.write(Transpiler().visit(tree))
    return 0


def main(args=None):
    """Console script for the JAQ -> PYQ emitter."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--version",
        action="version",
        version=f"jaq2pyq {__version__}",
        help="show the workspace version and exit",
    )
    parser.add_argument(
        "--dump",
        default=False,
        action="store_true",
        help="dump ast instead of transpiling",
    )
    parser.add_argument("--outdir", default=None, help="Output directory")
    parser.add_argument("-l", "--log-level", default="INFO", help="set log level")

    args, rest = parser.parse_known_args(args=args)

    try:
        logging.basicConfig(level=args.log_level)
        console = logging.StreamHandler()
        console.setLevel(logging.root.level)
        formatter = logging.Formatter("%(name)-12s: %(levelname)-8s %(message)s")
        console.setFormatter(formatter)
        logger.addHandler(console)
    except ValueError:
        logging.error(f"Invalid log level: {args.log_level}")
        sys.exit(1)

    if not rest:
        rest = ["-"]

    try:
        if args.dump:
            return max(_dump(name) for name in rest)

        rv = 0
        if "-" in rest:
            rv |= _emit_stdin()
        files = [Path(name) for name in rest if name != "-"]
        if files:
            # One batch per run: Java package references are implicit, so the
            # imports of a file depend on the other files being transpiled.
            for path in write_all(files, Path(args.outdir or ".")):
                logger.info(f"wrote output to: {path}")
        return rv
    except ValueError as exc:
        logger.error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
