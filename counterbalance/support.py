"""'Support access' switch: on = the Pi is connected to the owner's Tailscale network (so the maintainer can SSH in);
off = disconnected, and it stays off across reboots until switched on again. The household controls it."""
import json
import subprocess

HOSTNAME = "counterbalance"


def _default_run(args, timeout=30):
    try:
        p = subprocess.run(["tailscale", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return 127, "tailscale not installed"
    except subprocess.TimeoutExpired:
        return 124, "tailscale timed out"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


run = _default_run


def set_runner(fn):
    global run
    run = fn or _default_run


def apply(on):
    """Returns (ok, message). Never raises."""
    if on:
        rc, out = run(["up", "--ssh", f"--hostname={HOSTNAME}"], timeout=25)
    else:
        rc, out = run(["down"])
    return rc == 0, out.strip()[:200]


def state():
    """What the settings page shows: is Tailscale installed on this device, and is it connected right now?"""
    rc, out = run(["status", "--json"], timeout=8)
    if rc == 127:
        return {"installed": False, "running": False}
    try:
        return {"installed": True, "running": json.loads(out).get("BackendState") == "Running"}
    except ValueError:
        return {"installed": True, "running": False}
