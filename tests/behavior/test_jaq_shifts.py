"""Behavioral checks for JAQ shift lowering."""

import ast

import pytest
from antlr4 import CommonTokenStream, InputStream

from jaq2pyq.lang.JavaLexer import JavaLexer
from jaq2pyq.lang.JavaParser import JavaParser
from jaq2pyq.transpiler import Transpiler


def emit(source: str) -> str:
    parser = JavaParser(CommonTokenStream(JavaLexer(InputStream(source))))
    return Transpiler().visit(parser.compilationUnit())


def lines(source: str) -> list[str]:
    return [line.strip() for line in source.splitlines() if line.strip()]


def test_int_shifts_mask_the_count():
    pyq = emit(
        """class Bits {
    static int left(int value, int count) {
        return value << count;
    }

    static int right(int value, int count) {
        return value >> count;
    }
}
"""
    )
    emitted = lines(pyq)

    assert "return cast(i32, value) << (count & 31)" in emitted
    assert "return cast(i32, value) >> (count & 31)" in emitted
    ast.parse(pyq)


def test_unsigned_right_shift_goes_through_unsigned_cast():
    pyq = emit(
        """class Bits {
    static int shift(int value, int count) {
        return value >>> count;
    }
}
"""
    )

    assert "return cast(i32, cast(u32, value) >> (count & 31))" in lines(pyq)
    assert "from ctypes import c_uint32 as u32" in pyq
    ast.parse(pyq)


def test_long_shifts_use_the_64_bit_mask():
    pyq = emit(
        """class Bits {
    static long shift(long value, int count) {
        return value >>> count;
    }
}
"""
    )

    assert "return cast(i64, cast(u64, value) >> (count & 63))" in lines(pyq)
    ast.parse(pyq)


def test_long_array_element_uses_the_64_bit_mask():
    pyq = emit(
        """class Bits {
    static long shift(long[] values, int count) {
        return values[0] >>> count;
    }
}
"""
    )

    assert "return cast(i64, cast(u64, values[0]) >> (count & 63))" in lines(pyq)
    ast.parse(pyq)


def test_narrow_operands_are_promoted_to_int():
    pyq = emit(
        """class Bits {
    static int byteShift(byte value, int count) {
        return value << count;
    }

    static int charShift(char value, int count) {
        return value >> count;
    }
}
"""
    )
    emitted = lines(pyq)

    assert "return cast(i32, value) << (count & 31)" in emitted
    assert "return cast(i32, value) >> (count & 31)" in emitted
    ast.parse(pyq)


def test_compound_shifts_narrow_to_the_target_type():
    pyq = emit(
        """class Bits {
    static int shift(int value, int count) {
        int result = value;
        result <<= count;
        result >>= count;
        result >>>= count;
        return result;
    }

    static byte byteShift(byte value, int count) {
        byte result = value;
        result >>>= count;
        return result;
    }
}
"""
    )
    emitted = lines(pyq)

    assert "result = cast(i32, result) << (count & 31)" in emitted
    assert "result = cast(i32, result) >> (count & 31)" in emitted
    assert "result = cast(i32, cast(u32, result) >> (count & 31))" in emitted
    assert "result = cast(i8, cast(i32, cast(u32, result) >> (count & 31)))" in emitted
    ast.parse(pyq)


def test_shift_count_expression_is_masked():
    pyq = emit(
        """class Bits {
    static int shift(int value, int count) {
        return value << (count + 1);
    }
}
"""
    )

    assert "return cast(i32, value) << ((count + 1) & 31)" in lines(pyq)


def test_compound_shift_on_final_is_rejected():
    with pytest.raises(ValueError, match="cannot assign to final variable"):
        emit(
            """class Bits {
    static int shift(final int value, int count) {
        value >>= count;
        return value;
    }
}
"""
        )


def test_shift_on_double_is_rejected():
    with pytest.raises(ValueError, match="shift operands must be integral"):
        emit(
            """class Bits {
    static double shift(double value, int count) {
        return value << count;
    }
}
"""
        )
