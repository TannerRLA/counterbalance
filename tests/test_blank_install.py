"""A brand-new install (the Docker case): no workbook, no Pi. Every page must work from an empty database."""
from datetime import date
import pytest
from counterbalance.web import create_app


@pytest.fixture
def blank(tmp_path, monkeypatch):
    monkeypatch.setenv("CB_MODE", "docker")
    app = create_app(str(tmp_path / "blank.db"), today=date(2027, 1, 5))
    app.testing = True
    c = app.test_client()
    assert c.get("/").headers["Location"].endswith("/setup-pin")
    assert c.post("/setup-pin", data=dict(pin="2468", again="2468")).status_code == 302
    return c


def test_every_page_renders_empty(blank):
    urls = ["/", "/month/2027-01", "/quarter", "/history", "/balances", "/projection", "/settings", "/recurring", "/healthz",
            "/sheet/obligation?month=2027-01", "/sheet/account", "/sheet/template"] + \
           [f"/start?step={s}" for s in ("welcome", "connect", "bills", "debts", "catchup", "balances", "income", "done")]
    for u in urls:
        assert blank.get(u, follow_redirects=True).status_code == 200, u


def test_pi_only_settings_are_hidden_in_docker_mode(blank):
    html = blank.get("/settings").get_data(as_text=True)
    assert "Support access" not in html and "Change</a>" not in html.split("Wi-Fi")[0] and "Wi-Fi" not in html.split("<main")[1]


def test_first_run_flow_from_nothing(blank):
    """Add a bill and a debt through the same forms the wizard uses, then the month shows them."""
    assert blank.post("/accounts", data=dict(name="Visa", balance="1200", limit="5000", apr="24.99", payment="75", due_day="15", add_payment="1",
                                             month="2027-01", pay_date="2027-01-10")).status_code == 200
    assert blank.post("/obligations", data=dict(month="2027-01", name="Rent", amount="1500", kind="bill", pay_date="2027-01-01", due_date="2027-01-01", repeat="monthly")).status_code == 200
    html = blank.get("/month/2027-01").get_data(as_text=True)
    assert "Visa" in html and "Rent" in html
    assert "Rent" in blank.get("/month/2027-02").get_data(as_text=True)          # the repeating bill carries forward
    assert "Visa" in blank.get("/balances").get_data(as_text=True)


def test_appearance_setting_defaults_to_automatic_and_applies_everywhere(blank):
    assert 'data-theme="auto"' in blank.get("/settings").get_data(as_text=True)
    assert blank.post("/settings", data=dict(theme="dark")).status_code == 200
    for u in ("/settings", "/month/2027-01", "/start?step=welcome"):
        assert 'data-theme="dark"' in blank.get(u, follow_redirects=True).get_data(as_text=True), u
    assert blank.post("/settings", data=dict(theme="light")).status_code == 200
    assert 'data-theme="light"' in blank.get("/settings").get_data(as_text=True)


def test_appearance_setting_rejects_unknown_values(blank):
    assert blank.post("/settings", data=dict(theme="purple")).status_code == 400
    assert 'data-theme="auto"' in blank.get("/settings").get_data(as_text=True)


def test_lock_screen_follows_the_chosen_appearance(blank):
    blank.post("/settings", data=dict(theme="dark"))
    anon = blank.application.test_client()
    assert 'data-theme="dark"' in anon.get("/login").get_data(as_text=True)
