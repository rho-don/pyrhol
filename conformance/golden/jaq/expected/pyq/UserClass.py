# Simple user classes: constructor field assignment and instance calls.

from ctypes import c_int32 as i32
from dataclasses import dataclass


@dataclass
class _Counter:
    _value: i32

    def __init__(self, value: i32):
        self._value = value

    def _get(self) -> i32:
        return self._value

    def _increment(self) -> i32:
        self._value = self._value + 1
        return self._value


class _UserClasses:
    @staticmethod
    def _run(start: i32) -> i32:
        counter: _Counter = _Counter(start)
        return counter._increment() + counter._get()
