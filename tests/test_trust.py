"""HTTPS help: the public certificate and /trust page, and the tool that makes the certificate."""
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from counterbalance.web import create_app

SCRIPT = Path(__file__).resolve().parent.parent / "cert" / "ensure_cert.sh"
needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")


def run_cert(tls, **env):
    e = {**os.environ, "CB_DETECT": "0", **env}
    e.pop("CB_HOSTS", None) if "CB_HOSTS" not in env else None
    r = subprocess.run(["sh", str(SCRIPT), str(tls)], env=e, capture_output=True, text=True, check=True)
    return r.stdout.strip(), r.stderr


def sans(path):
    out = subprocess.run(["openssl", "x509", "-in", str(path), "-noout", "-ext", "subjectAltName"], capture_output=True, text=True, check=True).stdout
    return out


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CB_MODE", "docker")
    monkeypatch.setenv("CB_TLS_DIR", str(tmp_path / "tls"))
    monkeypatch.setenv("CB_HTTP_PORT", "8080")
    monkeypatch.setenv("CB_HTTPS_PORT", "8443")
    app = create_app(str(tmp_path / "t.db"), today=date(2027, 1, 5)); app.testing = True
    return app.test_client()


def test_trust_page_needs_no_pin_and_says_so_when_https_is_not_set_up(client):
    r = client.get("/trust")                                   # no PIN set, nobody logged in
    assert r.status_code == 200 and "not set up" in r.get_data(as_text=True)
    assert client.get("/trust/ca.crt").status_code == 404


@needs_openssl
def test_certificate_is_served_and_the_page_lists_secure_addresses(client, tmp_path):
    run_cert(tmp_path / "tls", CB_HOSTS="bigboy.local,10.0.0.58")
    r = client.get("/trust/ca.crt")
    assert r.status_code == 200 and b"BEGIN CERTIFICATE" in r.data and b"PRIVATE" not in r.data
    assert "x509-ca-cert" in r.headers["Content-Type"] and "counterbalance-ca.crt" in r.headers["Content-Disposition"]
    html = client.get("/trust", environ_overrides={"HTTP_HOST": "10.0.0.58:8080"}).get_data(as_text=True)
    assert "https://10.0.0.58:8443" in html and "https://bigboy.local:8443" in html and "<svg" in html
    assert "private key" not in html.lower()


@needs_openssl
def test_an_address_the_certificate_does_not_cover_is_called_out(client, tmp_path):
    run_cert(tmp_path / "tls", CB_HOSTS="bigboy.local")
    html = client.get("/trust", environ_overrides={"HTTP_HOST": "192.168.5.5:8080"}).get_data(as_text=True)
    assert "is not on the certificate" in html


@needs_openssl
def test_ensure_cert_is_idempotent_and_reissues_when_addresses_change(tmp_path):
    tls = tmp_path / "tls"
    assert run_cert(tls, CB_HOSTS="a.local,10.0.0.5")[0] == "changed"
    first = (tls / "server.crt").read_bytes(); ca = (tls / "ca.crt").read_bytes()
    assert run_cert(tls, CB_HOSTS="a.local,10.0.0.5")[0] == "unchanged"
    assert (tls / "server.crt").read_bytes() == first
    assert run_cert(tls, CB_HOSTS="a.local,10.0.0.6")[0] == "changed"             # the Pi got a new address
    assert (tls / "ca.crt").read_bytes() == ca                                    # same authority: devices keep trusting it
    s = sans(tls / "server.crt")
    assert "IP Address:10.0.0.6" in s and "IP Address:10.0.0.5" not in s and "DNS:a.local" in s and "DNS:counterbalance.local" in s


@needs_openssl
def test_ensure_cert_refuses_public_names_and_addresses(tmp_path):
    tls = tmp_path / "tls"
    out, err = run_cert(tls, CB_HOSTS="bank.com,8.8.8.8,ok.local")
    s = sans(tls / "server.crt")
    assert "bank.com" not in s and "8.8.8.8" not in s and "ok.local" in s and "skipped bank.com" in err and "skipped 8.8.8.8" in err


@needs_openssl
def test_the_authority_cannot_sign_a_real_website(tmp_path):
    tls = tmp_path / "tls"; run_cert(tls)
    cnf = tmp_path / "x.cnf"
    cnf.write_text("[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=bank.com\n[ext]\nsubjectAltName=DNS:bank.com\n")
    sh = f"""cd {tmp_path} && openssl ecparam -name prime256v1 -genkey -noout -out x.key && openssl req -new -key x.key -config x.cnf -out x.csr &&
    openssl x509 -req -in x.csr -CA {tls}/ca.crt -CAkey {tls}/ca-private/ca.key -set_serial 9 -days 5 -extfile x.cnf -extensions ext -out x.crt &&
    openssl verify -CAfile {tls}/ca.crt x.crt"""
    r = subprocess.run(["sh", "-c", sh], capture_output=True, text=True)
    assert r.returncode != 0 and "permitted subtree violation" in r.stdout + r.stderr


@needs_openssl
def test_private_key_is_not_in_the_public_folder_when_a_separate_ca_dir_is_used(tmp_path):
    tls, ca = tmp_path / "tls", tmp_path / "ca"
    run_cert(tls, CB_CA_DIR=str(ca))
    assert (ca / "ca.key").exists() and not (tls / "ca.key").exists() and not list(tls.rglob("ca.key"))


# ---------------------------------------------------------------- /connect (what the photo QR code opens)
def test_connect_goes_straight_on_when_https_is_not_set_up(client):
    r = client.get("/connect?to=/photos/add")
    assert r.status_code == 302 and r.headers["Location"].endswith("/photos/add")


def test_connect_never_redirects_off_site(client):
    for bad in ("//evil.example/x", "https://evil.example", "javascript:alert(1)"):
        r = client.get("/connect", query_string={"to": bad})
        assert r.status_code == 302 and r.headers["Location"].endswith("/") and "evil" not in r.headers["Location"]


@needs_openssl
def test_connect_checks_trust_then_carries_on_over_https(client, tmp_path):
    run_cert(tmp_path / "tls", CB_HOSTS="10.0.0.58")
    html = client.get("/connect?to=/photos/add", environ_overrides={"HTTP_HOST": "10.0.0.58:8080"}).get_data(as_text=True)
    assert "https://10.0.0.58:8443" in html and "/photos/add" in html and "I installed it" in html and "Continue without HTTPS" in html
    assert "Android phone or tablet" in html                                      # the install steps are right on this page
    # an address the certificate does not cover cannot be offered over https: carry on with plain http
    assert client.get("/connect?to=/photos/add", environ_overrides={"HTTP_HOST": "192.168.9.9:8080"}).status_code == 302


@needs_openssl
def test_the_qr_code_always_uses_the_http_address_even_when_the_tablet_is_on_https(app_with_pin):
    app, tls = app_with_pin
    cl = app.test_client()
    cl.post("/login", data=dict(pin="2468", next="/"), base_url="https://10.0.0.58:8443")
    html = cl.get("/photos", base_url="https://10.0.0.58:8443").get_data(as_text=True)
    assert "http://10.0.0.58:8080/connect?to=/photos/add" in html and "https://10.0.0.58:8443/connect" not in html


@pytest.fixture
def app_with_pin(tmp_path, monkeypatch):
    monkeypatch.setenv("CB_MODE", "docker")
    monkeypatch.setenv("CB_TLS_DIR", str(tmp_path / "tls"))
    monkeypatch.setenv("CB_HTTP_PORT", "8080"); monkeypatch.setenv("CB_HTTPS_PORT", "8443")
    app = create_app(str(tmp_path / "t.db"), today=date(2027, 1, 5)); app.testing = True
    app.test_client().post("/setup-pin", data=dict(pin="2468", again="2468"))
    return app, tmp_path / "tls"
