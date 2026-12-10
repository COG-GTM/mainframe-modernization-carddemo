package com.carddemo.batch.job;

import com.carddemo.batch.record.Account;
import com.carddemo.batch.record.CardXref;
import com.carddemo.batch.record.TranCatBalance;
import com.carddemo.batch.record.TransactionRecord;
import com.carddemo.batch.support.Abend;
import com.carddemo.batch.support.FixedWidth;
import com.carddemo.batch.support.IndexedFile;
import com.carddemo.batch.support.JobEnvironment;
import com.carddemo.batch.support.SequentialReader;
import com.carddemo.batch.support.SequentialWriter;
import com.carddemo.batch.support.Zoned;
import java.math.BigDecimal;
import java.util.Optional;
import java.util.Locale;

/**
 * CBTRN02C: posts the daily transaction file (job POSTTRAN).
 *
 * <p>Each daily transaction is validated against the card cross-reference and the account; valid ones
 * update the transaction category balance and account, and are written to the transaction master.
 * Invalid ones go to the rejects file with a validation trailer. Return code 4 when anything was
 * rejected.
 *
 * <p>DD names: DALYTRAN (in), TRANFILE (KSDS, output), XREFFILE (KSDS, in), DALYREJS (out),
 * ACCTFILE (KSDS, I-O), TCATBALF (KSDS, I-O).
 */
public final class PostTransactionsJob implements BatchJob {

    static final int REJECT_LENGTH = 430;

    private final JobEnvironment env;

    private IndexedFile<TransactionRecord> transactFile;
    private IndexedFile<CardXref> xrefFile;
    private IndexedFile<Account> accountFile;
    private IndexedFile<TranCatBalance> tcatbalFile;
    private SequentialWriter rejectsFile;

    private TransactionRecord dalytran;
    private String dalytranRecord;
    private CardXref cardXref;
    private Account account;
    private String tranCatBalFiller = "";
    private int validationFailReason;
    private String validationFailReasonDesc;
    private long transactionCount;
    private long rejectCount;

    public PostTransactionsJob(JobEnvironment env) {
        this.env = env;
    }

    @Override
    public int run() {
        env.display("START OF EXECUTION OF PROGRAM CBTRN02C");
        try (SequentialReader dalytranFile = SequentialReader.open(
                     env.dd("DALYTRAN", "ERROR OPENING DALYTRAN"), TransactionRecord.LENGTH, "DALYTRAN",
                     "ERROR OPENING DALYTRAN");
             IndexedFile<TransactionRecord> tran = IndexedFile.create(
                     env.dd("TRANFILE", "ERROR OPENING TRANSACTION FILE"), "TRANSACTION",
                     TransactionRecord::key, TransactionRecord::format, "ERROR OPENING TRANSACTION FILE");
             IndexedFile<CardXref> xref = IndexedFile.open(
                     env.dd("XREFFILE", "ERROR OPENING CROSS REF FILE"), "CROSS REF", CardXref.LENGTH,
                     CardXref::parse, CardXref::key, CardXref::format, false, "ERROR OPENING CROSS REF FILE");
             SequentialWriter rejects = SequentialWriter.open(
                     env.dd("DALYREJS", "ERROR OPENING DALY REJECTS FILE"), REJECT_LENGTH, "DAILY REJECTS",
                     "ERROR OPENING DALY REJECTS FILE");
             IndexedFile<Account> accounts = IndexedFile.open(
                     env.dd("ACCTFILE", "ERROR OPENING ACCOUNT MASTER FILE"), "ACCOUNT", Account.LENGTH,
                     Account::parse, Account::key, Account::format, true, "ERROR OPENING ACCOUNT MASTER FILE");
             IndexedFile<TranCatBalance> tcatbal = IndexedFile.open(
                     env.dd("TCATBALF", "ERROR OPENING TRANSACTION BALANCE FILE"), "TRANSACTION BALANCE",
                     TranCatBalance.LENGTH, TranCatBalance::parse, TranCatBalance::key, TranCatBalance::format,
                     true, "ERROR OPENING TRANSACTION BALANCE FILE")) {
            transactFile = tran;
            xrefFile = xref;
            rejectsFile = rejects;
            accountFile = accounts;
            tcatbalFile = tcatbal;

            while ((dalytranRecord = dalytranFile.next()) != null) {
                dalytran = TransactionRecord.parse(dalytranRecord);
                transactionCount++;
                validationFailReason = 0;
                validationFailReasonDesc = "";
                validateTran();
                if (validationFailReason == 0) {
                    postTransaction();
                } else {
                    rejectCount++;
                    String trailer = String.format(Locale.ROOT, "%04d", validationFailReason)
                            + FixedWidth.pad(validationFailReasonDesc, 76);
                    rejectsFile.write(dalytranRecord + trailer, "ERROR WRITING TO REJECTS FILE");
                }
            }
        }
        env.display(String.format(Locale.ROOT, "TRANSACTIONS PROCESSED :%09d", transactionCount));
        env.display(String.format(Locale.ROOT, "TRANSACTIONS REJECTED  :%09d", rejectCount));
        env.display("END OF EXECUTION OF PROGRAM CBTRN02C");
        return rejectCount > 0 ? 4 : 0;
    }

    /** 1500-VALIDATE-TRAN. */
    private void validateTran() {
        lookupXref();
        if (validationFailReason == 0) {
            lookupAcct();
        }
    }

    /** 1500-A-LOOKUP-XREF. */
    private void lookupXref() {
        Optional<CardXref> found = xrefFile.read(FixedWidth.pad(dalytran.cardNum(), 16));
        if (found.isEmpty()) {
            validationFailReason = 100;
            validationFailReasonDesc = "INVALID CARD NUMBER FOUND";
            return;
        }
        cardXref = found.get();
    }

    /** 1500-B-LOOKUP-ACCT. */
    private void lookupAcct() {
        Optional<Account> found = accountFile.read(cardXref.acctId());
        if (found.isEmpty()) {
            validationFailReason = 101;
            validationFailReasonDesc = "ACCOUNT RECORD NOT FOUND";
            return;
        }
        account = found.get();
        BigDecimal tempBal = Zoned.fit(account.currCycCredit().subtract(account.currCycDebit()).add(dalytran.amt()),
                9, 2);
        if (account.creditLimit().compareTo(tempBal) < 0) {
            validationFailReason = 102;
            validationFailReasonDesc = "OVERLIMIT TRANSACTION";
        }
        if (account.expirationDate().compareTo(dalytran.origTs().substring(0, 10)) < 0) {
            validationFailReason = 103;
            validationFailReasonDesc = "TRANSACTION RECEIVED AFTER ACCT EXPIRATION";
        }
    }

    /** 2000-POST-TRANSACTION. */
    private void postTransaction() {
        TransactionRecord tran = new TransactionRecord(dalytran.id(), dalytran.typeCd(), dalytran.catCd(),
                dalytran.source(), dalytran.desc(), dalytran.amt(), dalytran.merchantId(),
                dalytran.merchantName(), dalytran.merchantCity(), dalytran.merchantZip(), dalytran.cardNum(),
                dalytran.origTs(), env.db2Timestamp(), "");
        updateTcatbal();
        updateAccountRec();
        writeTransactionFile(tran);
    }

    /** 2700-UPDATE-TCATBAL, with 2700-A-CREATE-TCATBAL-REC and 2700-B-UPDATE-TCATBAL-REC. */
    private void updateTcatbal() {
        String key = TranCatBalance.key(cardXref.acctId(), dalytran.typeCd(), dalytran.catCd());
        Optional<TranCatBalance> found = tcatbalFile.read(key);
        if (found.isEmpty()) {
            env.display("TCATBAL record not found for key : " + key + ".. Creating.");
            // INITIALIZE does not touch FILLER, so the new record keeps the work area's last filler.
            TranCatBalance created = new TranCatBalance(cardXref.acctId(), dalytran.typeCd(), dalytran.catCd(),
                    dalytran.amt(), tranCatBalFiller);
            if (!tcatbalFile.write(created)) {
                throw Abend.fileStatus("ERROR WRITING TRANSACTION BALANCE FILE", "22");
            }
            return;
        }
        TranCatBalance existing = found.get();
        tranCatBalFiller = existing.filler();
        TranCatBalance updated = new TranCatBalance(existing.acctId(), existing.typeCd(), existing.catCd(),
                Zoned.fit(existing.balance().add(dalytran.amt()), 9, 2), existing.filler());
        if (!tcatbalFile.rewrite(updated)) {
            throw Abend.fileStatus("ERROR REWRITING TRANSACTION BALANCE FILE", "23");
        }
    }

    /** 2800-UPDATE-ACCOUNT-REC. */
    private void updateAccountRec() {
        BigDecimal amt = dalytran.amt();
        BigDecimal credit = account.currCycCredit();
        BigDecimal debit = account.currCycDebit();
        if (amt.signum() >= 0) {
            credit = Zoned.fit(credit.add(amt), 10, 2);
        } else {
            debit = Zoned.fit(debit.add(amt), 10, 2);
        }
        account = account.withBalances(Zoned.fit(account.currBal().add(amt), 10, 2), credit, debit);
        if (!accountFile.rewrite(account)) {
            validationFailReason = 109;
            validationFailReasonDesc = "ACCOUNT RECORD NOT FOUND";
        }
    }

    /** 2900-WRITE-TRANSACTION-FILE. */
    private void writeTransactionFile(TransactionRecord tran) {
        if (!transactFile.write(tran)) {
            throw Abend.fileStatus("ERROR WRITING TO TRANSACTION FILE", "22");
        }
    }
}
