package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;
import java.math.BigDecimal;

/** Transaction category balance record, 50 bytes. Copybook CVTRA01Y ({@code TRAN-CAT-BAL-RECORD}). */
public record TranCatBalance(
        String acctId,       // TRANCAT-ACCT-ID  9(11)  key part 1
        String typeCd,       // TRANCAT-TYPE-CD  X(02)  key part 2
        String catCd,        // TRANCAT-CD       9(04)  key part 3
        BigDecimal balance,  // TRAN-CAT-BAL     S9(09)V99
        String filler) {     // FILLER           X(22)

    public static final int LENGTH = 50;

    public static TranCatBalance parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new TranCatBalance(r.text(11), r.text(2), r.text(4), r.signed(9, 2), r.text(22));
    }

    public String format() {
        return new FixedWidth.Writer().text(acctId, 11).text(typeCd, 2).text(catCd, 4).signed(balance, 9, 2)
                .text(filler, 22).build(LENGTH);
    }

    /** {@code TRAN-CAT-KEY}. */
    public static String key(String acctId, String typeCd, String catCd) {
        return FixedWidth.pad(acctId, 11) + FixedWidth.pad(typeCd, 2) + FixedWidth.pad(catCd, 4);
    }

    public String key() {
        return key(acctId, typeCd, catCd);
    }
}
