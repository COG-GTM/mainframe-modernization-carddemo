# Synthetic data: no PHI
"""The FastAPI service: fail-closed auth, the COBOL envelope, shadow-only writes and the
server-held terminal session."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from carddemo.api import create_app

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
    r = c.post("/api/v1/batch/intcalc", json={"parm_date": "2022071800"}, headers=AUTH).json()
    assert r["mode"] == "shadow" and r["transactions_written"] > 0
    again = c.post("/api/v1/batch/intcalc", json={"parm_date": "2022071800"}, headers=AUTH).json()
    assert again["transactions_written"] == 0 and again["duplicates"]
    assert app.state.base.get("accounts", "00000000001") == live_before
    changes = c.get("/api/v1/shadow/changes", headers=AUTH).json()
    assert "00000000001" in changes["accounts"]
    replay = c.post("/api/v1/batch/posttran", json={}, headers=AUTH).json()
    assert replay["transactions_written"] == 0  # seeding already posted dailytran.txt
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
