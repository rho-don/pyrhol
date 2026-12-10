class LoopBreak {
    public static int firstIndex(int[] values, int target) {
        int found = -1;
        for (int i = 0; i < values.length; i++) {
            if (values[i] == target) {
                found = i;
                break;
            }
        }
        return found;
    }

    public static int countUntil(int limit, int stop) {
        int count = 0;
        while (count < limit) {
            if (count == stop) {
                break;
            }
            count++;
        }
        return count;
    }

    public static int firstNegative(int[] values) {
        int found = 0;
        for (int value : values) {
            if (value < 0) {
                found = value;
                break;
            }
        }
        return found;
    }
}
