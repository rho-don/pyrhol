enum Color {
  RED(0),
  GREEN(1),
  BLUE(2);

  final int value;

  Color(int value) {
    this.value = value;
  }
}

class EnumSwitch {
  static int colorCode(Color color) {
    if ((color == Color.RED)) {
      return 1;
    } else if (((color == Color.GREEN)) || ((color == Color.BLUE))) {
      return 2;
    } else {
      return 0;
    }
  }

  static int sizeRank(int size) {
    int rank = 0;
    if ((size == 0)) {
      rank = 10;
    } else if (((size == 1)) || ((size == 2))) {
      rank = 20;
    } else {
      rank = 30;
    }
    return rank;
  }
}
