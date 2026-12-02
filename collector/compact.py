"""Merge the many small part-*.parquet files of each FINISHED hour into one sorted hour.parquet.

    uv run python -m collector.compact [data]

Safe to run while the collector is running (it only touches hours that ended > 10 min ago)
and safe to re-run (merged output is de-duplicated, so a crash between write and delete
cannot double-count rows).
"""
import os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

MARGIN = timedelta(minutes=10)


def compact_dir(d: Path) -> tuple[int, int]:
    files = sorted(d.glob("*.parquet"))
    if len(files) <= 1 and (not files or files[0].name == "hour.parquet"):
        return 0, 0
    table = pa.concat_tables([pq.read_table(f) for f in files])
    n_in = table.num_rows
    df = table.to_pandas().drop_duplicates().sort_values("recv_ns", kind="stable")
    merged = pa.Table.from_pandas(df, schema=table.schema, preserve_index=False)
    tmp = d / "hour.tmp"
    pq.write_table(merged, tmp, compression="zstd")
    os.replace(tmp, d / "hour.parquet")                 # atomic
    for f in files:
        if f.name != "hour.parquet":
            f.unlink()
    return len(files), n_in - merged.num_rows


def compact(root: Path, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    done = dupes = 0
    for d in sorted(Path(root).glob("*/*/date=*/hour=*")):
        start = datetime.strptime(f"{d.parent.name[5:]} {d.name[5:]}", "%Y-%m-%d %H").replace(tzinfo=timezone.utc)
        if now < start + timedelta(hours=1) + MARGIN:
            continue                                     # hour still being written
        files, dup = compact_dir(d)
        done, dupes = done + files, dupes + dup
    print(f"merged {done} part files; dropped {dupes} duplicate rows")


if __name__ == "__main__":
    compact(Path(sys.argv[1] if len(sys.argv) > 1 else "data"))
