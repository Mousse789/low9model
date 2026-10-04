# bt — a backtest framework you can verify

Standard library only. Built so a wrong number has nowhere to hide: every class of bug
that has burned past backtests is either impossible by design or caught by a check that
runs every time.

```bash
python -m bt fetch                         # download/resume today's price snapshot (~6k symbols, 1989→now)
python -m bt check                         # validate every series; write check.json
python -m bt test                          # verification suite (52 tests, ~3 s)
python -m bt study low9 --universe both    # signal study: low-9 vs random entry, 1990→now
python -m bt sim low9 --signal daily --slots 10 --hold 10   # portfolio through the ledger
```

Results are written to `data/bt/results/` with the snapshot fingerprint, the git commit
and a hash of the `bt` source, so any number can be traced to the data and code that
produced it.

## What it guarantees, and how

| Risk | How it is handled |
|---|---|
| **Using future data** | Strategies are fed one bar at a time (`on_bar(state, bar)`); they never receive an array. Orders decided after a close fill on the next bar or later — the ledger rejects same-bar fills. Strategies that opt into a vectorised `prepare(bars)` hook must pass the look-ahead canary before a study runs. |
| **Accounting errors** | Fills are the only source of truth. P&L is computed two independent ways (cash vs. trades) and must agree to a fraction of a cent on every bar; cash can't go negative; positions must equal the sum of fills; fill prices must lie within that day's low–high. |
| **Survivorship bias** | Universes are point-in-time: S&P 500 membership by date (1996→, earlier years flagged as backfilled), or top-N by trailing dollar volume re-ranked monthly from data available then. Coverage of members with data is reported per year. |
| **Bad / stale data** | Raw responses are stored byte-for-byte and hash-checked on every read. Load-time validation drops null/duplicate/non-positive bars, repairs OHLC, drops a still-forming bar, cross-checks dividends against adjusted closes, and excludes series with unadjusted splits or repeated one-day spike-and-revert prices (bad ticks). |
| **Reused tickers** | Index lists name tickers, not companies. A stock universe only accepts Yahoo instrument type `EQUITY` (old members like `FB`, `GLD`, `VO`, `GR` now point to ETFs and funds), and S&P membership is ignored where the price series starts after the member joined — a later company that took the ticker. |
| **Misleading win rates** | Every win rate is shown next to the base rate (random entry, same universe, same days, same trade rule) and the same-day base rate, with bootstrap intervals that resample whole dates so clustered signals aren't counted as independent. Results split by period, regime and year. |
| **Hidden assumptions** | Entry at next open, exit at a close fixed in advance, costs per side, dividends paid as cash on ex-dates, stop-before-limit on the same bar — all explicit settings, recorded in every result. |

## Verification suite (`tests/test_bt_*.py`)

- **Hand-computed answers** — TD counts on worked series (including the price-flip rule on
  equal closes); study outcomes with dividends and costs; ledger P&L and FIFO lots; every
  fill rule (gap-through stops, intraday stops/limits, stop-and-limit on one bar, cash limits).
- **Known answers** — buy-and-hold equals its hand calculation exactly.
- **Two implementations, one answer** — an independent array-based re-implementation of the
  study must match the framework exactly, on random walks and on real snapshot symbols; and
  the portfolio simulator with unlimited slots must reproduce the study's trade returns.
- **The checks bite** — tampering with the ledger by one cent fails reconciliation; a
  strategy that peeks one bar ahead is caught by the canary.
- **Mutation check** — the suite was run against 18 deliberately planted bugs (same-bar
  entry, dividend on the wrong bar, dropped costs, off-by-one holds, wrong TD comparison,
  missing flip, ledger cost/dividend slips, gap-stop fill price, late exits, mid-week weekly
  commits, ignored membership, unchecked instrument type, skipped reused-ticker check,
  tolerated bad ticks, liquidity ranking used in its own month, short trades skipping dividends, short signals compared with random longs); every one makes it fail.

## What it cannot fix

- **Delisted stocks.** Yahoo doesn't serve them, so the S&P 500 universe is missing some
  members (coverage is reported per year) and the liquid universe is survivors only. The
  `snapshot` module is source-agnostic; a paid survivorship-free feed (Norgate, EODHD,
  Sharadar) can replace it without touching the rest.
- **Ticker reuse between two stocks whose histories both predate the membership** (e.g. a
  successor company that inherited the symbol) can't be detected from free data.
- **1990–1995 S&P membership** isn't public; those years use the January 1996 list and
  are reported separately as backfilled.
- **The future.** A verified backtest is an honest description of the past.

## Adding a strategy

A signal is a small class with `name`, `description`, `new_state()` and
`on_bar(state, bar) -> bool` (True on the bar whose close completes the signal). Register
it in `bt/strategies/__init__.py` and run `python -m bt study <name>`. Use the streaming
indicators in `bt/signals.py` (or write your own that keep their own history).
