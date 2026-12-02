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

_Results, and the "another week" and "what I'd change" sections: TODO._
