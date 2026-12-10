"""Golden conformance for JAQ -> PYQ -> Rust using the checked-in PYQ goldens."""

import re
from pathlib import Path

import pytest

from pyq2x.cli import main as pyq2x_main

ROOT = Path(__file__).resolve().parents[2]
PYQ_GOLDENS = ROOT / "conformance" / "golden" / "jaq" / "expected" / "pyq"
RUST_GOLDENS = ROOT / "conformance" / "golden" / "jaq2pyq2rust" / "expected"


def _without_formatting(text: str) -> str:
    """Ignore rustfmt whitespace and empty statements in the goldens."""
    text = re.sub(r"\*/\s*;", "*/", text)
    text = re.sub(r",(\s*[\]}])", r"\1", text)
    return re.sub(r"\s+", "", text)


def test_pipeline_goldens_cover_all_pyq_goldens():
    pyq_stems = {path.stem for path in PYQ_GOLDENS.glob("*.py")}
    rust_stems = {path.stem for path in RUST_GOLDENS.glob("*.rs")}
    assert rust_stems == pyq_stems


@pytest.mark.parametrize(
    "golden", sorted(RUST_GOLDENS.glob("*.rs")), ids=lambda path: path.stem
)
def test_expected_pyq_transpiles_to_rust(golden: Path, tmp_path: Path):
    pyq = PYQ_GOLDENS / f"{golden.stem}.py"
    assert pyq.is_file(), f"missing PYQ golden for {golden.name}"

    rv = pyq2x_main(
        [
            "--rust",
            "--comment-unsupported",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(pyq),
        ]
    )
    generated = tmp_path / f"{golden.stem}.rs"
    if not generated.is_file() or generated.stat().st_size == 0:
        pytest.fail(f"pyq2x produced no Rust output for {pyq.name} (rv={rv})")

    assert _without_formatting(generated.read_text()) == _without_formatting(
        golden.read_text()
    )
