#!/usr/bin/python3
import collections
import sys
import threading
import time

import gi
from traffic import Traffic

gi.require_foreign("cairo")

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from switch import DEV as DEVICE  # noqa: E402
from switch import PEER, api, pair, wired  # noqa: E402

URL = "http://127.0.0.1:8384"
FOLDER = pair["folder"]


def read():
    get = api
    c = get("system/connections")["connections"][DEVICE]
    a = get("db/status?folder=" + FOLDER)
    b = get("db/completion?folder=" + FOLDER + "&device=" + DEVICE)
    if c.get("connected") and c.get("address", "").startswith(PEER + ":"):
        try:
            carrier = wired()
        except OSError:
            carrier = False
        if not carrier:
            c.update(connected=False, cableLost=True)
    return c, a, b


def size(n):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1000:
            return ("%.2f" % n if unit != "B" else str(int(n))) + " " + unit
        n /= 1000
    return "%.1f PB" % n


def duration(s):
    m = int(s / 60 + 0.5)
    if s < 60:
        return "不到 1 分钟"
    if m < 60:
        return f"约 {m} 分钟"
    return f"约 {m // 60} 小时 {m % 60} 分钟"


def left(a, b):
    return [
        (a["needBytes"], a["needTotalItems"], a["needDeletes"]),
        (b["needBytes"], b["needItems"], b["needDeletes"]),
    ]


def state(c, a, b):
    if c.get("cableLost"):
        return "网线断开，等待重连"
    if not c["connected"] and not c.get("paused"):
        return "Windows 未连接，等待重连"
    if (
        a.get("errors")
        or a.get("pullErrors")
        or a.get("invalid")
        or a["state"] == "error"
    ):
        return "同步出错，请查看详情"
    if c.get("paused") or b.get("remoteState") == "paused" or a["state"] == "paused":
        return "同步已暂停"
    if not c["connected"]:
        return "Windows 未连接"
    if b.get("remoteState") != "valid":
        return "等待 Windows 确认"
    if any(any(row) for row in left(a, b)):
        return "正在同步"
    if a["state"] != "idle":
        return "正在扫描或核对"
    return "两端已同步"


if "--check" in sys.argv:
    data = read()
    print(state(*data), left(*data[1:]))
    sys.exit()
app = Gtk.Application(application_id="local.syncthing.CableSwitch")


def row(parent):
    line = Gtk.Box(spacing=10)
    parent.pack_start(line, False, False, 0)
    return line


def label(parent, small=False, right=False):
    item = Gtk.Label(xalign=1 if right else 0)
    if small:
        item.get_style_context().add_class("muted")
    parent.pack_start(item, right, right, 0)
    return item


class Monitor:
    def __init__(self):
        self.history = collections.deque(maxlen=16)
        self.traffic = Traffic()
        self.busy = self.pending = False
        self.count = 0
        self.win = Gtk.ApplicationWindow(
            application=app, title=FOLDER + " · 同步监视器"
        )
        self.win.set_default_size(410, -1)
        self.win.set_icon_name("folder-sync")
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
        self.win.add(panel)
        css = Gtk.CssProvider()
        css.load_from_data(b"""
        .muted {font-size: 0.88em; opacity: 0.78;}
        .meter {background-color: alpha(@theme_fg_color,0.045); border-radius:10px; padding:10px;}
        progressbar trough, progressbar progress {min-height:5px; border:none; border-radius:4px;}
        progressbar trough {background:alpha(@theme_fg_color,0.12);}
        progressbar progress {background:#159c88;}
        """)
        Gtk.StyleContext.add_provider_for_screen(
            self.win.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        top = row(panel)
        self.status = label(top)
        self.route = label(top, True, True)
        meters = row(panel)
        meters.set_homogeneous(True)
        self.rates = []
        for i, (name, tint) in enumerate(
            [("↓ 下载", "#129c88"), ("↑ 上传", "#5189e2")]
        ):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.get_style_context().add_class("meter")
            meters.add(card)
            title = row(card)
            label(title).set_markup(f'<b><span foreground="{tint}">{name}</span></b>')
            label(title, True, True).set_text("近 60 秒")
            rate = label(card)
            graph = Gtk.DrawingArea()
            graph.set_size_request(136, 42)
            rgb = tuple(bytes.fromhex(tint[1:]))
            graph.connect("draw", self.traffic.draw, i, tuple(v / 255 for v in rgb))
            card.add(graph)
            self.rates.append((rate, graph))
        info = row(panel)
        self.eta = label(info)
        self.total = label(info, True, True)
        self.rows = []
        for name in ("Ubuntu", "Windows"):
            line = row(panel)
            desc = label(line)
            detail = label(line, True, True)
            bar = Gtk.ProgressBar()
            panel.add(bar)
            self.rows.append((name, desc, bar, detail))
        panel.add(Gtk.Separator())
        footer = row(panel)
        pin = Gtk.CheckButton(label="置顶")
        pin.connect("toggled", lambda w: self.win.set_keep_above(w.get_active()))
        footer.add(pin)
        self.note = label(footer, True, True)
        footer.add(Gtk.LinkButton.new_with_label(URL, "Syncthing ↗"))
        self.status.set_text("正在读取同步状态…")
        self.win.show_all()
        self.poll()
        GLib.timeout_add_seconds(2, self.poll)

    def poll(self):
        if not self.busy:
            self.busy = True
            threading.Thread(target=self.worker, daemon=True).start()
        return True

    def worker(self):
        try:
            data = read()
        except Exception:
            data = None
        GLib.idle_add(self.update, data)

    def update(self, data):
        self.busy = False
        now = time.monotonic()
        self.note.set_text(time.strftime("%H:%M:%S 更新"))
        speeds = self.traffic.record(now, data[0] if data else None)
        for i, (rate, graph) in enumerate(self.rates):
            value = size(speeds[i]) + "/s" if speeds else "—"
            rate.set_markup(f'<span size="x-large" weight="bold">{value}</span>')
            peak = max((v[i] for _, v in self.traffic.samples if v), default=None)
            graph.set_tooltip_text(
                "近 60 秒峰值  " + size(peak) + "/s" if peak is not None else "等待采样"
            )
            graph.queue_draw()
        if data is None:
            self.history.clear()
            self.count = 0
            self.status.set_text("无法读取 Syncthing，正在重试")
            for widget in [self.total, self.route, self.eta]:
                widget.set_text("—")
            for name, desc, bar, line in self.rows:
                desc.set_text(name + "   状态未知")
                bar.set_fraction(0)
                line.set_text("—")
            return
        c, a, b = data
        rows = left(a, b)
        status = state(c, a, b)
        if any(any(row) for row in rows):
            self.pending = True
        if status == "正在同步" and self.history:
            t, rx, tx, rem, last = self.history[0]
            if (
                time.monotonic() - t >= 15
                and rem == sum(x[0] for x in rows)
                and c["inBytesTotal"] - rx < 4096
                and c["outBytesTotal"] - tx < 4096
            ):
                status = "传输暂时停滞"
        ready = status == "两端已同步"
        self.count = self.count + 1 if ready else 0
        if ready and self.count < 3:
            status = "正在确认两端进度"
        if self.count == 3 and self.pending:
            n = Gio.Notification.new(FOLDER + " 两端已同步")
            n.set_body("Ubuntu 和 Windows 均无待同步项目。")
            app.send_notification("complete", n)
            self.pending = False
        done = self.count >= 3
        color = "#18a674" if done else "#458ad6" if status == "正在同步" else "#c58228"
        self.status.set_markup(
            f'<span size="x-large" weight="bold" foreground="{color}">{status}</span>'
        )
        online = c["connected"]
        valid = online and b.get("remoteState") == "valid"
        addr = c.get("address", "")
        route = (
            "网线断开"
            if c.get("cableLost")
            else "未连接"
            if not online
            else "中继传输"
            if "relay" in c["type"]
            else "网线直连"
            if addr.startswith(PEER + ":")
            else "局域网直连"
            if c.get("isLocal")
            else "直连"
        )
        self.route.set_text(route)
        self.total.set_text("总量 " + size(a["globalBytes"]))
        remaining = sum(x[0] for x in rows)
        sig = (c.get("startedAt"), addr, valid, a["globalBytes"])
        if self.history and (
            sig != self.history[-1][4] or now - self.history[-1][0] > 8
        ):
            self.history.clear()
        point = (now, c["inBytesTotal"], c["outBytesTotal"], remaining, sig)
        self.history.append(point)
        estimate = "—"
        if done:
            estimate = "已完成"
        elif status == "正在同步":
            first = self.history[0]
            elapsed = now - first[0]
            delta = first[3] - remaining
            estimate = "正在估算" if remaining else "正在处理目录或删除"
            if elapsed >= 8 and remaining:
                estimate = (
                    duration(remaining * elapsed / delta)
                    if delta > 0
                    else "进度波动，暂无法估算"
                )
        self.eta.set_text("同步完成" if done else "预计剩余   " + estimate)
        for i, (name, desc, bar, line) in enumerate(self.rows):
            n, items, deletes = rows[i]
            if i and not valid:
                desc.set_text(name + "    等待连接或确认")
                bar.set_fraction(0)
                line.set_text("待同步数量未知")
                continue
            total = (b if i else a)["globalBytes"]
            frac = max(0, min(1, 1 - n / max(1, total)))
            desc.set_markup(
                f"<b>{name}    {min(frac * 100, 99.9) if n else 100:.1f}%</b>"
            )
            bar.set_fraction(frac)
            detail = f"剩余 {size(n)} · {items:,} 项" if n or items else "无待传项目"
            if deletes:
                detail += f" · 待删除 {deletes:,} 项"
            line.set_text(detail)


def activate(application):
    if application.get_windows():
        application.get_windows()[0].present()
    else:
        application.monitor = Monitor()


app.connect("activate", activate)
app.run([sys.argv[0]])
