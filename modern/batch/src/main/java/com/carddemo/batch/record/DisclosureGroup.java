package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;
import java.math.BigDecimal;

/** Disclosure group (interest rate) record, 50 bytes. Copybook CVTRA02Y ({@code DIS-GROUP-RECORD}). */
public record DisclosureGroup(
        String acctGroupId,   // DIS-ACCT-GROUP-ID  X(10)  key part 1
        String tranTypeCd,    // DIS-TRAN-TYPE-CD   X(02)  key part 2
        String tranCatCd,     // DIS-TRAN-CAT-CD    9(04)  key part 3
        BigDecimal intRate,   // DIS-INT-RATE       S9(04)V99
        String filler) {      // FILLER             X(28)

    public static final int LENGTH = 50;

    public static DisclosureGroup parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new DisclosureGroup(r.text(10), r.text(2), r.text(4), r.signed(4, 2), r.text(28));
    }

    public String format() {
        return new FixedWidth.Writer().text(acctGroupId, 10).text(tranTypeCd, 2).text(tranCatCd, 4)
                .signed(intRate, 4, 2).text(filler, 28).build(LENGTH);
    }

    /** {@code DIS-GROUP-KEY}. */
    public static String key(String acctGroupId, String tranTypeCd, String tranCatCd) {
        return FixedWidth.pad(acctGroupId, 10) + FixedWidth.pad(tranTypeCd, 2) + FixedWidth.pad(tranCatCd, 4);
    }

    public String key() {
        return key(acctGroupId, tranTypeCd, tranCatCd);
    }
}
