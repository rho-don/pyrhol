package com.acme.util;

public class Foo {
    private int value;

    public Foo(int value) {
        this.value = value;
    }

    public int get() {
        return this.value + Helper.bump();
    }
}
