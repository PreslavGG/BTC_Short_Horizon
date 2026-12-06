"""Load collector Parquet output (lazy, column-pruned)."""
import glob
from pathlib import Path
import numpy as np
import pandas as pd


def _read(root: Path, venue: str, stream: str, cols: list[str]) -> pd.DataFrame:
    files = sorted(glob.glob(str(root / venue / stream / "**" / "*.parquet"), recursive=True))
    if not files:
        raise FileNotFoundError(f"no parquet under {root}/{venue}/{stream}")
    df = pd.concat((pd.read_parquet(f, columns=cols) for f in files), ignore_index=True)
    return df.sort_values("recv_ns", kind="stable").reset_index(drop=True)


def load_bbo(root, venue, per_second=True):
    """Quotes. per_second=True keeps only the last quote received in each (t-1 s, t] bucket.
    That is exactly what the 1 s grid reads (last quote with recv <= t, and its age), so the
    result is identical but ~300x smaller: the raw capture (240 M perp rows) does not fit in RAM."""
    cols = ["recv_ns", "bid", "bid_qty", "ask", "ask_qty"]
    if not per_second:
        return _read(Path(root), venue, "bookTicker", cols)
    files = sorted(glob.glob(str(Path(root) / venue / "bookTicker" / "**" / "*.parquet"), recursive=True))
    if not files:
        raise FileNotFoundError(f"no parquet under {root}/{venue}/bookTicker")
    parts = []
    for f in files:
        d = pd.read_parquet(f, columns=cols).sort_values("recv_ns", kind="stable")
        d["_b"] = -((-d.recv_ns) // 10**9)           # ceil to the grid second
        parts.append(d.drop_duplicates("_b", keep="last"))
    df = pd.concat(parts, ignore_index=True).sort_values("recv_ns", kind="stable")
    return df.drop_duplicates("_b", keep="last").drop(columns="_b").reset_index(drop=True)


def load_trades(root, venue):
    return _read(Path(root), venue, "aggTrade", ["recv_ns", "price", "qty", "buyer_is_maker"])
