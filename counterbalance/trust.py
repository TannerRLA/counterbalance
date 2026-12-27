"""Secure-connection help: the local certificate authority's PUBLIC certificate, and a page that walks each device
through trusting it once. The authority itself and its private key are made by cert/ensure_cert.sh (see README); this
file only reads the public parts: ca.crt and names.txt (the addresses the certificate covers)."""
import os
from urllib.parse import urlsplit

from flask import abort, redirect, render_template, request, send_file

from . import qr


def _with_port(h, port):
    h = f"[{h}]" if ":" in h else h
    return f"{h}:{port}" if port else h


def _port(env):
    p = os.environ.get(env, "")
    return "" if p in ("80", "443") else p


def http_origin():
    """http://host[:port] for the address this request used. A QR code must use this, not an https address, so a phone that does
    not trust the certificate yet can still open it. Falls back to the request's own address when the HTTP port is not known."""
    h = (urlsplit("//" + request.host).hostname or "").lower()
    if (request.is_secure or request.headers.get("X-Forwarded-Proto") == "https") and os.environ.get("CB_HTTP_PORT"):
        return "http://" + _with_port(h, _port("CB_HTTP_PORT"))
    return request.host_url.rstrip("/")


def init_trust(app):
    def tls_dir():
        return os.environ.get("CB_TLS_DIR") or os.path.join(app.config["DATA_DIR"], "tls")

    def names():
        try:
            with open(os.path.join(tls_dir(), "names.txt")) as f:
                return [ln.strip().split(":", 1)[1] for ln in f if ":" in ln]
        except OSError:
            return []

    def ca_path():
        p = os.path.join(tls_dir(), "ca.crt")
        return p if os.path.isfile(p) else None

    def secure():
        return request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"

    def host():
        return (urlsplit("//" + request.host).hostname or "").lower()

    with_port = _with_port

    @app.route("/trust")
    def trust():
        cover = names()
        https_port = os.environ.get("CB_HTTPS_PORT", "")
        http_port = os.environ.get("CB_HTTP_PORT", "")
        if http_port in ("80", ""):
            http_port = ""
        if https_port == "443":
            https_port = ""
        h = host()
        local = h in ("localhost", "127.0.0.1", "::1")
        addrs = [f"https://{with_port(n, https_port)}" for n in cover if n not in ("localhost", "127.0.0.1")]
        mine = f"https://{with_port(h, https_port)}" if h in cover and not local else None
        phone = None if local else f"http://{with_port(h, http_port)}/trust"
        return render_template("trust.html", have_ca=ca_path() is not None, secure=secure(), host=h, covered=h in cover, local=local,
                               addrs=addrs, mine=mine, phone_url=phone, qr=qr.svg(phone) if phone else None, page="settings")

    @app.get("/trust/ca.crt")
    def trust_ca():
        p = ca_path()
        if not p:
            abort(404)
        return send_file(p, mimetype="application/x-x509-ca-cert", as_attachment=True, download_name="counterbalance-ca.crt")

    @app.get("/connect")
    def connect():
        """What a QR code opens on a phone. If this machine has HTTPS and the phone already trusts its certificate, the page
        carries on over HTTPS by itself; if not, it shows the one-time install steps right here, so the PIN is never typed
        over plain HTTP by accident. Without HTTPS set up it simply carries on to the page."""
        to = request.args.get("to", "/")
        to = to if to.startswith("/") and not to.startswith("//") else "/"
        h = host()
        base = None
        if ca_path() and not secure() and h in names() and h not in ("localhost", "127.0.0.1"):
            base = "https://" + with_port(h, _port("CB_HTTPS_PORT"))
        if base is None:
            return redirect(to)
        return render_template("connect.html", base=base, to=to)
