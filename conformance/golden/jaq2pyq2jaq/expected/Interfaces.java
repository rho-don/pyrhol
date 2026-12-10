interface Counter {
  int count();

  boolean matches(int value);
}

class StepCounter implements Counter {
  int step;

  public StepCounter(int step) {
    this.step = step;
  }

  public int count() {
    return this.step;
  }

  public boolean matches(int value) {
    return (value == this.step);
  }
}

class InterfaceUse {
  static boolean run(int step) {
    StepCounter counter = new StepCounter(step);
    return counter.matches(counter.count());
  }
}
