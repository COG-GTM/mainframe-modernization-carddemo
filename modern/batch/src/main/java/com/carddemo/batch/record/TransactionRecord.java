package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;
import java.math.BigDecimal;

/**
 * Transaction record, 350 bytes. Copybook CVTRA05Y ({@code TRAN-RECORD}); CVTRA06Y
 * ({@code DALYTRAN-RECORD}) has the identical layout and is read with this type too.
 */
public record TransactionRecord(
        String id,              // TRAN-ID             X(16)
        String typeCd,          // TRAN-TYPE-CD        X(02)
        String catCd,           // TRAN-CAT-CD         9(04)
        String source,          // TRAN-SOURCE         X(10)
        String desc,            // TRAN-DESC           X(100)
        BigDecimal amt,         // TRAN-AMT            S9(09)V99
        String merchantId,      // TRAN-MERCHANT-ID    9(09)
        String merchantName,    // TRAN-MERCHANT-NAME  X(50)
        String merchantCity,    // TRAN-MERCHANT-CITY  X(50)
        String merchantZip,     // TRAN-MERCHANT-ZIP   X(10)
        String cardNum,         // TRAN-CARD-NUM       X(16)
        String origTs,          // TRAN-ORIG-TS        X(26)
        String procTs,          // TRAN-PROC-TS        X(26)
        String filler) {        // FILLER              X(20)

    public static final int LENGTH = 350;

    /** The working-storage record before any READ: spaces, numerics zero. */
    public static final TransactionRecord INITIAL = new TransactionRecord("", "", "0000", "", "",
            BigDecimal.ZERO.setScale(2), "000000000", "", "", "", "", "", "", "");

    public static TransactionRecord parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new TransactionRecord(r.text(16), r.text(2), r.text(4), r.text(10), r.text(100),
                r.signed(9, 2), r.text(9), r.text(50), r.text(50), r.text(10), r.text(16), r.text(26),
                r.text(26), r.text(20));
    }

    public String format() {
        return new FixedWidth.Writer()
                .text(id, 16).text(typeCd, 2).text(catCd, 4).text(source, 10).text(desc, 100)
                .signed(amt, 9, 2).text(merchantId, 9).text(merchantName, 50).text(merchantCity, 50)
                .text(merchantZip, 10).text(cardNum, 16).text(origTs, 26).text(procTs, 26).text(filler, 20)
                .build(LENGTH);
    }

    public String key() {
        return FixedWidth.pad(id, 16);
    }
}
