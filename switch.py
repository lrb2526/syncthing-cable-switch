#!/usr/bin/python3
"""Per-user link failover for the paired Syncthing computer."""

import json
import socket
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from settings import load

pair = load()
DEV, IFACE, LOCAL, PEER = [pair[k] for k in ("device", "interface", "local", "peer")]
PATH = "config/devices/" + DEV
ROOT = Path.home() / ".local/state"
MARK = ROOT / ("syncthing-cable-switch-" + DEV + ".resume")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def api(path, paused=None):
    key = ET.parse(ROOT / "syncthing/config.xml").findtext("gui/apikey")
    req = urllib.request.Request(
        "http://127.0.0.1:8384/rest/" + path,
        headers={"X-API-Key": key, "Content-Type": "application/json"},
        data=None if paused is None else json.dumps({"paused": paused}).encode(),
        method="GET" if paused is None else "PATCH",
    )
    with client.open(req, timeout=4) as res:
        return json.loads(res.read() or "null")


def connection():
    return api("system/connections")["connections"][DEV]


def wired():
    try:
        if (Path("/sys/class/net") / IFACE / "carrier").read_text().strip() != "1":
            return False
    except OSError:
        return False
    p = subprocess.run(
        ["/usr/sbin/ip", "-j", "-4", "route", "get", PEER],
        capture_output=True,
        timeout=2,
    )
    if p.returncode:
        return False
    r = json.loads(p.stdout)[0]
    return r.get("dev") == IFACE and r.get("prefsrc") == LOCAL


def reachable():
    try:
        with socket.create_connection(
            (PEER, 22000), timeout=1.5, source_address=(LOCAL, 0)
        ):
            return True
    except OSError:
        return False


def mode(c):
    if c.get("paused"):
        return "paused"
    if not c["connected"]:
        return "offline"
    if c["type"].startswith("relay"):
        return "relay"
    return "cable" if c["address"].startswith(PEER + ":") else "other direct"


def recover():
    if MARK.exists() and MARK.read_text() == DEV:
        if api(PATH)["paused"]:
            api(PATH, False)
        if api(PATH)["paused"]:
            raise RuntimeError("resume pending")
        MARK.unlink(missing_ok=True)


def reconnect(previous, link):
    # Guard against a change of path or a manual pause during the decision.
    device = api(PATH)
    if device["paused"] or not {"dynamic", f"tcp://{PEER}:22000"}.issubset(
        device["addresses"]
    ):
        return
    if mode(connection()) != previous or wired() != link:
        return
    print("Reconnecting Windows peer after link change:", previous, "wired", link)
    MARK.write_text(DEV)
    try:
        api(PATH, True)
        time.sleep(0.6)
    finally:
        recover()


class Switch:
    def __init__(self):
        self.link = None
        self.candidate = None
        self.at = 0
        self.last = None
        self.attempted = False
        self.next_probe = 0
        self.stale = None

    def step(self, t, up, m):
        if up != self.candidate:
            self.candidate = up
            self.at = t
        if self.last != m:
            print("Windows connection:", m)
            self.last = m
        if t - self.at < 2:
            return
        if self.link != up:
            self.link = up
            self.attempted = False
            self.next_probe = 0
            self.stale = None
            print("Direct interface:", "ready" if up else "unavailable")
        if m == "paused":
            return
        if not up:
            if m != "cable":
                self.stale = None
                return
            if self.stale is None or t - self.stale > 60:
                reconnect(m, up)
                self.stale = t
        elif m == "cable":
            self.attempted = False
        elif not self.attempted and t >= self.next_probe:
            self.next_probe = t + 15
            if reachable():
                reconnect(m, up)
                self.attempted = True


def main():
    if "--check" in sys.argv:
        dev = api(PATH)
        folder = api("config/folders/" + pair["folder"])
        if not any(d["deviceID"] == DEV for d in folder["devices"]):
            sys.exit("Folder is not shared with this peer")
        if not {"dynamic", f"tcp://{PEER}:22000"}.issubset(dev["addresses"]):
            sys.exit("Set static and dynamic addresses on the peer")
        if not api("config/options")["relaysEnabled"]:
            sys.exit("Enable relays first")
        print(
            "wired:",
            wired(),
            "peer:",
            mode(connection()),
            "pending recovery:",
            MARK.exists(),
        )
        return
    switch = Switch()
    while True:
        try:
            recover()
            switch.step(time.monotonic(), wired(), mode(connection()))
            time.sleep(1)
        except Exception as e:
            print("Retrying:", type(e).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
