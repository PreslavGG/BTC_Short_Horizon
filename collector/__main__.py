"""python -m collector [--out data] [--no-display]"""
import argparse, asyncio, signal, time
from pathlib import Path

from . import config
from .writer import ParquetWriter
from .ws import State, run_connection


def render(state: State, start: float, prev: dict, writer: ParquetWriter):
    from rich.table import Table
    t = Table(title=f"BTCUSDT live  |  up {int(time.monotonic()-start)}s", expand=False)
    for c in ("stream", "msgs", "msg/s", "age s", "rows on disk"):
        t.add_column(c, justify="right")
    for k, n in sorted(state.count.items()):
        v, s = k.split("/")
        t.add_row(k, f"{n:,}", f"{n - prev.get(k, 0):,}", f"{time.monotonic()-state.last_seen[k]:.1f}",
                  f"{writer.rows_written.get((v, s), 0):,}")
        prev[k] = n
    s, p = state.top.get("spot"), state.top.get("perp")
    t2 = Table(show_header=True)
    for c in ("venue", "bid", "ask", "mid", "spread"):
        t2.add_column(c, justify="right")
    mids = {}
    for v, q in (("spot", s), ("perp", p)):
        if q:
            mids[v] = (q[0] + q[2]) / 2
            t2.add_row(v, f"{q[0]:,.2f}", f"{q[2]:,.2f}", f"{mids[v]:,.2f}", f"{q[2]-q[0]:.2f}")
    if len(mids) == 2:
        t2.add_row("basis (perp-spot)", "", "", f"{mids['perp']-mids['spot']:+.2f}", "")
    from rich.console import Group
    return Group(t2, t, f"reconnects: {dict(state.reconnects)}")


async def main(out: Path, display: bool):
    writer, state, stop = ParquetWriter(out), State(), asyncio.Event()
    exit_code = [0]
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    tasks = [asyncio.create_task(run_connection(v, u, s, writer, state, stop))
             for v, u, s in config.CONNECTIONS]

    async def flusher():
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), config.FLUSH_SECONDS)
            except asyncio.TimeoutError:
                await writer.flush()

    async def watchdog():
        # Last resort: if *nothing* has arrived for WEDGED_SECONDS the process is
        # wedged (seen once after a hotspot drop). Exit non-zero so run.sh restarts it.
        while not stop.is_set():
            await asyncio.sleep(10)
            if state.last_seen and time.monotonic() - max(state.last_seen.values()) > config.WEDGED_SECONDS:
                print("wedged: no data from any stream, exiting for restart", flush=True)
                exit_code[0] = 3
                stop.set()

    tasks.append(asyncio.create_task(flusher()))
    tasks.append(asyncio.create_task(watchdog()))
    start, prev = time.monotonic(), {}
    if display:
        from rich.live import Live
        with Live(render(state, start, prev, writer), refresh_per_second=1, screen=False) as live:
            while not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), 1)
                except asyncio.TimeoutError:
                    live.update(render(state, start, prev, writer))
    else:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), 60)
            except asyncio.TimeoutError:
                print(time.strftime("%H:%M:%S"), dict(state.count), flush=True)
    await asyncio.gather(*tasks, return_exceptions=True)
    writer.flush_sync()
    print("flushed, bye. rows:", dict(writer.rows_written))
    return exit_code[0]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=config.DATA_DIR)
    ap.add_argument("--no-display", action="store_true")
    a = ap.parse_args()
    raise SystemExit(asyncio.run(main(a.out, not a.no_display)))
