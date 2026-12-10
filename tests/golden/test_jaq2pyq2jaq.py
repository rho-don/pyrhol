"""Golden conformance for PYQ -> JAQ (JDK 6 source level)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from pyq2x.cli import main as pyq2x_main

ROOT = Path(__file__).resolve().parents[2]
PYQ_GOLDENS = ROOT / "conformance" / "golden" / "jaq" / "expected" / "pyq"
JAVA_GOLDENS = ROOT / "conformance" / "golden" / "jaq2pyq2jaq" / "expected"
JAVAC = shutil.which("javac")


def _without_formatting(text: str) -> str:
    """Ignore google-java-format whitespace so the goldens work without Java."""
    return re.sub(r"\s+", "", text)


def test_pipeline_goldens_cover_all_pyq_goldens():
    pyq_stems = {path.stem for path in PYQ_GOLDENS.glob("*.py")}
    java_stems = {path.stem for path in JAVA_GOLDENS.glob("*.java")}
    assert java_stems == pyq_stems


@pytest.mark.parametrize(
    "golden", sorted(JAVA_GOLDENS.glob("*.java")), ids=lambda path: path.stem
)
def test_expected_pyq_transpiles_to_jaq(golden: Path, tmp_path: Path):
    pyq = PYQ_GOLDENS / f"{golden.stem}.py"
    assert pyq.is_file(), f"missing PYQ golden for {golden.name}"

    rv = pyq2x_main(
        [
            "--jaq",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(pyq),
        ]
    )
    generated = tmp_path / f"{golden.stem}.java"
    if not generated.is_file() or generated.stat().st_size == 0:
        pytest.fail(f"pyq2x produced no JAQ output for {pyq.name} (rv={rv})")

    assert _without_formatting(generated.read_text()) == _without_formatting(
        golden.read_text()
    )


@pytest.mark.skipif(JAVAC is None, reason="javac not installed")
@pytest.mark.parametrize(
    "golden", sorted(PYQ_GOLDENS.glob("*.py")), ids=lambda path: path.stem
)
def test_expected_pyq_compiles_as_jaq(golden: Path, tmp_path: Path):
    rv = pyq2x_main(
        [
            "--jaq",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(golden),
        ]
    )
    generated = tmp_path / f"{golden.stem}.java"
    if not generated.is_file() or generated.stat().st_size == 0:
        pytest.fail(f"pyq2x produced no JAQ output for {golden.name} (rv={rv})")

    classes = tmp_path / "classes"
    classes.mkdir()
    proc = subprocess.run(
        [
            JAVAC,
            "--release",
            "6",
            "-Xlint:-options",
            "-d",
            str(classes),
            str(generated),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
