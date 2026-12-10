package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;

/** Transaction type record, 60 bytes. Copybook CVTRA03Y ({@code TRAN-TYPE-RECORD}). */
public record TranType(
        String type,      // TRAN-TYPE       X(02)  key
        String desc,      // TRAN-TYPE-DESC  X(50)
        String filler) {  // FILLER          X(08)

    public static final int LENGTH = 60;

    public static TranType parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new TranType(r.text(2), r.text(50), r.text(8));
    }

    public String format() {
        return new FixedWidth.Writer().text(type, 2).text(desc, 50).text(filler, 8).build(LENGTH);
    }

    public String key() {
        return FixedWidth.pad(type, 2);
    }
}
