class SampleFeatures {
  static final int LIMIT = 3;

  static int total(int[] values) {
    int sum = 0;
    int i = 0;
    int k = 0;
    while ((k < (values).length)) {
      sum = (sum | values[k]);
      k += 1;
    }
    for (int value : values) {
      sum = (sum | value);
    }
    int size = (values).length;
    int magnitude = (((-(sum)) >= 0) ? (-(sum)) : (-((-(sum)))));
    return ((size > SampleFeatures.LIMIT) ? magnitude : size);
  }
}
