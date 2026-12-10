// Simple user classes: constructor field assignment and instance calls.
class Counter {
    int value;

    Counter(int value) {
        this.value = value;
    }

    int get() {
        return value;
    }

    int increment() {
        this.value = this.value + 1;
        return this.value;
    }
}

class UserClasses {
    static int run(int start) {
        Counter counter = new Counter(start);
        return counter.increment() + counter.get();
    }
}
