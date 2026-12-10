class Shifts {
  public static int leftShift(int value, int count) {
    return (((int) (value)) << (count & 31));
  }

  public static int arithmeticRight(int value, int count) {
    return (((int) (value)) >> (count & 31));
  }

  public static int unsignedRight(int value, int count) {
    return ((int) ((value) >>> ((count & 31))));
  }

  public static int chained(int value, int count) {
    return ((int) (((((int) (value)) >> (count & 31))) >>> ((1 & 31))));
  }

  public static int narrowByte(byte value, int count) {
    return (((int) (value)) << (count & 31));
  }

  public static int narrowChar(char value, int count) {
    return (((int) (value)) >> (count & 31));
  }

  public static long longShift(long value, int count) {
    return ((long) ((value) >>> ((count & 63))));
  }

  public static long longArrayShift(long[] values, int count) {
    return ((long) ((values[0]) >>> ((count & 63))));
  }

  public static int compound(int value, int count) {
    int result = value;
    result = (((int) (result)) << (count & 31));
    result = (((int) (result)) >> (count & 31));
    result = ((int) ((result) >>> ((count & 31))));
    return result;
  }

  public static byte compoundByte(byte value, int count) {
    byte result = value;
    result = ((byte) (((int) ((result) >>> ((count & 31))))));
    return result;
  }
}
