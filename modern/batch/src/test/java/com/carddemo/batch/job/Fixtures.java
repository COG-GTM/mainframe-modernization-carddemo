package com.carddemo.batch.job;

import com.carddemo.batch.record.Account;
import com.carddemo.batch.record.CardXref;
import com.carddemo.batch.record.DisclosureGroup;
import com.carddemo.batch.record.TranCatBalance;
import com.carddemo.batch.record.TransactionRecord;
import com.carddemo.batch.support.JobEnvironment;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

/** Small synthetic data sets for the job tests (no real customer data). */
final class Fixtures {

    static final Clock CLOCK = Clock.fixed(Instant.parse("2022-07-18T10:30:00.25Z"), ZoneOffset.UTC);
    static final String NOW = "2022-07-18-10.30.00.250000";

    final ByteArrayOutputStream sysout = new ByteArrayOutputStream();

    JobEnvironment env(Map<String, Path> dds, String parm) {
        return new JobEnvironment(dds, parm, CLOCK, new PrintStream(sysout, true, StandardCharsets.UTF_8));
    }

    static Path write(Path file, List<String> records) {
        try {
            Files.write(file, records, StandardCharsets.ISO_8859_1);
            return file;
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    static List<String> read(Path file) {
        try {
            return Files.readAllLines(file, StandardCharsets.ISO_8859_1);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    static String xref(String cardNum, String acctId) {
        return new CardXref(cardNum, "000000001", acctId, "").format();
    }

    static String account(String acctId, String creditLimit, String cycCredit, String cycDebit, String expiry,
                          String groupId) {
        return new Account(acctId, "Y", new BigDecimal("100.00"), new BigDecimal(creditLimit),
                new BigDecimal("500.00"), "2015-01-01", expiry, "2025-01-01", new BigDecimal(cycCredit),
                new BigDecimal(cycDebit), "12345", groupId, "").format();
    }

    static String tcatbal(String acctId, String typeCd, String catCd, String balance) {
        return new TranCatBalance(acctId, typeCd, catCd, new BigDecimal(balance), "0".repeat(22)).format();
    }

    static String discgrp(String groupId, String typeCd, String catCd, String rate) {
        return new DisclosureGroup(groupId, typeCd, catCd, new BigDecimal(rate), "").format();
    }

    static String tran(String id, String typeCd, String catCd, String amount, String cardNum, String origTs,
                       String procTs) {
        return new TransactionRecord(id, typeCd, catCd, "POS TERM", "Test purchase " + id, new BigDecimal(amount),
                "000000042", "Test Merchant", "Testville", "00000", cardNum, origTs, procTs, "").format();
    }
}
