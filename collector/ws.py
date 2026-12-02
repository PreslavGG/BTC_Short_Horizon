"""One resilient websocket connection: reconnect, watchdog, receive-time stamping."""
import asyncio, json, time
import websockets

from . import config
from .writer import ParquetWriter


class State:
    """Shared live state for display and stale detection."""
    def __init__(self):
        self.count: dict[str, int] = {}
        self.last_seen: dict[str, float] = {}
        self.top: dict[str, tuple] = {}      # venue -> (bid, bid_qty, ask, ask_qty)
        self.last_trade: dict[str, tuple] = {}
        self.reconnects: dict[str, int] = {}


def _book(raw, recv_ns):
    return recv_ns, raw.get("T"), raw["u"], float(raw["b"]), float(raw["B"]), float(raw["a"]), float(raw["A"])


def _trade(raw, recv_ns):
    return (recv_ns, raw["T"], raw["E"], raw["a"], float(raw["p"]), float(raw["q"]),
            raw["f"], raw["l"], bool(raw["m"]))


async def run_connection(venue, url, streams, writer: ParquetWriter, state: State, stop: asyncio.Event):
    name = f"{venue}:{'+'.join(streams)}"
    full_url = f"{url}?streams=" + "/".join(f"{config.SYMBOL}@{s}" for s in streams)
    keys = {f"{venue}/{s}": s for s in streams}
    for k in keys:
        state.count.setdefault(k, 0)
        state.last_seen[k] = time.monotonic()
    state.reconnects.setdefault(name, 0)
    backoff, use_mirror = config.BACKOFF_MIN, False

    def log_event(event, detail=""):
        writer.add("meta", "events", (time.time_ns(), name, event, detail))

    while not stop.is_set():
        target = full_url.replace(url, config.SPOT_MIRROR) if (use_mirror and venue == "spot") else full_url
        try:
            async with websockets.connect(target, open_timeout=10, ping_interval=20,
                                          ping_timeout=20, max_queue=None) as ws:
                log_event("connected", target)
                backoff = config.BACKOFF_MIN
                now = time.monotonic()
                for k in keys:
                    state.last_seen[k] = now
                born = now
                recv_task = asyncio.ensure_future(ws.recv())
                try:
                    while not stop.is_set():
                        done, _ = await asyncio.wait({recv_task}, timeout=5)
                        now = time.monotonic()
                        if done:
                            msg = recv_task.result()
                            recv_ns = time.time_ns()          # stamp immediately on receipt
                            recv_task = asyncio.ensure_future(ws.recv())
                            _handle(msg, recv_ns, venue, keys, writer, state, now)
                        stale = [k for k in keys if now - state.last_seen[k] > config.STALE_SECONDS]
                        if stale:
                            log_event("stale", ",".join(stale)); break
                        if now - born > config.MAX_CONN_AGE_S:
                            log_event("max_age_reconnect"); break
                finally:
                    recv_task.cancel()
                log_event("disconnected", "stop" if stop.is_set() else "reconnecting")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # network drop, server close, DNS, handshake...
            log_event("error", repr(e)[:200])
            use_mirror = not use_mirror  # alternate hosts on repeated spot failure
        if stop.is_set():
            break
        state.reconnects[name] += 1
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, config.BACKOFF_MAX)


def _handle(msg, recv_ns, venue, keys, writer, state, now):
    d = json.loads(msg)
    stream = d.get("stream", "").split("@", 1)[-1]
    raw = d["data"]
    key = f"{venue}/{stream}"
    if key not in keys:
        return
    if stream == "bookTicker":
        row = _book(raw, recv_ns)
        state.top[venue] = row[3:7]
    else:
        row = _trade(raw, recv_ns)
        state.last_trade[venue] = (row[4], row[5], row[8])
    writer.add(venue, stream, row)
    state.count[key] += 1
    state.last_seen[key] = now
