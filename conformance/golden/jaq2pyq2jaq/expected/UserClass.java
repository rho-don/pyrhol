class Counter {
  int value;

  public Counter(int value) {
    this.value = value;
  }

  int get() {
    return this.value;
  }

  int increment() {
    this.value = (this.value + 1);
    return this.value;
  }
}

class UserClasses {
  static int run(int start) {
    Counter counter = new Counter(start);
    return (counter.increment() + counter.get());
  }
}
