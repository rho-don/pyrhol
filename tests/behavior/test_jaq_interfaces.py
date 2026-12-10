"""Behavioral checks for simple JAQ interfaces."""

import subprocess
import sys

import pytest
from antlr4 import CommonTokenStream, InputStream

from jaq2as.transpiler import AssemblyScriptTranspiler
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


def _parser(source: str) -> JavaParser:
    return JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))


def emit_pyq_source(source: str) -> str:
    return _format_pyq(Transpiler().visit(_parser(source).compilationUnit()))


def emit_as_source(source: str) -> str:
    return AssemblyScriptTranspiler().visit(_parser(source).compilationUnit())


SIMPLE_INTERFACE = """interface Greeter {
    String greet(String name);

    int count();
}

class English implements Greeter {
    String prefix;

    English(String prefix) {
        this.prefix = prefix;
    }

    public String greet(String name) {
        return prefix + name;
    }

    public int count() {
        return 1;
    }
}
"""


def test_jaq2pyq_lowers_simple_interface():
    pyq = emit_pyq_source(SIMPLE_INTERFACE)

    assert "from typing import Protocol" in pyq
    assert "class _Greeter(Protocol):" in pyq
    assert "def greet(self, name: str) -> str: ..." in pyq
    assert "def count(self) -> i32: ..." in pyq
    assert "class _English(_Greeter):" in pyq


def test_jaq2as_lowers_simple_interface():
    assemblyscript = emit_as_source(SIMPLE_INTERFACE)

    assert "interface Greeter {" in assemblyscript
    assert "greet(name: string): string;" in assemblyscript
    assert "count(): i32;" in assemblyscript
    assert "class English implements Greeter {" in assemblyscript


@pytest.mark.parametrize("emit", [emit_pyq_source, emit_as_source], ids=["pyq", "as"])
@pytest.mark.parametrize(
    "source,error",
    [
        (
            "interface Bad extends Other { int value(); }",
            "interface inheritance is not supported",
        ),
        ("interface Bad<T> { T value(); }", "generic interfaces are not supported"),
        ("interface Bad { int value; }", "only contain method signatures"),
        (
            "interface Bad { default int value() { return 1; } }",
            "default and static methods are not supported",
        ),
        (
            "interface Bad { static int value() { return 1; } }",
            "default and static methods are not supported",
        ),
    ],
    ids=["extends", "generic", "field", "default-method", "static-method"],
)
def test_interfaces_reject_unsupported_members(emit, source: str, error: str):
    with pytest.raises(ValueError, match=error):
        emit(source)
