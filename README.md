# Raven BTC short-horizon challenge

**Name:** Preslav Georgiev\
**Email:** preslavggeorgiev@gmail.com\
**CV:** [Preslav_Georgiev_CV.pdf](https://github.com/user-attachments/files/35737048/Preslav_Georgiev_CV.pdf)

## Run the collector
```bash
uv sync
./run.sh                                   # supervised, headless (restarts itself if wedged), keeps the Mac awake
uv run python -m collector                 # live price table in the terminal instead
uv run python -m collector.status          # health + data-quality summary of a capture
uv run python -m collector.compact         # merge small part files of finished hours (safe while running)
uv run python -m pytest                    # tests
```
Data lands in `data/{spot,perp}/{bookTicker,aggTrade}/date=YYYY-MM-DD/hour=HH/`, and connection events in `data/meta/events/`.
Stop with Ctrl-C or SIGTERM (the buffer is flushed on exit). Sleeping the laptop creates a gap, so keep it awake and plugged in.

### Collector layout
| File | Role |
|---|---|
| `config.py` | endpoints (`Connection`), timing constants, Parquet schemas |
| `parse.py` | one pure function: Binance message to row tuple |
| `ws.py` | one connection: reconnect with backoff and URL rotation, stale-stream detection, receive-time stamping |
| `writer.py` | buffered, atomic, hour-partitioned Parquet; failed writes are retried |
| `monitor.py` | live counters and terminal display |
| `__main__.py` | wiring, graceful shutdown, wedge watchdog (exit code 3, `run.sh` restarts) |
| `compact.py`, `status.py` | maintenance and reporting tools |

See [DATA_QUALITY.md](DATA_QUALITY.md) for gaps and [DECISIONS.md](DECISIONS.md) for design choices.

## Data quality
Snapshot taken mid-capture, regenerate with `uv run python -m research.quality data` (charts in the notebook). Unrelated to any label or model.

Capture 2026-12-01 17:53 to 2026-12-02 13:37 UTC, 19.7 h elapsed.

| | Spot | Perp |
|---|---|---|
| Quote rows (M) | 11.2 | 33.2 |
| Trade rows (M) | 0.62 | 1.08 |
| Uptime (share of time not in a >5 s gap) | 92.03% | 92.08% |
| Hours of data | 18.2 | 18.2 |
| Gaps > 5 s | 21 | 22 |
| Gaps > 1 min | 9 | 10 |
| Longest gap | 25.8 min | 25.7 min |

Gaps over one minute (spot):

- 02 Dec 10:39 to 11:04 UTC, 25.8 min
- 02 Dec 11:05 to 11:06 UTC, 1.1 min
- 02 Dec 11:07 to 11:12 UTC, 4.8 min
- 02 Dec 11:14 to 11:17 UTC, 2.6 min
- 02 Dec 11:17 to 11:34 UTC, 16.4 min
- 02 Dec 11:34 to 11:50 UTC, 16.3 min
- 02 Dec 11:50 to 12:02 UTC, 12.3 min
- 02 Dec 12:03 to 12:12 UTC, 9.1 min
- 02 Dec 12:12 to 12:15 UTC, 2.9 min

Anomaly scan (rows):

|                 |     rows |   crossed |   locked |   nonpositive |   duplicate_ids |   non_monotonic_ids |   missing_trades |   seams_with_missing |
|:----------------|---------:|----------:|---------:|--------------:|----------------:|--------------------:|-----------------:|---------------------:|
| spot/bookTicker | 11222915 |         0 |        0 |             0 |               0 |                   0 |                0 |                    0 |
| spot/aggTrade   |   620065 |         0 |        0 |             0 |               0 |                   0 |            46797 |                   11 |
| perp/bookTicker | 33192354 |         0 |        0 |             0 |               0 |                   0 |                0 |                    0 |
| perp/aggTrade   |  1077945 |         0 |        0 |             0 |               0 |                   0 |            58732 |                   10 |


How to read it:
- The long gaps are a closed laptop lid (2 Dec, 10:39 to 12:15 UTC, about 91 min lost) and, in the first collector version, a phone-hotspot stall. Those are my own mistakes and are logged in [DATA_QUALITY.md](DATA_QUALITY.md).
- Short 5 to 15 s gaps hit spot and perp together (95%), which points at the network or laptop, not the exchange. They are mostly delayed delivery, not loss: the exchange timestamps continue unbroken after them. One gap lost about 24 s of perp quotes.
- Missing trade ids occur only at gaps. While connected, the `aggTrade` id sequence is continuous and the quote streams have no crossed books, non-positive values or duplicate ids.
- Receive-minus-exchange latency has a median near 130 ms and a heavy tail (p99 up to seconds in some hours). It includes my clock offset, which I did not separate from network delay.
- Grid seconds whose latest quote is older than 2 s count as gaps, and rows need a clean window from t-30 s to t+h, so gaps cannot leak into features or labels.

## Notebook and sample data
`research/notebook.ipynb` is the narrative (problem, data, gap handling, research question, development results, leak diagnostics). It runs from a fresh clone: without `data/` it uses `sample_data/` (20 minutes, 12 MB, cut with `python -m research.make_sample`). Until the holdout boundary is frozen it runs in demo mode and says so; demo numbers show that the pipeline works, they are not findings.

## Results

**Data:** capture 2026-12-01 17:53 UTC to 2026-12-07 about 11:50 UTC. About 67 h of clean labelled data before the frozen boundary (2026-12-05 22:22:41 UTC, `research/holdout.json`, committed before any modelling), then the holdout. Laptop sleep, lid closes, a flat battery and internet drops lost about 30% of the window, including an 18 h hole on 5-6 Dec that lies inside the holdout (see DATA_QUALITY.md and DECISIONS.md #5). The holdout is therefore much smaller than 20% of usable data.

**Research question** (does a move over the last 5 or 30 s predict that the next move has the same direction?), development data, purged walk-forward CV, 95% moving-block bootstrap CIs:

| Horizon | Model | IC | Direction accuracy | R² vs zero |
|---|---|---|---|---|
| 5 s | trailing moves only | 0.016 (0.001, 0.029) | 51.2% | -0.003 |
| 5 s | full baseline (11 features) | 0.100 (0.090, 0.111) | 56.4% | +0.010 |
| 30 s | trailing moves only | 0.024 (-0.013, 0.061) | 50.7% | -0.001 |
| 30 s | full baseline | 0.060 (0.018, 0.103) | 51.7% | +0.002 |


![5 s direction persistence](reports/dev/hit_rate_h5.png)
![30 s direction persistence](reports/dev/hit_rate_h30.png)
![zero-label share by day](reports/dev/zero_share_by_day.png)

- At 5 s the next move continues in the same direction 57-58% of the time after small moves (under about 2 bp), with CIs above 50%, and about 49% after large moves (over 4.4 bp). At 30 s every bucket is about 50% and every CI includes 50%.
- My pre-registered belief (DECISIONS.md #1) was weak reversal at 5 s. The data show weak continuation after small moves instead, so the belief was wrong in direction.
- The baseline's 5 s IC of 0.10 comes almost entirely from queue imbalance (univariate IC 0.098). It decays within about a second (IC 0.026 with features 1 s stale), a deliberate future-feature placebo scores 1.00, and the 5 s IC is stable across days (0.098, 0.105, 0.097). It is a real but very fast effect and is not shown to be tradable: costs and latency were not tested. The 30 s result is inconsistent across days and I do not claim it.

**Holdout (evaluated once, `python -m research.final`, ridge fitted on all development data; results in `reports/final/results.json`):** 2026-12-05 22:22 to 2026-12-07 11:52 UTC, but only 30,973 labelled seconds at 5 s (about 8.6 h) and 29,998 at 30 s survived the gap rule, because of the 18 h outage inside it.

| Horizon | Model | IC | Direction accuracy | R² vs zero |
|---|---|---|---|---|
| 5 s | trailing moves only | 0.037 (0.008, 0.069) | 50.9% | +0.001 |
| 5 s | full baseline | 0.139 (0.122, 0.157) | 58.6% | +0.019 |
| 30 s | trailing moves only | 0.012 (-0.066, 0.066) | 49.0% | -0.001 |
| 30 s | full baseline | 0.052 (0.004, 0.089) | 52.3% | +0.002 |

The development findings held out of sample: the 5 s baseline IC (0.139) is above the development value (0.100), driven by the same queue-imbalance effect, and the trailing-moves-only question stays near zero at both horizons (CI includes 0 at 30 s). The holdout is one 8.6 h stretch of a single regime, so the higher IC may simply reflect that period, and the CIs are wide. I did not iterate on the holdout after seeing it.

## What I would do with another week
- Run the capture on a machine that cannot sleep (the gaps, not the model, limited this project).
- Cost and latency test: break-even spread and a replay with realistic delay on the queue-imbalance signal.
- Multi-level order-book features (depth stream) instead of top-of-book only.
- Per-day and per-volatility-regime stability on a longer sample.

## What I would change
- Make the collector refuse to run without sleep prevention and alert on stalls.
- Freeze the boundary earlier and as a fixed calendar time, not from a planned end that the outages then moved.
