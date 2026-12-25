import json
import pathlib
import runpy
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import settings

pair = dict(
    device="-".join(["A" * 7] * 8),
    folder="demo",
    interface="eth0",
    local="192.168.77.2",
    peer="192.168.77.1",
)
with patch.object(settings, "load", return_value=pair):
    g = runpy.run_path(str(pathlib.Path(__file__).with_name("switch.py")))
s = g["Switch"]()
env = s.step.__globals__
calls = []
env.update(reconnect=lambda *a: calls.append(a), reachable=lambda: True)
for t in range(4):
    s.step(t, True, "cable")
s.step(4, False, "cable")
s.step(5, True, "cable")
assert not calls
for t in range(6, 12):
    s.step(t, False, "cable")
assert calls == [("cable", False)]
s.step(12, False, "relay")
env["reachable"] = lambda: False
for t in range(13, 19):
    s.step(t, True, "relay")
assert len(calls) == 1
env["reachable"] = lambda: True
s.step(33, True, "relay")
s.step(50, True, "relay")
assert calls == [("cable", False), ("relay", True)]
for t in range(51, 58):
    s.step(t, False, "paused")
assert len(calls) == 2
print("PASS: bounce, loss, relay, unreachable port, recovery, manual pause")
with tempfile.TemporaryDirectory() as d:
    marker = pathlib.Path(d) / "resume"
    cfg = dict(paused=False, addresses=["dynamic", "tcp://192.168.77.1:22000"])

    def mock(path, paused=None):
        if paused is not None:
            cfg["paused"] = paused
        return cfg

    env.update(
        MARK=marker,
        api=mock,
        connection=lambda: dict(
            connected=True, type="tcp-client", address="192.168.77.1:22000"
        ),
        wired=lambda: False,
    )
    g["reconnect"]("cable", False)
    assert not cfg["paused"] and not marker.exists()
    cfg["paused"] = True
    g["recover"]()
    assert cfg["paused"]
    marker.write_text(pair["device"])
    g["recover"]()
    assert not cfg["paused"]
print("PASS: scoped resume and interrupted restart recovery")

with tempfile.TemporaryDirectory() as tmp:
    base = pathlib.Path(tmp)
    carrier = base / g["IFACE"] / "carrier"
    carrier.parent.mkdir()
    carrier.write_text("1")
    env["Path"] = lambda x: base
    route = {"dev": g["IFACE"], "prefsrc": g["LOCAL"]}
    env["subprocess"] = SimpleNamespace(
        run=lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps([route])
        )
    )
    assert g["wired"]()
    route["dev"] = "tun0"
    assert not g["wired"]()
    route["dev"] = g["IFACE"]
    carrier.write_text("0")
    assert not g["wired"]()
    carrier.unlink()
    assert not g["wired"]()
print("PASS: physical carrier and route checks")
