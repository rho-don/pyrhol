# Adapted from the cmy sample: constants, arrays, loops, mapped calls.

from typing import List

from ctypes import c_int32 as i32

_LIMIT: i32 = 3


class _SampleFeatures:
    @staticmethod
    def _total(values: List[i32]) -> i32:
        sum = 0
        i = 0
        k = 0
        while k < len(values):
            sum = sum | values[k]
            k += 1
        for value in values:
            sum = sum | value
        size = len(values)
        magnitude = -sum if -sum >= 0 else -(-sum)
        return magnitude if size > _LIMIT else size
