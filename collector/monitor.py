"""Live counters and the terminal display."""
import time
from collections import defaultdict


class Stats:
    def __init__(self):
        self.count = defaultdict(int)       # "venue/stream" -> messages
        self.last_seen = {}                 # "venue/stream" -> monotonic time
        self.top = {}                       # venue -> (bid, bid_qty, ask, ask_qty)
        self.reconnects = defaultdict(int)  # connection name -> reconnect count
        self.last_any = time.monotonic()    # last row from any stream (wedge detection)

    def on_row(self, venue: str, stream: str, row: tuple) -> None:
        key, now = f"{venue}/{stream}", time.monotonic()
        self.count[key] += 1
        self.last_seen[key] = now
        self.last_any = now
        if stream == "bookTicker":
            self.top[venue] = row[3:7]

    def line(self) -> str:
        return " ".join(f"{k}={v}" for k, v in sorted(self.count.items()))


def render(stats: Stats, writer, started: float, prev: dict):
    from rich.console import Group
    from rich.table import Table
    now = time.monotonic()
    t = Table(title=f"BTCUSDT live | up {int(now - started)}s")
    for c in ("stream", "msgs", "msg/s", "age s", "rows on disk"):
        t.add_column(c, justify="right")
    for k, n in sorted(stats.count.items()):
        venue, stream = k.split("/")
        t.add_row(k, f"{n:,}", f"{n - prev.get(k, 0):,}", f"{now - stats.last_seen[k]:.1f}",
                  f"{writer.rows_written.get((venue, stream), 0):,}")
        prev[k] = n
    q = Table()
    for c in ("venue", "bid", "ask", "mid", "spread"):
        q.add_column(c, justify="right")
    mids = {}
    for venue, top in sorted(stats.top.items(), reverse=True):
        mids[venue] = (top[0] + top[2]) / 2
        q.add_row(venue, f"{top[0]:,.2f}", f"{top[2]:,.2f}", f"{mids[venue]:,.2f}", f"{top[2] - top[0]:.2f}")
    if len(mids) == 2:
        q.add_row("basis (perp-spot)", "", "", f"{mids['perp'] - mids['spot']:+.2f}", "")
    return Group(q, t, f"reconnects: {dict(stats.reconnects)}")
