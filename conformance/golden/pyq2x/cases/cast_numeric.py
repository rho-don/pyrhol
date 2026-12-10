from typing import cast
from ctypes import c_int32 as i32, c_int64 as i64, c_int8 as i8, c_uint16 as u16


def long_to_int(x: i64) -> i32:
    return cast(i32, x)


def int_to_byte(x: i32) -> i8:
    return cast(i8, x)


def int_to_long(x: i32) -> i64:
    return cast(i64, x)


def char_to_int(c: u16) -> i32:
    return cast(i32, c)


def int_to_char(x: i32) -> u16:
    return cast(u16, x)


def long_to_double(x: i64) -> float:
    return cast(float, x)


def double_to_long(x: float) -> i64:
    return cast(i64, x)


def double_to_int(x: float) -> i32:
    return cast(i32, x)


def int_to_double(x: i32) -> float:
    return cast(float, x)


def long_to_byte(x: i64) -> i8:
    return cast(i8, x)
