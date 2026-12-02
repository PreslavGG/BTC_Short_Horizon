"""Cut a small, self-contained sample from a capture:  python -m research.make_sample data sample_data
Takes 20 minutes from the very start of the capture (always inside the development period)."""
import sys
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

STREAMS = ["spot/bookTicker", "spot/aggTrade", "perp/bookTicker", "perp/aggTrade"]


def main(src: Path, dst: Path, start: str = "2026-12-01 18:00:00", minutes: int = 20):
    lo = pd.Timestamp(start, tz="UTC").value
    hi = lo + minutes * 60 * 10**9
    for s in STREAMS:
        files = sorted((src / s).glob("**/*.parquet"))
        parts = []
        for f in files:
            t = pq.read_table(f)
            r = t.column("recv_ns").to_numpy()
            if r.max() >= lo and r.min() < hi:
                parts.append(t.filter(pa.array((r >= lo) & (r < hi))))
        out = pa.concat_tables(parts).sort_by("recv_ns")
        (dst / s).mkdir(parents=True, exist_ok=True)
        pq.write_table(out, dst / s / "sample.parquet", compression="zstd")
        print(f"{s}: {out.num_rows:,} rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
