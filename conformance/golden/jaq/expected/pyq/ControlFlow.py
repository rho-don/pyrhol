from ctypes import c_int32 as i32


class _ControlFlow:
    def absValue(self, x: i32) -> i32:
        if x < 0:
            return -x
        else:
            return x

    def maxValue(self, a: i32, b: i32) -> i32:
        if a > b:
            return a
        return b

    def sumTo(self, n: i32) -> i32:
        i = 0
        sum = 0
        while i < n:
            sum = sum + i
            i = i + 1
        return sum

    def inRange(self, x: i32) -> bool:
        return x >= 0 and x < 10

    def logIfNegative(self, x: i32) -> None:
        if x >= 0:
            return
        print(x)
