from typing import List

from ctypes import c_int32 as i32


class _LoopBreak:
    @staticmethod
    def firstIndex(values: List[i32], target: i32) -> i32:
        found = -1
        i = 0
        while i < len(values):
            if values[i] == target:
                found = i
                break
            i += 1
        return found

    @staticmethod
    def countUntil(limit: i32, stop: i32) -> i32:
        count = 0
        while count < limit:
            if count == stop:
                break
            count += 1
        return count

    @staticmethod
    def firstNegative(values: List[i32]) -> i32:
        found = 0
        for value in values:
            if value < 0:
                found = value
                break
        return found
