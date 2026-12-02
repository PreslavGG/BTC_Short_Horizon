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

from . import analysis, data, grid, split, evaluate as ev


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
        boundary = split.demo_boundary(df)
    elif boundary is None:
        raise SystemExit("no frozen holdout boundary: run `python -m research.freeze` first (see split.py)")
    dev = split.dev_only(df, boundary)
    print(f"dev rows {len(dev):,} of {len(df):,}; boundary {boundary}")

    summary, folds = analysis.model_table(dev)
    print(summary[["h", "model", "n", "r2_zero", "ic", "ic_lo", "ic_hi", "dir_acc", "n_dir", "rmse", "zero_share"]]
          .round(4).to_string(index=False))
    res = {"models": summary.to_dict("records"), "folds": folds.astype(str).to_dict("records")}
    for h in grid.HORIZONS:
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
