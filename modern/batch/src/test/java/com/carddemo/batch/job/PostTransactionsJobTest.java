package com.carddemo.batch.job;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.carddemo.batch.record.Account;
import com.carddemo.batch.record.TranCatBalance;
import com.carddemo.batch.record.TransactionRecord;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class PostTransactionsJobTest {

    private static final String CARD_A = "4000000000000001";
    private static final String CARD_B = "4000000000000002";
    private static final String CARD_NO_ACCT = "4000000000000003";
    private static final String ACCT_A = "00000000001";
    private static final String ACCT_B = "00000000002";
    private static final String ORIG = "2022-06-10 19:27:53.000000";

    @TempDir
    Path dir;

    private final Fixtures fx = new Fixtures();

    private int run(List<String> daily) {
        Fixtures.write(dir.resolve("xref.txt"), List.of(Fixtures.xref(CARD_A, ACCT_A), Fixtures.xref(CARD_B, ACCT_B),
                Fixtures.xref(CARD_NO_ACCT, "00000000099")));
        Fixtures.write(dir.resolve("acct.txt"), List.of(
                Fixtures.account(ACCT_A, "1000.00", "0.00", "0.00", "2025-12-31", "A000000000"),
                Fixtures.account(ACCT_B, "1000.00", "900.00", "0.00", "2022-01-31", "A000000000")));
        Fixtures.write(dir.resolve("tcatbal.txt"), List.of(Fixtures.tcatbal(ACCT_A, "01", "0001", "10.00")));
        Fixtures.write(dir.resolve("daily.txt"), daily);
        return new PostTransactionsJob(fx.env(Map.of(
                "DALYTRAN", dir.resolve("daily.txt"), "TRANFILE", dir.resolve("transact.txt"),
                "XREFFILE", dir.resolve("xref.txt"), "DALYREJS", dir.resolve("rejects.txt"),
                "ACCTFILE", dir.resolve("acct.txt"), "TCATBALF", dir.resolve("tcatbal.txt")), "")).run();
    }

    @Test
    void postsValidTransactionsAndUpdatesBalances() {
        int rc = run(List.of(
                Fixtures.tran("0000000000000002", "01", "0001", "50.25", CARD_A, ORIG, ""),
                Fixtures.tran("0000000000000001", "03", "0001", "-20.00", CARD_A, ORIG, "")));

        assertEquals(0, rc);
        List<String> posted = Fixtures.read(dir.resolve("transact.txt"));
        assertEquals(2, posted.size());
        assertEquals("0000000000000001", TransactionRecord.parse(posted.get(0)).id(), "KSDS is written in key order");
        assertEquals(Fixtures.NOW, TransactionRecord.parse(posted.get(1)).procTs());
        assertEquals(350, posted.get(0).length());

        Account account = Account.parse(Fixtures.read(dir.resolve("acct.txt")).get(0));
        assertEquals(new BigDecimal("130.25"), account.currBal());
        assertEquals(new BigDecimal("50.25"), account.currCycCredit());
        assertEquals(new BigDecimal("-20.00"), account.currCycDebit());

        List<String> balances = Fixtures.read(dir.resolve("tcatbal.txt"));
        assertEquals(new BigDecimal("60.25"), TranCatBalance.parse(balances.get(0)).balance());
        TranCatBalance created = TranCatBalance.parse(balances.get(1));
        assertEquals(TranCatBalance.key(ACCT_A, "03", "0001"), created.key());
        assertEquals(new BigDecimal("-20.00"), created.balance());
        assertTrue(fx.sysout.toString(StandardCharsets.UTF_8).contains("TCATBAL record not found for key : 00000000001030001.. Creating."));
        assertTrue(fx.sysout.toString(StandardCharsets.UTF_8).contains("TRANSACTIONS PROCESSED :000000002"));
    }

    @Test
    void rejectsWithValidationReasonsAndReturnCode4() {
        int rc = run(List.of(
                Fixtures.tran("0000000000000010", "01", "0001", "1.00", "9999999999999999", ORIG, ""),
                Fixtures.tran("0000000000000011", "01", "0001", "1.00", CARD_NO_ACCT, ORIG, ""),
                Fixtures.tran("0000000000000012", "01", "0001", "1000.01", CARD_A, ORIG, ""),
                Fixtures.tran("0000000000000013", "01", "0001", "200.00", CARD_B, ORIG, ""),
                Fixtures.tran("0000000000000014", "01", "0001", "1000.00", CARD_A, ORIG, "")));

        assertEquals(4, rc);
        List<String> rejects = Fixtures.read(dir.resolve("rejects.txt"));
        assertEquals(4, rejects.size());
        assertEquals(430, rejects.get(0).length());
        assertEquals("0100INVALID CARD NUMBER FOUND", rejects.get(0).substring(350).strip());
        assertEquals("0101ACCOUNT RECORD NOT FOUND", rejects.get(1).substring(350).strip());
        assertEquals("0102OVERLIMIT TRANSACTION", rejects.get(2).substring(350).strip());
        // Over limit and expired: the later check (103) wins, as in 1500-B-LOOKUP-ACCT.
        assertEquals("0103TRANSACTION RECEIVED AFTER ACCT EXPIRATION", rejects.get(3).substring(350).strip());
        assertEquals(1, Fixtures.read(dir.resolve("transact.txt")).size(), "credit limit equal to balance posts");
        assertTrue(fx.sysout.toString(StandardCharsets.UTF_8).contains("TRANSACTIONS REJECTED  :000000004"));
    }
}
