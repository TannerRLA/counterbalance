"""Opt-in embedding: the login cookie is SameSite=Lax by default, and SameSite=None; Secure only when the operator
turns CB_ALLOW_EMBED on AND the request arrived over HTTPS."""
from counterbalance.web import create_app


def _cookie(app, https):
    c = app.test_client()
    h = {"X-Forwarded-Proto": "https"} if https else {}
    r = c.post("/setup-pin", data=dict(pin="1234", again="1234"), headers=h)
    return " ".join(r.headers.getlist("Set-Cookie"))


def test_default_cookie_is_lax_everywhere(tmp_path, nm, monkeypatch):
    monkeypatch.delenv("CB_ALLOW_EMBED", raising=False)
    for https in (False, True):
        ck = _cookie(create_app(str(tmp_path / f"a{https}.db")), https)
        assert "SameSite=Lax" in ck and "Secure" not in ck


def test_embed_on_https_allows_cross_site_cookie(tmp_path, nm, monkeypatch):
    monkeypatch.setenv("CB_ALLOW_EMBED", "1")
    app = create_app(str(tmp_path / "a.db"))
    ck = _cookie(app, True)
    assert "SameSite=None" in ck and "Secure" in ck and "HttpOnly" in ck


def test_embed_on_plain_http_stays_lax_and_usable(tmp_path, nm, monkeypatch):
    monkeypatch.setenv("CB_ALLOW_EMBED", "1")
    app = create_app(str(tmp_path / "a.db"))
    ck = _cookie(app, False)
    assert "SameSite=Lax" in ck and "Secure" not in ck          # a Secure cookie would never stick on http


def test_embed_mode_rejects_cross_site_writes(tmp_path, nm, monkeypatch):
    monkeypatch.setenv("CB_ALLOW_EMBED", "1")
    app = create_app(str(tmp_path / "a.db"))
    c = app.test_client()
    bad = c.post("/setup-pin", data=dict(pin="1234", again="1234"), headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403
    ok = c.post("/setup-pin", data=dict(pin="1234", again="1234"), headers={"Origin": "http://localhost"})
    assert ok.status_code == 302                                    # the app's own origin (test host is localhost)
    nohdr = create_app(str(tmp_path / "b.db")).test_client()
    assert nohdr.post("/setup-pin", data=dict(pin="1234", again="1234")).status_code == 302


def test_default_mode_has_no_origin_check(tmp_path, nm, monkeypatch):
    monkeypatch.delenv("CB_ALLOW_EMBED", raising=False)
    c = create_app(str(tmp_path / "a.db")).test_client()
    r = c.post("/setup-pin", data=dict(pin="1234", again="1234"), headers={"Origin": "https://other.example"})
    assert r.status_code == 302
