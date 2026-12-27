"""PIN lock. One household PIN (4-8 digits), stored as a PBKDF2 hash. A session cookie keeps a tablet unlocked
for 30 days; changing the PIN signs every other device out. Wrong guesses lock the app out with growing delays."""
import os
import re
import secrets
import time
from datetime import timedelta
from urllib.parse import urlsplit

from flask import abort, jsonify, redirect, render_template, request, session, url_for
from flask.sessions import SecureCookieSessionInterface
from werkzeug.security import check_password_hash, generate_password_hash

from . import service as svc

PUBLIC = {"static", "healthz", "manifest", "sw", "login", "setup_pin", "logout", "trust", "trust_ca", "connect"}   # trust: the authority's public certificate only
# A PIN entered after scanning the "add photos" QR code unlocks only these, nothing else in the app (not even in Company mode).
PHOTO_OK = {"photos_add", "photos_upload", "photo_file", "logout", "static", "healthz"}
PIN_RE = re.compile(r"^\d{4,8}$")
HASH_METHOD = "pbkdf2:sha256:200000"


def secret_key(con):
    k = svc.get_setting(con, "secret_key")
    if not k:
        k = secrets.token_hex(32)
        svc.set_setting(con, "secret_key", k)
    return k


def _version(con):
    return (svc.get_setting(con, "pin_hash") or "")[-16:]


def lockout_seconds(fails):
    """0 for the first 4 wrong guesses, then 30s, 60s, 120s ... capped at 15 minutes."""
    return 0 if fails < 5 else min(900, 30 * 2 ** (fails - 5))


class _EmbedSessions(SecureCookieSessionInterface):
    """Opt-in (CB_ALLOW_EMBED=1): over HTTPS, let the login cookie travel when this app is shown inside a page from
    another address (a Home Assistant dashboard card). Browsers only accept SameSite=None together with Secure, so plain
    HTTP keeps the normal Lax cookie. Off by default: Lax is the safer setting."""
    @staticmethod
    def _embedded():
        return request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"

    def get_cookie_samesite(self, app):
        return "None" if self._embedded() else "Lax"

    def get_cookie_secure(self, app):
        return self._embedded()


def init_auth(app, db, wifi):
    app.permanent_session_lifetime = timedelta(days=30)
    app.config.update(SESSION_COOKIE_NAME="counterbalance_session", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    if os.environ.get("CB_ALLOW_EMBED", "").lower() in ("1", "true", "yes", "on"):
        app.session_interface = _EmbedSessions()

        @app.before_request
        def same_origin_writes():
            # SameSite=None gives up the browser's cross-site POST protection, so check it here: a write must come from
            # this app's own pages (the page inside the frame), never from another site that merely embeds or links it.
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                origin = request.headers.get("Origin")
                if origin and urlsplit(origin).netloc != request.host:
                    abort(403)

    @app.before_request
    def gate():
        ep = request.endpoint
        if ep is None:
            # unknown path: a phone on the setup hotspot probing for a captive portal (/generate_204,
            # /hotspot-detect.html, ...) must get a redirect to the setup page, not a 404
            if request.method == "GET" and wifi.is_setup_client(request.remote_addr):
                return redirect(url_for("wifi_page"))
            return None
        if ep in PUBLIC:
            return None
        setup_client = wifi.is_setup_client(request.remote_addr)
        if setup_client:                                   # joined the Pi's own setup hotspot: Wi-Fi setup only
            if ep.startswith("wifi_"):
                return None
            return redirect(url_for("wifi_page")) if request.method == "GET" else (jsonify(error="setup mode"), 403)
        con = db()
        if not svc.get_setting(con, "pin_hash"):
            return redirect(url_for("setup_pin")) if request.method == "GET" else (jsonify(error="set a PIN first"), 403)
        if session.get("v") and session["v"] == _version(con):
            if session.get("scope") == "photos":
                if ep in PHOTO_OK:
                    return None
                return redirect(url_for("photos_add")) if request.method == "GET" else (jsonify(error="photos only"), 403)
            if svc.get_setting(con, "company_mode") == "1":
                from .company import COMPANY_OK
                if ep not in COMPANY_OK:
                    return redirect(url_for("company")) if request.method == "GET" else (jsonify(error="company mode"), 403)
            return None
        if request.method != "GET" or request.path.startswith(("/api/", "/sheet/", "/wifi/")):
            return jsonify(error="locked"), 401
        return redirect(url_for("login", next=request.full_path.rstrip("?")))

    def _safe_next(n):
        return n if n and n.startswith("/") and not n.startswith("//") else url_for("index")

    def _unlock(con, scope=None):
        session.clear()
        session.permanent = True
        session["v"] = _version(con)
        if scope:
            session["scope"] = scope

    @app.route("/setup-pin", methods=["GET", "POST"])
    def setup_pin():
        con = db()
        if svc.get_setting(con, "pin_hash"):
            return redirect(url_for("index"))
        if request.method == "POST":
            pin, again = request.form.get("pin", ""), request.form.get("again", "")
            if not PIN_RE.match(pin):
                return render_template("setup_pin.html", error="Use 4 to 8 digits.")
            if pin != again:
                return render_template("setup_pin.html", error="The two PINs do not match. Try again.")
            svc.set_setting(con, "pin_hash", generate_password_hash(pin, method=HASH_METHOD))
            _unlock(con)
            return redirect(url_for("index"))
        return render_template("setup_pin.html", error=None)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        con = db()
        if not svc.get_setting(con, "pin_hash"):
            return redirect(url_for("setup_pin"))
        nxt = _safe_next(request.values.get("next"))
        wait = max(0, int(float(svc.get_setting(con, "locked_until", "0")) - time.time()))
        if request.method == "POST":
            # The page sends the PIN in the background (X-Requested-With: fetch) because Chrome shows a full-page
            # "information you're about to submit is not secure" warning when a form is submitted over plain HTTP.
            bg = request.headers.get("X-Requested-With") == "fetch"
            if wait:
                msg = f"Too many tries. Wait {wait} seconds."
                return (jsonify(ok=False, error=msg, wait=wait), 429) if bg else (render_template("login.html", error=msg, wait=wait, next=nxt), 429)
            if check_password_hash(svc.get_setting(con, "pin_hash"), request.form.get("pin", "")):
                svc.set_setting(con, "fail_count", "0")
                _unlock(con, "photos" if urlsplit(nxt).path == url_for("photos_add") else None)
                return jsonify(ok=True, next=nxt) if bg else redirect(nxt)
            fails = int(svc.get_setting(con, "fail_count", "0")) + 1
            svc.set_setting(con, "fail_count", str(fails))
            lock = lockout_seconds(fails)
            if lock:
                svc.set_setting(con, "locked_until", str(time.time() + lock))
            msg = "Wrong PIN." + (f" Locked for {lock} seconds." if lock else "")
            return (jsonify(ok=False, error=msg, wait=lock), 401) if bg else (render_template("login.html", error=msg, wait=lock, next=nxt), 401)
        return render_template("login.html", error=None, wait=wait, next=nxt)

    @app.route("/lock")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/sheet/pin")
    def sheet_pin():
        return render_template("sheet_pin.html")

    @app.post("/pin/change")
    def change_pin():
        con = db()
        cur, new, again = (request.form.get(k, "") for k in ("current", "new", "again"))
        wait = max(0, int(float(svc.get_setting(con, "locked_until", "0")) - time.time()))
        if wait:
            return jsonify(ok=False, error=f"Too many tries. Wait {wait} seconds."), 429
        if not check_password_hash(svc.get_setting(con, "pin_hash"), cur):
            fails = int(svc.get_setting(con, "fail_count", "0")) + 1
            svc.set_setting(con, "fail_count", str(fails))
            if lockout_seconds(fails):
                svc.set_setting(con, "locked_until", str(time.time() + lockout_seconds(fails)))
            return jsonify(ok=False, error="The current PIN is not right."), 403
        if not PIN_RE.match(new):
            return jsonify(ok=False, error="The new PIN must be 4 to 8 digits."), 400
        if new != again:
            return jsonify(ok=False, error="The two new PINs do not match."), 400
        svc.set_setting(con, "fail_count", "0")
        svc.set_setting(con, "pin_hash", generate_password_hash(new, method=HASH_METHOD))
        _unlock(con)          # this tablet stays signed in; every other device must use the new PIN
        return jsonify(ok=True)
