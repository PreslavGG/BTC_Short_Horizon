"""Collector configuration: endpoints, streams, schemas, timing constants."""
from dataclasses import dataclass
from pathlib import Path
import pyarrow as pa

DATA_DIR = Path("data")
SYMBOL = "btcusdt"


@dataclass(frozen=True)
class Connection:
    """One websocket connection. `urls` are tried in rotation after failures."""
    venue: str
    urls: tuple[str, ...]
    streams: tuple[str, ...]

    @property
    def name(self) -> str:
        return f"{self.venue}:{'+'.join(self.streams)}"

    def url(self, failures: int = 0) -> str:
        base = self.urls[failures % len(self.urls)]
        return f"{base}?streams=" + "/".join(f"{SYMBOL}@{s}" for s in self.streams)


# Binance split the USD-M futures endpoint by stream class: bookTicker lives on
# /public, aggTrade on /market. The legacy /stream path accepts the aggTrade
# subscription but delivers nothing (verified 2026-12-01), so the perp needs two.
CONNECTIONS = [
    Connection("spot", ("wss://stream.binance.com:9443/stream",
                        "wss://data-stream.binance.vision/stream"), ("bookTicker", "aggTrade")),
    Connection("perp", ("wss://fstream.binance.com/public/stream",), ("bookTicker",)),
    Connection("perp", ("wss://fstream.binance.com/market/stream",), ("aggTrade",)),
]

FLUSH_SECONDS = 30
STALE_SECONDS = 30          # a stream with no message this long forces a reconnect
WEDGED_SECONDS = 180        # no data on any stream -> exit so the supervisor restarts us
MAX_CONN_AGE_S = 23 * 3600  # Binance closes connections at 24h; reconnect first
BACKOFF_MIN, BACKOFF_MAX = 1.0, 30.0

SCHEMAS = {
    "bookTicker": pa.schema([
        ("recv_ns", pa.int64()),        # local receive time, ns since epoch
        ("exch_ts_ms", pa.int64()),     # exchange time (T); null on spot
        ("update_id", pa.int64()),
        ("bid", pa.float64()), ("bid_qty", pa.float64()),
        ("ask", pa.float64()), ("ask_qty", pa.float64()),
    ]),
    "aggTrade": pa.schema([
        ("recv_ns", pa.int64()),
        ("exch_ts_ms", pa.int64()),     # trade time (T)
        ("event_ts_ms", pa.int64()),    # event time (E)
        ("agg_id", pa.int64()),
        ("price", pa.float64()), ("qty", pa.float64()),
        ("first_id", pa.int64()), ("last_id", pa.int64()),
        ("buyer_is_maker", pa.bool_()),
    ]),
    "events": pa.schema([               # connection lifecycle -> gap accounting
        ("recv_ns", pa.int64()),
        ("conn", pa.string()),
        ("event", pa.string()),
        ("detail", pa.string()),
    ]),
}
