# Pre-registered test: do RSI rules, alone or added to the low-9, beat random entry?

**Registered:** 2026-10-04, before any RSI or ensemble study was run on real data. This
file and the candidate spec file are committed together; that commit's timestamp is the
registration time. Do not edit after results exist — add an addendum instead.

## Why these candidates

From the literature, chosen before seeing any result:

- Wilder's RSI(14) with the classic 30 oversold line (Wilder, *New Concepts in Technical
  Trading Systems*, 1978). Academic tests of this rule on stocks are mostly negative.
- Very short RSI at extremes, RSI(2) below 10, with or without a 200-day trend filter
  (Connors & Alvarez, *Short Term Trading Strategies That Work*, 2008 — practitioner
  backtests on indexes/ETFs). It targets the documented short-term reversal effect
  (Jegadeesh 1990; Lehmann 1990), which has weakened since about 2000.
- Adding RSI or the trend filter to the daily low-9, and RSI(14) to the double 9 — the
  ensemble question. TD setups and RSI both measure recent declines, so the overlap is
  expected to be high; the test measures whether the filter adds anything.

## Candidates (fixed)

Exactly the specs in `bt/strategies/specs/prereg_2026-10-04_rsi.json`, read unchanged by
the runner: **R1** `rsi14_below30`, **R2** `rsi2_below10`, **R3** `rsi2_below10_uptrend`,
**E1** `low9_rsi2`, **E2** `low9_uptrend`, **E3** `low9_rsi2_uptrend`, **E4**
`double9_rsi14`. Baselines for comparison (not candidates): `daily_low9` (for E1–E3) and
`double_low9` (for E4). All are measured as buys with the standard bt trade rule (entry
next open, exit at the close h bars later, 5 bps per side, dividends included).

## Data

- **Universe:** S&P 500, point-in-time membership (primary). The top-1,000 liquid
  universe is run the same way and reported, but does not affect the verdicts.
- **Development period:** 1990-01-01 up to 2013-01-01 (outcome windows may not reach
  2013 — the holdout boundary is enforced by the study).
- **Holdout period:** 2013-01-01 → 2026-10-02. No RSI or ensemble result on this period
  has been looked at; it is evaluated once.

## Metric and criteria (fixed)

- **Horizon:** 10 trading days is primary; 5, 20 and 60 are reported as secondary.
- **Primary metric:** same-day edge — win rate minus that of all other eligible stocks
  entered on the same days. Date-clustered bootstrap, 2,000 resamples.

| Stage | Criterion |
|---|---|
| **Advance** (development) | 10-day same-day edge with its 95% interval entirely above 0. |
| **Confirmed** (holdout, advancing candidates only) | 10-day same-day edge with its **99%** interval entirely above 0 (stricter, because up to 7 candidates are tested). |
| **Improves the low-9** (E1–E4 only) | Confirmed, and its holdout 10-day same-day edge is larger than its baseline's (`daily_low9` for E1–E3, `double_low9` for E4). |

Each candidate gets one verdict: NOT ADVANCED, ADVANCED BUT NOT CONFIRMED, CONFIRMED, or
(E1–E4) CONFIRMED AND IMPROVES THE LOW-9. Win rates, plain edge over random entry, the
secondary horizons, and how many baseline signals each ensemble keeps are reported but do
not change any verdict.
