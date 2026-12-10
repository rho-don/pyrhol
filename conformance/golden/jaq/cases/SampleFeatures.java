// Adapted from the cmy sample: constants, arrays, loops, mapped calls.
class SampleFeatures {
    static final int LIMIT = 3;

    static int total(int[] values) {
        int sum = 0, i = 0;
        for (int k = 0; k < values.length; k++) {
            sum = sum | values[k];
        }
        for (int value : values) {
            sum = sum | value;
        }
        int size = values.length;
        int magnitude = Math.abs(-sum);
        return size > LIMIT ? magnitude : size;
    }
}
