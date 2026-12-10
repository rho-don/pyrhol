"""End-to-end coverage for the shared reserved-word policy."""

import textwrap
from pathlib import Path

import pytest

from pyq2x import ALL_SETTINGS
from pyq2x.cli import main as pyq2x_main
from pyqcli.pipeline import to_pyq, to_target, transpile

# SMT only lowers a tiny expression subset and emits no class body, so the
# class-based round trip below cannot exercise it.  It gets a dedicated test.
PYQ_TARGETS = sorted(set(ALL_SETTINGS) - {"smt"})

INSTANCE_METHOD = textwrap.dedent(
    """\
    class KeywordTargets {
        int match(int fn, int lambda) {
            return fn + lambda;
        }
    }
    """
)

RICH_NAMES = textwrap.dedent(
    """\
    class RichKeywords {
        static final int None = 7;
        int self;

        RichKeywords(int self) {
            this.self = self;
        }

        int match(int fn, int lambda) {
            int match_ = fn + lambda;
            return match_ + self + None;
        }

        int call() {
            return match(1, 2) + this.self;
        }
    }
    """
)


def test_jaq_escapes_declarations_and_references(tmp_path: Path):
    source = tmp_path / "RichKeywords.java"
    source.write_text(RICH_NAMES)

    results = transpile([source], tmp_path / "out", stop_after_python=True)
    pyq = results["python"][0].read_text()

    # Default/package-private Java members are encoded as "_" in PYQ.
    assert "_None: i32 = 7" in pyq
    assert "    _self: i32" in pyq
    assert "def __init__(self, self_: i32):" in pyq
    assert "self._self = self_" in pyq
    assert "def _match(self, fn_: i32, lambda_: i32) -> i32:" in pyq
    # ``match`` becomes ``match_``; the Java local ``match_`` moves to
    # ``match__`` so the two names cannot collide.
    assert "match__ = fn_ + lambda_" in pyq
    assert "return _match(1,2) + self._self" in pyq

    # The emitted PYQ must still be valid Python.
    compile(pyq, str(results["python"][0]), "exec")


@pytest.mark.parametrize("lang", PYQ_TARGETS)
def test_jaq_pyq_target_roundtrip_escapes_reserved_names(tmp_path: Path, lang: str):
    source = tmp_path / "KeywordTargets.java"
    source.write_text(INSTANCE_METHOD)

    pyq_files = to_pyq([source], tmp_path / "pyq")
    pyq = pyq_files[0].read_text()
    assert "def _match(self, fn_: i32, lambda_: i32) -> i32:" in pyq
    assert "return fn_ + lambda_" in pyq

    outputs = to_target(pyq_files, lang, tmp_path / lang)
    generated = outputs[0].read_text()

    assert "match_" in generated
    assert "fn_" in generated
    assert "lambda_" in generated


def test_pyq2x_escapes_hand_written_pyq(tmp_path: Path):
    source = tmp_path / "HandWritten.py"
    source.write_text(
        textwrap.dedent(
            """\
            from ctypes import c_int32 as i32


            def match(fn: i32, lambda_: i32) -> i32:
                let_: i32 = fn
                return let_ + lambda_
            """
        )
    )

    rv = pyq2x_main(
        [
            "--rust",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path / "rust"),
            str(source),
        ]
    )

    generated = (tmp_path / "rust" / "HandWritten.rs").read_text()
    assert rv == 0
    assert "pub fn match_(fn_: i32, lambda_: i32) -> i32" in generated
    assert "let let_: i32 = fn_;" in generated
    assert "return ((let_ as i64) + (lambda_ as i64)) as i32;" in generated
    assert "match__" not in generated


def test_pyq2x_smt_names_stay_consistent(tmp_path: Path):
    source = tmp_path / "SmtNames.py"
    source.write_text(
        textwrap.dedent(
            """\
            from ctypes import c_int32 as i32


            def match(fn: i32, lambda_: i32) -> i32:
                return fn + lambda_
            """
        )
    )

    rv = pyq2x_main(
        [
            "--smt",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path / "smt"),
            str(source),
        ]
    )

    generated = (tmp_path / "smt" / "SmtNames.smt").read_text()
    assert rv == 0
    assert "(define-fun match-" in generated
    assert "fn-" in generated
    assert "lambda-" in generated
