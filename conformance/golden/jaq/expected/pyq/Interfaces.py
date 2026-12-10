# Simple interfaces: method signatures and implement clauses.

from typing import Protocol

from ctypes import c_int32 as i32
from dataclasses import dataclass


class _Counter(Protocol):
    def count(self) -> i32: ...

    def matches(self, value: i32) -> bool: ...


@dataclass
class _StepCounter(_Counter):
    _step: i32

    def __init__(self, step: i32):
        self._step = step

    def count(self) -> i32:
        return self._step

    def matches(self, value: i32) -> bool:
        return value == self._step


class _InterfaceUse:
    @staticmethod
    def _run(step: i32) -> bool:
        counter: _StepCounter = _StepCounter(step)
        return counter.matches(counter.count())
