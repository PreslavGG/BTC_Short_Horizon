"""Buffered, atomic, hour-partitioned Parquet writer."""
import asyncio, os, time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .config import SCHEMAS


class ParquetWriter:
    def __init__(self, root: Path):
        self.root = root
        self.buf: dict[tuple[str, str], list[tuple]] = defaultdict(list)
        self.rows_written: dict[tuple[str, str], int] = defaultdict(int)

    def add(self, venue: str, stream: str, row: tuple) -> None:
        self.buf[(venue, stream)].append(row)

    async def flush(self) -> None:
        # swap buffers synchronously so the event loop keeps appending safely
        pending, self.buf = self.buf, defaultdict(list)
        if pending:
            await asyncio.to_thread(self._write_all, pending)

    def flush_sync(self) -> None:
        pending, self.buf = self.buf, defaultdict(list)
        self._write_all(pending)

    def _write_all(self, pending) -> None:
        for (venue, stream), rows in pending.items():
            if not rows:
                continue
            schema = SCHEMAS[stream]
            by_hour = defaultdict(list)
            for r in rows:  # r[0] is recv_ns
                dt = datetime.fromtimestamp(r[0] / 1e9, tz=timezone.utc)
                by_hour[(dt.strftime("%Y-%m-%d"), dt.strftime("%H"))].append(r)
            for (date, hour), hrows in by_hour.items():
                cols = list(zip(*hrows))
                table = pa.Table.from_arrays(
                    [pa.array(c, type=f.type) for c, f in zip(cols, schema)], schema=schema)
                d = self.root / venue / stream / f"date={date}" / f"hour={hour}"
                d.mkdir(parents=True, exist_ok=True)
                final = d / f"part-{time.time_ns()}.parquet"
                tmp = final.with_suffix(".tmp")
                pq.write_table(table, tmp, compression="zstd")
                os.replace(tmp, final)  # atomic: readers never see partial files
            self.rows_written[(venue, stream)] += len(rows)
