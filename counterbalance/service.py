"""Business logic. No Flask here, so it is unit-testable and reusable by the CLI."""
import calendar
from datetime import date, datetime, timedelta


def dollars(cents):
    return f"${cents/100:,.0f}" if cents % 100 == 0 else f"${cents/100:,.2f}"


def to_cents(text):
    s = str(text).replace("$", "").replace(",", "").strip()
    return int(round(float(s) * 100)) if s else 0


def month_of(d):
    return f"{d.year:04d}-{d.month:02d}"


def clamp_day(month, day):
    y, m = map(int, month.split("-"))
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def due_near(pay, due_day):
    """Real due date for an item funded on `pay`: the occurrence of the lender's `due_day` nearest the payday.
    A Dec 31 payday for a 'due on the 1st' bill means Jan 1; a Dec 10 payday for a 'due on the 7th' bill
    means Dec 7, which is genuinely 3 days late and should alert."""
    if not due_day:
        return pay
    cands = [clamp_day(shift_month(month_of(pay), k), due_day) for k in (-1, 0, 1)]
    return min(cands, key=lambda d: abs((d - pay).days))


def shift_month(month, n):
    y, m = map(int, month.split("-"))
    i = y * 12 + (m - 1) + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def get_setting(con, key, default=None):
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def tracking_start(con):
    return get_setting(con, "tracking_start", "2027-01")


def set_setting(con, key, value):
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    con.commit()


# ---------- monthly generation ----------
def generate_month(con, month, force=False):
    """Materialise active recurring bills into `month`, once. A marker records that it ran, so a bill the
    user removed from one month is not resurrected. Also idempotent via UNIQUE(template_id, month)."""
    generate_income(con, month)
    if not force and get_setting(con, f"generated:{month}"):
        return 0
    n = 0
    for t in con.execute("SELECT * FROM bill_templates WHERE active=1").fetchall():
        pay = clamp_day(month, t["pay_day"] or t["due_day"])
        due = due_near(pay, t["due_day"])
        cur = con.execute(
            "INSERT OR IGNORE INTO obligations(month,pay_date,due_date,name,kind,template_id,planned_amount) VALUES(?,?,?,?,?,?,?)",
            (month, pay.isoformat(), due.isoformat(), t["name"], "bill", t["id"], t["amount"]))
        n += cur.rowcount
    set_setting(con, f"generated:{month}", "1")
    return n


def generate_income(con, month):
    """Materialise active repeating income into `month`, once (own marker, so it also works for months whose bills
    were generated before income existed)."""
    materialize_schedules(con, month)
    key = f"generated_income:{month}"
    if get_setting(con, key):
        return 0
    n = 0
    for t in con.execute("SELECT * FROM income_templates WHERE active=1").fetchall():
        pay = clamp_day(month, t["pay_day"])
        cur = con.execute("INSERT OR IGNORE INTO income_items(month,pay_date,name,amount,template_id) VALUES(?,?,?,?,?)",
                          (month, pay.isoformat(), t["name"], t["amount"], t["id"]))
        n += cur.rowcount
    set_setting(con, key, "1")
    return n


# ---------- alert state ----------
def alert_state(due_date, paid, today, lead_days=3):
    """Return (css_class, label). Overdue stays red until paid."""
    if paid:
        return "paid", "Paid"
    d = (date.fromisoformat(due_date) - today).days
    if d < 0:
        return "red", f"Overdue {-d} day" + ("" if d == -1 else "s")
    if d == 0:
        return "red", "Due today"
    if d <= lead_days:
        return "yellow", f"Due in {d} day" + ("" if d == 1 else "s")
    return "", f"Due in {d} days"


# ---------- reads ----------
def month_rows(con, month):
    return con.execute("SELECT * FROM obligations WHERE month=? ORDER BY pay_date, due_date, name", (month,)).fetchall()


def month_totals(rows):
    total = sum(r["planned_amount"] for r in rows)
    paid = sum((r["paid_amount"] if r["paid_amount"] is not None else r["planned_amount"]) for r in rows if r["paid_at"])
    return {"due": total, "paid": paid, "left": total - paid, "count": len(rows), "open": sum(1 for r in rows if not r["paid_at"])}


def current_balance(con, account_id):
    r = con.execute("SELECT balance FROM balance_snapshots WHERE account_id=? ORDER BY as_of DESC, id DESC LIMIT 1", (account_id,)).fetchone()
    return r[0] if r else 0


def accounts_with_balance(con, include_inactive=False):
    q = "SELECT a.*, COALESCE((SELECT balance FROM balance_snapshots s WHERE s.account_id=a.id ORDER BY as_of DESC, id DESC LIMIT 1),0) AS balance FROM accounts a"
    if not include_inactive:
        q += " WHERE a.active=1"
    return con.execute(q + " ORDER BY balance DESC").fetchall()


# ---------- writes ----------
def mark_paid(con, oid, paid, today, amount=None):
    r = con.execute("SELECT * FROM obligations WHERE id=?", (oid,)).fetchone()
    if r is None:
        raise KeyError(oid)
    if paid:
        con.execute("UPDATE obligations SET paid_at=?, paid_amount=? WHERE id=?",
                    (datetime.combine(today, datetime.min.time()).isoformat(timespec="minutes") if not isinstance(today, datetime) else today.isoformat(timespec="minutes"),
                     amount if amount is not None else r["planned_amount"], oid))
    else:
        con.execute("UPDATE obligations SET paid_at=NULL, paid_amount=NULL WHERE id=?", (oid,))
    con.commit()
    return con.execute("SELECT * FROM obligations WHERE id=?", (oid,)).fetchone()


def estimate_balance_after(balance, apr, payment):
    """Balance after one payment, treating one month of interest as accrued first."""
    return max(0, round(balance + balance * apr / 12 - payment))


def record_balance(con, account_id, balance, as_of, source="manual"):
    con.execute("INSERT INTO balance_snapshots(account_id,as_of,balance,source) VALUES(?,?,?,?)", (account_id, as_of, balance, source))
    con.commit()


def add_obligation(con, month, name, amount, pay_date, due_date=None, kind="debt", note="", repeat=False):
    acct = con.execute("SELECT id FROM accounts WHERE name=?", (name,)).fetchone()
    tid = None
    if repeat:
        due = date.fromisoformat(due_date or pay_date)
        tid = con.execute("INSERT INTO bill_templates(name,amount,due_day,pay_day) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET amount=excluded.amount RETURNING id",
                          (name, amount, due.day, date.fromisoformat(pay_date).day)).fetchone()[0]
        if con.execute("SELECT 1 FROM obligations WHERE template_id=? AND month=?", (tid, month)).fetchone():
            tid = None   # already generated for this month; keep this row standalone
    cur = con.execute("INSERT INTO obligations(month,pay_date,due_date,name,kind,account_id,template_id,planned_amount,note) VALUES(?,?,?,?,?,?,?,?,?)",
                      (month, pay_date, due_date or pay_date, name, kind, acct[0] if acct else None, tid, amount, note))
    con.commit()
    return cur.lastrowid


def update_obligation(con, oid, **f):
    allowed = {"name", "planned_amount", "pay_date", "due_date", "kind", "note"}
    f = {k: v for k, v in f.items() if k in allowed}
    if f:
        con.execute("UPDATE obligations SET " + ",".join(f"{k}=?" for k in f) + " WHERE id=?", (*f.values(), oid))
        con.commit()


def remove_obligation(con, oid, stop_repeating=False):
    r = con.execute("SELECT template_id FROM obligations WHERE id=?", (oid,)).fetchone()
    con.execute("DELETE FROM obligations WHERE id=?", (oid,))
    if stop_repeating and r and r["template_id"]:
        con.execute("UPDATE bill_templates SET active=0 WHERE id=?", (r["template_id"],))
    con.commit()


# ---------- income ----------
def month_income(con, month):
    return con.execute("SELECT * FROM income_items WHERE month=? ORDER BY pay_date, name", (month,)).fetchall()


def add_income(con, month, name, amount, pay_date, note="", repeat=False):
    tid = None
    if repeat:
        tid = con.execute("INSERT INTO income_templates(name,amount,pay_day) VALUES(?,?,?) ON CONFLICT(name, pay_day) DO UPDATE SET amount=excluded.amount, active=1 RETURNING id",
                          (name, amount, date.fromisoformat(pay_date).day)).fetchone()[0]
        if con.execute("SELECT 1 FROM income_items WHERE template_id=? AND month=?", (tid, month)).fetchone():
            tid = None   # this month already has it; keep the new row standalone
    cur = con.execute("INSERT INTO income_items(month,pay_date,name,amount,template_id,note) VALUES(?,?,?,?,?,?)",
                      (month, pay_date, name, amount, tid, note))
    con.commit()
    return cur.lastrowid


def update_income(con, iid, name, amount, pay_date, note="", future=""):
    """Edit one month's row. For a repeating row, future="1" also updates the template (months not yet created follow it);
    future="all" additionally overwrites every LATER month already created from the same template, keeping each
    month's own payday number in step. A row the user detached (standalone) is never touched."""
    r = con.execute("SELECT template_id, month, schedule_id FROM income_items WHERE id=?", (iid,)).fetchone()
    con.execute("UPDATE income_items SET name=?, amount=?, pay_date=?, month=?, note=?, confirmed=1 WHERE id=?", (name, amount, pay_date, pay_date[:7], note, iid))
    if future == "sched" and r and r["schedule_id"]:    # this and later EXPECTED paychecks of the schedule follow the new amount
        con.execute("UPDATE pay_schedules SET amount=? WHERE id=?", (amount, r["schedule_id"]))
        con.execute("UPDATE income_items SET amount=? WHERE schedule_id=? AND confirmed=0 AND pay_date>?", (amount, r["schedule_id"], pay_date))
    if future in ("1", "all") and r and r["template_id"]:
        day = date.fromisoformat(pay_date).day
        con.execute("UPDATE income_templates SET name=?, amount=?, pay_day=? WHERE id=?", (name, amount, day, r["template_id"]))
        if future == "all":
            for row in con.execute("SELECT id, month FROM income_items WHERE template_id=? AND month>?", (r["template_id"], r["month"])).fetchall():
                con.execute("UPDATE income_items SET name=?, amount=?, pay_date=? WHERE id=?",
                            (name, amount, clamp_day(row["month"], day).isoformat(), row["id"]))
    con.commit()


def remove_income(con, iid, stop_repeating=False):
    r = con.execute("SELECT template_id, schedule_id, sched_date FROM income_items WHERE id=?", (iid,)).fetchone()
    if r and r["schedule_id"] and r["sched_date"]:      # a skipped paycheck must not be regenerated
        con.execute("INSERT OR IGNORE INTO pay_skips(schedule_id, sched_date) VALUES(?,?)", (r["schedule_id"], r["sched_date"]))
    con.execute("DELETE FROM income_items WHERE id=?", (iid,))
    if stop_repeating and r and r["template_id"]:
        con.execute("UPDATE income_templates SET active=0 WHERE id=?", (r["template_id"],))
    con.commit()


# ---------- get started (first-run setup) ----------
def onboarded(con):
    return get_setting(con, "onboarded", "1") == "1"


def catchup_months(con, today):
    """Months a household can still record payments for: every month that has bills, up to and including this one."""
    return [r[0] for r in con.execute("SELECT DISTINCT month FROM obligations WHERE month<=? ORDER BY month", (month_of(today),))]


def apply_catchup(con, entries, today):
    """entries: [(obligation_id, paid, amount_cents, paid_on_iso)]. Records what was really paid and when, so a bill
    paid on its due date is never counted late. Unticked rows go back to unpaid."""
    for oid, paid, amount, paid_on in entries:
        r = con.execute("SELECT planned_amount FROM obligations WHERE id=?", (oid,)).fetchone()
        if r is None:
            continue
        if paid:
            d = date.fromisoformat(paid_on)
            if d > today:
                d = today                      # cannot have been paid in the future
            con.execute("UPDATE obligations SET paid_at=?, paid_amount=? WHERE id=?",
                        (datetime.combine(d, datetime.min.time()).isoformat(timespec="minutes"), amount if amount is not None else r["planned_amount"], oid))
        else:
            con.execute("UPDATE obligations SET paid_at=NULL, paid_amount=NULL WHERE id=?", (oid,))
    con.commit()


def balance_estimates(con):
    """For each active account: the latest recorded balance, minus payments recorded AFTER that balance's date
    (so a payment is never counted twice). A starting point to confirm against the real statement, not a fact."""
    out = []
    for a in con.execute("SELECT * FROM accounts WHERE active=1 ORDER BY name").fetchall():
        snap = con.execute("SELECT as_of, balance FROM balance_snapshots WHERE account_id=? ORDER BY as_of DESC, id DESC LIMIT 1", (a["id"],)).fetchone()
        bal, as_of = (snap["balance"], snap["as_of"]) if snap else (0, "0000-00-00")
        paid_after = con.execute("SELECT COALESCE(SUM(COALESCE(paid_amount, planned_amount)),0) FROM obligations WHERE account_id=? AND paid_at IS NOT NULL AND substr(paid_at,1,10)>?",
                                 (a["id"], as_of)).fetchone()[0]
        out.append(dict(a, balance=bal, as_of=None if as_of == "0000-00-00" else as_of, paid_after=paid_after, estimate=max(0, bal - paid_after)))
    return out


# ---------- pay schedules ----------
FREQS = {"weekly": "Every week", "biweekly": "Every two weeks", "semimonthly": "Twice a month", "monthly": "Once a month"}


def _adjust_weekend(d, rule):
    if d.weekday() < 5 or rule == "same":
        return d
    return d - timedelta(days=d.weekday() - 4) if rule == "before" else d + timedelta(days=7 - d.weekday())


LAST_BUSINESS_DAY = 32          # day value meaning "the last Monday-to-Friday of the month" (holidays are not known)


def last_business_day(month):
    y, m = map(int, month.split("-"))
    d = date(y, m, calendar.monthrange(y, m)[1])
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d


def schedule_dates(freq, anchor, day1, day2, weekend, month, nth=None, weekday=None):
    """[(nominal_date, pay_date)] for paydays whose NOMINAL date falls in `month`, never before `anchor`.
    Weekly/biweekly keep their weekday rhythm. Monthly/twice-a-month use fixed days (31 means the last day, 32 the last
    business day) and are moved off weekends per `weekend` (the nominal date stays the stable key)."""
    anchor = date.fromisoformat(anchor) if isinstance(anchor, str) else anchor
    y, m = map(int, month.split("-"))
    first = date(y, m, 1)
    last = date(y, m, calendar.monthrange(y, m)[1])
    out = []
    if freq in ("weekly", "biweekly"):
        step = 7 if freq == "weekly" else 14
        d = anchor
        if first > anchor:
            d = anchor + timedelta(days=-(-(first - anchor).days // step) * step)
        while d <= last:
            if d >= first:
                out.append((d, d))
            d += timedelta(days=step)
    elif freq == "monthly" and weekday is not None and nth:          # e.g. the last Friday of the month
        d = first + timedelta(days=(weekday - first.weekday()) % 7)
        if nth == 5:
            while d + timedelta(days=7) <= last:
                d += timedelta(days=7)
        else:
            d += timedelta(days=7 * (nth - 1))
        if first <= d <= last and d >= anchor:
            out.append((d, d))
    else:
        days = [day1] if freq == "monthly" else sorted({day1, day2})
        for dn in days:
            if not dn:
                continue
            if dn == LAST_BUSINESS_DAY:                       # already a weekday, so the weekend rule never applies
                nominal = last_business_day(month)
                if nominal >= anchor:
                    out.append((nominal, nominal))
                continue
            nominal = clamp_day(month, dn)
            if nominal >= anchor:
                out.append((nominal, _adjust_weekend(nominal, weekend)))
    return out


def materialize_schedules(con, month):
    """Create the expected paychecks of every active schedule for `month` (and the next month, because a weekend
    rule can pull a 1st-of-the-month payday back into this one). Idempotent; never recreates a skipped or moved one."""
    for s in con.execute("SELECT * FROM pay_schedules WHERE active=1").fetchall():
        for mm in (month, shift_month(month, 1)):
            for nominal, pay in schedule_dates(s["freq"], s["anchor"], s["day1"], s["day2"], s["weekend"], mm, s["nth"], s["weekday"]):
                if con.execute("SELECT 1 FROM pay_skips WHERE schedule_id=? AND sched_date=?", (s["id"], nominal.isoformat())).fetchone():
                    continue
                con.execute("INSERT OR IGNORE INTO income_items(month,pay_date,name,amount,schedule_id,sched_date,confirmed) VALUES(?,?,?,?,?,?,0)",
                            (month_of(pay), pay.isoformat(), s["name"], s["amount"], s["id"], nominal.isoformat()))
    con.commit()


def fill_year(con, today, months=12):
    """Materialise a rolling year of paydays so the whole year can be seen and projected at once."""
    base = month_of(today)
    for k in range(months):
        materialize_schedules(con, shift_month(base, k))


def create_schedule(con, name, freq, amount, anchor, day1=None, day2=None, weekend="before", today=None, nth=None, weekday=None):
    cur = con.execute("INSERT INTO pay_schedules(name,freq,amount,anchor,day1,day2,weekend,nth,weekday) VALUES(?,?,?,?,?,?,?,?,?)",
                      (name, freq, amount, anchor, day1, day2, weekend, nth, weekday))
    con.commit()
    fill_year(con, today or date.today())
    return cur.lastrowid


def update_schedule(con, sid, name, freq, amount, anchor, day1, day2, weekend, today, nth=None, weekday=None):
    """Changing the schedule re-plans the paychecks you have not confirmed yet; confirmed ones are kept as they are."""
    con.execute("UPDATE pay_schedules SET name=?, freq=?, amount=?, anchor=?, day1=?, day2=?, weekend=?, nth=?, weekday=? WHERE id=?",
                (name, freq, amount, anchor, day1, day2, weekend, nth, weekday, sid))
    con.execute("DELETE FROM income_items WHERE schedule_id=? AND confirmed=0 AND pay_date>=?", (sid, today.isoformat()))
    con.execute("DELETE FROM pay_skips WHERE schedule_id=?", (sid,))
    con.commit()
    fill_year(con, today)


def remove_schedule(con, sid):
    """Drop the schedule and every paycheck still only expected. Confirmed paychecks stay as history."""
    con.execute("DELETE FROM income_items WHERE schedule_id=? AND confirmed=0", (sid,))
    con.execute("DELETE FROM pay_schedules WHERE id=?", (sid,))
    con.commit()


def income_alerts(con, today, lead_days=3):
    """Expected paychecks to check: from `lead_days` before payday, staying until confirmed (up to two weeks after)."""
    lo = (today - timedelta(days=14)).isoformat()
    hi = (today + timedelta(days=lead_days)).isoformat()
    out = []
    for r in con.execute("SELECT * FROM income_items WHERE confirmed=0 AND pay_date>=? AND pay_date<=? AND month>=? ORDER BY pay_date",
                         (lo, hi, tracking_start(con))).fetchall():
        d = (date.fromisoformat(r["pay_date"]) - today).days
        when = "today" if d == 0 else f"in {d} day{'s' if d != 1 else ''}" if d > 0 else f"{-d} day{'s' if d != -1 else ''} ago"
        out.append(dict(r, days=d, when=when))
    return out


def month_schedules(con):
    return con.execute("SELECT * FROM pay_schedules WHERE active=1 ORDER BY name, id").fetchall()


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
NTHS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "last"}


def schedule_label(s):
    """One plain sentence describing a schedule, e.g. 'Every other Wednesday'."""
    day = lambda n: "the last business day" if n == 32 else "the last day" if n == 31 else f"the {n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    wd = WEEKDAYS[date.fromisoformat(s["anchor"]).weekday()]
    if s["freq"] == "weekly":
        return f"Every {wd}"
    if s["freq"] == "biweekly":
        return f"Every other {wd}"
    if s["freq"] == "semimonthly":
        return f"Twice a month, on {day(s['day1'])} and {day(s['day2'])}"
    if s["weekday"] is not None and s["nth"]:
        return f"Once a month, on the {NTHS[s['nth']]} {WEEKDAYS[s['weekday']]}"
    return f"Once a month, on {day(s['day1'])}"
