"""Only local, user-owned settings. Never copy the API key into the repository."""

import configparser
import ipaddress
import re
from pathlib import Path

FILE = Path.home() / ".config/syncthing-cable-switch/config.ini"


def load(path=FILE):
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(path, encoding="utf8"):
        raise ValueError(f"Configure {path} first")
    s = cfg["pair"]
    for k, pattern in [
        ("device", r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}"),
        ("folder", r"[A-Za-z0-9_.-]+"),
        ("interface", r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}"),
    ]:
        if not re.fullmatch(pattern, s[k]):
            raise ValueError("Invalid " + k)
    a, b = [ipaddress.IPv4Address(s[k]) for k in ("local", "peer")]
    net = ipaddress.IPv4Network((a, 24), strict=False)
    if (
        a == b
        or b not in net
        or any(
            x in (net.network_address, net.broadcast_address)
            or not x.is_private
            or x.is_loopback
            or x.is_link_local
            or x.is_reserved
            for x in [a, b]
        )
    ):
        raise ValueError("Use two distinct private host addresses in the same /24")
    return dict(s)
