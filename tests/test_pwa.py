import json
import pytest
from counterbalance.web import create_app


@pytest.fixture
def client(tmp_path, nm):
    a = create_app(str(tmp_path / "a.db"))
    a.testing = True
    return a.test_client()


def test_manifest_and_worker_are_public(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200
    m = json.loads(r.data)
    assert m["display"] == "standalone" and m["start_url"] == "/"
    assert {i["sizes"] for i in m["icons"]} >= {"192x192", "512x512"}
    w = client.get("/sw.js")
    assert w.status_code == 200 and "javascript" in w.mimetype
    assert client.get("/static/icon-192.png").status_code == 200


def test_pages_link_manifest(client):
    assert b'rel="manifest"' in client.get("/setup-pin").data


def test_hard_refresh_button_is_wired_next_to_company_mode(client):
    from pathlib import Path
    base = (Path(__file__).resolve().parent.parent / "counterbalance" / "templates" / "base.html").read_text()
    assert base.index('id="companybtn"') < base.index('id="refreshbtn"') < base.index('id="soundpill"')
    assert 'onclick="hardRefresh(this)"' in base
    js = client.get("/static/app.js").get_data(as_text=True)
    assert "async function hardRefresh" in js and "caches.delete" in js and "unregister()" in js and "location.reload()" in js
