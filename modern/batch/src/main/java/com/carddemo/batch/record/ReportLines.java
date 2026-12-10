package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;
import com.carddemo.batch.support.Zoned;
import java.math.BigDecimal;

/** Transaction report lines, 133 bytes each. Copybook CVTRA07Y. */
public final class ReportLines {

    public static final int LENGTH = 133;

    /** {@code TRANSACTION-HEADER-1}. */
    public static final String HEADER_1 = FixedWidth.pad("Transaction ID", 17)
            + FixedWidth.pad("Account ID", 12)
            + FixedWidth.pad("Transaction Type", 19)
            + FixedWidth.pad("Tran Category", 35)
            + FixedWidth.pad("Tran Source", 14)
            + " "
            + FixedWidth.pad("        Amount", 16);

    /** {@code TRANSACTION-HEADER-2}. */
    public static final String HEADER_2 = "-".repeat(LENGTH);

    /** {@code WS-BLANK-LINE}. */
    public static final String BLANK_LINE = " ".repeat(LENGTH);

    private ReportLines() {
    }

    /** {@code REPORT-NAME-HEADER}. */
    public static String nameHeader(String startDate, String endDate) {
        return FixedWidth.pad("DALYREPT", 38)
                + FixedWidth.pad("Daily Transaction Report", 41)
                + FixedWidth.pad("Date Range: ", 12)
                + FixedWidth.pad(startDate, 10)
                + " to "
                + FixedWidth.pad(endDate, 10);
    }

    /** {@code TRANSACTION-DETAIL-REPORT}. */
    public static String detail(String tranId, String accountId, String typeCd, String typeDesc, String catCd,
                                String catDesc, String source, BigDecimal amount) {
        return FixedWidth.pad(tranId, 16) + " "
                + FixedWidth.pad(accountId, 11) + " "
                + FixedWidth.pad(typeCd, 2) + "-"
                + FixedWidth.pad(typeDesc, 15) + " "
                + FixedWidth.pad(catCd, 4) + "-"
                + FixedWidth.pad(catDesc, 29) + " "
                + FixedWidth.pad(source, 10) + "    "
                + Zoned.editAmount(amount, '-') + "  ";
    }

    /** {@code REPORT-PAGE-TOTALS}. */
    public static String pageTotals(BigDecimal total) {
        return FixedWidth.pad("Page Total", 11) + ".".repeat(86) + Zoned.editAmount(total, '+');
    }

    /** {@code REPORT-ACCOUNT-TOTALS}. */
    public static String accountTotals(BigDecimal total) {
        return FixedWidth.pad("Account Total", 13) + ".".repeat(84) + Zoned.editAmount(total, '+');
    }

    /** {@code REPORT-GRAND-TOTALS}. */
    public static String grandTotals(BigDecimal total) {
        return FixedWidth.pad("Grand Total", 11) + ".".repeat(86) + Zoned.editAmount(total, '+');
    }
}
