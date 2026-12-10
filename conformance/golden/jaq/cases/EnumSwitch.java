// Simple fieldless enums and switch lowering for enum and int subjects.
enum Color {
    RED,
    GREEN,
    BLUE
}

class EnumSwitch {
    static int colorCode(Color color) {
        switch (color) {
            case RED:
                return 1;
            case GREEN:
            case BLUE:
                return 2;
            default:
                return 0;
        }
    }

    static int sizeRank(int size) {
        int rank = 0;
        switch (size) {
            case 0:
                rank = 10;
                break;
            case 1:
            case 2:
                rank = 20;
                break;
            default:
                rank = 30;
        }
        return rank;
    }
}
