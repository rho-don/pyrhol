"""Behavioral checks for JAQ final/deep-immutability lowering."""

import subprocess
import sys

import pytest
from antlr4 import CommonTokenStream, InputStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler


def _format_pyq(raw: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "black", "--quiet", "-"],
        input=raw,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def emit_pyq_source(source: str) -> str:
    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))
    return _format_pyq(Transpiler().visit(parser.compilationUnit()))


@pytest.mark.parametrize(
    "source",
    [
        """class Bad {
    public int f(final int x) {
        x = 2;
        return x;
    }
}
""",
        """class Bad {
    public int f() {
        final int x = 1;
        x = 2;
        return x;
    }
}
""",
        """class Bad {
    public int f(final int[] xs) {
        xs[0] = 2;
        return xs.length;
    }
}
""",
        """class Bad {
    public int f(final int x) {
        x++;
        return x;
    }
}
""",
    ],
    ids=["parameter", "local", "array-element", "increment"],
)
def test_jaq2pyq_rejects_final_reassignment(source: str):
    with pytest.raises(ValueError, match="cannot assign to final variable"):
        emit_pyq_source(source)


def test_jaq2pyq_freezes_dynamic_final_arrays():
    pyq = emit_pyq_source(
        """class DynamicFinal {
    public int f(int n) {
        final int[] nums = new int[n];
        final byte[] data = new byte[n];
        return nums.length + data.length;
    }
}
"""
    )

    assert "nums: Final[Tuple[i32, ...]] = tuple([0 for _ in range(n)])" in pyq
    assert "data: Final[bytes] = bytes([0 for _ in range(n)])" in pyq


def test_jaq2pyq_freezes_literal_array_elements():
    pyq = emit_pyq_source(
        """class LiteralFinal {
    public int f() {
        final String[] names = new String[] {"a,b", "c"};
        return names.length;
    }
}
"""
    )

    assert 'names: Final[Tuple[str, ...]] = ("a,b", "c")' in pyq
