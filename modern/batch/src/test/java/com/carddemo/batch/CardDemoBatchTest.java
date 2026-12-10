package com.carddemo.batch;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class CardDemoBatchTest {

    private static final Path SAMPLE_DATA = Path.of("..", "..", "app", "data", "ASCII");
    private static final Clock CLOCK = CardDemoBatch.clockFrom("2022-07-18T10:30:00");

    @TempDir
    Path dir;

    private final ByteArrayOutputStream out = new ByteArrayOutputStream();

    private int run(String... args) {
        return CardDemoBatch.run(args, new PrintStream(out, true, StandardCharsets.UTF_8), CLOCK);
    }

    @Test
    void postsTheCardDemoSampleData() throws IOException {
        Files.copy(SAMPLE_DATA.resolve("acctdata.txt"), dir.resolve("acctdata.txt"));
        Files.copy(SAMPLE_DATA.resolve("tcatbal.txt"), dir.resolve("tcatbal.txt"));

        int rc = run("POSTTRAN", "DALYTRAN=" + SAMPLE_DATA.resolve("dailytran.txt"),
                "TRANFILE=" + dir.resolve("transact.txt"), "XREFFILE=" + SAMPLE_DATA.resolve("cardxref.txt"),
                "DALYREJS=" + dir.resolve("dalyrejs.txt"), "ACCTFILE=" + dir.resolve("acctdata.txt"),
                "TCATBALF=" + dir.resolve("tcatbal.txt"));

        assertEquals(4, rc);
        String sysout = out.toString(StandardCharsets.UTF_8);
        assertTrue(sysout.contains("TRANSACTIONS PROCESSED :000000300"));
        assertTrue(sysout.contains("TRANSACTIONS REJECTED  :000000038"));
        assertEquals(262, Files.readAllLines(dir.resolve("transact.txt")).size());
        assertEquals(38, Files.readAllLines(dir.resolve("dalyrejs.txt")).size());
    }

    @Test
    void abendExitsWithReturnCode12() {
        int rc = run("CBTRN03C", "TRANFILE=" + dir.resolve("missing.txt"));
        assertEquals(CardDemoBatch.ABEND_RETURN_CODE, rc);
        assertTrue(out.toString(StandardCharsets.UTF_8).contains("ERROR OPENING TRANFILE"));
        assertTrue(out.toString(StandardCharsets.UTF_8).contains("ABENDING PROGRAM"));
    }

    @Test
    void rejectsBadUsage() {
        assertEquals(16, run());
        assertEquals(16, run("CBXXXXXX"));
        assertEquals(16, run("CBTRN02C", "not-a-dd"));
    }
}
