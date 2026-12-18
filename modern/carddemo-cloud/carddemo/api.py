"""FastAPI service: the browser terminal, one read-only GET per inquiry program, and the
batch jobs. Every write goes to a copy-on-write shadow overlay (no cutover, ruling D-API-02).

Configuration (environment):
  CARDDEMO_API_TOKEN   bearer token for /api/v1/*; unset => those routes answer 503
  CARDDEMO_DB          SQLite file for the base store (default: in memory)
  CARDDEMO_SEED_ADMIN_PASSWORD / CARDDEMO_SEED_USER_PASSWORD   sign-on users TEST-ADM / TEST-USR
  CARDDEMO_SECURE_COOKIE=1   mark the session cookie Secure (behind HTTPS)
"""

from __future__ import annotations

import hmac
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .batch import IntCalc, PostTran
from .cics import ENDFILE, NORMAL, NOTFND
from .copybooks import DALYTRAN, datasets
from .seed import DATA_DIR, read_records, seed
from .store import Collation, DocumentStore, MemoryStore, OverlayStore, SqliteStore
from .terminal import INPUT_REJECTED, Region, RegionError, ScreenSuperseded, SessionExpired

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
COOKIE = "carddemo_sid"

ACCOUNT_FIELDS = {
    "account_id": "ACCTSID",
    "active_status": "ACSTTUS",
    "open_date": "ADTOPEN",
    "credit_limit": "ACRDLIM",
    "expiration_date": "AEXPDT",
    "cash_credit_limit": "ACSHLIM",
    "reissue_date": "AREISDT",
    "current_balance": "ACURBAL",
    "current_cycle_credit": "ACRCYCR",
    "group_id": "AADDGRP",
    "current_cycle_debit": "ACRCYDB",
    "customer_id": "ACSTNUM",
    "ssn": "ACSTSSN",
    "date_of_birth": "ACSTDOB",
    "fico_score": "ACSTFCO",
    "first_name": "ACSFNAM",
    "middle_name": "ACSMNAM",
    "last_name": "ACSLNAM",
    "address_line_1": "ACSADL1",
    "address_line_2": "ACSADL2",
    "city": "ACSCITY",
    "state": "ACSSTTE",
    "zip": "ACSZIPC",
    "country": "ACSCTRY",
    "phone_1": "ACSPHN1",
    "phone_2": "ACSPHN2",
    "government_id": "ACSGOVT",
    "eft_account_id": "ACSEFTC",
    "primary_card_holder": "ACSPFLG",
}
CARD_FIELDS = {
    "account_id": "ACCTSID",
    "card_number": "CARDSID",
    "embossed_name": "CRDNAME",
    "active_status": "CRDSTCD",
    "expiry_month": "EXPMON",
    "expiry_year": "EXPYEAR",
}
TRAN_FIELDS = {
    "transaction_id": "TRNID",
    "card_number": "CARDNUM",
    "type_code": "TTYPCD",
    "category_code": "TCATCD",
    "source": "TRNSRC",
    "description": "TDESC",
    "amount": "TRNAMT",
    "original_timestamp": "TORIGDT",
    "processed_timestamp": "TPROCDT",
    "merchant_id": "MID",
    "merchant_name": "MNAME",
    "merchant_city": "MCITY",
    "merchant_zip": "MZIP",
}
LISTS = {  # program -> (rows per page, {json name: field name pattern}, key)
    "COCRDLIC": (
        7,
        {"account_id": "ACCTNO{i}", "card_number": "CRDNUM{i}", "active_status": "CRDSTS{i}"},
        "card_number",
    ),
    "COTRN00C": (
        10,
        {
            "transaction_id": "TRNID{i:02d}",
            "date": "TDATE{i:02d}",
            "description": "TDESC{i:02d}",
            "amount": "TAMT{i:03d}",
        },
        "transaction_id",
    ),
    "COUSR00C": (
        10,
        {
            "user_id": "USRID{i:02d}",
            "first_name": "FNAME{i:02d}",
            "last_name": "LNAME{i:02d}",
            "user_type": "UTYPE{i:02d}",
        },
        "user_id",
    ),
}
HTTP_OF = {"00": 200, "04": 404, "08": 422, "12": 502}
MAX_BODY_BYTES = 4 * 1024 * 1024


class TerminalInput(BaseModel):
    aid: str = Field(pattern=r"^(ENTER|CLEAR|PA[1-3]|PF([1-9]|1[0-9]|2[0-4]))$")
    fields: dict[str, Annotated[str, Field(max_length=80)]] = Field(default_factory=dict)
    screen: str | None = Field(default=None, max_length=32)


class PostTranRequest(BaseModel):
    daily_records: list[Annotated[str, Field(max_length=350)]] | None = Field(
        default=None, max_length=10000
    )


class IntCalcRequest(BaseModel):
    parm_date: str = Field(pattern=r"^\d{10}$")


def envelope(program: str, out: dict, records: list[dict], is_list: bool) -> dict:
    """Response envelope: return code, the COBOL's own message, record count, more-data flag
    (rulings D-API-01: 00 found, 04 not found/empty, 08 input rejected, 12 file error)."""
    fields = out["fields"]
    message = fields.get("ERRMSG", "").strip() or fields.get("INFOMSG", "").strip()
    if any(e.resp not in (NORMAL, NOTFND, ENDFILE) for e in out["events"]):
        rc = "12"
    elif message in INPUT_REJECTED:
        rc, records = "08", []
    elif records:
        rc = "00"
    elif out["notfound"] or is_list or any(e.resp == ENDFILE for e in out["events"]):
        rc = "04"
    else:
        rc = "08"
    pager = out["pager"] or {}
    return {
        "program": program,
        "return_code": rc,
        "message": message,
        "record_count": len(records),
        "more_data": bool(pager.get("has_next")),
        "page": pager.get("page"),
        "records": records,
    }


def create_app(
    base: DocumentStore | None = None,
    api_token: str | None = None,
    clock: Callable[[], datetime] = datetime.now,
    env=os.environ,
    seed_data: bool = True,
) -> FastAPI:
    if base is None:
        path = env.get("CARDDEMO_DB")
        base = SqliteStore(path) if path else MemoryStore(Collation.EBCDIC)
        if seed_data and base.get("_seed", "complete") is None:
            if base.keys("accounts"):
                raise RuntimeError(f"{path} holds an interrupted seed; delete it and restart")
            seed(base, clock(), env)
            base.insert("_seed", "complete", {})
    token = api_token if api_token is not None else env.get("CARDDEMO_API_TOKEN", "")
    shadow = OverlayStore(base)
    region = Region(shadow, clock)
    secure_cookie = env.get("CARDDEMO_SECURE_COOKIE") == "1"
    app = FastAPI(title="CardDemo Cloud", version="0.1.0")
    app.state.region, app.state.base, app.state.shadow = region, base, shadow

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        length = request.headers.get("content-length")
        if request.method == "POST" and (not length or not length.isdigit()):
            response: Response = JSONResponse({"detail": "Content-Length required"}, 411)
        elif length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            response = JSONResponse({"detail": "request body too large"}, 413)
        elif request.url.path.startswith("/api/terminal/") and (
            request.headers["sec-fetch-site"] not in ("same-origin", "none")
            if "sec-fetch-site" in request.headers  # every current browser; survives proxies
            else urlsplit(request.headers.get("origin", "")).netloc
            not in ("", request.headers.get("host"), request.headers.get("x-forwarded-host"))
        ):
            response = JSONResponse({"detail": "cross-site terminal request"}, 403)
        else:
            response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not token:
            raise HTTPException(503, "CARDDEMO_API_TOKEN is not configured: route disabled")
        if not authorization or not hmac.compare_digest(
            authorization.encode(), f"Bearer {token}".encode()
        ):
            raise HTTPException(401, "missing or invalid bearer token")

    # ---------------------------------------------------------------- terminal
    def terminal_reply(sid: str, view: dict, request: Request) -> JSONResponse:
        response = JSONResponse(view)
        https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
        response.set_cookie(
            COOKIE,
            sid,
            httponly=True,
            samesite="strict",
            secure=secure_cookie or https,
            path="/api/terminal",
        )
        return response

    @app.post("/api/terminal/start")
    def terminal_start(request: Request) -> Response:
        old = request.cookies.get(COOKIE)
        if old:
            with region.sessions_lock:
                region.sessions.pop(old, None)
        sid, session = region.session(None)
        view = region.converse(session, "ENTER", None)
        return terminal_reply(sid, {**view, "screen": session.screen}, request)

    @app.post("/api/terminal/input")
    def terminal_input(body: TerminalInput, request: Request) -> Response:
        sid = request.cookies.get(COOKIE)
        if not sid or sid not in region.sessions:
            return JSONResponse(
                {"kind": "expired", "message": "Session expired. Sign on again."}, status_code=409
            )
        live, session = region.session(sid)
        if live != sid:  # idled out: tell the browser instead of answering from a new session
            with region.sessions_lock:
                region.sessions.pop(live, None)
            return JSONResponse(
                {"kind": "expired", "message": "Session expired. Sign on again."}, status_code=409
            )
        try:  # the session id changes at sign-on (no fixation)
            sid, view = region.converse_as(sid, session, body.aid, body.fields, body.screen)
        except ScreenSuperseded:
            return JSONResponse(
                {
                    "kind": "superseded",
                    "message": "This terminal was opened in another tab. Reload to use it here.",
                },
                status_code=409,
            )
        except SessionExpired:
            return JSONResponse(
                {"kind": "expired", "message": "Session expired. Sign on again."}, status_code=409
            )
        except RegionError as exc:
            raise HTTPException(400, str(exc)) from None
        return terminal_reply(sid, {**view, "screen": session.screen}, request)

    # ---------------------------------------------------------------- inquiries
    def file_error(program: str, exc: Exception) -> JSONResponse:
        """A store failure mid-inquiry: the envelope's 12, as for a bad file response."""
        body = {
            "program": program,
            "return_code": "12",
            "message": f"{type(exc).__name__} reading the file",
            "record_count": 0,
            "more_data": False,
            "page": None,
            "records": [],
        }
        return JSONResponse(body, status_code=HTTP_OF["12"])

    def single(program: str, inputs: dict[str, str], spec: dict[str, str]) -> JSONResponse:
        try:
            out = region.inquire(program, inputs)
        except RegionError:
            raise
        except Exception as exc:
            return file_error(program, exc)
        f = out["fields"]
        record = {k: f.get(v, "").strip() for k, v in spec.items()}
        found = not f.get("ERRMSG", "").strip() and any(record[k] for k in spec if k not in inputs)
        body = envelope(program, out, [record] if found else [], is_list=False)
        return JSONResponse(body, status_code=HTTP_OF[body["return_code"]])

    def listing(program: str, inputs: dict[str, str], page: int) -> JSONResponse:
        try:
            out = region.inquire(program, inputs, page)
        except RegionError:
            raise
        except Exception as exc:
            return file_error(program, exc)
        rows, spec, key = LISTS[program]
        f = out["fields"]
        records = [
            {k: f.get(pat.format(i=i), "").strip() for k, pat in spec.items()}
            for i in range(1, rows + 1)
        ]
        body = envelope(program, out, [r for r in records if r[key]], is_list=True)
        if body["return_code"] == "00" and (out["past_end"] or out["notfound"]):
            # past the last page, or a start key past the last record, the program repaints
            # the rows already on the screen; those are not results for this request
            body.update(return_code="04", records=[], record_count=0, more_data=False)
        body["page_size"] = rows
        status = 200 if body["return_code"] in ("00", "04") else HTTP_OF[body["return_code"]]
        return JSONResponse(body, status_code=status)

    auth = [Depends(require_token)]
    page_q = Query(1, ge=1, le=500)

    @app.get("/api/v1/accounts/{account_id}", dependencies=auth)
    def account_view(account_id: str):
        """COACTVWC (CAVW)."""
        return single("COACTVWC", {"ACCTSID": account_id[:11]}, ACCOUNT_FIELDS)

    @app.get("/api/v1/cards", dependencies=auth)
    def card_list(account_id: str = "", card_number: str = "", page: int = page_q):
        """COCRDLIC (CCLI): 7 cards a page."""
        inputs = {
            k: v for k, v in (("ACCTSID", account_id[:11]), ("CARDSID", card_number[:16])) if v
        }
        return listing("COCRDLIC", inputs, page)

    @app.get("/api/v1/cards/{card_number}", dependencies=auth)
    def card_view(card_number: str, account_id: str = ""):
        """COCRDSLC (CCDL): needs the account number and the card number."""
        return single(
            "COCRDSLC", {"ACCTSID": account_id[:11], "CARDSID": card_number[:16]}, CARD_FIELDS
        )

    @app.get("/api/v1/transactions", dependencies=auth)
    def transaction_list(start_id: str = "", page: int = page_q):
        """COTRN00C (CT00): 10 transactions a page."""
        return listing("COTRN00C", {"TRNIDIN": start_id[:16]} if start_id else {}, page)

    @app.get("/api/v1/transactions/{transaction_id}", dependencies=auth)
    def transaction_view(transaction_id: str):
        """COTRN01C (CT01)."""
        return single("COTRN01C", {"TRNIDIN": transaction_id[:16]}, TRAN_FIELDS)

    @app.get("/api/v1/users", dependencies=auth)
    def user_list(start_id: str = "", page: int = page_q):
        """COUSR00C (CU00): 10 users a page."""
        return listing("COUSR00C", {"USRIDIN": start_id[:8]} if start_id else {}, page)

    # ---------------------------------------------------------------- batch (shadow)
    def batch_body(res) -> dict:
        return {
            "mode": "shadow",
            "return_code": res.rc,
            "abended": res.abended,
            "transactions_written": len(res.transactions),
            "rejects": [
                {"transaction_id": r[:16], "reason": r[350:354], "description": r[354:].strip()}
                for r in res.rejects
            ],
            "duplicates": res.duplicates,
            "partial": res.partial,
            "sysout": res.sysout,
        }

    def batch_failure(res, exc: Exception) -> JSONResponse:
        """An unexpected error mid-run: report claims whose writes landed for reconciliation."""
        return JSONResponse(
            {"detail": f"batch failed: {type(exc).__name__}", "partial": res.partial}, 502
        )

    @app.post("/api/v1/batch/posttran", dependencies=auth)
    def posttran(body: PostTranRequest):
        """POSTTRAN / CBTRN02C against the shadow overlay; defaults to dailytran.txt."""
        daily = body.daily_records
        records = (
            [r.ljust(DALYTRAN.length) for r in daily]
            if daily is not None
            else read_records(DATA_DIR / "dailytran.txt", DALYTRAN.length)
        )
        with region.lock:  # a batch step and a terminal task never interleave on a record
            job = PostTran(shadow, clock())  # processing time is when the step starts
            try:
                return batch_body(job.run(records))
            except Exception as exc:
                return batch_failure(job.out, exc)

    @app.post("/api/v1/batch/intcalc", dependencies=auth)
    def intcalc(body: IntCalcRequest):
        """INTCALC / CBACT04C against the shadow overlay."""
        with region.lock:
            job = IntCalc(shadow, clock())
            try:
                return batch_body(job.run(body.parm_date))
            except Exception as exc:
                return batch_failure(job.out, exc)

    @app.get("/api/v1/shadow/changes", dependencies=auth)
    def shadow_changes():
        """What the shadow run would have changed in the system of record."""
        colls = sorted({d.collection for d in datasets().values()})
        return {c: shadow.overlay.keys(c) for c in colls if shadow.overlay.keys(c)}

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "mode": "shadow"}

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def main() -> None:  # pragma: no cover - exercised by the browser run
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        access_log=False,  # request paths carry card numbers
    )


if __name__ == "__main__":  # pragma: no cover
    main()
