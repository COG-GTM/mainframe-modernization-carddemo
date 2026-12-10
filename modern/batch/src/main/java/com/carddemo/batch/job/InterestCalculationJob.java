package com.carddemo.batch.job;

import com.carddemo.batch.record.Account;
import com.carddemo.batch.record.CardXref;
import com.carddemo.batch.record.DisclosureGroup;
import com.carddemo.batch.record.TranCatBalance;
import com.carddemo.batch.record.TransactionRecord;
import com.carddemo.batch.support.Abend;
import com.carddemo.batch.support.FixedWidth;
import com.carddemo.batch.support.IndexedFile;
import com.carddemo.batch.support.JobEnvironment;
import com.carddemo.batch.support.SequentialWriter;
import com.carddemo.batch.support.Zoned;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Locale;

/**
 * CBACT04C: monthly interest calculation (job INTCALC, {@code PARM='yyyymmddnn'}).
 *
 * <p>Reads the transaction category balances in key order, grouped by account. For each balance the
 * disclosure group rate (falling back to group {@code DEFAULT}) gives monthly interest
 * {@code balance * rate / 1200}, truncated to cents, written as a system transaction. When the
 * account changes, the previous account's balance gets the accumulated interest and its cycle
 * credit/debit are reset.
 *
 * <p>Kept for parity with the COBOL: the last account in the file is never rewritten (the update
 * only happens on an account break), and 1400-COMPUTE-FEES is an empty stub.
 *
 * <p>DD names: TCATBALF (KSDS, in), XREFFILE (KSDS with alternate key on account, in),
 * ACCTFILE (KSDS, I-O), DISCGRP (KSDS, in), TRANSACT (out).
 */
public final class InterestCalculationJob implements BatchJob {

    private static final BigDecimal TWELVE_HUNDRED = BigDecimal.valueOf(1200);

    private final JobEnvironment env;
    private final String parmDate;

    private IndexedFile<Account> accountFile;
    private IndexedFile<DisclosureGroup> discgrpFile;
    private Map<String, CardXref> xrefByAcctId;
    private SequentialWriter transactFile;

    private TranCatBalance tranCatBal;
    private Account account;
    private CardXref cardXref;
    private DisclosureGroup disGroup;
    private BigDecimal monthlyInt = BigDecimal.ZERO.setScale(2);
    private BigDecimal totalInt = BigDecimal.ZERO.setScale(2);
    private long recordCount;
    private int tranIdSuffix;

    public InterestCalculationJob(JobEnvironment env) {
        this.env = env;
        this.parmDate = FixedWidth.pad(env.parm(), 10);
    }

    @Override
    public int run() {
        env.display("START OF EXECUTION OF PROGRAM CBACT04C");
        try (IndexedFile<TranCatBalance> tcatbal = IndexedFile.open(
                     env.dd("TCATBALF", "ERROR OPENING TRANSACTION CATEGORY BALANCE"), "TRANSACTION BALANCE",
                     TranCatBalance.LENGTH, TranCatBalance::parse, TranCatBalance::key, TranCatBalance::format,
                     false, "ERROR OPENING TRANSACTION CATEGORY BALANCE");
             IndexedFile<CardXref> xref = IndexedFile.open(
                     env.dd("XREFFILE", "ERROR OPENING CROSS REF FILE"), "CROSS REF", CardXref.LENGTH,
                     CardXref::parse, CardXref::key, CardXref::format, false, "ERROR OPENING CROSS REF FILE");
             IndexedFile<DisclosureGroup> discgrp = IndexedFile.open(
                     env.dd("DISCGRP", "ERROR OPENING DALY REJECTS FILE"), "DISCLOSURE GROUP",
                     DisclosureGroup.LENGTH, DisclosureGroup::parse, DisclosureGroup::key,
                     DisclosureGroup::format, false, "ERROR OPENING DALY REJECTS FILE");
             IndexedFile<Account> accounts = IndexedFile.open(
                     env.dd("ACCTFILE", "ERROR OPENING ACCOUNT MASTER FILE"), "ACCOUNT", Account.LENGTH,
                     Account::parse, Account::key, Account::format, true, "ERROR OPENING ACCOUNT MASTER FILE");
             SequentialWriter transact = SequentialWriter.open(
                     env.dd("TRANSACT", "ERROR OPENING TRANSACTION FILE"), TransactionRecord.LENGTH,
                     "TRANSACTION", "ERROR OPENING TRANSACTION FILE")) {
            discgrpFile = discgrp;
            accountFile = accounts;
            transactFile = transact;
            xrefByAcctId = new HashMap<>();
            for (CardXref x : xref.inKeyOrder()) {
                xrefByAcctId.putIfAbsent(x.acctId(), x);
            }

            String lastAcctNum = "";
            boolean firstTime = true;
            for (TranCatBalance balance : tcatbal.inKeyOrder()) {
                tranCatBal = balance;
                recordCount++;
                env.display(balance.format());
                if (!balance.acctId().equals(lastAcctNum)) {
                    if (!firstTime) {
                        updateAccount();
                    } else {
                        firstTime = false;
                    }
                    totalInt = BigDecimal.ZERO.setScale(2);
                    lastAcctNum = balance.acctId();
                    getAcctData(balance.acctId());
                    getXrefData(balance.acctId());
                }
                getInterestRate(DisclosureGroup.key(account.groupId(), balance.typeCd(), balance.catCd()));
                if (disGroup.intRate().signum() != 0) {
                    computeInterest();
                    // 1400-COMPUTE-FEES is an empty stub in CBACT04C.
                }
            }
        }
        env.display("END OF EXECUTION OF PROGRAM CBACT04C");
        return 0;
    }

    /** 1050-UPDATE-ACCOUNT. */
    private void updateAccount() {
        BigDecimal zero = BigDecimal.ZERO.setScale(2);
        account = account.withBalances(Zoned.fit(account.currBal().add(totalInt), 10, 2), zero, zero);
        if (!accountFile.rewrite(account)) {
            throw Abend.fileStatus("ERROR RE-WRITING ACCOUNT FILE", "23");
        }
    }

    /** 1100-GET-ACCT-DATA. */
    private void getAcctData(String acctId) {
        Optional<Account> found = accountFile.read(acctId);
        if (found.isEmpty()) {
            env.display("ACCOUNT NOT FOUND: " + acctId);
            throw Abend.fileStatus("ERROR READING ACCOUNT FILE", "23");
        }
        account = found.get();
    }

    /** 1110-GET-XREF-DATA: random read on the alternate key XREF-ACCT-ID. */
    private void getXrefData(String acctId) {
        CardXref found = xrefByAcctId.get(acctId);
        if (found == null) {
            env.display("ACCOUNT NOT FOUND: " + acctId);
            throw Abend.fileStatus("ERROR READING XREF FILE", "23");
        }
        cardXref = found;
    }

    /** 1200-GET-INTEREST-RATE and 1200-A-GET-DEFAULT-INT-RATE. */
    private void getInterestRate(String key) {
        Optional<DisclosureGroup> found = discgrpFile.read(key);
        if (found.isPresent()) {
            disGroup = found.get();
            return;
        }
        env.display("DISCLOSURE GROUP RECORD MISSING");
        env.display("TRY WITH DEFAULT GROUP CODE");
        String defaultKey = DisclosureGroup.key("DEFAULT", tranCatBal.typeCd(), tranCatBal.catCd());
        disGroup = discgrpFile.read(defaultKey)
                .orElseThrow(() -> Abend.fileStatus("ERROR READING DEFAULT DISCLOSURE GROUP", "23"));
    }

    /** 1300-COMPUTE-INTEREST: COMPUTE without ROUNDED truncates to the receiving field's 2 decimals. */
    private void computeInterest() {
        monthlyInt = Zoned.fit(tranCatBal.balance().multiply(disGroup.intRate())
                .divide(TWELVE_HUNDRED, 2, RoundingMode.DOWN), 9, 2);
        totalInt = Zoned.fit(totalInt.add(monthlyInt), 9, 2);
        writeTx();
    }

    /** 1300-B-WRITE-TX. */
    private void writeTx() {
        tranIdSuffix = (tranIdSuffix + 1) % 1_000_000;
        String timestamp = env.db2Timestamp();
        TransactionRecord tran = new TransactionRecord(
                parmDate + String.format(Locale.ROOT, "%06d", tranIdSuffix), "01", "0005", "System",
                "Int. for a/c " + account.acctId(), monthlyInt, "000000000", "", "", "", cardXref.cardNum(),
                timestamp, timestamp, "");
        transactFile.write(tran.format(), "ERROR WRITING TRANSACTION RECORD");
    }
}
