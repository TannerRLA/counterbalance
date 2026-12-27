"""Pay schedules: expected paychecks, weekend rules, the 3-day update reminder, and never resurrecting skipped/moved ones."""
from datetime import date
import pytest
from counterbalance import service as svc
from counterbalance.db import connect
from counterbalance.web import create_app


def dates(freq, anchor, d1, d2, wk, month):
    return [(n.isoformat(), p.isoformat()) for n, p in svc.schedule_dates(freq, anchor, d1, d2, wk, month)]


def test_weekly_and_biweekly_keep_their_rhythm_across_months():
    assert [p for _, p in dates("weekly", "2027-01-08", None, None, "before", "2027-01")] == ["2027-01-08", "2027-01-15", "2027-01-22", "2027-01-29"]
    assert [p for _, p in dates("weekly", "2027-01-08", None, None, "before", "2027-02")] == ["2027-02-05", "2027-02-12", "2027-02-19", "2027-02-26"]
    bi = [p for m in ("2027-01", "2027-02", "2027-03") for _, p in dates("biweekly", "2027-01-08", None, None, "before", m)]
    assert bi == ["2027-01-08", "2027-01-22", "2027-02-05", "2027-02-19", "2027-03-05", "2027-03-19"]


def test_anchor_in_the_past_still_lands_on_the_rhythm():
    assert [p for _, p in dates("biweekly", "2026-12-04", None, None, "before", "2027-01")] == ["2027-01-01", "2027-01-15", "2027-01-29"]


def test_semimonthly_last_day_and_weekend_rules():
    # Jan 31 2027 is a Sunday, Feb 28 2027 is a Sunday
    assert dates("semimonthly", "2027-01-01", 15, 31, "before", "2027-01") == [("2027-01-15", "2027-01-15"), ("2027-01-31", "2027-01-29")]
    assert dates("semimonthly", "2027-01-01", 15, 31, "after", "2027-01") == [("2027-01-15", "2027-01-15"), ("2027-01-31", "2027-02-01")]
    assert dates("semimonthly", "2027-01-01", 15, 31, "same", "2027-01")[1] == ("2027-01-31", "2027-01-31")
    assert dates("semimonthly", "2027-01-01", 15, 31, "before", "2027-02")[1] == ("2027-02-28", "2027-02-26")     # 31 clamps to the last day first
    assert dates("monthly", "2028-01-01", 31, None, "same", "2028-02") == [("2028-02-29", "2028-02-29")]           # leap year


def test_monthly_respects_the_start_date_and_dedupes_equal_days():
    assert dates("monthly", "2027-01-20", 15, None, "before", "2027-01") == []                                     # Jan 15 is before the start
    assert dates("monthly", "2027-01-20", 15, None, "before", "2027-02") == [("2027-02-15", "2027-02-15")]
    assert len(dates("semimonthly", "2027-01-01", 10, 10, "before", "2027-01")) == 1


@pytest.fixture
def app_con(tmp_path):
    db = str(tmp_path / "p.db")
    con = connect(db)
    svc.set_setting(con, "tracking_start", "2027-01")
    app = create_app(db, today=date(2027, 1, 5)); app.testing = True
    c = app.test_client()
    assert c.post("/setup-pin", data=dict(pin="2468", again="2468")).status_code == 302
    return c, connect(db)


def test_create_schedule_fills_a_year_and_is_idempotent(app_con):
    c, con = app_con
    sid = svc.create_schedule(con, "Sam", "biweekly", 210000, "2027-01-08", today=date(2027, 1, 5))
    n = con.execute("SELECT COUNT(*) FROM income_items WHERE schedule_id=?", (sid,)).fetchone()[0]
    assert 26 <= n <= 28 and con.execute("SELECT COUNT(*) FROM income_items WHERE schedule_id=? AND confirmed=0", (sid,)).fetchone()[0] == n
    svc.fill_year(con, date(2027, 1, 5))
    assert con.execute("SELECT COUNT(*) FROM income_items WHERE schedule_id=?", (sid,)).fetchone()[0] == n


def test_weekend_payday_that_moves_into_the_previous_month_shows_up_there(app_con):
    c, con = app_con
    svc.create_schedule(con, "Sam", "monthly", 300000, "2027-01-01", 1, None, "before", today=date(2027, 1, 5))
    svc.materialize_schedules(con, "2027-07")
    r = con.execute("SELECT month, pay_date, sched_date FROM income_items WHERE sched_date='2027-08-01'").fetchone()
    assert (r["month"], r["pay_date"]) == ("2027-07", "2027-07-30")                                                   # Aug 1 is a Sunday


def test_skipped_and_moved_paychecks_stay_skipped_and_moved(app_con):
    c, con = app_con
    sid = svc.create_schedule(con, "Sam", "biweekly", 200000, "2027-01-08", today=date(2027, 1, 5))
    rows = con.execute("SELECT id, pay_date FROM income_items WHERE schedule_id=? ORDER BY pay_date", (sid,)).fetchall()
    before = len(rows)
    assert c.post(f"/income/{rows[1]['id']}/delete", data={"stop": "0"}).status_code == 200          # skip Jan 22
    assert c.post(f"/income/{rows[2]['id']}", data=dict(name="Sam", amount="2000", pay_date="2027-02-04")).status_code == 200   # moved a day early
    svc.fill_year(con, date(2027, 1, 5))
    pds = [r[0] for r in con.execute("SELECT pay_date FROM income_items WHERE schedule_id=? ORDER BY pay_date", (sid,))]
    assert len(pds) == before - 1 and "2027-01-22" not in pds and "2027-02-04" in pds and "2027-02-05" not in pds


def test_reminder_window_is_three_days_before_until_confirmed(app_con):
    c, con = app_con
    svc.create_schedule(con, "Sam", "monthly", 250000, "2027-01-01", 8, None, "same", today=date(2027, 1, 1))   # Jan 8 2027 (Fri)
    iid = con.execute("SELECT id FROM income_items WHERE pay_date='2027-01-08'").fetchone()[0]
    al = lambda d: svc.income_alerts(con, d, 3)
    assert al(date(2027, 1, 4)) == []                                                                                # 4 days out: too early
    a = al(date(2027, 1, 5))
    assert len(a) == 1 and a[0]["when"] == "in 3 days"
    assert al(date(2027, 1, 8))[0]["when"] == "today"
    assert al(date(2027, 1, 10))[0]["when"] == "2 days ago"                                                          # stays until confirmed
    assert al(date(2027, 1, 23)) == []                                                                               # not forever
    assert c.post(f"/income/{iid}", data=dict(name="Sam", amount="2412.55", pay_date="2027-01-08")).status_code == 200   # confirm with the real amount
    assert al(date(2027, 1, 8)) == []
    assert con.execute("SELECT amount, confirmed FROM income_items WHERE id=?", (iid,)).fetchone()[:] == (241255, 1)


def test_banner_shows_on_every_page_three_days_before(tmp_path):
    db = str(tmp_path / "b.db"); con = connect(db); svc.set_setting(con, "tracking_start", "2027-01")
    svc.create_schedule(con, "Sam", "monthly", 250000, "2027-01-01", 8, None, "same", today=date(2027, 1, 5))
    app = create_app(db, today=date(2027, 1, 5)); app.testing = True
    c = app.test_client(); c.post("/setup-pin", data=dict(pin="2468", again="2468"))
    for u in ("/month/2027-01", "/balances", "/pay"):
        h = c.get(u).get_data(as_text=True)
        assert "PAY CHECK" in h and "Update pay" in h and "$2,500" in h, u
    app2 = create_app(db, today=date(2027, 1, 3)); app2.testing = True
    c2 = app2.test_client(); c2.post("/login", data=dict(pin="2468"))
    assert "PAY CHECK" not in c2.get("/month/2027-01").get_data(as_text=True)                                         # 5 days out


def test_sched_amount_change_flows_to_later_expected_only(app_con):
    c, con = app_con
    sid = svc.create_schedule(con, "Sam", "biweekly", 200000, "2027-01-08", today=date(2027, 1, 5))
    ids = [r[0] for r in con.execute("SELECT id FROM income_items WHERE schedule_id=? ORDER BY pay_date", (sid,))]
    c.post(f"/income/{ids[2]}", data=dict(name="Sam", amount="2100", pay_date="2027-02-05"))                         # confirm #3 at 2100
    c.post(f"/income/{ids[0]}", data=dict(name="Sam", amount="2300", pay_date="2027-01-08", future="sched"))        # #1 says: use 2300 going forward
    amts = [r[0] for r in con.execute("SELECT amount FROM income_items WHERE schedule_id=? ORDER BY pay_date", (sid,))]
    assert amts[0] == 230000 and amts[1] == 230000 and amts[2] == 210000 and amts[3] == 230000                       # confirmed #3 untouched
    assert con.execute("SELECT amount FROM pay_schedules WHERE id=?", (sid,)).fetchone()[0] == 230000


def test_edit_schedule_replans_unconfirmed_and_remove_keeps_confirmed(app_con):
    c, con = app_con
    sid = svc.create_schedule(con, "Sam", "biweekly", 200000, "2027-01-08", today=date(2027, 1, 5))
    first = con.execute("SELECT id FROM income_items WHERE schedule_id=? ORDER BY pay_date LIMIT 1", (sid,)).fetchone()[0]
    c.post(f"/income/{first}", data=dict(name="Sam", amount="2222", pay_date="2027-01-08"))                           # confirmed
    r = c.post(f"/schedules/{sid}", data=dict(name="Sam", freq="weekly", amount="1000", anchor="2027-01-08", weekend="before"))
    assert r.status_code == 200
    con = connect(str(con.execute("PRAGMA database_list").fetchone()[2]))
    rows = con.execute("SELECT amount, confirmed, pay_date FROM income_items WHERE schedule_id=? ORDER BY pay_date", (sid,)).fetchall()
    assert rows[0]["confirmed"] == 1 and rows[0]["amount"] == 222200                                                 # kept
    assert rows[1]["pay_date"] == "2027-01-15" and rows[1]["amount"] == 100000                                       # now weekly
    assert c.post(f"/schedules/{sid}/delete").status_code == 200
    con = connect(str(con.execute("PRAGMA database_list").fetchone()[2]))
    left = con.execute("SELECT confirmed, schedule_id FROM income_items").fetchall()
    assert len(left) == 1 and left[0]["confirmed"] == 1 and left[0]["schedule_id"] is None


def test_schedule_validation_and_pages(app_con):
    c, _ = app_con
    ok = dict(name="Sam", freq="semimonthly", amount="1500", anchor="2027-01-01", day1="15", day2="31", weekend="before")
    for bad in (dict(ok, freq="daily"), dict(ok, amount="0"), dict(ok, name=" "), dict(ok, anchor="nope"), dict(ok, day2=""), dict(ok, day2="15"),
                dict(ok, day1="0"), dict(ok, weekend="never")):
        assert c.post("/schedules", data=bad).status_code == 400, bad
    assert c.post("/schedules", data=ok).status_code == 200
    for u in ("/pay", "/pay/2028", "/sheet/schedule", "/sheet/schedule?id=1", "/month/2027-01", "/start?step=income"):
        assert c.get(u).status_code == 200, u
    j = c.get("/api/schedule/preview?freq=weekly&anchor=2027-01-08").get_json()
    assert j["dates"][:2] == ["Fri Jan 8", "Fri Jan 15"]
    assert c.get("/api/schedule/preview?freq=bogus&anchor=x").get_json() == {"dates": []}


def test_nth_weekday_each_month_including_last():
    # Jan 2027: first Friday = Jan 1, last Friday = Jan 29; Feb last Friday = Feb 26; Mar 2027 last Wednesday = Mar 31
    f = lambda n, wd, m: [p for _, p in dates("monthly", "2027-01-01", None, None, "before", m)] if False else [p.isoformat() for _, p in svc.schedule_dates("monthly", "2027-01-01", None, None, "before", m, n, wd)]
    assert f(1, 4, "2027-01") == ["2027-01-01"] and f(5, 4, "2027-01") == ["2027-01-29"]
    assert f(5, 4, "2027-02") == ["2027-02-26"] and f(5, 2, "2027-03") == ["2027-03-31"]
    assert f(2, 0, "2027-02") == ["2027-02-08"]                                       # second Monday
    assert f(1, 4, "2026-12") == []                                                   # before the start


def test_schedule_labels_read_like_a_person_would_say_them(app_con):
    c, con = app_con
    mk = lambda **k: dict(dict(freq="biweekly", anchor="2027-01-06", day1=None, day2=None, nth=None, weekday=None), **k)
    assert svc.schedule_label(mk()) == "Every other Wednesday"
    assert svc.schedule_label(mk(freq="weekly")) == "Every Wednesday"
    assert svc.schedule_label(mk(freq="semimonthly", day1=15, day2=31)) == "Twice a month, on the 15th and the last day"
    assert svc.schedule_label(mk(freq="monthly", day1=1)) == "Once a month, on the 1st"
    assert svc.schedule_label(mk(freq="monthly", nth=5, weekday=4)) == "Once a month, on the last Friday"


def test_every_two_weeks_needs_only_the_next_payday_and_fills_the_year(app_con):
    c, con = app_con
    # exactly what the form posts for "every two weeks": no day-of-month, no weekday, just the next payday
    r = c.post("/schedules", data=dict(name="Me", freq="biweekly", amount="2000", anchor="2027-01-06", weekend="before"))
    assert r.status_code == 200
    pds = [r[0] for r in connect(str(con.execute("PRAGMA database_list").fetchone()[2])).execute("SELECT pay_date FROM income_items ORDER BY pay_date")]
    assert pds[0] == "2027-01-06" and pds[1] == "2027-01-20" and 26 <= len(pds) <= 28
    assert all(date.fromisoformat(d).weekday() == 2 for d in pds)                      # every one a Wednesday


def test_nothing_is_assumed_when_posting_a_schedule(app_con):
    c, _ = app_con
    base = dict(name="Me", amount="1000", weekend="before")
    assert c.post("/schedules", data=dict(base, freq="biweekly")).status_code == 400                       # no next payday
    assert c.post("/schedules", data=dict(base, freq="monthly")).status_code == 400                        # no mode/day chosen
    assert c.post("/schedules", data=dict(base, freq="monthly", mode="weekday", nth="5")).status_code == 400   # weekday missing
    assert c.post("/schedules", data=dict(base, freq="monthly", mode="weekday", nth="9", weekday="4")).status_code == 400
    assert c.post("/schedules", data=dict(base, freq="semimonthly", day1="15")).status_code == 400
    assert c.post("/schedules", data=dict(base, freq="monthly", mode="weekday", nth="5", weekday="4")).status_code == 200
    assert c.post("/schedules", data=dict(base, name="Other", freq="monthly", mode="date", day1="1")).status_code == 200


def test_preview_waits_for_the_needed_choices(app_con):
    c, _ = app_con
    assert c.get("/api/schedule/preview?freq=biweekly").get_json() == {"dates": []}
    assert c.get("/api/schedule/preview?freq=monthly&mode=weekday&nth=5").get_json() == {"dates": []}
    assert c.get("/api/schedule/preview?freq=monthly&mode=weekday&nth=5&weekday=4").get_json()["dates"][0] == "Fri Jan 29"
    assert c.get("/api/schedule/preview?freq=semimonthly&day1=15").get_json() == {"dates": []}


def test_last_business_day_of_the_month():
    # Dec 31 2026 is a Thursday; Jan 31 2027 and Feb 28 2027 are Sundays; Apr 30 2027 is a Friday; May 31 2027 is a Monday
    for month, want in (("2026-12", "2026-12-31"), ("2027-01", "2027-01-29"), ("2027-02", "2027-02-26"), ("2027-04", "2027-04-30"), ("2027-05", "2027-05-31"),
                        ("2028-04", "2028-04-28")):                       # Apr 30 2028 is a Sunday
        assert dates("monthly", "2026-01-01", 32, None, "after", month) == [(want, want)], month       # the weekend rule is ignored
    # twice a month: the 15th (moved off a weekend by the rule) and the last business day
    assert dates("semimonthly", "2027-01-01", 15, 32, "before", "2027-01") == [("2027-01-15", "2027-01-15"), ("2027-01-29", "2027-01-29")]
    may = dates("semimonthly", "2027-05-01", 15, 32, "before", "2027-05")
    assert may == [("2027-05-15", "2027-05-14"), ("2027-05-31", "2027-05-31")]                          # May 15 2027 is a Saturday
    assert dates("monthly", "2027-02-27", 32, None, "same", "2027-02") == []                            # never before the start date
    assert dates("monthly", "2027-02-26", 32, None, "same", "2027-02") == [("2027-02-26", "2027-02-26")]


def test_last_business_day_through_the_form_and_label(app_con):
    c, con = app_con
    base = dict(name="Me", amount="3000", anchor="2027-01-01", weekend="before")
    assert c.post("/schedules", data=dict(base, freq="monthly", mode="date", day1="32")).status_code == 200
    assert c.post("/schedules", data=dict(base, freq="semimonthly", day1="15", day2="32")).status_code == 200
    assert c.post("/schedules", data=dict(base, freq="semimonthly", day1="32", day2="32")).status_code == 400
    assert c.post("/schedules", data=dict(base, freq="monthly", mode="date", day1="33")).status_code == 400
    labels = [svc.schedule_label(r) for r in connect(con.execute("PRAGMA database_list").fetchone()[2]).execute("SELECT * FROM pay_schedules ORDER BY id")]
    assert labels == ["Once a month, on the last business day", "Twice a month, on the 15th and the last business day"]
    j = c.get("/api/schedule/preview?freq=monthly&mode=date&day1=32&anchor=2027-01-01").get_json()
    assert j["dates"][0] == "Fri Jan 29"
    assert b"Last business day" in c.get("/sheet/schedule").data
