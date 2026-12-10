# Simple enum with a literal constructor field.

from ctypes import c_int32 as i32
from enum import IntEnum


class _Coin(IntEnum):
    PENNY = 1
    NICKEL = 5
    DIME = 10


class _EnumValue:
    @staticmethod
    def _coinValue(coin: _Coin) -> i32:
        return coin.value

    @staticmethod
    def _coinName(coin: _Coin) -> str:
        return coin.name
