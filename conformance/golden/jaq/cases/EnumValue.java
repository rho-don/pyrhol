// Simple enum with a literal constructor field.
enum Coin {
    PENNY(1),
    NICKEL(5),
    DIME(10);

    final int value;

    Coin(int value) {
        this.value = value;
    }
}

class EnumValue {
    static int coinValue(Coin coin) {
        return coin.value;
    }

    static String coinName(Coin coin) {
        return coin.name();
    }
}
