package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;

/** Card cross-reference record, 50 bytes. Copybook CVACT03Y ({@code CARD-XREF-RECORD}). */
public record CardXref(
        String cardNum,   // XREF-CARD-NUM  X(16)  primary key
        String custId,    // XREF-CUST-ID   9(09)
        String acctId,    // XREF-ACCT-ID   9(11)  alternate key
        String filler) {  // FILLER         X(14)

    public static final int LENGTH = 50;

    public static CardXref parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new CardXref(r.text(16), r.text(9), r.text(11), r.text(14));
    }

    public String format() {
        return new FixedWidth.Writer().text(cardNum, 16).text(custId, 9).text(acctId, 11).text(filler, 14)
                .build(LENGTH);
    }

    public String key() {
        return FixedWidth.pad(cardNum, 16);
    }
}
