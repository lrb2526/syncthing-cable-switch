"""Short, in-memory transfer history for one Syncthing peer."""

from collections import deque

WINDOW = 60


class Traffic:
    def __init__(self):
        self.samples = deque()
        self.previous = None

    def record(self, now, peer):
        while self.samples and now - self.samples[0][0] > WINDOW:
            self.samples.popleft()
        rates = None
        previous, self.previous = self.previous, None
        if peer and peer.get("connected"):
            key = (peer.get("startedAt"), peer.get("address"), peer.get("type"))
            counts = (peer["inBytesTotal"], peer["outBytesTotal"])
            self.previous = now, key, counts
            if previous and previous[1] == key and 0 < now - previous[0] <= 8:
                delta = [a - b for a, b in zip(counts, previous[2])]
                if min(delta) >= 0:
                    rates = tuple(d / (now - previous[0]) for d in delta)
        self.samples.append((now, rates))
        return rates

    def draw(self, widget, cr, direction, color):
        if not self.samples:
            return
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        end = self.samples[-1][0]
        peak = max([1] + [r[direction] for _, r in self.samples if r])
        cr.set_source_rgba(*color, 0.20)
        cr.rectangle(0, h - 3, w, 1)
        cr.fill()
        # A missing sample breaks the path instead of inventing a rate.
        start = None
        for t, r in self.samples:
            if r is None:
                start = None
                continue
            x = 2 + (w - 4) * (1 - (end - t) / WINDOW)
            y = h - 3 - (h - 6) * r[direction] / peak
            if start is not None:
                px, py = start
                cr.move_to(px, py)
                cr.line_to(x, y)
                cr.set_source_rgb(*color)
                cr.set_line_width(2)
                cr.set_line_cap(1)
                cr.stroke()
                cr.move_to(px, py)
                cr.line_to(x, y)
                cr.line_to(x, h - 3)
                cr.line_to(px, h - 3)
                cr.set_source_rgba(*color, 0.12)
                cr.fill()
            else:
                cr.set_source_rgb(*color)
                cr.arc(x, y, 1.7, 0, 6.284)
                cr.fill()
            start = x, y
