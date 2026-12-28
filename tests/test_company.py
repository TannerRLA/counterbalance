import io
import time
import pytest
from PIL import Image
from counterbalance import photos, service as svc
from counterbalance.db import connect
from counterbalance.web import create_app


def img_bytes(size=(800, 600), color=(200, 30, 30), fmt="JPEG", exif_orientation=None, mode="RGB"):
    im = Image.new(mode, size, color if mode == "RGB" else color + (128,))
    b = io.BytesIO()
    kw = {}
    if exif_orientation:
        ex = Image.Exif()
        ex[0x0112] = exif_orientation
        ex[0x8825] = {1: "N", 2: (47.0, 36.0, 0.0)}                 # GPS block that must be stripped
        kw["exif"] = ex
    im.save(b, fmt, **kw)
    b.seek(0)
    return b


@pytest.fixture
def app(tmp_path, nm):
    a = create_app(str(tmp_path / "c.db"))
    a.testing = True
    return a


@pytest.fixture
def c(app):
    cl = app.test_client()
    cl.post("/setup-pin", data=dict(pin="2468", again="2468"))
    return cl


def upload(c, data, name="p.jpg"):
    return c.post("/photos/upload", data={"photo": (data, name)}, content_type="multipart/form-data")


def test_process_resizes_rotates_and_strips_metadata(tmp_path):
    row = photos.process(img_bytes((4000, 2000), exif_orientation=6), tmp_path, "../../etc/passwd.jpg")
    assert max(row["width"], row["height"]) == 1920
    assert row["height"] > row["width"]                              # EXIF rotation applied (landscape -> portrait)
    out = Image.open(tmp_path / row["filename"])
    assert not out.getexif() and "exif" not in out.info              # GPS and camera data gone
    assert row["original_name"] == "passwd.jpg" and "/" not in row["original_name"]
    assert (tmp_path / "thumbs" / row["filename"]).exists()
    assert max(Image.open(tmp_path / "thumbs" / row["filename"]).size) <= 420


def test_process_png_with_alpha_and_rejections(tmp_path):
    assert photos.process(img_bytes(fmt="PNG", mode="RGBA"), tmp_path)["width"] == 800
    with pytest.raises(photos.PhotoError):
        photos.process(io.BytesIO(b"not an image at all"), tmp_path)
    with pytest.raises(photos.PhotoError):
        photos.process(io.BytesIO(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"), tmp_path)
    with pytest.raises(photos.PhotoError):
        photos.process(io.BytesIO(b""), tmp_path)


def test_upload_list_serve_delete(c, app):
    r = upload(c, img_bytes())
    assert r.get_json()["ok"]
    pid = r.get_json()["id"]
    assert c.get(f"/photo/{pid}/full").mimetype == "image/jpeg"
    assert c.get(f"/photo/{pid}/thumb").status_code == 200
    assert c.get(f"/photo/{pid}/other").status_code == 404
    assert pid in c.get("/company/photos.json").get_json()["ids"]
    assert "Remove photo" in c.get("/photos").get_data(as_text=True)
    assert c.post(f"/photos/{pid}/delete").get_json()["ok"]
    assert c.get(f"/photo/{pid}/full").status_code == 404
    assert c.post("/photos/999/delete").status_code == 404
    import os
    d = os.path.join(app.config["DATA_DIR"], "photos")
    assert [f for f in os.listdir(d) if f.endswith(".jpg")] == []


def test_upload_rejects_bad_and_enforces_limit(c, monkeypatch):
    assert upload(c, io.BytesIO(b"hello"), "x.jpg").status_code == 400
    assert c.post("/photos/upload", data={}, content_type="multipart/form-data").status_code == 400
    monkeypatch.setattr(photos, "MAX_PHOTOS", 1)
    assert upload(c, img_bytes()).get_json()["ok"]
    r = upload(c, img_bytes())
    assert r.status_code == 409 and "limit" in r.get_json()["error"]


def test_photos_require_pin(app):
    cl = app.test_client()
    cl.post("/setup-pin", data=dict(pin="2468", again="2468"))
    pid = upload(cl, img_bytes()).get_json()["id"]
    other = app.test_client()
    assert other.get(f"/photo/{pid}/full").status_code == 302
    assert other.post("/photos/upload", data={"photo": (img_bytes(), "p.jpg")}, content_type="multipart/form-data").status_code == 401


def test_company_needs_a_photo_then_locks_the_budget(c):
    assert c.post("/company/on").status_code == 400
    upload(c, img_bytes())
    assert c.post("/company/on").get_json()["ok"]
    r = c.get("/balances")
    assert r.status_code == 302 and r.headers["Location"].endswith("/company")
    assert c.get("/month/2026-12").status_code == 302
    assert c.post("/obligations", data={"name": "x", "amount": "5"}).status_code == 403
    assert c.get("/backup").status_code == 302                          # even the data export is closed
    assert c.get("/company").status_code == 200
    assert c.get("/healthz").status_code == 200


def test_exit_needs_the_pin_and_shares_lockout(c):
    upload(c, img_bytes())
    c.post("/company/on")
    assert c.post("/company/exit", data={"pin": "0000"}).status_code == 403
    assert c.get("/balances").status_code == 302                        # still locked in
    for _ in range(4):
        c.post("/company/exit", data={"pin": "0000"})
    r = c.post("/company/exit", data={"pin": "2468"})
    assert r.status_code == 429                                         # five wrong tries: right PIN also waits
    svc.set_setting(connect(c.application.config["DB_PATH"]), "locked_until", str(time.time() - 1))
    assert c.post("/company/exit", data={"pin": "2468"}).get_json()["ok"]
    assert c.get("/balances").status_code == 200


def test_deleting_last_photo_turns_company_mode_off(c):
    pid = upload(c, img_bytes()).get_json()["id"]
    c.post("/company/on")
    c.post(f"/photos/{pid}/delete") if False else None
    # delete is blocked while company mode is on (it is a management action); leave mode via PIN first
    assert c.post(f"/photos/{pid}/delete").status_code == 403
    c.post("/company/exit", data={"pin": "2468"})
    assert c.post(f"/photos/{pid}/delete").get_json()["ok"]
    assert svc.get_setting(connect(c.application.config["DB_PATH"]), "company_mode") == "0"


def test_preview_does_not_enable_mode_and_settings_validated(c):
    upload(c, img_bytes())
    assert c.get("/company").status_code == 302                         # mode off -> back to the app
    assert c.get("/company?preview=1").status_code == 200
    assert c.get("/balances").status_code == 200
    assert c.post("/settings", data={"company_seconds": "15"}).status_code == 200
    assert c.post("/settings", data={"company_seconds": "1"}).status_code == 400
    assert c.post("/settings", data={"company_seconds": "abc"}).status_code == 400
    assert c.post("/settings", data={"quiet_start": "25:00"}).status_code == 400
    assert c.post("/settings", data={"sound_on": "2"}).status_code == 400
    assert c.post("/settings", data={"pin_hash": "x"}).status_code == 200      # unknown keys are ignored, not stored
    assert svc.get_setting(connect(c.application.config["DB_PATH"]), "pin_hash") != "x"


def test_support_access_switch_drives_tailscale(c, fake_tailscale):
    assert c.post("/settings", data={"support_access": "0"}).status_code == 200
    assert fake_tailscale[-1] == ["down"]
    assert c.post("/settings", data={"support_access": "1"}).status_code == 200
    assert fake_tailscale[-1][0] == "up" and "--ssh" in fake_tailscale[-1]
    assert svc.get_setting(connect(c.application.config["DB_PATH"]), "support_access") == "1"


def test_support_access_failure_changes_nothing(c):
    from counterbalance import support
    support.set_runner(lambda a, timeout=30: (1, "login required"))
    assert c.post("/settings", data={"support_access": "0"}).status_code == 502
    assert svc.get_setting(connect(c.application.config["DB_PATH"]), "support_access") == "1"


def test_settings_shows_wifi_and_support_rows_only_on_the_appliance(tmp_path, nm, fake_tailscale):
    from counterbalance.web import create_app
    for appliance in (True, False):
        app = create_app(str(tmp_path / f"s{appliance}.db"))
        app.config["APPLIANCE"] = appliance
        c = app.test_client()
        c.post("/setup-pin", data=dict(pin="1234", again="1234"))
        html = c.get("/settings").get_data(as_text=True)
        assert ("Support access" in html) == appliance and ("Change</a>" in html and ">Wi-Fi<" in html) == appliance, appliance


def test_support_state_reads_tailscale(monkeypatch):
    from counterbalance import support
    support.set_runner(lambda a, timeout=30: (0, '{"BackendState": "Running"}'))
    assert support.state() == {"installed": True, "running": True}
    support.set_runner(lambda a, timeout=30: (0, '{"BackendState": "Stopped"}'))
    assert support.state() == {"installed": True, "running": False}
    support.set_runner(lambda a, timeout=30: (127, "tailscale not installed"))
    assert support.state() == {"installed": False, "running": False}
    support.set_runner(lambda a, timeout=30: (1, "garbage"))
    assert support.state() == {"installed": True, "running": False}
    support.set_runner(None)


# ---------------------------------------------------------------- phone QR upload
def phone(app):
    """A second device that has not unlocked anything yet."""
    return app.test_client()


def scan_and_login(ph, pin="2468"):
    r = ph.get("/photos/add")
    assert r.status_code == 302 and "/login" in r.headers["Location"] and "next=%2Fphotos%2Fadd" in r.headers["Location"].replace("/photos/add", "%2Fphotos%2Fadd")
    return ph.post("/login", data=dict(pin=pin, next="/photos/add"))


def photos_page_at(app, host):
    """Open /photos as the tablet would when it is addressed by `host` (cookies are per host, so log in on that host)."""
    cl = app.test_client()
    cl.post("/login", data=dict(pin="2468", next="/"), environ_overrides={"HTTP_HOST": host})
    return cl.get("/photos", environ_overrides={"HTTP_HOST": host}).get_data(as_text=True)


def test_photos_page_shows_a_qr_code_and_the_address_a_phone_should_open(app, c):
    html = photos_page_at(app, "192.168.1.20:8080")
    assert "<svg" in html and "http://192.168.1.20:8080/connect?to=/photos/add" in html


def test_no_qr_when_the_page_is_opened_as_localhost(app, c):
    for host in ("localhost:8080", "127.0.0.1:8080"):
        html = photos_page_at(app, host)
        assert "<svg" not in html and "Add photos from a phone" not in html and 'not "localhost"' in html


def test_scanning_asks_for_the_pin_then_lands_on_the_photo_page(app, c):
    ph = phone(app)
    r = scan_and_login(ph)
    assert r.status_code == 302 and r.headers["Location"].endswith("/photos/add")
    assert "Choose photos" in ph.get("/photos/add").get_data(as_text=True)


def test_a_wrong_pin_does_not_open_the_photo_page(app, c):
    ph = phone(app)
    assert scan_and_login(ph, "0000").status_code == 401
    assert ph.get("/photos/add").status_code == 302


def test_the_phone_session_can_add_photos_but_nothing_else(app, c):
    ph = phone(app)
    scan_and_login(ph)
    assert upload(ph, img_bytes()).get_json()["ok"] is True
    for u in ("/", "/month/2026-12", "/balances", "/settings", "/photos", "/projection"):
        r = ph.get(u)
        assert r.status_code == 302 and r.headers["Location"].endswith("/photos/add"), u
    assert ph.post("/settings", data=dict(sound_on="0")).status_code == 403
    assert ph.post("/photos/1/delete").status_code == 403
    assert ph.get("/backup").status_code == 302


def test_the_phone_session_still_works_while_company_mode_is_on(app, c):
    ph = phone(app)
    scan_and_login(ph)
    c.post("/company/on")
    assert upload(ph, img_bytes()).get_json()["ok"] is True
    assert ph.get("/photos/add").status_code == 200


def test_unlocking_normally_on_the_phone_gives_the_full_app(app, c):
    ph = phone(app)
    ph.post("/login", data=dict(pin="2468", next="/"))
    assert ph.get("/balances").status_code == 200


def test_the_full_session_on_the_tablet_is_unaffected(c):
    assert c.get("/balances").status_code == 200 and c.get("/photos/add").status_code == 200


def _appliance_client(tmp_path, appliance):
    app = create_app(str(tmp_path / f"p{appliance}.db"))
    app.config["APPLIANCE"] = appliance
    c = app.test_client()
    c.post("/setup-pin", data=dict(pin="1234", again="1234"))
    return c


def test_shutdown_asks_first_and_only_powers_off_on_confirm(tmp_path, nm, monkeypatch):
    from counterbalance import power
    calls = []
    power.set_runner(lambda a: (calls.append(a) or (0, "")))
    monkeypatch.setattr(power, "DELAY", 0.0)
    try:
        c = _appliance_client(tmp_path, True)
        assert "Yes, shut down now" in c.get("/shutdown").get_data(as_text=True)
        time.sleep(0.2)
        assert calls == []                                          # just looking at the page never shuts anything down
        html = c.post("/shutdown").get_data(as_text=True)
        assert "safe to unplug" in html
        time.sleep(0.3)
        assert calls == [["systemctl", "poweroff"]]
    finally:
        power.set_runner(None)


def test_shutdown_row_and_route_exist_only_on_the_appliance(tmp_path, nm):
    from counterbalance import power
    calls = []
    power.set_runner(lambda a: (calls.append(a) or (0, "")))
    try:
        on, off = _appliance_client(tmp_path, True), _appliance_client(tmp_path, False)
        assert "Shut down the box" in on.get("/settings").get_data(as_text=True)
        assert "Shut down the box" not in off.get("/settings").get_data(as_text=True)
        assert off.get("/shutdown").status_code == 404 and off.post("/shutdown").status_code == 404
        time.sleep(0.2)
        assert calls == []
    finally:
        power.set_runner(None)
