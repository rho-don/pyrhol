from typing import List, cast

from ctypes import c_int32 as i32, c_int64 as i64, c_int8 as i8
from ctypes import c_uint16 as u16, c_uint32 as u32, c_uint64 as u64


class _Shifts:
    @staticmethod
    def leftShift(value: i32, count: i32) -> i32:
        return cast(i32, value) << (count & 31)

    @staticmethod
    def arithmeticRight(value: i32, count: i32) -> i32:
        return cast(i32, value) >> (count & 31)

    @staticmethod
    def unsignedRight(value: i32, count: i32) -> i32:
        return cast(i32, cast(u32, value) >> (count & 31))

    @staticmethod
    def chained(value: i32, count: i32) -> i32:
        return cast(i32, cast(u32, (cast(i32, value) >> (count & 31))) >> (1 & 31))

    @staticmethod
    def narrowByte(value: i8, count: i32) -> i32:
        return cast(i32, value) << (count & 31)

    @staticmethod
    def narrowChar(value: u16, count: i32) -> i32:
        return cast(i32, value) >> (count & 31)

    @staticmethod
    def longShift(value: i64, count: i32) -> i64:
        return cast(i64, cast(u64, value) >> (count & 63))

    @staticmethod
    def longArrayShift(values: List[i64], count: i32) -> i64:
        return cast(i64, cast(u64, values[0]) >> (count & 63))

    @staticmethod
    def compound(value: i32, count: i32) -> i32:
        result = value
        result = cast(i32, result) << (count & 31)
        result = cast(i32, result) >> (count & 31)
        result = cast(i32, cast(u32, result) >> (count & 31))
        return result

    @staticmethod
    def compoundByte(value: i8, count: i32) -> i8:
        result = value
        result = cast(i8, cast(i32, cast(u32, result) >> (count & 31)))
        return result
