"""Keeps the Pi reachable. If the home Wi-Fi is gone for 90 seconds (new router, wrong password, power cut where the
router boots slower than the Pi) it opens its own setup hotspot. While the hotspot is up it retries the saved
networks every 3 minutes so a returning router does not leave the Pi stranded.
Run as a service:  python -m counterbalance.wifi_watchdog"""
import os
import time
from pathlib import Path

from . import wifi

GRACE = 90          # seconds without Wi-Fi before opening the hotspot
RETRY = 180         # seconds between saved-network retries while the hotspot is up


def decide(now, st, last_ok, hotspot_since):
    """Pure decision: returns 'start_hotspot', 'retry_saved' or None."""
    if st["connected"]:
        return None
    if st["hotspot"]:
        return "retry_saved" if now - hotspot_since >= RETRY else None
    return "start_hotspot" if now - last_ok >= GRACE else None


def main():
    data = Path(os.environ.get("CB_DATA", str(Path.home() / "counterbalance-data")))
    cfg = wifi.hotspot_config(data / "hotspot.json")
    last_ok = time.time()
    hotspot_since = 0.0
    while True:
        st = wifi.status(0)
        now = time.time()
        if st["connected"]:
            last_ok = now
        act = decide(now, st, last_ok, hotspot_since)
        if act == "start_hotspot":
            if wifi.hotspot_start(cfg["ssid"], cfg["password"]):
                hotspot_since = now
        elif act == "retry_saved":
            wifi.hotspot_stop()
            if not wifi.try_saved():
                time.sleep(2)
                wifi.hotspot_start(cfg["ssid"], cfg["password"])
            hotspot_since = time.time()
        time.sleep(15)


if __name__ == "__main__":
    main()
