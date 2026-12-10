from typing import Final, Tuple


def first(values: Tuple[i32, ...]) -> i32:
    return values[0]


def data_len(data: bytes) -> i32:
    return len(data)


def frozen_value() -> i32:
    nums: Final[Tuple[i32, ...]] = (1, 2, 3)
    return nums[1]


def frozen_bytes_len() -> i32:
    data: Final[bytes] = bytes([1, 2, 3])
    return len(data)


def final_scalar() -> i32:
    value: Final[i32] = 7
    return value
