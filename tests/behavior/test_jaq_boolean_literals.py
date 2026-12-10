"""Behavioral checks for JAQ boolean literal lowering."""

import ast

from antlr4 import CommonTokenStream, InputStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler


def emit(source: str) -> str:
    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))
    return Transpiler().visit(parser.compilationUnit())


def lines(source: str) -> list[str]:
    return [line.strip() for line in source.splitlines() if line.strip()]


def test_boolean_local_initializer_and_assignment_use_python_literals():
    pyq = emit(
        """class Flags {
    static boolean f() {
        boolean found = false;
        found = true;
        return found;
    }
}
"""
    )
    emitted = lines(pyq)

    assert "found = False" in emitted
    assert "found = True" in emitted
    ast.parse(pyq)


def test_boolean_return_uses_python_literals():
    pyq = emit(
        """class Flags {
    static boolean yes() {
        return true;
    }
}
"""
    )

    assert "return True" in lines(pyq)
    ast.parse(pyq)


def test_boolean_ternary_uses_python_literals():
    pyq = emit(
        """class Flags {
    static boolean positive(int n) {
        boolean flag = n > 0 ? true : false;
        return flag;
    }
}
"""
    )

    assert "flag = True if n > 0 else False" in lines(pyq)
    ast.parse(pyq)


def test_boolean_call_argument_uses_python_literals():
    pyq = emit(
        """class Flags {
    static void f() {
        System.out.println(false);
    }
}
"""
    )

    assert "print(False)" in lines(pyq)
    ast.parse(pyq)
