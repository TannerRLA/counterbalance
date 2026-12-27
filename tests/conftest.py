import pytest

PIN = "2468"


class FakeNM:
    """Stands in for nmcli. state: dict with 'device' lines and scan output; records every call."""
    def __init__(self):
        self.calls, self.hotspot_up, self.connected_to = [], False, "HomeNet"
        self.fail_join = None
        self.scan_out = "HomeNet:80:WPA2:*\nNeighbor\\:5G:55:WPA2: \nOpenCafe:40::\nHomeNet:30:WPA2: \n"

    def __call__(self, args, timeout=45):
        self.calls.append(args)
        a = " ".join(args)
        if a.startswith("-t -f DEVICE,TYPE,STATE,CONNECTION device"):
            if self.hotspot_up:
                return 0, "wlan0:wifi:connected:CounterBalanceSetup\nlo:loopback:connected (externally):lo\n"
            if self.connected_to:
                return 0, f"wlan0:wifi:connected:{self.connected_to}\n"
            return 0, "wlan0:wifi:disconnected:\n"
        if a.startswith("-t -g 802-11-wireless.ssid connection show"):
            return 0, (args[-1] if args[-1] != "CounterBalanceSetup" else "CounterBalance-Setup") + "\n"
        if a.startswith("-t -g IP4.ADDRESS"):
            return 0, ("10.42.0.1/24\n" if self.hotspot_up else "192.168.1.50/24\n")
        if "wifi list" in a:
            return 0, self.scan_out
        if args[:3] == ["device", "wifi", "connect"]:
            if self.fail_join:
                return 4, self.fail_join
            self.connected_to, self.hotspot_up = args[3], False
            return 0, "ok"
        if args[:2] == ["connection", "delete"]:
            return 0, ""
        if args[:2] == ["connection", "add"]:
            self.hotspot_cfg = args
            return 0, "ok"
        if args[:3] == ["connection", "up", "CounterBalanceSetup"]:
            self.hotspot_up, self.connected_to = True, None
            return 0, "ok"
        if args[:3] == ["connection", "down", "CounterBalanceSetup"]:
            self.hotspot_up = False
            return 0, "ok"
        if args[:2] == ["connection", "modify"]:
            return 0, ""
        if a.startswith("-t -f NAME,TYPE connection show"):
            return 0, "HomeNet:802-11-wireless\nCounterBalanceSetup:802-11-wireless\nwired:802-3-ethernet\n"
        if args[:2] == ["connection", "up"]:
            self.connected_to = args[2]
            return 0, "ok"
        return 1, "unhandled " + a


@pytest.fixture
def nm():
    from counterbalance import wifi
    f = FakeNM()
    wifi.set_runner(f)
    yield f
    wifi.set_runner(None)


@pytest.fixture(autouse=True)
def fake_tailscale():
    from counterbalance import support
    calls = []
    support.set_runner(lambda args, timeout=30: (calls.append(args) or (0, "ok")))
    yield calls
    support.set_runner(None)
