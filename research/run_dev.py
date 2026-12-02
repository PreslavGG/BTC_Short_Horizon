"""Development run on pre-holdout data only.
  python -m research.run_dev --data data_archive_2026-12-01_aborted --test-data
  python -m research.run_dev --data data            # needs research/holdout.json (frozen boundary)
"""
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from . import data, grid, split, evaluate as ev

QUESTION = ["r1", "r5", "r30"]  # trailing moves only: the research question
BASELINE = grid.BASE_COLS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--test-data", action="store_true",
                    help="archived test capture: no frozen boundary needed, uses the first 80%% by time")
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    out = Path(a.out) / ("test" if a.test_data else "dev"); out.mkdir(parents=True, exist_ok=True)

    spot, trades, perp = data.load_bbo(a.data, "spot"), data.load_trades(a.data, "spot"), data.load_bbo(a.data, "perp")
    df, rep = grid.build_dataset(spot, trades, perp)
    print(f"grid points {rep.n_grid:,}  uncovered (gap) {rep.n_uncovered:,}  valid labels {rep.n_valid}")

    boundary = split.load_boundary()
    if a.test_data:
        boundary = df.index[0] + (df.index[-1] - df.index[0]) * 0.8
    elif boundary is None:
        raise SystemExit("no frozen holdout boundary: run `python -m research.freeze` first (see split.py)")
    dev = split.dev_only(df, boundary)
    print(f"dev rows {len(dev):,} of {len(df):,}; boundary {boundary}")

    res = {}
    for h in grid.HORIZONS:
        for name, feats in (("question(r1,r5,r30)", QUESTION), ("baseline(all)", BASELINE)):
            d, y, p, folds = ev.cv_predict(dev, feats, h)
            if len(y) == 0:
                print(f"h={h}s {name}: not enough data for CV folds"); continue
            m = ev.metrics(y, p, ev.THETA[h])
            lo, hi = ev.block_bootstrap(lambda a_, b_: np.corrcoef(a_, b_)[0, 1], [y, p], block=3 * h)
            m["ic_ci"] = (lo, hi)
            res[f"h{h}/{name}"] = {"overall": m, "folds": folds.drop(columns="start").round(4).to_dict("records")}
            print(f"h={h:>2}s {name:20} n={m['n']:>7,} R2_0={m['r2_zero']:+.5f} IC={m['ic']:+.4f} "
                  f"[{lo:+.3f},{hi:+.3f}] dir@|y|>{ev.THETA[h]}bp={m['dir_acc']:.3f} (n={m['n_dir']}) "
                  f"rmse={m['rmse']:.3f}bp zero_share={m['zero_share']:.2f}")
        # research question: sign persistence
        d = dev.dropna(subset=[f"r{h}", f"y{h}"])
        tab = ev.momentum_table(d[f"r{h}"].to_numpy(), d[f"y{h}"].to_numpy(), h)
        res[f"h{h}/momentum_table"] = tab.to_dict("records")
        print(f"\nhit rate sign(r{h}) == sign(y{h}) by |r| bucket (50% = no persistence):\n{tab.round(4).to_string(index=False)}\n")
        ax = tab.set_index("bucket_abs_r_bp").hit.plot.bar(
            yerr=[tab.hit - tab.lo, tab.hi - tab.hit], capsize=4, ylim=(0.35, 0.65))
        ax.axhline(0.5, color="k", lw=1); ax.set_ylabel(f"P(sign y{h} = sign r{h})"); ax.set_xlabel("|trailing move| bucket (bp)")
        ax.set_title(f"h={h}s: direction persistence (95% block-bootstrap CI)"); plt.tight_layout()
        plt.savefig(out / f"hit_rate_h{h}.png", dpi=120); plt.close()

    # supporting charts (pandas plotting)
    acf = pd.Series({k: dev.r1.autocorr(k) for k in range(1, 61)})
    ax = acf.plot.bar(width=0.8); ax.set_xlabel("lag (s)"); ax.set_ylabel("autocorrelation of 1 s returns")
    plt.tight_layout(); plt.savefig(out / "acf_1s.png", dpi=120); plt.close()
    zs = dev.groupby("day").y5.apply(lambda s: (s.dropna() == 0).mean())
    ax = zs.plot.bar(ylim=(0, 1)); ax.set_ylabel("share of 5 s labels exactly 0"); ax.set_xlabel("day (UTC)")
    plt.tight_layout(); plt.savefig(out / "zero_share_by_day.png", dpi=120); plt.close()

    (out / "results.json").write_text(json.dumps(res, indent=2, default=str))
    print("wrote", out)


if __name__ == "__main__":
    main()
