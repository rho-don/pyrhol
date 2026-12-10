from typing import cast

from ctypes import c_int32 as i32, c_int64 as i64, c_int8 as i8
from ctypes import c_uint16 as u16


class _NumericCasts:
    @staticmethod
    def _longToInt(x: i64) -> i32:
        return cast(i32, x)

    @staticmethod
    def _intToByte(x: i32) -> i8:
        return cast(i8, x)

    @staticmethod
    def _intToLong(x: i32) -> i64:
        return cast(i64, x)

    @staticmethod
    def _charToInt(c: u16) -> i32:
        return cast(i32, c)

    @staticmethod
    def _intToChar(x: i32) -> u16:
        return cast(u16, x)

    @staticmethod
    def _longToDouble(x: i64) -> float:
        return cast(float, x)

    @staticmethod
    def _doubleToLong(x: float) -> i64:
        return cast(i64, x)

    @staticmethod
    def _doubleToInt(x: float) -> i32:
        return cast(i32, x)

    @staticmethod
    def _intToDouble(x: i32) -> float:
        return cast(float, x)

    @staticmethod
    def _longToByte(x: i64) -> i8:
        return cast(i8, x)
