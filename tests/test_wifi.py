import time
import pytest
from counterbalance import wifi, wifi_watchdog as wd
from counterbalance.web import create_app

HOT = {"environ_overrides": {"REMOTE_ADDR": "10.42.0.7"}}


def test_split_terse_handles_escaped_colons():
    assert wifi.split_terse(r"My\:Net:80:WPA2: ") == ["My:Net", "80", "WPA2", " "]


def test_scan_dedupes_sorts_and_flags(nm):
    nets = wifi.scan()
    assert [n["ssid"] for n in nets] == ["HomeNet", "Neighbor:5G", "OpenCafe"]
    assert nets[0]["signal"] == 80 and nets[0]["in_use"] and nets[0]["secure"]
    assert not nets[2]["secure"]


def test_validate():
    assert wifi.validate("", "x") and wifi.validate("a" * 33, "") and wifi.validate("Home", "short")
    assert wifi.validate("Home", "password1") is None and wifi.validate("Cafe", "") is None


def test_join_messages(nm):
    assert wifi.join("Home", "goodpassword")[0]
    assert nm.connected_to == "Home"
    nm.fail_join = "Error: Connection activation failed: (7) Secrets were required, but not provided."
    assert wifi.join("Home", "badpassword") == (False, "The Wi-Fi password was not accepted.")
    nm.fail_join = "Error: No network with SSID 'x' found."
    assert "not found" in wifi.join("x", "password1")[1]
    assert wifi.join("Home", "short")[0] is False


def test_password_never_goes_through_a_shell(nm):
    wifi.join("a b; rm -rf /", "pass word;1")
    call = next(c for c in nm.calls if c[:3] == ["device", "wifi", "connect"])
    assert call[3] == "a b; rm -rf /" and "pass word;1" in call            # separate argv items, no shell involved


def test_status_normal_and_hotspot(nm):
    st = wifi.status(0)
    assert st["connected"] and st["ssid"] == "HomeNet" and st["ip"] == "192.168.1.50" and not st["hotspot"]
    nm.hotspot_up = True
    st = wifi.status(0)
    assert st["hotspot"] and not st["connected"] and st["ssid"] == "CounterBalance-Setup"


def test_hotspot_config_generated_once(tmp_path):
    a = wifi.hotspot_config(tmp_path / "h.json")
    b = wifi.hotspot_config(tmp_path / "h.json")
    assert a == b and len(a["password"]) == 8 and a["ssid"] == "CounterBalance-Setup"
    assert oct((tmp_path / "h.json").stat().st_mode & 0o777) == "0o600"


def test_watchdog_decisions():
    base = dict(connected=False, hotspot=False)
    assert wd.decide(1000, dict(connected=True, hotspot=False), 1000, 0) is None
    assert wd.decide(1050, base, 1000, 0) is None                        # inside the 90s grace
    assert wd.decide(1091, base, 1000, 0) == "start_hotspot"
    assert wd.decide(1100, dict(connected=False, hotspot=True), 1000, 1000) is None
    assert wd.decide(1181, dict(connected=False, hotspot=True), 1000, 1000) == "retry_saved"


@pytest.fixture
def app(tmp_path, nm):
    a = create_app(str(tmp_path / "w.db"))
    a.testing = True
    return a


def test_setup_hotspot_client_sees_only_wifi_setup(app, nm):
    nm.hotspot_up, nm.connected_to = True, None
    wifi.status(0)
    c = app.test_client()
    r = c.get("/", **HOT)
    assert r.status_code == 302 and "/wifi" in r.headers["Location"]
    page = c.get("/wifi", **HOT)
    assert page.status_code == 200 and "Connect to your home Wi-Fi" in page.get_data(as_text=True)
    assert c.get("/wifi/scan", **HOT).get_json()["networks"]
    assert c.get("/balances", **HOT).status_code == 302
    assert c.post("/obligations", data={}, **HOT).status_code == 403


def test_normal_lan_client_cannot_use_wifi_without_pin(app, nm):
    c = app.test_client()
    r = c.get("/wifi")                                                    # no PIN yet -> setup-pin; never open
    assert r.status_code == 302 and "/setup-pin" in r.headers["Location"]
    c.post("/setup-pin", data=dict(pin="1234", again="1234"))
    other = app.test_client()
    assert other.get("/wifi/scan").status_code == 401
    assert other.post("/wifi/join", data=dict(ssid="X", password="password1")).status_code == 401
    spoof = app.test_client()
    assert spoof.get("/wifi", environ_overrides={"REMOTE_ADDR": "10.42.0.9"}).status_code == 302   # hotspot is not up: not trusted


def test_join_flow_updates_result(app, nm):
    c = app.test_client()
    c.post("/setup-pin", data=dict(pin="1234", again="1234"))
    assert c.post("/wifi/join", data=dict(ssid="Home", password="short")).status_code == 400
    assert c.post("/wifi/join", data=dict(ssid="NewNet", password="goodpassword")).get_json()["ok"]
    for _ in range(40):
        if wifi.RESULT["state"] != "working":
            break
        time.sleep(0.1)
    assert c.get("/wifi/result").get_json()["state"] == "ok" and nm.connected_to == "NewNet"


def test_wifi_failure_falls_back(app, nm, monkeypatch):
    monkeypatch.setattr(wifi.time, "sleep", lambda s: None)
    nm.fail_join = "Error: Secrets were required"
    wifi.join_async("Home", "wrongpassword", delay=0)
    for _ in range(40):
        if wifi.RESULT["state"] != "working":
            break
        time.sleep(0.05)
    assert wifi.RESULT["state"] == "failed" and "password" in wifi.RESULT["message"]
    assert ["connection", "up", "HomeNet", "ifname", "wlan0"] in nm.calls   # went back to a saved network


def test_hotspot_is_plain_wpa2(nm):
    assert wifi.hotspot_start("CounterBalance-Setup", "secretpw")
    cfg = " ".join(nm.hotspot_cfg)
    assert "wifi-sec.key-mgmt wpa-psk" in cfg and "wifi-sec.pmf disable" in cfg and "sae" not in cfg.lower()
    assert "ipv4.method shared" in cfg and nm.hotspot_up


def test_captive_portal_probes_redirect_on_hotspot_but_404_on_lan(app, nm):
    nm.hotspot_up, nm.connected_to = True, None
    wifi.status(0)
    c = app.test_client()
    for path in ("/generate_204", "/hotspot-detect.html", "/connecttest.txt", "/anything/else"):
        r = c.get(path, **HOT)
        assert r.status_code == 302 and "/wifi" in r.headers["Location"], path
    nm.hotspot_up, nm.connected_to = False, "HomeNet"
    wifi.status(0)
    assert app.test_client().get("/generate_204").status_code == 404
