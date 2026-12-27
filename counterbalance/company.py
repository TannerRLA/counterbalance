"""Company mode: a photo slideshow that replaces the budget while guests are over. Entering needs no PIN, leaving
does, and the server refuses every budget page while it is on, so nothing financial is reachable from the tablet."""
import os
import time
from urllib.parse import urlsplit

from markupsafe import Markup

from flask import abort, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.security import check_password_hash

from . import photos, service as svc

COMPANY_OK = {"company", "company_photos", "company_exit", "company_on", "photo_file", "logout", "static", "healthz"}


def photo_dir(app):
    return os.path.join(app.config["DATA_DIR"], "photos")


def init_company(app, db):
    app.config["MAX_CONTENT_LENGTH"] = photos.MAX_UPLOAD_BYTES + 1024 * 1024

    def count(con):
        return con.execute("SELECT COUNT(*) FROM photos").fetchone()[0]

    # ------------------------------------------------------------ manage
    def phone_address():
        """The address a phone should open, or None when this page was opened as localhost (a phone cannot reach that)."""
        host = (urlsplit("//" + request.host).hostname or "").lower()
        if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost"):
            return None
        return request.host_url.rstrip("/") + url_for("photos_add")

    def qr_svg(text):
        try:
            import segno
        except ImportError:                                     # the address is still shown as text
            return None
        return Markup(segno.make(text, error="m").svg_inline(scale=1, border=1, omitsize=True, dark="#000000", light="#ffffff"))

    @app.route("/photos")
    def photos_page():
        con = db()
        rows = con.execute("SELECT * FROM photos ORDER BY id DESC").fetchall()
        addr = phone_address()
        return render_template("photos.html", rows=rows, total=sum(r["bytes"] for r in rows), limit=photos.MAX_PHOTOS, page="settings",
                               phone_url=addr, qr=qr_svg(addr) if addr else None)

    @app.route("/photos/add")
    def photos_add():
        """What the QR code opens on a phone: a bare page that only adds photos. Needs the PIN, and the PIN opens nothing else."""
        return render_template("photos_add.html", n=count(db()), limit=photos.MAX_PHOTOS)

    @app.post("/photos/upload")
    def photos_upload():
        con = db()
        f = request.files.get("photo")
        if f is None:
            return jsonify(ok=False, error="No photo was sent."), 400
        if count(con) >= photos.MAX_PHOTOS:
            return jsonify(ok=False, error=f"The photo limit ({photos.MAX_PHOTOS}) is reached. Remove some first."), 409
        d = photo_dir(app)
        try:
            row = photos.process(f.stream, d, f.filename)
        except photos.PhotoError as e:
            return jsonify(ok=False, error=str(e)), 400
        cur = con.execute("INSERT INTO photos(filename,original_name,width,height,bytes,added_at) VALUES(?,?,?,?,?,?)",
                          (row["filename"], row["original_name"], row["width"], row["height"], row["bytes"], row["added_at"]))
        con.commit()
        return jsonify(ok=True, id=cur.lastrowid)

    @app.post("/photos/<int:pid>/delete")
    def photos_delete(pid):
        con = db()
        r = con.execute("SELECT filename FROM photos WHERE id=?", (pid,)).fetchone()
        if r is None:
            abort(404)
        con.execute("DELETE FROM photos WHERE id=?", (pid,))
        con.commit()
        photos.remove_files(photo_dir(app), r["filename"])
        if count(con) == 0 and svc.get_setting(con, "company_mode") == "1":
            svc.set_setting(con, "company_mode", "0")          # nothing left to show
        return jsonify(ok=True)

    @app.get("/photo/<int:pid>/<kind>")
    def photo_file(pid, kind):
        if kind not in ("full", "thumb"):
            abort(404)
        r = db().execute("SELECT filename FROM photos WHERE id=?", (pid,)).fetchone()
        if r is None:
            abort(404)
        path = os.path.join(photo_dir(app), "thumbs" if kind == "thumb" else "", r["filename"])
        if not os.path.isfile(path):
            abort(404)
        resp = send_file(path, mimetype="image/jpeg", max_age=86400)
        resp.headers["Cache-Control"] = "private, max-age=86400"
        return resp

    # ------------------------------------------------------------ slideshow
    @app.get("/company")
    def company():
        con = db()
        preview = request.args.get("preview") == "1"
        if not preview and svc.get_setting(con, "company_mode") != "1":
            return redirect(url_for("index"))
        if count(con) == 0:
            return redirect(url_for("photos_page") if preview else url_for("index"))
        return render_template("company.html", preview=preview)

    @app.get("/company/photos.json")
    def company_photos():
        con = db()
        ids = [r["id"] for r in con.execute("SELECT id FROM photos ORDER BY id")]
        return jsonify(ids=ids, seconds=max(3, int(svc.get_setting(con, "company_seconds", "10"))),
                       shuffle=svc.get_setting(con, "company_shuffle", "1") == "1",
                       on=svc.get_setting(con, "company_mode") == "1")

    @app.post("/company/on")
    def company_on():
        con = db()
        if count(con) == 0:
            return jsonify(ok=False, error="Add at least one photo first (Settings, Company mode, Manage photos)."), 400
        svc.set_setting(con, "company_mode", "1")
        return jsonify(ok=True)

    @app.post("/company/exit")
    def company_exit():
        con = db()
        wait = max(0, int(float(svc.get_setting(con, "locked_until", "0")) - time.time()))
        if wait:
            return jsonify(ok=False, error=f"Too many tries. Wait {wait} seconds."), 429
        if not check_password_hash(svc.get_setting(con, "pin_hash") or "x", request.form.get("pin", "")):
            from .auth import lockout_seconds
            fails = int(svc.get_setting(con, "fail_count", "0")) + 1
            svc.set_setting(con, "fail_count", str(fails))
            if lockout_seconds(fails):
                svc.set_setting(con, "locked_until", str(time.time() + lockout_seconds(fails)))
            return jsonify(ok=False, error="Wrong PIN."), 403
        svc.set_setting(con, "fail_count", "0")
        svc.set_setting(con, "company_mode", "0")
        return jsonify(ok=True)
