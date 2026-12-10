// Simple interfaces: method signatures and implement clauses.
interface Counter {
    int count();

    boolean matches(int value);
}

class StepCounter implements Counter {
    int step;

    StepCounter(int step) {
        this.step = step;
    }

    public int count() {
        return step;
    }

    public boolean matches(int value) {
        return value == step;
    }
}

class InterfaceUse {
    static boolean run(int step) {
        StepCounter counter = new StepCounter(step);
        return counter.matches(counter.count());
    }
}
