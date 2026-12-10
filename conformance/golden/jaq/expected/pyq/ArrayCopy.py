# Restricted array copies: clone() and Arrays.copyOfRange().

from typing import Final, List, Tuple

from ctypes import c_int32 as i32


class _ArrayCopy:
    @staticmethod
    def _copy(values: List[i32], lo: i32, hi: i32) -> List[i32]:
        segment: List[i32] = values[lo:hi]
        whole: List[i32] = values[:]
        frozenSegment: Final[Tuple[i32, ...]] = tuple(values[0:2])
        frozenWhole: Final[Tuple[i32, ...]] = tuple(values[:])
        return segment

    @staticmethod
    def _copyFrozen(values: Tuple[i32, ...], lo: i32, hi: i32) -> List[i32]:
        segment: List[i32] = values[lo:hi]
        whole: List[i32] = values[:]
        return segment
