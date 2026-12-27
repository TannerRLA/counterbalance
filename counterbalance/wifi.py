"""Wi-Fi control through NetworkManager's nmcli. Every call goes through `run`, which tests replace with a fake,
so none of the logic here needs a real radio. Credentials are passed as argv items (never through a shell)."""
import json
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

HOTSPOT_CON = "CounterBalanceSetup"
HOTSPOT_NET = "10.42.0."          # NetworkManager's default shared-mode subnet; the Pi is 10.42.0.1
IFACE = "wlan0"


def _default_run(args, timeout=45):
    try:
        p = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return 127, "nmcli not found"
    except subprocess.TimeoutExpired:
        return 124, "nmcli timed out"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


run = _default_run


def set_runner(fn):
    global run
    run = fn or _default_run
    _cache["t"] = 0


def split_terse(line):
    """Split an `nmcli -t` line on unescaped colons and unescape \\: and \\\\."""
    return [p.replace("\\:", ":").replace("\\\\", "\\") for p in re.split(r"(?<!\\):", line)]


# ---------------------------------------------------------------- hotspot credentials
def hotspot_config(path):
    p = Path(path)
    if p.exists():
        return json.loads(p.read_text())
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"          # no look-alike characters
    cfg = {"ssid": "CounterBalance-Setup", "password": "".join(secrets.choice(alphabet) for _ in range(8))}
    p.write_text(json.dumps(cfg))
    p.chmod(0o600)
    return cfg


# ---------------------------------------------------------------- status
_cache = {"t": 0, "v": None}


def status(max_age=3):
    if time.time() - _cache["t"] < max_age and _cache["v"] is not None:
        return _cache["v"]
    rc, out = run(["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    st = {"connected": False, "hotspot": False, "ssid": None, "ip": None, "profile": None, "ok": rc == 0}
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 4 and f[0] == IFACE and f[1] == "wifi":
            if f[2] == "connected":
                st["profile"] = f[3]
                st["hotspot"] = f[3] == HOTSPOT_CON
                st["connected"] = not st["hotspot"]
    if st["profile"]:
        rc, out = run(["-t", "-g", "802-11-wireless.ssid", "connection", "show", st["profile"]])
        st["ssid"] = out.strip() if rc == 0 else st["profile"]
        rc, out = run(["-t", "-g", "IP4.ADDRESS", "device", "show", IFACE])
        m = re.search(r"(\d+\.\d+\.\d+\.\d+)", out)
        st["ip"] = m.group(1) if m else None
    _cache.update(t=time.time(), v=st)
    return st


def is_setup_client(addr):
    """True only for a device that joined the Pi's own setup hotspot."""
    if not addr or not addr.startswith(HOTSPOT_NET):
        return False
    return status()["hotspot"]


# ---------------------------------------------------------------- scan / validate / join
def scan(rescan=True):
    rc, out = run(["-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "device", "wifi", "list", "ifname", IFACE, "--rescan", "yes" if rescan else "no"], timeout=30)
    best = {}
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) < 4 or not f[0]:
            continue
        ssid, sig = f[0], int(f[1] or 0)
        if ssid == HOTSPOT_CON:
            continue
        if ssid not in best or sig > best[ssid]["signal"]:
            best[ssid] = {"ssid": ssid, "signal": sig, "secure": bool(f[2].strip()), "in_use": f[3].strip() == "*"}
    return sorted(best.values(), key=lambda n: -n["signal"])


def validate(ssid, password):
    if not ssid or len(ssid.encode()) > 32 or "\n" in ssid or "\x00" in ssid:
        return "Enter the network name (up to 32 characters)."
    if password and not (8 <= len(password) <= 63):
        return "A Wi-Fi password is 8 to 63 characters."
    if "\n" in password or "\x00" in password:
        return "That password has a character that cannot be used."
    return None


def join(ssid, password, hidden=False):
    err = validate(ssid, password)
    if err:
        return False, err
    args = ["device", "wifi", "connect", ssid, "ifname", IFACE]
    if password:
        args += ["password", password]
    if hidden:
        args += ["hidden", "yes"]
    rc, out = run(args, timeout=60)
    if rc == 0:
        _cache["t"] = 0
        return True, "Connected."
    low = out.lower()
    if "secrets were required" in low or "password" in low or "802.1x" in low:
        return False, "The Wi-Fi password was not accepted."
    if "no network with ssid" in low:
        return False, "That network was not found. Move closer to the router and try again."
    return False, "Could not connect. Check the name and password and try again."


def hotspot_start(ssid, password):
    """Open the setup hotspot as plain WPA2 (CCMP, no PMF). The default `device wifi hotspot` offers
    WPA3/SAE alongside WPA2 and the Pi's Wi-Fi chip then often cannot complete a join (found 2026-12-12:
    the hotspot appeared on the tablet but no device ever associated)."""
    run(["connection", "delete", HOTSPOT_CON])
    rc, out = run(["connection", "add", "type", "wifi", "ifname", IFACE, "con-name", HOTSPOT_CON,
                   "autoconnect", "no", "ssid", ssid,
                   "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg", "802-11-wireless.channel", "6",
                   "ipv4.method", "shared", "ipv6.method", "ignore",
                   "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.proto", "rsn",
                   "wifi-sec.pairwise", "ccmp", "wifi-sec.group", "ccmp", "wifi-sec.pmf", "disable",
                   "wifi-sec.psk", password], timeout=30)
    if rc == 0:
        rc, out = run(["connection", "up", HOTSPOT_CON, "ifname", IFACE], timeout=40)
    _cache["t"] = 0
    return rc == 0


def hotspot_stop():
    rc, _ = run(["connection", "down", HOTSPOT_CON])
    _cache["t"] = 0
    return rc == 0


def saved_profiles():
    rc, out = run(["-t", "-f", "NAME,TYPE", "connection", "show"])
    names = []
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 2 and f[1] == "802-11-wireless" and f[0] != HOTSPOT_CON:
            names.append(f[0])
    return names


def try_saved():
    for n in saved_profiles():
        rc, _ = run(["connection", "up", n, "ifname", IFACE], timeout=40)
        if rc == 0:
            _cache["t"] = 0
            return True
    return False


# ---------------------------------------------------------------- background join used by the web page
RESULT = {"state": "idle", "message": "", "at": 0}


def join_async(ssid, password, hidden=False, delay=2.0):
    """Reply to the browser first, then switch networks (the tablet may lose the Pi while this runs)."""
    RESULT.update(state="working", message="Connecting...", at=time.time())

    def work():
        time.sleep(delay)
        was_hotspot = status(0)["hotspot"]
        if was_hotspot:
            hotspot_stop()
        ok, msg = join(ssid, password, hidden)
        if not ok:
            try_saved()
            if was_hotspot and not status(0)["connected"]:
                pass        # the watchdog restarts the hotspot if nothing connects
        RESULT.update(state="ok" if ok else "failed", message=msg, at=time.time())

    threading.Thread(target=work, daemon=True).start()
