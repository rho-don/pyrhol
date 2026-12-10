// Mechanistic example for JAQ

class Numbers {
    public long scale(long value, int factor) {
        long result = value * factor;
        return result;
    }

    public int mask(int a, int b) {
        int bits = a & b;
        return bits;
    }
}
