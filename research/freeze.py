"""Freeze the holdout boundary ONCE.  python -m research.freeze --capture-end "2026-12-05 12:00" (UTC)
t0 = first captured grid second. Writes research/holdout.json: commit it before any modelling on data/."""
import argparse
import pandas as pd
from . import data, split

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data")
ap.add_argument("--capture-end", required=True, help="planned end of capture, UTC")
a = ap.parse_args()
t0 = pd.to_datetime(data.load_bbo(a.data, "spot").recv_ns.iloc[0], unit="ns", utc=True)
end = pd.Timestamp(a.capture_end, tz="UTC")
print("boundary frozen at", split.freeze(t0, end))
