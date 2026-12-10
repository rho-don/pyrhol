"""Behavioral checks for the restricted PYQ slice surface in Rust output."""

from pathlib import Path

import pytest

from pyq2x.cli import main as pyq2x_main


def emit(source: str, tmp_path: Path) -> tuple[int, Path]:
    pyq = tmp_path / "Main.py"
    pyq.write_text(source)
    rv = pyq2x_main(
        [
            "--rust",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path),
            str(pyq),
        ]
    )
    return rv, tmp_path / "Main.rs"


def test_read_slices_lower_to_owned_vecs(tmp_path: Path):
    rv, rust = emit(
        """from typing import List
from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(values: List[i32], lo: i32, hi: i32) -> List[i32]:
        segment: List[i32] = values[lo:hi]
        whole: List[i32] = values[:]
        return segment
""",
        tmp_path,
    )

    text = rust.read_text()
    assert rv == 0
    assert "values[(lo as usize)..(hi as usize)].to_vec()" in text
    assert "values.to_vec()" in text


@pytest.mark.parametrize(
    "expression",
    [
        "values[1:]",
        "values[:2]",
        "values[-1:2]",
        "values[1:2:1]",
    ],
)
def test_unsupported_slices_are_rejected(tmp_path: Path, expression: str):
    rv, _ = emit(
        f"""from typing import List
from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(values: List[i32]) -> List[i32]:
        return {expression}
""",
        tmp_path,
    )

    assert rv != 0


def test_slice_assignment_is_rejected(tmp_path: Path):
    rv, _ = emit(
        """from typing import List
from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(values: List[i32], other: List[i32]) -> i32:
        values[0:2] = other
        return values[0]
""",
        tmp_path,
    )

    assert rv != 0
