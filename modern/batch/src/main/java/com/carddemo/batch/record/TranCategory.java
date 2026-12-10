package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;

/** Transaction category record, 60 bytes. Copybook CVTRA04Y ({@code TRAN-CAT-RECORD}). */
public record TranCategory(
        String typeCd,    // TRAN-TYPE-CD        X(02)  key part 1
        String catCd,     // TRAN-CAT-CD         9(04)  key part 2
        String typeDesc,  // TRAN-CAT-TYPE-DESC  X(50)
        String filler) {  // FILLER              X(04)

    public static final int LENGTH = 60;

    public static TranCategory parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new TranCategory(r.text(2), r.text(4), r.text(50), r.text(4));
    }

    public String format() {
        return new FixedWidth.Writer().text(typeCd, 2).text(catCd, 4).text(typeDesc, 50).text(filler, 4)
                .build(LENGTH);
    }

    /** {@code TRAN-CAT-KEY}. */
    public static String key(String typeCd, String catCd) {
        return FixedWidth.pad(typeCd, 2) + FixedWidth.pad(catCd, 4);
    }

    public String key() {
        return key(typeCd, catCd);
    }
}
