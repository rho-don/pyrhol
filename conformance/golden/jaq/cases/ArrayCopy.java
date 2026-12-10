// Restricted array copies: clone() and Arrays.copyOfRange().
class ArrayCopy {
    static int[] copy(int[] values, int lo, int hi) {
        int[] segment = java.util.Arrays.copyOfRange(values, lo, hi);
        int[] whole = values.clone();
        final int[] frozenSegment = java.util.Arrays.copyOfRange(values, 0, 2);
        final int[] frozenWhole = values.clone();
        return segment;
    }

    static int[] copyFrozen(final int[] values, int lo, int hi) {
        int[] segment = java.util.Arrays.copyOfRange(values, lo, hi);
        int[] whole = values.clone();
        return segment;
    }
}
