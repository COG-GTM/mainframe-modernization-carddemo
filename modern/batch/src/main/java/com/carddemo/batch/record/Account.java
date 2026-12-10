package com.carddemo.batch.record;

import com.carddemo.batch.support.FixedWidth;
import java.math.BigDecimal;

/** Account record, 300 bytes. Copybook CVACT01Y ({@code ACCOUNT-RECORD}). */
public record Account(
        String acctId,                 // ACCT-ID                 9(11)  key
        String activeStatus,           // ACCT-ACTIVE-STATUS      X(01)
        BigDecimal currBal,            // ACCT-CURR-BAL           S9(10)V99
        BigDecimal creditLimit,        // ACCT-CREDIT-LIMIT       S9(10)V99
        BigDecimal cashCreditLimit,    // ACCT-CASH-CREDIT-LIMIT  S9(10)V99
        String openDate,               // ACCT-OPEN-DATE          X(10)
        String expirationDate,         // ACCT-EXPIRAION-DATE     X(10)
        String reissueDate,            // ACCT-REISSUE-DATE       X(10)
        BigDecimal currCycCredit,      // ACCT-CURR-CYC-CREDIT    S9(10)V99
        BigDecimal currCycDebit,       // ACCT-CURR-CYC-DEBIT     S9(10)V99
        String addrZip,                // ACCT-ADDR-ZIP           X(10)
        String groupId,                // ACCT-GROUP-ID           X(10)
        String filler) {               // FILLER                  X(178)

    public static final int LENGTH = 300;

    public static Account parse(String line) {
        FixedWidth.Reader r = new FixedWidth.Reader(line, LENGTH);
        return new Account(r.text(11), r.text(1), r.signed(10, 2), r.signed(10, 2), r.signed(10, 2),
                r.text(10), r.text(10), r.text(10), r.signed(10, 2), r.signed(10, 2), r.text(10), r.text(10),
                r.text(178));
    }

    public String format() {
        return new FixedWidth.Writer()
                .text(acctId, 11).text(activeStatus, 1).signed(currBal, 10, 2).signed(creditLimit, 10, 2)
                .signed(cashCreditLimit, 10, 2).text(openDate, 10).text(expirationDate, 10)
                .text(reissueDate, 10).signed(currCycCredit, 10, 2).signed(currCycDebit, 10, 2)
                .text(addrZip, 10).text(groupId, 10).text(filler, 178)
                .build(LENGTH);
    }

    public String key() {
        return FixedWidth.pad(acctId, 11);
    }

    public Account withBalances(BigDecimal newCurrBal, BigDecimal newCycCredit, BigDecimal newCycDebit) {
        return new Account(acctId, activeStatus, newCurrBal, creditLimit, cashCreditLimit, openDate,
                expirationDate, reissueDate, newCycCredit, newCycDebit, addrZip, groupId, filler);
    }
}
