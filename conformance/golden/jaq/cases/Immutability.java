class Immutability {
    public int sumValues(final int[] values) {
        final int offset = 1;
        final byte[] data = new byte[] {1, 2, 3};
        final String[] names = new String[] {"a", "b"};
        final int[] nums = new int[] {4, 5, 6};
        for (final int value : values) {
            if (value < 0) {
                return value;
            }
        }
        if (data.length > names.length) {
            return nums.length;
        }
        return offset;
    }
}
