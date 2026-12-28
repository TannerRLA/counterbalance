"""'Shut down' button: a clean power-off so the household never has to pull the plug on the Pi.
The app runs as a normal user, so this relies on a polkit rule (in the deploy folder, next to the NetworkManager one) that lets that user power off."""
import subprocess
import threading

DELAY = 3.0                      # seconds, so the "safe to unplug soon" page reaches the tablet before the network goes down


def _default_run(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 127, str(e)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


run = _default_run


def set_runner(fn):
    global run
    run = fn or _default_run


def shutdown_soon(delay=None):
    """Powers the device off after a short delay. Returns immediately."""
    t = threading.Timer(DELAY if delay is None else delay, lambda: run(["systemctl", "poweroff"]))
    t.daemon = True
    t.start()
    return t
