# CardDemo cloud

CardDemo migrated *alongside* the COBOL in `app/`: a FastAPI service, a document store
(in-memory, SQLite, and a copy-on-write shadow overlay) and a browser UI that replaces the
17 BMS maps. The COBOL stays the specification and system of record; every write lands in
the shadow overlay. Contracts and rulings: [`docs/phase0-contracts.md`](docs/phase0-contracts.md).

## Run

```bash
pip install -e . && pip install pytest ruff mypy httpx
export CARDDEMO_API_TOKEN=...            # unset => /api/v1/* answers 503
export CARDDEMO_SEED_ADMIN_PASSWORD=...  # sign-on user TEST-ADM (admin menu)
export CARDDEMO_SEED_USER_PASSWORD=...   # sign-on user TEST-USR (main menu)
python -m carddemo.api                   # http://127.0.0.1:8000
```

`CARDDEMO_DB=/path/carddemo.db` keeps the base store in SQLite instead of memory. The first boot seeds it;
a file whose seed was interrupted is refused at startup (delete it and restart).

| Route | Program | Auth |
|---|---|---|
| `POST /api/terminal/start`, `POST /api/terminal/input` | every online program, via sign-on | USRSEC sign-on (COSGN00C) |
| `GET /api/v1/accounts/{id}` | COACTVWC | bearer |
| `GET /api/v1/cards?account_id=&card_number=&page=` | COCRDLIC | bearer |
| `GET /api/v1/cards/{card}?account_id=` | COCRDSLC | bearer |
| `GET /api/v1/transactions?start_id=&page=` | COTRN00C | bearer |
| `GET /api/v1/transactions/{id}` | COTRN01C | bearer |
| `GET /api/v1/users?start_id=&page=` | COUSR00C | bearer |
| `POST /api/v1/batch/posttran` | CBTRN02C (shadow) | bearer |
| `POST /api/v1/batch/intcalc` | CBACT04C (shadow) | bearer |
| `GET /api/v1/shadow/changes` | what the shadow run changed | bearer |

## Verify

```bash
ruff format --check . && ruff check . && mypy --explicit-package-bases carddemo parity tools tests
CARDDEMO_REQUIRE_PARITY=1 python -m pytest -q   # fails instead of skipping without GnuCOBOL
python tools/gen_contracts.py --check && python tools/gen_lookups.py --check   # also run by pytest
pip install -e '.[ui]' && playwright install chromium   # for ui_check; axe.min.js from npm axe-core
AXE_JS=/path/to/axe.min.js CARDDEMO_ADMIN_PASSWORD=... CARDDEMO_USER_PASSWORD=... python tools/ui_check.py
```
