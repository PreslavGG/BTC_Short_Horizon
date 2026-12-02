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

_Headline results, the "another week" and "what I'd change" sections: TODO once the holdout is evaluated._
