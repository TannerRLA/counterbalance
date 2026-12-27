from datetime import date
import pytest
from counterbalance import service as svc, projection
from counterbalance.db import connect


@pytest.fixture
def con():
    return connect(":memory:")


def test_clamp_and_shift():
    assert svc.clamp_day("2027-02", 31) == date(2027, 2, 28)
    assert svc.clamp_day("2028-02", 31) == date(2028, 2, 29)
    assert svc.shift_month("2026-12", 1) == "2027-01"
    assert svc.shift_month("2026-01", -1) == "2025-12"


def test_alert_boundaries():
    t = date(2026, 12, 22)
    assert svc.alert_state("2026-12-26", False, t)[0] == ""          # 4 days out
    assert svc.alert_state("2026-12-25", False, t) == ("yellow", "Due in 3 days")
    assert svc.alert_state("2026-12-23", False, t) == ("yellow", "Due in 1 day")
    assert svc.alert_state("2026-12-22", False, t) == ("red", "Due today")
    assert svc.alert_state("2026-12-21", False, t) == ("red", "Overdue 1 day")
    assert svc.alert_state("2026-12-01", False, t) == ("red", "Overdue 21 days")
    assert svc.alert_state("2026-12-01", True, t)[0] == "paid"
    assert svc.alert_state("2026-12-25", False, t, lead_days=2)[0] == ""


def test_generation_idempotent_and_clamped(con):
    con.execute("INSERT INTO bill_templates(name,amount,due_day,pay_day) VALUES('Rent',227500,31,31)")
    con.execute("INSERT INTO bill_templates(name,amount,due_day,pay_day,active) VALUES('Old',100,5,5,0)")
    assert svc.generate_month(con, "2027-02") == 1
    assert svc.generate_month(con, "2027-02") == 0
    r = svc.month_rows(con, "2027-02")
    assert len(r) == 1 and r[0]["due_date"] == "2027-02-28"


def test_mark_paid_and_totals(con):
    oid = svc.add_obligation(con, "2026-12", "Dentist", 15000, "2026-12-10", kind="other")
    svc.add_obligation(con, "2026-12", "Gas", 30000, "2026-12-31", kind="bill")
    svc.mark_paid(con, oid, True, date(2026, 12, 11))
    t = svc.month_totals(svc.month_rows(con, "2026-12"))
    assert (t["due"], t["paid"], t["left"], t["open"]) == (45000, 15000, 30000, 1)
    svc.mark_paid(con, oid, False, date(2026, 12, 11))
    assert svc.month_totals(svc.month_rows(con, "2026-12"))["paid"] == 0


def test_remove_this_month_vs_stop_repeating(con):
    oid = svc.add_obligation(con, "2026-12", "Wifi", 9500, "2026-12-10", kind="bill", repeat=True)
    svc.remove_obligation(con, oid)
    assert con.execute("SELECT active FROM bill_templates WHERE name='Wifi'").fetchone()[0] == 1
    oid2 = svc.add_obligation(con, "2027-01", "Wifi2", 9500, "2027-01-10", kind="bill", repeat=True)
    svc.remove_obligation(con, oid2, stop_repeating=True)
    assert con.execute("SELECT active FROM bill_templates WHERE name='Wifi2'").fetchone()[0] == 0


def test_balance_snapshots_latest_wins(con):
    a = con.execute("INSERT INTO accounts(name,kind,apr,payment) VALUES('X','card',.2,5000)").lastrowid
    svc.record_balance(con, a, 100000, "2026-12-01")
    svc.record_balance(con, a, 90000, "2026-12-10")
    svc.record_balance(con, a, 95000, "2026-12-10")   # same day, later id wins
    assert svc.current_balance(con, a) == 95000
    assert svc.estimate_balance_after(100000, 0.24, 5000) == 97000


def test_projection_hand_computed():
    # $1,000 at 12% APR, $100/mo: month 1 interest = 10.00, balance after pay = 910.00
    r = projection.simulate([dict(name="A", balance=100000, apr=0.12, payment=10000)], 10000, "avalanche")
    assert abs(r["series"][0] - 91000) < 1
    assert r["paid_off"] and 10 <= r["months"] <= 11
    zero = projection.simulate([dict(name="A", balance=50000, apr=0.0, payment=10000)], 10000, "planned")
    assert zero["months"] == 5 and zero["total_interest"] == 0


def test_projection_avalanche_beats_snowball_on_interest():
    accts = [dict(name="hi", balance=300000, apr=0.35, payment=5000), dict(name="lo", balance=100000, apr=0.05, payment=5000)]
    av = projection.simulate(accts, 40000, "avalanche")
    sn = projection.simulate(accts, 40000, "snowball")
    assert av["total_interest"] <= sn["total_interest"]


def test_migrations_are_idempotent(tmp_path):
    p = str(tmp_path / "a.db")
    connect(p).close()
    c = connect(p)
    assert c.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == len(list((__import__("pathlib").Path(__import__("counterbalance").__file__).parent / "migrations").glob("*.sql")))


def test_removed_bill_not_resurrected(con):
    con.execute("INSERT INTO bill_templates(name,amount,due_day,pay_day) VALUES('Rent',227500,31,31)")
    svc.generate_month(con, "2027-03")
    svc.remove_obligation(con, svc.month_rows(con, "2027-03")[0]["id"])
    assert svc.generate_month(con, "2027-03") == 0
    assert svc.month_rows(con, "2027-03") == []


def test_due_near_picks_nearest_lender_date():
    assert svc.due_near(date(2026, 12, 31), 1) == date(2027, 1, 1)     # month-end payday funds the 1st
    assert svc.due_near(date(2026, 12, 10), 4) == date(2026, 12, 4)    # paying after the lender's date is late, and alerts
    assert svc.due_near(date(2026, 12, 10), 12) == date(2026, 12, 12)
    assert svc.due_near(date(2026, 12, 10), None) == date(2026, 12, 10)
    assert svc.due_near(date(2027, 1, 30), 31) == date(2027, 1, 31)
