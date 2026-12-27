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
