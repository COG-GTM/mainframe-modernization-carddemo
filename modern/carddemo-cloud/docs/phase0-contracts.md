# CardDemo cloud: Phase 0 contracts and rulings

The COBOL under `app/` is the specification and the system of record. Nothing in `app/` is
modified, nothing writes back to z/OS, and every write in the cloud service lands in a
copy-on-write shadow overlay (D-API-02). This document pins the data contracts the port is
built on and records every place where sources disagree or where the port deliberately differs.

**Authority order** for every ruling: (1) copybook, (2) program source, (3) documentation
(README, CSD comments, data files). A ruling ID (`D-xxx-nn`) is cited in the code that
implements it.

## 1. Inventory

### 1.1 Online (CICS) programs, from `app/csd/CARDDEMO.CSD`

| Tran | Program | BMS map | Files (commands) | Port | Parity test |
|---|---|---|---|---|---|
| CC00 | COSGN00C | COSGN0A | USRSEC (READ) | `online/cosgn00c.py` | `test_parity_users.py` |
| CM00 | COMEN01C | COMEN1A | none | `online/comen01c.py`, `menus.py` | `test_parity_users.py` |
| CA00 | COADM01C | COADM1A | none | `online/coadm01c.py`, `menus.py` | `test_parity_users.py` |
| CU00 | COUSR00C | COUSR0A | USRSEC (STARTBR/READNEXT/READPREV) | `online/lists.py` | `test_parity_users.py` |
| CU01 | COUSR01C | COUSR1A | USRSEC (WRITE) | `online/users.py` | `test_parity_users.py` |
| CU02 | COUSR02C | COUSR2A | USRSEC (READ UPDATE/REWRITE) | `online/users.py` | `test_parity_users.py` |
| CU03 | COUSR03C | COUSR3A | USRSEC (READ UPDATE/DELETE) | `online/users.py` | `test_parity_users.py` |
| CT00 | COTRN00C | COTRN0A | TRANSACT (browse) | `online/lists.py` | `test_parity_transactions.py` |
| CT01 | COTRN01C | COTRN1A | TRANSACT (READ) | `online/transactions.py` | `test_parity_transactions.py` |
| CT02 | COTRN02C | COTRN2A | CXACAIX, CCXREF (READ), TRANSACT (browse, WRITE) | `online/transactions.py` | `test_parity_transactions.py` |
| CB00 | COBIL00C | COBIL0A | CXACAIX (READ), ACCTDAT (READ UPDATE/REWRITE), TRANSACT (browse, WRITE) | `online/transactions.py` | `test_parity_transactions.py` |
| CR00 | CORPT00C | CORPT0A | TDQ JOBS (WRITEQ TD of the TRANREPT job) | `online/reports.py` | `test_parity_transactions.py` |
| CAVW | COACTVWC | CACTVWA | CXACAIX, ACCTDAT, CUSTDAT (READ) | `online/accounts.py` | `test_parity_accounts.py` |
| CAUP | COACTUPC | CACTUPA | CXACAIX, ACCTDAT, CUSTDAT (READ, READ UPDATE, REWRITE, SYNCPOINT ROLLBACK) | `online/accounts.py` | `test_parity_account_update.py` |
| CCLI | COCRDLIC | CCRDLIA | CARDDAT (browse) | `online/cards.py` | `test_parity_cards.py` |
| CCDL | COCRDSLC | CCRDSLA | CARDDAT, CARDAIX (READ) | `online/cards.py` | `test_parity_cards.py` |
| CCUP | COCRDUPC | CCRDUPA | CARDDAT (READ, READ UPDATE, REWRITE) | `online/cards.py` | `test_parity_cards.py` |
| CDV1 | COCRDSEC | none | not in `app/cbl` | not ported (D-CPY-01) | none |

`CSUTLDTC` (callable date validation over CEEDAYS) is ported in `carddemo/dates.py`; the
oracle stubs CEEDAYS with the same result codes on both sides.

### 1.2 Batch programs and JCL steps

| JCL | Steps (`EXEC`) | Program role | In scope |
|---|---|---|---|
| POSTTRAN.jcl | STEP15 PGM=CBTRN02C | Post daily transactions: validate, write TRANSACT/DALYREJS, accumulate TCATBALF and ACCTDAT | **Ported** (`batch.PostTran`), parity `test_parity_batch.py` |
| INTCALC.jcl | STEP15 PGM=CBACT04C PARM='2022071800' | Monthly interest from TCATBALF x DISCGRP into TRANSACT and ACCTDAT | **Ported** (`batch.IntCalc`), parity `test_parity_batch.py` |
| TRANREPT.jcl | REPROC, SORT, STEP10R PGM=CBTRN03C | Transaction detail report (print) | Not ported: report output; CORPT00C submission is ported |
| CREASTMT.JCL | IDCAMS, SORT, IEFBR14, STEP040 PGM=CBSTM03A (calls CBSTM03B) | Statements (text/HTML) | Not ported: print output |
| READACCT / READCARD / READCUST / READXREF | PGM=CBACT01C / CBACT02C / CBCUS01C / CBACT03C | Sequential dump utilities | Not ported: diagnostic dumps; `/api/v1` reads replace them |
| ACCTFILE, CARDFILE, CUSTFILE, XREFFILE, TRANFILE, TRANIDX, DISCGRP, TCATBALF, TRANCATG, TRANTYPE, DUSRSECJ, DEFCUST, DEFGDGB, DALYREJS, REPTFILE | IDCAMS DEFINE/REPRO, IEBGENER, IEFBR14 | VSAM cluster/AIX definition and load | Replaced by `carddemo/seed.py` (D-SEED-01) |
| COMBTRAN, TRANBKP, PRTCATBL | SORT, REPROC, IDCAMS | Backups, merges, category print | Not ported |
| OPENFIL, CLOSEFIL, CBADMCDJ | SDSF, DFHCSDUP | Region operations / CSD install | Not applicable |

`CBTRN01C` (daily-file validation pass, no JCL in this repo) is not ported: POSTTRAN repeats
every check it makes.

### 1.3 BMS maps

All 17 maps in `app/bms` (`CACTUPA`, `CACTVWA`, `CCRDLIA`, `CCRDSLA`, `CCRDUPA`, `COADM1A`,
`COBIL0A`, `COMEN1A`, `CORPT0A`, `COSGN0A`, `COTRN0A`, `COTRN1A`, `COTRN2A`, `COUSR0A`,
`COUSR1A`, `COUSR2A`, `COUSR3A`) are generated into `carddemo/contracts/bms_maps.json` by
`tools/gen_contracts.py` (positions, lengths, ATTRB, colours, literals, PICIN/PICOUT from
`app/cpy-bms`). `--check` fails when the JSON is stale. The browser renders each map as a
view (D-UI-03).

### 1.4 Copybooks (`app/cpy`) and their users

| Copybook | Content | Used by |
|---|---|---|
| CVACT01Y | ACCOUNT-RECORD | CBACT01C CBACT04C CBSTM03A CBTRN01C CBTRN02C COACTUPC COACTVWC COBIL00C COCRDSLC COCRDUPC COTRN02C |
| CVACT02Y | CARD-RECORD | CBACT02C CBTRN01C COACTVWC COCRDLIC COCRDSLC COCRDUPC |
| CVACT03Y | CARD-XREF-RECORD | CBACT03C CBACT04C CBSTM03A CBTRN01C CBTRN02C CBTRN03C COACTUPC COACTVWC COBIL00C COCRDSLC COCRDUPC COTRN02C |
| CVCUS01Y | CUSTOMER-RECORD | CBCUS01C CBTRN01C COACTUPC COACTVWC COCRDSLC COCRDUPC |
| CVTRA01Y | TRAN-CAT-BAL-RECORD | CBACT04C CBTRN02C |
| CVTRA02Y | DIS-GROUP-RECORD | CBACT04C |
| CVTRA03Y | TRAN-TYPE-RECORD | CBTRN03C |
| CVTRA04Y | TRAN-CAT-RECORD | CBTRN03C |
| CVTRA05Y | TRAN-RECORD | CBACT04C CBTRN01C CBTRN02C CBTRN03C COBIL00C CORPT00C COTRN00C COTRN01C COTRN02C |
| CVTRA06Y | DALYTRAN-RECORD | CBTRN01C CBTRN02C |
| CVTRA07Y | report lines | CBTRN03C |
| CSUSR01Y | SEC-USER-DATA | COSGN00C COUSR00-03C, menus, card/account programs |
| COCOM01Y | CARDDEMO-COMMAREA | all 17 online programs |
| CVCRD01Y | card/account work areas | COACTUPC COACTVWC COCRDLIC COCRDSLC COCRDUPC |
| COTTL01Y, CSDAT01Y, CSMSG01Y | titles, date/time, common messages | all 17 online programs |
| CSMSG02Y | abend message area | COACTUPC COACTVWC COCRDLIC COCRDSLC COCRDUPC |
| COMEN02Y, COADM02Y | menu option tables | COMEN01C, COADM01C |
| CSLKPCDY | 88-level lookup lists (area codes, states, state+ZIP) | COACTUPC (extracted to `contracts/lookups.json`) |
| CSSETATY, CSUTLDPY | attribute setting, date-edit paragraphs | COACTUPC |
| CUSTREC, COSTM01 | statement layouts | CBSTM03A |
| CSSTRPFY | PF-key store paragraph | COACTUPC COACTVWC COCRDLIC COCRDSLC COCRDUPC |
| CSUTLDWY | date-edit work areas | COACTUPC |
| UNUSED1Y | unused | none |

### 1.5 Files: readers and writers

| File / DD | Collection | Read by | Written by |
|---|---|---|---|
| ACCTDAT / ACCTFILE | accounts | COACTVWC COACTUPC COBIL00C CBTRN02C CBACT04C | COACTUPC (REWRITE), COBIL00C (REWRITE), CBTRN02C, CBACT04C (REWRITE) |
| CUSTDAT | customers | COACTVWC COACTUPC | COACTUPC (REWRITE) |
| CARDDAT / CARDAIX | cards | COCRDLIC COCRDSLC COCRDUPC | COCRDUPC (REWRITE) |
| CCXREF / CXACAIX | card_xref | COACTVWC COACTUPC COBIL00C COTRN02C CBTRN02C CBACT04C | none |
| TRANSACT / TRANFILE | transactions | COTRN00C COTRN01C COTRN02C COBIL00C | COTRN02C COBIL00C (WRITE), CBTRN02C CBACT04C (WRITE) |
| USRSEC | users | COSGN00C COUSR00C COUSR02C COUSR03C | COUSR01C (WRITE) COUSR02C (REWRITE) COUSR03C (DELETE) |
| TCATBALF | tran_cat_balances | CBTRN02C CBACT04C | CBTRN02C (WRITE/REWRITE) |
| DISCGRP | disclosure_groups | CBACT04C | none |
| DALYTRAN (sequential) | request body / `dailytran.txt` | CBTRN02C | none |
| DALYREJS (sequential) | returned in the batch response | none | CBTRN02C |
| TRANTYPE, TRANCATG | tran_types, tran_categories | CBTRN03C | none |

No DB2 tables are used by these programs; every file is VSAM KSDS/ESDS or sequential.
`README` mentions no CDC/streaming path, so the seed loads the repo's own sample files.

## 2. Record layouts and cloud representation

Every layout is transcribed in `carddemo/copybooks.py` and **re-parsed from the unmodified
copybook by `tests/test_contracts.py`** (names, order, class, length, scale, record length).

General rules:

- **Numbers.** All numeric fields in these copybooks are zoned `DISPLAY` (no `COMP` or
  `COMP-3` appears in them). `PIC S9(n)V99` / `9(n)V99` become `decimal.Decimal` with the PIC's
  scale and serialize as JSON **strings** (`"1288.10"`); integers without a `V` become JSON
  integers. Floats are never used (the store, the API and the UI only see strings).
- **Fixed width.** `X(n)` is trimmed of trailing spaces on read and padded on write
  (`from_doc`). Leading spaces are kept.
- **Lossless round-trip (D-STO-01).** Bytes the canonical form cannot carry (non-digits in a
  `PIC 9` field, non-blank FILLER) are kept verbatim under `_raw`, so a document re-encodes to
  the exact record. Clean data never produces `_raw`.
- **Keys.** Documents are keyed by the full VSAM key bytes, including every part of a
  compound key; browse order follows the region's collation (EBCDIC for the service, ASCII in
  the GnuCOBOL oracle, as each platform orders keys).

#### ACCOUNT-RECORD (CVACT01Y)

Record length 300. Key ACCT-ID (offset 0, length 11). Collection `accounts`, FILE/DD ACCTDAT.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| ACCT-ID | 9(11) | 0 | 11 | `acct_id` | integer |
| ACCT-ACTIVE-STATUS | X(1) | 11 | 1 | `acct_active_status` | string, trailing spaces trimmed |
| ACCT-CURR-BAL | S9(10)V9(2) | 12 | 12 | `acct_curr_bal` | Decimal as JSON string, scale 2 |
| ACCT-CREDIT-LIMIT | S9(10)V9(2) | 24 | 12 | `acct_credit_limit` | Decimal as JSON string, scale 2 |
| ACCT-CASH-CREDIT-LIMIT | S9(10)V9(2) | 36 | 12 | `acct_cash_credit_limit` | Decimal as JSON string, scale 2 |
| ACCT-OPEN-DATE | X(10) | 48 | 10 | `acct_open_date` | string, trailing spaces trimmed |
| ACCT-EXPIRAION-DATE | X(10) | 58 | 10 | `acct_expiraion_date` | string, trailing spaces trimmed |
| ACCT-REISSUE-DATE | X(10) | 68 | 10 | `acct_reissue_date` | string, trailing spaces trimmed |
| ACCT-CURR-CYC-CREDIT | S9(10)V9(2) | 78 | 12 | `acct_curr_cyc_credit` | Decimal as JSON string, scale 2 |
| ACCT-CURR-CYC-DEBIT | S9(10)V9(2) | 90 | 12 | `acct_curr_cyc_debit` | Decimal as JSON string, scale 2 |
| ACCT-ADDR-ZIP | X(10) | 102 | 10 | `acct_addr_zip` | string, trailing spaces trimmed |
| ACCT-GROUP-ID | X(10) | 112 | 10 | `acct_group_id` | string, trailing spaces trimmed |

#### CARD-RECORD (CVACT02Y)

Record length 150. Key CARD-NUM (0, 16); alternate index CARD-ACCT-ID (16, 11, duplicates) = CARDAIX. Collection `cards`.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| CARD-NUM | X(16) | 0 | 16 | `card_num` | string, trailing spaces trimmed |
| CARD-ACCT-ID | 9(11) | 16 | 11 | `card_acct_id` | integer |
| CARD-CVV-CD | 9(3) | 27 | 3 | `card_cvv_cd` | integer |
| CARD-EMBOSSED-NAME | X(50) | 30 | 50 | `card_embossed_name` | string, trailing spaces trimmed |
| CARD-EXPIRAION-DATE | X(10) | 80 | 10 | `card_expiraion_date` | string, trailing spaces trimmed |
| CARD-ACTIVE-STATUS | X(1) | 90 | 1 | `card_active_status` | string, trailing spaces trimmed |

#### CARD-XREF-RECORD (CVACT03Y)

Record length 50. Key XREF-CARD-NUM (0, 16); alternate index XREF-ACCT-ID (25, 11) = CXACAIX. Collection `card_xref`.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| XREF-CARD-NUM | X(16) | 0 | 16 | `xref_card_num` | string, trailing spaces trimmed |
| XREF-CUST-ID | 9(9) | 16 | 9 | `xref_cust_id` | integer |
| XREF-ACCT-ID | 9(11) | 25 | 11 | `xref_acct_id` | integer |

#### CUSTOMER-RECORD (CVCUS01Y)

Record length 500. Key CUST-ID (0, 9). Collection `customers`, CUSTDAT.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| CUST-ID | 9(9) | 0 | 9 | `cust_id` | integer |
| CUST-FIRST-NAME | X(25) | 9 | 25 | `cust_first_name` | string, trailing spaces trimmed |
| CUST-MIDDLE-NAME | X(25) | 34 | 25 | `cust_middle_name` | string, trailing spaces trimmed |
| CUST-LAST-NAME | X(25) | 59 | 25 | `cust_last_name` | string, trailing spaces trimmed |
| CUST-ADDR-LINE-1 | X(50) | 84 | 50 | `cust_addr_line_1` | string, trailing spaces trimmed |
| CUST-ADDR-LINE-2 | X(50) | 134 | 50 | `cust_addr_line_2` | string, trailing spaces trimmed |
| CUST-ADDR-LINE-3 | X(50) | 184 | 50 | `cust_addr_line_3` | string, trailing spaces trimmed |
| CUST-ADDR-STATE-CD | X(2) | 234 | 2 | `cust_addr_state_cd` | string, trailing spaces trimmed |
| CUST-ADDR-COUNTRY-CD | X(3) | 236 | 3 | `cust_addr_country_cd` | string, trailing spaces trimmed |
| CUST-ADDR-ZIP | X(10) | 239 | 10 | `cust_addr_zip` | string, trailing spaces trimmed |
| CUST-PHONE-NUM-1 | X(15) | 249 | 15 | `cust_phone_num_1` | string, trailing spaces trimmed |
| CUST-PHONE-NUM-2 | X(15) | 264 | 15 | `cust_phone_num_2` | string, trailing spaces trimmed |
| CUST-SSN | 9(9) | 279 | 9 | `cust_ssn` | integer |
| CUST-GOVT-ISSUED-ID | X(20) | 288 | 20 | `cust_govt_issued_id` | string, trailing spaces trimmed |
| CUST-DOB-YYYY-MM-DD | X(10) | 308 | 10 | `cust_dob_yyyy_mm_dd` | string, trailing spaces trimmed |
| CUST-EFT-ACCOUNT-ID | X(10) | 318 | 10 | `cust_eft_account_id` | string, trailing spaces trimmed |
| CUST-PRI-CARD-HOLDER-IND | X(1) | 328 | 1 | `cust_pri_card_holder_ind` | string, trailing spaces trimmed |
| CUST-FICO-CREDIT-SCORE | 9(3) | 329 | 3 | `cust_fico_credit_score` | integer |

#### TRAN-CAT-BAL-RECORD (CVTRA01Y)

Record length 50. **Compound key** TRAN-CAT-KEY = TRANCAT-ACCT-ID + TRANCAT-TYPE-CD + TRANCAT-CD (0, 17). Collection `tran_cat_balances`, TCATBALF.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| TRANCAT-ACCT-ID | 9(11) | 0 | 11 | `trancat_acct_id` | integer |
| TRANCAT-TYPE-CD | X(2) | 11 | 2 | `trancat_type_cd` | string, trailing spaces trimmed |
| TRANCAT-CD | 9(4) | 13 | 4 | `trancat_cd` | integer |
| TRAN-CAT-BAL | S9(9)V9(2) | 17 | 11 | `tran_cat_bal` | Decimal as JSON string, scale 2 |

#### DIS-GROUP-RECORD (CVTRA02Y)

Record length 50. **Compound key** DIS-GROUP-KEY = DIS-ACCT-GROUP-ID + DIS-TRAN-TYPE-CD + DIS-TRAN-CAT-CD (0, 16). Collection `disclosure_groups`, DISCGRP.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| DIS-ACCT-GROUP-ID | X(10) | 0 | 10 | `dis_acct_group_id` | string, trailing spaces trimmed |
| DIS-TRAN-TYPE-CD | X(2) | 10 | 2 | `dis_tran_type_cd` | string, trailing spaces trimmed |
| DIS-TRAN-CAT-CD | 9(4) | 12 | 4 | `dis_tran_cat_cd` | integer |
| DIS-INT-RATE | S9(4)V9(2) | 16 | 6 | `dis_int_rate` | Decimal as JSON string, scale 2 |

#### TRAN-TYPE-RECORD (CVTRA03Y)

Record length 60. Key TRAN-TYPE (0, 2). Collection `tran_types`.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| TRAN-TYPE | X(2) | 0 | 2 | `tran_type` | string, trailing spaces trimmed |
| TRAN-TYPE-DESC | X(50) | 2 | 50 | `tran_type_desc` | string, trailing spaces trimmed |

#### TRAN-CAT-RECORD (CVTRA04Y)

Record length 60. **Compound key** TRAN-TYPE-CD + TRAN-CAT-CD (0, 6). Collection `tran_categories`.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| TRAN-TYPE-CD | X(2) | 0 | 2 | `tran_type_cd` | string, trailing spaces trimmed |
| TRAN-CAT-CD | 9(4) | 2 | 4 | `tran_cat_cd` | integer |
| TRAN-CAT-TYPE-DESC | X(50) | 6 | 50 | `tran_cat_type_desc` | string, trailing spaces trimmed |

#### TRAN-RECORD (CVTRA05Y)

Record length 350. Key TRAN-ID (0, 16). Collection `transactions`, TRANSACT / TRANFILE.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| TRAN-ID | X(16) | 0 | 16 | `tran_id` | string, trailing spaces trimmed |
| TRAN-TYPE-CD | X(2) | 16 | 2 | `tran_type_cd` | string, trailing spaces trimmed |
| TRAN-CAT-CD | 9(4) | 18 | 4 | `tran_cat_cd` | integer |
| TRAN-SOURCE | X(10) | 22 | 10 | `tran_source` | string, trailing spaces trimmed |
| TRAN-DESC | X(100) | 32 | 100 | `tran_desc` | string, trailing spaces trimmed |
| TRAN-AMT | S9(9)V9(2) | 132 | 11 | `tran_amt` | Decimal as JSON string, scale 2 |
| TRAN-MERCHANT-ID | 9(9) | 143 | 9 | `tran_merchant_id` | integer |
| TRAN-MERCHANT-NAME | X(50) | 152 | 50 | `tran_merchant_name` | string, trailing spaces trimmed |
| TRAN-MERCHANT-CITY | X(50) | 202 | 50 | `tran_merchant_city` | string, trailing spaces trimmed |
| TRAN-MERCHANT-ZIP | X(10) | 252 | 10 | `tran_merchant_zip` | string, trailing spaces trimmed |
| TRAN-CARD-NUM | X(16) | 262 | 16 | `tran_card_num` | string, trailing spaces trimmed |
| TRAN-ORIG-TS | X(26) | 278 | 26 | `tran_orig_ts` | string, trailing spaces trimmed |
| TRAN-PROC-TS | X(26) | 304 | 26 | `tran_proc_ts` | string, trailing spaces trimmed |

#### DALYTRAN-RECORD (CVTRA06Y)

Record length 350. Sequential POSTTRAN input, no key; DALYTRAN-ID is the idempotency key (D-BAT-01).

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| DALYTRAN-ID | X(16) | 0 | 16 | `dalytran_id` | string, trailing spaces trimmed |
| DALYTRAN-TYPE-CD | X(2) | 16 | 2 | `dalytran_type_cd` | string, trailing spaces trimmed |
| DALYTRAN-CAT-CD | 9(4) | 18 | 4 | `dalytran_cat_cd` | integer |
| DALYTRAN-SOURCE | X(10) | 22 | 10 | `dalytran_source` | string, trailing spaces trimmed |
| DALYTRAN-DESC | X(100) | 32 | 100 | `dalytran_desc` | string, trailing spaces trimmed |
| DALYTRAN-AMT | S9(9)V9(2) | 132 | 11 | `dalytran_amt` | Decimal as JSON string, scale 2 |
| DALYTRAN-MERCHANT-ID | 9(9) | 143 | 9 | `dalytran_merchant_id` | integer |
| DALYTRAN-MERCHANT-NAME | X(50) | 152 | 50 | `dalytran_merchant_name` | string, trailing spaces trimmed |
| DALYTRAN-MERCHANT-CITY | X(50) | 202 | 50 | `dalytran_merchant_city` | string, trailing spaces trimmed |
| DALYTRAN-MERCHANT-ZIP | X(10) | 252 | 10 | `dalytran_merchant_zip` | string, trailing spaces trimmed |
| DALYTRAN-CARD-NUM | X(16) | 262 | 16 | `dalytran_card_num` | string, trailing spaces trimmed |
| DALYTRAN-ORIG-TS | X(26) | 278 | 26 | `dalytran_orig_ts` | string, trailing spaces trimmed |
| DALYTRAN-PROC-TS | X(26) | 304 | 26 | `dalytran_proc_ts` | string, trailing spaces trimmed |

#### SEC-USER-DATA (CSUSR01Y)

Record length 80. Key SEC-USR-ID (0, 8). Collection `users`, USRSEC.

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| SEC-USR-ID | X(8) | 0 | 8 | `sec_usr_id` | string, trailing spaces trimmed |
| SEC-USR-FNAME | X(20) | 8 | 20 | `sec_usr_fname` | string, trailing spaces trimmed |
| SEC-USR-LNAME | X(20) | 28 | 20 | `sec_usr_lname` | string, trailing spaces trimmed |
| SEC-USR-PWD | X(8) | 48 | 8 | `sec_usr_pwd` | string, trailing spaces trimmed |
| SEC-USR-TYPE | X(1) | 56 | 1 | `sec_usr_type` | string, trailing spaces trimmed |
| SEC-USR-FILLER | X(23) | 57 | 23 | `sec_usr_filler` | string, trailing spaces trimmed |

#### CARDDEMO-COMMAREA (COCOM01Y)

Record length 160. CARDDEMO-COMMAREA (COCOM01Y): held server-side per terminal session, never sent to the browser (D-API-03).

| Field | PIC | Offset | Length | Document field | Cloud type |
|---|---|---|---|---|---|
| CDEMO-FROM-TRANID | X(4) | 0 | 4 | `cdemo_from_tranid` | string, trailing spaces trimmed |
| CDEMO-FROM-PROGRAM | X(8) | 4 | 8 | `cdemo_from_program` | string, trailing spaces trimmed |
| CDEMO-TO-TRANID | X(4) | 12 | 4 | `cdemo_to_tranid` | string, trailing spaces trimmed |
| CDEMO-TO-PROGRAM | X(8) | 16 | 8 | `cdemo_to_program` | string, trailing spaces trimmed |
| CDEMO-USER-ID | X(8) | 24 | 8 | `cdemo_user_id` | string, trailing spaces trimmed |
| CDEMO-USER-TYPE | X(1) | 32 | 1 | `cdemo_user_type` | string, trailing spaces trimmed |
| CDEMO-PGM-CONTEXT | 9(1) | 33 | 1 | `cdemo_pgm_context` | integer |
| CDEMO-CUST-ID | 9(9) | 34 | 9 | `cdemo_cust_id` | integer |
| CDEMO-CUST-FNAME | X(25) | 43 | 25 | `cdemo_cust_fname` | string, trailing spaces trimmed |
| CDEMO-CUST-MNAME | X(25) | 68 | 25 | `cdemo_cust_mname` | string, trailing spaces trimmed |
| CDEMO-CUST-LNAME | X(25) | 93 | 25 | `cdemo_cust_lname` | string, trailing spaces trimmed |
| CDEMO-ACCT-ID | 9(11) | 118 | 11 | `cdemo_acct_id` | integer |
| CDEMO-ACCT-STATUS | X(1) | 129 | 1 | `cdemo_acct_status` | string, trailing spaces trimmed |
| CDEMO-CARD-NUM | 9(16) | 130 | 16 | `cdemo_card_num` | integer |
| CDEMO-LAST-MAP | X(7) | 146 | 7 | `cdemo_last_map` | string, trailing spaces trimmed |
| CDEMO-LAST-MAPSET | X(7) | 153 | 7 | `cdemo_last_mapset` | string, trailing spaces trimmed |


### 2.1 Arithmetic and rounding (from the source, not assumed)

No program in `app/cbl` uses `ROUNDED` (`grep ROUNDED app/cbl` is empty), so every
`COMPUTE`/`ADD` truncates toward zero to the receiving field's scale and drops high-order
digits that do not fit (the receiving PIC, not the expression). `carddemo.cobol.fit()`
implements this and the GnuCOBOL experiments in the parity suite confirm it.

| Site | Statement | Receiving field | Rule in the port |
|---|---|---|---|
| CBACT04C 1300-COMPUTE-INTEREST | `COMPUTE WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200` | `S9(09)V99` | product and quotient exact, then `ROUND_DOWN` to 2 places and fit to 9 integer digits |
| CBACT04C 1050-UPDATE-ACCOUNT | `ADD WS-TOTAL-INT TO ACCT-CURR-BAL` | `S9(10)V99` | atomic store increment with `digits=(12, 2)` |
| CBACT04C 1400-COMPUTE-FEES | empty paragraph | none | no fees computed (preserved) |
| CBTRN02C 1500-B-LOOKUP-ACCT | `COMPUTE WS-TEMP-BAL = ACCT-CURR-CYC-CREDIT - ACCT-CURR-CYC-DEBIT + DALYTRAN-AMT` | `S9(09)V99` | fit to the narrower temporary before the limit test |
| CBTRN02C 2700/2800 | `ADD DALYTRAN-AMT TO TRAN-CAT-BAL / ACCT-CURR-BAL / ACCT-CURR-CYC-CREDIT or -DEBIT` | `S9(09)V99` / `S9(10)V99` | atomic increment, fit to the PIC |
| COBIL00C | `COMPUTE ACCT-CURR-BAL = ACCT-CURR-BAL - TRAN-AMT` | `S9(10)V99` | exact subtraction, fit |
| COTRN02C | `COMPUTE WS-TRAN-AMT-N = FUNCTION NUMVAL-C(TRNAMTI)` | `S9(9)V99` | NUMVAL-C then truncate/fit (randomised parity in `test_numval_gnucobol.py`) |
| COACTUPC 1100-RECEIVE-MAP | `COMPUTE ACUP-NEW-...-N = FUNCTION NUMVAL-C(...)` | `S9(10)V99` | same |

A seeded regression that swaps `ROUND_DOWN` for `ROUND_HALF_UP` in 1300-COMPUTE-INTEREST makes
the batch parity gate fail on both the interest transaction amount and the account balance
(`test_seeded_rounding_regression_fails_the_gate`).

### 2.2 Level-88 conditions as enums

| Copybook / program | 88-level | Literal | Port |
|---|---|---|---|
| COCOM01Y | CDEMO-USRTYP-ADMIN / -USER | `'A'` / `'U'` | `SEC-USR-TYPE` and `CDEMO-USER-TYPE` keep the literal code; admin menu gate compares `'A'`/`'U'` |
| COCOM01Y | CDEMO-PGM-ENTER / -REENTER | `0` / `1` | `CDEMO-PGM-CONTEXT` integer |
| CVACT01Y / CVACT02Y (program checks) | active status | `'Y'` / `'N'` | string codes, validated as the programs do |
| CSLKPCDY | VALID-PHONE-AREA-CODE (490), VALID-GENERAL-PURP-CODE (410), VALID-EASY-RECOG-AREA-CODE (80), VALID-US-STATE-CODE (56), VALID-US-STATE-ZIP-CD2-COMBO (240) | literal lists | `contracts/lookups.json`, generated from the copybook |
| CBTRN02C | validation fail reasons | 100 invalid card, 101 account not found, 102 over limit, 103 expired | reject records carry the same 4-digit code and description |

## 3. Discrepancy and ruling register

| ID | Sources in conflict / decision | Authority | Ruling |
|---|---|---|---|
| D-CPY-01 | CSD defines CDV1 -> COCRDSEC; no COCRDSEC source exists in `app/cbl` | program source | Not ported; no menu option reaches it. |
| D-CPY-02 | Copybooks spell `ACCT-EXPIRAION-DATE` / `CARD-EXPIRAION-DATE` | copybook | Kept verbatim (document field `acct_expiraion_date`); the API exposes `expiration_date`. |
| D-CPY-03 | CBACT04C declares `ALTERNATE RECORD KEY IS FD-XREF-ACCT-ID` without `DUPLICATES`; CBTRN02C opens the same file by card number only | program source | Modern CXACAIX is non-unique and returns the first card of the account in key order; CBACT04C parity fixtures carry one xref per account because GnuCOBOL enforces the declaration; CBTRN02C fixtures load without the alternate key. |
| D-STO-01 | Sample data has bytes a canonical document cannot express | copybook | Keep them verbatim under `_raw` so records round-trip exactly. |
| D-ONL-01 | COCRDxxC test FROM-PROGRAM/REENTER before copying DFHCOMMAREA | program source | Preserved: only EIBCALEN = 0 resets the COMMAREA. |
| D-ONL-02 | Programs read their COMMAREA extension past EIBCALEN | program source | Bytes past EIBCALEN read as LOW-VALUES. |
| D-ACU-01 | COACTUPC's ACCT-UPDATE-RECORD has no ACCT-ADDR-ZIP, so group id lands in the zip columns | program source over copybook intent | Preserved (callers see what CICS writes); flagged for the business. |
| D-ACU-02 | 9700-CHECK-CHANGE-IN-REC `GO TO`s out of a PERFORMed range | program source (Enterprise COBOL semantics) | Port returns to 2000-DECIDE-ACTION as Enterprise COBOL does. |
| D-ACU-03 | DID-NOT-FIND flags can never be true after 9300/9400 | program source | Preserved: the customer read always runs. |
| D-CRD-01 | COCRDUPC never fills CCUP-NEW-CVV-CD | program source | Preserved: spaces reach CARD-CVV-CD (stored under `_raw`). |
| D-BAT-01 | CBTRN02C restart is positional; a duplicate DALYTRAN-ID posts balances then abends on the TRANSACT write | deliberate deviation | Durable claim per DALYTRAN-ID (INTCALC: per PARM + account) **before** any write; duplicates are refused and reported, never re-applied. Covered by `test_duplicate_daily_id_deviation`. |
| D-BAT-02 | Batch read-modify-write was safe single-threaded only | deliberate deviation | Accumulation is an atomic store increment (memory: one lock; SQLite: `BEGIN IMMEDIATE`). A concurrency test fails when it is reverted. |
| D-BAT-03 | A failure after some writes leaves an unreported partial | deliberate deviation | Claim released only when nothing was written; otherwise kept and returned in `partial` for manual reconciliation. |
| D-BAT-04 | 2800-UPDATE-ACCOUNT-REC INVALID KEY sets reason 109 that nothing reads | program source | Preserved: the transaction is still written. |
| D-BAT-05 | CBACT04C updates an account only when the account number changes, so the last account's interest is written but never added | program source | Preserved; its claim is reported as a partial so the gap is visible. |
| D-BAT-06 | CBTRN02C checks 102 (over limit) then 103 (expired); a later check overwrites the reason | program source | Preserved: an over-limit, expired transaction is rejected with 103. |
| D-SEED-01 | IDCAMS REPRO loads the VSAM files; TRANSACT starts empty in the sample | documentation (JCL) | Seed loads `app/data/ASCII` in place and fills TRANSACT by running POSTTRAN over `dailytran.txt`; sign-on users come only from environment variables. |
| D-API-01 | REST needs a response envelope; the programs only paint screens | program source for text | `{return_code, message, record_count, more_data, page, records}`: 00 found, 04 not found/empty, 08 input rejected, 12 file error. `message` is the program's own ERRMSG/INFOMSG text. HTTP 200/404/422/502; lists answer 200 for 04. |
| D-API-02 | Writes must not reach the system of record before cutover | migration constraint | All writes (online and batch) land in a copy-on-write overlay; `/api/v1/shadow/changes` lists what would have changed. |
| D-API-03 | Pseudo-conversational state lives in the COMMAREA | program source | Kept server-side per session (HttpOnly, SameSite=Strict cookie); the browser only sends an AID and modified fields of the current map. Nothing but COSGN00C runs before a successful sign-on. |
| D-API-04 | Inquiry endpoints run the real ported programs (menu entry, ENTER, PF8 per page) as user `RESTAPI` | program source | Paging and messages are therefore the program's. Asking for a page past the end returns the program's "You are already at the bottom of the page..." with the last page number and no rows (rc 04). |
| D-API-05 | `more_data` is the program's NEXT-PAGE flag | program source | COTRN00C/COUSR00C set it from a look-ahead READNEXT after a full page; COCRDLIC sets it when the READNEXT after its 7th row succeeds. `more_data` therefore never promises an empty page. No page cap is lifted. |
| D-UI-01 | 3270 lets PF7/PF8 be pressed at either end and answers with a message | UX deviation | The browser disables Backward on page 1 and Forward when the program's flag says no more data. The COBOL message is still returned if the key is sent. |
| D-UI-02 | Programs put success text in ERRMSG with `DFHGREEN` | program source | Green ERRMSG is shown as a status (success) message, red/default as an alert. Text unchanged. |
| D-UI-03 | BMS positions are 24x80 | UX deviation | Each map row becomes a row of labelled fields; tables replace repeated rows; PF keys become buttons and the same F-keys on the keyboard. |
| D-SEC-01 | USRSEC stores passwords in plain text (CSUSR01Y `SEC-USR-PWD X(8)`) | copybook | Preserved for parity; **blocker before cutover**: identity provider, hashing and authorization model are not decided here. |

## 4. Parity gate

- **Oracle.** Batch programs (CBTRN02C, CBACT04C) are the unmodified sources compiled with
  GnuCOBOL (`-std=ibm -fsign=EBCDIC`, `-I app/cpy`) and run like JCL steps
  (`parity/oracle/harness/cobol.py`). CICS programs are the unmodified sources too: a
  translator turns each `EXEC CICS ... END-EXEC` into a `CALL 'CICSSIM'` on the same lines and
  `support/cics/cicssim.c` stands in for CICS (file control, BMS map buffers and the
  other commands the programs issue).
  That stand-in, not the COBOL, is the part that is not z/OS.
- **Diff.** `parity/online.py` and `tests/test_parity_batch.py` run both sides over identical
  fixed-width fixtures and compare every map field and attribute, plain text, XCTL target,
  RETURN TRANSID, ABEND code, cursor field (`MOVE -1 TO xxxL`), COMMAREA byte, file record (field by field) and SYSOUT line.
  Any difference fails the test (non-zero pytest exit).
- **Boundaries.** User list 0/9/10/11/19/20/23 rows, transaction list 0/1/9/10/11/20/21, card
  list 0/1/6/7/8/14/15/22 (page sizes 10, 10, 7), each driven PF8 x3, PF7 x3, PF8; every
  POSTTRAN reject code (100-103) plus boundary amounts; INTCALC with and without the
  DEFAULT disclosure group, missing account/xref/default group.
- **Teeth.** `test_seeded_rounding_regression_fails_the_gate` swaps truncation for half-up
  in 1300-COMPUTE-INTEREST and asserts the gate reports the amount and balance diffs.
- **Missing toolchain.** Without `cobc` every parity test is skipped with "parity NOT
  verified"; `tests/test_parity_gate.py` runs the suite with an empty PATH and asserts it
  skips and never passes.
