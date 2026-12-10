# This is the HelloWorld class with a single method.

from typing import List

from ctypes import c_int32 as i32


class _HelloWorld:
    @staticmethod
    def main(args: List[str]) -> None:
        print("Hello, world.")

    def add(self, a: i32, b: i32) -> i32:
        return a + b
