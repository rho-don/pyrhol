"""Behavioral checks for JAQ simple `break` in loops and switch cases."""

import ast

import pytest
from antlr4 import CommonTokenStream, InputStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler


def emit(source: str) -> str:
    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))
    return Transpiler().visit(parser.compilationUnit())


def lines(source: str) -> list[str]:
    return [line.strip() for line in source.splitlines() if line.strip()]


def test_break_in_while_is_emitted():
    pyq = emit(
        """class Breaks {
    static int f(int n) {
        while (n > 0) {
            if (n == 3) {
                break;
            }
            n = n - 1;
        }
        return n;
    }
}
"""
    )

    assert "break" in lines(pyq)
    ast.parse(pyq)


def test_break_in_classic_for_is_emitted():
    pyq = emit(
        """class Breaks {
    static int f(int[] values, int target) {
        int found = -1;
        for (int i = 0; i < values.length; i++) {
            if (values[i] == target) {
                found = i;
                break;
            }
        }
        return found;
    }
}
"""
    )
    emitted = lines(pyq)

    assert "break" in emitted
    assert "i += 1" in emitted
    ast.parse(pyq)


def test_break_in_enhanced_for_is_emitted():
    pyq = emit(
        """class Breaks {
    static int f(int[] values) {
        int found = 0;
        for (int value : values) {
            if (value < 0) {
                found = value;
                break;
            }
        }
        return found;
    }
}
"""
    )

    assert "break" in lines(pyq)
    ast.parse(pyq)


def test_break_outside_loop_or_switch_is_rejected():
    with pytest.raises(ValueError, match="break is only supported in loops"):
        emit(
            """class Breaks {
    static int f(int n) {
        if (n > 0) {
            break;
        }
        return n;
    }
}
"""
        )


def test_labeled_break_is_rejected():
    with pytest.raises(ValueError, match="labeled break is not supported"):
        emit(
            """class Breaks {
    static int f(int n) {
        while (n > 0) {
            break outer;
        }
        return n;
    }
}
"""
        )


def test_continue_is_rejected():
    with pytest.raises(ValueError, match="continue is not supported"):
        emit(
            """class Breaks {
    static int f(int n) {
        while (n > 0) {
            continue;
        }
        return n;
    }
}
"""
        )


def test_switch_break_remains_a_case_terminator():
    pyq = emit(
        """class Breaks {
    static int f(int n) {
        int r = 0;
        switch (n) {
            case 1:
                r = 10;
                break;
            default:
                r = 20;
        }
        return r;
    }
}
"""
    )
    emitted = lines(pyq)
    text = "\n".join(emitted)

    assert "break" not in emitted
    assert "if n == 1:" in text
    assert "else:" in text
    assert "r = 10" in text
