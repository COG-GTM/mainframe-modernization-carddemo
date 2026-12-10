package com.carddemo.batch.job;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.carddemo.batch.record.ReportLines;
import com.carddemo.batch.support.Abend;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TransactionReportJobTest {

    private static final String CARD_A = "4000000000000001";
    private static final String CARD_B = "4000000000000002";
    private static final String IN_RANGE = "2022-07-18-10.30.00.000000";

    @TempDir
    Path dir;

    private final Fixtures fx = new Fixtures();

    private List<String> run(List<String> transactions, String dateParm) {
        Fixtures.write(dir.resolve("tran.txt"), transactions);
        Fixtures.write(dir.resolve("dateparm.txt"), dateParm.isEmpty() ? List.of() : List.of(dateParm));
        Fixtures.write(dir.resolve("xref.txt"), List.of(Fixtures.xref(CARD_A, "00000000001"),
                Fixtures.xref(CARD_B, "00000000002")));
        Fixtures.write(dir.resolve("trantype.txt"), List.of(
                "01" + String.format("%-50s", "Purchase") + "00000000",
                "02" + String.format("%-50s", "Payment") + "00000000"));
        Fixtures.write(dir.resolve("trancatg.txt"), List.of(
                "010001" + String.format("%-50s", "Regular Sales Draft and a very long description") + "0000",
                "020001" + String.format("%-50s", "Credit Card Payment") + "0000"));
        int rc = new TransactionReportJob(fx.env(Map.of(
                "TRANFILE", dir.resolve("tran.txt"), "CARDXREF", dir.resolve("xref.txt"),
                "TRANTYPE", dir.resolve("trantype.txt"), "TRANCATG", dir.resolve("trancatg.txt"),
                "DATEPARM", dir.resolve("dateparm.txt"), "TRANREPT", dir.resolve("report.txt")), "")).run();
        assertEquals(0, rc);
        return Fixtures.read(dir.resolve("report.txt"));
    }

    @Test
    void writesDetailLinesAndTotals() {
        List<String> report = run(List.of(
                Fixtures.tran("0000000000000001", "01", "0001", "10.50", CARD_A, "", IN_RANGE),
                Fixtures.tran("0000000000000002", "02", "0001", "-3.25", CARD_A, "", IN_RANGE),
                Fixtures.tran("0000000000000003", "01", "0001", "100.00", CARD_B, "", IN_RANGE)),
                "2022-07-01 2022-07-31");

        assertTrue(report.stream().allMatch(line -> line.length() == ReportLines.LENGTH));
        assertEquals(("DALYREPT" + " ".repeat(30) + "Daily Transaction Report" + " ".repeat(17)
                + "Date Range: 2022-07-01 to 2022-07-31").stripTrailing(), report.get(0).stripTrailing());
        assertEquals(ReportLines.HEADER_1.stripTrailing(), report.get(2).stripTrailing());
        assertEquals("0000000000000001 00000000001 01-Purchase        0001-Regular Sales Draft and a ver "
                + "POS TERM                10.50", report.get(4).stripTrailing());
        assertEquals("-          3.25", report.get(5).substring(97, 112));
        assertTrue(report.get(6).startsWith("Account Total...."));
        assertEquals("+          7.25", report.get(6).substring(97, 112));
        // Legacy behaviour: the last amount is added again at end of file and the last account total
        // is not written: page and grand total = 10.50 - 3.25 + 100.00 + 100.00.
        assertTrue(report.get(9).startsWith("Page Total ...."));
        assertEquals(ReportLines.HEADER_2, report.get(10));
        assertTrue(report.get(11).startsWith("Grand Total...."));
        assertEquals("+        207.25", report.get(9).substring(97, 112));
        assertEquals("+        207.25", report.get(11).substring(97, 112));
        assertEquals(12, report.size());
    }

    @Test
    void startsNewPageEveryTwentyLines() {
        List<String> transactions = new ArrayList<>();
        for (int i = 1; i <= 20; i++) {
            transactions.add(Fixtures.tran(String.format("%016d", i), "01", "0001", "1.00", CARD_A, "", IN_RANGE));
        }
        List<String> report = run(transactions, "2022-07-01 2022-07-31");
        // 4 header lines + 16 details reach line 20: page total, separator, then headers again.
        assertTrue(report.get(20).startsWith("Page Total"));
        assertEquals("+         16.00", report.get(20).substring(97, 112));
        assertTrue(report.get(22).startsWith("DALYREPT"));
    }

    @Test
    void outOfRangeRecordEndsTheReport() {
        List<String> report = run(List.of(
                Fixtures.tran("0000000000000001", "01", "0001", "10.50", CARD_A, "", IN_RANGE),
                Fixtures.tran("0000000000000002", "01", "0001", "5.00", CARD_A, "", "2021-01-01-00.00.00.000000"),
                Fixtures.tran("0000000000000003", "01", "0001", "7.00", CARD_A, "", IN_RANGE)),
                "2022-07-01 2022-07-31");
        assertEquals(5, report.size(), "headers and the first detail only, no totals");
    }

    @Test
    void emptyTransactionFileProducesAnEmptyReport() {
        assertEquals(0, run(List.of(), "2022-07-01 2022-07-31").size());
    }

    @Test
    void emptyDateParmProducesAnEmptyReport() {
        List<String> report = run(List.of(
                Fixtures.tran("0000000000000001", "01", "0001", "10.50", CARD_A, "", IN_RANGE)), "");
        assertEquals(0, report.size());
    }

    @Test
    void abendsOnUnknownCard() {
        Abend abend = assertThrows(Abend.class, () -> run(List.of(
                Fixtures.tran("0000000000000001", "01", "0001", "1.00", "4999999999999999", "", IN_RANGE)),
                "2022-07-01 2022-07-31"));
        assertEquals(List.of("INVALID CARD NUMBER : 4999999999999999", "FILE STATUS IS: NNNN0023"),
                abend.displayLines());
    }
}
