package com.carddemo.batch;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Runs the nightly chain POSTTRAN -> INTCALC -> TRANREPT on the CardDemo sample data and compares every
 * output with what the original COBOL produced under GnuCOBOL ({@code parity/parity.py --update-golden}).
 * GnuCOBOL pins the clock to the second only, so the hundredths of run-time timestamps are not compared.
 */
class GoldenParityTest {

    private static final Path SAMPLE_DATA = Path.of("..", "..", "app", "data", "ASCII");
    private static final Path GOLDEN = Path.of("src", "test", "resources", "golden");
    private static final Clock CLOCK = CardDemoBatch.clockFrom("2022-07-18T10:30:00");
    private static final int[] ORIG_TS_HUNDREDTHS = {298, 299};
    private static final int[] PROC_TS_HUNDREDTHS = {324, 325};

    @TempDir
    Path dir;

    private int run(String... args) {
        return CardDemoBatch.run(args, new PrintStream(new ByteArrayOutputStream(), true, StandardCharsets.UTF_8),
                CLOCK);
    }

    @Test
    void postTransactionsMatchesCobol() throws IOException {
        Files.copy(SAMPLE_DATA.resolve("acctdata.txt"), dir.resolve("acctdata.txt"));
        Files.copy(SAMPLE_DATA.resolve("tcatbal.txt"), dir.resolve("tcatbal.txt"));

        int rc = run("CBTRN02C", "DALYTRAN=" + SAMPLE_DATA.resolve("dailytran.txt"),
                "TRANFILE=" + dir.resolve("transact.txt"), "XREFFILE=" + SAMPLE_DATA.resolve("cardxref.txt"),
                "DALYREJS=" + dir.resolve("dalyrejs.txt"), "ACCTFILE=" + dir.resolve("acctdata.txt"),
                "TCATBALF=" + dir.resolve("tcatbal.txt"));

        assertEquals(4, rc);
        Path expected = GOLDEN.resolve("posttran/expected");
        assertSameRecords(expected.resolve("transact.txt"), dir.resolve("transact.txt"), PROC_TS_HUNDREDTHS);
        assertSameRecords(expected.resolve("dalyrejs.txt"), dir.resolve("dalyrejs.txt"));
        assertSameRecords(expected.resolve("acctdata.txt"), dir.resolve("acctdata.txt"));
        assertSameRecords(expected.resolve("tcatbal.txt"), dir.resolve("tcatbal.txt"));
    }

    @Test
    void interestCalculationMatchesCobol() throws IOException {
        Path posted = GOLDEN.resolve("posttran/expected");
        Files.copy(posted.resolve("acctdata.txt"), dir.resolve("acctdata.txt"));

        int rc = run("CBACT04C", "PARM=2022071800", "TCATBALF=" + posted.resolve("tcatbal.txt"),
                "XREFFILE=" + SAMPLE_DATA.resolve("cardxref.txt"), "ACCTFILE=" + dir.resolve("acctdata.txt"),
                "DISCGRP=" + SAMPLE_DATA.resolve("discgrp.txt"), "TRANSACT=" + dir.resolve("systran.txt"));

        assertEquals(0, rc);
        Path expected = GOLDEN.resolve("intcalc/expected");
        assertSameRecords(expected.resolve("systran.txt"), dir.resolve("systran.txt"), ORIG_TS_HUNDREDTHS[0],
                ORIG_TS_HUNDREDTHS[1], PROC_TS_HUNDREDTHS[0], PROC_TS_HUNDREDTHS[1]);
        assertSameRecords(expected.resolve("acctdata.txt"), dir.resolve("acctdata.txt"));
    }

    @Test
    void transactionReportMatchesCobol() throws IOException {
        Path input = GOLDEN.resolve("tranrept/input");

        int rc = run("CBTRN03C", "TRANFILE=" + input.resolve("transact.daly.txt"),
                "CARDXREF=" + SAMPLE_DATA.resolve("cardxref.txt"), "TRANTYPE=" + SAMPLE_DATA.resolve("trantype.txt"),
                "TRANCATG=" + SAMPLE_DATA.resolve("trancatg.txt"), "DATEPARM=" + input.resolve("dateparm.txt"),
                "TRANREPT=" + dir.resolve("tranrept.txt"));

        assertEquals(0, rc);
        assertSameRecords(GOLDEN.resolve("tranrept/expected/tranrept.txt"), dir.resolve("tranrept.txt"));
    }

    private static void assertSameRecords(Path expected, Path actual, int... maskedColumns) throws IOException {
        List<String> want = Files.readAllLines(expected, StandardCharsets.ISO_8859_1);
        List<String> got = Files.readAllLines(actual, StandardCharsets.ISO_8859_1);
        assertEquals(want.size(), got.size(), "record count of " + actual.getFileName());
        for (int i = 0; i < want.size(); i++) {
            assertEquals(mask(want.get(i), maskedColumns), mask(got.get(i), maskedColumns),
                    actual.getFileName() + " record " + (i + 1));
        }
    }

    private static String mask(String record, int... columns) {
        char[] chars = record.toCharArray();
        for (int column : columns) {
            chars[column] = '#';
        }
        return new String(chars);
    }
}
