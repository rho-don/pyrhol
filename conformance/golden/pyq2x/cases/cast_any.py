from typing import Any, List, cast
from ctypes import c_int32 as i32


def first_int(values: List[Any]) -> i32:
    inner: List[i32] = cast(List[i32], values[0])
    return inner[0]


def first_str(values: List[Any]) -> str:
    s: str = cast(str, values[0])
    return s
