"""Leak diagnostics and per-day stability on development data only.
  python -m research.diagnostics --data data      (needs research/holdout.json)"""
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
from . import analysis, data, evaluate as ev, grid, split


def per_day_ic(dev, feats, h):
    d, y, p, _ = ev.cv_predict(dev, feats, h)
    f = pd.DataFrame({"y": y, "p": p, "day": d.day.to_numpy()})
    return f.groupby("day").apply(lambda g: pd.Series({"n": len(g), "ic": np.corrcoef(g.y, g.p)[0, 1],
                                                       "dir_acc": np.mean(np.sign(g.y[g.y.abs() > ev.THETA[h]]) == np.sign(g.p[g.y.abs() > ev.THETA[h]]))}),
                                  include_groups=False)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data"); ap.add_argument("--out", default="reports/dev")
    a = ap.parse_args()
    boundary = split.load_boundary()
    if boundary is None:
        raise SystemExit("no frozen boundary")
    df, _ = grid.build_dataset(data.load_bbo(a.data, "spot"), data.load_trades(a.data, "spot"), data.load_bbo(a.data, "perp"))
    dev = split.dev_only(df, boundary)
    out = {"delay_h5": analysis.delay_test(dev, 5).to_dict(), "delay_h30": analysis.delay_test(dev, 30, (0, 1, 5, 10, 30)).to_dict(),
           "placebo_h5": analysis.placebo(dev, 5), "placebo_h30": analysis.placebo(dev, 30)}
    for h in grid.HORIZONS:
        out[f"per_day_h{h}"] = per_day_ic(dev, grid.BASE_COLS, h).reset_index().to_dict("records")
    # univariate IC of each feature (out of sample), h=5
    uni = {}
    for c in grid.BASE_COLS:
        _, y, p, _ = ev.cv_predict(dev, [c], 5); uni[c] = float(np.corrcoef(y, p)[0, 1])
    out["univariate_ic_h5"] = uni
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "diagnostics.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
