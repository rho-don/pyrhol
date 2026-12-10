"""CLI-level behavior for jaq2pyq."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "conformance" / "golden" / "jaq" / "cases"


def test_jaq2pyq_module_wrapper_writes_output(tmp_path):
    result = subprocess.run(
        [
            ROOT / "script" / "jaq2pyq",
            str(CASES / "HelloWorld.java"),
            "--outdir",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "HelloWorld.py").is_file()
