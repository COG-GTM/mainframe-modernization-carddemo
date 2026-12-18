"""Seed a store the way the CardDemo installation JCL does, from the repo's own synthetic
sample files (app/data/ASCII, read in place and never modified).

TRANSACT starts empty and is filled by running POSTTRAN over dailytran.txt, as the JCL
pipeline does (ruling D-SEED-01). USRSEC gets sign-on users only when their passwords are
supplied through the environment, so no credential lives in the repository and an
unconfigured deployment has nobody who can sign on (fail closed).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from .batch import PostTran
from .copybooks import USRSEC, datasets
from .store import DocumentStore

DATA_DIR = Path(__file__).resolve().parents[3] / "app" / "data" / "ASCII"
FILES = [
    ("ACCTDAT", "acctdata.txt"),
    ("CARDDAT", "carddata.txt"),
    ("CUSTDAT", "custdata.txt"),
    ("CCXREF", "cardxref.txt"),
    ("DISCGRP", "discgrp.txt"),
    ("TCATBALF", "tcatbal.txt"),
    ("TRANCATG", "trancatg.txt"),
    ("TRANTYPE", "trantype.txt"),
]
SEED_USERS = [  # (env var holding the password, user id, type, first name, last name)
    ("CARDDEMO_SEED_ADMIN_PASSWORD", "TEST-ADM", "A", "TEST", "ADMIN"),
    ("CARDDEMO_SEED_USER_PASSWORD", "TEST-USR", "U", "TEST", "USER"),
]


def read_records(path: Path, length: int) -> list[str]:
    return [line.ljust(length)[:length] for line in path.read_text().splitlines() if line]


def seed(store: DocumentStore, now: datetime, env=os.environ, data_dir: Path = DATA_DIR) -> dict:
    ds = datasets()
    loaded = {}
    for dd, name in FILES:
        d = ds[dd]
        records = read_records(data_dir / name, d.layout.length)
        for raw in records:
            key = raw[d.key_off : d.key_off + d.key_len]
            store.insert(d.collection, key, d.to_doc(d.layout.wrap(raw)))
        loaded[dd] = len(records)
    daily = read_records(data_dir / "dailytran.txt", 350)
    posted = PostTran(store, now).run(daily)
    users = []
    for var, uid, utype, fname, lname in SEED_USERS:
        password = env.get(var, "")
        if not password:
            continue
        rec = USRSEC.wrap()
        rec["SEC-USR-ID"], rec["SEC-USR-TYPE"] = uid, utype
        rec["SEC-USR-FNAME"], rec["SEC-USR-LNAME"] = fname, lname
        rec["SEC-USR-PWD"] = password.upper()[:8]  # COSGN00C upper-cases what is typed
        store.insert(ds["USRSEC"].collection, uid, ds["USRSEC"].to_doc(rec))
        users.append(uid)
    return {
        "loaded": loaded,
        "posttran": {
            "rc": posted.rc,
            "posted": len(posted.transactions),
            "rejected": len(posted.rejects),
        },
        "users": users,
    }
