class CastObject {
    static int firstInt(Object[] values) {
        int[] inner = (int[]) values[0];
        return inner[0];
    }

    static String firstString(Object[] values) {
        return (String) values[1];
    }
}
