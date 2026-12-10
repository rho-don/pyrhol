from ctypes import c_int32 as i32


class _Expression:
    def add(self, a: i32, b: i32) -> i32:
        c = 10
        d = c + a + b
        return d
