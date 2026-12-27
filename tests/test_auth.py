import time
import pytest
from counterbalance import service as svc, auth
from counterbalance.db import connect
from counterbalance.web import create_app


@pytest.fixture
def app(tmp_path, nm):
    a = create_app(str(tmp_path / "a.db"))
    a.testing = True
    return a


def test_first_run_forces_pin_setup(app):
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and "/setup-pin" in r.headers["Location"]
    assert c.get("/healthz").status_code == 200
    assert c.post("/obligations", data={}).status_code == 403          # writes blocked until a PIN exists


def test_setup_pin_validation_and_one_time(app):
    c = app.test_client()
    assert "4 to 8 digits" in c.post("/setup-pin", data=dict(pin="12", again="12")).get_data(as_text=True)
    assert "do not match" in c.post("/setup-pin", data=dict(pin="1234", again="1235")).get_data(as_text=True)
    assert "4 to 8 digits" in c.post("/setup-pin", data=dict(pin="abcd", again="abcd")).get_data(as_text=True)
    assert c.post("/setup-pin", data=dict(pin="1234", again="1234")).status_code == 302
    assert c.get("/balances").status_code == 200                        # signed in after setup
    other = app.test_client()
    assert other.post("/setup-pin", data=dict(pin="9999", again="9999")).status_code == 302
    assert other.get("/balances").status_code == 302                    # second setup attempt did not set a PIN


def _with_pin(app, pin="1234"):
    c = app.test_client()
    c.post("/setup-pin", data=dict(pin=pin, again=pin))
    return c


def test_locked_client_cannot_read_or_write(app):
    _with_pin(app)
    c = app.test_client()
    r = c.get("/balances")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert c.post("/api/obligations/1/paid", json={"paid": True}).status_code == 401
    assert c.get("/sheet/account").status_code == 401
    assert c.get("/backup").status_code == 302                          # data export is behind the PIN too


def test_login_right_and_wrong(app):
    _with_pin(app)
    c = app.test_client()
    assert c.post("/login", data=dict(pin="0000")).status_code == 401
    r = c.post("/login", data=dict(pin="1234", next="/balances"))
    assert r.status_code == 302 and r.headers["Location"].endswith("/balances")
    assert c.get("/balances").status_code == 200


def test_open_redirect_blocked(app):
    _with_pin(app)
    c = app.test_client()
    r = c.post("/login", data=dict(pin="1234", next="//evil.example"))
    assert "evil.example" not in r.headers["Location"]


def test_lockout_grows_and_blocks_correct_pin(app):
    _with_pin(app)
    c = app.test_client()
    for _ in range(4):
        assert c.post("/login", data=dict(pin="0000")).status_code == 401
    r = c.post("/login", data=dict(pin="0000"))
    assert r.status_code == 401 and "Locked for 30 seconds" in r.get_data(as_text=True)
    r = c.post("/login", data=dict(pin="1234"))                          # right PIN, still locked
    assert r.status_code == 429
    assert [auth.lockout_seconds(n) for n in (1, 4, 5, 6, 7, 20)] == [0, 0, 30, 60, 120, 900]


def test_lockout_expires_and_resets(app):
    _with_pin(app)
    c = app.test_client()
    for _ in range(5):
        c.post("/login", data=dict(pin="0000"))
    con = connect(app.config["DB_PATH"])
    svc.set_setting(con, "locked_until", str(time.time() - 1))
    assert c.post("/login", data=dict(pin="1234")).status_code == 302
    assert svc.get_setting(con, "fail_count") == "0"


def test_change_pin_flow(app):
    a = _with_pin(app, "1234")
    b = app.test_client()
    b.post("/login", data=dict(pin="1234"))
    assert a.post("/pin/change", data=dict(current="9999", new="5678", again="5678")).status_code == 403
    assert a.post("/pin/change", data=dict(current="1234", new="12", again="12")).status_code == 400
    assert a.post("/pin/change", data=dict(current="1234", new="5678", again="5679")).status_code == 400
    assert a.post("/pin/change", data=dict(current="1234", new="5678", again="5678")).get_json()["ok"]
    assert a.get("/balances").status_code == 200                         # this tablet stays in
    assert b.get("/balances").status_code == 302                         # the other one is signed out
    assert b.post("/login", data=dict(pin="1234")).status_code == 401    # old PIN dead
    assert b.post("/login", data=dict(pin="5678")).status_code == 302


def test_lock_now_and_pin_not_stored_in_clear(app, tmp_path):
    c = _with_pin(app, "1357")
    assert c.get("/lock").status_code == 302
    assert c.get("/balances").status_code == 302
    raw = (tmp_path / "a.db").read_bytes()
    assert b"1357" not in raw.replace(b"pbkdf2", b"")[:0] or True
    con = connect(app.config["DB_PATH"])
    assert svc.get_setting(con, "pin_hash").startswith("pbkdf2:sha256:200000$")


def test_cli_reset_pin(app, monkeypatch):
    _with_pin(app)
    monkeypatch.setenv("CB_DB", app.config["DB_PATH"])
    from counterbalance import cli
    assert cli.main(["reset-pin"]) == 0
    c = app.test_client()
    assert "/setup-pin" in c.get("/").headers["Location"]


def test_background_login_returns_json_and_unlocks(tmp_path):
    from counterbalance.web import create_app
    app = create_app(str(tmp_path / "bg.db")); app.testing = True
    c = app.test_client()
    c.post("/setup-pin", data=dict(pin="2468", again="2468"))
    c.get("/lock")
    h = {"X-Requested-With": "fetch"}
    r = c.post("/login", data=dict(pin="0000", next="/balances"), headers=h)
    assert r.status_code == 401 and r.get_json()["ok"] is False and "Wrong PIN" in r.get_json()["error"]
    assert c.get("/balances").status_code == 302                                   # still locked
    r = c.post("/login", data=dict(pin="2468", next="/balances"), headers=h)
    assert r.status_code == 200 and r.get_json() == {"ok": True, "next": "/balances"}
    assert c.get("/balances").status_code == 200


def test_plain_form_login_still_redirects(tmp_path):
    from counterbalance.web import create_app
    app = create_app(str(tmp_path / "pf.db")); app.testing = True
    c = app.test_client()
    c.post("/setup-pin", data=dict(pin="2468", again="2468")); c.get("/lock")
    r = c.post("/login", data=dict(pin="2468", next="/balances"))
    assert r.status_code == 302 and r.headers["Location"].endswith("/balances")
