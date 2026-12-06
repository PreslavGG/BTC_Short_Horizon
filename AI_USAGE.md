# AI usage

I used Claude Code (Anthropic) throughout the project, in one long session. It wrote most of the code and first drafts of the documentation. I set the research question, chose the capture window and the freeze, ran the machine, and decided what went into the repository.

## What the AI did
- Read the brief and built the collector (websockets, hour-partitioned Parquet, reconnects, watchdog, `run.sh` supervisor).
- Wrote the research package (grid, features, labels, purged walk-forward CV, ridge baseline, block bootstrap, leak diagnostics, holdout guard), the notebook and the tests.
- Wrote first drafts of README, DECISIONS.md and DATA_QUALITY.md. I reviewed them and edited the README myself.
- Explained ridge, IC and the validation scheme when I asked.

## What I did myself
- Chose the research question (does a move over the last 5 or 30 s predict that the next move has the same direction?) and asked for pandas as the analysis and plotting tool.
- Kept the laptop on, wrote down the real causes of each outage, set the capture end, and committed and pushed the repository.

## Where the AI went wrong, and what I did
1. **The plan.** The first plan Claude proposed skipped analysis tooling and did not commit to a research question. I rejected it and asked for pandas and my own question. The plan was rewritten around it.
2. **Silent failures.** The first collector looked healthy on the screen while two things were broken: USD-M futures `aggTrade` delivered nothing on the legacy URL, and the process hung for about 10 minutes after a network drop. I noticed the empty stream and the stale counters, and the fixes (separate `/market` and `/public` connections, wedge watchdog, supervisor) came out of that.
3. **Leak scare.** The first baseline showed a 5 s IC of 0.21 to 0.37, which looks like a leak. Claude proposed the delay test and a deliberate-future placebo. The placebo scored 0.99 and the delayed features scored near 0, so the boundary holds. The effect is very fast and probably not tradable. I treat this as a finding to re-check on the full data, not a result.
4. **Process honesty.** The model was first run on a test capture before the research question was committed. Claude flagged this and it is stated in DECISIONS.md #3.

<!-- Please check items 2 and 3 against what you remember before submitting, and add any case where you caught a mistake that is not listed. -->
