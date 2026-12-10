# CardDemo batch jobs in Java 17

Java 17 / Maven ports of three CardDemo batch programs. They read and write the same fixed-width
files as the COBOL (`app/data/ASCII` format), so their outputs can be compared byte for byte.

| COBOL program | JCL job | Java class | What it does |
|---|---|---|---|
| `CBTRN02C` | `POSTTRAN` | `PostTransactionsJob` | Validates and posts daily transactions; rejects go to `DALYREJS`, return code 4 if any |
| `CBACT04C` | `INTCALC` | `InterestCalculationJob` | Monthly interest per transaction-category balance, written as system transactions |
| `CBTRN03C` | `TRANREPT` | `TransactionReportJob` | 133-column daily transaction report with page, account and grand totals |

## Build and test

```sh
cd modern/batch
mvn verify            # unit tests + golden tests against the COBOL outputs
```

## Run

Each step is `java -jar target/carddemo-batch.jar <program> [PARM=value] DDNAME=path ...`, using the
DD names from the JCL. The exit status is the step return code (an ABEND exits with 12).

```sh
D=../../app/data/ASCII; W=$(mktemp -d); cp $D/acctdata.txt $D/tcatbal.txt $W/
export CARDDEMO_CURRENT_TIMESTAMP=2022-07-18T10:30:00
java -jar target/carddemo-batch.jar CBTRN02C DALYTRAN=$D/dailytran.txt TRANFILE=$W/transact.txt \
  XREFFILE=$D/cardxref.txt DALYREJS=$W/dalyrejs.txt ACCTFILE=$W/acctdata.txt TCATBALF=$W/tcatbal.txt
java -jar target/carddemo-batch.jar CBACT04C PARM=2022071800 TCATBALF=$W/tcatbal.txt \
  XREFFILE=$D/cardxref.txt ACCTFILE=$W/acctdata.txt DISCGRP=$D/discgrp.txt TRANSACT=$W/systran.txt
# The JCL SORT step: keep processing dates in range, stable sort by card number (columns 263-278)
awk -v s=2022-07-01 -v e=2022-07-31 '{ d = substr($0, 305, 10) } d >= s && d <= e' $W/transact.txt $W/systran.txt \
  | LC_ALL=C sort -s -t "$(printf '\001')" -k1.263,1.278 > $W/transact.daly.txt
echo "2022-07-01 2022-07-31" > $W/dateparm.txt
java -jar target/carddemo-batch.jar CBTRN03C TRANFILE=$W/transact.daly.txt CARDXREF=$D/cardxref.txt \
  TRANTYPE=$D/trantype.txt TRANCATG=$D/trancatg.txt DATEPARM=$W/dateparm.txt TRANREPT=$W/tranrept.txt
```

Indexed (VSAM KSDS) datasets are fixed-width text files kept in key order; a job loads them at open and
writes them back in key order at close. `CARDDEMO_CURRENT_TIMESTAMP` pins `FUNCTION CURRENT-DATE`
for reproducible output.

## Parity with the COBOL

`python3 parity/parity.py` compiles the original programs from `app/cbl` with GnuCOBOL 3.1 (BDB indexed
files), runs COBOL and Java on the same inputs (POSTTRAN, then INTCALC on its outputs, then TRANREPT),
and diffs every output file and return code. GnuCOBOL pins the clock to the second only, so the
hundredths of run-time timestamps are masked. `--update-golden` refreshes `src/test/resources/golden`,
which `GoldenParityTest` checks on every `mvn verify` without needing GnuCOBOL.

## COBOL behaviour kept on purpose

The ports reproduce these defects of the COBOL so that outputs match; each is pinned by a test and
should be fixed in its own change:

- `CBACT04C` never rewrites the last account in the balance file (its interest transactions are still written).
- `CBACT04C` `1400-COMPUTE-FEES` is an empty stub.
- `CBTRN03C` adds the last transaction amount to the totals a second time at end of file, and never writes the last account total.
- `CBTRN03C` stops at the first record outside the DATEPARM range, without any totals.
- `CBTRN02C` sets reason 109 when an account rewrite fails but still writes the transaction.
