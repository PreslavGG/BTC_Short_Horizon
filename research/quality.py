"""Data-quality measurements of a capture (volume, uptime, gaps, rates, latency, anomalies).
Uses only timestamps, prices and ids: never labels. Importable, so the notebook and README share it.
    uv run python -m research.quality [data]      # prints markdown
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

STREAMS = [("spot", "bookTicker"), ("spot", "aggTrade"), ("perp", "bookTicker"), ("perp", "aggTrade")]
GAP_S = 5.0


def _hour_dirs(root: Path, venue: str, stream: str):
    for d in sorted((root / venue / stream).glob("date=*/hour=*")):
        yield pd.Timestamp(f"{d.parent.name[5:]} {d.name[5:]}:00", tz="UTC"), sorted(d.glob("*.parquet"))


def _read(files, cols) -> pd.DataFrame:
    return pd.concat([pd.read_parquet(f, columns=cols) for f in files], ignore_index=True)


def rows_per_hour(root: Path) -> pd.DataFrame:
    """Messages per hour per stream, from Parquet metadata only (no data read)."""
    out = {}
    for venue, stream in STREAMS:
        out[f"{venue}/{stream}"] = pd.Series({h: sum(pq.read_metadata(f).num_rows for f in fs)
                                              for h, fs in _hour_dirs(root, venue, stream)})
    return pd.DataFrame(out).sort_index()


def gaps(root: Path, venue: str, min_s: float = GAP_S) -> pd.DataFrame:
    """Periods with no best-bid/offer update for more than `min_s` seconds."""
    ns = pd.concat([_read(fs, ["recv_ns"]).recv_ns for _, fs in _hour_dirs(root, venue, "bookTicker")])
    t = pd.to_datetime(ns.sort_values(), unit="ns", utc=True).reset_index(drop=True)
    d = t.diff().dt.total_seconds()
    i = d[d > min_s].index
    return pd.DataFrame({"start": t[i - 1].to_numpy(), "end": t[i].to_numpy(), "seconds": d[i].to_numpy()}), t


def latency_by_hour(root: Path, venue: str, stream: str) -> pd.DataFrame:
    """Local receive time minus exchange time (ms), per hour. Includes clock offset + network delay."""
    rows = {}
    for h, fs in _hour_dirs(root, venue, stream):
        df = _read(fs, ["recv_ns", "exch_ts_ms"]).dropna()
        if len(df):
            lat = df.recv_ns / 1e6 - df.exch_ts_ms
            rows[h] = {"p50": lat.quantile(.5), "p99": lat.quantile(.99), "max": lat.max()}
    return pd.DataFrame(rows).T


def anomalies(root: Path) -> pd.DataFrame:
    rec = {}
    for venue in ("spot", "perp"):
        crossed = locked = bad = dup = nonmono = n = 0
        for _, fs in _hour_dirs(root, venue, "bookTicker"):
            df = _read(fs, ["recv_ns", "update_id", "bid", "ask", "bid_qty", "ask_qty"]).sort_values("recv_ns", kind="stable")
            n += len(df)
            crossed += int((df.bid > df.ask).sum()); locked += int((df.bid == df.ask).sum())
            bad += int(((df[["bid", "ask", "bid_qty", "ask_qty"]] <= 0).any(axis=1)).sum())
            u = df.update_id.to_numpy()
            dup += int((np.diff(u) == 0).sum()); nonmono += int((np.diff(u) < 0).sum())
        rec[f"{venue}/bookTicker"] = {"rows": n, "crossed": crossed, "locked": locked, "nonpositive": bad,
                                      "duplicate_ids": dup, "non_monotonic_ids": nonmono}
        ids = pd.concat([_read(fs, ["recv_ns", "agg_id"]) for _, fs in _hour_dirs(root, venue, "aggTrade")]
                        ).sort_values("recv_ns", kind="stable").agg_id.to_numpy()
        step = np.diff(ids)
        rec[f"{venue}/aggTrade"] = {"rows": len(ids), "duplicate_ids": int((step == 0).sum()),
                                    "non_monotonic_ids": int((step < 0).sum()),
                                    "missing_trades": int((step[step > 1] - 1).sum()),
                                    "seams_with_missing": int((step > 1).sum())}
    return pd.DataFrame(rec).T.fillna(0).astype(int)


def simultaneity(a: pd.DataFrame, b: pd.DataFrame, tol_s: float = 2.0) -> float:
    """Share of gaps in `a` that overlap (within tol_s) a gap in `b`."""
    tol = pd.Timedelta(seconds=tol_s)
    hit = [((b.start - tol <= r.end) & (b.end + tol >= r.start)).any() for r in a.itertuples()]
    return float(np.mean(hit)) if hit else float("nan")


def summary(root) -> dict:
    root = Path(root)
    gs, ts = gaps(root, "spot"); gp, tp = gaps(root, "perp")
    span = (ts.iloc[-1] - ts.iloc[0]).total_seconds()
    return {"span_h": span / 3600, "start": ts.iloc[0], "end": ts.iloc[-1],
            "spot_gaps": gs, "perp_gaps": gp,
            "uptime_spot": 1 - gs.seconds.sum() / span, "uptime_perp": 1 - gp.seconds.sum() / span,
            "same_instant_share": simultaneity(gs, gp),
            "rows_per_hour": rows_per_hour(root),
            "latency": {f"{v}/{s}": latency_by_hour(root, v, s) for v, s in
                        (("spot", "aggTrade"), ("perp", "bookTicker"), ("perp", "aggTrade"))},
            "anomalies": anomalies(root)}


def to_markdown(s: dict) -> str:
    L = [f"Capture {s['start']:%Y-%m-%d %H:%M} to {s['end']:%Y-%m-%d %H:%M} UTC, {s['span_h']:.1f} h elapsed.\n",
         "| | Spot | Perp |", "|---|---|---|"]
    rows = s["rows_per_hour"].sum()
    for label, f in (("Quote rows (M)", lambda v: f"{rows[f'{v}/bookTicker'] / 1e6:.1f}"),
                     ("Trade rows (M)", lambda v: f"{rows[f'{v}/aggTrade'] / 1e6:.2f}"),
                     ("Uptime (share of time not in a >5 s gap)", lambda v: f"{100 * s['uptime_' + v]:.2f}%"),
                     ("Hours of data", lambda v: f"{s['span_h'] * s['uptime_' + v]:.1f}"),
                     ("Gaps > 5 s", lambda v: str(len(s[f'{v}_gaps']))),
                     ("Gaps > 1 min", lambda v: str(int((s[f'{v}_gaps'].seconds > 60).sum()))),
                     ("Longest gap", lambda v: f"{s[f'{v}_gaps'].seconds.max() / 60:.1f} min")):
        L.append(f"| {label} | {f('spot')} | {f('perp')} |")
    big = s["spot_gaps"][s["spot_gaps"].seconds > 60]
    L += ["", "Gaps over one minute (spot):", ""] + [
        f"- {r.start:%d %b %H:%M} to {r.end:%H:%M} UTC, {r.seconds / 60:.1f} min" for r in big.itertuples()]
    L += ["", "Anomaly scan (rows):", "", s["anomalies"].to_markdown()]
    return "\n".join(L)


if __name__ == "__main__":
    print(to_markdown(summary(sys.argv[1] if len(sys.argv) > 1 else "data")))
