"""One resilient websocket connection: reconnect with backoff, stale detection, receive-time stamping."""
import asyncio, logging, time

import websockets

from . import config
from .config import Connection
from .monitor import Stats
from .parse import parse
from .writer import ParquetWriter

log = logging.getLogger("collector.ws")


class Stale(Exception):
    """A subscribed stream stopped delivering although the socket is open."""


async def run_connection(conn: Connection, writer: ParquetWriter, stats: Stats) -> None:
    """Runs until cancelled. Every lifecycle event goes to the log and to meta/events."""
    def event(kind: str, detail: str = "") -> None:
        log.info("%s %s %s", conn.name, kind, detail)
        writer.add("meta", "events", (time.time_ns(), conn.name, kind, detail[:200]))

    failures, backoff = 0, config.BACKOFF_MIN
    try:
        while True:
            try:
                async with websockets.connect(conn.url(failures), open_timeout=10, ping_interval=20,
                                              ping_timeout=20, max_queue=None) as ws:
                    event("connected", conn.url(failures))
                    failures, backoff = 0, config.BACKOFF_MIN
                    await _consume(ws, conn, writer, stats)
                    event("max_age_reconnect")
            except Exception as e:  # drop, server close, DNS, handshake timeout, stale stream...
                event("error", f"{type(e).__name__}: {e}")
                failures += 1                   # next attempt rotates to the next URL
            stats.reconnects[conn.name] += 1
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, config.BACKOFF_MAX)
    except asyncio.CancelledError:
        event("stopped")
        raise


async def _consume(ws, conn: Connection, writer: ParquetWriter, stats: Stats) -> None:
    """Read until the connection is old enough to renew; raise on silence or a stale stream."""
    born = time.monotonic()
    seen = dict.fromkeys(conn.streams, born)
    bad = 0
    while time.monotonic() - born < config.MAX_CONN_AGE_S:
        try:
            msg = await asyncio.wait_for(ws.recv(), config.STALE_SECONDS)  # whole socket silent
        except TimeoutError:
            raise Stale("no message on any stream") from None
        recv_ns = time.time_ns()               # stamped immediately on receipt
        try:
            stream, row = parse(msg, recv_ns)
        except (KeyError, ValueError, TypeError) as e:
            bad += 1
            if bad <= 3:
                log.warning("%s unparseable message (%r): %.120s", conn.name, e, msg)
            continue
        now = time.monotonic()
        seen[stream] = now
        writer.add(conn.venue, stream, row)
        stats.on_row(conn.venue, stream, row)
        for s, t in seen.items():              # one stream silent while another flows
            if now - t > config.STALE_SECONDS:
                raise Stale(f"{s} silent for {now - t:.0f}s")
