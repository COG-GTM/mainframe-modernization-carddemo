package com.carddemo.batch.job;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.carddemo.batch.record.Account;
import com.carddemo.batch.record.TransactionRecord;
import com.carddemo.batch.support.Abend;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class InterestCalculationJobTest {

    private static final String ACCT_1 = "00000000001";
    private static final String ACCT_2 = "00000000002";
    private static final String ACCT_3 = "00000000003";

    @TempDir
    Path dir;

    private final Fixtures fx = new Fixtures();

    private int run(List<String> balances) {
        Fixtures.write(dir.resolve("tcatbal.txt"), balances);
        Fixtures.write(dir.resolve("xref.txt"), List.of(Fixtures.xref("4000000000000001", ACCT_1),
                Fixtures.xref("4000000000000002", ACCT_2), Fixtures.xref("4000000000000003", ACCT_3)));
        Fixtures.write(dir.resolve("acct.txt"), List.of(
                Fixtures.account(ACCT_1, "1000.00", "40.00", "-5.00", "2025-12-31", "GOLD"),
                Fixtures.account(ACCT_2, "1000.00", "40.00", "-5.00", "2025-12-31", "OTHER"),
                Fixtures.account(ACCT_3, "1000.00", "40.00", "-5.00", "2025-12-31", "GOLD")));
        Fixtures.write(dir.resolve("discgrp.txt"), List.of(
                Fixtures.discgrp("GOLD", "01", "0001", "15.00"),
                Fixtures.discgrp("GOLD", "02", "0001", "0.00"),
                Fixtures.discgrp("DEFAULT", "01", "0001", "25.00")));
        return new InterestCalculationJob(fx.env(Map.of(
                "TCATBALF", dir.resolve("tcatbal.txt"), "XREFFILE", dir.resolve("xref.txt"),
                "ACCTFILE", dir.resolve("acct.txt"), "DISCGRP", dir.resolve("discgrp.txt"),
                "TRANSACT", dir.resolve("systran.txt")), "2022071800")).run();
    }

    @Test
    void computesTruncatedMonthlyInterestAndUpdatesAccounts() {
        int rc = run(List.of(
                Fixtures.tcatbal(ACCT_1, "01", "0001", "1234.56"),
                Fixtures.tcatbal(ACCT_1, "02", "0001", "500.00"),
                Fixtures.tcatbal(ACCT_2, "01", "0001", "-100.00"),
                Fixtures.tcatbal(ACCT_3, "01", "0001", "100.00")));

        assertEquals(0, rc);
        List<TransactionRecord> systran = Fixtures.read(dir.resolve("systran.txt")).stream()
                .map(TransactionRecord::parse).toList();
        assertEquals(3, systran.size(), "zero rate writes no transaction");
        TransactionRecord first = systran.get(0);
        assertEquals("2022071800000001", first.id());
        assertEquals("01", first.typeCd());
        assertEquals("0005", first.catCd());
        assertEquals("Int. for a/c 00000000001", first.desc().strip());
        assertEquals("4000000000000001", first.cardNum());
        assertEquals(Fixtures.NOW, first.origTs());
        // 1234.56 * 15.00 / 1200 = 15.432 -> truncated, not rounded
        assertEquals(new BigDecimal("15.43"), first.amt());
        // Group OTHER has no rate row: DEFAULT 25.00 applies. -100 * 25 / 1200 = -2.0833 -> -2.08
        assertEquals("2022071800000002", systran.get(1).id());
        assertEquals(new BigDecimal("-2.08"), systran.get(1).amt());
        assertTrue(fx.sysout.toString(StandardCharsets.UTF_8).contains("DISCLOSURE GROUP RECORD MISSING"));

        List<Account> accounts = Fixtures.read(dir.resolve("acct.txt")).stream().map(Account::parse).toList();
        assertEquals(new BigDecimal("115.43"), accounts.get(0).currBal());
        assertEquals(new BigDecimal("0.00"), accounts.get(0).currCycCredit());
        assertEquals(new BigDecimal("0.00"), accounts.get(0).currCycDebit());
        assertEquals(new BigDecimal("97.92"), accounts.get(1).currBal());
        // Legacy behaviour: the last account in the balance file is never rewritten.
        assertEquals(new BigDecimal("100.00"), accounts.get(2).currBal());
        assertEquals(new BigDecimal("40.00"), accounts.get(2).currCycCredit());
    }

    @Test
    void abendsWhenAccountIsMissing() {
        Abend abend = assertThrows(Abend.class,
                () -> run(List.of(Fixtures.tcatbal("00000000077", "01", "0001", "1.00"))));
        assertEquals(List.of("ERROR READING ACCOUNT FILE", "FILE STATUS IS: NNNN0023"), abend.displayLines());
        assertTrue(fx.sysout.toString(StandardCharsets.UTF_8).contains("ACCOUNT NOT FOUND: 00000000077"));
    }
}
