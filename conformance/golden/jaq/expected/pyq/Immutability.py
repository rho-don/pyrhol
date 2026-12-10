from typing import Final, Tuple

from ctypes import c_int32 as i32


class _Immutability:
    def sumValues(self, values: Tuple[i32, ...]) -> i32:
        offset: Final[i32] = 1
        data: Final[bytes] = bytes([1, 2, 3])
        names: Final[Tuple[str, ...]] = ("a", "b")
        nums: Final[Tuple[i32, ...]] = (4, 5, 6)
        for value in values:
            if value < 0:
                return value
        if len(data) > len(names):
            return len(nums)
        return offset
