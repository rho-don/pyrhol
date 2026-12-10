# Simple fieldless enums and switch lowering for enum and int subjects.

from ctypes import c_int32 as i32
from enum import IntEnum


class _Color(IntEnum):
    RED = 0
    GREEN = 1
    BLUE = 2


class _EnumSwitch:
    @staticmethod
    def _colorCode(color: _Color) -> i32:
        if color == _Color.RED:
            return 1
        elif color == _Color.GREEN or color == _Color.BLUE:
            return 2
        else:
            return 0

    @staticmethod
    def _sizeRank(size: i32) -> i32:
        rank = 0
        if size == 0:
            rank = 10
        elif size == 1 or size == 2:
            rank = 20
        else:
            rank = 30
        return rank
