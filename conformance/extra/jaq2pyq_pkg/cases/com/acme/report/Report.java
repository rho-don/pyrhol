package com.acme.report;

import com.acme.util.*;

public class Report {
    public int total() {
        Foo foo = new Foo(5);
        return foo.get();
    }
}
