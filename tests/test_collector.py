import asyncio, json
from datetime import datetime, timedelta, timezone

import pyarrow.parquet as pq
import pytest
import websockets

from collector import config
from collector.compact import compact
from collector.config import Connection
from collector.monitor import Stats
from collector.parse import parse
from collector.writer import ParquetWriter
from collector.ws import run_connection

SPOT_BOOK = {"stream": "btcusdt@bookTicker", "data": {"u": 7, "s": "BTCUSDT", "b": "100.00", "B": "1.5", "a": "100.01", "A": "2.5"}}
PERP_TRADE = {"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "E": 11, "a": 5, "p": "100.5", "q": "0.2",
                                                      "f": 9, "l": 10, "T": 10, "m": True}}


def test_parse_spot_book_has_null_exchange_time():
    stream, row = parse(json.dumps(SPOT_BOOK), 123)
    assert stream == "bookTicker"
    assert row == (123, None, 7, 100.0, 1.5, 100.01, 2.5)


def test_parse_trade():
    stream, row = parse(json.dumps(PERP_TRADE), 99)
    assert stream == "aggTrade"
    assert row == (99, 10, 11, 5, 100.5, 0.2, 9, 10, True)


def test_parse_rejects_unknown_stream():
    with pytest.raises(ValueError):
        parse(json.dumps({"stream": "btcusdt@depth", "data": {}}), 1)


def _ns(dt):
    return int(dt.timestamp() * 1e9)


def test_writer_partitions_by_hour_and_roundtrips(tmp_path):
    w = ParquetWriter(tmp_path)
    t1 = datetime(2026, 12, 1, 10, 59, 59, tzinfo=timezone.utc)
    t2 = t1 + timedelta(seconds=2)  # next hour
    w.add("spot", "bookTicker", parse(json.dumps(SPOT_BOOK), _ns(t1))[1])
    w.add("spot", "bookTicker", parse(json.dumps(SPOT_BOOK), _ns(t2))[1])
    w.flush_sync()
    files = sorted(tmp_path.glob("spot/bookTicker/**/*.parquet"))
    assert [f.parent.name for f in files] == ["hour=10", "hour=11"]
    assert pq.read_table(files[0]).to_pylist()[0]["bid"] == 100.0
    assert w.rows_written[("spot", "bookTicker")] == 2


def test_writer_requeues_rows_when_a_write_fails(tmp_path, monkeypatch):
    w = ParquetWriter(tmp_path)
    w.add("spot", "bookTicker", parse(json.dumps(SPOT_BOOK), _ns(datetime(2026, 12, 1, 10, tzinfo=timezone.utc)))[1])
    real = w._write_file
    monkeypatch.setattr(w, "_write_file", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    w.flush_sync()
    assert len(w.buf[("spot", "bookTicker")]) == 1          # not lost
    monkeypatch.setattr(w, "_write_file", real)
    w.flush_sync()
    assert w.rows_written[("spot", "bookTicker")] == 1 and not w.buf[("spot", "bookTicker")]


def test_compact_merges_sorts_dedups_and_skips_current_hour(tmp_path):
    w = ParquetWriter(tmp_path)
    hour = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    rows = [parse(json.dumps(SPOT_BOOK), _ns(hour) + i)[1] for i in (3, 1, 2)]
    for r in rows:                                            # three separate part files
        w.add("spot", "bookTicker", r); w.flush_sync()
    d = tmp_path / "spot/bookTicker/date=2026-12-01/hour=10"
    (d / "part-dup.parquet").write_bytes(next(d.glob("part-*.parquet")).read_bytes())  # simulated crash leftover
    compact(tmp_path, now=hour + timedelta(minutes=5))        # hour not finished: untouched
    assert len(list(d.glob("*.parquet"))) == 4
    compact(tmp_path, now=hour + timedelta(hours=2))
    assert [f.name for f in d.glob("*.parquet")] == ["hour.parquet"]
    recv = pq.read_table(d / "hour.parquet").column("recv_ns").to_pylist()
    assert recv == sorted(recv) and len(recv) == 3


def test_connection_rotates_urls_on_failure():
    c = Connection("spot", ("wss://a/stream", "wss://b/stream"), ("bookTicker", "aggTrade"))
    assert c.url(0) == "wss://a/stream?streams=btcusdt@bookTicker/btcusdt@aggTrade"
    assert c.url(1).startswith("wss://b/") and c.url(2).startswith("wss://a/")


def test_reconnects_after_server_drop_and_logs_events(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKOFF_MIN", 0.05)
    served = []

    async def handler(ws):
        served.append(1)
        for _ in range(3):
            await ws.send(json.dumps(SPOT_BOOK))
        await ws.close()                                       # server-side drop

    async def scenario():
        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            conn = Connection("spot", (f"ws://127.0.0.1:{port}/stream",), ("bookTicker",))
            writer, stats = ParquetWriter(tmp_path), Stats()
            task = asyncio.create_task(run_connection(conn, writer, stats))
            for _ in range(100):
                await asyncio.sleep(0.05)
                if stats.count["spot/bookTicker"] >= 6:
                    break
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return writer, stats

    writer, stats = asyncio.run(scenario())
    assert stats.count["spot/bookTicker"] >= 6 and len(served) >= 2
    kinds = [r[2] for r in writer.buf[("meta", "events")]]
    assert kinds.count("connected") >= 2 and "error" in kinds and kinds[-1] == "stopped"


def test_silent_stream_raises_stale(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKOFF_MIN", 0.05)
    monkeypatch.setattr(config, "STALE_SECONDS", 0.3)

    async def handler(ws):                                     # accepts, says nothing
        await asyncio.sleep(5)

    async def scenario():
        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            conn = Connection("spot", (f"ws://127.0.0.1:{port}/stream",), ("bookTicker",))
            writer = ParquetWriter(tmp_path)
            task = asyncio.create_task(run_connection(conn, writer, Stats()))
            await asyncio.sleep(0.9)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return writer

    writer = asyncio.run(scenario())
    details = [r[3] for r in writer.buf[("meta", "events")] if r[2] == "error"]
    assert details and all("Stale" in d for d in details)
