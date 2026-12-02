"""1-second grid, features and labels. Every quantity at grid time t uses only data with
receive time <= t (searchsorted side='right' - 1 => last observation at or before t)."""
from dataclasses import dataclass
import numpy as np
import pandas as pd

HORIZONS = (5, 30)
MAX_QUOTE_AGE_S = 2.0   # spot BBO updates ~380/s; >2 s without one means a gap, not a quiet market
LOOKBACK = 30           # longest trailing window, seconds
BASE_COLS = ["r1", "r5", "r30", "imb", "wmid_dev", "spread_bp", "flow5", "flow30", "vol30",
             "perp_r5", "basis_bp"]


@dataclass
class GridReport:
    n_grid: int
    n_uncovered: int
    n_valid: dict


def _last_idx(recv_ns: np.ndarray, t_ns: np.ndarray) -> np.ndarray:
    return np.searchsorted(recv_ns, t_ns, side="right") - 1


def _lag(a: np.ndarray, k: int) -> np.ndarray:
    out = np.full_like(a, np.nan, dtype=float)
    out[k:] = a[:-k]
    return out


def build_dataset(spot_bbo, spot_trades, perp_bbo=None):
    r = spot_bbo.recv_ns.to_numpy()
    t_ns = np.arange(-(-r[0] // 10**9) * 10**9, r[-1], 10**9, dtype=np.int64)
    i = _last_idx(r, t_ns)
    ok = i >= 0
    i = np.where(ok, i, 0)
    bid, ask = spot_bbo.bid.to_numpy()[i], spot_bbo.ask.to_numpy()[i]
    bq, aq = spot_bbo.bid_qty.to_numpy()[i], spot_bbo.ask_qty.to_numpy()[i]
    age = (t_ns - r[i]) / 1e9
    covered = ok & (age <= MAX_QUOTE_AGE_S)
    mid = (bid + ask) / 2
    lm = np.log(mid)

    f = {}
    for k in (1, 5, 30):
        f[f"r{k}"] = 1e4 * (lm - _lag(lm, k))
    f["imb"] = (bq - aq) / (bq + aq)
    f["wmid_dev"] = 1e4 * ((ask * bq + bid * aq) / (bq + aq) - mid) / mid
    f["spread_bp"] = 1e4 * (ask - bid) / mid
    # trade flow: signed aggressor volume over the trailing window (<= t)
    tr = spot_trades
    sign = np.where(tr.buyer_is_maker.to_numpy(), -1.0, 1.0)  # buyer is maker => seller aggressed
    q = tr.qty.to_numpy()
    cs, ca = np.concatenate([[0], np.cumsum(sign * q)]), np.concatenate([[0], np.cumsum(q)])
    j = np.searchsorted(tr.recv_ns.to_numpy(), t_ns, side="right")
    for k in (5, 30):
        jk = np.searchsorted(tr.recv_ns.to_numpy(), t_ns - k * 10**9, side="right")
        den = ca[j] - ca[jk]
        f[f"flow{k}"] = np.where(den > 0, (cs[j] - cs[jk]) / np.where(den > 0, den, 1), 0.0)
    r1 = np.nan_to_num(f["r1"])
    c2 = np.concatenate([[0], np.cumsum(r1**2)])
    idx = np.arange(len(t_ns))
    f["vol30"] = np.sqrt(np.maximum(c2[idx + 1] - c2[np.clip(idx + 1 - 30, 0, None)], 0))
    if perp_bbo is not None:
        pr = perp_bbo.recv_ns.to_numpy()
        pi = np.clip(_last_idx(pr, t_ns), 0, None)
        pm = (perp_bbo.bid.to_numpy()[pi] + perp_bbo.ask.to_numpy()[pi]) / 2
        lp = np.log(pm)
        f["perp_r5"] = 1e4 * (lp - _lag(lp, 5))
        f["basis_bp"] = 1e4 * (lp - lm)
    else:
        f["perp_r5"] = f["basis_bp"] = np.full(len(t_ns), np.nan)

    df = pd.DataFrame(f, index=pd.to_datetime(t_ns, unit="ns", utc=True))
    # no gap anywhere in [t-LOOKBACK, t+h]: count uncovered grid points via cumsum
    unc = np.concatenate([[0], np.cumsum(~covered)])
    n, rep_valid = len(t_ns), {}
    for h in HORIZONS:
        y = np.full(n, np.nan)
        y[:-h] = 1e4 * (lm[h:] - lm[:-h])
        lo = np.clip(np.arange(n) - LOOKBACK, 0, None)
        hi = np.clip(np.arange(n) + h, None, n - 1)
        clean = (unc[hi + 1] - unc[lo]) == 0
        clean &= (np.arange(n) >= LOOKBACK) & (np.arange(n) + h < n)
        df[f"y{h}"] = np.where(clean, y, np.nan)
        rep_valid[h] = int(clean.sum())
    df["day"] = df.index.strftime("%Y-%m-%d")
    return df, GridReport(n, int((~covered).sum()), rep_valid)

