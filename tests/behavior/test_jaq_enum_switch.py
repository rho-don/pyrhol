"""Behavioral checks for simple JAQ enums and switch lowering."""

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


def test_jaq2pyq_lowers_enum_and_int_switch():
    pyq = emit_pyq_source(
        """enum Mode { ON, OFF }

class Switches {
    int fromMode(Mode mode) {
        switch (mode) {
            case ON:
                return 1;
            default:
                return 0;
        }
    }

    int fromInt(int value) {
        switch (value) {
            case 1:
            case 2:
                return 2;
            default:
                return 3;
        }
    }
}
"""
    )

    assert "from enum import IntEnum" in pyq
    # default/package-private Java types are encoded as internal in PYQ
    assert "class _Mode(IntEnum):" in pyq
    assert "mode == _Mode.ON" in pyq
    assert "value == 1 or value == 2" in pyq


def test_jaq2pyq_rejects_switch_fallthrough():
    with pytest.raises(ValueError, match="switch fallthrough is not supported"):
        emit_pyq_source(
            """class Bad {
    int f(int value) {
        switch (value) {
            case 1:
                value = 2;
            case 2:
                return value;
        }
        return 0;
    }
}
"""
        )


@pytest.mark.parametrize(
    "enum_body",
    [
        "enum Bad { A(1) }",
        "enum Bad { A { int value() { return 1; } } }",
        "enum Bad { A; int value; }",
    ],
    ids=["constant-args", "constant-body", "enum-fields"],
)
def test_jaq2pyq_rejects_enum_bodies_beyond_fieldless_constants(enum_body: str):
    with pytest.raises(
        ValueError,
        match="only simple enums|enum bodies|enum constant arguments|simple enums support|constant bodies",
    ):
        emit_pyq_source(enum_body + "\nclass C { }\n")


def emit_as_source(source: str) -> str:
    from jaq2as.transpiler import AssemblyScriptTranspiler

    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))
    return AssemblyScriptTranspiler().visit(parser.compilationUnit())


def test_jaq2pyq_lowers_literal_enum_constructor():
    pyq = emit_pyq_source(
        """enum Coin {
    PENNY(1),
    NICKEL(5);
    final int value;
    Coin(int value) { this.value = value; }
}

class Use {
    static int f() {
        return Coin.PENNY.value;
    }

    static String n() {
        return Coin.PENNY.name();
    }
}
"""
    )

    assert "class _Coin(IntEnum):" in pyq
    assert "PENNY = 1" in pyq
    assert "NICKEL = 5" in pyq
    assert "_Coin.PENNY.value" in pyq
    assert "_Coin.PENNY.name" in pyq


def test_jaq2as_lowers_literal_enum_constructor():
    as_src = emit_as_source(
        """enum Coin {
    PENNY(1),
    NICKEL(5);
    final int value;
    Coin(int value) { this.value = value; }
}

class Use {
    static int f() {
        return Coin.PENNY.value;
    }
}
"""
    )
    assert "class Coin" in as_src
    assert 'static readonly PENNY: Coin = new Coin("PENNY", 1);' in as_src
    assert "readonly value: i32;" in as_src
    assert "return Coin.PENNY.value;" in as_src
