"""THE single final evaluation: fit on all development data, score the frozen holdout once.
  python -m research.final --data data"""
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
from . import analysis, data, evaluate as ev, grid, split


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data"); ap.add_argument("--out", default="reports/final")
    a = ap.parse_args()
    b = split.load_boundary()
    df, _ = grid.build_dataset(data.load_bbo(a.data, "spot"), data.load_trades(a.data, "spot"), data.load_bbo(a.data, "perp"))
    dev = split.dev_only(df, b)
    ho = split.holdout_slice(df, b, confirm="MODEL_IS_FINAL")     # logs use; refuses a second call
    res = {"boundary": str(b), "dev_rows": int(len(dev)), "holdout_start": str(ho.index[0]), "holdout_end": str(ho.index[-1])}
    rows = []
    for h in grid.HORIZONS:
        for name, feats in (("question", analysis.QUESTION), ("baseline", analysis.BASELINE)):
            tr = dev.dropna(subset=feats + [f"y{h}"]); te = ho.dropna(subset=feats + [f"y{h}"])
            m = ev.ridge().fit(tr[feats].to_numpy(), tr[f"y{h}"].to_numpy())
            p, y = m.predict(te[feats].to_numpy()), te[f"y{h}"].to_numpy()
            lo, hi = ev.block_bootstrap(analysis._corr, [y, p], block=3 * h)
            rows.append({"h": h, "model": name, "n_train": len(tr), **ev.metrics(y, p, ev.THETA[h]), "ic_lo": lo, "ic_hi": hi})
    res["models"] = rows
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "results.json").write_text(json.dumps(res, indent=2, default=str))
    print(pd.DataFrame(rows)[["h", "model", "n_train", "n", "r2_zero", "ic", "ic_lo", "ic_hi", "dir_acc", "n_dir", "rmse"]].round(4).to_string(index=False))
    print(res["holdout_start"], res["holdout_end"])


if __name__ == "__main__":
    main()
