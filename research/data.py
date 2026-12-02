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


def load_bbo(root, venue):
    return _read(Path(root), venue, "bookTicker", ["recv_ns", "bid", "bid_qty", "ask", "ask_qty"])


def load_trades(root, venue):
    return _read(Path(root), venue, "aggTrade", ["recv_ns", "price", "qty", "buyer_is_maker"])
