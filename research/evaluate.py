"""Metrics (brief §5.1), purged walk-forward CV, block bootstrap."""
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

THETA = {5: 1.0, 30: 3.0}  # bp; sensitivity grids in dir_table


def metrics(y, yhat, theta):
    y, yhat = np.asarray(y), np.asarray(yhat)
    m = np.abs(y) > theta
    ic = np.corrcoef(y, yhat)[0, 1] if len(y) > 2 and yhat.std() > 0 else np.nan
    return {"n": len(y),
            "r2_zero": 1 - np.sum((y - yhat) ** 2) / np.sum(y**2),
            "ic": ic,
            "ic_spearman": stats.spearmanr(y, yhat)[0] if yhat.std() > 0 else np.nan,
            "dir_acc": float(np.mean(np.sign(yhat[m]) == np.sign(y[m]))) if m.any() else np.nan,
            "n_dir": int(m.sum()),
            "rmse": float(np.sqrt(np.mean((y - yhat) ** 2))),
            "zero_share": float(np.mean(y == 0))}


def block_bootstrap(fn, arrays, block, n_boot=300, seed=0):
    """Moving-block bootstrap of paired arrays; returns (lo, hi) 95% CI of fn(*arrays)."""
    rng = np.random.default_rng(seed)
    n = len(arrays[0])
    if n < 2 * block:
        return (np.nan, np.nan)
    nb = -(-n // block)
    out = []
    for _ in range(n_boot):
        starts = rng.integers(0, n - block + 1, nb)
        idx = (starts[:, None] + np.arange(block)).ravel()[:n]
        out.append(fn(*[a[idx] for a in arrays]))
    return tuple(np.nanpercentile(out, [2.5, 97.5]))


def purged_folds(index, k=5, h=30, min_train_frac=0.2):
    """Walk-forward: contiguous time blocks; train on earlier blocks, purge rows whose label
    (t+h) reaches into the test block. Returns list of (train_pos, test_pos)."""
    n = len(index)
    edges = np.linspace(0, n, k + 1).astype(int)
    folds = []
    for b in range(1, k):
        te = np.arange(edges[b], edges[b + 1])
        t0 = index[te[0]]
        tr = np.arange(0, edges[b])
        tr = tr[index[tr] + pd.Timedelta(seconds=h) < t0]
        if len(tr) >= min_train_frac * n:
            folds.append((tr, te))
    return folds


def ridge(alpha=100.0):
    return make_pipeline(StandardScaler(), Ridge(alpha=alpha))  # scaler fitted inside each fold


def cv_predict(df, feats, h, alpha=100.0, k=5):
    d = df.dropna(subset=feats + [f"y{h}"])
    X, y = d[feats].to_numpy(), d[f"y{h}"].to_numpy()
    preds, rows = np.full(len(d), np.nan), []
    for fi, (tr, te) in enumerate(purged_folds(d.index, k, h)):
        mdl = ridge(alpha).fit(X[tr], y[tr])
        preds[te] = mdl.predict(X[te])
        rows.append({"fold": fi, "start": d.index[te[0]], **metrics(y[te], preds[te], THETA[h])})
    ok = ~np.isnan(preds)
    return d[ok], y[ok], preds[ok], pd.DataFrame(rows)


def momentum_table(r, y, h, n_buckets=4):
    """Research question: does sign(trailing move) predict sign(next move)? Hit rate among
    y != 0 and |r| > 0, by |r| quantile bucket, with block-bootstrap CI."""
    m = (y != 0) & (r != 0)
    r, y = r[m], y[m]
    q = pd.qcut(np.abs(r), n_buckets, duplicates="drop")
    rows = []
    for name, g in pd.DataFrame({"r": r, "y": y, "q": q}).groupby("q", observed=True):
        hit = lambda a, b: np.mean(np.sign(a) == np.sign(b))
        lo, hi = block_bootstrap(hit, [g.r.to_numpy(), g.y.to_numpy()], block=max(3 * h, 10))
        rows.append({"bucket_abs_r_bp": str(name), "n": len(g), "hit": hit(g.r, g.y), "lo": lo, "hi": hi})
    return pd.DataFrame(rows)
