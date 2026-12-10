"""Behavioral checks for the PYQ -> JAQ backend."""

import shutil
import subprocess
from pathlib import Path

import pytest

from pyq2x.cli import main as pyq2x_main

JAVAC = shutil.which("javac")


def emit(source: str, tmp_path: Path, stem: str = "Main") -> tuple[int, str]:
    pyq = tmp_path / f"{stem}.py"
    pyq.write_text(source)
    rv = pyq2x_main(
        [
            "--jaq",
            "--ignore-formatter-errors",
            "--outdir",
            str(tmp_path / "out"),
            str(pyq),
        ]
    )
    generated = tmp_path / "out" / f"{stem}.java"
    text = generated.read_text() if generated.is_file() else ""
    return rv, text


def compile_jaq(source: str, tmp_path: Path, stem: str = "Main") -> str:
    rv, text = emit(source, tmp_path, stem)
    assert rv == 0, text
    classes = tmp_path / "classes"
    classes.mkdir(exist_ok=True)
    proc = subprocess.run(
        [
            JAVAC,
            "--release",
            "6",
            "-Xlint:-options",
            "-d",
            str(classes),
            str(tmp_path / "out" / f"{stem}.java"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return text


def test_public_class_is_emitted_publicly(tmp_path: Path):
    _, text = emit(
        """class Main:
    @staticmethod
    def _run() -> None:
        print("ok")
""",
        tmp_path,
    )

    assert "public class Main" in text


def test_second_public_class_is_rejected(tmp_path: Path):
    rv, text = emit(
        """class Main:
    pass


class Other:
    pass
""",
        tmp_path,
    )

    assert rv != 0
    assert text == ""


def test_public_class_must_match_the_file_name(tmp_path: Path):
    rv, text = emit(
        """class Other:
    pass
""",
        tmp_path,
        stem="Main",
    )

    assert rv != 0
    assert text == ""


def test_unsigned_right_shift_is_restored(tmp_path: Path):
    source = """from typing import cast

from ctypes import c_int32 as i32, c_uint32 as u32


class Main:
    @staticmethod
    def shift(value: i32, count: i32) -> i32:
        return cast(i32, cast(u32, value) >> (count & 31))
"""
    rv, text = emit(source, tmp_path)
    assert rv == 0
    assert ">>>" in text


@pytest.mark.skipif(JAVAC is None, reason="javac not installed")
def test_final_bindings_and_frozen_arrays_compile(tmp_path: Path):
    source = """from typing import Final, Tuple

from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(values: Tuple[i32, ...]) -> i32:
        offset: Final[i32] = 1
        nums: Final[Tuple[i32, ...]] = (1, 2, 3)
        return offset + nums[0] + len(values)
"""
    text = compile_jaq(source, tmp_path)

    assert "final int offset" in text
    assert "final int[] nums" in text
    assert "final int[] values" in text


@pytest.mark.skipif(JAVAC is None, reason="javac not installed")
def test_contains_and_string_equality_compile(tmp_path: Path):
    source = """from typing import List

from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def has(values: List[i32], value: i32) -> bool:
        return value in values

    @staticmethod
    def same(a: str, b: str) -> bool:
        return a == b
"""
    text = compile_jaq(source, tmp_path)

    assert "containsInt" in text
    assert ".equals(" in text


@pytest.mark.skipif(JAVAC is None, reason="javac not installed")
def test_exceptions_and_range_loops_compile(tmp_path: Path):
    source = """from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(n: i32) -> i32:
        total = 0
        for i in range(n):
            total += i
        try:
            if total < 0:
                raise Exception("negative")
        except Exception as e:
            print(e)
            return 0
        finally:
            print("done")
        return total
"""
    text = compile_jaq(source, tmp_path)

    assert "throws Exception" in text
    assert "for (int i = 0; i < n; i++)" in text
    assert "catch (Exception e)" in text


@pytest.mark.skipif(JAVAC is None, reason="javac not installed")
def test_read_slices_lower_to_array_copies(tmp_path: Path):
    source = """from typing import Final, List, Tuple

from ctypes import c_int32 as i32


class Main:
    @staticmethod
    def run(values: List[i32], lo: i32, hi: i32) -> i32:
        segment: List[i32] = values[lo:hi]
        whole: List[i32] = values[:]
        frozen: Final[Tuple[i32, ...]] = tuple(values[:])
        return segment[0] + whole[0] + frozen[0]
"""
    text = compile_jaq(source, tmp_path)

    assert "java.util.Arrays.copyOfRange(values, lo, hi)" in text
    assert "values.clone()" in text
    assert "final int[] frozen = values.clone();" in text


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
    rv, text = emit(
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
    assert text == ""


def test_slice_assignment_is_rejected(tmp_path: Path):
    rv, text = emit(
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
    assert text == ""
