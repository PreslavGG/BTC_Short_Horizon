"""Model comparison and leak diagnostics on a dev dataset (see grid.build_dataset)."""
import numpy as np
import pandas as pd

from . import evaluate as ev, grid

QUESTION = ["r1", "r5", "r30"]   # trailing moves only: the research question
BASELINE = grid.BASE_COLS        # ridge on all microstructure features


def _corr(a, b):
    return np.corrcoef(a, b)[0, 1]


def model_table(dev: pd.DataFrame):
    """Returns (summary per horizon x model, per-fold metrics). Out-of-sample predictions only."""
    rows, folds = [], []
    for h in grid.HORIZONS:
        for name, feats in (("question", QUESTION), ("baseline", BASELINE)):
            _, y, p, f = ev.cv_predict(dev, feats, h)
            if len(y) == 0:
                continue
            lo, hi = ev.block_bootstrap(_corr, [y, p], block=3 * h)
            rows.append({"h": h, "model": name, "theta_bp": ev.THETA[h], **ev.metrics(y, p, ev.THETA[h]),
                         "ic_lo": lo, "ic_hi": hi})
            folds.append(f.assign(h=h, model=name))
    return pd.DataFrame(rows), (pd.concat(folds) if folds else pd.DataFrame())


def delay_test(dev: pd.DataFrame, h: int = 5, delays=(0, 1, 2, 5, 10)) -> pd.Series:
    """IC when every feature is `k` seconds stale. A genuine signal decays; a bug does not."""
    out = {}
    for k in delays:
        s = dev.copy()
        s[BASELINE] = s[BASELINE].shift(k)
        _, y, p, _ = ev.cv_predict(s, BASELINE, h)
        out[k] = _corr(y, p) if len(y) > 2 else np.nan
    return pd.Series(out, name=f"IC at h={h}s")


def placebo(dev: pd.DataFrame, h: int = 5) -> float:
    """Deliberately leaky features (taken from t+h): must score near 1, proving the harness can see a leak."""
    s = dev.copy()
    s[BASELINE] = s[BASELINE].shift(-h)
    _, y, p, _ = ev.cv_predict(s, BASELINE, h)
    return _corr(y, p)
