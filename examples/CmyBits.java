// Mechanistic example for JAQ

class CmyBits {
    static final int CMY_MAGIC_LEN = 3;
    static final int CMY_HD_MASK = 0x7;
    static final int CMY_HD_FULL = 0x6;

    static int headerLength(boolean full) {
        int len = CMY_MAGIC_LEN;
        if (full) {
            len = len + 1;
        }
        return len;
    }

    static int flagBits(int b0, int b1) {
        int flags = 0, mask = CMY_HD_MASK;
        int[] samples = new int[3];
        samples[0] = b0;
        samples[1] = b1;
        samples[2] = CMY_HD_FULL;
        for (int i = 0; i < samples.length; i++) {
            flags = flags | (samples[i] & mask);
        }
        return flags;
    }

    static int width(String magic) {
        int n = magic.length();
        return n > CMY_MAGIC_LEN ? CMY_HD_MASK : n;
    }

    static int magnitude(int value) {
        return Math.abs(value);
    }

    static boolean same(String left, String right) {
        return left.equals(right);
    }

    public static void main(String[] args) {
        System.out.println(headerLength(true));
        System.out.println(flagBits(1, 2));
        System.out.println(width(args[0]));
        System.out.println(magnitude(-3));
        System.out.println(same(args[0], args[1]));
    }
}
