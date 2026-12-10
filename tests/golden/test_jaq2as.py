"""Golden conformance for JAQ -> AssemblyScript."""

from pathlib import Path

import pytest

from jaq2as.transpiler import transpile_file

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "conformance" / "golden" / "jaq" / "cases"
EXPECTED = ROOT / "conformance" / "golden" / "jaq" / "expected" / "as"


@pytest.mark.parametrize("source", sorted(CASES.glob("*.java")), ids=lambda p: p.stem)
def test_jaq2as_matches_conformance(source: Path):
    expected = EXPECTED / f"{source.stem}.ts"
    assert transpile_file(source) == expected.read_text()
