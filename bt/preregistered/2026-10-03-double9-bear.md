# Pre-registered test: the double 9 works only in bear markets

**Registered:** 2026-10-03, before any evaluation below was run. This file is committed to
git on its own; that commit's timestamp is the registration time. Do not edit it after
results exist — record anything new as an addendum in a separate file.

## Where the hypothesis came from

The 1990–2026 signal study (`data/bt/results/20261003-125417-low9-both.json`) was split by
market regime. With the S&P 500 below its 200-day average on the signal day, the double
9's 60-day edge over random entry was +9.4 points (S&P 500 universe) and +6.7 (top-1000
liquid); otherwise it was −1.1 and −4.4. That split was read off data already used for
the study, so it is a hypothesis, not a finding.

## The rule (fixed)

- **Signal:** `bt.strategies.low9.DoubleLow9`, unchanged — daily and weekly TD buy setup
  counts both at 9 or more (weekly as of that day's close), first day both hold.
- **Regime filter (primary):** on the signal day, the S&P 500 (`^GSPC`) close is below its
  simple 200-day average, computed from closes up to and including that day.
- **Trade rule:** as in every `bt` study — entry at the next open, exit at the close
  h bars later, 5 bps cost per side, dividends included.

## Evaluation data the rule was not chosen on

- **E1 — unseen stocks.** Ranks 1,001–2,000 by trailing 63-day average dollar volume,
  re-ranked monthly from data available at each month end (survivors only, as with every
  universe built from free data). None of these stock-months were in either universe
  examined so far. Period 1990-01-01 → 2026-10-02.
- **E2 — alternative regime definitions, fixed now.** (a) S&P 500 below its 100-day
  average; (b) below its 250-day average; (c) 10% or more below its highest close of the
  previous 252 trading days. Evaluated on the S&P 500 (point-in-time) and top-1000 liquid
  universes. If the 200-day result were a lucky choice of window, these would disagree.
- **E3 — forward test.** Every signal after 2026-10-03, re-evaluated as data accumulates.
  It cannot be concluded today and is not part of today's verdict.

## Metric and pass criteria (fixed)

- **Horizon:** 20 trading days is primary; 5, 10 and 60 are reported as secondary.
- **Primary metric:** same-day edge — the signal win rate minus the win rate of all other
  eligible stocks entered on the same days. It removes the "everything rebounds after a
  selloff" effect, which plain edge over random entry does not.
- **Intervals:** date-clustered bootstrap, 2,000 resamples, 95%.

| | Criterion |
|---|---|
| **P1** | E1: bear-regime (200-day) double-9 20-day same-day edge > 0, with its 95% interval entirely above 0. |
| **P2** | E1: bear-regime same-day edge minus bull-regime same-day edge > 0, with the 95% interval of the difference entirely above 0. |
| **P3** | E2: for each of the 3 alternative definitions, in both the S&P 500 and top-1000 universes (6 checks), the bear-regime 20-day same-day edge point estimate is > 0. All 6 must hold. |

**Verdict:** SUPPORTED if P1, P2 and P3 all pass; otherwise NOT SUPPORTED. Secondary
horizons and the plain edge over random entry are reported but do not change the verdict.
