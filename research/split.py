"""Frozen holdout (brief §5.2).

The holdout boundary is fixed ONCE, on a timestamp, before any modelling on the live
capture: boundary = t0 + 0.8 * (capture_end - t0). It is written to research/holdout.json
(commit it). Development code can only ever see rows whose label window ends before the
boundary. The holdout is read through `holdout_slice`, which refuses a second use.
"""
import json
from pathlib import Path
import pandas as pd

FREEZE_FILE = Path(__file__).with_name("holdout.json")
HOLDOUT_LOG = Path(__file__).with_name("holdout_used.json")
MAX_H = 30  # longest label horizon, seconds


def freeze(t0: pd.Timestamp, capture_end: pd.Timestamp, frac_dev: float = 0.8, path=FREEZE_FILE):
    if Path(path).exists():
        raise RuntimeError(f"{path} already exists: the boundary is frozen, not re-set")
    boundary = t0 + (capture_end - t0) * frac_dev
    Path(path).write_text(json.dumps({"t0": str(t0), "capture_end": str(capture_end),
                                      "boundary": str(boundary)}, indent=2))
    return boundary


def load_boundary(path=FREEZE_FILE):
    if not Path(path).exists():
        return None
    return pd.Timestamp(json.loads(Path(path).read_text())["boundary"])


def dev_only(df: pd.DataFrame, boundary: pd.Timestamp) -> pd.DataFrame:
    """Rows whose longest label (t + MAX_H) ends before the boundary."""
    return df[df.index + pd.Timedelta(seconds=MAX_H) < boundary]


def holdout_slice(df: pd.DataFrame, boundary: pd.Timestamp, confirm: str, log=HOLDOUT_LOG):
    if confirm != "MODEL_IS_FINAL":
        raise RuntimeError("pass confirm='MODEL_IS_FINAL' only for the single final evaluation")
    if Path(log).exists():
        raise RuntimeError(f"holdout already evaluated once ({log}); say so in the README if you re-run")
    Path(log).write_text(json.dumps({"evaluated_at": str(pd.Timestamp.now(tz='UTC')),
                                     "boundary": str(boundary)}))
    return df[df.index >= boundary]


def demo_boundary(df: pd.DataFrame, frac_dev: float = 0.8) -> pd.Timestamp:
    """Demo/test captures only: a throw-away boundary at 80% of the sample's own span."""
    return df.index[0] + (df.index[-1] - df.index[0]) * frac_dev
