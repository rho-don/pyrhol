class LoopBreak {
  public static int firstIndex(int[] values, int target) {
    int found = -1;
    int i = 0;
    while ((i < (values).length)) {
      if ((values[i] == target)) {
        found = i;
        break;
      }
      i += 1;
    }
    return found;
  }

  public static int countUntil(int limit, int stop) {
    int count = 0;
    while ((count < limit)) {
      if ((count == stop)) {
        break;
      }
      count += 1;
    }
    return count;
  }

  public static int firstNegative(int[] values) {
    int found = 0;
    for (int value : values) {
      if ((value < 0)) {
        found = value;
        break;
      }
    }
    return found;
  }
}
