# Data quality log (running)

Live capture: Binance BTCUSDT spot + USD-M perp, `bookTicker` + `aggTrade`, local receive time on every row.
Gap = no spot (or perp) quote for more than 5 s. Status as of 2026-12-02 10:13 UTC.

## Current capture (`data/`, started 2026-12-01 17:53 UTC)
| | Spot | Perp |
|---|---|---|
| Span | 16.3 h | 16.3 h |
| Quote rows | 10.0 M | 30.1 M |
| Gaps > 5 s | 7 | 8 |
| Time lost | 71 s (0.12%) | 79 s (0.13%) |
| Longest gap | 15 s | 14 s |

- No process restarts or reconnects: the connection stayed open through every gap.
- Gaps hit spot and perp at the same instant (5 of them), so the cause is local (Wi-Fi or laptop), not the exchange.
- Mostly delay, not loss: after 3 gaps the first message arrived as late as the gap was long, with an unbroken exchange timestamp. One gap (2026-12-02 04:40 UTC) lost about 24 s of perp quotes (feed skipped ahead 37 s of exchange time).
- Delay outside gaps: perp quote latency p50 128 ms, p99 2.1 s (2 Dec). Quotes older than 2 s are treated as gaps and their grid points are dropped.
- No crossed books, zero or negative prices, or duplicate update/trade IDs.

## Outage 2: laptop lid closed (2026-12-02, 10:39-12:15 UTC)
Lid closed for university and lunch, so the Mac slept. About 91 min of data lost across 9 gaps over 1 min (longest 26 min).
- The process survived. On each wake the network was not yet up (DNS `gaierror` on every reconnect attempt, backoff 1-30 s), and the collector reconnected by itself at 12:15:25 UTC. No restart was needed.
- Short windows of data between the gaps come from brief wake-ups.
- Grid points inside these gaps are dropped by the 2 s stale-quote rule.
- The tables above predate this outage (as of 10:13 UTC) and are not updated.

## Collector swap (2026-12-02, 12:30:44-12:30:57 UTC)
13 s gap while the refactored collector replaced the old one (graceful stop, immediate restart). Both versions produce identical schemas, and rows overlap one-to-one in a 45 s side-by-side test.

## Archived test capture (`data_archive_2026-12-01_aborted/`, not committed)
First attempt, 2026-12-01 15:22–17:51 UTC, used only to test the pipeline. Usable time about 0.64 h out of 2.5 h:
- 10 min stall (15:34 UTC): phone hotspot dropped and the collector did not recover (fixed with a watchdog in `run.sh`).
- 99 min gap (16:12 UTC): laptop asleep.
- Trade IDs are missing at these seams only.

## Known limitations
- Up to 30 s of buffered data is lost on a hard crash.
- Receive time includes network delay and any clock offset (not corrected).
