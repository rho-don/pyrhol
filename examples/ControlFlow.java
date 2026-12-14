// Mechanistic example for JAQ

class ControlFlow {
    public int absValue(int x) {
        if (x < 0) {
            return -x;
        } else {
            return x;
        }
    }

    public int maxValue(int a, int b) {
        if (a > b) {
            return a;
        }
        return b;
    }

    public int sumTo(int n) {
        int i = 0;
        int sum = 0;
        while (i < n) {
            sum = sum + i;
            i = i + 1;
        }
        return sum;
    }

    public boolean inRange(int x) {
        return x >= 0 && x < 10;
    }

    public void logIfNegative(int x) {
        if (x >= 0) {
            return;
        }
        System.out.println(x);
    }
}
