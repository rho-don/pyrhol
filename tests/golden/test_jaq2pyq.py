"""Golden conformance for JAQ -> PYQ."""

import subprocess
import sys
from pathlib import Path

import pytest
from antlr4 import CommonTokenStream, FileStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "conformance" / "golden" / "jaq" / "cases"
EXPECTED = ROOT / "conformance" / "golden" / "jaq" / "expected" / "pyq"


def _format_pyq(raw: str) -> str:
    # The fork goldens are black-formatted, so format the emitted PYQ the same
    # way before comparing. The pinned black version is part of the test extra.
    result = subprocess.run(
        [sys.executable, "-m", "black", "--quiet", "-"],
        input=raw,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def emit_pyq(source: Path) -> str:
    parser = JavaParser(CommonTokenStream(JavaLexer(FileStream(str(source)))))
    return _format_pyq(Transpiler().visit(parser.compilationUnit()))


@pytest.mark.parametrize("source", sorted(CASES.glob("*.java")), ids=lambda p: p.stem)
def test_jaq2pyq_matches_conformance(source: Path):
    expected = EXPECTED / f"{source.stem}.py"
    assert emit_pyq(source) == expected.read_text()
