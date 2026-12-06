# DECISIONS

## 1. Research question (written 2026-12-01, before any modelling)
**Does a move up or down over the last h seconds predict that the next h-second move goes the same way (momentum), at h = 5 s and 30 s?**

- Formalisation: r(t) = 1e4·ln(m(t)/m(t−h)) (trailing, known at t); y(t) = 1e4·ln(m(t+h)/m(t)). Test whether sign(r) predicts sign(y), and whether r predicts y linearly (IC, R² vs zero), for |r| and |y| above a threshold θ.
  Using the *future* move to predict the one after it would break the information boundary (§3.3), so only the trailing move is a feature.
- Mechanism for momentum: order-flow sign persistence and metaorder splitting. Mechanism for reversal: bid-ask bounce and liquidity providers re-quoting after a move.
- **What I believe:** weak reversal at 5 s (bounce), weak or zero momentum at 30 s.
- **What would refute the momentum hypothesis:** conditional hit rate P(sign(y)=sign(r) | |r|>θ, y≠0) whose block-bootstrap 95% CI includes 50%, or a negative IC, stable across days.
- Handling of overlapping labels (§3.4): headline CIs from block bootstrap with block length ≥ 2h, plus a non-overlapping stride-h check.
- Zero labels: report P(y=0) per day and the hit rate separately from the zero mass.

## 2. Collector design (2026-12-01)
- Venue: Binance spot + USD-M perp, bookTicker + aggTrade. Stored as Parquet, partitioned by venue/stream/date/hour, with local receive time (ns) on every row.
- **Dead end found on day one:** the legacy futures URL `wss://fstream.binance.com/stream` accepts an `aggTrade` subscription but delivers nothing, with no error. Futures is now split into `/public` (bookTicker) and `/market` (aggTrade). The perp therefore uses two connections. Confirmed by message counts.
- Reconnect: exponential backoff (1–30 s), a per-stream staleness watchdog (30 s), a proactive reconnect at 23 h and a spot mirror fallback. Every connect/disconnect/stale event is logged to `meta/events` for gap accounting.
- Writes are atomic (tmp file, then rename), flushed every 30 s and on SIGINT/SIGTERM.
- Rejected for now: depth@100ms book (SHOULD, not MUST). Adds sequence-gap resync complexity, so I chose to cut it and say so.
- Open item: median (recv − exchange) latency ~240 ms (perp aggTrade) and ~565 ms (perp bookTicker) in the first test. This could be laptop clock skew (to check against NTP) or real network delay. It matters because 50 ms is 1% of the 5 s horizon. The grid uses receive time only, so it does not break the boundary, but it will be quantified in the data-quality report.

## 3. Research pipeline (2026-12-01)
- **Grid:** 1 s clock grid on local receive time; price = last spot BBO with `recv_ns <= t`. Labels exactly as specified (1e4·ln m(t+h)/m(t), h = 5, 30).
- **Gap handling:** a grid point is kept only if every second in [t−30, t+h] has a spot quote ≤ 2 s old. On the archived test capture 6,593 of 9,008 grid points fall in gaps and are dropped. This is quantified, not hidden.
- **Features (all ≤ t):** trailing returns r1/r5/r30; queue imbalance; weighted-mid deviation; spread; signed trade flow 5/30 s; 30 s realised vol; perp 5 s return; perp–spot basis. The scaler is fitted inside each CV fold.
- **Validation:** walk-forward in 5 contiguous time blocks, with rows purged if their label window reaches into the test block. This addresses overlapping labels (§3.4). CIs come from a moving-block bootstrap (block 3h).
- **Two models per horizon:** `question` (r1, r5, r30 only, the research question) and `baseline` (all features, ridge α=100). Ridge is kept as the yardstick.
- **Holdout:** frozen by timestamp (`research/holdout.json`, `python -m research.freeze`), fixed once, with `dev_only` dropping rows within 30 s of the boundary. `holdout_slice` refuses to run twice. The live capture is not modelled until the boundary is frozen. The pipeline was developed and tested on the archived capture only (`--test-data`).
- **Leak check on the test capture:** baseline 5 s IC was 0.21, above the brief's 0.1 alert level. Queue imbalance drives it (univariate IC 0.28). Delaying all features by 1 s drops the IC to 0.05, and a deliberate future-feature placebo gives 0.996, so the boundary holds. I read the effect as real but very short-lived (it is a latency question), on only ~40 min of data. To be re-examined on the full data.
- **Honesty note:** I ran the model on the test capture *before* committing the research question. The test data is separate from the live capture, so the live holdout was not touched. The git history will show nothing committed yet.

## 4. Collector refactor (2026-12-02)
Done while the capture was running: tested beside the live process in a scratch directory, then swapped in with a graceful stop (13 s gap, logged in DATA_QUALITY.md).
- **Simplified `ws.py`:** the manual `recv` task and polling loop became `wait_for(ws.recv(), STALE_SECONDS)`. Per-connection state became a `Connection` dataclass whose URLs rotate after failures, replacing the mirror toggle. Parsing moved into a pure `parse.py`, display and counters into `monitor.py`.
- **Fixed a silent failure mode:** a failed disk write used to kill the flush loop without any alert while the buffer grew. Writes are now per hour-file, failures are logged, and the rows are re-queued and retried.
- **Malformed messages** are counted and skipped instead of dropping the connection.
- **Small-files problem:** the 30 s flush produced about 2,000 part files per stream per day. `collector.compact` merges finished hours into one sorted file, with de-duplication so a crash mid-merge cannot double-count. Verified on the real capture: content hash identical before and after, 8,236 files down to 237.
- **Tests (9):** parsing, hour partitioning, write-failure retry, compaction, URL rotation, reconnect after a server-side drop, and stale-stream detection (both against a local websocket server).
- **Wedge watchdog** raised from 120 s to 180 s so a short network blip does not trigger a restart.
- Rejected: moving to Rust or C++ (the bottleneck is the network, not the code), and a separate process for parsing (single-event-loop cost is about 1 ms per second of data).

## 5. Capture end and holdout freeze (2026-12-06, 16:40 UTC)
- **Usable data on 6 Dec 16:19 UTC:** 66.8 h on spot (68.4 h covered, 131 segments), below the 72 h the brief asks for. Cause: lid closed, battery, internet drops, and an 18 h hole on 5-6 Dec (spot silent from 22:00 UTC; the Mac was asleep or offline while the supervisor kept restarting the collector).
- **Planned end 2026-12-06 23:30 UTC**, chosen to reach about 72+ usable hours before the 7 Dec 12:00 UTC deadline. Boundary frozen in `research/holdout.json`: t0 2026-12-01 17:53:27, boundary **2026-12-05 22:22:41 UTC** (80% of the planned window).
- **Consequence:** the 18 h hole falls inside the holdout, so the holdout holds only about 7 usable hours (about 25,000 labelled seconds at best). Its confidence intervals will be wide and I will say so next to the result.
- **No peeking:** the end time and the boundary came from timestamps and row counts only. I had not looked at prices, returns or any model output on the live capture. All development data sits before the boundary, and `dev_only` also drops rows within 30 s of it.
- **If the capture ends earlier or later than planned**, the boundary stays as frozen and the README will state the real end time.
- **Memory:** the raw capture (4.7 GB, 240 M perp rows) does not fit in 8 GB of RAM. The loader now keeps the last quote in each one-second bucket, which is exactly what the grid reads. Checked on the sample: the dataset is identical to the one from the full data.
