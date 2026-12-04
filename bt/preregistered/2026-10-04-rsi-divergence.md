# Pre-registered test: does a bullish RSI divergence improve the weekly low-9?

**Registered:** 2026-10-04, before any divergence study was run on real data. This file and
the spec file are committed together; that commit's timestamp is the registration time.
Do not edit after results exist — add an addendum instead.

## Hypothesis

A weekly low-9 says the decline has run 9 weeks. A bullish RSI divergence — price makes a
lower low than the previous swing low while RSI makes a higher low — says the selling
pressure behind that decline is fading. Unlike an RSI *level*, which mostly repeats "the
stock fell" (and failed to improve the low-9 in the 2026-10-04 RSI test), divergence
measures deceleration, so it may add information.

## Definition (fixed)

Exactly the specs in `bt/strategies/specs/prereg_2026-10-04_divergence.json`, read
unchanged by the runner, using `rsi_bull_divergence` in `bt/ensemble.py`:

- **Swing low:** a bar whose low is below each of the 2 bars before it and at or below each of
  the 2 bars after it, used only once those 2 later bars exist.
- **Bullish divergence at a bar:** its low is the lowest of the last 3 bars, it is below the
  most recent confirmed swing low that is 5–60 bars back (daily) or 3–26 weeks back
  (weekly), and Wilder RSI(14) at this bar is above RSI(14) at that swing low.
- **D1** `wlow9_weekly_div`: the weekly low-9 completes in a finished week that shows a
  weekly-bar divergence (weekly bar = that week's lowest low and last close).
- **D2** `wlow9_daily_div`: the weekly low-9 completes with a daily-bar divergence on one of
  the last 5 trading days.
- Complements `wlow9_no_weekly_div` and `wlow9_no_daily_div` are the weekly low-9s
  *without* that divergence; each candidate and its complement split `wlow9` exactly.
- Trade rule: the standard bt rule (entry next open, exit at the close h bars later, 5 bps
  per side, dividends included), measured as buys.

## Data

- **Verdict universe — never examined before:** liquidity ranks 2,001–3,000 by trailing
  63-day dollar volume, re-ranked monthly from data available at each month end
  (survivors only, as with every free-data universe), 1990-01-01 → 2026-10-02. No study of
  any kind has been run on this band.
- **Reported, not used for verdicts:** the S&P 500 (point-in-time) and top-1,000 liquid
  universes over the same period. Both have been examined in earlier tests, including the
  2013–2026 window, so they are descriptive only.

## Metric and criteria (fixed)

- **Horizon:** 20 trading days is primary (weekly signals); 5, 10 and 60 are secondary.
- **Primary metric:** same-day edge — win rate minus that of all other eligible stocks
  entered on the same days. Date-clustered bootstrap, 2,000 resamples.
- **Interval level:** 97.5% (two candidates are tested).

| | Criterion (verdict universe, 20 days) |
|---|---|
| **C1 — edge** | The candidate's same-day edge, with its 97.5% interval entirely above 0. |
| **C2 — improvement** | The candidate's same-day edge minus its complement's (weekly low-9s with the divergence vs without it), with the 97.5% interval of the difference entirely above 0. |

Verdict per candidate: **IMPROVES THE WEEKLY LOW-9** (C1 and C2), **EDGE BUT NO PROVEN
IMPROVEMENT** (C1 only), **BETTER THAN WITHOUT BUT NO EDGE** (C2 only), or **NOT SUPPORTED**.
Sample sizes, win rates, the share of weekly low-9s with a divergence and the secondary
horizons are reported but do not change any verdict.
