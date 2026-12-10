"""Behavioral checks for the restricted JAQ array-copy surface."""

from pathlib import Path

import pytest
from antlr4 import CommonTokenStream, FileStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler


def emit(source: str, tmp_path: Path, stem: str = "Main") -> str:
    java = tmp_path / f"{stem}.java"
    java.write_text(source)
    parser = JavaParser(CommonTokenStream(JavaLexer(FileStream(str(java)))))
    return Transpiler().visit(parser.compilationUnit())


def test_clone_and_copy_of_range_lower_to_slices(tmp_path: Path):
    text = emit(
        """class Main {
    static int[] run(int[] values, int lo, int hi) {
        int[] segment = Arrays.copyOfRange(values, lo, hi);
        int[] whole = values.clone();
        return segment;
    }
}
""",
        tmp_path,
    )

    assert "values[lo:hi]" in text
    assert "values[:]" in text


def test_fully_qualified_copy_of_range_is_accepted(tmp_path: Path):
    text = emit(
        """class Main {
    static int[] run(int[] values, int hi) {
        return java.util.Arrays.copyOfRange(values, 0, hi);
    }
}
""",
        tmp_path,
    )

    assert "values[0:hi]" in text


def test_system_arraycopy_is_rejected(tmp_path: Path):
    with pytest.raises(ValueError, match="System.arraycopy is not supported"):
        emit(
            """class Main {
    static void run(int[] a, int[] b) {
        System.arraycopy(a, 0, b, 0, a.length);
    }
}
""",
            tmp_path,
        )


def test_clone_requires_an_array_receiver(tmp_path: Path):
    with pytest.raises(ValueError, match="clone\\(\\) is only supported on arrays"):
        emit(
            """class Main {
    static int run(int value) {
        return value.clone();
    }
}
""",
            tmp_path,
        )
