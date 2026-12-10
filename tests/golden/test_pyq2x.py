"""Golden conformance for PYQ -> Rust, using the copied py2many corpus."""

import re
from pathlib import Path

import pytest

from pyq2x.cli import main as pyq2x_main

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "conformance" / "golden" / "pyq2x"
CASES = CORPUS / "cases"
GOLDENS = sorted((CORPUS / "expected").glob("*.rs"))


def _without_formatting(text: str) -> str:
    """Ignore rustfmt whitespace and empty statements in the goldens."""
    text = re.sub(r"\*/\s*;", "*/", text)
    text = re.sub(r",(\s*[\]}])", r"\1", text)
    return re.sub(r"\s+", "", text)


@pytest.mark.parametrize("golden", GOLDENS, ids=lambda path: path.stem)
def test_pyq2x_rust_matches_golden(golden: Path, tmp_path: Path):
    case = CASES / f"{golden.stem}.py"
    if not case.is_file():
        pytest.skip(f"missing PYQ case for {golden.name}")

    rv = pyq2x_main(
        [
            "--rust",
            "--comment-unsupported",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(case),
        ]
    )
    generated = tmp_path / f"{golden.stem}.rs"
    if not generated.is_file() or generated.stat().st_size == 0:
        pytest.fail(f"pyq2x produced no Rust output for {case.name} (rv={rv})")

    assert _without_formatting(generated.read_text()) == _without_formatting(
        golden.read_text()
    )
