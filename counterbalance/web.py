import json
"""Flask app: server-rendered pages, small JSON endpoints, no ORM."""
import os
import shutil
import re
import sqlite3
import tempfile
from datetime import date, datetime, timedelta

from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_file, url_for

from . import power, projection, service as svc, support, wifi
from .auth import init_auth, secret_key
from .company import init_company
from .trust import init_trust
from .db import connect


def create_app(db_path=None, today=None):
    app = Flask(__name__)
    app.config["APPLIANCE"] = os.environ.get("CB_MODE", "").lower() not in ("docker", "plain") and shutil.which("nmcli") is not None   # Pi-only features: Wi-Fi setup, remote support
    app.config["APP_NAME"] = os.environ.get("APP_NAME", "CounterBalance")            # brand shown to people; set per deployment
    app.config["APP_SHORT"] = os.environ.get("APP_SHORT", "Budget")
    app.config["DB_PATH"] = db_path or os.environ.get("CB_DB", "counterbalance.db")
    fixed = today or (date.fromisoformat(os.environ["CB_TODAY"]) if os.environ.get("CB_TODAY") else None)
    app.config["TODAY"] = fixed
    app.config["DATA_DIR"] = os.path.dirname(os.path.abspath(app.config["DB_PATH"])) if app.config["DB_PATH"] != ":memory:" else tempfile.gettempdir()
    _boot = connect(app.config["DB_PATH"])
    app.secret_key = secret_key(_boot)
    _boot.close()

    def now_date():
        return app.config["TODAY"] or date.today()

    def db():
        if "db" not in g:
            g.db = connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def _close(_):
        c = g.pop("db", None)
        if c is not None:
            c.close()

    init_auth(app, lambda: db(), wifi)
    init_company(app, lambda: db())
    init_trust(app)
    app.jinja_env.globals["brand"] = app.config["APP_NAME"]
    app.jinja_env.filters["usd"] = svc.dollars
    app.jinja_env.filters["usds"] = lambda c: ("-" if c < 0 else "") + svc.dollars(abs(c))
    app.jinja_env.filters["usd0"] = lambda c: f"${round(c/100):,}"
    app.jinja_env.filters["ord"] = lambda n: f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    app.jinja_env.globals["sched_label"] = svc.schedule_label
    app.jinja_env.filters["dow"] = lambda iso: date.fromisoformat(iso).strftime("%a")
    app.jinja_env.filters["md"] = lambda iso: date.fromisoformat(iso).strftime("%b ") + str(date.fromisoformat(iso).day)

    def _due_dates(con):
        """Due dates of unpaid, tracked items in the next two weeks or already late. Powers sound alerts on every page."""
        horizon = (now_date() + timedelta(days=14)).isoformat()
        return [r[0] for r in con.execute("SELECT due_date FROM obligations WHERE paid_at IS NULL AND month >= ? AND due_date <= ?",
                                          (svc.tracking_start(con), horizon))]

    def _income_alerts(con):
        """Expected paychecks to confirm. Makes sure this and next month's expected paychecks exist first."""
        if not con.execute("SELECT 1 FROM pay_schedules WHERE active=1 LIMIT 1").fetchone():
            return []
        svc.materialize_schedules(con, svc.month_of(now_date()))
        return svc.income_alerts(con, now_date(), int(svc.get_setting(con, "alert_lead_days", "3")))

    @app.get("/api/due")
    def api_due():
        return jsonify(today=now_date().isoformat(), due=_due_dates(db()))

    @app.context_processor
    def common():
        con = db()
        return dict(due_dates=_due_dates(con), today=now_date(), cur_month=svc.month_of(now_date()),
                    sound_on=svc.get_setting(con, "sound_on", "1") == "1",
                    theme=(lambda t: t if t in ("light", "dark") else "auto")(svc.get_setting(con, "theme", "auto")),
                    lead=int(svc.get_setting(con, "alert_lead_days", "3")),
                    repeat=int(svc.get_setting(con, "repeat_minutes", "30")),
                    quiet=(svc.get_setting(con, "quiet_start", "22:00"), svc.get_setting(con, "quiet_end", "07:00")),
                    fixed_today=bool(app.config["TODAY"]), onboarded=svc.onboarded(con), income_alerts=_income_alerts(con))

    # ------------------------------------------------------------ month
    @app.route("/")
    def index():
        if not svc.onboarded(db()):
            return redirect(url_for("start"))
        return redirect(url_for("month", ym=svc.month_of(now_date())))

    def month_data(con, ym):
        """Everything a month column needs: grouped rows with alert state, totals, tracking flag."""
        svc.generate_month(con, ym)
        lead = int(svc.get_setting(con, "alert_lead_days", "3"))
        start = svc.tracking_start(con)
        tracked = ym >= start
        raw = svc.month_rows(con, ym)
        rows = []
        for r in raw:
            if tracked:
                cls, label = svc.alert_state(r["due_date"], bool(r["paid_at"]), now_date(), lead)
            else:                                   # plan only: never red or yellow, never sounds
                cls, label = ("paid", "Paid") if r["paid_at"] else ("", "Planned")
            rows.append(dict(r, cls=cls, label=label))
        groups = {}
        for r in rows:
            groups.setdefault(r["pay_date"], []).append(r)
        inc = [dict(r) for r in svc.month_income(con, ym)]
        income_total = sum(i["amount"] for i in inc)
        by_date = {}
        for i in inc:
            by_date[i["pay_date"]] = by_date.get(i["pay_date"], 0) + i["amount"]
        glist = []
        for d, i in sorted(groups.items()):
            sub = sum(x["planned_amount"] for x in i)
            glist.append(dict(date=d, items=i, subtotal=sub, income=by_date.get(d, 0), left=by_date.get(d, 0) - sub))
        y, m = int(ym[:4]), int(ym[5:])
        return dict(ym=ym, rows=rows, groups=glist, totals=svc.month_totals(raw), tracked=tracked, lead=lead,
                    income=inc, income_total=income_total,
                    label=date(y, m, 1).strftime("%B %Y"), name=date(y, m, 1).strftime("%B"),
                    start_label=date(int(start[:4]), int(start[5:]), 1).strftime("%B %Y"))

    def _valid_month(ym):
        try:
            y, m = map(int, ym.split("-"))
            assert 1 <= m <= 12 and 2000 <= y <= 2100
        except Exception:
            abort(404)

    @app.route("/month/<ym>")
    def month(ym):
        _valid_month(ym)
        d = month_data(db(), ym)
        left, right, n = [], [], 0
        for g_ in d["groups"]:                    # balance the two columns by row count
            (left if n < len(d["rows"]) / 2 else right).append(g_)
            n += len(g_["items"])
        overdue = [r for r in d["rows"] if r["cls"] == "red"]
        soon = [r for r in d["rows"] if r["cls"] == "yellow"]
        return render_template("month.html", ym=ym, label=d["label"], prev=svc.shift_month(ym, -1), next=svc.shift_month(ym, 1),
                               totals=d["totals"], tracked=d["tracked"], start_label=d["start_label"], lead=d["lead"],
                               income=d["income"], income_total=d["income_total"],
                               left=left, right=right, overdue=overdue, soon=soon, page="month")

    def _quarter_of(ym):
        return f"{ym[:4]}-Q{(int(ym[5:]) - 1) // 3 + 1}"

    def _quarter_months(yq):
        m = re.fullmatch(r"(\d{4})-Q([1-4])", yq)
        if not m:
            abort(404)
        first = (int(m.group(2)) - 1) * 3 + 1
        return [f"{m.group(1)}-{first + i:02d}" for i in range(3)]

    @app.route("/quarter")
    @app.route("/quarter/<yq>")
    def quarter(yq=None):
        con = db()
        yq = yq or _quarter_of(svc.month_of(now_date()))
        months = _quarter_months(yq)
        cols = [month_data(con, ym) for ym in months]
        have = [r[0] for r in con.execute("SELECT DISTINCT month FROM obligations ORDER BY month")]
        quarters = sorted({_quarter_of(m) for m in have} | {yq, _quarter_of(svc.month_of(now_date()))})
        tabs = [dict(yq=q, label=f"Q{q[-1]} {q[:4]}") for q in quarters]
        tot = dict(due=sum(c["totals"]["due"] for c in cols), paid=sum(c["totals"]["paid"] for c in cols), left=sum(c["totals"]["left"] for c in cols))
        i = quarters.index(yq)
        return render_template("quarter.html", yq=yq, label=f"Q{yq[-1]} {yq[:4]}", cols=cols, tabs=tabs, tot=tot, page="quarter",
                               prev=quarters[i - 1] if i else None, next=quarters[i + 1] if i + 1 < len(quarters) else None)

    @app.post("/api/obligations/<int:oid>/paid")
    def api_paid(oid):
        con = db()
        data = request.get_json(force=True)
        try:
            r = svc.mark_paid(con, oid, bool(data.get("paid")), datetime.now() if not app.config["TODAY"] else app.config["TODAY"])
        except KeyError:
            abort(404)
        prompt = None
        if data.get("paid") and r["account_id"]:
            a = con.execute("SELECT * FROM accounts WHERE id=?", (r["account_id"],)).fetchone()
            bal = svc.current_balance(con, a["id"])
            prompt = dict(account_id=a["id"], name=a["name"], amount=r["planned_amount"],
                          estimate=svc.estimate_balance_after(bal, a["apr"], r["planned_amount"]) / 100)
        return jsonify(ok=True, prompt=prompt)

    @app.post("/api/accounts/<int:aid>/balance")
    def api_balance(aid):
        data = request.get_json(force=True)
        svc.record_balance(db(), aid, svc.to_cents(data["balance"]), now_date().isoformat(), "payment")
        return jsonify(ok=True)

    @app.get("/sheet/obligation")
    def sheet_obligation():
        con = db()
        oid = request.args.get("id", type=int)
        ym = request.args.get("month", svc.month_of(now_date()))
        o = con.execute("SELECT * FROM obligations WHERE id=?", (oid,)).fetchone() if oid else None
        accounts = con.execute("SELECT name FROM accounts WHERE active=1 ORDER BY name").fetchall()
        isrep = bool(o and o["template_id"])
        return render_template("sheet_obligation.html", o=o, ym=ym, accounts=accounts, isrep=isrep)

    def _form_date(ym, field, default_day=28):
        d = request.form.get(field)
        return d if d else svc.clamp_day(ym, default_day).isoformat()

    @app.post("/obligations")
    def create_obligation():
        f, ym = request.form, request.form["month"]
        name, amt = f["name"].strip(), svc.to_cents(f["amount"])
        if not name or amt <= 0:
            abort(400)
        pay = f["pay_date"]
        svc.add_obligation(db(), ym, name, amt, pay, f.get("due_date") or pay, f.get("kind", "debt"), f.get("note", ""), repeat=f.get("repeat") == "monthly")
        return jsonify(ok=True)

    @app.post("/obligations/<int:oid>")
    def edit_obligation(oid):
        f = request.form
        amt = svc.to_cents(f["amount"])
        if not f["name"].strip() or amt <= 0:
            abort(400)
        svc.update_obligation(db(), oid, name=f["name"].strip(), planned_amount=amt, pay_date=f["pay_date"],
                              due_date=f.get("due_date") or f["pay_date"], kind=f.get("kind", "debt"), note=f.get("note", ""))
        return jsonify(ok=True)

    @app.post("/obligations/<int:oid>/delete")
    def delete_obligation(oid):
        svc.remove_obligation(db(), oid, stop_repeating=request.form.get("stop") == "1")
        return jsonify(ok=True)

    # ------------------------------------------------------------ income
    @app.get("/sheet/income")
    def sheet_income():
        iid = request.args.get("id", type=int)
        ym = request.args.get("month", svc.month_of(now_date()))
        i = db().execute("SELECT * FROM income_items WHERE id=?", (iid,)).fetchone() if iid else None
        return render_template("sheet_income.html", i=i, ym=ym, isrep=bool(i and i["template_id"]), issched=bool(i and i["schedule_id"]),
                               confirm=request.args.get("confirm") == "1")

    def _income_form():
        f = request.form
        name, amt = f["name"].strip(), svc.to_cents(f["amount"])
        if not name or amt <= 0:
            abort(400)
        try:
            date.fromisoformat(f["pay_date"])
        except ValueError:
            abort(400)
        return f, name, amt

    @app.post("/income")
    def create_income():
        f, name, amt = _income_form()
        svc.add_income(db(), f["month"], name, amt, f["pay_date"], f.get("note", ""), repeat=f.get("repeat") == "monthly")
        return jsonify(ok=True)

    @app.post("/income/<int:iid>")
    def edit_income(iid):
        f, name, amt = _income_form()
        try:
            svc.update_income(db(), iid, name, amt, f["pay_date"], f.get("note", ""), future=f.get("future", "") if f.get("future") in ("1", "all", "sched") else "")
        except sqlite3.IntegrityError:
            abort(400)
        return jsonify(ok=True)

    @app.post("/income/<int:iid>/delete")
    def delete_income(iid):
        svc.remove_income(db(), iid, stop_repeating=request.form.get("stop") == "1")
        return jsonify(ok=True)

    # ------------------------------------------------------------ get started
    START_STEPS = ["welcome", "connect", "bills", "debts", "catchup", "balances", "income", "done"]

    def _label(ym):
        return date(int(ym[:4]), int(ym[5:]), 1).strftime("%B %Y")

    @app.get("/start")
    def start():
        con = db()
        step = request.args.get("step", "welcome")
        if step not in START_STEPS:
            abort(404)
        i = START_STEPS.index(step)
        ctx = dict(step=step, n=i + 1, total=len(START_STEPS), prev=START_STEPS[i - 1] if i else None,
                   nxt=START_STEPS[i + 1] if i + 1 < len(START_STEPS) else None, page="start")
        start_m = svc.tracking_start(con)
        ctx.update(start_label=_label(start_m), start_m=start_m)
        if step == "connect":
            tzname = os.environ.get("TZ") or (datetime.now().astimezone().tzname() or "")
            ctx.update(appliance=app.config["APPLIANCE"], wst=wifi.status(), host=request.host, server_today=now_date().isoformat(),
                       tzname=tzname, https=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https")
        elif step == "bills":
            ctx["tpls"] = con.execute("SELECT * FROM bill_templates ORDER BY active DESC, due_day, name").fetchall()
        elif step == "debts":
            ctx["accts"] = svc.accounts_with_balance(con)
        elif step == "catchup":
            months = svc.catchup_months(con, now_date())
            ym = request.args.get("m")
            if ym not in months:
                before = [m for m in months if m < start_m]
                ym = before[-1] if before else (months[-1] if months else svc.month_of(now_date()))
            svc.generate_month(con, ym)
            rows = [dict(r) for r in svc.month_rows(con, ym)]
            for r in rows:
                r["paid_on"] = (r["paid_at"] or r["due_date"])[:10]
                r["paid_on"] = min(r["paid_on"], now_date().isoformat())
            ctx.update(months=[dict(ym=m, label=_label(m), tracked=m >= start_m) for m in months], ym=ym, rows=rows,
                       tracked=ym >= start_m, month_label=_label(ym), today_iso=now_date().isoformat())
        elif step == "balances":
            ctx["accts"] = svc.balance_estimates(con)
        elif step == "income":
            ym = max(start_m, svc.month_of(now_date()))
            svc.generate_income(con, ym)
            ctx.update(ym=ym, month_label=_label(ym), income=svc.month_income(con, ym), scheds=svc.month_schedules(con), freqs=svc.FREQS, lead=int(svc.get_setting(con, "alert_lead_days", "3")))
        elif step == "done":
            ctx["n_bills"] = con.execute("SELECT COUNT(*) FROM bill_templates WHERE active=1").fetchone()[0]
            ctx["n_accts"] = con.execute("SELECT COUNT(*) FROM accounts WHERE active=1").fetchone()[0]
            ctx["go_month"] = max(start_m, svc.month_of(now_date()))
        return render_template("start.html", **ctx)

    @app.post("/start/catchup")
    def start_catchup():
        f, con = request.form, db()
        entries = []
        for oid in f.getlist("ids"):
            if not oid.isdigit():
                abort(400)
            paid = f.get(f"paid_{oid}") == "1"
            try:
                on = f.get(f"on_{oid}") or now_date().isoformat()
                date.fromisoformat(on)
                amt = svc.to_cents(f.get(f"amt_{oid}", "")) if f.get(f"amt_{oid}", "").strip() else None
            except ValueError:
                abort(400)
            if amt is not None and amt < 0:
                abort(400)
            entries.append((int(oid), paid, amt, on))
        svc.apply_catchup(con, entries, now_date())
        return redirect(url_for("start", step="catchup", m=f.get("m", ""), saved="1"))

    @app.post("/start/balances")
    def start_balances():
        f, con = request.form, db()
        changed = 0
        for a in svc.accounts_with_balance(con):
            v = f.get(f"bal_{a['id']}", "").strip()
            if not v:
                continue
            try:
                cents = svc.to_cents(v)
            except ValueError:
                abort(400)
            if cents < 0:
                abort(400)
            if cents != a["balance"]:
                svc.record_balance(con, a["id"], cents, now_date().isoformat(), "manual")
                changed += 1
        return redirect(url_for("start", step="income"))

    @app.post("/start/finish")
    def start_finish():
        con = db()
        svc.set_setting(con, "onboarded", "1")
        return redirect(url_for("month", ym=max(svc.tracking_start(con), svc.month_of(now_date()))))

    # ------------------------------------------------------------ pay schedules + the year of paydays
    def _sched_form(existing_anchor=None):
        """Validate the schedule form. Nothing is assumed: every day or weekday the schedule depends on must be chosen."""
        f = request.form
        name, amt = f["name"].strip(), svc.to_cents(f["amount"])
        freq = f.get("freq", "")
        if not name or amt <= 0 or freq not in svc.FREQS or f.get("weekend", "before") not in ("same", "before", "after"):
            abort(400)
        d1 = d2 = nth = wday = None
        try:
            if freq in ("weekly", "biweekly"):
                anchor = date.fromisoformat(f["anchor"])                  # the next payday fixes the weekday and the rhythm for the whole year
            else:
                anchor = date.fromisoformat(f["anchor"]) if f.get("anchor") else (date.fromisoformat(existing_anchor) if existing_anchor else now_date().replace(day=1))
                if freq == "monthly" and f.get("mode") == "weekday":
                    nth, wday = int(f["nth"]), int(f["weekday"])
                    if nth not in svc.NTHS or not 0 <= wday <= 6:
                        abort(400)
                else:
                    d1 = int(f["day1"])
                    d2 = int(f["day2"]) if freq == "semimonthly" else None
                    if not 1 <= d1 <= 32 or (freq == "semimonthly" and (not 1 <= d2 <= 32 or d1 == d2)):
                        abort(400)
        except (ValueError, KeyError):
            abort(400)
        return name, freq, amt, anchor.isoformat(), d1, d2, f.get("weekend", "before"), nth, wday

    @app.get("/sheet/schedule")
    def sheet_schedule():
        sid = request.args.get("id", type=int)
        sch = db().execute("SELECT * FROM pay_schedules WHERE id=?", (sid,)).fetchone() if sid else None
        return render_template("sheet_schedule.html", s=sch, freqs=svc.FREQS, weekdays=svc.WEEKDAYS, nths=svc.NTHS)

    @app.post("/schedules")
    def create_schedule():
        name, freq, amt, anchor, d1, d2, wk, nth, wday = _sched_form()
        svc.create_schedule(db(), name, freq, amt, anchor, d1, d2, wk, now_date(), nth, wday)
        return jsonify(ok=True)

    @app.post("/schedules/<int:sid>")
    def edit_schedule(sid):
        cur = db().execute("SELECT anchor FROM pay_schedules WHERE id=?", (sid,)).fetchone()
        if not cur:
            abort(404)
        name, freq, amt, anchor, d1, d2, wk, nth, wday = _sched_form(cur["anchor"])
        svc.update_schedule(db(), sid, name, freq, amt, anchor, d1, d2, wk, now_date(), nth, wday)
        return jsonify(ok=True)

    @app.post("/schedules/<int:sid>/delete")
    def delete_schedule(sid):
        svc.remove_schedule(db(), sid)
        return jsonify(ok=True)

    @app.get("/api/schedule/preview")
    def schedule_preview():
        try:
            f = request.args
            freq = f.get("freq", "")
            if freq not in svc.FREQS:
                return jsonify(dates=[])
            anchor = date.fromisoformat(f["anchor"]) if f.get("anchor") else now_date().replace(day=1)
            d1 = int(f["day1"]) if f.get("day1") else None
            d2 = int(f["day2"]) if f.get("day2") else None
            nth = int(f["nth"]) if f.get("nth") else None
            wday = int(f["weekday"]) if f.get("weekday") not in (None, "") and f.get("mode") == "weekday" else None
            wk = f.get("weekend", "before") if f.get("weekend") in ("same", "before", "after") else "before"
            if freq in ("weekly", "biweekly") and not f.get("anchor"):
                return jsonify(dates=[])
            if freq == "monthly" and not (wday is not None and nth) and not d1:
                return jsonify(dates=[])
            if freq == "semimonthly" and not (d1 and d2):
                return jsonify(dates=[])
        except ValueError:
            return jsonify(dates=[])
        out, m = [], max(svc.month_of(anchor), svc.month_of(now_date()))
        for k in range(14):
            for _n, pay in svc.schedule_dates(freq, anchor, d1, d2, wk, svc.shift_month(m, k), nth, wday):
                if pay >= now_date():
                    out.append(pay.strftime("%a %b ") + str(pay.day))
            if len(out) >= 6:
                break
        return jsonify(dates=out[:6])

    @app.route("/pay")
    @app.route("/pay/<int:year>")
    def pay(year=None):
        con = db()
        year = year or now_date().year
        svc.fill_year(con, now_date())
        for mm in range(1, 13):
            svc.generate_income(con, f"{year}-{mm:02d}")
        rows = con.execute("SELECT * FROM income_items WHERE pay_date>=? AND pay_date<=? ORDER BY pay_date, name",
                           (f"{year}-01-01", f"{year}-12-31")).fetchall()
        months = {}
        for r in rows:
            months.setdefault(r["pay_date"][:7], []).append(r)
        return render_template("pay.html", year=year, months=[(m, date(int(m[:4]), int(m[5:]), 1).strftime("%B"), v) for m, v in sorted(months.items())],
                               scheds=svc.month_schedules(con), freqs=svc.FREQS, total=sum(r["amount"] for r in rows), n=len(rows),
                               n_exp=sum(1 for r in rows if not r["confirmed"]), now_month=now_date().month if year == now_date().year else 1, page="settings")

    # ------------------------------------------------------------ balances
    @app.route("/balances")
    def balances():
        accts = svc.accounts_with_balance(db())
        cards = [a for a in accts if a["credit_limit"]]
        tpl_total = db().execute("SELECT COALESCE(SUM(amount),0) FROM bill_templates WHERE active=1").fetchone()[0]
        return render_template("balances.html", accts=accts, total=sum(a["balance"] for a in accts),
                               card_bal=sum(a["balance"] for a in cards), card_lim=sum(a["credit_limit"] for a in cards),
                               over=sum(1 for a in cards if a["balance"] > a["credit_limit"]), tpl_total=tpl_total, page="balances")

    @app.get("/sheet/account")
    def sheet_account():
        aid = request.args.get("id", type=int)
        a = None
        if aid:
            a = next((x for x in svc.accounts_with_balance(db(), True) if x["id"] == aid), None)
        hist = db().execute("SELECT as_of, balance, source FROM balance_snapshots WHERE account_id=? ORDER BY as_of DESC, id DESC LIMIT 8", (aid,)).fetchall() if aid else []
        return render_template("sheet_account.html", a=a, hist=hist)

    @app.post("/accounts")
    def create_account():
        f = request.form
        name = f["name"].strip()
        if not name:
            abort(400)
        kind = "affirm" if name.lower().startswith("affirm") else "card" if f.get("limit") else "loan"
        con = db()
        try:
            aid = con.execute("INSERT INTO accounts(name,kind,apr,credit_limit,payment,due_day) VALUES(?,?,?,?,?,?)",
                              (name, kind, float(f.get("apr") or 0) / 100, svc.to_cents(f["limit"]) or None, svc.to_cents(f.get("payment", 0)),
                               int(f["due_day"]) if f.get("due_day") else None)).lastrowid
        except sqlite3.IntegrityError:
            return jsonify(ok=False, error="An account with that name already exists"), 409
        svc.record_balance(con, aid, svc.to_cents(f.get("balance", 0)), now_date().isoformat(), "manual")
        if f.get("add_payment") == "1" and svc.to_cents(f.get("payment", 0)) > 0:
            ym = f.get("month") or svc.month_of(now_date())
            pay = f.get("pay_date") or svc.clamp_day(ym, 28).isoformat()
            svc.add_obligation(con, ym, name, svc.to_cents(f["payment"]), pay, pay, "debt")
        con.commit()
        return jsonify(ok=True)

    @app.post("/accounts/<int:aid>")
    def edit_account(aid):
        f, con = request.form, db()
        con.execute("UPDATE accounts SET apr=?, credit_limit=?, payment=? WHERE id=?",
                    (float(f.get("apr") or 0) / 100, svc.to_cents(f["limit"]) or None, svc.to_cents(f.get("payment", 0)), aid))
        new_bal = svc.to_cents(f["balance"])
        if new_bal != svc.current_balance(con, aid):
            svc.record_balance(con, aid, new_bal, now_date().isoformat(), "manual")
        con.commit()
        return jsonify(ok=True)

    @app.post("/accounts/<int:aid>/delete")
    def delete_account(aid):
        db().execute("UPDATE accounts SET active=0 WHERE id=?", (aid,))
        db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ history
    @app.route("/history")
    def history():
        con = db()
        kind = request.args.get("kind", "all")
        acct = request.args.get("account", type=int)
        where, args = "", []
        if kind in ("bill", "debt"):
            where, args = " AND kind=?", [kind]
        if acct:
            where += " AND account_id=?"
            args.append(acct)
        months = con.execute(f"""SELECT month, SUM(planned_amount) planned,
                SUM(CASE WHEN paid_at IS NOT NULL THEN COALESCE(paid_amount,planned_amount) ELSE 0 END) paid,
                SUM(CASE WHEN paid_at IS NOT NULL AND substr(paid_at,1,10) <= due_date THEN 1 ELSE 0 END) ontime,
                SUM(CASE WHEN paid_at IS NOT NULL AND substr(paid_at,1,10) > due_date THEN 1 ELSE 0 END) late,
                SUM(CASE WHEN paid_at IS NULL AND due_date < ? THEN 1 ELSE 0 END) overdue
                FROM obligations WHERE month <= ?{where} GROUP BY month ORDER BY month DESC LIMIT 12""",
                             [now_date().isoformat(), svc.month_of(now_date()), *args]).fetchall()[::-1]
        start = svc.tracking_start(con)
        months = [dict(m, tracked=m["month"] >= start) for m in months]
        for m in months:
            if not m["tracked"]:                   # months before tracking start have no recorded paid dates
                m.update(ontime=None, late=None, overdue=0)
        accts = con.execute("SELECT id, name FROM accounts WHERE active=1 ORDER BY name").fetchall()
        detail = []
        if acct:
            detail = con.execute("SELECT month, planned_amount, paid_amount, paid_at, due_date FROM obligations WHERE account_id=? AND month <= ? ORDER BY month DESC LIMIT 12",
                                 (acct, svc.month_of(now_date()))).fetchall()
        return render_template("history.html", months=months, kind=kind, acct=acct, accts=accts, detail=detail, page="history",
                               chart=_bars(months), today_iso=now_date().isoformat())

    def _bars(months):
        if not months:
            return ""
        mx = max(max(m["planned"], 1) for m in months)
        W, H, left = 560, 300, 20
        bw = min(80, (W - left) / len(months) - 20)
        out = [f'<line x1="{left}" y1="{H-30}" x2="{W-10}" y2="{H-30}" stroke="var(--line)"/>']
        for i, m in enumerate(months):
            x = left + 20 + i * ((W - left - 20) / len(months))
            ph, ah = m["planned"] / mx * (H - 90), m["paid"] / mx * (H - 90)
            out.append(f'<rect x="{x:.0f}" y="{H-30-ph:.0f}" width="{bw:.0f}" height="{ph:.0f}" rx="6" fill="var(--line)"/>')
            out.append(f'<rect x="{x:.0f}" y="{H-30-ah:.0f}" width="{bw:.0f}" height="{ah:.0f}" rx="6" fill="var(--accent)"/>')
            lab = date(int(m["month"][:4]), int(m["month"][5:]), 1).strftime("%b")
            out.append(f'<text x="{x+bw/2:.0f}" y="{H-12}" text-anchor="middle">{lab}</text>')
            out.append(f'<text x="{x+bw/2:.0f}" y="{H-36-ph:.0f}" text-anchor="middle" style="fill:var(--ink);font-weight:700;font-size:12px">{svc.dollars(m["planned"])}</text>')
        return "".join(out)

    # ------------------------------------------------------------ projection
    @app.route("/projection")
    def proj():
        con = db()
        strat = request.args.get("s", "planned")
        if strat not in ("planned", "avalanche", "snowball"):
            strat = "planned"
        extra = request.args.get("x", 0, type=int)
        accts = svc.accounts_with_balance(con)
        base = con.execute("SELECT COALESCE(SUM(planned_amount),0) FROM obligations WHERE month=? AND kind='debt'", (svc.month_of(now_date()),)).fetchone()[0]
        if not base:
            base = sum(a["payment"] for a in accts)
        budget = max(50000, base + extra * 100)
        r = projection.simulate([dict(name=a["name"], balance=a["balance"], apr=a["apr"], payment=a["payment"]) for a in accts], budget, strat)
        start = sum(a["balance"] for a in accts)
        this_month = svc.month_of(now_date())
        svc.generate_income(con, this_month)
        income = sum(i["amount"] for i in svc.month_income(con, this_month))
        fixed = con.execute("SELECT COALESCE(SUM(planned_amount),0) FROM obligations WHERE month=? AND kind!='debt'", (this_month,)).fetchone()[0]
        afford = None
        if income:
            spare = income - fixed
            afford = dict(income=income, fixed=fixed, spare=spare, gap=spare - budget,
                          more=max(0, (spare - base) // 100) if spare > base else 0)
        done = svc.shift_month(svc.month_of(now_date()), r["months"])
        return render_template("projection.html", r=r, strat=strat, extra=extra, budget=budget, base=base, start=start,
                               done=date(int(done[:4]), int(done[5:]), 1).strftime("%b %Y"), chart=_line(r, start), afford=afford,
                               payoff=[dict(a, when=(lambda mm: date(int(mm[:4]), int(mm[5:]), 1).strftime("%b %Y"))(svc.shift_month(svc.month_of(now_date()), a["paid_off_month"])) if a["paid_off_month"] else "-")
                                       for a in sorted(r["accounts"], key=lambda a: a["paid_off_month"] or 999)[:10]],
                               month0=svc.month_of(now_date()), page="proj")

    def _line(r, start):
        W, H, L, B = 620, 300, 56, 30
        n, mx = len(r["series"]), max(start, 1)
        if not n:
            return ""
        x = lambda i: L + i / max(1, n) * (W - L - 14)
        y = lambda v: H - B - v / mx * (H - B - 20)
        pts = [(0, start)] + [(i + 1, v) for i, v in enumerate(r["series"])]
        path = " ".join(("L" if i else "M") + f"{x(a):.1f} {y(b):.1f}" for i, (a, b) in enumerate(pts))
        s = "".join(f'<line x1="{L}" x2="{W-10}" y1="{H-B-i/4*(H-B-20):.0f}" y2="{H-B-i/4*(H-B-20):.0f}" stroke="var(--line)"/>'
                    f'<text x="{L-8}" y="{H-B-i/4*(H-B-20)+4:.0f}" text-anchor="end">{round(mx*i/4/100000)}k</text>' for i in range(5))
        s += f'<path d="{path} L {x(n):.1f} {H-B} L {x(0):.1f} {H-B} Z" fill="var(--accent)" opacity=".18"/><path d="{path}" fill="none" stroke="var(--accent)" stroke-width="3"/>'
        step = max(1, -(-n // 6))
        base = svc.month_of(now_date())
        for i in range(0, n, step):
            mm = svc.shift_month(base, i)
            s += f'<text x="{x(i):.0f}" y="{H-10}" text-anchor="middle">{date(int(mm[:4]), int(mm[5:]), 1).strftime("%b")} \'{mm[2:4]}</text>'
        return s

    # ------------------------------------------------------------ recurring + settings
    @app.route("/recurring")
    def recurring():
        t = db().execute("SELECT * FROM bill_templates ORDER BY active DESC, due_day, name").fetchall()
        return render_template("recurring.html", tpls=t, total=sum(x["amount"] for x in t if x["active"]), page="settings")

    @app.get("/sheet/template")
    def sheet_template():
        tid = request.args.get("id", type=int)
        t = db().execute("SELECT * FROM bill_templates WHERE id=?", (tid,)).fetchone() if tid else None
        return render_template("sheet_template.html", t=t, nextm=svc.shift_month(svc.month_of(now_date()), 1))

    @app.post("/templates")
    def save_template():
        f, con = request.form, db()
        name, amt, day = f["name"].strip(), svc.to_cents(f["amount"]), int(f["due_day"])
        if not name or amt <= 0:
            abort(400)
        pay = int(f.get("pay_day") or day)
        if f.get("id"):
            con.execute("UPDATE bill_templates SET name=?, amount=?, due_day=?, pay_day=? WHERE id=?", (name, amt, day, pay, f["id"]))
        else:
            con.execute("INSERT INTO bill_templates(name,amount,due_day,pay_day) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET amount=excluded.amount, due_day=excluded.due_day, pay_day=excluded.pay_day, active=1",
                        (name, amt, day, pay))
        con.commit()
        return jsonify(ok=True)

    @app.post("/templates/<int:tid>/toggle")
    def toggle_template(tid):
        db().execute("UPDATE bill_templates SET active=1-active WHERE id=?", (tid,))
        db().commit()
        return jsonify(ok=True)

    @app.post("/templates/<int:tid>/delete")
    def delete_template(tid):
        db().execute("DELETE FROM bill_templates WHERE id=?", (tid,))
        db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ wi-fi
    @app.route("/wifi")
    def wifi_page():
        st = wifi.status()
        setup = wifi.is_setup_client(request.remote_addr)
        cfg = wifi.hotspot_config(os.path.join(app.config["DATA_DIR"], "hotspot.json"))
        return render_template("wifi.html", st=st, setup=setup, hotspot=cfg, page="settings")

    @app.get("/wifi/scan")
    def wifi_scan():
        return jsonify(networks=wifi.scan())

    @app.post("/wifi/join")
    def wifi_join():
        ssid, pw = request.form.get("ssid", "").strip(), request.form.get("password", "")
        err = wifi.validate(ssid, pw)
        if err:
            return jsonify(ok=False, error=err), 400
        wifi.join_async(ssid, pw, hidden=request.form.get("hidden") == "1")
        return jsonify(ok=True)

    @app.get("/wifi/result")
    def wifi_result():
        return jsonify(wifi.RESULT)

    # ------------------------------------------------------------ safe shutdown (Pi only)
    @app.route("/shutdown", methods=["GET", "POST"])
    def shutdown_page():
        if not app.config["APPLIANCE"]:
            abort(404)
        done = request.method == "POST"
        if done:
            power.shutdown_soon()
        return render_template("shutdown.html", done=done, page="settings")

    @app.context_processor
    def _appliance_flag():
        return {"appliance": app.config["APPLIANCE"]}          # Pi-only rows (Wi-Fi, remote support); every page can ask

    @app.route("/settings")
    def settings():
        con = db()
        n = con.execute("SELECT COUNT(*) FROM bill_templates WHERE active=1").fetchone()[0]
        last = None
        return render_template("settings.html", n_tpl=n, page="settings", wst=wifi.status(), sup=support.state() if app.config["APPLIANCE"] else None, s={k: svc.get_setting(con, k) for k in
                               ("alert_lead_days", "sound_on", "repeat_minutes", "quiet_start", "quiet_end", "support_access", "company_seconds", "company_shuffle", "tracking_start", "theme")},
                               month_opts=[(m, date(int(m[:4]), int(m[5:]), 1).strftime("%B %Y")) for m in (svc.shift_month("2026-10", i) for i in range(15))],
                               n_photos=con.execute("SELECT COUNT(*) FROM photos").fetchone()[0])

    SETTING_RULES = {"alert_lead_days": ("int", 0, 14), "repeat_minutes": ("int", 5, 240), "company_seconds": ("int", 3, 120),
                     "sound_on": ("bool",), "support_access": ("bool",), "company_shuffle": ("bool",),
                     "quiet_start": ("time",), "quiet_end": ("time",), "tracking_start": ("month",), "theme": ("enum", ("auto", "light", "dark"))}

    def _valid_setting(k, v):
        rule = SETTING_RULES[k]
        if rule[0] == "int":
            return v.isdigit() and rule[1] <= int(v) <= rule[2]
        if rule[0] == "bool":
            return v in ("0", "1")
        if rule[0] == "enum":
            return v in rule[1]
        if rule[0] == "month":
            return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", v))
        return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v))

    @app.post("/settings")
    def save_settings():
        con = db()
        for k in SETTING_RULES:
            if k in request.form:
                if not _valid_setting(k, request.form[k]):
                    return jsonify(ok=False, error=f"Invalid value for {k}"), 400
                if k == "support_access":
                    ok, msg = support.apply(request.form[k] == "1")
                    if not ok and msg != "tailscale not installed":
                        return jsonify(ok=False, error="Could not change remote support access. Nothing was changed."), 502
                svc.set_setting(con, k, request.form[k])
        return jsonify(ok=True)

    @app.get("/backup")
    def backup():
        """Consistent snapshot of the live database via SQLite's online backup API."""
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        dst = sqlite3.connect(tmp)
        db().backup(dst)
        dst.close()
        name = f"{re.sub(r'[^a-z0-9]+', '-', app.config['APP_NAME'].lower()).strip('-')}-{now_date().isoformat()}.db"
        resp = send_file(tmp, as_attachment=True, download_name=name)
        resp.call_on_close(lambda: os.path.exists(tmp) and os.remove(tmp))
        return resp

    @app.get("/manifest.webmanifest")
    def manifest():
        data = {"name": app.config["APP_NAME"], "short_name": app.config["APP_SHORT"], "start_url": "/", "scope": "/", "display": "standalone",
                "orientation": "landscape", "background_color": "#14181d", "theme_color": "#14181d",
                "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                          {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                          {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}
        return Response(json.dumps(data), mimetype="application/manifest+json")

    @app.get("/sw.js")
    def sw():
        # Install-only worker: it caches nothing, so the app can never serve a stale page (see the recipe-box lesson).
        js = "self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});"
        r = Response(js, mimetype="application/javascript")
        r.headers["Cache-Control"] = "no-cache"
        return r

    @app.get("/healthz")
    def healthz():
        db().execute("SELECT 1")
        return Response("ok", mimetype="text/plain")

    return app
