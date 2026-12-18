# Synthetic data: no PHI
"""The FastAPI service: fail-closed auth, the COBOL envelope, shadow-only writes and the
server-held terminal session."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from carddemo.api import create_app
from carddemo.batch import PostTran
from carddemo.copybooks import datasets
from carddemo.seed import DATA_DIR
from carddemo.store import Collation, MemoryStore, OverlayStore, SqliteStore
from carddemo.store.base import add_deltas
from carddemo.terminal import SessionExpired

NOW = datetime(2024, 3, 15, 10, 11, 12)
ENV = {"CARDDEMO_SEED_ADMIN_PASSWORD": "adm1n", "CARDDEMO_SEED_USER_PASSWORD": "us3r"}
AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture(scope="module")
def app():
    return create_app(api_token="test-token", clock=lambda: NOW, env=ENV)


@pytest.fixture()
def client(app):
    return TestClient(app)


def test_api_routes_fail_closed_without_a_configured_token():
    c = TestClient(create_app(api_token="", clock=lambda: NOW, env=ENV))
    assert c.get("/api/v1/accounts/00000000001").status_code == 503
    assert c.post("/api/v1/batch/posttran", json={}).status_code == 503
    assert c.post("/api/v1/batch/intcalc", json={"parm_date": "2022071800"}).status_code == 503


def test_api_routes_require_the_bearer_token(client):
    assert client.get("/api/v1/accounts/00000000001").status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/api/v1/batch/posttran", json={}, headers=bad).status_code == 401


def test_account_view_envelope_and_paths(client):
    ok = client.get("/api/v1/accounts/00000000001", headers=AUTH).json()
    assert ok["return_code"] == "00" and ok["record_count"] == 1
    assert ok["records"][0]["account_id"] == "00000000001"
    assert isinstance(ok["records"][0]["current_balance"], str)
    missing = client.get("/api/v1/accounts/99999999999", headers=AUTH)
    assert missing.status_code == 404
    assert missing.json()["message"].startswith("Account:99999999999 not found in Cross ref file.")
    bad = client.get("/api/v1/accounts/abc", headers=AUTH)
    assert bad.status_code == 422
    assert bad.json()["message"] == "Account Filter must  be a non-zero 11 digit number"


def test_lists_page_like_the_programs(client):
    first = client.get("/api/v1/transactions", headers=AUTH).json()
    assert (first["record_count"], first["page_size"], first["more_data"]) == (10, 10, True)
    cards = client.get("/api/v1/cards", headers=AUTH).json()
    assert cards["record_count"] == 7 and cards["more_data"] is True
    last = None
    for page in range(1, 20):
        last = client.get(f"/api/v1/cards?page={page}", headers=AUTH).json()
        if not last["more_data"]:
            break
    assert last["message"] == "NO MORE RECORDS TO SHOW" and 1 <= last["record_count"] <= 7
    users = client.get("/api/v1/users", headers=AUTH).json()
    assert [u["user_id"] for u in users["records"]] == ["TEST-ADM", "TEST-USR"]


def test_inquiries_are_read_only(app, client):
    before = app.state.shadow.overlay.keys("accounts")
    client.get("/api/v1/accounts/00000000001", headers=AUTH)
    client.get("/api/v1/transactions?page=2", headers=AUTH)
    assert app.state.shadow.overlay.keys("accounts") == before


def test_batch_runs_in_shadow_and_is_exactly_once():
    app = create_app(api_token="test-token", clock=lambda: NOW, env=ENV)
    c = TestClient(app)
    live_before = app.state.base.get("accounts", "00000000001")
    replay = c.post("/api/v1/batch/posttran", json={}, headers=AUTH).json()
    # seeding posted 262 of dailytran.txt: each is a duplicate, never re-validated or re-applied
    assert replay["transactions_written"] == 0 and not replay["abended"]
    assert len(replay["duplicates"]) == 262 and app.state.shadow.overlay.keys("accounts") == []
    posted = set(replay["duplicates"])
    r = c.post("/api/v1/batch/intcalc", json={"parm_date": "2022071800"}, headers=AUTH).json()
    assert r["mode"] == "shadow" and r["transactions_written"] > 0
    again = c.post("/api/v1/batch/intcalc", json={"parm_date": "2022071800"}, headers=AUTH).json()
    assert again["transactions_written"] == 0 and again["duplicates"]
    assert app.state.base.get("accounts", "00000000001") == live_before
    after = c.post("/api/v1/batch/posttran", json={}, headers=AUTH).json()
    assert set(after["duplicates"]) == posted  # applied ones are never re-validated as rejects
    assert not posted & {r["transaction_id"] for r in after["rejects"]}
    changes = c.get("/api/v1/shadow/changes", headers=AUTH).json()
    assert "00000000001" in changes["accounts"]
    bad = c.post("/api/v1/batch/intcalc", json={"parm_date": "x"}, headers=AUTH)
    assert bad.status_code == 422


def screen(client, aid="ENTER", **fields):
    r = client.post("/api/terminal/input", json={"aid": aid, "fields": fields})
    assert r.status_code == 200, r.text
    return r.json()


def test_terminal_sign_on_menu_and_bill_payment_stay_in_shadow(app, client):
    v = client.post("/api/terminal/start").json()
    assert v["title"] == "Sign-on" and not v["signed_on"]
    assert screen(client, USERID="TEST-USR", PASSWD="wrong")["messages"]["error"] == (
        "Wrong Password. Try again ..."
    )
    v = screen(client, USERID="test-usr", PASSWD="us3r")
    assert v["title"] == "Main Menu" and v["user"] == "TEST-USR"
    v = screen(client, OPTION="10")
    assert v["title"] == "Bill Payment"
    live_before = app.state.base.get("accounts", "00000000001")
    v = screen(client, ACTIDIN="00000000001")
    v = screen(client, ACTIDIN="00000000001", CONFIRM="Y")
    assert "Payment successful" in v["messages"]["error"]
    assert v["messages"]["error_color"] == "green"
    assert app.state.base.get("accounts", "00000000001") == live_before
    assert app.state.shadow.get("accounts", "00000000001")["acct_curr_bal"] == "0.00"


def test_terminal_pager_disables_dead_end_keys(client):
    client.post("/api/terminal/start")
    screen(client, USERID="TEST-USR", PASSWD="us3r")
    v = screen(client, OPTION="6")
    keys = {k["aid"]: k for k in v["keys"]}
    assert v["pager"] == {"page": 1, "has_prev": False, "has_next": True}
    assert keys["PF7"]["disabled"] and not keys["PF8"]["disabled"]
    assert len(v["table"]["rows"]) == 10
    v = screen(client, "PF8")
    assert v["pager"]["page"] == 2 and not {k["aid"]: k for k in v["keys"]}["PF7"]["disabled"]


def test_terminal_cannot_skip_sign_on_and_fails_closed_without_users():
    c = TestClient(create_app(api_token="t", clock=lambda: NOW, env={}))
    assert c.post("/api/terminal/input", json={"aid": "ENTER", "fields": {}}).status_code == 409
    c.post("/api/terminal/start")
    v = screen(c, USERID="TEST-ADM", PASSWD="anything")
    assert v["messages"]["error"] == "User not found. Try again ..."
    v = screen(c, "PF5", OPTION="1")  # no transaction but sign-on runs before a sign-on
    assert v["program"] == "COSGN00C"
    bad = c.post("/api/terminal/input", json={"aid": "PF99", "fields": {}})
    assert bad.status_code == 422


def test_security_headers(client):
    r = client.get("/")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_terminal_sends_back_held_fields_for_updates_and_row_selection(client):
    client.post("/api/terminal/start")
    screen(client, USERID="TEST-USR", PASSWD="us3r")
    screen(client, OPTION="5")  # card number is protected but FSET (COCRDUPC)
    screen(client, ACCTSID="00000000050", CARDSID="0500024453765740")
    assert screen(client, CRDNAME="TEST CARD HOLDER")["messages"]["info"].startswith(
        "Changes validated"
    )
    assert screen(client, "PF5")["messages"]["info"] == "Changes committed to database"
    screen(client, "PF3")
    screen(client, OPTION="2")  # country is DFHBMPRF: protected with MDT on (COACTUPC 3547)
    screen(client, ACCTSID="00000000001")
    v = screen(client, ACSTFCO="700", ACSPH2A="212", ACSSTTE="NY", ACSZIPC="10001")
    assert v["messages"]["info"].startswith("Changes validated"), v["messages"]
    assert screen(client, "PF5")["messages"]["info"] == "Changes committed to database"
    screen(client, "PF3")
    first_id = screen(client, OPTION="6")["table"]["rows"][0][1]["value"]
    v = screen(client, SEL0001="S")  # TRNID01 is ASKIP,FSET
    assert v["title"] == "View Transaction"
    assert {it.get("name"): it.get("value") for line in v["rows"] for it in line}[
        "TRNID"
    ] == first_id


def test_terminal_never_returns_dark_field_values(client):
    client.post("/api/terminal/start")
    v = screen(client, USERID="TEST-ADM", PASSWD="wrong")
    assert all(it["value"] == "" for line in v["rows"] for it in line if it.get("secret"))
    screen(client, USERID="TEST-ADM", PASSWD="adm1n")
    screen(client, OPTION="3")
    v = screen(client, USRIDIN="TEST-USR")
    pw = [it for line in v["rows"] for it in line if it.get("name") == "PASSWD"]
    assert pw and pw[0]["value"] == ""
    assert screen(client, "PF5")["messages"]["error"] == "Please modify to update ..."


def test_session_id_rotates_at_sign_on_and_sessions_are_bounded(app, monkeypatch):
    c = TestClient(app)
    c.post("/api/terminal/start")
    anonymous = c.cookies.get("carddemo_sid")
    screen(c, USERID="TEST-USR", PASSWD="us3r")
    assert c.cookies.get("carddemo_sid") not in (None, anonymous)
    assert anonymous not in app.state.region.sessions
    monkeypatch.setattr("carddemo.terminal.MAX_SESSIONS", 3)
    for _ in range(6):
        TestClient(app).post("/api/terminal/start")
    assert len(app.state.region.sessions) <= 3


def test_list_input_errors_and_pages_past_the_end(client):
    r = client.get("/api/v1/cards?account_id=abc", headers=AUTH)
    assert r.status_code == 422 and r.json()["return_code"] == "08" and not r.json()["records"]
    assert r.json()["message"] == "ACCOUNT FILTER,IF SUPPLIED MUST BE A 11 DIGIT NUMBER"
    r = client.get("/api/v1/transactions?start_id=abc", headers=AUTH)
    assert r.status_code == 422 and r.json()["message"] == "Tran ID must be Numeric ..."
    last = client.get("/api/v1/cards?page=8", headers=AUTH).json()
    assert last["return_code"] == "00" and last["page"] == 8 and not last["more_data"]
    past = client.get("/api/v1/cards?page=9", headers=AUTH).json()
    assert past["return_code"] == "04" and past["records"] == []
    filtered = client.get("/api/v1/cards?account_id=00000000050&page=2", headers=AUTH).json()
    assert filtered["return_code"] == "04" and filtered["records"] == []


def test_oversized_or_unsized_bodies_are_refused(client):
    big = client.post("/api/v1/batch/posttran", content=b" " * (4 * 1024 * 1024 + 1))
    assert big.status_code == 413
    r = client.post(
        "/api/terminal/start", headers={"Transfer-Encoding": "chunked"}, content=iter([b""])
    )
    assert r.status_code == 411


def test_ebcdic_high_values_sort_after_every_key(app, client):
    from carddemo.store import Collation

    assert Collation.EBCDIC.sort_key("\xff" * 16) > Collation.EBCDIC.sort_key("9" * 16)
    top = max(app.state.shadow.keys("transactions"))
    client.post("/api/terminal/start")
    screen(client, USERID="TEST-USR", PASSWD="us3r")
    screen(client, OPTION="10")
    screen(client, ACTIDIN="00000000002")
    v = screen(client, ACTIDIN="00000000002", CONFIRM="Y")
    assert f"Your Transaction ID is {int(top) + 1:016d}" in v["messages"]["error"], v["messages"]


def test_sign_off_clears_identity_and_idle_sessions_expire(app):
    c = TestClient(app)
    c.post("/api/terminal/start")
    screen(c, USERID="TEST-ADM", PASSWD="adm1n")
    v = screen(c, "PF3")
    assert v["title"] == "Sign-on" and not v["signed_on"] and v["user"] is None
    before = c.cookies.get("carddemo_sid")
    assert screen(c, USERID="TEST-USR", PASSWD="us3r")["user"] == "TEST-USR"
    assert c.cookies.get("carddemo_sid") != before
    app.state.region.sessions[c.cookies.get("carddemo_sid")].touched -= 16 * 60
    r = c.post("/api/terminal/input", json={"aid": "ENTER", "fields": {}})
    assert r.status_code == 409 and r.json()["kind"] == "expired"


def test_full_region_evicts_anonymous_sessions_first(monkeypatch):
    app = create_app(api_token="test-token", clock=lambda: NOW, env=ENV)
    c = TestClient(app)
    c.post("/api/terminal/start")
    screen(c, USERID="TEST-USR", PASSWD="us3r")
    sid = c.cookies.get("carddemo_sid")
    app.state.region.sessions[sid].touched -= 600  # the oldest, but signed on
    monkeypatch.setattr("carddemo.terminal.MAX_SESSIONS", 2)
    for _ in range(4):
        TestClient(app).post("/api/terminal/start")
    assert sid in app.state.region.sessions


def test_rejected_search_is_not_paged_and_past_end_is_flag_based(client):
    r = client.get("/api/v1/transactions?start_id=abc&page=2", headers=AUTH)
    assert r.status_code == 422 and r.json()["return_code"] == "08"
    last = client.get("/api/v1/users?page=1", headers=AUTH).json()
    assert not last["more_data"]
    past = client.get("/api/v1/users?page=2", headers=AUTH).json()
    assert past["return_code"] == "04" and past["records"] == []


def test_stale_session_id_cannot_converse_after_sign_on(app):
    region = app.state.region
    sid, s = region.session(None)
    region.converse(s, "ENTER", None)
    new_sid, view = region.converse_as(sid, s, "ENTER", {"USERID": "TEST-USR", "PASSWD": "us3r"})
    assert view["user"] == "TEST-USR" and new_sid != sid and sid not in region.sessions
    with pytest.raises(SessionExpired):
        region.converse_as(sid, s, "ENTER", {})


def test_unexpected_batch_error_reports_partial_claims(monkeypatch):
    app = create_app(api_token="test-token", clock=lambda: NOW, env=ENV)
    c = TestClient(app)

    def boom(self, tran):
        raise RuntimeError("disk full")

    posted = (DATA_DIR / "dailytran.txt").read_text().splitlines()[0]
    monkeypatch.setattr(PostTran, "validate_tran", lambda self, tran: (0, ""))
    monkeypatch.setattr(PostTran, "update_account_rec", boom)
    fresh = {"daily_records": ["9999999999999999" + posted[16:]]}
    r = c.post("/api/v1/batch/posttran", json=fresh, headers=AUTH)
    assert r.status_code == 502 and r.json()["detail"] == "batch failed: RuntimeError"
    assert r.json()["partial"]  # the TCATBAL write landed before the error


def test_add_deltas_drops_stale_raw_bytes():
    doc = {"acct_curr_bal": "1.00", "_raw": {"ACCT-CURR-BAL": "junk", "ACCT-GROUP-ID": "g"}}
    out = add_deltas(doc, {"acct_curr_bal": Decimal("2.00")})
    assert out["acct_curr_bal"] == "3.00" and out["_raw"] == {"ACCT-GROUP-ID": "g"}


@pytest.mark.parametrize(
    "url", ["/api/v1/users?start_id=99999999", "/api/v1/transactions?start_id=9999999999999999"]
)
def test_start_key_past_the_end_returns_no_stale_rows(client, url):
    body = client.get(url, headers=AUTH).json()
    assert body["return_code"] == "04" and body["records"] == [] and body["record_count"] == 0


@pytest.mark.parametrize(
    "headers", [{"Sec-Fetch-Site": "cross-site"}, {"Origin": "https://evil.example"}]
)
def test_cross_site_terminal_post_is_refused(client, headers):
    r = client.post("/api/terminal/start", headers=headers)
    assert r.status_code == 403 and "set-cookie" not in r.headers
    same = {"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"}
    assert client.post("/api/terminal/start", headers=same).status_code == 200


def test_store_failure_during_inquiry_is_a_12_envelope():
    app = create_app(api_token="test-token", clock=lambda: NOW, env=ENV)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    app.state.shadow.get = broken
    r = TestClient(app).get("/api/v1/accounts/00000000001", headers=AUTH)
    assert r.status_code == 502 and r.json()["return_code"] == "12"
    assert r.json()["message"] == "OperationalError reading the file"


def test_origin_fallback_accepts_a_proxy_forwarded_host(client):
    proxied = {"Origin": "https://carddemo.example", "X-Forwarded-Host": "carddemo.example"}
    assert client.post("/api/terminal/start", headers=proxied).status_code == 200
    rewritten = {"Sec-Fetch-Site": "same-origin", "Origin": "https://carddemo.example"}
    assert client.post("/api/terminal/start", headers=rewritten).status_code == 200


def test_https_terminal_cookie_is_secure(app):
    https = TestClient(app, base_url="https://testserver").post("/api/terminal/start")
    assert "secure" in https.headers["set-cookie"].lower()
    proxied = TestClient(app).post("/api/terminal/start", headers={"X-Forwarded-Proto": "https"})
    assert "secure" in proxied.headers["set-cookie"].lower()
    plain = TestClient(app).post("/api/terminal/start")
    assert "secure" not in plain.headers["set-cookie"].lower()


def test_rolled_back_shadow_writes_leave_no_change():
    base = MemoryStore(Collation.EBCDIC)
    base.insert("accounts", "1", {"bal": "1.00"})
    shadow = OverlayStore(base)
    shadow.replace("accounts", "1", {"bal": "2.00"})
    shadow.insert("accounts", "2", {"bal": "5.00"})
    assert shadow.overlay.keys("accounts") == ["1", "2"]
    shadow.delete("accounts", "1")  # SYNCPOINT ROLLBACK: delete, then reinsert the prior
    shadow.insert("accounts", "1", {"bal": "1.00"})
    shadow.delete("accounts", "2")
    assert shadow.overlay.keys("accounts") == [] and shadow.keys("accounts") == ["1"]


def test_dataset_keys_match_the_idcams_defines():
    from parity.online import JCL_DEFINES, jcl_key

    for dd, ds in datasets().items():
        assert jcl_key(dd) == (ds.key_off, ds.key_len), dd
    assert set(JCL_DEFINES) == set(datasets())


def test_interrupted_sqlite_seed_is_refused(tmp_path):
    db = tmp_path / "carddemo.db"
    env = {**ENV, "CARDDEMO_DB": str(db)}
    create_app(api_token="test-token", clock=lambda: NOW, env=env)
    reopened = create_app(api_token="test-token", clock=lambda: NOW, env=env)
    assert reopened.state.base.keys("users")  # reused, not reseeded
    partial = tmp_path / "partial.db"
    SqliteStore(str(partial)).insert("accounts", "00000000001", {})
    with pytest.raises(RuntimeError, match="interrupted seed"):
        create_app(
            api_token="test-token", clock=lambda: NOW, env={**ENV, "CARDDEMO_DB": str(partial)}
        )


@pytest.mark.parametrize("tool", ["gen_contracts.py", "gen_lookups.py"])
def test_generated_contracts_match_the_copybooks(tool):
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        [sys.executable, str(root / "tools" / tool), "--check"], capture_output=True, text=True
    )
    assert run.returncode == 0, run.stdout + run.stderr


def test_input_from_a_superseded_tab_is_refused(client):
    first = client.post("/api/terminal/start").json()["screen"]
    second = client.post("/api/terminal/start").json()["screen"]
    stale = client.post("/api/terminal/input", json={"aid": "ENTER", "fields": {}, "screen": first})
    assert stale.status_code == 409 and stale.json()["kind"] == "superseded"
    fresh = client.post(
        "/api/terminal/input", json={"aid": "ENTER", "fields": {}, "screen": second}
    )
    assert fresh.status_code == 200 and fresh.json()["screen"] not in (first, second)
