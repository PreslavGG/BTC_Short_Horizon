"""Buffered, atomic, hour-partitioned Parquet writer. A failed write is retried, not lost."""
import asyncio, logging, os, time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .config import SCHEMAS

log = logging.getLogger("collector.writer")


class ParquetWriter:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.buf = defaultdict(list)            # (venue, stream) -> [row tuples]
        self.rows_written = defaultdict(int)

    def add(self, venue: str, stream: str, row: tuple) -> None:
        self.buf[(venue, stream)].append(row)

    async def flush(self) -> None:
        pending, self.buf = self.buf, defaultdict(list)   # swap: the loop keeps appending safely
        failed = await asyncio.to_thread(self._write, pending)
        self._requeue(failed)

    def flush_sync(self) -> None:
        pending, self.buf = self.buf, defaultdict(list)
        self._requeue(self._write(pending))

    def _requeue(self, failed: dict) -> None:
        for key, rows in failed.items():
            self.buf[key] = rows + self.buf[key]  # retried on the next flush

    def _write(self, pending: dict) -> dict:
        failed = {}
        for (venue, stream), rows in pending.items():
            by_hour = defaultdict(list)
            for r in rows:                         # r[0] is recv_ns
                dt = datetime.fromtimestamp(r[0] / 1e9, tz=timezone.utc)
                by_hour[(dt.strftime("%Y-%m-%d"), dt.strftime("%H"))].append(r)
            for (date, hour), hrows in by_hour.items():
                try:
                    self._write_file(venue, stream, date, hour, hrows)
                    self.rows_written[(venue, stream)] += len(hrows)
                except Exception:
                    log.exception("write failed for %s/%s %s %s, will retry", venue, stream, date, hour)
                    failed.setdefault((venue, stream), []).extend(hrows)
        return failed

    def _write_file(self, venue, stream, date, hour, rows) -> None:
        schema = SCHEMAS[stream]
        table = pa.Table.from_arrays(
            [pa.array(c, type=f.type) for c, f in zip(zip(*rows), schema)], schema=schema)
        d = self.root / venue / stream / f"date={date}" / f"hour={hour}"
        d.mkdir(parents=True, exist_ok=True)
        final = d / f"part-{time.time_ns()}.parquet"
        tmp = final.with_suffix(".tmp")
        pq.write_table(table, tmp, compression="zstd")
        os.replace(tmp, final)                     # atomic: readers never see partial files
