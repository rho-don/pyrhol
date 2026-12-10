class Shifts {
    public static int leftShift(int value, int count) {
        return value << count;
    }

    public static int arithmeticRight(int value, int count) {
        return value >> count;
    }

    public static int unsignedRight(int value, int count) {
        return value >>> count;
    }

    public static int chained(int value, int count) {
        return (value >> count) >>> 1;
    }

    public static int narrowByte(byte value, int count) {
        return value << count;
    }

    public static int narrowChar(char value, int count) {
        return value >> count;
    }

    public static long longShift(long value, int count) {
        return value >>> count;
    }

    public static long longArrayShift(long[] values, int count) {
        return values[0] >>> count;
    }

    public static int compound(int value, int count) {
        int result = value;
        result <<= count;
        result >>= count;
        result >>>= count;
        return result;
    }

    public static byte compoundByte(byte value, int count) {
        byte result = value;
        result >>>= count;
        return result;
    }
}
