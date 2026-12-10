from typing import Any, List, cast

from ctypes import c_int32 as i32


class _CastObject:
    @staticmethod
    def _firstInt(values: List[Any]) -> i32:
        inner: List[i32] = cast(List[i32], values[0])
        return inner[0]

    @staticmethod
    def _firstString(values: List[Any]) -> str:
        return cast(str, values[1])
