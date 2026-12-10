"""Additional Rust/pyo3 extension-mode conformance checks."""

from pathlib import Path

from pyq2x.cli import main as pyq2x_main

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "conformance" / "extra" / "pyq2x_extn" / "cases"
EXPECTED = ROOT / "conformance" / "extra" / "pyq2x_extn" / "expected"


def test_extension_mode_matches_goldens(tmp_path: Path):
    sources = sorted(CASES.glob("*.py"))
    rv = pyq2x_main(
        [
            "--rust",
            "--extension",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            *map(str, sources),
        ]
    )
    assert rv == 0
    for source in sources:
        generated = tmp_path / f"{source.stem}.rs"
        assert generated.is_file()
        assert generated.read_text() == (EXPECTED / f"{source.stem}.rs").read_text()
