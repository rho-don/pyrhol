"""Additional package/directory-mode conformance checks."""

from pathlib import Path

from pyq2x.cli import main as pyq2x_main

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "conformance" / "extra" / "pyq2x_pkg" / "pkg1"
EXPECTED = (
    ROOT / "conformance" / "extra" / "pyq2x_pkg" / "pkg1-expected" / "rust-expected"
)


def test_package_mode_matches_rust_goldens(tmp_path: Path):
    rv = pyq2x_main(
        [
            "--rust",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(CASE),
        ]
    )
    assert rv == 0
    for source in sorted(CASE.glob("*.py")):
        generated = tmp_path / f"{source.stem}.rs"
        assert generated.is_file()
        assert generated.read_text() == (EXPECTED / f"{source.stem}.rs").read_text()
