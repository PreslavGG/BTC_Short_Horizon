"""Health and data-quality summary of a capture:  uv run python -m collector.status [data]"""
import sys
from pathlib import Path

import pandas as pd

GAP_S = 5.0


def recv_times(root: Path, venue: str, stream: str) -> pd.Series:
    files = sorted((root / venue / stream).glob("**/*.parquet"))
    ns = pd.concat(pd.read_parquet(f, columns=["recv_ns"]).recv_ns for f in files)
    return pd.to_datetime(ns.sort_values(), unit="ns", utc=True).reset_index(drop=True)


def main(root: Path) -> None:
    now = pd.Timestamp.now(tz="UTC")
    for venue in ("spot", "perp"):
        t = recv_times(root, venue, "bookTicker")
        gaps = t.diff().dt.total_seconds()
        big = gaps[gaps > GAP_S]
        span = (t.iloc[-1] - t.iloc[0]).total_seconds()
        print(f"{venue}: {len(t):,} quotes, span {span / 3600:.1f} h, last row {(now - t.iloc[-1]).total_seconds():.0f}s ago, "
              f"gaps>{GAP_S:.0f}s: {len(big)} ({big.sum():.0f}s lost, {100 * big.sum() / span:.2f}%, longest {big.max() if len(big) else 0:.0f}s)")
        if venue == "spot":
            for i, g in gaps[gaps > 60].items():
                print(f"  gap > 1 min: {t[i - 1]:%d %H:%M:%S} -> {t[i]:%H:%M:%S} UTC ({g / 60:.1f} min)")
    ev = pd.concat(pd.read_parquet(f) for f in (root / "meta" / "events").glob("**/*.parquet"))
    print("events:", ev.event.value_counts().to_dict())


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data"))
