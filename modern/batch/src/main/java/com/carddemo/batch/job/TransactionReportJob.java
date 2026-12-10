package com.carddemo.batch.job;

import com.carddemo.batch.record.CardXref;
import com.carddemo.batch.record.ReportLines;
import com.carddemo.batch.record.TranCategory;
import com.carddemo.batch.record.TranType;
import com.carddemo.batch.record.TransactionRecord;
import com.carddemo.batch.support.Abend;
import com.carddemo.batch.support.FixedWidth;
import com.carddemo.batch.support.IndexedFile;
import com.carddemo.batch.support.JobEnvironment;
import com.carddemo.batch.support.SequentialReader;
import com.carddemo.batch.support.SequentialWriter;
import com.carddemo.batch.support.Zoned;
import java.math.BigDecimal;

/**
 * CBTRN03C: daily transaction detail report (job TRANREPT, step STEP10R).
 *
 * <p>Reads posted transactions already sorted by card number and filtered to the date range by the
 * preceding SORT step, and writes a 133-column report with 20-line pages, account (card) totals,
 * page totals and a grand total. DATEPARM holds {@code yyyy-mm-dd yyyy-mm-dd}.
 *
 * <p>Kept for parity with the COBOL:
 * <ul>
 *   <li>a transaction whose processing date is outside the range ends the report early, with no
 *       totals ({@code NEXT SENTENCE} leaves the read loop);</li>
 *   <li>at end of file the last transaction amount is added to the page total a second time, and
 *       the final account total is not written.</li>
 * </ul>
 *
 * <p>DD names: TRANFILE (in), CARDXREF, TRANTYPE, TRANCATG (KSDS, in), DATEPARM (in), TRANREPT (out).
 */
public final class TransactionReportJob implements BatchJob {

    private static final int PAGE_SIZE = 20;
    private static final int DATEPARM_LENGTH = 80;
    private static final String WRITE_ERROR = "ERROR WRITING REPTFILE";

    private final JobEnvironment env;

    private SequentialWriter reportFile;
    private IndexedFile<CardXref> xrefFile;
    private IndexedFile<TranType> tranTypeFile;
    private IndexedFile<TranCategory> tranCatgFile;

    private TransactionRecord tran = TransactionRecord.INITIAL;
    private CardXref cardXref;
    private TranType tranType;
    private TranCategory tranCategory;
    private String startDate = "";
    private String endDate = "";
    private boolean endOfFile;
    private boolean firstTime = true;
    private long lineCounter;
    private BigDecimal pageTotal = BigDecimal.ZERO.setScale(2);
    private BigDecimal accountTotal = BigDecimal.ZERO.setScale(2);
    private BigDecimal grandTotal = BigDecimal.ZERO.setScale(2);
    private String currCardNum = "";

    public TransactionReportJob(JobEnvironment env) {
        this.env = env;
    }

    @Override
    public int run() {
        env.display("START OF EXECUTION OF PROGRAM CBTRN03C");
        try (SequentialReader tranFile = SequentialReader.open(
                     env.dd("TRANFILE", "ERROR OPENING TRANFILE"), TransactionRecord.LENGTH, "TRANFILE",
                     "ERROR OPENING TRANFILE");
             SequentialWriter report = SequentialWriter.open(
                     env.dd("TRANREPT", "ERROR OPENING REPTFILE"), ReportLines.LENGTH, "REPORT",
                     "ERROR OPENING REPTFILE");
             IndexedFile<CardXref> xref = IndexedFile.open(
                     env.dd("CARDXREF", "ERROR OPENING CROSS REF FILE"), "CROSS REF", CardXref.LENGTH,
                     CardXref::parse, CardXref::key, CardXref::format, false, "ERROR OPENING CROSS REF FILE");
             IndexedFile<TranType> tranTypes = IndexedFile.open(
                     env.dd("TRANTYPE", "ERROR OPENING TRANSACTION TYPE FILE"), "TRANSACTION TYPE",
                     TranType.LENGTH, TranType::parse, TranType::key, TranType::format, false,
                     "ERROR OPENING TRANSACTION TYPE FILE");
             IndexedFile<TranCategory> tranCatgs = IndexedFile.open(
                     env.dd("TRANCATG", "ERROR OPENING TRANSACTION CATG FILE"), "TRANSACTION CATG",
                     TranCategory.LENGTH, TranCategory::parse, TranCategory::key, TranCategory::format, false,
                     "ERROR OPENING TRANSACTION CATG FILE");
             SequentialReader dateParms = SequentialReader.open(
                     env.dd("DATEPARM", "ERROR OPENING DATE PARM FILE"), DATEPARM_LENGTH, "DATE PARM",
                     "ERROR OPENING DATE PARM FILE")) {
            reportFile = report;
            xrefFile = xref;
            tranTypeFile = tranTypes;
            tranCatgFile = tranCatgs;

            readDateParm(dateParms);
            while (!endOfFile) {
                String record = tranFile.next();
                if (record == null) {
                    endOfFile = true;
                } else {
                    tran = TransactionRecord.parse(record);
                }
                String procDate = FixedWidth.pad(tran.procTs(), 10).substring(0, 10);
                if (procDate.compareTo(startDate) < 0 || procDate.compareTo(endDate) > 0) {
                    break;
                }
                if (!endOfFile) {
                    env.display(tran.format());
                    if (!currCardNum.equals(tran.cardNum())) {
                        if (!firstTime) {
                            writeAccountTotals();
                        }
                        currCardNum = tran.cardNum();
                        String cardKey = FixedWidth.pad(tran.cardNum(), 16);
                        cardXref = xrefFile.read(cardKey).orElseThrow(
                                () -> Abend.fileStatus("INVALID CARD NUMBER : " + cardKey, "23"));
                    }
                    String typeKey = FixedWidth.pad(tran.typeCd(), 2);
                    tranType = tranTypeFile.read(typeKey).orElseThrow(
                            () -> Abend.fileStatus("INVALID TRANSACTION TYPE : " + typeKey, "23"));
                    String catgKey = TranCategory.key(tran.typeCd(), tran.catCd());
                    tranCategory = tranCatgFile.read(catgKey).orElseThrow(
                            () -> Abend.fileStatus("INVALID TRAN CATG KEY : " + catgKey, "23"));
                    writeTransactionReport();
                } else {
                    env.display("TRAN-AMT " + Zoned.formatSigned(tran.amt(), 9, 2));
                    env.display("WS-PAGE-TOTAL" + Zoned.formatSigned(pageTotal, 9, 2));
                    pageTotal = Zoned.fit(pageTotal.add(tran.amt()), 9, 2);
                    accountTotal = Zoned.fit(accountTotal.add(tran.amt()), 9, 2);
                    writePageTotals();
                    reportFile.write(ReportLines.grandTotals(grandTotal), WRITE_ERROR);
                }
            }
        }
        env.display("END OF EXECUTION OF PROGRAM CBTRN03C");
        return 0;
    }

    /** 0550-DATEPARM-READ. */
    private void readDateParm(SequentialReader dateParms) {
        String record = dateParms.next();
        if (record == null) {
            endOfFile = true;
            return;
        }
        startDate = record.substring(0, 10);
        endDate = record.substring(11, 21);
        env.display("Reporting from " + startDate + " to " + endDate);
    }

    /** 1100-WRITE-TRANSACTION-REPORT. */
    private void writeTransactionReport() {
        if (firstTime) {
            firstTime = false;
            writeHeaders();
        }
        if (lineCounter % PAGE_SIZE == 0) {
            writePageTotals();
            writeHeaders();
        }
        pageTotal = Zoned.fit(pageTotal.add(tran.amt()), 9, 2);
        accountTotal = Zoned.fit(accountTotal.add(tran.amt()), 9, 2);
        writeDetail();
    }

    /** 1110-WRITE-PAGE-TOTALS. */
    private void writePageTotals() {
        reportFile.write(ReportLines.pageTotals(pageTotal), WRITE_ERROR);
        grandTotal = Zoned.fit(grandTotal.add(pageTotal), 9, 2);
        pageTotal = BigDecimal.ZERO.setScale(2);
        lineCounter++;
        reportFile.write(ReportLines.HEADER_2, WRITE_ERROR);
        lineCounter++;
    }

    /** 1120-WRITE-ACCOUNT-TOTALS. */
    private void writeAccountTotals() {
        reportFile.write(ReportLines.accountTotals(accountTotal), WRITE_ERROR);
        accountTotal = BigDecimal.ZERO.setScale(2);
        lineCounter++;
        reportFile.write(ReportLines.HEADER_2, WRITE_ERROR);
        lineCounter++;
    }

    /** 1120-WRITE-HEADERS. */
    private void writeHeaders() {
        reportFile.write(ReportLines.nameHeader(startDate, endDate), WRITE_ERROR);
        reportFile.write(ReportLines.BLANK_LINE, WRITE_ERROR);
        reportFile.write(ReportLines.HEADER_1, WRITE_ERROR);
        reportFile.write(ReportLines.HEADER_2, WRITE_ERROR);
        lineCounter += 4;
    }

    /** 1120-WRITE-DETAIL. */
    private void writeDetail() {
        reportFile.write(ReportLines.detail(tran.id(), cardXref.acctId(), tran.typeCd(), tranType.desc(),
                tran.catCd(), tranCategory.typeDesc(), tran.source(), tran.amt()), WRITE_ERROR);
        lineCounter++;
    }
}
