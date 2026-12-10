class ObjectArrays {
    public int count(Object[] values) {
        return values.length;
    }

    public int countFrozen(final Object[] values) {
        return values.length;
    }

    public int literalLength() {
        Object[] values = new Object[] {1, "a"};
        return values.length;
    }

    public int frozenLiteralLength() {
        final Object[] values = new Object[] {1, "a"};
        return values.length;
    }

    public Object first(Object[] values) {
        return values[0];
    }

    public Object firstFrozen(final Object[] values) {
        return values[0];
    }

    public Object[] make(int n) {
        Object[] values = new Object[n];
        return values;
    }

    public int frozenDynamicLength(int n) {
        final Object[] values = new Object[n];
        return values.length;
    }

    public Object firstInLoop(final Object[] values) {
        for (Object value : values) {
            return value;
        }
        return values[0];
    }
}
