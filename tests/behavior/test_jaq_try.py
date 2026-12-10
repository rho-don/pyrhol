"""Behavioral checks for JAQ try/catch/throw lowering."""

import subprocess
import sys
import pytest
from antlr4 import CommonTokenStream, InputStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler
from pyqcli.pipeline import find_tool, transpile

SOURCE = """public class TryCatch {
    public static int divide(int a, int b) throws RuntimeException {
        if (b == 0) {
            throw new RuntimeException("division by zero");
        }
        return a / b;
    }

    public static int safeDivide(int a, int b) {
        try {
            return divide(a, b);
        } catch (RuntimeException e) {
            return 0;
        } finally {
            System.out.println("done");
        }
    }

    public static void main(String[] args) {
        System.out.println(safeDivide(8, 2));
    }
}
"""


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


def test_jaq2pyq_uses_native_exception_semantics():
    pyq = emit_pyq_source(SOURCE)

    assert "def divide(a: i32, b: i32) -> i32:" in pyq
    assert 'raise Exception("division by zero")' in pyq
    assert "try:" in pyq
    assert "except Exception as e:" in pyq
    assert "finally:" in pyq
    assert "Result[" not in pyq
    assert "Ok(" not in pyq
    assert "Error(" not in pyq


def test_jaq2pyq_rejects_unsupported_catch_types():
    with pytest.raises(ValueError, match="Unsupported catch type"):
        emit_pyq_source(
            """class Bad {
    static int f() {
        try {
            return 1;
        } catch (IllegalStateException e) {
            return 0;
        }
    }
}
"""
        )


def test_try_catch_uses_native_assemblyscript_syntax():
    from jaq2as.transpiler import AssemblyScriptTranspiler

    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(SOURCE))))
    assemblyscript = AssemblyScriptTranspiler().visit(parser.compilationUnit())

    assert 'throw new Error("division by zero");' in assemblyscript
    assert "try {" in assemblyscript
    assert "catch (e) {" in assemblyscript
    assert "finally {" in assemblyscript


def test_try_catch_lowers_to_result_checks_for_rust(tmp_path):
    source = tmp_path / "TryCatch.java"
    source.write_text(SOURCE)

    results = transpile([source], tmp_path, ["rust"])
    rust = results["rust"][0].read_text()

    assert "pub fn divide(a: i32, b: i32) -> Result<i32, String>" in rust
    assert 'return Err("division by zero".to_string());' in rust
    assert "let __try_result_" in rust
    assert "match __try_result_" in rust
    assert "Ok(value) =>" in rust
    assert "Err(e) =>" in rust


@pytest.mark.skipif(find_tool("rustc") is None, reason="rustc not installed")
def test_try_catch_rust_type_checks(tmp_path):
    source = tmp_path / "TryCatch.java"
    source.write_text(SOURCE)

    results = transpile([source], tmp_path, ["rust"], verify=True)

    assert results["rust"][0].with_suffix(".rmeta").exists()
