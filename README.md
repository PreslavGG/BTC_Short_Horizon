# Raven BTC short-horizon challenge

**Name:** Preslav Georgiev__
**Email:** preslavggeorgiev@gmail.com__
**CV:** [Preslav_Georgiev_CV.pdf](https://github.com/user-attachments/files/35737048/Preslav_Georgiev_CV.pdf)

## Run the collector
```bash
uv sync
caffeinate -i uv run python -m collector            # live table in the terminal
caffeinate -i uv run python -m collector --no-display   # headless, logs a line a minute
```
Data lands in `data/{spot,perp}/{bookTicker,aggTrade}/date=YYYY-MM-DD/hour=HH/*.parquet`, and connection events in `data/meta/events/`.
Stop with Ctrl-C (the buffer is flushed on exit). Sleeping the laptop creates a gap, so keep it awake and plugged in.

_Data-quality summary, results, and the "another week" and "what I'd change" sections: TODO._
