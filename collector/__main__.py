"""python -m collector [--out data] [--no-display]

Exit codes: 0 clean stop (SIGINT/SIGTERM), 3 wedged (no data from any stream) so run.sh restarts us.
"""
import argparse, asyncio, logging, signal, time
from pathlib import Path

from . import config
from .monitor import Stats, render
from .writer import ParquetWriter
from .ws import run_connection

log = logging.getLogger("collector")


async def flush_loop(writer: ParquetWriter) -> None:
    while True:
        await asyncio.sleep(config.FLUSH_SECONDS)
        try:
            await writer.flush()
        except Exception:                      # never let a bad flush kill the loop
            log.exception("flush failed")


async def run(out: Path, display: bool) -> int:
    writer, stats, stop = ParquetWriter(out), Stats(), asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    tasks = [asyncio.create_task(run_connection(c, writer, stats)) for c in config.CONNECTIONS]
    tasks.append(asyncio.create_task(flush_loop(writer)))

    started, prev, code = time.monotonic(), {}, 0
    live = None
    if display:
        from rich.live import Live
        live = Live(refresh_per_second=1)
        live.start()
    try:
        tick = 0
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), 1)
            except TimeoutError:
                tick += 1
            if live:
                live.update(render(stats, writer, started, prev))
            elif tick % 60 == 0:
                log.info("rows %s", stats.line())
            if time.monotonic() - stats.last_any > config.WEDGED_SECONDS:
                log.error("no data from any stream for %ss: exiting for restart", config.WEDGED_SECONDS)
                code = 3
                break
    finally:
        if live:
            live.stop()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.flush_sync()
        log.info("flushed, bye. rows written: %s", dict(writer.rows_written))
    return code


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=config.DATA_DIR)
    ap.add_argument("--no-display", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    raise SystemExit(asyncio.run(run(a.out, not a.no_display)))
